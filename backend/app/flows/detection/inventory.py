"""Four-way inventory for normalized synthetic source records."""

from collections import Counter, defaultdict

from app.flows.connectors.projected import CHANNELS, Incomplete, extract
from app.flows.connectors.synthetic import canonical, digest
from app.flows.detection.knowledge import PATTERN, SCOPE, ingest, normalize

SIDES = ("registry", "body", "structured", "original")
SAMPLE_CODES = frozenset(("GB175-2023", "GB/T1596-2017", "GB/T1596-2017/XG1-2024", "GB50204-2015"))


def reconcile_assets(records):
    groups = defaultdict(lambda: defaultdict(list))
    counts = Counter()
    seen = set()
    for i, item in enumerate(records):
        if not isinstance(item, dict) or item.get("synthetic") is not True or any(not isinstance(item.get(k), str) or not item[k].strip() for k in ("channel", "key", "version", "specialty", "number")):
            raise Incomplete("bad_identity", "alignment", i, len(records))
        channel = item["channel"]
        if (item.get("institution"), item.get("grant")) != SCOPE[1:]:
            raise Incomplete("scope_mismatch", "alignment", i, len(records))
        code = normalize(item["number"])
        key = (channel, item["key"], item["version"])
        if channel not in CHANNELS or not PATTERN.fullmatch(code) or key in seen:
            raise Incomplete("ambiguous_source", "alignment", i, len(records))
        seen.add(key)
        counts[item["specialty"], CHANNELS[channel]] += 1
        groups[code][CHANNELS[channel]].append(item)
    gaps = {code: ["missing_" + side for side in SIDES] for code in SAMPLE_CODES - groups.keys()}
    aligned = {}
    sources = {}
    for code, sides in groups.items():
        errors = ["missing_" + side for side in SIDES if not sides[side]]
        if code not in SAMPLE_CODES:
            errors.append("outside_sample")
        sources[code] = [
            dict(channel=x["channel"], key=x["key"], version=x["version"], form=x.get("form"), specialty=x["specialty"], publication=x.get("publication"), raw_hash=digest(canonical(x).encode())) for side in SIDES for x in sides[side]
        ]
        if len({x["specialty"] for x in sources[code]}) != 1:
            errors.append("specialty_mismatch")
        for side in SIDES:
            if any(x.get("publication") != "published" for x in sides[side]):
                errors.append("unpublished_" + side)
        if any(len(sides[side]) > 1 for side in ("registry", "original")):
            errors.append("ambiguous_version")
        if errors:
            gaps[code] = errors
            continue
        registry = sides["registry"][0]
        original = sides["original"][0]
        contents = original.get("text")
        if not isinstance(contents, str) or not contents.strip():
            gaps[code] = ["bad_original"]
            continue
        sha = digest(contents.encode())
        base = code.split("/XG")[0] if "/XG" in code else None
        if registry.get("base") != base or (base and base not in groups):
            errors.append("bad_base")
        forms = set()
        for block in sides["body"]:
            if block.get("original_hash") != sha or block.get("text") != contents or type(block.get("line")) is not int or block["line"] != 1:
                errors.append("bad_block")
            form = block.get("form")
            if form not in (("independent", "appendix") if base else ("main",)) or form in forms:
                errors.append("ambiguous_document")
            else:
                forms.add(form)
        fields = []
        for row in sides["structured"]:
            if not isinstance(row.get("fields"), dict) or not row["fields"] or row.get("original_hash") != sha:
                errors.append("bad_row")
            else:
                fields.append(dict(channel=row["channel"], key=row["key"], version=row["version"], fields=row["fields"]))
        if errors:
            gaps[code] = sorted(set(errors))
            continue
        bundle = dict(
            synthetic=True,
            key=code,
            version=registry["version"],
            number=registry["number"],
            specialty=registry["specialty"],
            institution=SCOPE[1],
            grant=SCOPE[2],
            publication="published",
            body=contents,
            row=dict(rows=fields, sources=sources[code]),
        )
        if base:
            bundle["base"] = base
        aligned[code] = bundle

    for code, bundle in list(aligned.items()):
        if "base" in bundle and aligned.get(bundle["base"], {}).get("specialty") != bundle["specialty"]:
            gaps[code] = ["specialty_mismatch" if bundle["base"] in aligned else "unusable_base"]
            del aligned[code]
    inventory = [dict(specialty=k[0], side=k[1], count=n) for k, n in sorted(counts.items())]
    return dict(inventory=inventory, intersection=sorted(aligned), gaps=gaps, sources=sources), list(aligned.values())


def rehearse(db, **options):
    try:
        records, meta = extract(**options)
        report, bundles = reconcile_assets(records)
    except Incomplete as exc:
        return exc.diagnostic
    report.update(meta)
    report["complete"] = bool(bundles) and not report["gaps"]
    if report["complete"]:
        data = b"\n".join(canonical(item).encode() for item in bundles)
        report["trial"] = ingest(db, data, SCOPE)
        report["complete"] = report["trial"]["complete"]
    return report
