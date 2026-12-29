"""Read-only K1B evidence. No publication or trial snapshot writes."""

import json
import sys
from collections import Counter
from datetime import UTC, datetime

from app.flows.connectors.reports_audit import CODES, capture, digest


def fingerprint(value):
    return digest(json.dumps(value, sort_keys=True, ensure_ascii=False).encode())


def compare(data):
    results = {}
    totals = Counter()
    specialties = Counter()
    refs = set()
    for code, anchors in CODES.items():
        record = data["standard"]["assets"][code]
        disk = data["disk"][code]
        documents = data["library"]["documents"][code]
        published = [d for d in documents if d["published"] and d["code_matches"]]
        tables = record["tables"]
        rows = sum(t.get("rows", 0) for t in tables)
        for t in tables:
            if t["allowed"]:
                specialties[t["specialty"]] += t["rows"]
                refs.update(t["references"])
        flags = dict(registry=record["master"] == len(record["versions"]) == 1, structured=len(tables) == 1 and rows > 0, original=disk["matches"] == 1, body=len(published) == 1)
        gaps = ["missing_or_ambiguous_" + name for name, present in flags.items() if not present]
        if flags["original"]:
            if not all(disk.get(k) for k in ("validated", "raw_verified", "clean_verified")) or disk.get("conflict") is not False:
                gaps.append("quality_mismatch")
            if disk.get("missing_technical"):
                gaps.append("missing_technical_images")
        if code == "GB/T 50146-2014":
            gaps.append("foreign_content_review")
        if code.endswith("/XG1-2024"):
            gaps.append("verify_embedded_amendment")
        if flags["body"]:
            doc = published[0]
            if doc["blocks"] != doc["declared"] or doc["bad_bounds"] or doc["content_mismatches"] or not doc["blocks"]:
                gaps.append("block_mismatch")
            if doc["original_hash"] != disk.get("text_hash") or doc["clean_hash"] != disk.get("clean_hash") or doc["id_hash"] != digest(disk.get("raw_hash", "").encode()):
                gaps.append("document_mismatch")
            for n in anchors:
                hits = doc["anchors"].get(str(n), [])
                if len(hits) != 1 or not hits[0]["line_in_block"]:
                    gaps.append(f"unverified_line_{n}")
        totals.update(flags)
        totals["intersection"] += all(flags.values())
        totals["rows"] += rows
        results[code] = dict(**flags, rows=rows, gaps=gaps)
    families = {code.rsplit("-", 1)[0] for code in CODES if "/XG" not in code}
    base = "GB/T 1596-2017"
    check = data["disk"][base].get("ammonium_check")
    candidate = [h for t in data["standard"]["assets"][base + "/XG1-2024"]["tables"] for h in t.get("ammonium_checks", [])]
    match = bool(check and candidate == [check] and not results[base]["gaps"])
    return dict(versions=results, totals=totals, rows_by_specialty=specialties, unresolved_references=sorted(refs - families), ammonium_limit_unit_method_match=match)


def audit(read=capture):
    stamps = []
    for phase in ("capture", "recheck"):
        start = datetime.now(UTC).isoformat()
        evidence = read()
        if not all(evidence[key]["read_only"] is True for key in ("standard", "library")):
            raise PermissionError
        stamps.append(dict(start=start, standard=evidence["standard"].pop("stamp"), library=evidence["library"].pop("stamp"), end=datetime.now(UTC).isoformat()))
        signature = fingerprint(evidence)
        if phase == "capture":
            expected = signature
        elif expected != signature:
            return dict(complete=False, reason="source_changed", restart=True, stamps=stamps)
    return dict(complete=True, source_hash=signature, stamps=stamps, coverage=compare(evidence), evidence=evidence)


if __name__ == "__main__":
    try:
        report = audit()
    except Exception as error:
        report = dict(complete=False, reason=type(error).__name__, sqlstate=getattr(error, "sqlstate", None), restart=True, unchecked="entire_scope")
    print(json.dumps(report, sort_keys=True, ensure_ascii=False))
    sys.exit(0 if report["complete"] else 2)
