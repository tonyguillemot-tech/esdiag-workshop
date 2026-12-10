"""
esdiag_synth - synthetic Elasticsearch support-diagnostic bundles for ESDiag workshops.

A small cluster model (nodes, indices/shards, data streams, ILM, SLM, snapshots,
tasks...) is rendered into the files ESDiag processes, by cloning the JSON
objects of a real 9.3.3 diagnostic (the ESDiag test archive
tests/archives/elasticsearch-api-diagnostics-9.3.3.zip), so the structure is
exactly what the ESDiag parsers expect and only the values change.
"""
import base64
import copy
import datetime as dt
import hashlib
import io
import json
import os
import random
import zipfile

GB = 1024 ** 3
MB = 1024 ** 2
KB = 1024
DAY_MS = 86_400_000
HOUR_MS = 3_600_000

# Files of the template that stay as-is (not node / index specific).
KEEP_FROM_TEMPLATE = [
    "component_templates.json", "index_templates.json", "templates.json", "pipelines.json",
    "plugins.json", "geoip_stats.json", "remote_cluster_info.json", "cat/cat_templates.txt",
    "commercial/ccr_autofollow_patterns.json", "commercial/ccr_follower_info.json",
    "commercial/enrich_policies.json", "commercial/enrich_stats.json", "commercial/ilm_status.json",
    "commercial/logstash_pipeline.json", "commercial/ml_anomaly_detectors.json",
    "commercial/ml_datafeeds.json", "commercial/ml_datafeeds_stats.json", "commercial/ml_dataframe.json",
    "commercial/ml_dataframe_stats.json", "commercial/ml_info.json", "commercial/ml_stats.json",
    "commercial/ml_trained_models.json", "commercial/ml_trained_models_stats.json",
    "commercial/nodes_shutdown_status.json", "commercial/profiling_status.json",
    "commercial/rollup_caps.json", "commercial/rollup_index_caps.json", "commercial/rollup_jobs.json",
    "commercial/transform.json", "commercial/transform_basic_stats.json", "commercial/transform_stats.json",
    "commercial/watcher_stack.json", "commercial/watcher_stats.json", "commercial/xpack.json",
]

# Default thread pool sizes as a function of allocated processors.
def default_pool_sizes(p):
    return {
        "write": p, "search": int(p * 3 / 2) + 1, "search_coordination": max(1, p // 2),
        "get": p, "force_merge": max(1, p // 8), "snapshot": min(5, max(1, p // 2)),
        "snapshot_meta": min(50, 3 * p), "management": 5, "refresh": min(10, max(1, p // 2)),
        "flush": min(5, max(1, p // 2)), "warmer": min(5, max(1, p // 2)), "generic": max(128, 4 * p),
        "merge": max(1, min(4, p // 2)), "write_coordination": p, "system_write": min(5, max(1, p // 2)),
        "system_read": min(5, max(1, p // 2)), "esql_worker": int(p * 3 / 2) + 1,
    }


# --------------------------------------------------------------------------- helpers
def human_bytes(n):
    n = float(n)
    for unit in ["b", "kb", "mb", "gb", "tb", "pb"]:
        if abs(n) < 1024 or unit == "pb":
            return f"{int(n)}{unit}" if unit == "b" else f"{n:.1f}{unit}"
        n /= 1024


def human_ms(ms):
    ms = float(ms)
    if ms < 1000:
        return f"{int(ms)}ms"
    s = ms / 1000
    if s < 60:
        return f"{s:.1f}s"
    if s < 3600:
        return f"{s / 60:.1f}m"
    if s < 86400:
        return f"{s / 3600:.1f}h"
    return f"{s / 86400:.1f}d"


def iso(ms):
    return dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def humanize(obj):
    """Refresh the human-readable siblings of *_in_bytes / *_in_millis / *_in_nanos fields."""
    if isinstance(obj, dict):
        for k in list(obj.keys()):
            v = obj[k]
            if isinstance(v, (dict, list)):
                humanize(v)
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                for suf, fn in (("_in_bytes", human_bytes), ("_in_millis", human_ms),
                                ("_in_nanos", lambda x: human_ms(x / 1e6))):
                    if k.endswith(suf):
                        base = k[: -len(suf)]
                        if base in obj and isinstance(obj[base], str):
                            obj[base] = fn(v)
    elif isinstance(obj, list):
        for x in obj:
            humanize(x)
    return obj


def sum_into(target, sources, skip=("routing", "commit", "seq_no", "retention_leases", "shard_path",
                                    "search_idle", "search_idle_time", "mappings")):
    """target: template-shaped dict. Every numeric leaf becomes the sum over sources."""
    for k, v in target.items():
        if k in skip:
            continue
        if isinstance(v, dict):
            sum_into(v, [s.get(k, {}) if isinstance(s, dict) else {} for s in sources], skip)
        elif isinstance(v, bool):
            target[k] = any(bool(s.get(k)) for s in sources if isinstance(s, dict))
        elif isinstance(v, (int, float)):
            vals = [s.get(k, 0) for s in sources if isinstance(s, dict)]
            vals = [x for x in vals if isinstance(x, (int, float)) and not isinstance(x, bool)]
            if k in ("max_unsafe_auto_id_timestamp",):
                target[k] = max(vals) if vals else v
            else:
                tot = sum(vals)
                target[k] = round(tot, 6) if isinstance(v, float) else int(tot)
    return target


# --------------------------------------------------------------------------- template
class Template:
    def __init__(self, path):
        self.files = {}
        if path.endswith(".zip"):
            with zipfile.ZipFile(path) as z:
                names = [n for n in z.namelist() if not n.endswith("/")]
                tops = {n.split("/")[0] for n in names}
                strip = len(tops) == 1 and all("/" in n for n in names)
                for n in names:
                    self.files[n.split("/", 1)[1] if strip else n] = z.read(n)
        else:
            for root, _, fs in os.walk(path):
                for f in fs:
                    full = os.path.join(root, f)
                    self.files[os.path.relpath(full, path)] = open(full, "rb").read()

    def json(self, rel):
        return json.loads(self.files[rel])


# --------------------------------------------------------------------------- model
class Bundle:
    def __init__(self, template, cluster_name, now_ms, seed=1, version="9.3.3", license_type="enterprise"):
        self.t = template
        self.rng = random.Random(seed)
        self.cluster_name = cluster_name
        self.cluster_uuid = self.uid()
        self.now = now_ms
        self.version = version
        self.license_type = license_type
        self.nodes = []          # list of dicts
        self.indices = []        # list of dicts
        self.data_streams = {}   # name -> dict
        self.ilm_policies = {}   # name -> dict(policy=..., version=, modified=)
        self.slm_policies = {}   # name -> dict
        self.slm_stats = None
        self.repositories = {}
        self.snapshots = []
        self.tasks = []
        self.pending_tasks = []
        self.cluster_settings = {"persistent": {}, "transient": {}}
        self.health_overrides = {}
        self.hot_threads = {}    # node name -> list of text blocks
        self.sar = None
        self.extra_files = {}
        self.master = None

        # template objects
        ns = template.json("nodes_stats.json")
        self.T_NS = list(ns["nodes"].values())[0]
        n = template.json("nodes.json")
        self.T_N = list(n["nodes"].values())[0]
        st = template.json("indices_stats.json")
        k = sorted(st["indices"], key=lambda x: -st["indices"][x]["primaries"]["docs"]["count"])[0]
        self.T_IDX = st["indices"][k]
        self.T_SHARD = self.T_IDX["shards"]["0"][0]
        self.T_TASK = list(list(template.json("tasks.json")["nodes"].values())[0]["tasks"].values())[0]
        self.T_DS = template.json("commercial/data_stream.json")["data_streams"][0]

    # ---- ids
    def uid(self, n=22):
        return base64.urlsafe_b64encode(self.rng.randbytes(16)).decode()[:n]

    # ---- nodes
    def add_node(self, name, roles, cpus=8, ram_gb=64, heap_gb=31, disk_gb=2000, disk_used_pct=40.0, zone="zone-a", **stats):
        tier = next((t for t in ("hot", "warm", "cold", "frozen", "content") if f"data_{t}" in roles), None)
        if tier is None and "master" in roles:
            tier = "master"
        node = dict(id=self.uid(), name=name, roles=sorted(roles), tier=tier, cpus=cpus, ram=ram_gb * GB,
                    heap=int(heap_gb * GB), disk_total=int(disk_gb * GB), disk_used_pct=disk_used_pct, zone=zone,
                    ip=f"10.20.{len(self.nodes) // 250}.{10 + len(self.nodes)}", stats=stats)
        self.nodes.append(node)
        if "master" in roles and self.master is None and stats.get("is_master", True):
            pass
        return node

    def set_master(self, name):
        self.master = self.node(name)

    def node(self, name):
        return next(n for n in self.nodes if n["name"] == name)

    def tier_nodes(self, tier):
        return [n for n in self.nodes if n["tier"] == tier]

    # ---- ILM
    def add_ilm_policy(self, name, phases, version=1, modified_ms=None, managed=False):
        self.ilm_policies[name] = dict(phases=phases, version=version,
                                       modified=modified_ms or self.now - 120 * DAY_MS, managed=managed)

    # ---- indices
    def add_index(self, name, primaries=1, replicas=1, created_ms=None, nodes=None, docs=None, size=None,
                  index_total=None, index_time_ms=None, query_total=None, query_time_ms=None,
                  fetch_total=None, fetch_time_ms=None, segments=None, ds=None, policy=None, phase=None,
                  action="complete", step="complete", phase_time_ms=None, action_time_ms=None, step_time_ms=None,
                  rollover_ms=None, write_load=None, hidden=None, settings_extra=None, ilm_extra=None,
                  phase_exec=None, unassigned=None, mapping=None, merges_current=0, mode="standard",
                  source_mode=None, codec=None, aliases=None, tier_pref=None, deleted_docs=None, shard_patch=None):
        """docs/size/index_total/... may be scalar (split across primaries) or a list per primary."""
        created_ms = created_ms or self.now - DAY_MS

        def per(v, default=0):
            if v is None:
                return [default] * primaries
            if isinstance(v, (list, tuple)):
                return list(v)
            if isinstance(v, float) and isinstance(default, float):
                return [v / primaries] * primaries
            base = int(v // primaries)
            return [base + (1 if i < int(v) % primaries else 0) for i in range(primaries)]

        idx = dict(name=name, uuid=self.uid(), primaries=primaries, replicas=replicas, created=created_ms,
                   ds=ds, policy=policy, phase=phase, action=action, step=step,
                   phase_time=phase_time_ms, action_time=action_time_ms, step_time=step_time_ms,
                   rollover=rollover_ms, hidden=hidden if hidden is not None else (ds is not None),
                   settings_extra=settings_extra or {}, ilm_extra=ilm_extra or {}, phase_exec=phase_exec,
                   mapping=mapping, mode=mode, source_mode=source_mode, codec=codec, aliases=aliases or {},
                   tier_pref=tier_pref, shard_patch=shard_patch or {}, shards=[])
        docs, size = per(docs), per(size)
        itot, itime = per(index_total), per(index_time_ms)
        qtot, qtime = per(query_total), per(query_time_ms)
        ftot, ftime = per(fetch_total), per(fetch_time_ms)
        segs = per(segments, None) if segments is not None else [None] * primaries
        wl = per(write_load, 0.0) if write_load is not None else [None] * primaries
        deld = per(deleted_docs)
        unassigned = unassigned or {}   # {(shard, copy): reason}
        for s in range(primaries):
            alloc = nodes[s] if nodes and isinstance(nodes[0], (list, tuple)) else None
            for c in range(replicas + 1):
                primary = c == 0
                nd = None
                if alloc:
                    nd = alloc[c] if c < len(alloc) else None
                if (s, c) in unassigned:
                    nd = None
                # replicas: same docs/size, slightly less indexing time, half the searches
                share = 1.0 if primary else 0.92
                q_share = 1.0 / (replicas + 1)
                sh = dict(shard=s, primary=primary, node=nd, docs=docs[s], size=size[s], deleted=deld[s],
                          index_total=itot[s], index_time=int(itime[s] * share),
                          query_total=int(qtot[s] * q_share), query_time=int(qtime[s] * q_share),
                          fetch_total=int(ftot[s] * q_share), fetch_time=int(ftime[s] * q_share),
                          segments=segs[s], write_load=wl[s], merges_current=merges_current if primary else 0,
                          unassigned_reason=unassigned.get((s, c)))
                idx["shards"].append(sh)
        self.indices.append(idx)
        if ds:
            self.data_streams.setdefault(ds, dict(name=ds, indices=[], policy=policy, template=None))
            self.data_streams[ds]["indices"].append(idx)
        return idx

    def auto_alloc(self, primaries, replicas, tier_nodes, offset=0):
        """Round-robin allocation that never puts two copies of a shard on the same node."""
        out = []
        n = len(tier_nodes)
        for s in range(primaries):
            row = []
            for c in range(replicas + 1):
                row.append(tier_nodes[(offset + s + c) % n]["name"] if c < n else None)
            out.append(row)
        return out

    # ---- snapshots / SLM
    def add_repository(self, name, rtype="s3", settings=None):
        self.repositories[name] = {"type": rtype, "uuid": self.uid(), "settings": settings or {}}

    def add_snapshot(self, name, repository, indices, data_streams=None, state="SUCCESS", start_ms=None, duration_ms=None):
        self.snapshots.append(dict(snapshot=name, uuid=self.uid(), repository=repository, indices=indices,
                                   data_streams=data_streams or [], state=state, start=start_ms, duration=duration_ms))

    # ---- tasks
    def add_task(self, node, action, description="", running_ms=1000, ttype="transport", parent=None,
                 cancellable=True, status=None):
        self.tasks.append(dict(node=node, action=action, description=description, running=running_ms,
                               type=ttype, parent=parent, cancellable=cancellable, status=status))

    def add_pending(self, source, priority="NORMAL", queue_ms=0, executing=False):
        self.pending_tasks.append(dict(source=source, priority=priority, queue_ms=queue_ms, executing=executing))

    def add_hot_threads(self, node_name, pct, thread, frames, snaps="10/10", other=0.0):
        cpu = pct - other
        block = [f"   {pct:5.1f}% [cpu={cpu:.1f}%, other={other:.1f}%] ({pct * 5:.1f}ms out of 500ms) cpu usage by thread '{thread}'",
                 f"     {snaps} snapshots sharing following {len(frames)} elements"]
        block += [f"       {f}" for f in frames]
        self.hot_threads.setdefault(node_name, []).append("\n".join(block) + "\n   ")

    # ================================================================ rendering
    def _shard_stats(self, idx, sh, node):
        s = copy.deepcopy(self.T_SHARD)
        s["routing"] = {"state": "STARTED", "primary": sh["primary"], "node": node["id"], "relocating_node": None}
        s["docs"] = {"count": sh["docs"], "deleted": sh["deleted"],
                     "total_size_in_bytes": sh["size"], "total_size": ""}
        s["shard_stats"]["total_count"] = 1
        s["store"].update({"size_in_bytes": sh["size"], "total_data_set_size_in_bytes": sh["size"], "reserved_in_bytes": 0})
        ix = s["indexing"]
        ix["index_total"] = sh["index_total"]
        ix["index_time_in_millis"] = sh["index_time"]
        age_ms = max(1, self.now - idx["created"])
        wl = sh["write_load"] if sh["write_load"] is not None else sh["index_time"] / age_ms
        if not sh["primary"] and sh["write_load"] is not None:
            wl *= 0.92
        ix["write_load"] = round(wl, 6)
        writing = idx.get("rollover") is None and sh["index_total"] > 0
        ix["recent_write_load"] = round(wl * (1.15 if writing else 0.0), 6)
        ix["peak_write_load"] = round(wl * (1.6 if sh["index_total"] else 0.0), 6)
        ix["index_current"] = 0
        se = s["search"]
        se.update({"query_total": sh["query_total"], "query_time_in_millis": sh["query_time"],
                   "fetch_total": sh["fetch_total"], "fetch_time_in_millis": sh["fetch_time"],
                   "open_contexts": 0, "query_current": 0, "fetch_current": 0})
        nseg = sh["segments"] if sh["segments"] is not None else (0 if sh["docs"] == 0 else max(1, min(40, int(sh["size"] / (2 * GB)) + 8)))
        s["segments"]["count"] = nseg
        s["merges"].update({"current": sh["merges_current"], "total": int(sh["index_total"] / 50000),
                            "total_time_in_millis": int(sh["index_time"] * 0.35),
                            "total_docs": sh["index_total"] * 2, "total_size_in_bytes": sh["size"] * 2})
        s["refresh"]["total"] = int(age_ms / 1000) if writing else 30
        s["refresh"]["total_time_in_millis"] = int(sh["index_time"] * 0.05)
        s["flush"]["total"] = max(1, int(sh["size"] / (512 * MB)))
        s["translog"].update({"operations": 0, "uncommitted_operations": 0})
        s["bulk"].update({"total_operations": int(sh["index_total"] / 500), "total_time_in_millis": int(sh["index_time"] * 1.05),
                          "total_size_in_bytes": int(sh["size"] * 1.7) if writing or sh["index_total"] else 0,
                          "avg_time_in_millis": 0, "avg_size_in_bytes": 0})
        if s["bulk"]["total_operations"]:
            s["bulk"]["avg_time_in_millis"] = int(s["bulk"]["total_time_in_millis"] / s["bulk"]["total_operations"])
            s["bulk"]["avg_size_in_bytes"] = int(s["bulk"]["total_size_in_bytes"] / s["bulk"]["total_operations"])
        s["commit"]["num_docs"] = sh["docs"]
        s["commit"]["id"] = base64.b64encode(hashlib.md5((idx["name"] + str(sh["shard"])).encode()).digest()).decode()[:22] + "=="
        seq = max(sh["docs"], sh["index_total"]) - 1
        s["seq_no"] = {"max_seq_no": seq, "local_checkpoint": seq, "global_checkpoint": seq}
        s["shard_path"] = {"state_path": "/usr/share/elasticsearch/data", "data_path": "/usr/share/elasticsearch/data",
                           "is_custom_data_path": False}
        s["search_idle"] = False
        def deep(a, b):
            for k, v in b.items():
                if isinstance(v, dict) and isinstance(a.get(k), dict):
                    deep(a[k], v)
                else:
                    a[k] = v
        patch = idx["shard_patch"]
        if patch:
            deep(s, copy.deepcopy(patch.get("primary" if sh["primary"] else "replica", patch.get("all", {}))))
        return humanize(s)

    def render_indices_stats(self):
        nodes = {n["name"]: n for n in self.nodes}
        out = {"_shards": {}, "_all": {}, "indices": {}}
        all_shards, all_prims = [], []
        for idx in self.indices:
            shards = {}
            prims, tots = [], []
            for sh in idx["shards"]:
                if sh["node"] is None:
                    continue
                st = self._shard_stats(idx, sh, nodes[sh["node"]])
                sh["_stats"] = st
                shards.setdefault(str(sh["shard"]), []).append(st)
                tots.append(st)
                if sh["primary"]:
                    prims.append(st)
            e = {"uuid": idx["uuid"], "health": self.index_health(idx), "status": "open"}
            e["primaries"] = humanize(sum_into(copy.deepcopy(self.T_IDX["primaries"]), prims))
            e["total"] = humanize(sum_into(copy.deepcopy(self.T_IDX["total"]), tots))
            e["shards"] = shards
            out["indices"][idx["name"]] = e
            all_shards += tots
            all_prims += prims
        total_copies = sum(len(i["shards"]) for i in self.indices)
        out["_shards"] = {"total": total_copies, "successful": len(all_shards), "failed": 0}
        out["_all"] = {"primaries": humanize(sum_into(copy.deepcopy(self.T_IDX["primaries"]), all_prims)),
                       "total": humanize(sum_into(copy.deepcopy(self.T_IDX["total"]), all_shards))}
        return out

    def index_health(self, idx):
        if any(sh["node"] is None and sh["primary"] for sh in idx["shards"]):
            return "red"
        if any(sh["node"] is None for sh in idx["shards"]):
            return "yellow"
        return "green"

    def cluster_status(self):
        hs = [self.index_health(i) for i in self.indices]
        return "red" if "red" in hs else "yellow" if "yellow" in hs else "green"

    # ---- nodes
    def node_shards(self, node):
        return [(i, sh) for i in self.indices for sh in i["shards"] if sh["node"] == node["name"]]

    def node_disk(self, node):
        data = sum(sh["size"] for _, sh in self.node_shards(node))
        if node["tier"] == "frozen":   # frozen disks are the shared cache, pre-allocated
            return data, int(node["disk_total"] * node["disk_used_pct"] / 100)
        used = max(int(node["disk_total"] * node["disk_used_pct"] / 100), int(data * 1.006) + 2 * GB)
        return data, used

    def size_disks(self):
        """Nodes created with disk_target_pct get a disk sized so that the data they host lands at that ratio."""
        for n in self.nodes:
            tgt = n["stats"].get("disk_target_pct")
            if tgt:
                data = sum(sh["size"] for _, sh in self.node_shards(n))
                n["disk_total"] = max(100 * GB, int((data * 1.006 + 2 * GB) / (tgt / 100) / (10 * GB)) * 10 * GB)
                n["disk_used_pct"] = 0
            _, used = self.node_disk(n)
            if used > n["disk_total"] * 0.995:
                raise ValueError(f"{self.cluster_name}: {n['name']} hosts more data than its disk ({used / GB:.0f} GB > {n['disk_total'] / GB:.0f} GB)")

    def _node_info(self, node):
        n = copy.deepcopy(self.T_N)
        st = node["stats"]
        p = st.get("processors", node["cpus"])
        n.update({"name": node["name"], "host": node["ip"], "ip": node["ip"],
                  "transport_address": f"{node['ip']}:9300", "roles": node["roles"]})
        attrs = {"xpack.installed": "true", "transform.config_version": "10.0.0",
                 "availability_zone": node["zone"], "ml.config_version": "12.0.0"}
        if node["tier"] in ("hot", "warm", "cold", "frozen"):
            attrs["data"] = node["tier"]
        attrs["ml.machine_memory"] = str(node["ram"])
        attrs["ml.allocated_processors"] = str(p)
        attrs["ml.allocated_processors_double"] = f"{float(p)}"
        attrs["ml.max_jvm_size"] = str(node["heap"])
        n["attributes"] = attrs
        s = n["settings"]
        s["cluster"] = {"name": self.cluster_name, "election": {"strategy": "supports_voting_only"},
                        "initial_master_nodes": ""}
        s.pop("discovery", None)
        s["discovery"] = {"seed_hosts": ",".join(m["ip"] for m in self.nodes if "master" in m["roles"])}
        s["node"] = {"name": node["name"], "roles": node["roles"], "attr": {
            "availability_zone": node["zone"], **({"data": node["tier"]} if "data" in attrs else {}),
            "xpack": {"installed": "true"}, "ml": {"machine_memory": str(node["ram"]), "max_jvm_size": str(node["heap"]),
                                                   "allocated_processors": str(p)}}}
        if "processors" in st:
            s["node"]["processors"] = str(st["processors"])
        for k, v in st.get("node_settings", {}).items():
            cur = s
            parts = k.split(".")
            for part in parts[:-1]:
                cur = cur.setdefault(part, {})
            cur[parts[-1]] = v
        n["os"]["available_processors"] = node["cpus"]
        n["os"]["allocated_processors"] = p
        j = n["jvm"]
        j["mem"].update({"heap_init_in_bytes": node["heap"], "heap_max_in_bytes": node["heap"]})
        args = [a for a in j.get("input_arguments", []) if not a.startswith(("-Xms", "-Xmx"))]
        hg = node["heap"] // MB
        j["input_arguments"] = args + [f"-Xms{hg}m", f"-Xmx{hg}m"]
        j["start_time_in_millis"] = self.now - st.get("uptime_ms", 9 * DAY_MS)
        j["start_time"] = iso(j["start_time_in_millis"])
        sizes = default_pool_sizes(p)
        sizes.update(st.get("pool_sizes", {}))
        for name, tp in n["thread_pool"].items():
            if name in sizes:
                tp["size"] = sizes[name]
                if "core" in tp:
                    tp["core"] = 1 if name in ("generic", "management", "snapshot", "snapshot_meta", "flush", "refresh", "warmer") else sizes[name]
                if "max" in tp:
                    tp["max"] = sizes[name]
        n["total_indexing_buffer_in_bytes"] = int(node["heap"] * 0.1)
        return humanize(n)

    def _node_stats(self, node):
        n = copy.deepcopy(self.T_NS)
        st = node["stats"]
        p = st.get("processors", node["cpus"])
        n.update({"name": node["name"], "host": node["ip"], "ip": node["ip"], "timestamp": self.now,
                  "transport_address": f"{node['ip']}:9300", "roles": node["roles"]})
        n["attributes"] = self._node_info(node)["attributes"]
        # OS / process
        cpu = st.get("cpu", 20)
        o = n["os"]
        o["timestamp"] = self.now
        o["cpu"]["percent"] = cpu
        load = st.get("load", round(node["cpus"] * cpu / 100 * 1.05, 2))
        o["cpu"]["load_average"] = {"1m": load, "5m": round(load * 0.97, 2), "15m": round(load * 0.93, 2)}
        o["cpu"]["available_processors"] = node["cpus"]
        free = int(node["ram"] * st.get("os_mem_free_pct", 3) / 100)
        o["mem"].update({"total_in_bytes": node["ram"], "adjusted_total_in_bytes": node["ram"],
                         "free_in_bytes": free, "used_in_bytes": node["ram"] - free,
                         "free_percent": round(free * 100 / node["ram"]), "used_percent": 100 - round(free * 100 / node["ram"])})
        o["swap"] = {"total": "0b", "total_in_bytes": 0, "free": "0b", "free_in_bytes": 0, "used": "0b", "used_in_bytes": 0}
        cg = o["cgroup"]
        quota = st.get("cgroup_quota_cpus")
        uptime = st.get("uptime_ms", 9 * DAY_MS)
        cg["cpuacct"]["usage_nanos"] = int(uptime * 1e6 * node["cpus"] * cpu / 100)
        cg["cpu"]["cfs_quota_micros"] = int(quota * 100000) if quota else -1
        periods = int(uptime / 100) if quota else 0
        thr = st.get("throttled_pct", 0) / 100
        cg["cpu"]["stat"] = {"number_of_elapsed_periods": periods,
                             "number_of_times_throttled": int(periods * thr),
                             "time_throttled_nanos": int(periods * thr * 35_000_000)}
        cg["memory"]["limit_in_bytes"] = str(node["ram"])
        cg["memory"]["usage_in_bytes"] = str(node["ram"] - free)
        n["process"]["cpu"]["percent"] = st.get("process_cpu", cpu)
        n["process"]["cpu"]["total_in_millis"] = int(uptime * node["cpus"] * cpu / 100)
        n["process"]["timestamp"] = self.now
        # JVM
        j = n["jvm"]
        j["timestamp"] = self.now
        j["uptime_in_millis"] = uptime
        heap_pct = st.get("heap_pct", 55)
        used = int(node["heap"] * heap_pct / 100)
        j["mem"].update({"heap_used_in_bytes": used, "heap_used_percent": heap_pct,
                         "heap_committed_in_bytes": node["heap"], "heap_max_in_bytes": node["heap"]})
        pools = j["mem"]["pools"]
        young = int(used * 0.25)
        pools["young"].update({"used_in_bytes": young, "peak_used_in_bytes": int(node["heap"] * 0.6)})
        pools["survivor"].update({"used_in_bytes": int(used * 0.02), "peak_used_in_bytes": int(node["heap"] * 0.05)}) if "survivor" in pools else None
        pools["old"].update({"used_in_bytes": used - young, "max_in_bytes": node["heap"],
                             "peak_used_in_bytes": int(node["heap"] * min(0.99, heap_pct / 100 + 0.08)), "peak_max_in_bytes": node["heap"]})
        sec = uptime / 1000
        yr = st.get("young_gc_per_sec", 0.4)
        yms = st.get("young_gc_avg_ms", 9)
        gc = j["gc"]["collectors"]
        gc["young"].update({"collection_count": int(sec * yr), "collection_time_in_millis": int(sec * yr * yms)})
        gc["old"].update({"collection_count": st.get("old_gc_count", 0),
                          "collection_time_in_millis": st.get("old_gc_count", 0) * st.get("old_gc_avg_ms", 900)})
        if "G1 Concurrent GC" in gc:
            gc["G1 Concurrent GC"].update({"collection_count": int(sec * yr / 40) + st.get("old_gc_count", 0) * 3,
                                           "collection_time_in_millis": int(sec * yr / 40 * 30)})
        j["threads"] = {"count": 120 + p * 12, "peak_count": 140 + p * 12}
        # FS
        _, used_disk = self.node_disk(node)
        fs = n["fs"]
        total = node["disk_total"]
        free_b = total - used_disk
        fs["timestamp"] = self.now
        fs["total"].update({"total_in_bytes": total, "free_in_bytes": free_b, "available_in_bytes": free_b})
        d = fs["data"][0]
        d.update({"mount": "/usr/share/elasticsearch/data (/dev/nvme1n1)", "type": "xfs", "total_in_bytes": total,
                  "free_in_bytes": free_b, "available_in_bytes": free_b,
                  "low_watermark_free_space_in_bytes": int(total * 0.15),
                  "high_watermark_free_space_in_bytes": int(total * 0.10),
                  "flood_stage_free_space_in_bytes": int(total * 0.05)})
        io = st.get("io", {})
        ops_r = io.get("read_ops", int(sec * 40))
        ops_w = io.get("write_ops", int(sec * 60))
        dev = {"device_name": "nvme1n1", "operations": ops_r + ops_w, "read_operations": ops_r,
               "write_operations": ops_w, "read_kilobytes": io.get("read_kb", ops_r * 16),
               "write_kilobytes": io.get("write_kb", ops_w * 64), "io_time_in_millis": io.get("io_time_ms", int(sec * 1000 * 0.08))}
        fs["io_stats"] = {"devices": [dev], "total": {k: v for k, v in dev.items() if k != "device_name"}}
        # thread pools
        sizes = default_pool_sizes(p)
        sizes.update(st.get("pool_sizes", {}))
        ov = st.get("tp", {})
        for name, tp in n["thread_pool"].items():
            size = sizes.get(name, tp.get("threads", 1))
            base_completed = int(sec * {"write": 120, "search": 60, "get": 5, "management": 2, "generic": 3}.get(name, 0.05))
            tp.update({"threads": size if name in sizes and base_completed else min(size, tp.get("threads", 0)),
                       "queue": 0, "active": 0, "rejected": 0, "largest": size, "completed": base_completed})
            if name in ov:
                tp.update(ov[name])
                tp["threads"] = max(tp["threads"], tp.get("active", 0))
                tp["largest"] = max(tp["largest"], tp["threads"])
        # indexing pressure
        ipress = n["indexing_pressure"]["memory"]
        ipress["limit_in_bytes"] = int(node["heap"] * 0.1)
        for k, v in st.get("indexing_pressure", {}).items():
            if k in ipress["current"] or k.replace("current_", "") in ipress["current"]:
                pass
        cur = st.get("ip_current", {})
        for k, v in cur.items():
            ipress["current"][k + "_in_bytes"] = v
        tot = st.get("ip_total", {})
        for k, v in tot.items():
            ipress["total"][k] = v
        # breakers
        for b, v in st.get("breakers_tripped", {}).items():
            n["breakers"][b]["tripped"] = v
        n["breakers"]["parent"]["estimated_size_in_bytes"] = int(used * 0.9)
        n["breakers"]["parent"]["limit_size_in_bytes"] = int(node["heap"] * 0.95)
        # indices aggregate
        shards = [sh["_stats"] for _, sh in self.node_shards(node) if "_stats" in sh]
        agg = sum_into(copy.deepcopy(self.T_NS["indices"]), shards)
        agg["shard_stats"] = {"total_count": len(shards)}
        n["indices"] = agg
        return humanize(n)

    # ---- settings / ILM / DS
    def _settings(self, idx):
        s = {"creation_date_string": iso(idx["created"]), "creation_date": str(idx["created"]),
             "number_of_shards": str(idx["primaries"]), "number_of_replicas": str(idx["replicas"]),
             "uuid": idx["uuid"], "provided_name": idx["name"] if not idx["ds"] else idx["name"],
             "version": {"created_string": self.version, "created": "9060001"}}
        tier = idx["tier_pref"]
        if tier is None:
            tier = {"hot": "data_hot", "warm": "data_warm,data_hot", "cold": "data_cold,data_warm,data_hot",
                    "frozen": "data_frozen"}.get(idx["phase"] or "hot", "data_content")
            if not idx["ds"] and not idx["policy"]:
                tier = "data_content"
        s["routing"] = {"allocation": {"include": {"_tier_preference": tier}}}
        if idx["hidden"]:
            s["hidden"] = "true"
        if idx["policy"]:
            s["lifecycle"] = {"name": idx["policy"]}
        if idx["mode"] != "standard":
            s["mode"] = idx["mode"]
        if idx["codec"]:
            s["codec"] = idx["codec"]
        if idx["source_mode"]:
            s["mapping"] = {"source": {"mode": idx["source_mode"]}}
        def merge(a, b):
            for k, v in b.items():
                if isinstance(v, dict) and isinstance(a.get(k), dict):
                    merge(a[k], v)
                else:
                    a[k] = v
        merge(s, copy.deepcopy(idx["settings_extra"]))
        return {"settings": {"index": s}}

    def _phase_def(self, policy, phase):
        pol = self.ilm_policies.get(policy)
        if not pol or phase not in pol["phases"]:
            return None
        return pol["phases"][phase]

    def _ilm_explain(self, idx):
        if not idx["policy"]:
            return {"index": idx["name"], "managed": False}
        lifecycle = idx["rollover"] or idx["created"]
        phase = idx["phase"] or "hot"
        pt = idx["phase_time"] or (lifecycle if phase != "hot" else idx["created"] + 1500)
        at = idx["action_time"] or pt + 2000
        stt = idx["step_time"] or at + 1000
        e = {"index": idx["name"], "managed": True, "policy": idx["policy"],
             "index_creation_date": iso(idx["created"]), "index_creation_date_millis": idx["created"],
             "time_since_index_creation": human_ms(self.now - idx["created"]),
             "lifecycle_date": iso(lifecycle), "lifecycle_date_millis": lifecycle,
             "age": human_ms(self.now - lifecycle), "age_in_millis": self.now - lifecycle,
             "phase": phase, "phase_time": iso(pt), "phase_time_millis": pt,
             "action": idx["action"], "action_time": iso(at), "action_time_millis": at,
             "step": idx["step"], "step_time": iso(stt), "step_time_millis": stt}
        pol = self.ilm_policies.get(idx["policy"], {})
        pe = idx["phase_exec"] or {}
        pdef = pe.get("phase_definition", self._phase_def(idx["policy"], phase))
        e["phase_execution"] = {"policy": idx["policy"],
                                "phase_definition": pdef or {"min_age": "0ms", "actions": {}},
                                "version": pe.get("version", pol.get("version", 1)),
                                "modified_date": iso(pe.get("modified", pol.get("modified", self.now - 100 * DAY_MS))),
                                "modified_date_in_millis": pe.get("modified", pol.get("modified", self.now - 100 * DAY_MS))}
        e.update(idx["ilm_extra"])
        e["skip"] = False
        return e

    def _data_stream(self, ds):
        d = copy.deepcopy(self.T_DS)
        idxs = sorted(ds["indices"], key=lambda i: i["created"])
        d["name"] = ds["name"]
        d["indices"] = [{"index_name": i["name"], "index_uuid": i["uuid"], "prefer_ilm": True,
                         "ilm_policy": i["policy"], "managed_by": "Index Lifecycle Management" if i["policy"] else "Unmanaged",
                         "index_mode": i["mode"]} for i in idxs]
        last = idxs[-1]["name"]
        try:
            d["generation"] = int(last.rsplit("-", 1)[1])
        except ValueError:
            d["generation"] = len(idxs)
        hs = [self.index_health(i) for i in idxs]
        d["status"] = "RED" if "red" in hs else "YELLOW" if "yellow" in hs else "GREEN"
        typ, rest = ds["name"].split("-", 1)
        d["template"] = ds.get("template") or f"{typ}-{rest.rsplit('-', 1)[0]}"
        d["ilm_policy"] = ds["policy"]
        d["next_generation_managed_by"] = "Index Lifecycle Management" if ds["policy"] else "Unmanaged"
        d["hidden"] = False
        d["system"] = False
        d["index_mode"] = idxs[-1]["mode"]
        d["_meta"] = {"managed": False, "description": "workshop"}
        return d

    def _mapping(self, idx):
        if idx["mapping"]:
            return {"mappings": idx["mapping"]}
        props = {"@timestamp": {"type": "date"}, "message": {"type": "match_only_text"},
                 "host": {"properties": {"name": {"type": "keyword"}, "ip": {"type": "ip"}}},
                 "event": {"properties": {"dataset": {"type": "keyword"}, "outcome": {"type": "keyword"}}},
                 "log": {"properties": {"level": {"type": "keyword"}}},
                 "source": {"properties": {"ip": {"type": "ip"}, "port": {"type": "long"}}},
                 "destination": {"properties": {"ip": {"type": "ip"}, "port": {"type": "long"}}},
                 "data_stream": {"properties": {"type": {"type": "constant_keyword"},
                                                "dataset": {"type": "constant_keyword"},
                                                "namespace": {"type": "constant_keyword"}}}}
        m = {"dynamic": "true", "properties": props}
        if idx["ds"]:
            m["_data_stream_timestamp"] = {"enabled": True}
        return {"mappings": m}

    # ---- health report
    def _health(self):
        ind = {}
        m = self.master
        ind["master_is_stable"] = {"status": "green", "symptom": "The cluster has a stable master node",
                                   "details": {"current_master": {"node_id": m["id"], "name": m["name"]},
                                               "recent_masters": [{"node_id": m["id"], "name": m["name"]}]}}
        ind["repository_integrity"] = ({"status": "green", "symptom": f"All repositories are healthy.",
                                        "details": {"total_repositories": len(self.repositories)}}
                                       if self.repositories else
                                       {"status": "green", "symptom": "No snapshot repositories configured."})
        # disk
        over_high = over_flood = 0
        for n in self.nodes:
            if n["tier"] in ("master", None, "frozen"):
                continue
            _, u = self.node_disk(n)
            pct = u * 100 / n["disk_total"]
            over_high += pct >= 90
            over_flood += pct >= 95
        ro = sum(1 for i in self.indices if i["settings_extra"].get("blocks", {}).get("read_only_allow_delete") == "true")
        ind["disk"] = {"status": "red" if (over_flood or ro) else "yellow" if over_high else "green",
                       "symptom": ("%d indices are not allowed to be updated. %d nodes are out of disk or running low on disk space." % (ro, over_high))
                       if (over_high or ro) else "The cluster has enough available disk space.",
                       "details": {"indices_with_readonly_block": ro,
                                   "nodes_with_enough_disk_space": len([n for n in self.nodes if n["tier"] not in ("master",)]) - over_high,
                                   "nodes_with_unknown_disk_status": 0, "nodes_over_high_watermark": over_high - over_flood,
                                   "nodes_over_flood_stage_watermark": over_flood}}
        nshards = sum(1 for i in self.indices for sh in i["shards"] if not i["settings_extra"].get("store", {}).get("type") == "snapshot")
        ndata = len([n for n in self.nodes if n["tier"] in ("hot", "warm", "cold", "content")])
        per = int(self.cluster_settings["persistent"].get("cluster.max_shards_per_node", 1000))
        ind["shards_capacity"] = {"status": "green" if nshards < ndata * per * 0.9 else "yellow",
                                  "symptom": "The cluster has enough room to add new shards." if nshards < ndata * per * 0.9
                                  else "Cluster is close to reaching the configured maximum number of shards for data nodes.",
                                  "details": {"data": {"max_shards_in_cluster": ndata * per, "current_used_shards": nshards},
                                              "frozen": {"max_shards_in_cluster": max(1, len(self.tier_nodes("frozen"))) * 3000}}}
        un_p = sum(1 for i in self.indices for sh in i["shards"] if sh["node"] is None and sh["primary"])
        un_r = sum(1 for i in self.indices for sh in i["shards"] if sh["node"] is None and not sh["primary"])
        st_p = sum(1 for i in self.indices for sh in i["shards"] if sh["node"] and sh["primary"])
        st_r = sum(1 for i in self.indices for sh in i["shards"] if sh["node"] and not sh["primary"])
        ind["shards_availability"] = {"status": "red" if un_p else "yellow" if un_r else "green",
                                      "symptom": ("This cluster has %d unavailable primary shards, %d unavailable replica shards." % (un_p, un_r))
                                      if (un_p or un_r) else "This cluster has all shards available.",
                                      "details": {"unassigned_primaries": un_p, "initializing_primaries": 0, "creating_primaries": 0,
                                                  "restarting_primaries": 0, "started_primaries": st_p, "unassigned_replicas": un_r,
                                                  "initializing_replicas": 0, "creating_replicas": 0, "restarting_replicas": 0,
                                                  "started_replicas": st_r}}
        ind["data_stream_lifecycle"] = {"status": "green", "symptom": "Data streams are executing their lifecycles without issues"}
        ind["slm"] = ({"status": "green", "symptom": "Snapshot Lifecycle Management is running",
                       "details": {"slm_status": "RUNNING", "policies": len(self.slm_policies)}} if self.slm_policies else
                      {"status": "green", "symptom": "No Snapshot Lifecycle Management policies configured",
                       "details": {"slm_status": "RUNNING", "policies": 0}})
        ind["ilm"] = {"status": "green", "symptom": "Index Lifecycle Management is running",
                      "details": {"policies": len(self.ilm_policies), "stagnating_indices": 0, "ilm_status": "RUNNING"}}
        ind["file_settings"] = {"status": "green", "symptom": "File-based settings are inactive"}
        for k, v in self.health_overrides.items():
            ind.setdefault(k, {}).update(v)
        order = {"green": 0, "unknown": 1, "yellow": 2, "red": 3}
        status = max((v["status"] for v in ind.values()), key=lambda s: order.get(s, 0))
        return {"status": status, "cluster_name": self.cluster_name, "indicators": ind}

    # ---- cat helpers
    @staticmethod
    def table(headers, rows, right=()):
        cols = list(zip(*([headers] + rows))) if rows else [[h] for h in headers]
        widths = [max(len(str(x)) for x in c) for c in cols]
        lines = []
        for r in [headers] + rows:
            cells = []
            for i, x in enumerate(r):
                x = str(x)
                cells.append(x.rjust(widths[i]) if (i in right and r is not headers) else x.ljust(widths[i]))
            lines.append(" ".join(cells).rstrip())
        return "\n".join(lines) + "\n"

    def role_abbr(self, roles):
        m = {"data": "d", "data_cold": "c", "data_content": "s", "data_frozen": "f", "data_hot": "h",
             "data_warm": "w", "ingest": "i", "master": "m", "ml": "l", "remote_cluster_client": "r",
             "transform": "t", "voting_only": "v"}
        return "".join(sorted(m[r] for r in roles if r in m)) or "-"

    # ---- tasks rendering
    def _tasks(self):
        out = {"nodes": {}}
        tid = 1000
        for n in self.nodes:
            out["nodes"][n["id"]] = {"name": n["name"], "transport_address": f"{n['ip']}:9300", "host": n["ip"],
                                     "ip": f"{n['ip']}:9300", "roles": n["roles"],
                                     "attributes": self._node_info(n)["attributes"], "tasks": {}}
        for t in self.tasks:
            n = self.node(t["node"])
            tid += self.rng.randint(1, 900)
            task = copy.deepcopy(self.T_TASK)
            start = self.now - t["running"]
            task.update({"node": n["id"], "id": tid, "type": t["type"], "action": t["action"],
                         "description": t["description"], "start_time": iso(start), "start_time_in_millis": start,
                         "running_time": human_ms(t["running"]), "running_time_in_nanos": int(t["running"] * 1e6),
                         "cancellable": t["cancellable"], "cancelled": False, "headers": {}})
            if t["status"] is not None:
                task["status"] = t["status"]
            else:
                task.pop("status", None)
            if t["parent"]:
                task["parent_task_id"] = t["parent"]
            else:
                task.pop("parent_task_id", None)
            out["nodes"][n["id"]]["tasks"][f"{n['id']}:{tid}"] = task
        return out

    # ---- SAR
    @staticmethod
    def sar_text(host, cpus, date, rows):
        """rows: list of dicts per 10-minute sample with keys usr, sys, iowait, idle, majflt, fault, tps, rkB, wkB,
        await, util, runq, ld1, ld5, ld15, blocked, memused_pct, kbcached."""
        out = [f"Linux 5.15.0-1052-aws ({host}) \t{date} \t_x86_64_\t({cpus} CPU)", ""]
        def section(header, fmt):
            out.append("12:00:01 AM " + header)
            acc = []
            for i, r in enumerate(rows):
                t = dt.datetime(2000, 1, 1, 0, 0, 1) + dt.timedelta(minutes=10 * (i + 1))
                ts = t.strftime("%I:%M:%S %p")
                vals = fmt(r)
                acc.append(vals)
                out.append(f"{ts} {vals}")
            out.append("Average: " + acc[-1] if acc else "Average:")
            out.append("")
        section("CPU %usr %nice %sys %iowait %steal %irq %soft %guest %gnice %idle",
                lambda r: "all %.2f 0.00 %.2f %.2f 0.00 0.00 %.2f 0.00 0.00 %.2f" % (r["usr"], r["sys"], r["iowait"], r.get("soft", 0.8), r["idle"]))
        section("proc/s cswch/s", lambda r: "%.2f %.2f" % (r.get("proc", 3.1), r.get("cswch", 42000)))
        section("pswpin/s pswpout/s", lambda r: "0.00 0.00")
        section("pgpgin/s pgpgout/s fault/s majflt/s pgfree/s pgscank/s pgscand/s pgsteal/s %vmeff",
                lambda r: "%.2f %.2f %.2f %.2f %.2f %.2f 0.00 %.2f %.2f" % (r["rkB"], r["wkB"], r["fault"], r["majflt"], r["fault"] * 1.4, r.get("pgscank", 0), r.get("pgsteal", 0), r.get("vmeff", 0)))
        section("tps rtps wtps dtps bread/s bwrtn/s bdscd/s",
                lambda r: "%.2f %.2f %.2f 0.00 %.2f %.2f 0.00" % (r["tps"], r["tps"] * r.get("rshare", 0.5), r["tps"] * (1 - r.get("rshare", 0.5)), r["rkB"] * 2, r["wkB"] * 2))
        section("kbmemfree kbavail kbmemused %memused kbbuffers kbcached kbcommit %commit kbactive kbinact kbdirty kbanonpg kbslab kbkstack kbpgtbl kbvmused",
                lambda r: "%d %d %d %.2f 2048 %d %d %.2f %d %d 1024 %d 512000 16384 65536 120000" % (
                    r["kbfree"], r["kbfree"] + r["kbcached"], r["kbused"], r["memused_pct"], r["kbcached"],
                    r["kbused"], r["memused_pct"], r["kbused"], r["kbcached"], int(r["kbused"] * 0.95)))
        section("runq-sz plist-sz ldavg-1 ldavg-5 ldavg-15 blocked",
                lambda r: "%d 1450 %.2f %.2f %.2f %d" % (r["runq"], r["ld1"], r["ld5"], r["ld15"], r["blocked"]))
        section("DEV tps rkB/s wkB/s dkB/s areq-sz aqu-sz await %util",
                lambda r: "nvme1n1 %.2f %.2f %.2f 0.00 %.2f %.2f %.2f %.2f" % (r["tps"], r["rkB"], r["wkB"], (r["rkB"] + r["wkB"]) / max(r["tps"], 1), r["await"] * r["tps"] / 1000, r["await"], r["util"]))
        return "\n".join(out) + "\n"

    # ================================================================ write
    def build_files(self):
        f = {}
        J = lambda o: json.dumps(o, indent=2).encode()
        if self.master is None:
            self.master = next(n for n in self.nodes if "master" in n["roles"])
        self.size_disks()
        # sanity: disk used never below the data hosted
        # indices stats first (fills sh['_stats'] used by node stats)
        istats = self.render_indices_stats()
        f["indices_stats.json"] = J(istats)
        f["nodes.json"] = J({"_nodes": {"total": len(self.nodes), "successful": len(self.nodes), "failed": 0},
                             "cluster_name": self.cluster_name, "nodes": {n["id"]: self._node_info(n) for n in self.nodes}})
        f["nodes_stats.json"] = J({"_nodes": {"total": len(self.nodes), "successful": len(self.nodes), "failed": 0},
                                   "cluster_name": self.cluster_name, "nodes": {n["id"]: self._node_stats(n) for n in self.nodes}})
        v = self.t.json("version.json")
        v.update({"name": self.master["name"], "cluster_name": self.cluster_name, "cluster_uuid": self.cluster_uuid})
        f["version.json"] = J(v)
        f["settings.json"] = J({i["name"]: self._settings(i) for i in self.indices})
        f["mapping.json"] = J({i["name"]: self._mapping(i) for i in self.indices})
        f["alias.json"] = J({i["name"]: {"aliases": i["aliases"]} for i in self.indices})
        f["cluster_settings.json"] = J(self.cluster_settings)
        defs = self.t.json("cluster_settings_defaults.json")
        defs["persistent"] = self.cluster_settings["persistent"]
        defs["transient"] = self.cluster_settings["transient"]
        defs["defaults"]["cluster.name"] = self.cluster_name
        f["cluster_settings_defaults.json"] = J(defs)
        lic = self.t.json("licenses.json")
        lic["license"].update({"type": self.license_type, "issued_to": self.cluster_name, "issuer": "API",
                               "issue_date_in_millis": self.now - 200 * DAY_MS, "issue_date": iso(self.now - 200 * DAY_MS),
                               "expiry_date_in_millis": self.now + 165 * DAY_MS, "expiry_date": iso(self.now + 165 * DAY_MS),
                               "max_resource_units": 64 if self.license_type == "enterprise" else None,
                               "max_nodes": None if self.license_type == "enterprise" else 1000,
                               "uid": str(self.rng.getrandbits(64))})
        f["licenses.json"] = J(lic)
        health = self._health()
        f["internal_health.json"] = J(health)
        nshards = [(i, sh) for i in self.indices for sh in i["shards"]]
        un = [x for x in nshards if x[1]["node"] is None]
        ch = {"cluster_name": self.cluster_name, "status": self.cluster_status(), "timed_out": False,
              "number_of_nodes": len(self.nodes),
              "number_of_data_nodes": len([n for n in self.nodes if any(r.startswith("data") for r in n["roles"])]),
              "active_primary_shards": sum(1 for _, s in nshards if s["primary"] and s["node"]),
              "active_shards": len(nshards) - len(un), "relocating_shards": 0, "initializing_shards": 0,
              "unassigned_shards": len(un), "unassigned_primary_shards": sum(1 for _, s in un if s["primary"]),
              "delayed_unassigned_shards": 0,
              "number_of_pending_tasks": len(self.pending_tasks), "number_of_in_flight_fetch": 0,
              "task_max_waiting_in_queue_millis": max([p["queue_ms"] for p in self.pending_tasks] or [0]),
              "active_shards_percent_as_number": round((len(nshards) - len(un)) * 100 / max(1, len(nshards)), 1)}
        f["cluster_health.json"] = J(ch)
        f["tasks.json"] = J(self._tasks())
        f["cluster_pending_tasks.json"] = J({"tasks": [
            {"insert_order": 5000 + k, "priority": p["priority"], "source": p["source"], "executing": p["executing"],
             "time_in_queue_millis": p["queue_ms"], "time_in_queue": human_ms(p["queue_ms"])}
            for k, p in enumerate(self.pending_tasks)]})
        f["repositories.json"] = J(self.repositories)
        snaps = []
        for s in self.snapshots:
            snaps.append({"snapshot": s["snapshot"], "uuid": s["uuid"], "repository": s["repository"],
                          "indices": s["indices"], "data_streams": s["data_streams"], "state": s["state"]})
        f["snapshot.json"] = J({"snapshots": snaps, "total": len(snaps), "remaining": 0})
        f["count.json"] = J({"count": sum(sh["docs"] for i in self.indices for sh in i["shards"] if sh["primary"]),
                             "_shards": {"total": len(nshards), "successful": len(nshards) - len(un), "skipped": 0, "failed": 0}})
        f["master.json"] = J([{"id": self.master["id"], "host": self.master["ip"], "ip": self.master["ip"], "node": self.master["name"]}])
        f["nodes_short.json"] = J([{"name": n["name"], "id": n["id"], "master": "*" if n is self.master else "-",
                                    "ip": n["ip"], "role": self.role_abbr(n["roles"])} for n in self.nodes])
        # commercial
        f["commercial/data_stream.json"] = J({"data_streams": [self._data_stream(d) for d in self.data_streams.values()]})
        expl = {i["name"]: self._ilm_explain(i) for i in self.indices}
        f["commercial/ilm_explain.json"] = J({"indices": expl})
        f["commercial/ilm_explain_only_errors.json"] = J({"indices": {k: v for k, v in expl.items() if v.get("step") == "ERROR"}})
        pols = {}
        for name, p in self.ilm_policies.items():
            used = [i["name"] for i in self.indices if i["policy"] == name]
            pols[name] = {"version": p["version"], "modified_date": iso(p["modified"]),
                          "policy": {"phases": p["phases"], **({"_meta": {"managed": True}} if p["managed"] else {})},
                          "in_use_by": {"indices": used,
                                        "data_streams": sorted({i["ds"] for i in self.indices if i["policy"] == name and i["ds"]}),
                                        "composable_templates": []}}
        f["commercial/ilm_policies.json"] = J(pols)
        slm = {}
        for name, p in self.slm_policies.items():
            slm[name] = p
        f["commercial/slm_policies.json"] = J(slm)
        f["commercial/slm_status.json"] = J({"operation_mode": "RUNNING"})
        f["commercial/slm_stats.json"] = J(self.slm_stats or {
            "retention_runs": 0, "retention_failed": 0, "retention_timed_out": 0, "retention_deletion_time": "0s",
            "retention_deletion_time_millis": 0, "total_snapshots_taken": 0, "total_snapshots_failed": 0,
            "total_snapshots_deleted": 0, "total_snapshot_deletion_failures": 0, "policy_stats": []})
        mounted = [i for i in self.indices if i["settings_extra"].get("store", {}).get("type") == "snapshot"]
        f["commercial/searchable_snapshots_stats.json"] = J({
            "_shards": {"total": len(mounted), "successful": len(mounted), "failed": 0},
            "total": [], "indices": {i["name"]: {"total": []} for i in mounted}})
        frozen = self.tier_nodes("frozen")
        f["commercial/searchable_snapshots_cache_stats.json"] = J({"nodes": {
            n["id"]: {"shared_cache": dict(reads=900_000, bytes_read_in_bytes=900_000 * 64 * KB, writes=120_000,
                                           bytes_written_in_bytes=120_000 * 16 * MB, evictions=n["stats"].get("cache_evictions", 4_000),
                                           num_regions=int(n["disk_total"] * 0.9 / (16 * MB)),
                                           size_in_bytes=int(n["disk_total"] * 0.9), region_size_in_bytes=16 * MB)}
            for n in frozen}})
        # cat
        f["cat/cat_master.txt"] = f"{self.master['id']} {self.master['ip']} {self.master['ip']} {self.master['name']}\n".encode()
        f["cat/cat_health.txt"] = self.table(
            ["epoch", "timestamp", "cluster", "status", "node.total", "node.data", "shards", "pri", "relo", "init",
             "unassign", "unassign.pri", "pending_tasks", "max_task_wait_time", "active_shards_percent"],
            [[str(self.now // 1000), dt.datetime.fromtimestamp(self.now / 1000, dt.timezone.utc).strftime("%H:%M:%S"),
              self.cluster_name, ch["status"], ch["number_of_nodes"], ch["number_of_data_nodes"], ch["active_shards"],
              ch["active_primary_shards"], 0, 0, ch["unassigned_shards"], ch["unassigned_primary_shards"],
              ch["number_of_pending_tasks"], human_ms(ch["task_max_waiting_in_queue_millis"]) if ch["task_max_waiting_in_queue_millis"] else "-",
              f"{ch['active_shards_percent_as_number']}%"]]).encode()
        nsmap = json.loads(f["nodes_stats.json"])["nodes"]
        rows = []
        for n in self.nodes:
            s = nsmap[n["id"]]
            _, used = self.node_disk(n)
            rows.append([n["ip"], s["jvm"]["mem"]["heap_used_percent"], s["os"]["mem"]["used_percent"],
                         s["os"]["cpu"]["percent"], s["os"]["cpu"]["load_average"]["1m"],
                         s["os"]["cpu"]["load_average"]["5m"], s["os"]["cpu"]["load_average"]["15m"],
                         self.role_abbr(n["roles"]), "*" if n is self.master else "-", n["name"],
                         human_bytes(n["disk_total"]), human_bytes(used), f"{used * 100 / n['disk_total']:.2f}"])
        f["cat/cat_nodes.txt"] = self.table(["ip", "heap.percent", "ram.percent", "cpu", "load_1m", "load_5m", "load_15m",
                                             "node.role", "master", "name", "disk.total", "disk.used", "disk.used_percent"],
                                            rows, right=(1, 2, 3, 4, 5, 6, 10, 11, 12)).encode()
        rows = []
        for n in self.nodes:
            if not any(r.startswith("data") for r in n["roles"]):
                continue
            data, used = self.node_disk(n)
            sh = len(self.node_shards(n))
            rows.append([sh, 0, human_bytes(data), human_bytes(used), human_bytes(n["disk_total"] - used),
                         human_bytes(n["disk_total"]), int(used * 100 / n["disk_total"]), n["ip"], n["ip"], n["name"],
                         self.role_abbr(n["roles"])])
        unassigned_count = len(un)
        if unassigned_count:
            rows.append([unassigned_count, "", "", "", "", "", "", "", "", "UNASSIGNED", ""])
        f["cat/cat_allocation.txt"] = self.table(["shards", "shards.undesired", "disk.indices", "disk.used", "disk.avail",
                                                  "disk.total", "disk.percent", "host", "ip", "node", "node.role"],
                                                 rows, right=(0, 1, 2, 3, 4, 5, 6)).encode()
        nmap = {n["name"]: n for n in self.nodes}
        rows = []
        for i in sorted(self.indices, key=lambda x: x["name"]):
            for sh in sorted(i["shards"], key=lambda s: (s["shard"], not s["primary"])):
                nd = nmap.get(sh["node"])
                rows.append([i["name"], sh["shard"], "p" if sh["primary"] else "r",
                             "STARTED" if nd else "UNASSIGNED", sh["docs"] if nd else "",
                             human_bytes(sh["size"]) if nd else "", human_bytes(sh["size"]) if nd else "",
                             nd["ip"] if nd else "", nd["name"] if nd else (sh["unassigned_reason"] or "")])
        f["cat/cat_shards.txt"] = self.table(["index", "shard", "prirep", "state", "docs", "store", "dataset", "ip", "node"],
                                             rows, right=(4, 5, 6)).encode()
        rows = []
        for i in sorted(self.indices, key=lambda x: x["name"]):
            e = istats["indices"].get(i["name"])
            docs = sum(sh["docs"] for sh in i["shards"] if sh["primary"])
            pri = sum(sh["size"] for sh in i["shards"] if sh["primary"])
            tot = sum(sh["size"] for sh in i["shards"] if sh["node"])
            rows.append([self.index_health(i), "open", i["name"], i["uuid"], i["primaries"], i["replicas"], docs,
                         sum(sh["deleted"] for sh in i["shards"] if sh["primary"]), human_bytes(tot), human_bytes(pri)])
        f["cat/cat_indices.txt"] = self.table(["health", "status", "index", "uuid", "pri", "rep", "docs.count",
                                               "docs.deleted", "store.size", "pri.store.size"], rows,
                                              right=(4, 5, 6, 7, 8, 9)).encode()
        rows = []
        for n in self.nodes:
            for name, tp in sorted(nsmap[n["id"]]["thread_pool"].items()):
                rows.append([n["name"], name, tp["active"], tp["queue"], tp["rejected"]])
        f["cat/cat_thread_pool.txt"] = self.table(["node_name", "name", "active", "queue", "rejected"], rows, right=(2, 3, 4)).encode()
        f["cat/cat_pending_tasks.txt"] = self.table(["insertOrder", "timeInQueue", "priority", "source"],
                                                    [[5000 + k, human_ms(p["queue_ms"]), p["priority"], p["source"]]
                                                     for k, p in enumerate(self.pending_tasks)]).encode()
        f["cat/cat_repositories.txt"] = self.table(["id", "type"], [[k, v["type"]] for k, v in self.repositories.items()]).encode()
        f["cat/cat_count.txt"] = self.table(["epoch", "timestamp", "count"], [[self.now // 1000, "09:00:00", json.loads(f["count.json"])["count"]]]).encode()
        rows = []
        for i in self.indices:
            for a, props in i["aliases"].items():
                rows.append([a, i["name"], "-", "-", "-", str(props.get("is_write_index", "-")).lower()])
        f["cat/cat_aliases.txt"] = self.table(["alias", "index", "filter", "routing.index", "routing.search", "is_write_index"], rows).encode()
        # hot threads
        ht = []
        ts = iso(self.now)
        for n in self.nodes:
            ht.append(f"::: {{{n['name']}}}{{{n['id']}}}{{{self.uid()}}}{{{n['name']}}}{{{n['ip']}}}{{{n['ip']}:9300}}{{{self.role_abbr(n['roles'])}}}{{{self.version}}}{{8000099-9060001}}{{availability_zone={n['zone']}, xpack.installed=true}}")
            ht.append(f"   Hot threads at {ts}, interval=500ms, busiestThreads=3, ignoreIdleThreads=true:")
            ht.append("   ")
            for b in self.hot_threads.get(n["name"], []):
                ht.append(b)
            ht.append("")
        f["nodes_hot_threads.txt"] = "\n".join(ht).encode()
        if self.sar:
            f["syscalls/sar.txt"] = self.sar.encode()
        for rel in KEEP_FROM_TEMPLATE:
            if rel in self.t.files:
                f[rel] = self.t.files[rel]
        f.update({k: (v if isinstance(v, bytes) else v.encode()) for k, v in self.extra_files.items()})
        # manifest
        man = self.t.json("diagnostic_manifest.json")
        stamp = dt.datetime.fromtimestamp(self.now / 1000, dt.timezone.utc)
        fname = f"api-diagnostics-{stamp.strftime('%Y%m%d-%H%M%S')}"
        man.update({"timestamp": iso(self.now), "collection_date_millis": self.now, "version": self.version,
                    "identifiers": {"filename": fname + ".zip"}})
        present = {os.path.splitext(os.path.basename(k))[0] for k in f}
        alias_map = {"internal_health": "internal_health", "settings": "settings", "snapshot": "snapshot"}
        man["requested_apis"] = {k: v for k, v in man["requested_apis"].items()
                                 if k in present or k in ("cluster",)}
        for k in man["requested_apis"]:
            src = next((p for p in f if os.path.splitext(os.path.basename(p))[0] == k), None)
            if src:
                man["requested_apis"][k]["response_size_bytes"] = len(f[src])
        f["diagnostic_manifest.json"] = J(man)
        return fname, f

    def write_zip(self, out_dir, label):
        fname, files = self.build_files()
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, f"{label}.zip")
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for rel in sorted(files):
                z.writestr(f"{fname}/{rel}", files[rel])
        return path
