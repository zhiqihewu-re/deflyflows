"""Disposable K2 search drill, isolated PostgreSQL and Milvus. No remote endpoint option."""

import json
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from math import ceil
from subprocess import CalledProcessError
from time import monotonic, sleep

from run_snapshot_trial import cluster, docker, read, switch
from test_flows_retrieval import C, F

from app.flows.apps.standards_assistant import LAB, sample
from app.flows.detection.retrieval import DIM, Search, build
from app.flows.detection.snapshots import install, stage_package
from app.flows.detection.transfer import FLOWS, encode


@contextmanager
def isolated_milvus():
    cid = (
        docker(
            "run",
            "--rm",
            "-d",
            "--network",
            "none",
            "-e",
            "ETCD_USE_EMBED=true",
            "-e",
            "ETCD_DATA_DIR=/var/lib/milvus/etcd",
            "-e",
            "COMMON_STORAGETYPE=local",
            "-e",
            "MQ_TYPE=rocksmq",
            "milvusdb/milvus:v2.5.13",
            "milvus",
            "run",
            "standalone",
        )
        .decode()
        .strip()
    )
    try:

        def api(path, **params):
            raw = docker("exec", "-i", cid, "curl", "-fsS", "--max-time", "8", "-H", "Content-Type: application/json", "--data-binary", "@-", "http://127.0.0.1:19530/v2/vectordb/" + path, data=encode(params))
            res = json.loads(raw)
            if res["code"] != 0:
                raise ValueError(res)
            return res.get("data")

        for i in range(45):
            try:
                assert api("collections/list") == []
                break
            except (CalledProcessError, ValueError):
                if i == 44:
                    raise
                sleep(1)
        yield api
    finally:
        docker("stop", "-t", "3", cid)


def populate(api, manifest, files, existing=()):
    indices = {}
    for name, index in manifest["indexes"].items():
        collection = "flows_dev_" + name + "_" + index["version"][:16]
        rows = json.loads(files[name])
        ids = {k: i + 1 for i, k in enumerate(rows)}
        if collection in existing:
            assert existing[collection] == ids
            indices[collection] = ids
            continue
        api("collections/create", collectionName=collection, dimension=DIM, metricType="COSINE", idType="Int64", autoId=False)
        data = [dict(id=ids[k], vector=row["vector"], sha=row["sha256"]) for k, row in rows.items()]
        assert api("entities/insert", collectionName=collection, data=data)["insertCount"] == len(rows)
        indices[collection] = ids

    def search(vector, rows):
        scores = {}
        for name, ids in indices.items():
            active = {ids[k]: k for k in rows if k in ids}
            if not active:
                continue
            matches = api("entities/search", collectionName=name, data=[vector], filter="id in " + json.dumps(list(active)), outputFields=["sha"], limit=len(active), consistencyLevel="Strong")
            for item in matches:
                k = active[int(item["id"])]
                assert item["sha"] == rows[k]["sha256"]
                scores[k] = item["distance"]
        assert set(rows) == set(scores)
        return scores

    return search, indices


def compare(service, missing=()):
    report = []
    for case, q, required in (("C2", C, ["C1", "C2", "C3", "C4"]), ("F2", F, ["F1", "F2", "F3", "F4"])):
        for mode in ("exact", "fulltext", "vector", "hybrid"):
            result = service.query(replace(q, mode=mode))
            assert result["status"] == ("incomplete" if missing else "ok"), result["trace"]
            hits = {h["ref"]["block_id"]: h["ref"] for h in result["hits"]}
            assert set(hits) <= set(required)
            marks = {}
            for k in required:
                if k not in hits:
                    marks[k] = "missing_source" if k in missing else "miss"
                    continue
                reread = service.query(q, hits[k]["evidence_id"])
                assert reread["hits"][0]["ref"] == hits[k]
                marks[k] = "verified"
            if mode in ("exact", "hybrid"):
                assert set(hits) == set(required) - set(missing)
            report.append(
                dict(
                    case=case,
                    mode=mode,
                    marks=marks,
                    query=q.text,
                    day=q.day.isoformat(),
                    trace=result["trace"],
                    hit=len(hits),
                    required=len(required),
                    verified=list(marks.values()).count("verified"),
                    locations={k: {name: v for name, v in ref.items() if name != "text"} for k, ref in hits.items()},
                )
            )
    return report


def run():
    out = FLOWS / "dev/work/test-results/standards/K2" / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    out.mkdir(parents=True)
    print(out, flush=True)
    with isolated_milvus() as api, cluster() as (_, connect), connect("k1c_trial") as owner, connect("k1c_trial", "k1c_reader") as reader, connect("k1c_trial", "k1c_publisher") as pub, connect("k1c_trial", "k1c_reviewer") as reviewer:
        install(owner)
        start = monotonic()
        m, files = build(sample(), LAB)
        vector, indices = populate(api, m, files)
        target = stage_package(owner, m, files)
        assert read(reader, target, "C1") is None
        reviewer.execute("select review(%s,'synthetic only')", (target,))
        switch(pub, 0, target)
        service = Search(target, m, lambda sid, k: read(reader, sid, k), lambda: LAB, vector, timeout=15)
        build_s = monotonic() - start
        report = compare(service)
        damaged = Search(target, m, lambda sid, k: None if k in ("C3", "F4") else read(reader, sid, k), lambda: LAB)
        faults = compare(damaged, ("C3", "F4"))
        timings = []
        for i in range(20):
            r = service.query((C, F)[i % 2])
            assert r["status"] == "ok", r["trace"]
            timings.append(r["trace"]["ms"])
        changed = sample()
        changed[0]["text"] += " v2"
        newer, data = build(changed, LAB, target)
        vector2, collections2 = populate(api, newer, data, indices)
        next_id = stage_package(owner, newer, data)
        validated = Search(next_id, newer, lambda sid, k: data[k], lambda: LAB, vector2, timeout=15)
        for q in (C, F):
            assert validated.query(q)["status"] == "ok"
        reviewer.execute("select review(%s,'synthetic only')", (next_id,))
        switch(pub, 1, next_id)
        assert Search(next_id, newer, lambda sid, k: read(reader, sid, k), lambda: LAB, vector2, timeout=15).query(C)["status"] == "ok"
        assert read(reader, target, "C1") == files["C1"] != read(reader, next_id, "C1")
        switch(pub, 2, target, "rollback")
        assert reader.execute("select snapshot from head").fetchone()[0] == target
        assert service.query(C)["status"] == "ok"
        switch(pub, 3, None, "stop")
        assert not service.query(C)["hits"]
        result = dict(
            snapshot=target,
            second=next_id,
            rollback=True,
            retired_denied=True,
            collections={name: len(ids) for name, ids in indices.items()},
            manifest=m,
            bytes=sum(map(len, files.values())),
            build_s=build_s,
            serial_ms=timings,
            p95_ms=sorted(timings)[ceil(len(timings) * 0.95) - 1],
            comparison=report,
            missing_source_control=faults,
        )
        result["second_collections"] = list(collections2)
        (out / "trial.json").write_bytes(encode(result))
        print(target, result["p95_ms"], result["bytes"])


if __name__ == "__main__":
    run()
