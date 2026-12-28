"""Targeted trial reads and immutable imports. No production publication path."""

import json
import re
import unicodedata
from collections import defaultdict

from app.flows.connectors.synthetic import canonical, digest, parse

SCOPE = ("dev", "lab-a", "synthetic-only")
PATTERN = re.compile(r"(GB(?:/T)?[1-9][0-9]*)-([0-9]{4})(/XG[1-9][0-9]*-[0-9]{4})?")


def normalize(number):
    return "".join(unicodedata.normalize("NFKC", number).upper().split()).replace("—", "-").replace("–", "-")


def identity(*parts):
    return digest(canonical(parts).encode())


def current(db):
    row = db.sql("SELECT snapshot_id FROM active WHERE domain='synthetic'").fetchone()
    return row[0] if row else None


def reject(item, code, conflicts):
    if (item["institution"], item["grant"]) != SCOPE[1:]:
        return "outside", "scope"
    if item["publication"] != "published":
        return "isolated", "unpublished"
    if not PATTERN.fullmatch(code):
        return "isolated", "invalid_number"
    if (item["key"], item["version"]) in conflicts:
        return "isolated", "ambiguous_key"
    if not item.get("body", "").strip() and not item.get("row"):
        return "isolated", "missing_body"
    if "/XG" not in code and "base" in item:
        return "isolated", "bad_reference"
    return None


def materialize(db, item, code, source):
    number, year, suffix = PATTERN.fullmatch(code).groups()
    base = code.split("/XG")[0] if suffix else None
    db.sql("INSERT INTO standard VALUES(?) ON CONFLICT DO NOTHING", number)
    db.sql("INSERT INTO edition VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING", code, number, int(year), suffix or "", base)
    block = row = None
    if item.get("body", "").strip():
        original = digest(item["body"].encode())
        doc = identity(code, original)
        block = identity(doc, 1)
        db.sql("INSERT INTO document VALUES(?,?,?) ON CONFLICT DO NOTHING", doc, code, original)
        db.sql("INSERT INTO block VALUES(?,?,1,NULL,'line',?) ON CONFLICT DO NOTHING", block, doc, item["body"])
    if item.get("row"):
        row = identity(code, item["row"])
        db.sql("INSERT INTO structured_row VALUES(?,?,?) ON CONFLICT DO NOTHING", row, code, canonical(item["row"]))
    return db.sql("INSERT INTO mapping VALUES(?,?,?,?) ON CONFLICT DO NOTHING", source, code, block, row).rowcount


def ingest(db, data, scope):
    if scope != SCOPE:
        raise PermissionError("scope")
    records, error = parse(data)
    if error:
        # Nothing from the parsed prefix is eligible for a partial commit.
        details = []
        for position, (item, _) in enumerate(records, 1):
            allowed = (item["institution"], item["grant"]) == scope[1:]
            details.append(dict(position=position, state="isolated" if allowed else "outside", reason="aborted_input" if allowed else "scope"))
        outside = sum(d["state"] == "outside" for d in details)
        return dict(synthetic=True, complete=False, enumerated=len(records), committed=False, input_hash=digest(data), counts=dict(imported=0, reused=0, isolated=len(records) - outside, outside=outside), details=details, **error)
    batch = identity("synthetic", digest(data))
    variants = defaultdict(set)
    for item, h in records:
        if (item["institution"], item["grant"]) == scope[1:] and item["publication"] == "published":
            variants[item["key"], item["version"]].add(h)
    conflicts = {key for key, values in variants.items() if len(values) > 1}
    codes = [normalize(item["number"]) for item, _ in records]
    issues = [reject(item, code, conflicts) for (item, _), code in zip(records, codes, strict=True)]
    bases = {code for code, issue in zip(codes, issues, strict=True) if not issue and "/XG" not in code}
    with db.atomic():
        db.check()
        if db.sql("SELECT 1 FROM batch WHERE id=?", batch).fetchone():
            return reconcile(db, batch)
        db.sql("INSERT INTO batch VALUES(?,?,?)", batch, digest(data), len(records))
        members = set()
        for i in sorted(range(len(records)), key=lambda i: "/XG" in codes[i]):
            item, h = records[i]
            code = codes[i]
            issue = issues[i]
            if not issue and "/XG" in code:
                base = code.split("/XG")[0]
                if base not in bases or item.get("base") != base:
                    issue = "isolated", "bad_reference"
            source = identity("synthetic", item["key"], item["version"], h)
            db.sql(
                """INSERT INTO source_record VALUES(?,'synthetic',?,?,?,?,?,?, 'bundle',?,?,?) ON CONFLICT DO NOTHING""",
                source,
                item["key"],
                item["version"],
                h,
                item["number"],
                code,
                item["specialty"],
                item["publication"],
                item["institution"],
                item["grant"],
            )
            if issue:
                state, reason = issue
            else:
                state = "imported" if materialize(db, item, code, source) else "reused"
                members.add((source, code))
                reason = None if item.get("body", "").strip() else "missing_body"
            db.sql("INSERT INTO outcome VALUES(?,?,?,?)", batch, i + 1, source, state)
            if reason:
                db.sql("INSERT INTO exception_record VALUES(?,?,?)", batch, i + 1, reason)
        snapshot = identity("trial", batch)
        db.sql("""INSERT INTO snapshot VALUES(?,?,?,1,?,'trial',?,?,?,'unavailable','unavailable','unavailable')""", snapshot, batch, current(db), canonical(scope), batch, batch, batch)
        for source, code in sorted(members):
            db.sql("INSERT INTO member VALUES(?,?,?)", snapshot, source, code)
        result = reconcile(db, batch)
        # A filtered subset cannot replace the complete active scope.
        if result["eligible_for_activation"]:
            db.sql("""INSERT INTO active VALUES('synthetic',?) ON CONFLICT(domain) DO UPDATE SET snapshot_id=excluded.snapshot_id""", snapshot)
        return result


def reconcile(db, batch):
    meta = db.sql("""SELECT b.input_hash,b.record_count,s.id FROM batch b JOIN snapshot s ON s.batch_id=b.id WHERE b.id=?""", batch).fetchone()
    if not meta:
        raise ValueError("unknown batch")
    h, total, snapshot = meta
    counts = dict(imported=0, reused=0, isolated=0, outside=0)
    details = []
    for pos, key, state, reason in db.sql(
        """SELECT position,source_key,state,reason FROM outcome JOIN source_record ON source_id=id
        LEFT JOIN exception_record USING(batch_id,position) WHERE batch_id=? ORDER BY position""",
        batch,
    ):
        counts[state] += 1
        details.append(dict(position=pos, source_key=None if state == "outside" else key, state=state, reason=reason))
    targets = db.sql(
        """SELECT count(distinct number),count(distinct code),count(distinct document_id),
        count(distinct block_id),count(distinct row_id),count(*) FROM member JOIN mapping USING(source_id,code)
        JOIN edition USING(code) LEFT JOIN block ON block.id=block_id WHERE snapshot_id=?""",
        snapshot,
    ).fetchone()
    if sum(counts.values()) != total or [d["position"] for d in details] != list(range(1, total + 1)):
        raise RuntimeError("incomplete accounting")
    expected = db.sql("""SELECT count(distinct source_id) FROM outcome WHERE batch_id=? AND state IN ('imported','reused')""", batch).fetchone()[0]
    if targets[-1] != expected:
        raise RuntimeError("inconsistent member count")
    return dict(
        synthetic=True,
        complete=True,
        eligible_for_activation=bool(expected) and counts["outside"] == 0,
        batch=batch,
        input_hash=h,
        snapshot=snapshot,
        total=total,
        counts=counts,
        details=details,
        objects=dict(zip(("standards", "editions", "documents", "blocks", "rows"), targets[:-1], strict=True)),
        mappings=targets[-1],
    )


def lookup(db, scope, number, snapshot):
    if scope != SCOPE:
        return {"status": "forbidden"}
    code = normalize(number)
    if not PATTERN.fullmatch(code) and not re.fullmatch(r"GB(?:/T)?[1-9][0-9]*", code):
        raise ValueError("invalid number")
    db.check()
    if not db.sql("SELECT 1 FROM snapshot WHERE id=? AND visibility=? AND status='trial'", snapshot, canonical(scope)).fetchone():
        return {"status": "unavailable"}
    columns = ("code", "base", "document", "hash", "block", "line", "page", "precision", "body", "row_id", "fields", "source_system", "source_key", "source_version", "raw_hash", "original_number", "specialty", "grant_ref")
    results = []
    for record in db.sql(
        """SELECT e.code,e.base_code,d.id,d.original_hash,b.id,b.line_start,b.page,b.precision_kind,b.body,r.id,r.raw_fields,
           s.source_system,s.source_key,s.source_version,s.raw_hash,s.original_number,s.specialty,s.grant_ref
        FROM member m JOIN mapping a USING(source_id,code) JOIN source_record s ON s.id=m.source_id
        JOIN edition e ON e.code=m.code LEFT JOIN block b ON b.id=a.block_id LEFT JOIN document d ON d.id=b.document_id
        LEFT JOIN structured_row r ON r.id=a.row_id
        WHERE m.snapshot_id=? AND (e.number=? OR e.code=? OR e.base_code=?) AND s.institution=? AND s.grant_ref=? AND s.publication='published'
        ORDER BY e.code,s.source_key""",
        snapshot,
        code,
        code,
        code,
        *scope[1:],
    ):
        entry = dict(zip(columns, record, strict=True))
        if entry["fields"]:
            entry["fields"] = json.loads(entry["fields"])
        entry["gaps"] = [name for name in ("body", "fields") if not entry[name]]
        results.append(entry)
    status = "no_match" if not results else "incomplete" if any(r["gaps"] for r in results) else "ok"
    return dict(status=status, snapshot=snapshot, synthetic=True, results=results)
