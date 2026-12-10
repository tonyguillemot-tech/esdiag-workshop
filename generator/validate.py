#!/usr/bin/env python3
"""Checks a synthetic bundle against the ESDiag deserialisation structs (required fields + integer types)
and cross-file consistency. usage: validate.py bundle.zip [...]"""
import json
import sys
import zipfile

ERR = []


def need(obj, keys, where, ints=()):
    for k in keys:
        if not isinstance(obj, dict) or k not in obj or obj[k] is None:
            ERR.append(f"{where}: missing {k}")
    for k in ints:
        v = obj.get(k) if isinstance(obj, dict) else None
        if not (isinstance(v, int) and not isinstance(v, bool) and v >= 0):
            ERR.append(f"{where}: {k} must be a non-negative integer, got {v!r}")


def check(path):
    global ERR
    ERR = []
    z = zipfile.ZipFile(path)
    names = z.namelist()
    root = names[0].split("/")[0] + "/"
    J = {}
    for n in names:
        rel = n[len(root):]
        if rel.endswith(".json"):
            try:
                J[rel] = json.loads(z.read(n))
            except Exception as e:  # noqa
                ERR.append(f"{rel}: invalid JSON {e}")
    v = J["version.json"]
    need(v, ["name", "cluster_name", "cluster_uuid", "version"], "version")
    need(v["version"], ["number", "build_type", "build_hash", "build_date", "build_snapshot", "lucene_version",
                        "minimum_wire_compatibility_version", "minimum_index_compatibility_version"], "version.version")
    man = J["diagnostic_manifest.json"]
    need(man, ["name", "collection_date_millis", "version"], "manifest")
    lic = J["licenses.json"]["license"]
    need(lic, ["status", "uid", "issued_to"], "license", ints=["issue_date_in_millis", "expiry_date_in_millis"])
    nodes = J["nodes.json"]["nodes"]
    for nid, n in nodes.items():
        need(n, ["build_flavor", "build_hash", "build_type", "jvm", "name", "os", "process", "roles", "thread_pool"], f"nodes[{nid}]")
        need(n["os"], [], f"nodes[{nid}].os", ints=["refresh_interval_in_millis", "available_processors", "allocated_processors"])
    ns = J["nodes_stats.json"]
    need(ns["_nodes"], [], "nodes_stats._nodes", ints=["total", "successful", "failed"])
    for nid, n in ns["nodes"].items():
        if nid not in nodes:
            ERR.append(f"nodes_stats node {nid} not in nodes.json")
        need(n, ["breakers", "discovery", "fs", "http", "indices", "ingest", "jvm", "name", "os", "process", "roles",
                 "script", "thread_pool"], f"nodes_stats[{n.get('name')}]")
        need(n["os"], ["cpu", "mem"], "os", ints=["timestamp"])
        need(n["os"]["cpu"], [], "os.cpu", ints=["percent"])
        need(n["fs"]["total"], [], "fs.total", ints=["available_in_bytes", "free_in_bytes", "total_in_bytes"])
        need(n["ingest"], ["total"], "ingest")
        if n["fs"]["total"]["available_in_bytes"] > n["fs"]["total"]["total_in_bytes"]:
            ERR.append(f"{n['name']}: available > total disk")
    st = J["indices_stats.json"]
    settings = J["settings.json"]
    expl = J["commercial/ilm_explain.json"]["indices"]
    for name, idx in st["indices"].items():
        for part in ("primaries", "total"):
            s = idx[part]
            need(s, ["shard_stats"], f"{name}.{part}")
            need(s["docs"], [], f"{name}.{part}.docs", ints=["count", "deleted"])
            need(s["store"], [], f"{name}.{part}.store", ints=["size_in_bytes"])
            need(s["indexing"], [], f"{name}.{part}.indexing",
                 ints=["delete_current", "delete_time_in_millis", "delete_total", "index_current", "index_failed",
                       "index_time_in_millis", "index_total"])
            need(s["search"], [], f"{name}.{part}.search", ints=["fetch_time_in_millis", "fetch_total", "query_time_in_millis", "query_total"])
            need(s["bulk"], [], f"{name}.{part}.bulk", ints=["total_operations", "total_size_in_bytes", "total_time_in_millis"])
        if idx["primaries"]["shard_stats"]["total_count"] == 0:
            ERR.append(f"{name}: no started primary (ESDiag divides by primaries shard count)")
        for sid, copies in idx["shards"].items():
            for c in copies:
                need(c, ["routing", "commit", "seq_no", "retention_leases", "shard_stats"], f"{name}[{sid}]")
                need(c["routing"], ["node", "primary", "state"], f"{name}[{sid}].routing")
                if c["routing"]["node"] not in nodes:
                    ERR.append(f"{name}[{sid}] routed to unknown node {c['routing']['node']}")
        if name not in settings:
            ERR.append(f"{name}: missing from settings.json")
        if name not in expl:
            ERR.append(f"{name}: missing from ilm_explain")
    for name, s in settings.items():
        need(s["settings"]["index"], ["uuid"], f"settings[{name}]")
        snap = s["settings"]["index"].get("store", {}).get("snapshot")
        if snap:
            need(snap, ["snapshot_name", "index_uuid", "index_name", "repository_name", "snapshot_uuid"], f"settings[{name}].store.snapshot")
    for name, e in expl.items():
        need(e, ["managed"], f"ilm_explain[{name}]")
        if e.get("managed"):
            pe = e.get("phase_execution")
            if pe:
                need(pe, ["policy"], f"ilm_explain[{name}].phase_execution", ints=["version", "modified_date_in_millis"])
            if e["policy"] not in J["commercial/ilm_policies.json"]:
                ERR.append(f"{name}: unknown ILM policy {e['policy']}")
    for name, p in J["commercial/ilm_policies.json"].items():
        need(p, ["version", "modified_date", "policy", "in_use_by"], f"ilm_policy[{name}]")
    for ds in J["commercial/data_stream.json"]["data_streams"]:
        need(ds, ["generation", "name", "status", "timestamp_field"], f"ds[{ds.get('name')}]")
        for i in ds["indices"]:
            need(i, ["index_name", "index_uuid"], f"ds[{ds['name']}].indices")
            if i["index_name"] not in settings:
                ERR.append(f"data stream {ds['name']} references unknown index {i['index_name']}")
            elif settings[i["index_name"]]["settings"]["index"]["uuid"] != i["index_uuid"]:
                ERR.append(f"uuid mismatch for {i['index_name']}")
    for name, m in J["mapping.json"].items():
        need(m, ["mappings"], f"mapping[{name}]")
    for name, a in J["alias.json"].items():
        need(a, ["aliases"], f"alias[{name}]")
    h = J["internal_health.json"]
    for k, ind in h["indicators"].items():
        need(ind, ["status", "symptom"], f"health.{k}")
        for im in ind.get("impacts", []) or []:
            need(im, ["id", "severity", "description", "impact_areas"], f"health.{k}.impact")
        for d in ind.get("diagnosis", []) or []:
            need(d, ["id", "cause", "action", "help_url", "affected_resources"], f"health.{k}.diagnosis")
    for nid, nt in J["tasks.json"]["nodes"].items():
        for tid, t in nt["tasks"].items():
            need(t, ["action", "cancellable"], f"task {tid}", ints=["id", "running_time_in_nanos", "start_time_in_millis"])
    for t in J["cluster_pending_tasks.json"]["tasks"]:
        need(t, ["priority", "source", "executing"], "pending", ints=["insert_order"])
    for s in J["snapshot.json"]["snapshots"]:
        need(s, ["snapshot"], "snapshot")
        if s.get("repository") not in J["repositories.json"]:
            ERR.append(f"snapshot {s['snapshot']} in unknown repository")
    for name, p in J["commercial/slm_policies.json"].items():
        need(p, ["policy"], f"slm[{name}]", ints=["version", "modified_date_millis"])
    for nid, c in J["commercial/searchable_snapshots_cache_stats.json"]["nodes"].items():
        need(c["shared_cache"], [], "shared_cache", ints=["reads", "bytes_read_in_bytes", "writes", "bytes_written_in_bytes",
                                                         "evictions", "num_regions", "size_in_bytes", "region_size_in_bytes"])
    return ERR, J


if __name__ == "__main__":
    bad = 0
    for p in sys.argv[1:]:
        errs, _ = check(p)
        print(f"{p}: {'OK' if not errs else str(len(errs)) + ' problems'}")
        for e in errs[:15]:
            print("   ", e)
        bad += bool(errs)
    sys.exit(1 if bad else 0)
