"""Content-addressed staging and integrity checks for the private development catalog."""

import json
from pathlib import Path

from app.flows.detection.recovery import PARENT
from app.flows.detection.transfer import DEST, digest, encode, file_bytes, safe_path, verify

RECOVERY = "50aa280e9612a5fb859f1ecb848ffa7f315fbec88dc2d076892d58e218e00d4a"


def candidate():
    manifests = {}
    payloads = {}
    for folder, identity, label in (("K1B-" + PARENT, PARENT, "input"), ("K1B-recovery-" + RECOVERY, RECOVERY, "recovery")):
        root = safe_path(DEST, folder)
        manifest = verify(root, identity)
        manifests[label] = manifest
        payloads[label + "/manifest.json"] = file_bytes(root / "manifest.json")
        for path, entry in manifest["files"].items():
            data = file_bytes(safe_path(root, path))
            if digest(data) != entry["sha256"]:
                raise ValueError("source changed")
            payloads[label + "/" + path] = data
        verify(root, identity)
    base = manifests["input"]
    supplement = manifests["recovery"]
    if supplement["parent"] != PARENT:
        raise ValueError("wrong recovery")
    exceptions = [dict(code=code, gaps=entry["gaps"]) for code, entry in base["coverage"]["versions"].items() if entry["gaps"]]
    exceptions.append(dict(open_images=len(supplement["remaining"]), unresolved=base["coverage"]["unresolved_references"], review="pending"))
    manifest = describe(payloads, "restricted-dev", None, exceptions)
    manifest.update(
        batches=[PARENT, RECOVERY],
        source_hash=base["source_hash"],
        standards=sorted(base["coverage"]["versions"]),
        external=base["external_codes"],
        counts=base["coverage"]["totals"],
        restored=supplement["restored"],
        registry_version=PARENT,
        body_version=PARENT,
        structured_version=PARENT,
    )
    return manifest, payloads


def describe(files, scope, previous, exceptions):
    return dict(
        schema_version=1, scope=scope, previous=previous, exceptions=exceptions, indexes="unavailable", model="unavailable", rules="unavailable", files={name: dict(sha256=digest(data), bytes=len(data)) for name, data in files.items()}
    )


def install(conn):
    with conn.transaction():
        db, role, marker = conn.execute("""SELECT current_database(),current_user,shobj_description(oid,'pg_database') FROM pg_database WHERE datname=current_database()""").fetchone()
        if role != "k1c_owner" or db not in ("k1c_trial", "k1c_candidate") or marker != "flows/dev/K1C/" + db:
            raise PermissionError("wrong snapshot database")
        conn.execute(Path(__file__).with_name("snapshot.sql").read_text(encoding="utf-8"))
        conn.execute("INSERT INTO domain VALUES(true,%s)", ("synthetic" if db == "k1c_trial" else "restricted-dev",))
        conn.execute("GRANT USAGE ON SCHEMA flows_snapshot TO k1c_reader,k1c_reviewer,k1c_publisher")
        conn.execute("GRANT SELECT ON head TO k1c_reader,k1c_publisher")
        conn.execute("GRANT EXECUTE ON FUNCTION read_asset(text,text) TO k1c_reader")
        # No signing or publication privileges issued for real, pending material.
        if db == "k1c_trial":
            conn.execute("GRANT EXECUTE ON FUNCTION review(text,text) TO k1c_reviewer")
            conn.execute("GRANT EXECUTE ON FUNCTION change_head(bigint,text,text,text) TO k1c_publisher")


def stage_package(conn, manifest, files):
    if {path: dict(sha256=digest(value), bytes=len(value)) for path, value in files.items()} != manifest["files"]:
        raise ValueError("input manifest mismatch")
    raw = encode(manifest)
    target = digest(raw)
    with conn.transaction():
        inserted = conn.execute("INSERT INTO flows_snapshot.package VALUES(%s,%s,%s) ON CONFLICT DO NOTHING", (target, raw, manifest["previous"])).rowcount
        if inserted:
            with conn.cursor() as cur:
                cur.executemany("INSERT INTO flows_snapshot.asset VALUES(%s,%s,%s)", [(target, name, value) for name, value in files.items()])
        conn.execute("SELECT flows_snapshot.validate_package(%s)", (target,))
    return target


def check_package(conn, target):
    with conn.transaction():
        conn.execute("SELECT flows_snapshot.validate_package(%s)", (target,))
        raw = bytes(conn.execute("SELECT manifest FROM flows_snapshot.package WHERE id=%s", (target,)).fetchone()[0])
        if digest(raw) != target:
            raise ValueError("wrong snapshot")
        catalog = json.loads(raw)
        generation, active = conn.execute("SELECT generation,snapshot FROM flows_snapshot.head").fetchone()
        return dict(
            snapshot_id=target,
            scope=catalog["scope"],
            assets=len(catalog["files"]),
            exceptions=len(catalog["exceptions"]),
            generation=generation,
            active=active,
            decisions=conn.execute("SELECT count(*) FROM flows_snapshot.decision").fetchone()[0],
            audit=conn.execute("SELECT generation,action,new_id FROM flows_snapshot.history ORDER BY generation").fetchall(),
        )
