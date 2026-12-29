"""K1B synthetic projection and failure cases. No reports connection."""

import os
import unittest
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.flows.connectors.projected import projection, reader
from app.flows.connectors.reports_audit import capture, locations
from app.flows.connectors.synthetic import canonical, digest
from app.flows.detection.inventory import rehearse
from app.flows.detection.knowledge import SCOPE, current, lookup
from app.flows.detection.recovery import CEMENT, disposition, table_rows
from app.flows.detection.schema import offline, postgres
from app.flows.detection.source_check import audit
from app.flows.detection.transfer import main, safe_path, stage, verify


def sample():
    records = []
    for number, channel, specialty in (("GB 175-2023", "cement", "水泥"), ("GB/T 1596-2017", "mineral_admixture", "粉煤灰"), ("GB/T 1596-2017/XG1-2024", "municipal_engineering_materials", "粉煤灰"), ("GB 50204-2015", "cement", "引用样例")):
        common = dict(number=number, specialty=specialty, version="v1", synthetic=True, institution="lab-a", grant="synthetic-only")
        body = "演练文本 " + number
        sha = digest(body.encode())
        amendment = "XG" in number

        def add(source, **fields):
            records.append(dict(common, channel=source, key=str(90071992547409931234 + len(records)), **fields))

        add("std.standard_version", publication="published", base="GB/T1596-2017" if amendment else None)
        add("source", publication="published", text=body)
        add(channel, publication="published", original_hash=sha, fields={"condition": "模拟条件", "unit": "%", "note": "模拟表注"})
        for form in ("appendix", "independent") if amendment else ("main",):
            add("metra_library_documents_v2", publication="published", line=1, form=form, text=body, original_hash=sha)
    return records


def memory(records):
    @contextmanager
    def source():
        yield len(records), lambda cursor, size: list(enumerate(records, 1))[cursor : cursor + size]

    return source


class Inventory(unittest.TestCase):
    def test_B2_recover_only_identified_table(self):
        self.assertEqual(disposition(dict(code=CEMENT, line=255)), "recovered_table_5")
        self.assertEqual(disposition(dict(code=CEMENT, line=163)), "promotional_context")
        self.assertEqual(disposition(dict(code="GB/T 50146-2014", line=1193)), "foreign_boundary")
        self.assertEqual(disposition(dict(code="GB/T 1346-2024", line=255)), "needs_matching_source")

    def test_B2_table_span_alignment(self):
        html = '<table><tr><td rowspan="2">grade</td></tr><tr></tr>'
        for grade in range(1, 5):
            html += f'<tr><td>{grade}</td><td>≥1.0</td><td rowspan="2">≥2.0</td><td>≥3.0</td><td rowspan="2">≥4.0</td></tr><tr><td>{grade}R</td><td>≥1.5</td><td>≥3.5</td></tr>'
        self.assertEqual(table_rows(html + "</table>")[-1], ["4R", "≥1.5", "≥2.0", "≥3.5", "≥4.0"])
        with self.assertRaises(ValueError):
            table_rows(html.replace("4R", "5R"))
        with self.assertRaises(ValueError):
            table_rows(html.replace('rowspan="2"', 'rowspan="3"'))

    def test_transfer_guard_and_paths(self):
        with patch.dict(os.environ, FLOWS_ENV="prod", K1B_READ_SCOPE="cement-ash-stage"), self.assertRaises(PermissionError):
            main()
        for path in ("../../prod", "/other", "C:/prod", "images/../data", "images/abc:stream", "bad\\file"):
            with self.assertRaises(ValueError):
                safe_path(Path.cwd(), path)

    def test_transfer_atomic_restart_and_tamper(self):
        def sample_copy(data=b"{}\n"):
            name = "registry/test.jsonl"
            entry = dict(sha256=digest(data), bytes=len(data), records=1)
            manifest = dict(state="restricted_staging", published=False, files={name: entry}, coverage={}, missing_images=[], source_hash=digest(data))
            return manifest, {name: data}, {}

        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            reads = iter([sample_copy(), sample_copy(b"[]\n")])
            with self.assertRaisesRegex(ValueError, "source changed"):
                stage(root, lambda: next(reads), root)
            self.assertEqual(list(root.iterdir()), [])
            first = stage(root, sample_copy, root)
            self.assertFalse(first["reused"])
            self.assertTrue(stage(root, sample_copy, root)["reused"])
            target = root / first["folder"]
            (target / "registry/test.jsonl").write_bytes(b"broken")
            with self.assertRaisesRegex(ValueError, "file mismatch"):
                verify(target, first["batch"])
            with self.assertRaisesRegex(ValueError, "file mismatch"):
                stage(root, sample_copy, root)
            self.assertEqual((target / "registry/test.jsonl").read_bytes(), b"broken")

    def test_real_audit_requires_explicit_scope(self):
        for env, approval in (("prod", "cement-ash-audit"), ("dev", "")):
            with patch.dict(os.environ, FLOWS_ENV=env, K1B_READ_SCOPE=approval), self.assertRaises(PermissionError):
                capture()

    def test_audit_rejects_drift_and_writeable_session(self):
        def fixture(n):
            return {"standard": {"stamp": n, "read_only": True}, "library": {"stamp": n, "read_only": True}, "disk": {"hash": n}}

        reads = iter([fixture(1), fixture(2)])
        failure = audit(lambda: next(reads))
        self.assertEqual(failure["reason"], "source_changed")
        self.assertNotIn("evidence", failure)
        bad = fixture(1)
        bad["library"]["read_only"] = False
        with self.assertRaises(PermissionError):
            audit(lambda: bad)

    def test_boundary_line_coordinates(self):
        text = "a\r\r\nsection\r\r\nforeign"
        result = locations(text, text.splitlines(), ["section", "foreign", "absent"])
        self.assertEqual(result["raw_lf"], [2, 3, None])
        self.assertEqual(result["raw_splitlines"], [3, 5, None])
        self.assertEqual(result["clean"], [3, 5, None])

    def test_B2_specialty_and_publication_before_activation(self):
        with offline() as db:
            snap = rehearse(db, source=memory(sample()))["trial"]["snapshot"]
            for i, field, value, reason in (
                (12, "specialty", "cement", "specialty_mismatch"),
                (10, "publication", "draft", "unpublished_structured"),
                (10, "publication", None, "unpublished_structured"),
                (9, "publication", "draft", "unpublished_original"),
            ):
                with self.subTest(index=i, value=value):
                    records = sample()
                    if value is None:
                        del records[i][field]
                    else:
                        records[i][field] = value
                    result = rehearse(db, source=memory(records))
                    self.assertFalse(result["complete"])
                    self.assertIn(reason, result["gaps"]["GB/T1596-2017/XG1-2024"])
                    self.assertNotIn("trial", result)
                    self.assertEqual(current(db), snap)
            self.assertEqual(rehearse(db, source=memory(sample()))["trial"]["snapshot"], snap)

    def test_B1_four_sides_and_coverage(self):
        with offline() as db:
            result = rehearse(db, source=memory(sample()), page_size=2)
            self.assertTrue(result["complete"])
            self.assertEqual(result["total"], 17)
            self.assertEqual(sum(entry["count"] for entry in result["inventory"]), 17)
            self.assertEqual(len(result["intersection"]), 4)
            prior = current(db)
            for i, side in enumerate(("registry", "original", "structured", "body")):
                records = sample()
                records.pop(i)
                report = rehearse(db, source=memory(records))
                self.assertEqual(report["gaps"]["GB175-2023"], ["missing_" + side])
                self.assertNotIn("trial", report)
                self.assertEqual(current(db), prior)

    def test_B1_B3_missing_whole_version_or_scope_change(self):
        with offline() as db:
            prior = rehearse(db, source=memory(sample()))["trial"]["snapshot"]
            missing = rehearse(db, source=memory(sample()[4:]))
            self.assertEqual(len(missing["gaps"]["GB175-2023"]), 4)
            for field in ("institution", "grant"):
                records = sample()
                records[0][field] = "changed"
                self.assertEqual(rehearse(db, source=memory(records))["reason"], "scope_mismatch")
            self.assertEqual(current(db), prior)

    def test_B2_X1_bad_relationships(self):
        with offline() as db:
            for index, changes, reason in (
                (3, dict(publication="draft"), "unpublished_body"),
                (3, dict(line=0), "bad_block"),
                (12, dict(text="冲突"), "bad_block"),
                (8, dict(base="GB175-2023"), "bad_base"),
                (10, dict(original_hash="wrong"), "bad_row"),
            ):
                records = sample()
                records[index].update(changes)
                report = rehearse(db, source=memory(records))
                self.assertFalse(report["complete"])
                self.assertIn(reason, sum(report["gaps"].values(), []))
                self.assertIsNone(current(db))

    def test_B3_disconnect_timeout_and_restart(self):
        with offline() as db:
            for failure in (TimeoutError, ConnectionError):

                @contextmanager
                def fault():
                    def page(cursor, size):
                        if cursor:
                            raise failure
                        return [(1, sample()[0])]

                    yield 17, page

                report = rehearse(db, source=fault, page_size=1)
                self.assertEqual(report["reason"], failure.__name__)
                self.assertEqual(report["last_key"], 1)
                self.assertIsNone(current(db))
            self.assertTrue(rehearse(db, source=memory(sample()))["complete"])

    def test_B3_short_page_and_bad_source(self):
        @contextmanager
        def short():
            yield 17, lambda cursor, size: []

        with offline() as db:
            self.assertEqual(rehearse(db, source=short)["reason"], "count_changed")
            for change in ({"synthetic": False}, {"channel": "outside"}):
                records = sample()
                records[0].update(change)
                self.assertEqual(rehearse(db, source=memory(records))["reason"], "invalid_projection")
            self.assertIsNone(current(db))


@unittest.skipUnless(os.getenv("K1B_TEST_PG") == "1", "requires isolated rehearsal database")
class Projection(unittest.TestCase):
    def test_B1_B2_B3_readonly_drift_restart_and_trace(self):
        import psycopg

        with postgres() as db, psycopg.connect(host="127.0.0.1", hostaddr="127.0.0.1", port=int(os.environ["K1A_PORT"]), dbname="flows_dev_synthetic", user="k1b_seed", password=os.environ["K1B_SEED_PASSWORD"], autocommit=True) as seed:
            self.assertFalse(db.sql("SELECT has_schema_privilege(current_user,'k1b_sample','USAGE')").fetchone()[0])
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                db.sql("UPDATE k1b_sample.assets SET payload=payload WHERE false")
            with seed.transaction():
                for key, item in enumerate(sample(), 1):
                    seed.execute("INSERT INTO k1b_sample.assets VALUES(%s,'lab-a','synthetic-only',true,%s::jsonb)", (key, canonical(item)))
                seed.execute("""INSERT INTO k1b_sample.assets VALUES(18,'lab-b','synthetic-only',true,'{}'),(19,'lab-a','revoked',true,'{}'),(20,'lab-a','synthetic-only',false,'{}')""")
            with reader() as conn:
                self.assertEqual(conn.execute("SELECT count(*) FROM k1b_sample.assets").fetchone(), (17,))
                self.assertEqual(conn.execute("SHOW transaction_read_only").fetchone(), ("on",))
                self.assertFalse(conn.execute("SELECT has_database_privilege(current_user,current_database(),'CREATE')").fetchone()[0])
                with self.assertRaises((psycopg.errors.InsufficientPrivilege, psycopg.errors.ReadOnlySqlTransaction)):
                    conn.execute("DELETE FROM k1b_sample.assets WHERE false")

            with db.conn.transaction(force_rollback=True):
                # Separate committed writer is needed to cross the repeatable-read boundary.
                db.migrate("up")

                @contextmanager
                def changing():
                    with projection() as read:
                        yield read
                    seed.execute("""UPDATE k1b_sample.assets SET payload=jsonb_set(payload,'{version}','"v2"') WHERE sequence_id=1""")

                failed = rehearse(db, source=changing, page_size=2)
                self.assertEqual(failed["reason"], "source_changed")
                self.assertIsNone(current(db))
                report = rehearse(db, page_size=2)
                self.assertTrue(report["complete"])
                self.assertEqual(report["total"], 17)
                self.assertEqual(report["trial"]["mappings"], 4)
                snap = current(db)
                ash = lookup(db, SCOPE, "GB/T1596", snap)["results"]
                self.assertEqual(len(ash), 2)
                self.assertEqual(ash[1]["base"], ash[0]["code"])
                self.assertEqual(len(ash[1]["fields"]["sources"]), 5)
                cement = lookup(db, SCOPE, "GB175", snap)["results"][0]
                self.assertEqual(cement["fields"]["sources"][0]["version"], "v2")
                self.assertEqual(cement["fields"]["sources"][0]["key"], "90071992547409931234")
                self.assertEqual(rehearse(db, page_size=5)["trial"], report["trial"])
                rejected = []
                for key, field, value, reason in ((13, "specialty", "cement", "specialty_mismatch"), (11, "publication", "draft", "unpublished_structured")):
                    item = sample()[key - 1]
                    seed.execute("UPDATE k1b_sample.assets SET payload=%s::jsonb WHERE sequence_id=%s", (canonical({**item, field: value}), key))
                    result = rehearse(db, page_size=2)
                    self.assertFalse(result["complete"])
                    self.assertIn(reason, result["gaps"][ash[1]["code"]])
                    rejected.append(result["gaps"])
                    self.assertEqual(current(db), snap)
                    self.assertEqual(lookup(db, SCOPE, "GB/T1596", current(db))["results"], ash)
                    seed.execute("UPDATE k1b_sample.assets SET payload=%s::jsonb WHERE sequence_id=%s", (canonical(item), key))
                    self.assertEqual(rehearse(db)["trial"], report["trial"])
                seed.execute("""UPDATE k1b_sample.assets SET payload=jsonb_set(payload,'{version}','"v2"') WHERE sequence_id=13""")
                revised = rehearse(db)
                self.assertTrue(revised["complete"])
                self.assertNotEqual(current(db), snap)
                new = lookup(db, SCOPE, "GB/T1596", current(db))["results"]
                self.assertEqual([entry["code"] for entry in new], [entry["code"] for entry in ash])
                self.assertEqual(new[1]["block"], ash[1]["block"])
                self.assertEqual({s["form"]: s["version"] for s in new[1]["fields"]["sources"] if s["form"]}, {"appendix": "v1", "independent": "v2"})
                self.assertEqual(lookup(db, SCOPE, "GB/T1596", snap)["results"], ash)
                if os.getenv("K1B_EVIDENCE"):
                    path = Path(os.environ["K1B_EVIDENCE"])
                    for name, data in (("inventory", report), ("drift", failed), ("trace", dict(ash=ash, cement=cement)), ("restart", dict(rejected=rejected, revised=revised))):
                        (path / (name + ".json")).write_text(canonical(data) + "\n", encoding="utf-8")
