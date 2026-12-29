"""Reports development API stdin helper. Metadata by default, scoped export by private pipe."""

import hashlib
import json
import sys
from pathlib import Path

# Business examples and the exact method versions found via the two product tables.
CODES = {
    "GB 175-2023": [250, 291],
    "GB/T 1596-2017": [149, 151, 453, 467, 473],
    "GB/T 1596-2017/XG1-2024": [],
    "GB 55008-2021": [219],
    "GB 50204-2015": [1000, 1014],
    "GB 50666-2011": [1293],
    "GB/T 50146-2014": [429, 475, 859],
    "GB 6566-2010": [],
    "GB/T 1345-2005": [],
    "GB/T 1345-2026": [],
    "GB/T 1346-2024": [],
    "GB/T 176-2025": [],
    "GB/T 17671-2021": [],
    "GB/T 2419-2005": [],
    "GB/T 750-2024": [],
    "GB/T 8074-2008": [],
    "GB/T 12573-2008": [],
}


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def inspect_library(export=None):
    import psycopg2

    conn = psycopg2.connect(
        host="postgres", dbname="defly_review", user="defly", password=Path("/run/secrets/pg").read_text().strip(), connect_timeout=4, options="-c default_transaction_read_only=on -c search_path=pg_catalog -c statement_timeout=15000"
    )
    try:
        conn.set_session(readonly=True, isolation_level="REPEATABLE READ")
        q = conn.cursor()
        q.execute("SELECT current_database(),current_user,current_setting('transaction_read_only'),transaction_timestamp()::text")
        db, user, mode, stamp = q.fetchone()
        if (db, user, mode) != ("defly_review", "defly", "on"):
            raise PermissionError
        result = {}
        for code, anchors in CODES.items():
            q.execute(
                """SELECT id,code,state,count,original,clean,name,created FROM public.metra_library_documents_v2
                         WHERE code=ANY(%s) OR starts_with(name,%s) ORDER BY id LIMIT 51""",
                ([code, code.replace(" ", "")], code.replace("/", "_") + " "),
            )
            docs = q.fetchall()
            if len(docs) > 50:
                raise ValueError
            result[code] = []
            for doc, actual, state, count, original, clean, name, created in docs:
                entry = dict(id_hash=sha(doc), code_matches=actual.replace(" ", "") == code.replace(" ", ""), published=state == "已发布", declared=count)
                result[code].append(entry)
                if not entry["published"] or not entry["code_matches"]:
                    continue
                if export is not None:
                    if code in export:
                        raise ValueError("conflicting publications")
                    export[code] = dict(document=dict(id=doc, code=actual, state=state, count=count, original=original, clean=clean, name=name, created=created), blocks=[])
                lines = clean.splitlines()
                entry.update(original_hash=sha(original), clean_hash=sha(clean), lines=len(lines), anchors={}, blocks=0, bad_bounds=0, foreign_blocks=0, content_mismatches=0)
                q.execute(
                    """SELECT id,number,first,last,text,heading,embedded FROM public.metra_library_blocks_v2
                             WHERE doc=%s ORDER BY number,id""",
                    (doc,),
                )
                hashes = []
                while batch := q.fetchmany(100):
                    for key, number, first, last, text, heading, embedded in batch:
                        if export is not None:
                            if number != len(export[code]["blocks"]) or doc != export[code]["document"]["id"]:
                                raise ValueError
                            export[code]["blocks"].append(dict(id=key, doc=doc, number=number, first=first, last=last, text=text, heading=heading, embedded=embedded))
                        entry["blocks"] += 1
                        hashes.append([sha(key), number, first, last, sha(text)])
                        if not 1 <= first <= last <= len(lines):
                            entry["bad_bounds"] += 1
                            continue
                        if code == "GB/T 50146-2014" and last >= 1193:
                            entry["foreign_blocks"] += 1
                            continue
                        if text != "\n".join(lines[first - 1 : last]).strip():
                            entry["content_mismatches"] += 1
                        for line in anchors:
                            if first <= line <= last:
                                entry["anchors"].setdefault(str(line), []).append(dict(number=number, first=first, last=last, block_hash=sha(text), line_in_block=bool(lines[line - 1].strip()) and lines[line - 1].strip() in text))
                entry["block_manifest"] = sha(json.dumps(hashes))
        return dict(read_only=True, stamp=stamp, documents=result)
    finally:
        conn.rollback()
        conn.close()


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--stage"] and not sys.stdout.isatty():
            records = {}
            metadata = inspect_library(records)
            print(json.dumps(dict(metadata=metadata, records=records)))
        else:
            print(json.dumps(inspect_library()))
    except Exception as exc:
        sys.exit(type(exc).__name__)
