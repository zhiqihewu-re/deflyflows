"""Offline OOXML package checks for editable, ordered Defly Flows exports."""

import posixpath
import unittest
from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZipFile

from app.gateway.flows_export import render_deck


def _read_slides(payload):
    with ZipFile(BytesIO(payload)) as package:
        for name in package.namelist():
            root = ElementTree.fromstring(package.read(name))
            if name.endswith(".rels"):
                for reference in root:
                    assert "TargetMode" not in reference.attrib
                    base = posixpath.dirname(posixpath.dirname(name))
                    assert posixpath.normpath(posixpath.join(base, reference.attrib["Target"])) in package.namelist()
        presentation = ElementTree.fromstring(package.read("ppt/presentation.xml"))
        slides = []
        for page, _ in enumerate(presentation.findall(".//{*}sldId"), 1):
            root = ElementTree.fromstring(package.read(f"ppt/slides/slide{page}.xml"))
            assert root.find(".//{*}pic") is None
            assert root.find(".//{*}ph").get("type") == "title"
            slides.append([node.text for node in root.findall(".//{*}sp/{*}txBody/{*}p/{*}r/{*}t")][2:])
        return slides


class TestFlowsExport(unittest.TestCase):
    def test_reorder_edit_restore_and_reopen(self):
        sections = [{"id": str(i), "title": f"区域 {i}", "body": f"虚构销售额 {i} 万元"} for i in range(1, 7)]
        sections.insert(1, sections.pop(2))
        sections[1].update(title="华东与华南", body="虚构销售额 3 万元\n华东 1 万元\n华南 2 万元\n保持相同口径")
        v1, md1 = render_deck("虚构季度销售", sections)
        v2, md2 = render_deck("虚构季度销售", [dict(s, body="合计 3 万\n华东 1 万\n华南 2 万") if s["id"] == "3" else s for s in sections])
        first, second = _read_slides(v1), _read_slides(v2)
        self.assertEqual(len(first), 6)
        self.assertEqual(first[1][0], "华东与华南")
        self.assertEqual(second[1], ["华东与华南", "合计 3 万", "华东 1 万", "华南 2 万"])
        self.assertEqual(first[:1] + first[2:], second[:1] + second[2:])
        self.assertNotIn("保持相同口径", md2.decode())
        for slides, markdown in ((first, md1), (second, md2)):
            for i, (heading, *points) in enumerate(slides, 1):
                self.assertIn(f"## {i}. {heading}", markdown.decode())
                for point in points:
                    self.assertIn(point, markdown.decode())
        self.assertEqual(render_deck("虚构季度销售", sections), (v1, md1))

    def test_plain_text_no_external_links_or_generated_commands(self):
        body = '<script>x</script> & ![image](https://example.invalid/x)'
        pptx, md = render_deck("纯文本", [{"id": "../item", "title": "A < B", "body": body}])
        self.assertEqual(_read_slides(pptx), [["A < B", body]])
        self.assertNotIn("<script>", md.decode())
        self.assertNotIn("![image]", md.decode())

    def test_invalid_draft_never_truncates_or_invents_content(self):
        section = {"id": "a", "title": "区域", "body": "合计 3 万"}
        for sections in ([], [section, section], [dict(section, body="\x00")], [dict(section, body=" ")], [dict(section, body="长" * 481)], [dict(section, title=None)]):
            with self.subTest(sections=sections), self.assertRaises(ValueError):
                render_deck("示例", sections)
