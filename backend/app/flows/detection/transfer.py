"""K1B restricted, unpublished development fixture transfer. No live query pointer."""

import json
import os
import re
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from app.flows.connectors.reports_audit import DATA, digest, disk, file_bytes, library, standard
from app.flows.detection.source_check import compare, fingerprint

FLOWS = Path("D:/项目/flows")
DEST = FLOWS / "dev/work/fixtures/standards"
PDFS = {"GB 175-2023": "GB+175-2023.pdf", "GB 31893-2015": "GB+31893-2015.pdf", "GB/T 39701-2020": "GBT+39701-2020.pdf"}
BOUNDARY = "GB/T 50146-2014"


def encode(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def json_lines(rows):
    return b"".join(line.encode() + b"\n" for line in sorted(rows))


def safe_path(root, name):
    if not re.fullmatch(r"[\w ./+、()-]+", name) or any(part in ("", ".", "..") or part.endswith((".", " ")) for part in name.split("/")):
        raise ValueError("invalid asset path")
    path = root / name
    if path.resolve() != path or not path.is_relative_to(root):
        raise ValueError("redirected asset")
    return path


def key(code):
    return code.replace("/", "_")


def collect():
    files = {}
    entries = {}
    missing = []
    started = datetime.now(UTC).isoformat()

    def add(name, source, data, count=1):
        if name in entries:
            raise ValueError("duplicate target")
        safe_path(DEST, name)
        entries[name] = dict(source=source, sha256=digest(data), bytes=len(data), records=count)
        files[name] = data

    def table(group, source, rows):
        add(group + "/" + key(source) + ".jsonl", "report_std/" + source, json_lines(rows), len(rows))

    std = standard(collect=table)
    exported = library(stage=True)
    docs = exported.pop("records")
    lib = exported["metadata"]
    if not std["read_only"] or not lib["read_only"]:
        raise PermissionError
    disk_meta = disk()
    evidence = dict(standard=std, library=lib, disk=disk_meta)
    coverage = compare(evidence)
    source = DATA / "standards"
    for code, filename in PDFS.items():
        data = file_bytes(FLOWS / "docs/std" / filename)
        if not data.startswith(b"%PDF-"):
            raise ValueError("PDF")
        add("external/" + filename, "flows/docs/std/" + filename, data)
    for code, meta in disk_meta.items():
        if meta["matches"] == 0:
            continue
        if meta["matches"] != 1:
            raise ValueError("ambiguous source")
        title = next((source / "source").glob(key(code) + " *.md")).name
        prefix = "quarantine/" if coverage["versions"][code]["gaps"] else "pending/"
        for folder, field in (("source", "raw_hash"), ("validated/clean", "clean_hash"), ("validated/quality", "quality_hash")):
            relative = folder + "/" + title + (".json" if field == "quality_hash" else "")
            data = file_bytes(source / relative)
            if digest(data) != meta[field]:
                raise ValueError("source changed during read")
            add(prefix + relative, "reports/standards/" + relative, data)
        quality = json.loads(data)
        for pic in quality["pictures"]:
            if pic["kind"] == "推广":
                continue
            target = pic["target"]
            if not re.fullmatch(r"(?:images|assets)/[A-Za-z0-9_-]+\.(?:png|jpg|jpeg|webp)", target, re.I):
                raise ValueError("image path")
            candidates = [safe_path(source / root, target) for root in ("source", "validated/clean")]
            found = False
            for path in candidates:
                if path.is_file():
                    relative = path.relative_to(source).as_posix()
                    if prefix + relative not in files:
                        add(prefix + relative, "reports/standards/" + relative, file_bytes(path))
                    found = True
            if not found:
                missing.append(dict(code=code, line=pic["line"], target=target))
    for code, asset in docs.items():
        doc = asset["document"]
        blocks = asset["blocks"]
        if doc["count"] != len(blocks) or doc["state"] != "已发布" or doc["code"].replace(" ", "") != code.replace(" ", ""):
            raise ValueError("document mismatch")
        prefix = "quarantine/" if coverage["versions"][code]["gaps"] else "pending/"
        add(prefix + "library/" + key(code) + ".json", "defly_review/metra_library_documents_v2/" + doc["id"], encode(doc))
        for part in (False, True):
            selected = [b for b in blocks if (code == BOUNDARY and b["last"] >= 1193) == part]
            if selected:
                directory = "quarantine/foreign/" if part else prefix + "blocks/"
                add(directory + key(code) + ".jsonl", "defly_review/metra_library_blocks_v2/" + doc["id"], b"".join(encode(b) + b"\n" for b in selected), len(selected))
    stamps = dict(start=started, standard=std.pop("stamp"), library=lib.pop("stamp"), end=datetime.now(UTC).isoformat())
    manifest = dict(
        schema=1,
        environment="dev",
        state="restricted_staging",
        published=False,
        scope="cement-ash-k1b",
        files=entries,
        missing_images=missing,
        coverage=coverage,
        source_hash=fingerprint(evidence),
        external_codes=PDFS,
        lookups=std["lookups"],
    )
    return manifest, files, stamps


def verify(root, expected):
    manifest = json.loads(file_bytes(root / "manifest.json"))
    if fingerprint(manifest) != expected or manifest["published"] is not False or manifest["state"] != "restricted_staging":
        raise ValueError("manifest mismatch")
    if {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} != set(manifest["files"]) | {"manifest.json"}:
        raise ValueError("file set mismatch")
    for name, entry in manifest["files"].items():
        data = file_bytes(safe_path(root, name))
        if digest(data) != entry["sha256"] or len(data) != entry["bytes"]:
            raise ValueError("file mismatch")
        if name.endswith(".jsonl"):
            if len(data.splitlines()) != entry["records"]:
                raise ValueError("record count")
            for line in data.splitlines():
                json.loads(line)
    return manifest


def stage(destination, read, scratch):
    first, files, start = read()
    identity = fingerprint(first)
    target = safe_path(destination, "K1B-" + identity)
    with TemporaryDirectory(prefix=".k1b-", dir=scratch) as temp:
        root = Path(temp)
        for name, data in files.items():
            path = safe_path(root, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as f:
                f.write(data)
        (root / "manifest.json").write_bytes(encode(first))
        verify(root, identity)
        second, _, end = read()
        if fingerprint(second) != identity:
            raise ValueError("source changed; restart")
        reused = target.exists()
        if not reused:
            root.rename(target)
        verify(target, identity)
    counts = Counter()
    for name, entry in first["files"].items():
        group = name.split("/")[0]
        if group in ("pending", "quarantine"):
            group = name.split("/")[1]
        counts[group] += entry["records"]
    return dict(
        batch=identity,
        folder=target.name,
        reused=reused,
        stamps=[start, end],
        state=first["state"],
        published=False,
        files=len(files),
        counts=counts,
        source_hash=first["source_hash"],
        coverage=first["coverage"],
        missing_image_links=len(first["missing_images"]),
        missing_image_targets=len({x["target"] for x in first["missing_images"]}),
    )


def main():
    if os.getenv("FLOWS_ENV") != "dev" or os.getenv("K1B_READ_SCOPE") != "cement-ash-stage" or Path.cwd() != FLOWS / "dev/src" or DEST.resolve() != DEST or not DEST.is_dir():
        raise PermissionError("development staging only")
    scratch = FLOWS / "dev/work/tmp"
    if scratch.resolve() != scratch:
        raise PermissionError
    return stage(DEST, collect, scratch)


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False, sort_keys=True))
    except Exception as error:
        print(json.dumps(dict(complete=False, reason=type(error).__name__, sqlstate=getattr(error, "sqlstate", None), restart=True)))
        sys.exit(2)
