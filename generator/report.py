#!/usr/bin/env python3
"""Prints what a participant would see in ESDiag: per-node figures and the main per-index signals."""
import sys
from collections import defaultdict

from validate import check

GB = 1024 ** 3


def report(path):
    errs, J = check(path)
    ns = J["nodes_stats.json"]["nodes"]
    st = J["indices_stats.json"]["indices"]
    per_node = defaultdict(lambda: dict(shards=0, empty=0, idx_ms=0, data=0, q_ms=0))
    tot_idx = 0
    for name, idx in st.items():
        for sid, copies in idx["shards"].items():
            for c in copies:
                n = c["routing"]["node"]
                p = per_node[n]
                p["shards"] += 1
                p["empty"] += c["docs"]["count"] == 0
                p["idx_ms"] += c["indexing"]["index_time_in_millis"]
                p["data"] += c["store"]["size_in_bytes"]
                p["q_ms"] += c["search"]["query_time_in_millis"]
                tot_idx += c["indexing"]["index_time_in_millis"]
    print(f"== {path}  status={J['cluster_health.json']['status']}  errors={len(errs)}")
    print(f"{'node':13} {'cpu':>3} {'heap':>4} {'disk%':>6} {'shards':>6} {'empty':>5} {'idx%':>5} {'yGC/s':>6} {'write q/rej':>14} {'search q/rej':>14} {'fm q':>4} {'thr%':>5}")
    for nid, n in ns.items():
        p = per_node[nid]
        fs = n["fs"]["total"]
        disk = 100 * (1 - fs["available_in_bytes"] / fs["total_in_bytes"])
        tp = n["thread_pool"]
        ygc = n["jvm"]["gc"]["collectors"]["young"]["collection_count"] / (n["jvm"]["uptime_in_millis"] / 1000)
        cg = n["os"]["cgroup"]["cpu"]["stat"]
        thr = 100 * cg["number_of_times_throttled"] / max(1, cg["number_of_elapsed_periods"])
        print(f"{n['name']:13} {n['os']['cpu']['percent']:>3} {n['jvm']['mem']['heap_used_percent']:>4} {disk:>6.1f} {p['shards']:>6} {p['empty']:>5} "
              f"{100 * p['idx_ms'] / max(1, tot_idx):>5.1f} {ygc:>6.1f} {str(tp['write']['queue']) + '/' + str(tp['write']['rejected']):>14} "
              f"{str(tp['search']['queue']) + '/' + str(tp['search']['rejected']):>14} {tp['force_merge']['queue']:>4} {thr:>5.1f}")
    top = sorted(st.items(), key=lambda kv: -kv[1]["total"]["indexing"]["index_time_in_millis"])[:3]
    for name, idx in top:
        print(f"  top indexing: {name}  {100 * idx['total']['indexing']['index_time_in_millis'] / max(1, tot_idx):.1f}%  pri={idx['primaries']['shard_stats']['total_count']}  "
              f"pri.size={idx['primaries']['store']['size_in_bytes'] / GB:.1f}GB")
    n_idx, n_sh = len(st), sum(len(c) for i in st.values() for c in i["shards"].values())
    empty = sum(1 for i in st.values() for c in i["shards"].values() for x in c if x["docs"]["count"] == 0)
    print(f"  indices={n_idx} started shards={n_sh} empty shards={empty} snapshots={len(J['snapshot.json']['snapshots'])} "
          f"pending={len(J['cluster_pending_tasks.json']['tasks'])} health={J['internal_health.json']['status']}")
    for e in errs[:5]:
        print("  !!", e)


if __name__ == "__main__":
    for p in sys.argv[1:]:
        report(p)
