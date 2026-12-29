"""K2 engineering regression. Only artificial clauses and dates."""

import unittest
from dataclasses import replace
from datetime import date
from time import sleep
from unittest.mock import Mock

from app.flows.apps.standards_assistant import LAB, sample
from app.flows.connectors.synthetic import canonical, digest
from app.flows.detection.retrieval import Query, Search, build

C = Query("房建工程混凝土水泥进场检验需要做哪些项目", date(2026, 12, 28), "水泥", "进场")
F = replace(C, text="房建工程混凝土粉煤灰进场检验需要做哪些项目", material="粉煤灰")


def service(blocks=None, damage=None, auth=lambda: LAB, **kwargs):
    m, files = build(sample() if blocks is None else blocks, LAB)
    if damage:
        damage(m, files)
    return Search(digest(canonical(m).encode()), m, lambda sid, k: files.get(k), auth, **kwargs)


class Retrieval(unittest.TestCase):
    def test_dates_and_roles(self):
        s = service()
        self.assertEqual(s.query(replace(C, day=date(2024, 5, 31), standard="GB 175"))["trace"]["final"], ["Cold"])
        self.assertEqual(s.query(replace(C, standard="GB175-2007"))["status"], "incomplete")
        self.assertEqual(s.query(replace(C, role="产品", day=date(2024, 6, 1)))["trace"]["final"], ["C4"])
        self.assertEqual(s.query(replace(F, purpose="型式", text="粉煤灰型式检验"))["coverage"], ["GB/T1596-2017", "GB/T1596-2017/XG1-2024"])
        self.assertEqual(s.query(replace(F, standard="GB/T 1596-2017", day=date(2024, 11, 30)))["trace"]["final"], ["F3"])
        self.assertEqual(s.query(replace(F, standard="GB/T 1596-2017/XG1-2024"))["trace"]["final"], ["F4"])
        self.assertEqual(s.query(replace(C, purpose="出厂", text="水泥出厂检验"))["trace"]["final"], ["Cfactory"])

    def test_conflicting_input(self):
        s = service()
        self.assertFalse(s.query(replace(C, text="请查 GB 175-2007 水泥"))["hits"])
        for q in (replace(C, text="水泥出厂检验"), replace(C, text="GB175-2023", standard="GB175-2007"), replace(C, material="粉煤灰")):
            self.assertEqual(s.query(q)["status"], "needs_input")
        self.assertIn("incompatible_index", service(damage=lambda m, f: m["model"].update(name="stale")).query(C)["trace"]["gaps"])

    def test_context(self):
        s = service()
        hit = s.query(replace(C, location="表5"))["hits"][0]
        self.assertEqual([b["role"] for b in hit["context"]], ["表头", "脚注"])
        self.assertEqual(hit["ref"]["footnote"], "a")
        hit = s.query(replace(C, location="7.2.1"))["hits"][0]
        self.assertEqual([b["role"] for b in hit["context"]], ["标题", "邻条", "工程"])
        self.assertIsNone(hit["ref"]["page"])
        self.assertEqual(hit["ref"]["precision"], "block")
        self.assertEqual(s.query(C, hit["ref"]["evidence_id"])["hits"][0]["ref"], hit["ref"])

    def test_cell_selection(self):
        blocks = sample()
        cell = next(b for b in blocks if b["block_id"] == "C4")
        blocks.append(dict(cell, block_id="C4b", column="次列"))
        s = service(blocks)
        q = replace(C, standard="GB175-2023", location="表 5", row="模拟行", column="次列")
        self.assertEqual(s.query(q)["trace"]["final"], ["C4b"])
        self.assertEqual(s.query(replace(q, row="未知"))["status"], "incomplete")
        self.assertFalse(s.query(replace(q, column="未知"))["hits"])

    def test_integrity(self):
        blocks = sample()
        blocks.extend([dict(blocks[0], block_id="copy"), dict(blocks[1], block_id="draft", publication="draft"), dict(blocks[2], block_id="secret", scope={})])
        m, files = build(blocks, LAB)
        self.assertFalse({"secret", "draft"} & files.keys())
        result = service(blocks).query(C)
        self.assertIn("duplicate_locator", result["trace"]["gaps"])
        self.assertEqual(len(result["hits"]), 4)
        self.assertFalse(service(damage=lambda m, f: f.clear()).query(C)["hits"])
        result = service(damage=lambda m, f: f.update(C2=b"fake")).query(C)
        self.assertNotIn("C2", result["trace"]["final"])
        self.assertIn("unreadable_source", result["trace"]["gaps"])
        with self.assertRaises(ValueError):
            Search("0" * 64, m, None, None)

    def test_amendment(self):
        self.assertIn("missing_amendment", service(sample()[:-1]).query(F)["trace"]["gaps"])
        s = service([b for b in sample() if b["block_id"] != "F3"])
        self.assertIn("missing_base", s.query(F)["trace"]["gaps"])
        self.assertNotIn("F4", s.query(F)["trace"]["final"])

    def test_degraded(self):
        s = service()
        for switch in ("rerank", "fulltext", "vector"):
            self.assertIn(switch + "_off", s.query(replace(C, **{switch: False}))["trace"]["gaps"])
        s = service(vector=lambda *_: sleep(0.08), timeout=0.01)
        r = s.query(C)
        self.assertIn("vector_timeout", r["trace"]["gaps"])
        self.assertEqual(len(r["hits"]), 4)
        s = service(damage=lambda m, f: m["indexes"]["method"].update(body="old"))
        self.assertIn("incompatible_index", s.query(C)["trace"]["gaps"])
        self.assertFalse(s.query(replace(C, mode="vector", collection="method"))["hits"])
        self.assertIn("C4", s.query(C)["trace"]["final"])

    def test_revocation(self):
        eid = service().query(C)["hits"][0]["ref"]["evidence_id"]
        for scope in (None, replace(LAB, institution="lab-b"), replace(LAB, project="b"), replace(LAB, revision="2")):
            with self.assertRaises(PermissionError):
                service(auth=lambda: scope).query(C, eid)
        with self.assertRaises(PermissionError):
            service(auth=Mock(side_effect=[LAB, None])).query(C)
        with self.assertRaises(PermissionError):
            service().query(F, eid)

    def test_modes(self):
        for q in (C, F):
            for mode in ("exact", "fulltext", "vector", "hybrid"):
                r = service().query(replace(q, mode=mode))
                self.assertTrue(r["hits"])
                self.assertNotIn("Cfactory", r["trace"]["final"])
                self.assertNotIn(q.text, canonical(r["trace"]))
                self.assertNotIn("合成演练", canonical(r["trace"]))

    def test_supplement_and_cycle(self):
        blocks = sample()
        blocks[0].update(directory=False, links=["C2"])
        s = service(blocks)
        self.assertNotIn("C1", s.query(replace(C, mode="exact"))["trace"]["final"])
        hits = s.query(C)["hits"]
        self.assertIn("C1", [h["ref"]["block_id"] for h in hits])
        for h in hits:
            ids = [r["block_id"] for r in [h["ref"], *h["context"]]]
            self.assertEqual(len(ids), len(set(ids)))
