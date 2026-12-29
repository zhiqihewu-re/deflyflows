"""Reviewed PDF crops for one immutable K1B input. Never overwrite source links."""

import json
import os
import re
import struct
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from app.flows.detection.transfer import DEST, FLOWS, PDFS, digest, encode, file_bytes, fingerprint, safe_path, verify

PARENT = "d3da0ca2a8bcb605170725138c4616d8baaedfce441fbe1ad1f738500c6d9232"
CEMENT, CHROME, ASH = PDFS
# Visual review grid: page width 460 px, vertical positions measured from top.
# Physical PDF page, printed page, top, bottom. Retain table headings and notes.
CROPS = {
    CEMENT: {"T1": (6, 2, 152, 270), "T2": (6, 2, 271, 526), "T3": (7, 3, 76, 209), "T4": (8, 4, 226, 443), "T5": (9, 5, 175, 348)},
    CHROME: {"F-A1": (7, 5, 416, 596), "T-A1": (9, 7, 76, 140), "T-A2": (9, 7, 390, 466), "XG1-T-A1": (10, 8, 394, 532), "XG1-T-A2": (11, 9, 76, 194)},
    ASH: {"T-A1": (8, 6, 354, 431)},
}
SCALE = 5


def crop(pdf, page, top, bottom):
    x, y, w, h = 38 * SCALE, top * SCALE, 384 * SCALE, (bottom - top) * SCALE
    args = ["pdftoppm", "-f", page, "-l", page, "-scale-to-x", 460 * SCALE, "-scale-to-y", -1, "-x", x, "-y", y, "-W", w, "-H", h, "-singlefile", "-png", "-"]
    png = subprocess.run(list(map(str, args)), input=pdf, capture_output=True, timeout=25, check=True).stdout
    if not png.startswith(b"\x89PNG\r\n\x1a\n") or struct.unpack(">II", png[16:24]) != (w, h):
        raise ValueError("bad crop")
    return png, [x, y, w, h]


def disposition(item):
    if item["code"] != CEMENT:
        if item["code"] == "GB/T 50146-2014" and item["line"] >= 1193:
            return "foreign_boundary"
        return "needs_matching_source"
    return {163: "promotional_context", 255: "recovered_table_5", 403: "promotional_context", 419: "no_pdf_counterpart"}.get(item["line"], "manual_review")


def table_rows(html):
    # Only this reviewed two-tier table has paired 28-day cells.
    rows = re.findall(r"<tr>(.*?)</tr>", html)
    if len(rows) != 10 or html.count('rowspan="2"') != 9:
        raise ValueError("unexpected table layout")
    result = []
    for i, row in enumerate(rows[2:]):
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row)
        if i % 2:
            if len(cells) != 3 or cells[0] != result[-1][0] + "R":
                raise ValueError("invalid grade pair")
            cells = [cells[0], cells[1], result[-1][2], cells[2], result[-1][4]]
        if len(cells) != 5 or any(not re.fullmatch(r"≥\d+\.\d", v) for v in cells[1:]):
            raise ValueError("invalid cell")
        result.append(cells)
    return result


def recover():
    if os.getenv("FLOWS_ENV") != "dev" or Path.cwd() != FLOWS / "dev/src" or DEST.resolve() != DEST:
        raise PermissionError
    parent = safe_path(DEST, "K1B-" + PARENT)
    source = verify(parent, PARENT)
    scratch = FLOWS / "dev/work/tmp"
    if scratch.resolve() != scratch:
        raise PermissionError
    with TemporaryDirectory(dir=scratch, prefix="pdf-recovery-") as temp:
        root = Path(temp)
        entries = {}

        def write(name, content, **fields):
            path = safe_path(root, name)
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(content)
            entries[name] = dict(bytes=len(content), sha256=digest(content), **fields)

        for code, regions in CROPS.items():
            filename = "external/" + PDFS[code]
            pdf = file_bytes(parent / filename)
            if digest(pdf) != source["files"][filename]["sha256"]:
                raise ValueError("source changed")
            for label, (page, printed, top, bottom) in regions.items():
                png, box = crop(pdf, page, top, bottom)
                name = PDFS[code][:-4] + "/" + label + ".png"
                meta = dict(code=code, label=label, source=filename, pdf_hash=digest(pdf), pdf_page=page, printed_page=printed, xywh=box, page_width=460 * SCALE)
                if label.startswith("XG1-"):
                    meta.update(effective="2020-12-24", replaces=label.removeprefix("XG1-"))
                write(name, png, **meta)

        html_path = next(k for k in source["files"] if k.startswith("quarantine/source/GB 175-2023 "))
        html = file_bytes(parent / html_path).decode("utf-8-sig").splitlines()[240]
        rows = table_rows(html)
        t5 = "GB+175-2023/T5.png"
        write("GB+175-2023/T5.html", html.encode(), source=html_path, line=241, visual=t5)
        write("GB+175-2023/T5.json", encode(dict(columns=["grade", "compressive_3d", "compressive_28d", "flexural_3d", "flexural_28d"], unit="MPa", rows=rows)), source=html_path, line=241, visual=t5)
        decisions = [dict(**item, status=disposition(item)) for item in source["missing_images"]]
        remaining = [item for item in decisions if item["status"] != "recovered_table_5"]
        restored = [dict(**item, derivative=t5, html="GB+175-2023/T5.html", matrix="GB+175-2023/T5.json") for item in decisions if item["status"] == "recovered_table_5"]
        if len(restored) != 1 or len(decisions) != 81:
            raise ValueError("wrong review set")
        manifest = dict(schema=1, parent=PARENT, published=False, state="restricted_staging", files=entries, restored=restored, remaining=remaining)
        batch = fingerprint(manifest)
        (root / "manifest.json").write_bytes(encode(manifest))
        verify(root, batch)
        verify(parent, PARENT)
        target = safe_path(DEST, "K1B-recovery-" + batch)
        if not target.exists():
            root.rename(target)
        verify(target, batch)
        return dict(batch=batch, folder=target.name, parent=PARENT, counts=Counter(d["status"] for d in decisions), restored=restored, remaining=remaining)


if __name__ == "__main__":
    try:
        print(json.dumps(recover(), ensure_ascii=False, sort_keys=True))
    except Exception as error:
        print(json.dumps(dict(error=type(error).__name__)))
        sys.exit(2)
