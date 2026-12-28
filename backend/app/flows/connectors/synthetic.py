"""K1A only. No arbitrary file, URL or original-object reader."""

import hashlib
import json
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[3] / "tests"
SAMPLE = "standards.synthetic.jsonl"


def read_sample(name):
    if name != SAMPLE:
        raise PermissionError("invalid fixture path")
    path = FIXTURES / name
    if path.resolve() != path:
        raise PermissionError("fixture redirect")
    return path.read_bytes()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def unique_fields(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate field")
    return dict(pairs)


def parse(data):
    records = []
    lines = data.splitlines()
    for line, raw in enumerate(lines, 1):
        try:
            item = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields)
            if not isinstance(item, dict) or item.get("synthetic") is not True:
                raise ValueError
            for key in ("key", "version", "number", "specialty", "institution", "grant", "publication"):
                if not isinstance(item.get(key), str) or not item[key].strip():
                    raise ValueError
            if not isinstance(item.get("body", ""), str) or not isinstance(item.get("row", {}), dict):
                raise ValueError
            if item.keys() - {"key", "version", "number", "specialty", "institution", "grant", "publication", "body", "row", "base", "synthetic"}:
                raise ValueError
            encoded = canonical(item).encode()
            if b"\\u0000" in encoded:
                raise ValueError
            records.append((item, digest(encoded)))
        except (ValueError, RecursionError):
            return records, {"failed_line": line, "unchecked_lines": [line, len(lines)]}
    return records, None if records else {"failed_line": 1, "unchecked_lines": "empty input"}
