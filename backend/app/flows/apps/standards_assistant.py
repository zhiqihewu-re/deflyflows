"""Session-only synthetic demonstration. Never opens a real catalog."""

import os
from dataclasses import asdict
from functools import lru_cache

from app.flows.connectors.synthetic import canonical, digest
from app.flows.detection.retrieval import Query, Scope, Search, build

LAB = Scope("lab-a", "standards-demo", "synthetic-only", "1")


def sample():
    def block(key, code, loc, material, role, body, *, links=(), kind="clause", purposes=("进场",), since="2020-01-01", until=None, page=None, collection="markdown"):
        return dict(
            block_id=key,
            standard=code,
            document_id="demo-" + code,
            location=loc,
            material=material,
            role=role,
            text="合成演练 · " + body,
            scope=asdict(LAB),
            amendments={"GB/T1596-2017/XG1-2024": "2024-12-01"} if key == "F3" else {},
            publication="published",
            links=links,
            kind=kind,
            purposes=purposes,
            since=since,
            until=until,
            page=page,
            collection=collection,
            row="模拟行" if kind == "cell" else "",
            column="模拟列" if kind == "cell" else "",
            footnote="a" if kind == "cell" else "",
        )

    both = ("进场", "型式")
    ash = "GB/T1596-2017"
    return [
        block("C1", "GB55008-2021", "3.1.1", "水泥", "工程", "房建工程混凝土水泥控制", since="2022-01-01"),
        block("C2", "GB50204-2015", "7.2.1", "水泥", "验收", "水泥进场检验项目", links=("Ctitle", "Cnext", "C1")),
        block("Ctitle", "GB50204-2015", "7.2", "水泥", "标题", "进场检验", kind="context"),
        block("Cnext", "GB50204-2015", "7.2.2", "水泥", "邻条", "相邻条款", kind="context"),
        block("C3", "GB50666-2011", "7.6.3", "水泥", "施工", "水泥混凝土施工检查"),
        block("C4", "GB175-2023", "表5", "水泥", "产品", "水泥模拟强度", kind="cell", links=("Chead", "Cnote"), since="2024-06-01", page=9, collection="method"),
        block("Chead", "GB175-2023", "表5表头", "水泥", "表头", "龄期与模拟单位", kind="context", since="2024-06-01"),
        block("Cnote", "GB175-2023", "表5注a", "水泥", "脚注", "模拟适用条件", kind="context", since="2024-06-01"),
        block("Cold", "GB175-2007", "表3", "水泥", "产品", "水泥历史版", until="2024-06-01"),
        block("Cfactory", "GB175-2023", "9", "水泥", "产品", "水泥出厂检验", purposes=("出厂",), since="2024-06-01"),
        block("F1", "GB50204-2015", "7.2.3", "粉煤灰", "验收", "混凝土粉煤灰进场检验"),
        block("F2", "GB/T50146-2014", "4.2.3", "粉煤灰", "工程", "粉煤灰进场检验项目"),
        block("F3", ash, "表1", "粉煤灰", "产品", "粉煤灰模拟细度", purposes=both, collection="method"),
        block("F4", ash + "/XG1-2024", "修改单1", "粉煤灰", "修改单", "粉煤灰铵离子适用性待核", purposes=both, since="2024-12-01", links=("F3",)),
    ]


@lru_cache(maxsize=1)
def demo():
    manifest, files = build(sample(), LAB)
    return digest(canonical(manifest).encode()), manifest, files


def grant(owner, thread):
    # One explicit, private development fixture binding. No client-provided grants.
    if owner and thread and os.getenv("FLOWS_STANDARDS_TRIAL") == "synthetic-only" and owner == os.getenv("FLOWS_STANDARDS_USER") and thread == os.getenv("FLOWS_STANDARDS_THREAD"):
        return LAB
    raise PermissionError


def lookup(owner: str, thread: str, q: Query, snapshot_id: str | None = None, evidence_id: str | None = None):
    grant(owner, thread)
    target, manifest, files = demo()
    if (snapshot_id is not None and snapshot_id != target) or (evidence_id and not snapshot_id):
        raise PermissionError
    service = Search(target, manifest, lambda sid, key: files.get(key) if sid == target else None, lambda: grant(owner, thread))
    return service.query(q, evidence_id)
