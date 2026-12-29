"""Bounded K1B audit of the approved development sources. Never import originals."""

import hashlib
import json
import os
import re
import subprocess
from collections import Counter
from pathlib import Path

from app.flows.connectors import reports_library

ROOT = Path("D:/项目/reports")
DATA = ROOT / "data/development"
CODES = reports_library.CODES
MAPPINGS = {"GB/T 1596-2017": "mineral_admixture", "GB/T 1596-2017/XG1-2024": "municipal_engineering_materials", "GB 55008-2021": "rebar", "GB 50204-2015": "concrete_structure", "GB/T 50146-2014": "cement_concrete_mortar"}
LOOKUPS = {"indicator_link": "src_code", "indicator_norm_keys": "std_code", "equipment_lookup": "std_code", "test_steps_lookup": "std_code", "rounding_clause_rules": "standard_no"}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_bytes(path):
    if path.resolve() != path or not path.is_file():
        raise ValueError("unexpected file")
    return path.read_bytes()


def disk():
    root = DATA / "standards"
    result = {}
    for code, anchors in CODES.items():
        files = list((root / "source").glob(code.replace("/", "_") + " *.md"))
        entry = result[code] = dict(matches=len(files))
        if len(files) != 1:
            continue
        source = files[0]
        raw = file_bytes(source)
        text = raw.decode("utf-8-sig").replace("\x00", "�")
        entry.update(raw_hash=digest(raw), text_hash=digest(text.encode()), raw_lines=len(text.splitlines()))
        clean = root / "validated/clean" / source.name
        quality = root / "validated/quality" / (source.name + ".json")
        if not clean.is_file() or not quality.is_file():
            continue
        verified = file_bytes(clean)
        record = file_bytes(quality)
        summary = json.loads(record)["summary"]
        lines = verified.decode("utf-8-sig").splitlines()
        entry.update(
            clean_hash=digest(verified),
            quality_hash=digest(record),
            clean_lines=len(lines),
            raw_verified=summary.get("original_hash") == digest(raw),
            clean_verified=summary.get("cleaned_hash") == digest(verified),
            validated=summary.get("validated") is True,
            conflict=summary.get("conflict"),
            missing_technical=summary.get("missingTechnical"),
            anchors={str(n): digest(lines[n - 1].encode()) for n in anchors if n <= len(lines)},
        )
        if code == "GB/T 50146-2014":
            entry["boundary"] = locations(text, lines, ["4.2.3 对进场的粉煤灰", "4.2.3 本条主要对进场粉煤灰", "# 压型金属板工程应用技术规范", "# GB 50896-2013", "4.2.3 屋面及墙面"])
        if code == "GB/T 1596-2017":
            entry["amendment"] = locations(text, lines, ["# GB/T 1596—2017", "增加“6.6 铵离子", "增加“7.10 铵离子"])
            _, limit, method = entry["amendment"]["clean"]
            if limit and method:
                threshold = re.search(r"不大于\s*(\d+)\s*(mg/kg)", lines[limit - 1])
                reference = re.search(r"GB/T\s*\d+", lines[method - 1])
                if threshold and reference:
                    entry["ammonium_check"] = digest(("≤" + threshold[1] + threshold[2] + reference[0].replace(" ", "")).encode())
    return result


def locations(text, clean, markers):
    def find(rows):
        return [next((i for i, line in enumerate(rows, 1) if line.strip().startswith(marker)), None) for marker in markers]

    return dict(raw_lf=find(text.split("\n")), raw_splitlines=find(text.splitlines()), clean=find(clean))


def require_staging():
    if os.environ.get("FLOWS_ENV") != "dev" or os.environ.get("K1B_READ_SCOPE") != "cement-ash-stage":
        raise PermissionError("restricted development copy")


def library(*, stage=False):
    if stage:
        require_staging()
    name = "defly-development-api-1"
    labels = '{{index .Config.Labels "com.docker.compose.project"}} {{index .Config.Labels "com.docker.compose.service"}}'
    if subprocess.check_output(["docker", "inspect", "-f", labels, name], timeout=10).strip() != b"defly-development api":
        raise PermissionError
    script = Path(reports_library.__file__).read_bytes()
    args = ["docker", "exec", "-i", name, "python", "-B", "-"]
    if stage:
        args.append("--stage")
    run = subprocess.run(args, input=script, capture_output=True, timeout=90, check=True)
    return json.loads(run.stdout)


def standard(*, collect=None):
    if collect is not None:
        require_staging()
    import psycopg
    from psycopg import sql

    config = file_bytes(ROOT / "worktrees/dev/.env.dev").decode("utf-8-sig").splitlines()
    if [line for line in config if line.startswith("STD_HOST=")] != ["STD_HOST=host.docker.internal"] or [line for line in config if line.startswith("STD_PORT=")] != ["STD_PORT=5433"]:
        raise PermissionError
    with psycopg.connect(
        host="127.0.0.1",
        hostaddr="127.0.0.1",
        port=5433,
        dbname="report_std",
        user="std_app_ro",
        password=file_bytes(DATA / "secrets/std-ro.secret").decode().strip(),
        connect_timeout=4,
        options="-c default_transaction_read_only=on -c statement_timeout=30000 -c search_path=pg_catalog",
    ) as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        db, user, mode, stamp = c.execute("SELECT current_database(),current_user,current_setting('transaction_read_only'),transaction_timestamp()::text").fetchone()
        if (db, user, mode) != ("report_std", "std_app_ro", "on"):
            raise PermissionError
        codes = list(CODES)
        if collect is not None:
            for table in ("standard_master", "standard_version", "standard_table_ref"):
                query = sql.SQL("SELECT to_jsonb(t)::text FROM std.{} t WHERE std_code=ANY(%s)").format(sql.Identifier(table))
                collect("registry", "std." + table, [row for (row,) in c.execute(query, (codes,))])
        assets = {code: dict(master=0, versions=[], tables=[]) for code in codes}
        for code, n in c.execute("SELECT std_code,count(*) FROM std.standard_master WHERE std_code=ANY(%s) GROUP BY 1", (codes,)):
            assets[code]["master"] = n
        for code, date, prior, current in c.execute("SELECT std_code,implement_date::text,replaced_code,is_current FROM std.standard_version WHERE std_code=ANY(%s) ORDER BY 1,2", (codes,)):
            assets[code]["versions"].append(dict(effective=date, prior=prior, current=current))
        for code, schema, table, exists in c.execute("SELECT std_code,table_schema,table_name,table_exists FROM std.standard_table_ref WHERE std_code=ANY(%s) ORDER BY 1,2,3", (codes,)):
            item = dict(allowed=schema == MAPPINGS.get(code, "cement") and table == code and exists)
            assets[code]["tables"].append(item)
            if not item["allowed"]:
                continue
            relation = sql.Identifier(schema, table)
            if c.execute("SELECT has_table_privilege(current_user,%s,'INSERT,UPDATE,DELETE,TRUNCATE')", (relation.as_string(c),)).fetchone()[0]:
                raise PermissionError
            hashes = []
            references = set()
            indicators = {}
            originals = []
            with c.cursor(name="k1b_rows") as cursor:
                cursor.execute(sql.SQL("SELECT to_jsonb(t)::text FROM {} t").format(relation))
                while rows := cursor.fetchmany(128):
                    for (row,) in rows:
                        if collect is not None:
                            originals.append(row)
                        hashes.append(digest(row.encode()))
                        if code in ("GB 175-2023", "GB/T 1596-2017", "GB/T 1596-2017/XG1-2024"):
                            value = json.loads(row)
                            if code.endswith("/XG1-2024") and value.get("indicator_name") == "铵离子含量":
                                fact = "".join(str(value.get(key)) for key in ("indicator_value", "unit", "test_standard"))
                                item.setdefault("ammonium_checks", []).append(digest(fact.replace(" ", "").encode()))
                            ref = value.get("test_standard")
                            if ref and ref.startswith("GB"):
                                references.add(ref)
                            for label in ("铵离子", "细度", "安定性", "强度", "凝结时间"):
                                if label in str(value.get("indicator_name")):
                                    indicators.setdefault(label, []).append(hashes[-1])
            item.update(specialty=schema, rows=len(hashes), row_hashes=sorted(hashes), unique_contents=len(set(hashes)))
            if collect is not None:
                collect("structured", schema + "." + table, originals)
            item.update(references=sorted(references), indicator_hashes={k: sorted(v) for k, v in indicators.items()})
        lookups = {}
        for table, col in LOOKUPS.items():
            if collect is not None:
                query = sql.SQL("SELECT to_jsonb(t)::text FROM std.{} t WHERE {}=ANY(%s)").format(sql.Identifier(table), sql.Identifier(col))
                with c.cursor(name="k1b_aux") as cursor:
                    cursor.execute(query, (codes,))
                    rows = [row for (row,) in cursor]
                collect("lookups", "std." + table, rows)
                lookups[table] = dict(Counter(json.loads(row)[col] for row in rows))
                continue
            query = sql.SQL("SELECT {},count(*) FROM std.{} WHERE {}=ANY(%s) GROUP BY 1").format(sql.Identifier(col), sql.Identifier(table), sql.Identifier(col))
            lookups[table] = dict(c.execute(query, (codes,)).fetchall())
        c.rollback()
    return dict(read_only=True, stamp=stamp, assets=assets, lookups=lookups)


def capture():
    if os.environ.get("FLOWS_ENV") != "dev" or os.environ.get("K1B_READ_SCOPE") != "cement-ash-audit":
        raise PermissionError
    return dict(standard=standard(), disk=disk(), library=library())
