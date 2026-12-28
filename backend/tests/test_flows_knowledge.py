"""Run identical acceptance checks offline and on an explicitly enabled blank rehearsal database."""

import json
import os
import unittest
from contextlib import ExitStack
from unittest.mock import patch

from app.flows.connectors.synthetic import SAMPLE, canonical, read_sample
from app.flows.detection import knowledge, schema
from app.flows.detection.knowledge import SCOPE, current, ingest, lookup


def changed(data, **fields):
    lines = data.splitlines()
    lines[4] = canonical({**json.loads(lines[4]), **fields}).encode()
    return b"\n".join(lines)


def sizes(db):
    return {table: db.sql(f"SELECT count(*) FROM {table}").fetchone()[0] for table in schema.TABLES}


class Offline(unittest.TestCase):
    pg = False

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.data = read_sample(SAMPLE)
        self.authorized = b"\n".join(line for line in self.data.splitlines() if json.loads(line)["institution"] == SCOPE[1])
        if self.pg:
            import psycopg

            self.error = psycopg.Error
            self.db = stack.enter_context(schema.postgres())
            stack.enter_context(self.db.conn.transaction(force_rollback=True))
            self.assertIsNone(self.db.sql("SELECT to_regnamespace('flows_knowledge')").fetchone()[0])
            self.db.migrate("up")
        else:
            self.error = schema.sqlite3.Error
            self.db = stack.enter_context(schema.offline())

    def test_A1_migration_failure_and_constraints(self):
        db = self.db
        db.migrate("up")
        db.migrate("down")
        with self.assertRaises(self.error), db.atomic():
            db.check()
        with patch.object(schema, "DDL", schema.DDL + "INVALID SQL;"):
            with self.assertRaises(self.error):
                db.migrate("up")
        db.migrate("up")
        with self.assertRaises(self.error), db.atomic():
            db.sql("INSERT INTO edition VALUES('bad','missing',2000,'',NULL)")
        ingest(db, self.data, SCOPE)
        with self.assertRaises(self.error), db.atomic():
            db.sql("INSERT INTO edition VALUES('other','GB175',2023,'',NULL)")
        with self.assertRaises(self.error), db.atomic():
            db.sql("""INSERT INTO source_record SELECT 'other',source_system,source_key,source_version,raw_hash,original_number,
                code,specialty,kind,publication,institution,grant_ref FROM source_record LIMIT 1""")
        with self.assertRaisesRegex(RuntimeError, "nonempty"):
            db.migrate("down")
        with db.atomic():
            db.sql("DROP TABLE active")
        with self.assertRaises(self.error):
            ingest(db, self.data, SCOPE)

    def test_A1_C2_F2_trace(self):
        snap = ingest(self.db, self.data, SCOPE)["snapshot"]
        with self.db.atomic():

            def query(code):
                return lookup(self.db, SCOPE, code, snap)

            result = query("gb 175—2023")
            self.assertEqual(result["status"], "ok")
            record = result["results"][0]
            self.assertEqual(record["source_key"], "90071992547409931234")
            self.assertEqual(record["grant_ref"], SCOPE[2])
            self.assertEqual(record["hash"], knowledge.digest(record["body"].encode()))
            self.assertEqual((record["line"], record["page"]), (1, None))
            self.assertEqual(len(query("GB175")["results"]), 3)
            self.assertEqual(query("GB1")["status"], "no_match")
            self.assertEqual(lookup(self.db, SCOPE, "GB175", "absent")["status"], "unavailable")
            main, xg = query("GB/T 1596-2017")["results"]
            self.assertEqual(xg["base"], main["code"])
            self.assertEqual(query("GB/T1596-2017/XG1-2024")["results"], [xg])

    def test_A2_X2_immutable(self):
        db = self.db
        first = ingest(db, self.authorized, SCOPE)
        before = sizes(db)
        self.assertEqual(ingest(db, self.authorized, SCOPE), first)
        self.assertEqual(sizes(db), before)
        second = ingest(db, changed(self.authorized, row={"item": "updated"}), SCOPE)
        after = sizes(db)
        for table in ("source_record", "mapping", "structured_row", "snapshot", "batch"):
            self.assertEqual(after[table], before[table] + 1)
        for table in ("standard", "edition", "document", "block"):
            self.assertEqual(after[table], before[table])
        self.assertEqual(second["counts"]["imported"], 1)
        self.assertEqual(ingest(db, self.authorized, SCOPE), first)
        self.assertEqual(current(db), second["snapshot"])
        old, new = [lookup(db, SCOPE, "GB/T1596", r["snapshot"])["results"][0] for r in (first, second)]
        self.assertEqual(old["fields"]["item"], "模拟项乙")
        self.assertEqual(new["fields"]["item"], "updated")
        self.assertEqual(old["block"], new["block"])

    def test_A3_X1_accounting(self):
        report = ingest(self.db, self.data, SCOPE)
        self.assertFalse(report["eligible_for_activation"])
        self.assertIsNone(current(self.db))
        self.assertEqual(report["counts"], dict(imported=5, reused=1, isolated=3, outside=1))
        self.assertEqual(sum(report["counts"].values()), len(self.data.splitlines()))
        self.assertEqual(report["mappings"], 5)
        self.assertEqual(report["objects"], dict(standards=2, editions=4, documents=3, blocks=3, rows=4))
        self.assertEqual([r["reason"] for r in report["details"] if r["reason"]], ["missing_body", "bad_reference", "unpublished", "scope", "missing_body"])
        old = lookup(self.db, SCOPE, "GB175-2007", report["snapshot"])
        self.assertEqual(old["status"], "incomplete")
        self.assertIsNone(old["results"][0]["body"])
        ash = lookup(self.db, SCOPE, "GB/T1596", report["snapshot"])
        self.assertEqual([r["source_key"] for r in ash["results"]], ["ash", "xg"])
        active = ingest(self.db, self.authorized, SCOPE)["snapshot"]
        self.assertEqual(current(self.db), active)
        for malformed in (b"{", b"\xff", b'{"synthetic":false}', b'{"synthetic":true,"synthetic":true}'):
            error = ingest(self.db, self.data.rstrip() + b"\n" + malformed + b"\n{}", SCOPE)
            self.assertFalse(error["complete"])
            self.assertEqual(sum(error["counts"].values()), 10)
            self.assertFalse(error["committed"])
            self.assertEqual(error["unchecked_lines"], [11, 12])
            self.assertEqual(error["failed_line"], 11)
            self.assertEqual(current(self.db), active)

    def test_A3_X1_body_only_conflict_and_missing_base(self):
        db = self.db
        report = ingest(db, changed(self.authorized, row={}), SCOPE)
        ash = lookup(db, SCOPE, "GB/T1596", report["snapshot"])
        self.assertEqual(ash["results"][0]["gaps"], ["fields"])
        self.assertEqual(ash["status"], "incomplete")
        lines = self.authorized.splitlines()
        conflict = changed(self.authorized, body="different").splitlines()[4]
        rejected = ingest(db, b"\n".join([lines[3], lines[4], conflict]), SCOPE)
        self.assertEqual([r["reason"] for r in rejected["details"]], ["bad_reference", "ambiguous_key", "ambiguous_key"])
        self.assertEqual(current(db), report["snapshot"])

    def test_A4_mixed_scope_preserves_active_members(self):
        db = self.db
        snap = ingest(db, self.authorized, SCOPE)["snapshot"]
        self.assertEqual(current(db), snap)
        prior = lookup(db, SCOPE, "GB/T1596", snap)
        self.assertEqual(len(prior["results"]), 2)
        for data in (self.data, changed(self.data, institution="lab-b"), changed(self.authorized, grant="revoked")):
            report = ingest(db, data, SCOPE)
            self.assertGreater(report["mappings"], 0)
            self.assertGreater(report["counts"]["outside"], 0)
            self.assertFalse(report["eligible_for_activation"])
            self.assertEqual(report, knowledge.reconcile(db, report["batch"]))
            self.assertEqual(sum(report["counts"].values()), len(data.splitlines()))
            self.assertEqual(len(report["details"]), len(data.splitlines()))
            self.assertEqual(current(db), snap)
            self.assertEqual(lookup(db, SCOPE, "GB/T1596", current(db)), prior)
            self.assertEqual(ingest(db, data, SCOPE), report)
            self.assertEqual(current(db), snap)

    def test_A4_X2_guards_and_interruption(self):
        db = self.db
        snap = ingest(db, self.authorized, SCOPE)["snapshot"]
        before = sizes(db)
        for scope in (("prod", *SCOPE[1:]), ("dev", "lab-b", SCOPE[2]), ("dev", "lab-a", "revoked")):
            with self.assertRaises(PermissionError):
                ingest(db, self.authorized, scope)
            self.assertEqual(lookup(db, scope, "GB175", snap), {"status": "forbidden"})
        for path in ("../" + SAMPLE, "C:/prod", "https://invalid"):
            with self.assertRaises(PermissionError):
                read_sample(path)
        with patch.dict(os.environ, FLOWS_ENV="prod"), self.assertRaises(PermissionError), schema.postgres():
            self.fail("unexpected connection")
        original = db.sql

        def interrupt(sql, *args):
            cursor = original(sql, *args)
            if sql.startswith("INSERT INTO active"):
                self.assertNotEqual(current(db), snap)
                raise KeyboardInterrupt
            return cursor

        with patch.object(db, "sql", interrupt), self.assertRaises(KeyboardInterrupt):
            ingest(db, changed(self.authorized, body="interrupted"), SCOPE)
        self.assertEqual(sizes(db), before)
        self.assertEqual(current(db), snap)
        self.assertNotEqual(ingest(db, changed(self.authorized, body="interrupted"), SCOPE)["snapshot"], snap)


@unittest.skipUnless(os.getenv("K1A_TEST_PG") == "1", "requires isolated rehearsal database")
class PostgreSQL(Offline):
    pg = True
