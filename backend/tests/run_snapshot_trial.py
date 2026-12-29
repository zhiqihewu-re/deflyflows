"""Isolated K1C development rehearsal. Run from dev/src, never on a deployed DB."""

import csv
import json
import os
import secrets
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from threading import Barrier

import psycopg

from app.flows.detection.snapshots import candidate, check_package, describe, install, stage_package
from app.flows.detection.transfer import FLOWS, digest, encode, file_bytes

ROLES = ("k1c_owner", "k1c_reader", "k1c_reviewer", "k1c_publisher")
CASES = [
    ("C1", "送一批水泥，帮我开单", "用途、品种等级、检验目的、批次待核", "GB 175-2023 第 6 章"),
    ("C2", "房建混凝土进场，P·O 42.5", "工程要求、产品指标和计费边界", "GB 55008 §3.1.1；GB 50204 §7.2.1；GB 50666 §7.6.3；GB 175"),
    ("C3", "水泥 3d、28d 抗折与抗压，凝结和安定性", "核对龄期、初终凝、方法条件", "GB 175 PDF 9–10 页，表 5、§8.4–8.6"),
    ("F1", "粉煤灰 F 类Ⅱ级，水泥活性混合材料用", "用途与等级是否冲突", "GB/T 1596-2017 表 1、表 2"),
    ("F2", "混凝土进场切换型式检验", "目的、修改单、铵离子适用性", "GB 50204 §7.2.3；GB/T 50146 §4.2.3 清洗行 475；GB/T 1596 修改单行 453 起"),
    ("F3", "粉煤灰细度 27%，候选上限 25% 与 30%", "分别核对口径、单位、适用条件", "GB/T 50146 表 4.1.1；GB/T 1596 表 1"),
    ("F4", "F 类安定性结构化行与原表 C 类条件不一致", "并列核对冲突与处理人", "GB/T 1596 表 1 及对应行"),
]


def template(path, target):
    with path.open("x", encoding="utf-8-sig", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["用例", "候选快照", "材料事实", "待核条件", "定位线索", "业务日期", "适用版本及修改单", "应查项", "排除项", "可选项", "禁止结果", "条款及表注证据", "实际差异", "复核人", "签认日期", "签认状态"])
        for case, facts, question, where in CASES:
            writer.writerow([case, target, facts, question, where] + [""] * 10 + ["未签认"])


def docker(*args, data=None, env=None):
    return subprocess.run(["docker", *args], input=data, capture_output=True, env=env, check=True, timeout=90).stdout


@contextmanager
def cluster():
    credentials = {role: secrets.token_hex(24) for role in ROLES}
    cid = docker("run", "--rm", "-d", "-e", "POSTGRES_PASSWORD", "-p", "127.0.0.1::5432", "--tmpfs", "/var/lib/postgresql/data", "postgres:16-alpine", env={**os.environ, "POSTGRES_PASSWORD": secrets.token_hex(24)}).decode().strip()
    try:
        port = int(docker("port", cid, "5432/tcp").decode().strip().split(":")[-1])
        for attempt in range(50):
            try:
                docker("exec", cid, "pg_isready", "-q", "-h", "127.0.0.1", "-U", "postgres")
                break
            except subprocess.CalledProcessError:
                if attempt == 49:
                    raise
                time.sleep(0.25)
        ddl = "".join(f"CREATE ROLE {role} LOGIN PASSWORD '{password}';" for role, password in credentials.items())
        for db in ("k1c_trial", "k1c_candidate", "k1c_restored", "k1c_history"):
            ddl += f"CREATE DATABASE {db} OWNER k1c_owner; COMMENT ON DATABASE {db} IS 'flows/dev/K1C/{db}';"
        docker("exec", "-i", cid, "psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", "postgres", data=ddl.encode())

        def connect(db, role="k1c_owner"):
            return psycopg.connect(
                host="127.0.0.1", hostaddr="127.0.0.1", port=port, dbname=db, user=role, password=credentials[role], autocommit=True, connect_timeout=4, options="-c search_path=pg_catalog,flows_snapshot -c statement_timeout=10000"
            )

        yield cid, connect
    finally:
        docker("stop", "-t", "2", cid)


@contextmanager
def refused(error):
    try:
        yield
    except error:
        return
    raise AssertionError("unexpected permission or state transition")


def switch(conn, epoch, target, op="publish"):
    return conn.execute("SELECT change_head(%s,%s,%s,%s)", (epoch, target, op, "synthetic rehearsal")).fetchone()[0]


def read(conn, target, path="test"):
    return conn.execute("SELECT read_asset(%s,%s)", (target, path)).fetchone()[0]


def verified_backup(payload, expected):
    if digest(payload) != expected:
        raise ValueError("backup mismatch")
    return payload


def restore(cid, connect, source, destination, backup):
    with connect(destination) as empty:
        assert empty.execute("SELECT to_regnamespace('flows_snapshot')").fetchone()[0] is None
    start = time.monotonic()
    payload = docker("exec", cid, "pg_dump", "-U", "postgres", "-Fc", "-d", source)
    sha = digest(payload)
    with backup.open("xb") as output:
        output.write(payload)
    with refused(ValueError):
        verified_backup(payload[:-1], sha)
    reread = verified_backup(file_bytes(backup), sha)
    dumped = time.monotonic()
    docker("exec", "-i", cid, "pg_restore", "-U", "postgres", "--single-transaction", "--exit-on-error", "-d", destination, data=reread)
    return dict(sha256=sha, bytes=len(payload), backup_seconds=dumped - start, restore_seconds=time.monotonic() - dumped, source=source, restored=destination, truncated_rejected=True)


def exercise(cid, connect, out):
    db = "k1c_trial"
    denied = psycopg.errors.InsufficientPrivilege
    rejected = psycopg.errors.RaiseException
    with connect(db) as owner, connect(db, "k1c_reviewer") as reviewer, connect(db, "k1c_reader") as reader, connect(db, "k1c_publisher") as publisher:
        install(owner)

        def stage(value, previous=None, errors=None):
            files = {"test": value}
            return stage_package(owner, describe(files, "synthetic", previous, errors or []), files)

        def approve(target):
            reviewer.execute("SELECT review(%s,%s)", (target, "synthetic-only-" + target))

        first = stage(b"first")
        assert read(reader, first) is None
        with refused(denied):
            reader.execute("SELECT payload FROM asset")
        with refused(denied):
            switch(reader, 0, first)
        with refused(denied):
            publisher.execute("SELECT review(%s,'unauthorized')", (first,))
        with refused(rejected):
            switch(publisher, 0, first)
        with refused(rejected):
            approve(stage(b"unresolved", errors=["needs review"]))
        with refused(ValueError):
            stage_package(owner, describe({"test": b"ok"}, "synthetic", None, []), {"test": b"broken"})
        with refused(rejected):
            stage_package(owner, describe({"test": b"ok"}, "restricted-dev", None, []), {"test": b"ok"})
        approve(first)
        assert read(reader, first) is None
        assert switch(publisher, 0, first) == 1
        assert read(reader, first) == b"first"
        damaged = stage(b"verified", first)
        approve(damaged)
        assert owner.execute("UPDATE asset SET payload=%s WHERE snapshot=%s", (b"corrupt", damaged)).rowcount == 1
        with refused(rejected):
            switch(publisher, 1, damaged)
        assert check_package(owner, first)["active"] == first
        assert owner.execute("UPDATE asset SET payload=%s WHERE snapshot=%s", (b"verified", damaged)).rowcount == 1
        check_package(owner, damaged)
        with refused(denied):
            reviewer.execute("UPDATE asset SET payload=%s WHERE snapshot=%s", (b"other", first))
        candidates = [stage(b"second", first), stage(b"other", first)]
        for target in candidates:
            approve(target)
        barrier = Barrier(2, timeout=10)

        def race(target):
            with connect(db, "k1c_publisher") as writer:
                barrier.wait()
                try:
                    return switch(writer, 1, target)
                except rejected as error:
                    if error.diag.message_primary != "stale generation":
                        raise
                    return 0

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(race, candidates))
        assert sorted(results) == [0, 2]
        second = candidates[results.index(2)]
        assert read(reader, candidates[results.index(0)]) is None
        assert read(reader, first) == b"first"
        owner.execute("REVOKE EXECUTE ON FUNCTION read_asset(text,text) FROM k1c_reader")
        with refused(denied):
            read(reader, first)
        owner.execute("GRANT EXECUTE ON FUNCTION read_asset(text,text) TO k1c_reader")
        value = read(reader, second)
        assert value in (b"second", b"other")
        assert switch(publisher, 2, first, "rollback") == 3
        assert read(reader, first) == b"first" and read(reader, second) == value
        with refused(rejected):
            switch(publisher, 1, second, "rollback")
        state = check_package(owner, first)
        assert state["active"] == first and len(state["audit"]) == 3
        recovery = restore(cid, connect, db, "k1c_history", out / "synthetic.dump")
        with connect("k1c_history") as restored, connect("k1c_history", "k1c_reader") as restored_reader:
            assert check_package(restored, first) == state
            assert read(restored_reader, first) == b"first" and read(restored_reader, second) == value
        assert switch(publisher, 3, None, "stop") == 4
        assert read(reader, first) is None
        with refused(rejected):
            switch(publisher, 4, first, "rollback")
        return dict(
            synthetic=True,
            first=first,
            second=second,
            race=results,
            restored=state,
            stopped=check_package(owner, first),
            backup=recovery,
            denied=["raw_read", "reader_publish", "publisher_approval", "pending_publish", "unresolved", "bad_digest", "wrong_scope", "post_review_damage", "reviewer_write", "revoked_read", "stale_generation", "retired_rollback"],
        )


def rehearse(cid, connect, out, backup):
    manifest, files = candidate()
    with connect("k1c_candidate") as owner:
        install(owner)
        target = stage_package(owner, manifest, files)
        state = check_package(owner, target)
        assert not state["active"] and not state["decisions"]
        with connect("k1c_candidate", "k1c_reader") as reader, connect("k1c_candidate", "k1c_publisher") as publisher, connect("k1c_candidate", "k1c_reviewer") as reviewer:
            assert read(reader, target, next(iter(files))) is None
            with refused(psycopg.errors.InsufficientPrivilege):
                switch(publisher, 0, target)
            with refused(psycopg.errors.InsufficientPrivilege):
                reviewer.execute("SELECT review(%s,'denial-test')", (target,))
        (backup / "manifest.json").write_bytes(encode(manifest))
        recovery = restore(cid, connect, "k1c_candidate", "k1c_restored", backup / "candidate.dump")
    with connect("k1c_restored") as restored:
        assert check_package(restored, target) == state
        rows = restored.execute("SELECT path,payload FROM asset WHERE snapshot=%s", (target,)).fetchall()
        assert dict(rows) == files
        assert digest(file_bytes(backup / "manifest.json")) == target
    artifact = FLOWS / "data/dev/artifacts/standards" / target
    if artifact.resolve() != artifact:
        raise PermissionError
    artifact.mkdir(exist_ok=True)
    path = artifact / "candidate.json"
    if not path.exists():
        with path.open("xb") as output:
            output.write(encode(manifest))
    assert digest(file_bytes(path)) == target
    template(out / "review.csv", target)
    with (out / "review.csv").open(encoding="utf-8-sig", newline="") as f:
        cases = list(csv.DictReader(f))
        assert [row["用例"] for row in cases] == [case[0] for case in CASES]
        assert all(row["签认状态"] == "未签认" and not row["复核人"] and row["候选快照"] == target for row in cases)
    return dict(state=state, backup=recovery, verified_files=len(rows), review="pending", k2_readable=False, denied=["pending_read", "approval", "publish"], template_hash=digest(file_bytes(out / "review.csv")))


def main():
    if not __debug__ or Path.cwd() != FLOWS / "dev/src" or os.getenv("FLOWS_ENV") != "dev" or subprocess.check_output(["git", "branch", "--show-current"]).strip() != b"develop":
        raise PermissionError
    run = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    out = FLOWS / "dev/work/test-results/standards/K1C" / run
    backup = FLOWS / "data/dev/backups/standards" / run
    for path in (out, backup):
        if path.resolve() != path:
            raise PermissionError
        path.mkdir(parents=True)
    print(run, flush=True)
    (out / "commit.txt").write_bytes(subprocess.check_output(["git", "rev-parse", "HEAD"]))
    (out / "worktree.txt").write_bytes(subprocess.check_output(["git", "status", "--short"]))
    with cluster() as (cid, connect):
        (out / "transitions.json").write_bytes(encode(exercise(cid, connect, out)))
        report = rehearse(cid, connect, out, backup)
        (out / "restore.json").write_bytes(encode(report))
    print(json.dumps(report))


if __name__ == "__main__":
    main()
