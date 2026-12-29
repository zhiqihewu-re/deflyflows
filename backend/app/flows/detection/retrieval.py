"""Read-only, snapshot-pinned retrieval for the isolated synthetic domain."""

import json
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass
from datetime import date
from math import sqrt
from time import perf_counter
from uuid import uuid4

from app.flows.connectors.synthetic import canonical, digest
from app.flows.detection.knowledge import PATTERN, identity, normalize
from app.flows.detection.snapshots import describe

POOL = ThreadPoolExecutor(max_workers=6, thread_name_prefix="standards")
DIM = 128
COLLECTIONS = ("method", "markdown")
MODEL = dict(name="bigram-hash/v1", weights="none", rerank="overlap/v1")
NUMBER = re.compile(r"GB(?:/T)?[1-9][0-9]*(?:-[0-9]+(?:/XG[0-9]+-[0-9]+)?)?")


@dataclass(frozen=True)
class Scope:
    institution: str
    project: str
    grant: str
    revision: str
    environment: str = "dev"


@dataclass(frozen=True)
class Query:
    text: str
    day: date
    material: str
    purpose: str
    standard: str = ""
    location: str = ""
    role: str = ""
    mode: str = "hybrid"
    collection: str = ""
    vector: bool = True
    rerank: bool = True
    fulltext: bool = True
    row: str = ""
    column: str = ""


def terms(value):
    value = normalize(value)
    return set(value[i : i + 2] for i in range(len(value) - 1)) or {value}


def embedding(value):
    """Deterministic offline test double. No learned weights."""
    hist = Counter(int(digest(t.encode())[:8], 16) % DIM for t in terms(value))
    length = sqrt(sum(n * n for n in hist.values()))
    return [hist[i] / length for i in range(DIM)]


def build(blocks, scope, previous=None):
    if scope.environment != "dev" or scope.grant != "synthetic-only" or not all(asdict(scope).values()):
        raise PermissionError
    files, rows = {}, {name: {} for name in COLLECTIONS}
    for block in blocks:
        if block["publication"] != "published" or block["scope"] != asdict(scope):
            continue
        key = block["block_id"]
        if not key.isascii() or not key.isalnum() or key in files or key in COLLECTIONS or not PATTERN.fullmatch(block["standard"]):
            raise ValueError("invalid source identity")
        files[key] = canonical(block).encode()
        if block["kind"] == "context":
            continue
        value = block["standard"] + " " + block["location"] + " " + block["text"]
        rows[block["collection"]][key] = dict(terms=sorted(terms(value)), vector=embedding(value), sha256=digest(files[key]))
    body = identity({k: digest(v) for k, v in files.items()})
    indexes = {}
    for name, items in rows.items():
        files[name] = canonical(items).encode()
        indexes[name] = dict(version=digest(files[name]), body=body, count=len(items), failed=0, chunking="source-block/v1", metric="COSINE", dimension=DIM)
    manifest = describe(files, "synthetic", previous, [])
    manifest.update(visibility=asdict(scope), body_version=body, indexes=indexes, model=MODEL.copy(), rules="unavailable")
    return manifest, files


def resolve(block, query):
    if query.day < date.fromisoformat(block["since"]) or (block["until"] and query.day >= date.fromisoformat(block["until"])):
        return False
    if block["material"] != query.material or query.purpose not in block["purposes"]:
        return False
    return True


def local_vector(vector, rows):
    return {key: sum(a * b for a, b in zip(vector, row["vector"], strict=True)) for key, row in rows.items()}


def timed(fn, *args):
    start = perf_counter()
    result = fn(*args)
    return result, round((perf_counter() - start) * 1000, 3)


class Search:
    def __init__(self, snapshot_id, manifest, read, authorize, vector=local_vector, timeout=1):
        if digest(canonical(manifest).encode()) != snapshot_id or manifest["scope"] != "synthetic" or manifest["exceptions"]:
            raise ValueError("unverified catalog")
        self.snapshot_id = snapshot_id
        self.catalog = json.loads(canonical(manifest))
        self.read, self.authorize, self.vector, self.timeout = read, authorize, vector, timeout

    def check(self):
        scope = self.authorize()
        if not scope or scope.environment != "dev" or scope.grant != "synthetic-only" or asdict(scope) != self.catalog["visibility"]:
            raise PermissionError

    def asset(self, key):
        try:
            data = self.read(self.snapshot_id, key)
            if data and digest(data) == self.catalog["files"][key]["sha256"]:
                return json.loads(data)
        except (OSError, ValueError, KeyError):
            pass
        return None

    def sources(self, query, gaps):
        result = {}
        for key in self.catalog["files"]:
            if key in COLLECTIONS:
                continue
            block = self.asset(key)
            if not block or not block["text"].strip():
                gaps.add("unreadable_source")
            elif block["publication"] == "published" and block["scope"] == self.catalog["visibility"] and resolve(block, query):
                result[key] = block
        return result

    def evidence(self, blocks, key, gaps, depth=2):
        queue, seen, refs = [(key, 0)], set(), []
        while queue:
            current, level = queue.pop(0)
            if current in seen:
                continue
            seen.add(current)
            b = blocks.get(current)
            if not b:
                gaps.add("missing_context")
                continue
            refs.append(
                dict(
                    **{k: b[k] for k in ("standard", "document_id", "block_id", "location", "role", "page", "kind", "text", "row", "column", "footnote")},
                    snapshot_id=self.snapshot_id,
                    evidence_id=identity(self.snapshot_id, current),
                    sha256=self.catalog["files"][current]["sha256"],
                    amendment=PATTERN.fullmatch(b["standard"]).group(3),
                    precision="page" if b["page"] else "block",
                    verified=True,
                )
            )
            if level < depth:
                queue.extend((linked, level + 1) for linked in b["links"])
            elif set(b["links"]) - seen:
                gaps.add("depth_limit")
        return refs

    def query(self, q, expand=None):
        self.check()
        start = perf_counter()
        gaps, stats = set(), {}
        code = normalize(q.standard)
        requested = set(NUMBER.findall(normalize(q.text)))
        if code:
            requested.add(code)
        if len(requested) > 1:
            gaps.add("conflicting_basis")
        elif requested:
            code = requested.pop()
        if any(p in q.text and q.purpose != p for p in ("进场", "出厂", "型式")):
            gaps.add("conflicting_purpose")
        if any(p in q.text and q.material != p for p in ("水泥", "粉煤灰")):
            gaps.add("conflicting_material")
        if gaps or not q.day:
            if expand:
                raise PermissionError
            return dict(status="needs_input", hits=[], coverage=[], trace=dict(request_id=uuid4().hex, snapshot_id=self.snapshot_id, gaps=sorted(gaps or {"missing_date"}), paths={}, top8={}, final=[]))
        blocks = self.sources(q, gaps)
        for k, b in list(blocks.items()):
            if "/XG" in b["standard"] and not any(other["standard"] == b["standard"].split("/XG")[0] and other["kind"] != "context" for other in blocks.values()):
                gaps.add("missing_base")
                del blocks[k]
        allowed = {}
        for key, b in blocks.items():
            number = b["standard"]
            if code and code not in (number, number.split("-")[0], number.split("/XG")[0]):
                continue
            if b["kind"] == "context" or (q.role and q.role != b["role"]) or (q.collection and q.collection != b["collection"]):
                continue
            if any(value and normalize(value) != normalize(b[field]) for field, value in (("location", q.location), ("row", q.row), ("column", q.column))):
                continue
            allowed[key] = b
        directed = bool(code or q.location or q.row or q.column)
        if directed and not allowed:
            gaps.add("specified_basis_missing")
        for b in allowed.values():
            for required, since in b.get("amendments", {}).items():
                if q.day >= date.fromisoformat(since) and not any(row["standard"] == required for row in blocks.values()):
                    gaps.add("missing_amendment")
        if expand:
            allowed = {k: b for k, b in allowed.items() if identity(self.snapshot_id, k) == expand}
            if not allowed:
                raise PermissionError
        routes = {}
        if q.mode in ("exact", "hybrid") or expand:
            # Exact material + purpose directory, optionally narrowed to one clause.
            routes["exact"] = [k for k, b in allowed.items() if expand or directed or b.get("directory", True)]
            stats["exact"] = dict(count=len(routes["exact"]), ms=round((perf_counter() - start) * 1000, 3))
        tokens = terms(q.text)
        rows = {}
        if q.mode != "exact" and not expand:
            for name in COLLECTIONS:
                if q.collection and name != q.collection:
                    continue
                meta = self.catalog["indexes"].get(name)
                data = self.asset(name)
                if (
                    not meta
                    or data is None
                    or meta["body"] != self.catalog["body_version"]
                    or meta["version"] != self.catalog["files"][name]["sha256"]
                    or self.catalog["model"] != MODEL
                    or meta["dimension"] != DIM
                    or meta["metric"] != "COSINE"
                    or meta["count"] != len(data)
                    or meta["failed"]
                ):
                    gaps.add("incompatible_index")
                    continue
                for k, b in allowed.items():
                    if b["collection"] == name:
                        if data.get(k, {}).get("sha256") != self.catalog["files"][k]["sha256"]:
                            gaps.add("index_source_mismatch")
                        else:
                            rows[k] = data[k]
            jobs = {}
            for name, enabled, fn, args in (("fulltext", q.fulltext, lambda: {k: len(tokens.intersection(r["terms"])) for k, r in rows.items()}, ()), ("vector", q.vector, self.vector, (embedding(q.text), rows))):
                if q.mode in (name, "hybrid"):
                    if not enabled:
                        gaps.add(name + "_off")
                    elif rows:
                        jobs[POOL.submit(timed, fn, *args)] = name
            if jobs:
                done, pending = wait(jobs, timeout=self.timeout)
                for job in pending:
                    job.cancel()
                    gaps.add(jobs[job] + "_timeout")
                for job in done:
                    name = jobs[job]
                    try:
                        scores, ms = job.result()
                        routes[name] = sorted((k for k in rows if scores.get(k, 0) > 0), key=lambda k: -scores[k])
                        stats[name] = dict(ms=ms, count=len(routes[name]))
                    except Exception:
                        gaps.add(name + "_failed")
        candidates = list(dict.fromkeys(k for name in ("exact", "fulltext", "vector") for k in routes.get(name, [])))
        if q.mode == "hybrid" and not expand:
            if q.rerank:
                candidates, ms = timed(sorted_by_overlap, candidates, allowed, tokens)
                stats["rerank"] = dict(ms=ms, count=len(candidates))
            else:
                gaps.add("rerank_off")
        seen, hits = set(), []
        for k in candidates:
            b = blocks[k]
            locator = (b["standard"], b["location"], b["row"], b["column"], b["role"])
            if locator in seen:
                gaps.add("duplicate_locator")
                continue
            seen.add(locator)
            refs = self.evidence(blocks, k, gaps)
            hits.append(dict(ref=refs[0], context=refs[1:], reasons=sorted(n for n, keys in routes.items() if k in keys)))
        self.check()
        status = "incomplete" if gaps else "ok" if hits else "no_match"
        trace = dict(request_id=uuid4().hex, snapshot_id=self.snapshot_id, paths=stats, gaps=sorted(gaps), top8={n: v[:8] for n, v in routes.items()}, final=[x["ref"]["block_id"] for x in hits], ms=round((perf_counter() - start) * 1000, 3))
        return dict(status=status, trace=trace, hits=hits, coverage=sorted({b["standard"] for b in allowed.values()}))


def sorted_by_overlap(keys, blocks, tokens):
    return sorted(keys, key=lambda k: -len(terms(blocks[k]["text"]) & tokens))
