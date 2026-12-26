"""Deterministic Defly Flows exports. Only plain text enters the fixed OOXML template."""

import re
from io import BytesIO
from xml.etree import ElementTree
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

_DOC = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG = "http://schemas.openxmlformats.org/package/2006"
_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_NS = f'xmlns:p="{_P}" xmlns:a="{_A}" xmlns:r="{_DOC}"'
_TREE = (
    '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
    '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
    '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
)
_COLOR_MAP = (
    '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
    'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
)


def _theme() -> str:
    keys = "dk1 lt1 dk2 lt2 accent1 accent2 accent3 accent4 accent5 accent6 hlink folHlink".split()
    colors = "123330 FFFFFF 075E54 EDF7F4 075E54 41CEAB 156581 EEA55A 9566AF C15565 075E54 9566AF".split()
    palette = "".join(f'<a:{key}><a:srgbClr val="{color}"/></a:{key}>' for key, color in zip(keys, colors, strict=True))
    fonts = '<a:latin typeface="Aptos"/><a:ea typeface="Microsoft YaHei"/><a:cs typeface="Arial"/>'
    fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    lines = "".join(f'<a:ln w="{width}">{fill}<a:prstDash val="solid"/></a:ln>' for width in (6350, 12700, 19050))
    effects = "<a:effectStyle><a:effectLst/></a:effectStyle>" * 3
    return (
        f'<a:theme xmlns:a="{_A}" name="Defly Flows"><a:themeElements>'
        f'<a:clrScheme name="Defly">{palette}</a:clrScheme><a:fontScheme name="Defly">'
        f"<a:majorFont>{fonts}</a:majorFont><a:minorFont>{fonts}</a:minorFont></a:fontScheme>"
        f'<a:fmtScheme name="Defly"><a:fillStyleLst>{fill * 3}</a:fillStyleLst><a:lnStyleLst>{lines}</a:lnStyleLst>'
        f"<a:effectStyleLst>{effects}</a:effectStyleLst><a:bgFillStyleLst>{fill * 3}</a:bgFillStyleLst>"
        "</a:fmtScheme></a:themeElements></a:theme>"
    )


def _shape(index, name, bounds, text="", size=18, color="123330", *, fill=None, bold=False, gap=0):
    # 960 × 540 points, 16:9. Every heading and paragraph remains an editable native text shape.
    x, y, width, height = (int(value * 12700) for value in bounds)
    background = f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill>' if fill else "<a:noFill/>"
    placeholder = '<p:ph type="title"/>' if name == "Title" else ""
    shape = (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{index}" name="{name}"/><p:cNvSpPr txBox="{int(bool(text))}"/>'
        f'<p:nvPr>{placeholder}</p:nvPr></p:nvSpPr><p:spPr><a:xfrm><a:off x="{x}" y="{y}"/>'
        f'<a:ext cx="{width}" cy="{height}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        f"{background}<a:ln><a:noFill/></a:ln></p:spPr>"
    )
    if text:
        paragraphs = "".join(
            f'<a:p><a:pPr><a:spcAft><a:spcPts val="{gap * 100}"/></a:spcAft><a:buNone/></a:pPr>'
            f'<a:r><a:rPr lang="zh-CN" sz="{size * 100}" b="{int(bold)}"><a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
            f'<a:latin typeface="Aptos"/><a:ea typeface="Microsoft YaHei"/></a:rPr><a:t>{escape(line)}</a:t></a:r></a:p>'
            for line in text.split("\n")
        )
        shape += f'<p:txBody><a:bodyPr lIns="0" tIns="0" rIns="0" bIns="0" wrap="square" anchor="ctr"><a:normAutofit/></a:bodyPr><a:lstStyle/>{paragraphs}</p:txBody>'
    return shape + "</p:sp>"


def _slide(page, count, heading, body):
    opening = page == 1
    canvas, ink, accent = ("075E54", "FFFFFF", "41CEAB") if opening else ("FFFFFF", "123330", "075E54")
    title_size = 36 if len(heading) <= 22 else 25
    size = 22 if len(body) < 200 and body.count("\n") <= 5 else 16
    shapes = [
        _shape(2, "Brand", (56, 32, 300, 24), "Defly Flows", 15, accent, bold=True),
        _shape(3, "Page", (834, 32, 110, 24), f"{page:02} / {count:02}", 13, ink),
        _shape(4, "Title", (56, 78, 848, 93), heading, title_size, ink, bold=True),
        _shape(5, "Accent", (56, 179, 62, 4), fill="41CEAB"),
        _shape(6, "Content", (56, 203, 848, 278), body, size, ink, gap=8),
        _shape(7, "Track", (56, 502, 848, 3), fill="42877E" if opening else "D8ECE7"),
        _shape(8, "Progress", (56, 502, 848 * page / count, 3), fill="41CEAB"),
    ]
    return (
        f'<p:sld {_NS}><p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val="{canvas}"/></a:solidFill>'
        f'<a:effectLst/></p:bgPr></p:bg><p:spTree>{_TREE}{"".join(shapes)}</p:spTree></p:cSld>'
        "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>"
    )


def _relationships(*targets: tuple[str, str]) -> str:
    nodes = "".join(f'<Relationship Id="rId{i}" Type="{_DOC}/{kind}" Target="{path}"/>' for i, (kind, path) in enumerate(targets, 1))
    return f'<Relationships xmlns="{_PKG}/relationships">{nodes}</Relationships>'


def _parts(slides):
    count = len(slides)
    parts = {"_rels/.rels": _relationships(("officeDocument", "ppt/presentation.xml"))}
    types = []

    def part(path, kind, content):
        parts["ppt/" + path] = content
        subtype = "theme" if kind == "theme" else f"presentationml.{kind}"
        types.append(f'<Override PartName="/ppt/{path}" ContentType="application/vnd.openxmlformats-officedocument.{subtype}+xml"/>')

    master = "slideMasters/slideMaster1.xml"
    layout = "slideLayouts/slideLayout1.xml"
    theme = "theme/theme1.xml"
    part(theme, "theme", _theme())
    common = f"<p:cSld><p:spTree>{_TREE}</p:spTree></p:cSld>"
    part(master, "slideMaster", f'<p:sldMaster {_NS}>{common}{_COLOR_MAP}<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>')
    part(layout, "slideLayout", f'<p:sldLayout {_NS} type="blank" preserve="1">{common}<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>')
    parts["ppt/slideMasters/_rels/slideMaster1.xml.rels"] = _relationships(("slideLayout", "../" + layout), ("theme", "../" + theme))
    parts["ppt/slideLayouts/_rels/slideLayout1.xml.rels"] = _relationships(("slideMaster", "../" + master))
    refs = [("slideMaster", master)]
    ids = []
    for page, (heading, body) in enumerate(slides, 1):
        path = f"slides/slide{page}.xml"
        part(path, "slide", _slide(page, count, heading, body))
        refs.append(("slide", path))
        ids.append(f'<p:sldId id="{page + 255}" r:id="rId{page + 1}"/>')
        parts[f"ppt/slides/_rels/slide{page}.xml.rels"] = _relationships(("slideLayout", "../" + layout))
    parts["ppt/_rels/presentation.xml.rels"] = _relationships(*refs)
    part(
        "presentation.xml",
        "presentation.main",
        f'<p:presentation {_NS}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        f'<p:sldIdLst>{"".join(ids)}</p:sldIdLst><p:sldSz cx="12192000" cy="6858000"/>'
        '<p:notesSz cx="6858000" cy="9144000"/></p:presentation>',
    )
    parts["[Content_Types].xml"] = (
        f'<Types xmlns="{_PKG}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Default Extension="xml" ContentType="application/xml"/>{"".join(types)}</Types>'
    )
    return parts


def _text(value: object, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", value):
        raise ValueError(f"请检查大纲的空白项、无效字符或过长内容（上限 {limit} 字）。")
    return value.strip().replace("\r\n", "\n").replace("\r", "\n")


def _markdown(text: str) -> str:
    # Neutralize raw HTML, images, links and other markup in model-suggested content.
    return re.sub(r"([\\&\x60*_{}\[\]()<>#+!|~])", r"\\\1", text)


def render_deck(title: str, sections: list[dict]) -> tuple[bytes, bytes]:
    """Produce PPTX and matching Markdown without file paths, commands or network access."""
    if not isinstance(sections, list) or not 1 <= len(sections) <= 50:
        raise ValueError("请选择 1 至 50 页大纲。")
    markdown = ["# " + _markdown(_text(title, 180).replace("\n", " "))]
    slides = []
    ids = set()
    for index, section in enumerate(sections, 1):
        if not isinstance(section, dict) or (key := _text(section.get("id"), 128)) in ids:
            raise ValueError("大纲页面标识缺失或重复。")
        ids.add(key)
        heading = _text(section.get("title"), 60).replace("\n", " ")
        body = _text(section.get("body"), 480)
        if body.count("\n") >= 10:
            raise ValueError(f"第 {index} 页超过 10 行，请精简或分成多页。")
        slides.append((heading, body))
        markdown.extend([f"## {index}. {_markdown(heading)}", "  \n".join(_markdown(line) for line in body.split("\n"))])

    buffer = BytesIO()
    with ZipFile(buffer, mode="w") as package:
        for name, xml in _parts(slides).items():
            package.writestr(ZipInfo(name), xml.encode(), compress_type=ZIP_DEFLATED)
    pptx = buffer.getvalue()
    with ZipFile(BytesIO(pptx)) as package:
        root = ElementTree.fromstring(package.read("ppt/presentation.xml"))
        if len(root.findall(f".//{{{_P}}}sldId")) != len(slides):
            raise ValueError("生成的页数与大纲不一致。")
        for page, (heading, body) in enumerate(slides, 1):
            xml = ElementTree.fromstring(package.read(f"ppt/slides/slide{page}.xml"))
            text = [node.text or "" for node in xml.iter(f"{{{_A}}}t")]
            if text[2:] != [heading, *body.split("\n")]:
                raise ValueError("可编辑文字与大纲不一致。")
    return pptx, ("\n\n".join(markdown) + "\n").encode()
