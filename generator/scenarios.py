#!/usr/bin/env python3
"""
Build the 10 ESDiag workshop bundles.

usage: python3 scenarios.py <template: elasticsearch-api-diagnostics-9.3.3.zip> <output dir> [scenario numbers...]
The template is tests/archives/elasticsearch-api-diagnostics-9.3.3.zip from github.com/elastic/esdiag.
"""
import datetime as dt
import sys

from esdiag_synth import Bundle, Template, GB, MB, KB, DAY_MS, HOUR_MS, human_ms

NOW = int(dt.datetime(2026, 12, 3, 9, 0, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
MIN_MS = 60_000

ES = "app/org.elasticsearch.server@9.3.3/org.elasticsearch"
LU = "app/org.apache.lucene.core@10.3.2/org.apache.lucene"
JB = "java.base@25.0.2"
POOL_TAIL = [f"{ES}.common.util.concurrent.AbstractRunnable.run(AbstractRunnable.java:27)",
             f"{JB}/java.util.concurrent.ThreadPoolExecutor.runWorker(ThreadPoolExecutor.java:1095)",
             f"{JB}/java.util.concurrent.ThreadPoolExecutor$Worker.run(ThreadPoolExecutor.java:619)",
             f"{JB}/java.lang.Thread.run(Thread.java:1474)"]
WRITE_STACK = [f"{LU}.index.IndexingChain.processDocument(IndexingChain.java:560)",
               f"{LU}.index.DocumentsWriterPerThread.updateDocuments(DocumentsWriterPerThread.java:263)",
               f"{LU}.index.IndexWriter.addDocuments(IndexWriter.java:1561)",
               f"{ES}.index.engine.InternalEngine.addDocs(InternalEngine.java:1349)",
               f"{ES}.index.engine.InternalEngine.indexIntoLucene(InternalEngine.java:1285)",
               f"{ES}.index.engine.InternalEngine.index(InternalEngine.java:1158)",
               f"{ES}.index.shard.IndexShard.index(IndexShard.java:1093)",
               f"{ES}.action.bulk.TransportShardBulkAction.executeBulkItemRequest(TransportShardBulkAction.java:390)",
               f"{ES}.action.bulk.TransportShardBulkAction$2.doRun(TransportShardBulkAction.java:206)"] + POOL_TAIL
SEARCH_AGG_STACK = [f"{ES}.search.aggregations.bucket.terms.MapStringTermsAggregator$StandardTermsResults.buildResult(MapStringTermsAggregator.java:481)",
                    f"{ES}.search.aggregations.bucket.terms.MapStringTermsAggregator.buildAggregations(MapStringTermsAggregator.java:139)",
                    f"{ES}.search.aggregations.AggregationPhase.execute(AggregationPhase.java:84)",
                    f"{ES}.search.query.QueryPhase.executeQuery(QueryPhase.java:168)",
                    f"{ES}.search.SearchService.executeQueryPhase(SearchService.java:766)",
                    f"{ES}.search.SearchService.lambda$executeQueryPhase$7(SearchService.java:631)"] + POOL_TAIL
IO_STACK = [f"{JB}/jdk.internal.misc.ScopedMemoryAccess.copyMemoryInternal(ScopedMemoryAccess.java:153)",
            f"{JB}/jdk.internal.foreign.AbstractMemorySegmentImpl.copy(AbstractMemorySegmentImpl.java:712)",
            f"{LU}.store.MemorySegmentIndexInput.readBytes(MemorySegmentIndexInput.java:243)",
            f"{LU}.codecs.lucene90.compressing.Lucene90CompressingStoredFieldsReader.document(Lucene90CompressingStoredFieldsReader.java:603)",
            f"{ES}.search.fetch.FetchPhaseDocsIterator.iterate(FetchPhaseDocsIterator.java:70)",
            f"{ES}.search.fetch.FetchPhase.buildSearchHits(FetchPhase.java:202)",
            f"{ES}.search.SearchService.executeFetchPhase(SearchService.java:938)"] + POOL_TAIL
IO_STACK2 = [f"{LU}.store.MemorySegmentIndexInput$SingleSegmentImpl.readByte(MemorySegmentIndexInput.java:558)",
             f"{LU}.codecs.lucene912.Lucene912PostingsReader$BlockDocsEnum.refillDocs(Lucene912PostingsReader.java:437)",
             f"{LU}.search.Weight$DefaultBulkScorer.scoreAll(Weight.java:303)",
             f"{ES}.search.internal.ContextIndexSearcher.searchLeaf(ContextIndexSearcher.java:578)",
             f"{ES}.search.query.QueryPhase.executeQuery(QueryPhase.java:168)",
             f"{ES}.search.SearchService.executeQueryPhase(SearchService.java:766)"] + POOL_TAIL
FORCEMERGE_STACK = [f"{LU}.codecs.lucene90.Lucene90DocValuesConsumer.writeValues(Lucene90DocValuesConsumer.java:206)",
                    f"{LU}.index.SegmentMerger.mergeDocValues(SegmentMerger.java:154)",
                    f"{LU}.index.IndexWriter.mergeMiddle(IndexWriter.java:5279)",
                    f"{LU}.index.IndexWriter.merge(IndexWriter.java:4743)",
                    f"{ES}.index.engine.ElasticsearchConcurrentMergeScheduler.doMerge(ElasticsearchConcurrentMergeScheduler.java:118)",
                    f"{LU}.index.ConcurrentMergeScheduler$MergeThread.run(ConcurrentMergeScheduler.java:700)"]
FM_WAIT_STACK = [f"{JB}/java.lang.Object.wait0(Native Method)",
                 f"{LU}.index.IndexWriter.doWait(IndexWriter.java:5698)",
                 f"{LU}.index.IndexWriter.forceMerge(IndexWriter.java:2240)",
                 f"{ES}.index.engine.InternalEngine.forceMerge(InternalEngine.java:2394)",
                 f"{ES}.index.shard.IndexShard.forceMerge(IndexShard.java:1512)",
                 f"{ES}.action.admin.indices.forcemerge.TransportForceMergeAction.lambda$shardOperation$3(TransportForceMergeAction.java:105)"] + POOL_TAIL
SNAP_DELETE_STACK = [f"{JB}/sun.nio.ch.SocketDispatcher.read0(Native Method)",
                     "software.amazon.awssdk.http.apache.internal.conn.ClientConnectionRequestFactory$DelegatingConnectionRequest.get(ClientConnectionRequestFactory.java:92)",
                     "org.elasticsearch.repositories.s3.S3BlobContainer.deleteBlobsIgnoringIfNotExists(S3BlobContainer.java:313)",
                     f"{ES}.repositories.blobstore.BlobStoreRepository$SnapshotsDeletion.cleanupUnlinkedShardLevelBlobs(BlobStoreRepository.java:1611)",
                     f"{ES}.repositories.blobstore.BlobStoreRepository$SnapshotsDeletion.writeUpdatedShardMetadataAndComputeDeletes(BlobStoreRepository.java:1388)",
                     f"{ES}.repositories.blobstore.BlobStoreRepository.deleteSnapshots(BlobStoreRepository.java:1098)",
                     f"{ES}.snapshots.SnapshotsService$SnapshotsDeletionsQueue.deleteSnapshotsFromRepository(SnapshotsService.java:2618)"] + POOL_TAIL
SNAP_META_STACK = [f"{ES}.repositories.blobstore.BlobStoreRepository.getRepositoryData(BlobStoreRepository.java:2190)",
                   f"{ES}.repositories.RepositoryData.snapshotsToXContent(RepositoryData.java:719)",
                   f"{ES}.repositories.blobstore.BlobStoreRepository.writeIndexGen(BlobStoreRepository.java:2508)",
                   f"{ES}.snapshots.SnapshotsService$SnapshotsDeletionsQueue.deleteSnapshotsFromRepository(SnapshotsService.java:2602)"] + POOL_TAIL
IDLE_STACK = [f"{JB}/jdk.internal.misc.Unsafe.park(Native Method)",
              f"{JB}/java.util.concurrent.locks.LockSupport.park(LockSupport.java:369)",
              f"{JB}/java.util.concurrent.LinkedTransferQueue.awaitMatch(LinkedTransferQueue.java:457)"] + POOL_TAIL[1:]

HOT_ROLES = ["data_content", "data_hot", "ingest", "remote_cluster_client", "transform"]
WARM_ROLES = ["data_warm", "remote_cluster_client"]
COLD_ROLES = ["data_cold", "remote_cluster_client"]
FROZEN_ROLES = ["data_frozen", "remote_cluster_client"]

LOGS_POLICY = {"hot": {"min_age": "0ms", "actions": {"rollover": {"max_age": "1d", "max_primary_shard_size": "50gb"},
                                                    "set_priority": {"priority": 100}}},
               "warm": {"min_age": "3d", "actions": {"set_priority": {"priority": 50}, "allocate": {"number_of_replicas": 1}}},
               "delete": {"min_age": "30d", "actions": {"delete": {"delete_searchable_snapshot": True}}}}
METRICS_POLICY = {"hot": {"min_age": "0ms", "actions": {"rollover": {"max_age": "1d", "max_primary_shard_size": "50gb"}}},
                  "warm": {"min_age": "2d", "actions": {"forcemerge": {"max_num_segments": 1}}},
                  "delete": {"min_age": "14d", "actions": {"delete": {"delete_searchable_snapshot": True}}}}


def day(ms):
    return dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).strftime("%Y.%m.%d")


def base(T, num, seed, hot=3, warm=2, cold=0, frozen=0, hot_spec=None, warm_spec=None, frozen_spec=None,
         master_spec=None, license_type="enterprise"):
    b = Bundle(T, f"atelier-esdiag-{num:02d}", NOW, seed=seed, license_type=license_type)
    zones = ["eu-west-3a", "eu-west-3b", "eu-west-3c"]
    ms = dict(cpus=4, ram_gb=16, heap_gb=8, disk_gb=100, disk_used_pct=6, cpu=4, heap_pct=38)
    ms.update(master_spec or {})
    for i in range(3):
        b.add_node(f"es-master-{i + 1:02d}", ["master"], zone=zones[i], **ms)
    hs = dict(cpus=16, ram_gb=64, heap_gb=30, disk_gb=3000, disk_used_pct=0, disk_target_pct=52, cpu=24, heap_pct=56)
    hs.update(hot_spec or {})
    for i in range(hot):
        b.add_node(f"es-hot-{i + 1:02d}", HOT_ROLES, zone=zones[i % 3], **hs)
    ws = dict(cpus=8, ram_gb=64, heap_gb=30, disk_gb=8000, disk_used_pct=0, disk_target_pct=58, cpu=9, heap_pct=48, young_gc_per_sec=0.15)
    ws.update(warm_spec or {})
    for i in range(warm):
        b.add_node(f"es-warm-{i + 1:02d}", WARM_ROLES, zone=zones[i % 3], **ws)
    for i in range(cold):
        b.add_node(f"es-cold-{i + 1:02d}", COLD_ROLES, zone=zones[i % 3], **ws)
    fs = dict(cpus=8, ram_gb=64, heap_gb=30, disk_gb=5000, disk_used_pct=91, cpu=6, heap_pct=40, young_gc_per_sec=0.1)
    fs.update(frozen_spec or {})
    for i in range(frozen):
        b.add_node(f"es-frozen-{i + 1:02d}", FROZEN_ROLES, zone=zones[i % 3], **fs)
    b.set_master("es-master-02")
    b.add_ilm_policy("logs", LOGS_POLICY, version=3, managed=True)
    b.add_ilm_policy("metrics", METRICS_POLICY, version=2, managed=True)
    hn = b.tier_nodes("hot")
    # system / content indices
    for k, (name, docs, size) in enumerate([(".kibana_9.3.3_001", 4_800, 38 * MB), (".kibana_task_manager_9.3.3_001", 220, 2 * MB),
                                            (".security-7", 310, 1 * MB), (".kibana_alerting_cases_9.3.3_001", 1_200, 6 * MB),
                                            (".fleet-agents-7", 2_350, 24 * MB), (".apm-agent-configuration", 0, 250)]):
        b.add_index(name, 1, 1, created_ms=NOW - 200 * DAY_MS, docs=docs, size=size, index_total=docs * 40,
                    index_time_ms=docs * 3, query_total=docs * 900 + 50_000, query_time_ms=docs * 30 + 40_000,
                    nodes=b.auto_alloc(1, 1, hn, k), hidden=True)
    ilm_hist = NOW - 5 * DAY_MS
    b.add_ilm_policy("ilm-history-ilm-policy", {"hot": {"min_age": "0ms", "actions": {"rollover": {"max_age": "30d", "max_primary_shard_size": "50gb"}}},
                                                "delete": {"min_age": "90d", "actions": {"delete": {"delete_searchable_snapshot": True}}}}, managed=True)
    b.add_index(f".ds-ilm-history-7-{day(ilm_hist)}-000004", 1, 1, created_ms=ilm_hist, docs=48_000, size=21 * MB,
                index_total=48_000, index_time_ms=9_000, nodes=b.auto_alloc(1, 1, hn, 2), ds="ilm-history-7",
                policy="ilm-history-ilm-policy", action="rollover", step="check-rollover-ready")
    for n in b.nodes:
        if n["tier"] != "master":
            b.add_hot_threads(n["name"], 0.4, f"elasticsearch[{n['name']}][refresh][T#2]", IDLE_STACK, "7/10")
    return b


def stream(b, name, policy, gens, interval_ms, gb_day, primaries=2, replicas=1, doc_bytes=650, cost_ms=0.05,
           warm_after_ms=None, q_day=40_000, q_ms_each=35, first_gen=1, hot_names=None, warm_names=None,
           offset=0, last_open=True, frozen_after_ms=None, repo=None, phase_exec=None, **kw):
    """Creates `gens` backing indices, the last one being the write index."""
    hot = [b.node(n) for n in hot_names] if hot_names else b.tier_nodes("hot")
    warm = [b.node(n) for n in warm_names] if warm_names else b.tier_nodes("warm")
    out = []
    for g in range(gens):
        gen = first_gen + g
        created = NOW - (gens - g) * interval_ms + int(b.rng.uniform(0.05, 0.3) * interval_ms) if g < gens - 1 else NOW - int(interval_ms * 0.55)
        if g < gens - 1:
            nxt = NOW - (gens - g - 1) * interval_ms + int(b.rng.uniform(0.05, 0.3) * interval_ms) if g < gens - 2 else NOW - int(interval_ms * 0.55)
            rollover = nxt
        else:
            rollover = None
        span = (rollover or NOW) - created
        size = int(gb_day * GB * span / DAY_MS)
        docs = int(size / doc_bytes)
        age_since_roll = NOW - (rollover or NOW)
        phase, action, step, tier = "hot", "complete", "complete", hot
        if rollover is None:
            action, step = "rollover", "check-rollover-ready"
        elif warm_after_ms is not None and age_since_roll > warm_after_ms and warm:
            phase, tier = "warm", warm
        if frozen_after_ms is not None and rollover and age_since_roll > frozen_after_ms:
            phase = "frozen"
        nm = f".ds-{name}-{day(created)}-{gen:06d}"
        q = int(q_day * span / DAY_MS * (3 if rollover is None else 1))
        args = dict(primaries=primaries, replicas=replicas if phase != "frozen" else 0, created_ms=created,
                    docs=docs, size=size, index_total=docs, index_time_ms=int(docs * cost_ms),
                    query_total=q, query_time_ms=q * q_ms_each, fetch_total=int(q * 0.4), fetch_time_ms=int(q * 0.4 * 4),
                    ds=name, policy=policy, phase=phase, action=action, step=step, rollover_ms=rollover,
                    nodes=b.auto_alloc(primaries, replicas, tier, offset + g), phase_exec=phase_exec)
        if phase == "warm":
            args["phase_time_ms"] = rollover + int(warm_after_ms) + 600_000
        if phase != "hot":
            # shard copies relocated to another tier: indexing stats restart from zero on the new node
            args.update(index_total=0, index_time_ms=0)
        args.update(kw)
        out.append(b.add_index(nm, **args))
    return out


def background(b, hot_names=None, warm=True, scale=1.0):
    wa = 3 * DAY_MS if warm and b.tier_nodes("warm") else None
    stream(b, "logs-system.syslog-default", "logs", 9 if wa else 4, DAY_MS, 40 * scale, 1, 1, doc_bytes=420,
           warm_after_ms=wa, hot_names=hot_names, offset=0)
    stream(b, "logs-nginx.access-prod", "logs", 9 if wa else 4, DAY_MS, 120 * scale, 2, 1, doc_bytes=520,
           warm_after_ms=wa, hot_names=hot_names, offset=1, q_day=90_000)
    stream(b, "metrics-system.cpu-default", "metrics", 6, DAY_MS, 18 * scale, 1, 1, doc_bytes=180,
           warm_after_ms=2 * DAY_MS if wa else None, hot_names=hot_names, offset=2, cost_ms=0.03)
    stream(b, "metrics-kubernetes.pod-default", "metrics", 6, DAY_MS, 30 * scale, 1, 1, doc_bytes=300,
           warm_after_ms=2 * DAY_MS if wa else None, hot_names=hot_names, offset=0, cost_ms=0.04)


# ============================================================================ scenarios
def s01_shard_hotspot(T):
    b = base(T, 1, 101, hot=6, warm=3)
    background(b)
    b.add_ilm_policy("logs-paloalto", {"hot": {"min_age": "0ms", "actions": {"rollover": {"max_age": "1d", "max_primary_shard_size": "50gb"}}},
                                       "warm": {"min_age": "2d", "actions": {"set_priority": {"priority": 50}}},
                                       "delete": {"min_age": "30d", "actions": {"delete": {}}}}, version=1)
    hot = [n["name"] for n in b.tier_nodes("hot")]
    # 7 previous generations, then the write index: ONE primary for ~1.1 billion docs / day
    # ~240 GB/day, rollover at 50gb every ~5h, but ONE primary: each generation is written by a single node pair
    idxs = stream(b, "logs-panw.panos-prod", "logs-paloalto", 9, 5 * HOUR_MS, 240, 1, 1, doc_bytes=480, cost_ms=1.4,
                  warm_after_ms=2 * DAY_MS, q_day=25_000, first_gen=318, offset=3)
    w = idxs[-1]
    # the single-shard generations keep landing on the same pair (fewest shards / least disk there)
    pairs = [("es-hot-01", "es-hot-06"), ("es-hot-06", "es-hot-03")] + [("es-hot-03", "es-hot-05"), ("es-hot-05", "es-hot-03")] * 4
    for ix, (p_, r_) in zip(idxs[:-1], pairs[-(len(idxs) - 1):]):
        ix["shards"][0]["node"], ix["shards"][1]["node"] = p_, r_
    # write index on hot-03 (primary) / hot-05 (replica)
    w["shards"][0]["node"], w["shards"][1]["node"] = "es-hot-03", "es-hot-05"
    w["shard_patch"] = {"primary": {"indexing": {"index_current": 214}}, "replica": {"indexing": {"index_current": 160}}}
    # node symptoms
    b.node("es-hot-03")["stats"].update(cpu=97, load=31.4, heap_pct=71, young_gc_per_sec=1.6,
                                        tp={"write": {"active": 16, "queue": 2_310, "rejected": 48_212},
                                            "write_coordination": {"active": 6, "queue": 0}},
                                        ip_current={"primary": 1_310 * MB, "combined_coordinating_and_primary": 1_610 * MB, "all": 1_700 * MB},
                                        ip_total={"primary_rejections": 3_904, "coordinating_rejections": 0})
    b.node("es-hot-05")["stats"].update(cpu=88, load=24.0, heap_pct=66, young_gc_per_sec=1.3,
                                        tp={"write": {"active": 16, "queue": 780, "rejected": 2_104}},
                                        ip_current={"replica": 820 * MB, "all": 900 * MB})
    for n in ("es-hot-01", "es-hot-02", "es-hot-04", "es-hot-06"):
        b.node(n)["stats"].update(cpu=b.rng.randint(18, 27), tp={"write": {"active": b.rng.randint(1, 3), "queue": 0}})
    for k in range(6):
        b.add_hot_threads("es-hot-03", 99.0 - k * 0.6, f"elasticsearch[es-hot-03][write][T#{k + 3}]", WRITE_STACK)
    for k in range(4):
        b.add_hot_threads("es-hot-05", 93.0 - k * 0.8, f"elasticsearch[es-hot-05][write][T#{k + 1}]", WRITE_STACK)
    for k in range(14):
        b.add_task("es-hot-03", "indices:data/write/bulk[s][p]", f"requests[512], index[{w['name']}][0]",
                   running_ms=b.rng.randint(4_000, 38_000))
    for k in range(9):
        b.add_task(b.rng.choice(hot), "indices:data/write/bulk", "requests[512], indices[logs-panw.panos-prod]",
                   running_ms=b.rng.randint(5_000, 40_000))
    return b


def s02_ingest_backlog(T):
    hs = dict(cpus=8, ram_gb=32, heap_gb=16, disk_gb=2000, processors=8, cgroup_quota_cpus=8, cpu=34, heap_pct=58)
    b = base(T, 2, 202, hot=4, warm=2, hot_spec=hs)
    background(b, scale=0.4)
    b.add_ilm_policy("logs-loadtest", {"hot": {"min_age": "0ms", "actions": {"rollover": {"max_age": "7d", "max_primary_shard_size": "50gb"}}},
                                       "delete": {"min_age": "7d", "actions": {"delete": {}}}}, version=1)
    # source of the load test (already loaded) + the target write index absorbing almost all the indexing
    b.add_index("loadtest-source-2026.12.02", 4, 0, created_ms=NOW - 26 * HOUR_MS, docs=452_000_000, size=196 * GB,
                index_total=452_000_000, index_time_ms=452_000_000 * 0.03, query_total=0,
                nodes=b.auto_alloc(4, 0, b.tier_nodes("hot"), 0), settings_extra={"refresh_interval": "-1"})
    start = NOW - int(9.5 * HOUR_MS)
    tgt = b.add_index(f".ds-logs-loadtest.events-perf-{day(start)}-000001", 1, 1, created_ms=start,
                      docs=171_300_000, size=88 * GB, index_total=171_300_000, index_time_ms=int(9.5 * HOUR_MS * 7.6),
                      write_load=7.6, ds="logs-loadtest.events-perf", policy="logs-loadtest", action="rollover",
                      step="check-rollover-ready", nodes=[["es-hot-02", "es-hot-04"]], segments=61,
                      settings_extra={"refresh_interval": "1s", "translog": {"durability": "request"},
                                      "default_pipeline": "logs-loadtest@pipeline"},
                      merges_current=4,
                      shard_patch={"primary": {"indexing": {"is_throttled": True, "throttle_time_in_millis": 7_420_000, "index_current": 96},
                                               "merges": {"current": 4, "total_throttled_time_in_millis": 9_870_000},
                                               "translog": {"uncommitted_operations": 2_480_000, "uncommitted_size_in_bytes": 3 * GB}},
                                   "replica": {"indexing": {"is_throttled": True, "throttle_time_in_millis": 6_300_000},
                                               "merges": {"current": 3}}})
    for n, cpu, thr in (("es-hot-02", 99, 41), ("es-hot-04", 98, 38), ("es-hot-01", 61, 9), ("es-hot-03", 57, 7)):
        heavy = n in ("es-hot-02", "es-hot-04")
        b.node(n)["stats"].update(cpu=cpu, load=round(8 * cpu / 100 * 2.6, 1), throttled_pct=thr,
                                  heap_pct=78 if heavy else 60, young_gc_per_sec=2.4 if heavy else 0.9,
                                  tp={"write": {"active": 8, "queue": 10_000 if heavy else 120,
                                                "rejected": 612_455 if heavy else 1_204},
                                      "write_coordination": {"active": 8, "queue": 4_200 if heavy else 0},
                                      "merge": {"active": 4}},
                                  ip_current={"coordinating": 1_380 * MB if heavy else 300 * MB, "primary": 120 * MB,
                                              "combined_coordinating_and_primary": 1_500 * MB if heavy else 420 * MB,
                                              "all": 1_550 * MB if heavy else 450 * MB},
                                  ip_total={"coordinating_rejections": 88_310 if heavy else 410, "primary_rejections": 1_204 if heavy else 0})
        if heavy:
            for k in range(5):
                b.add_hot_threads(n, 97.0 - k, f"elasticsearch[{n}][write][T#{k + 1}]", WRITE_STACK)
            b.add_hot_threads(n, 71.0, f"elasticsearch[{n}][[{tgt['name']}][0]: Lucene Merge Thread #12]", FORCEMERGE_STACK)
    reindex_status = {"total": 452_000_000, "updated": 0, "created": 171_300_000, "deleted": 0, "batches": 171_300,
                      "version_conflicts": 0, "noops": 0, "retries": {"bulk": 38_211, "search": 0},
                      "throttled_millis": 0, "requests_per_second": -1.0, "throttled_until_millis": 0}
    b.add_task("es-hot-01", "indices:data/write/reindex", "reindex from [loadtest-source-2026.12.02] to [logs-loadtest.events-perf]",
               running_ms=int(9.5 * HOUR_MS), status=reindex_status)
    for k in range(40):
        n = b.rng.choice(["es-hot-02", "es-hot-04"])
        b.add_task(n, "indices:data/write/bulk[s][p]" if n == "es-hot-02" else "indices:data/write/bulk[s][r]",
                   f"requests[1000], index[{tgt['name']}][0]", running_ms=b.rng.randint(20_000, 190_000),
                   parent=f"x:{k}")
    b.extra_files["pipelines.json"] = T.files["pipelines.json"]
    return b


def s03_frequent_rollover(T):
    b = base(T, 3, 303, hot=4, warm=2)
    background(b)
    b.add_ilm_policy("logs-k8s-prod", {"hot": {"min_age": "0ms", "actions": {"rollover": {"max_age": "1d", "max_primary_shard_size": "30gb"}}},
                                       "warm": {"min_age": "1d", "actions": {"forcemerge": {"max_num_segments": 1}}},
                                       "delete": {"min_age": "7d", "actions": {"delete": {}}}}, version=2)
    # ~ 650 GB/day on ONE primary, 30gb cap => a rollover every ~65-90 min
    hot = b.tier_nodes("hot")
    warm = b.tier_nodes("warm")
    labels = {f"label_{k}": {"type": "keyword"} for k in range(180)}
    annotations = {f"annotation_{k}": {"type": "keyword"} for k in range(140)}
    mapping = {"dynamic": "true", "_data_stream_timestamp": {"enabled": True},
               "properties": {"@timestamp": {"type": "date"}, "message": {"type": "text"},
                              "kubernetes": {"properties": {"labels": {"properties": labels},
                                                            "annotations": {"properties": annotations},
                                                            "pod": {"properties": {"name": {"type": "keyword"}, "uid": {"type": "keyword"}}},
                                                            "namespace": {"type": "keyword"}}},
                              "container": {"properties": {"image": {"properties": {"name": {"type": "keyword"}}}}}}}
    t = NOW - 7 * DAY_MS
    gen = 1_402
    created = []
    while t < NOW:
        created.append(t)
        age = NOW - t
        t += int((75 if age > DAY_MS else b.rng.uniform(70, 95)) * MIN_MS)
    last24 = [c for c in created if NOW - c <= DAY_MS]
    # keep exactly 17 rollovers in the last 24h
    while len(last24) > 18:
        created.remove(last24.pop(0))
    for k, c in enumerate(created):
        writing = k == len(created) - 1
        roll = None if writing else created[k + 1]
        span = (roll or NOW) - c
        size = int(30.4 * GB * min(1.0, span / (82 * MIN_MS))) if not writing else int(9.6 * GB)
        docs = int(size / 1_480)
        age_roll = NOW - (roll or NOW)
        phase = "warm" if (roll and age_roll > DAY_MS) else "hot"
        tier = warm if phase == "warm" else hot
        b.add_index(f".ds-logs-kubernetes.container_logs-prod-{day(c)}-{gen + k:06d}", 1, 1, created_ms=c,
                    docs=docs, size=size, index_total=0 if phase == "warm" else docs,
                    index_time_ms=0 if phase == "warm" else int(docs * 0.11), query_total=int(span / 1000 * 2),
                    query_time_ms=int(span / 1000 * 2 * 60), ds="logs-kubernetes.container_logs-prod", policy="logs-k8s-prod",
                    phase=phase, action="rollover" if writing else ("complete" if phase == "warm" else "complete"),
                    step="check-rollover-ready" if writing else "complete", rollover_ms=roll,
                    phase_time_ms=(roll + DAY_MS + 300_000) if phase == "warm" else None,
                    nodes=b.auto_alloc(1, 1, tier, k), mapping=mapping, segments=1 if phase == "warm" else None,
                    settings_extra={"mapping": {"total_fields": {"limit": "5000"}}, "codec": "default"})
    for k in range(6):
        b.add_pending(f"ilm-execute-cluster-state-steps [{{\"phase\":\"hot\",\"action\":\"rollover\",\"name\":\"update-rollover-lifecycle-date\"}} => ...]",
                      "NORMAL", queue_ms=b.rng.randint(200, 4_000))
    b.add_pending("rollover_index source [logs-kubernetes.container_logs-prod] to target [.ds-logs-kubernetes.container_logs-prod-*]",
                  "NORMAL", queue_ms=1_900)
    for n in b.tier_nodes("hot"):
        n["stats"].update(cpu=b.rng.randint(38, 52))
    return b


def s04_empty_shards(T):
    b = base(T, 4, 404, hot=4, warm=2, hot_spec=dict(disk_gb=4000, disk_used_pct=4, disk_target_pct=None))
    background(b, hot_names=["es-hot-01", "es-hot-02"], scale=0.6)
    hot = {n["name"]: n for n in b.tier_nodes("hot")}
    tenants = [f"t{100 + k}" for k in range(45)]
    active = {"t101": 62, "t104": 58, "t109": 9, "t113": 4, "t118": 6, "t122": 3, "t127": 2, "t131": 5, "t140": 1.5}
    # pre-provisioned daily indices: 7 days back + 3 days ahead, created by a nightly script
    days = [NOW - k * DAY_MS for k in range(6, -4, -1)]
    i = 0
    for t in tenants:
        for d in days:
            future = d > NOW - 12 * HOUR_MS
            created = min(d, NOW - 3 * DAY_MS + (d - (NOW - 6 * DAY_MS)) // 4) if future else d
            name = f"saas-audit-{t}-{day(d)}"
            if t in active and not future:
                gb_shard = active[t]
                big = gb_shard > 20
                alloc = [["es-hot-01", "es-hot-02"], ["es-hot-02", "es-hot-01"], ["es-hot-01", "es-hot-02"]] if big else \
                    [["es-hot-01", "es-hot-02"], ["es-hot-02", "es-hot-01"], ["es-hot-01", "es-hot-02"]] if t in ("t109", "t118") else b.auto_alloc(3, 1, list(hot.values()), i)
                size = int(gb_shard * GB)
                b.add_index(name, 3, 1, created_ms=created, docs=[int(size / 700)] * 3, size=[size] * 3,
                            index_total=[int(size / 700)] * 3, index_time_ms=[int(size / 700 * 0.05)] * 3,
                            query_total=30_000, query_time_ms=1_200_000, nodes=alloc,
                            aliases={f"saas-audit-{t}": {}})
            else:
                # empty indices go where the balancer puts them: on the nodes with the fewest shards
                alloc = []
                for s in range(3):
                    cnt = {n: sum(1 for x in b.indices for sh in x["shards"] if sh["node"] == n) + sum(r.count(n) for r in alloc) for n in hot}
                    pick = sorted(hot, key=lambda n: (cnt[n], n))[:2]
                    alloc.append(pick)
                b.add_index(name, 3, 1, created_ms=created, docs=0, size=[230, 230, 230], nodes=alloc,
                            aliases={f"saas-audit-{t}": {}}, query_total=600, query_time_ms=1_100)
            i += 1
    for n, used in (("es-hot-01", 0), ("es-hot-02", 0), ("es-hot-03", 0), ("es-hot-04", 0)):
        hot[n]["stats"].update(cpu={"es-hot-01": 71, "es-hot-02": 68, "es-hot-03": 14, "es-hot-04": 12}[n],
                               heap_pct={"es-hot-01": 74, "es-hot-02": 72, "es-hot-03": 69, "es-hot-04": 70}[n])
    b.cluster_settings["persistent"] = {"cluster.max_shards_per_node": "1500",
                                        "action.auto_create_index": "true"}
    for k in range(3):
        b.add_pending(f"create-index [saas-audit-t1{20 + k}-{day(NOW + 4 * DAY_MS)}], cause [api]", "URGENT", queue_ms=1_500 + k * 400)
    return b


def s05_disk_saturation(T):
    b = base(T, 5, 505, hot=6, warm=2, hot_spec=dict(disk_target_pct=38))
    b.node("es-hot-01")["stats"]["disk_target_pct"] = 93.9
    b.node("es-hot-02")["stats"]["disk_target_pct"] = 95.4
    background(b, hot_names=["es-hot-03", "es-hot-04", "es-hot-05", "es-hot-06"], scale=1.2)
    b.add_ilm_policy("app-legacy", {"hot": {"min_age": "0ms", "actions": {"rollover": {"max_age": "30d"}}},
                                    "delete": {"min_age": "365d", "actions": {"delete": {}}}}, version=1,
                     modified_ms=NOW - 700 * DAY_MS)
    pin = {"routing": {"allocation": {"include": {"_name": "es-hot-01,es-hot-02"}}}}
    sizes = [210, 236, 251, 266, 270, 289, 301, 318]
    for k, gb in enumerate(sizes):
        created = NOW - (len(sizes) - k) * 30 * DAY_MS
        roll = created + 30 * DAY_MS
        name = f"app-transactions-{k + 2:06d}"
        b.add_index(name, 2, 1, created_ms=created, docs=int(gb * GB / 900), size=int(gb * GB), index_total=int(gb * GB / 900),
                    index_time_ms=int(gb * GB / 900 * 0.07), query_total=900_000, query_time_ms=900_000 * 120,
                    policy="app-legacy", rollover_ms=roll, nodes=[["es-hot-01", "es-hot-02"], ["es-hot-02", "es-hot-01"]],
                    settings_extra=dict(pin, lifecycle={"name": "app-legacy", "rollover_alias": "app-transactions"},
                                        blocks={"read_only_allow_delete": "true"}),
                    aliases={"app-transactions": {"is_write_index": False}})
    # the current write index (created by the last rollover): no room on the only allowed nodes
    w = b.add_index("app-transactions-000010", 2, 1, created_ms=NOW - 3 * HOUR_MS, docs=[41_000_000, 0], size=[37 * GB, 0],
                    index_total=[41_000_000, 0], index_time_ms=[2_900_000, 0], policy="app-legacy", action="rollover",
                    step="check-rollover-ready", nodes=[["es-hot-01", None], [None, None]],
                    unassigned={(0, 1): "NO_VALID_SHARD_COPY", (1, 0): "ALLOCATION_FAILED", (1, 1): "INDEX_CREATED"},
                    settings_extra=dict(pin, lifecycle={"name": "app-legacy", "rollover_alias": "app-transactions"},
                                        blocks={"read_only_allow_delete": "true"}),
                    aliases={"app-transactions": {"is_write_index": True}})
    b.cluster_settings["persistent"] = {"cluster.routing.allocation.disk.watermark.low": "85%",
                                        "cluster.routing.allocation.disk.watermark.high": "90%",
                                        "cluster.routing.allocation.disk.watermark.flood_stage": "95%"}
    for n in ("es-hot-01", "es-hot-02"):
        b.node(n)["stats"].update(cpu=63, heap_pct=77, tp={"write": {"rejected": 15_544}})
    b.health_overrides["disk"] = {"diagnosis": [{"id": "elasticsearch:health:disk:diagnosis:add_disk_capacity_data_nodes",
                                                 "cause": "Disk is almost full.",
                                                 "action": "Increase disk capacity on the affected nodes or move data to other nodes.",
                                                 "help_url": "https://ela.st/fix-data-disk",
                                                 "affected_resources": {"nodes": [{"id": b.node("es-hot-02")["id"], "name": "es-hot-02"},
                                                                                  {"id": b.node("es-hot-01")["id"], "name": "es-hot-01"}],
                                                                        "indices": [f"app-transactions-{k:06d}" for k in range(2, 11)]}}],
                                  "impacts": [{"id": "elasticsearch:health:disk:impact:ingest_capability_unavailable", "severity": 1,
                                               "description": "Cannot insert or update documents in the affected indices.",
                                               "impact_areas": ["ingest"]}]}
    b.health_overrides["shards_availability"] = {"diagnosis": [{"id": "elasticsearch:health:shards_availability:diagnosis:increase_tier_capacity_for_allocations:tier:data_hot",
                                                                "cause": "Elasticsearch isn't allowed to allocate some shards from these indices because the nodes allowed by the index allocation filters are above the high disk watermark.",
                                                                "action": "Review the index allocation filters [index.routing.allocation.include._name] or add disk capacity.",
                                                                "help_url": "https://ela.st/fix-disk-space",
                                                                "affected_resources": {"indices": ["app-transactions-000010"]}}]}
    return b


def s06_jvm_pressure(T):
    hs = dict(cpus=32, ram_gb=128, heap_gb=4, disk_gb=3000, disk_used_pct=41, processors=4,
              cpu=93, load=29.8, heap_pct=91, young_gc_per_sec=212, young_gc_avg_ms=1.9, old_gc_count=1_940, old_gc_avg_ms=1_350,
              os_mem_free_pct=1, uptime_ms=6 * DAY_MS,
              tp={"search": {"active": 7, "queue": 1_000, "rejected": 86_420},
                  "search_coordination": {"active": 2, "queue": 140, "rejected": 3_118}},
              breakers_tripped={"parent": 342, "request": 57},
              node_settings={"node.processors": "4"})
    b = base(T, 6, 606, hot=5, warm=0, hot_spec=hs)
    stream(b, "logs-app.business-prod", "logs", 10, DAY_MS, 140, 5, 1, doc_bytes=900, q_day=4_800_000, q_ms_each=310)
    stream(b, "logs-app.audit-prod", "logs", 10, DAY_MS, 60, 2, 1, doc_bytes=700, q_day=1_200_000, q_ms_each=280, offset=2)
    stream(b, "metrics-system.cpu-default", "metrics", 6, DAY_MS, 12, 1, 1, doc_bytes=180, offset=1)
    for n in b.tier_nodes("hot"):
        n["stats"]["cpu"] = b.rng.randint(88, 97)
        n["stats"]["young_gc_per_sec"] = b.rng.randint(170, 260)
        for k in range(3):
            b.add_hot_threads(n["name"], round(b.rng.uniform(6, 11), 1), f"elasticsearch[{n['name']}][search][T#{k + 1}]",
                              SEARCH_AGG_STACK)
    b.extra_files["jvm_note.txt"] = b"" if False else b""
    b.extra_files.pop("jvm_note.txt")
    for k in range(25):
        n = b.rng.choice(b.tier_nodes("hot"))
        b.add_task(n["name"], "indices:data/read/search[phase/query]",
                   "shardId[[.ds-logs-app.business-prod-2026.12.0%d-0000%02d][%d]]" % (b.rng.randint(1, 3), b.rng.randint(8, 10), b.rng.randint(0, 4)),
                   running_ms=b.rng.randint(8_000, 64_000))
    return b


def s07_search_io(T):
    ws = dict(cpus=16, ram_gb=64, heap_gb=31, disk_gb=14_000, disk_used_pct=0, disk_target_pct=76, cpu=31, load=24.5, heap_pct=52,
              young_gc_per_sec=0.6, young_gc_avg_ms=11, os_mem_free_pct=1,
              tp={"search": {"active": 25, "queue": 640, "rejected": 1_210}},
              io={"read_ops": 3_400_000_000, "read_kb": 3_400_000_000 * 52, "io_time_ms": int(9 * DAY_MS * 0.97)})
    b = base(T, 7, 707, hot=3, warm=3, warm_spec=ws)
    for n in b.tier_nodes("warm"):
        n["stats"]["cpu"] = b.rng.randint(24, 36)
    # 90 days of firewall logs, mostly on warm, heavily queried by a SOC dashboard over "last 90 days"
    stream(b, "logs-fortinet.firewall-soc", "logs-soc", 90, DAY_MS, 180, 4, 1, doc_bytes=560, warm_after_ms=2 * DAY_MS,
           q_day=2_600_000, q_ms_each=1_850, offset=0)
    b.add_ilm_policy("logs-soc", {"hot": {"min_age": "0ms", "actions": {"rollover": {"max_age": "1d", "max_primary_shard_size": "50gb"}}},
                                  "warm": {"min_age": "2d", "actions": {"allocate": {"number_of_replicas": 1}}},
                                  "delete": {"min_age": "120d", "actions": {"delete": {}}}}, version=4)
    background(b, scale=0.5)
    for n in b.tier_nodes("warm"):
        for k in range(4):
            b.add_hot_threads(n["name"], round(b.rng.uniform(88, 99), 1), f"elasticsearch[{n['name']}][search][T#{k + 2}]",
                              IO_STACK if k % 2 else IO_STACK2, other=round(b.rng.uniform(84, 95), 1))
        for k in range(8):
            b.add_task(n["name"], "indices:data/read/search[phase/query]",
                       "shardId[[.ds-logs-fortinet.firewall-soc-2026.%s-0000%02d][%d]]" % (b.rng.choice(["09.12", "10.03", "10.27", "11.08"]), b.rng.randint(10, 80), b.rng.randint(0, 3)),
                       running_ms=b.rng.randint(15_000, 140_000))
    rows = []
    for k in range(18):
        usr = b.rng.uniform(11, 17)
        io = b.rng.uniform(34, 46)
        rows.append(dict(usr=usr, sys=b.rng.uniform(3, 5), iowait=io, idle=100 - usr - io - 5, majflt=b.rng.uniform(3_200, 4_400),
                         fault=b.rng.uniform(14_000, 19_000), tps=b.rng.uniform(1_400, 1_700), rkB=b.rng.uniform(170_000, 210_000),
                         wkB=b.rng.uniform(3_000, 6_000), await_=0, util=b.rng.uniform(97, 99.9),
                         runq=b.rng.randint(2, 5), ld1=b.rng.uniform(22, 27), ld5=24.0, ld15=23.5, blocked=b.rng.randint(24, 31),
                         kbfree=310_000, kbcached=29_800_000, kbused=33_000_000, memused_pct=98.6, rshare=0.96,
                         pgscank=b.rng.uniform(40_000, 60_000), pgsteal=b.rng.uniform(40_000, 60_000), vmeff=99.0))
        rows[-1]["await"] = b.rng.uniform(31, 48)
    b.sar = Bundle.sar_text("es-warm-02", 16, "2026-12-03", rows)
    return b


def s08_forcemerge_queue(T):
    ws = dict(cpus=8, ram_gb=64, heap_gb=30, cpu=29, heap_pct=57)
    b = base(T, 8, 808, hot=4, warm=3, warm_spec=ws)
    for n, pct in (("es-hot-01", 82.4), ("es-hot-02", 80.9), ("es-hot-03", 83.6), ("es-hot-04", 81.2)):
        b.node(n)["stats"]["disk_target_pct"] = pct
    b.add_ilm_policy("logs-endpoint", {"hot": {"min_age": "0ms", "actions": {"rollover": {"max_age": "1d", "max_primary_shard_size": "50gb"}}},
                                       "warm": {"min_age": "1d", "actions": {"migrate": {"enabled": True},
                                                                             "forcemerge": {"max_num_segments": 1},
                                                                             "shrink": {"number_of_shards": 1, "allow_write_after_shrink": False}}},
                                       "delete": {"min_age": "45d", "actions": {"delete": {}}}}, version=6)
    background(b, scale=0.7)
    warm = b.tier_nodes("warm")
    hot = b.tier_nodes("hot")
    queue = {"es-warm-01": 16, "es-warm-02": 15, "es-warm-03": 14}
    k = 0
    # indices waiting in the warm force_merge step for days
    for d in range(18, 0, -1):
        for s in ("process", "network", "file"):
            created = NOW - (d + 1) * DAY_MS
            roll = created + DAY_MS
            name = f".ds-logs-endpoint.events.{s}-default-{day(created)}-{400 + d:06d}"
            waiting = d <= 15
            step = "forcemerge" if waiting else "complete"
            action = "forcemerge" if waiting else "complete"
            st = roll + DAY_MS + 3_600_000 if waiting else None
            alloc = b.auto_alloc(2, 1, warm, k)
            k += 1
            gb = {"process": 92, "network": 71, "file": 58}[s]
            b.add_index(name, 2, 1, created_ms=created, docs=int(gb * GB / 720), size=int(gb * GB), index_total=0,
                        index_time_ms=0, ds=f"logs-endpoint.events.{s}-default", policy="logs-endpoint",
                        phase="warm", action=action, step=step, rollover_ms=roll, phase_time_ms=roll + DAY_MS + 300_000,
                        action_time_ms=st, step_time_ms=st, nodes=alloc, segments=b.rng.randint(55, 96) if waiting else 1,
                        query_total=50_000, query_time_ms=50_000 * 90)
    # indices that should move to warm but cannot: warm nodes above the low watermark -> they stay on hot
    for d in range(3, 0, -1):
        for s in ("process", "network", "file"):
            created = NOW - (d + 1) * DAY_MS + 7_200_000
            roll = created + DAY_MS
            name = f".ds-logs-endpoint.events.{s}-default-{day(created)}-{430 + d:06d}"
            gb = {"process": 95, "network": 70, "file": 61}[s]
            b.add_index(name, 2, 1, created_ms=created, docs=int(gb * GB / 720), size=int(gb * GB), index_total=int(gb * GB / 720),
                        index_time_ms=int(gb * GB / 720 * 0.05), ds=f"logs-endpoint.events.{s}-default", policy="logs-endpoint",
                        phase="warm", action="migrate", step="check-migration", rollover_ms=roll, phase_time_ms=roll + DAY_MS + 200_000,
                        nodes=b.auto_alloc(2, 1, hot, k),
                        ilm_extra={"step_info": {"message": "[%s] lifecycle action [migrate] waiting for [2] shards to be moved to the [data_warm] tier (tier migration preference configuration is [data_warm,data_hot])" % name,
                                                 "shards_left_to_allocate": 2, "all_shards_active": True, "number_of_replicas": 1}})
            k += 1
        # writers
    for s in ("process", "network", "file"):
        created = NOW - 10 * HOUR_MS
        gb = {"process": 41, "network": 30, "file": 26}[s]
        b.add_index(f".ds-logs-endpoint.events.{s}-default-{day(created)}-000434", 2, 1, created_ms=created,
                    docs=int(gb * GB / 720), size=int(gb * GB), index_total=int(gb * GB / 720), index_time_ms=int(gb * GB / 720 * 0.05),
                    ds=f"logs-endpoint.events.{s}-default", policy="logs-endpoint", action="rollover", step="check-rollover-ready",
                    nodes=b.auto_alloc(2, 1, hot, k))
        k += 1
    for n in warm:
        q = queue[n["name"]]
        n["stats"].update(tp={"force_merge": {"threads": 1, "active": 1, "queue": q, "completed": 212}},
                          disk_target_pct={"es-warm-01": 86.1, "es-warm-02": 85.4, "es-warm-03": 90.6}[n["name"]])
        for idx in [i for i in b.indices if i["step"] == "forcemerge" and any(s["node"] == n["name"] and s["primary"] for s in i["shards"])][:1]:
            b.add_task(n["name"], "indices:admin/forcemerge[n]", f"Force-merge indices [{idx['name']}], maxSegments[1], onlyExpungeDeletes[false], flush[true]",
                       running_ms=b.rng.randint(5, 9) * HOUR_MS)
        b.add_hot_threads(n["name"], 97.0, f"elasticsearch[{n['name']}][[.ds-logs-endpoint.events.process-default][0]: Lucene Merge Thread #87]", FORCEMERGE_STACK)
        b.add_hot_threads(n["name"], 0.0, f"elasticsearch[{n['name']}][force_merge][T#1]", FM_WAIT_STACK)
    b.health_overrides["ilm"] = {"status": "yellow", "symptom": "45 indices have stayed on the same action longer than expected.",
                                 "details": {"policies": len(b.ilm_policies), "stagnating_indices": 45, "ilm_status": "RUNNING",
                                             "stagnating_indices_per_action": {"forcemerge": 45, "migrate": 0}},
                                 "impacts": [{"id": "elasticsearch:health:ilm:impact:stagnating_index", "severity": 3,
                                              "description": "Automatic index lifecycle and data retention management cannot make progress on one or more indices. The performance and stability of the indices and/or the cluster could be impacted.",
                                              "impact_areas": ["deployment_management"]}],
                                 "diagnosis": [{"id": "elasticsearch:health:ilm:diagnosis:stagnating_action:forcemerge",
                                                "cause": "Some indices have been stagnated on the action [forcemerge] longer than the expected time.",
                                                "action": "Check the current status of the Index Lifecycle Management for every affected index using the [GET /<affected_index_name>/_ilm/explain] API.",
                                                "help_url": "https://ela.st/ilm-explain",
                                                "affected_resources": {"ilm_policies": ["logs-endpoint"]}}]}
    for n in hot:
        n["stats"]["cpu"] = b.rng.randint(35, 48)
    return b


def s09_slm_ilm_storage(T):
    b = base(T, 9, 909, hot=6, warm=0, frozen=2, hot_spec=dict(cpus=16, disk_target_pct=74, cpu=41),
             frozen_spec=dict(disk_gb=6000))
    repo = "s3-prod-snapshots"
    b.add_repository(repo, "s3", {"bucket": "acme-es-prod-snapshots", "base_path": "prod", "client": "default",
                                  "storage_class": "standard", "compress": "true"})
    b.add_ilm_policy("logs-secops", {
        "hot": {"min_age": "0ms", "actions": {"rollover": {"max_age": "1d", "max_primary_shard_size": "50gb"}}},
        "frozen": {"min_age": "7d", "actions": {"searchable_snapshot": {"snapshot_repository": repo, "force_merge_index": True}}},
        "delete": {"min_age": "90d", "actions": {"delete": {"delete_searchable_snapshot": True}}}}, version=3)
    # ~2.1 TB of primary data per day
    streams = {"logs-endpoint.events.process-secops": (770, 16), "logs-network_traffic.flow-secops": (760, 16),
               "logs-dns.queries-secops": (560, 12)}
    hot, frozen = b.tier_nodes("hot"), b.tier_nodes("frozen")
    life = {}   # backing index -> (created, mounted_at, deleted_at)
    history = 840
    for si, (ds, (gb_day, prim)) in enumerate(streams.items()):
        for d in range(history, -1, -1):
            created = NOW - (d + 1) * DAY_MS + (2 + si) * HOUR_MS
            roll = created + DAY_MS if d > 0 else None
            gen = 5_000 + (history - d)
            name = f".ds-{ds}-{day(created)}-{gen:06d}"
            size = int(gb_day * GB * ((roll or NOW) - created) / DAY_MS)
            docs = int(size / 610)
            mount = roll + 7 * DAY_MS + HOUR_MS if roll else None
            delete = roll + 90 * DAY_MS + 2 * HOUR_MS if roll else None
            life[name] = (created, mount, delete)
            if delete and delete < NOW:
                continue
            if mount is None or mount > NOW:
                b.add_index(name, prim, 1, created_ms=created, docs=docs, size=size, index_total=docs,
                            index_time_ms=int(docs * 0.05), query_total=300_000, query_time_ms=300_000 * 45, ds=ds,
                            policy="logs-secops", rollover_ms=roll, action="rollover" if roll is None else "complete",
                            step="check-rollover-ready" if roll is None else "complete", nodes=b.auto_alloc(prim, 1, hot, si + d))
                continue
            snap = f"{day(mount)}-{name}-logs-secops-{b.uid(12).lower().replace('-', 'q').replace('_', 'z')}"
            b.add_snapshot(snap, repo, [name], data_streams=[ds])
            b.add_index(f"partial-{name}", prim, 0, created_ms=mount, docs=docs, size=[0] * prim, index_total=0,
                        query_total=8_000, query_time_ms=8_000 * 900, ds=ds, policy="logs-secops", phase="frozen",
                        phase_time_ms=mount - 1_800_000, rollover_ms=roll, nodes=b.auto_alloc(prim, 0, frozen, si + d),
                        tier_pref="data_frozen",
                        settings_extra={"store": {"type": "snapshot", "snapshot": {
                            "snapshot_name": snap, "index_uuid": b.uid(), "repository_uuid": b.repositories[repo]["uuid"],
                            "index_name": name, "partial": "true", "repository_name": repo, "snapshot_uuid": b.uid()}},
                            "blocks": {"write": "true"}},
                        ilm_extra={"repository_name": repo, "snapshot_name": snap},
                        shard_patch={"all": {"store": {"total_data_set_size_in_bytes": size // prim}}})
    # SLM: a full-cluster snapshot every night, kept two years
    last = NOW - 7 * HOUR_MS - 30 * MIN_MS
    for k in range(730):
        t = last - k * DAY_MS
        alive = [(f"partial-{nm}" if (m and t >= m) else nm) for nm, (a, m, d) in life.items() if a <= t and (d is None or t < d)]
        b.add_snapshot(f"nightly-full-{day(t)}-{b.uid(22).lower()}", repo,
                       sorted(alive) + [".kibana_9.3.3_001", ".kibana_task_manager_9.3.3_001", ".security-7", ".fleet-agents-7"],
                       data_streams=sorted(streams))
    b.slm_policies["nightly-full-cluster"] = {
        "version": 2, "modified_date": "2024-11-18T10:12:44.120Z", "modified_date_millis": NOW - 745 * DAY_MS,
        "policy": {"name": "<nightly-full-{now/d}>", "schedule": "0 30 1 * * ?", "repository": repo,
                   "config": {"indices": ["*"], "include_global_state": True, "feature_states": []},
                   "retention": {"expire_after": "730d", "min_count": 30, "max_count": 1000}},
        "last_success": {"snapshot_name": f"nightly-full-{day(last)}-a8x", "start_time": last, "time": last + 52 * MIN_MS},
        "last_failure": {"snapshot_name": f"nightly-full-{day(last - 211 * DAY_MS)}-k2p", "time": last - 211 * DAY_MS,
                         "details": "{\"type\":\"snapshot_exception\",\"reason\":\"[s3-prod-snapshots] cannot snapshot while a repository cleanup is in-progress\"}"},
        "next_execution": "2026-12-04T01:30:00.000Z", "next_execution_millis": NOW + 16 * HOUR_MS + 30 * MIN_MS,
        "stats": {"policy": "nightly-full-cluster", "snapshots_taken": 746, "snapshots_failed": 3, "snapshots_deleted": 16,
                  "snapshot_deletion_failures": 0}}
    b.slm_stats = {"retention_runs": 745, "retention_failed": 0, "retention_timed_out": 2, "retention_deletion_time": "38.2m",
                   "retention_deletion_time_millis": 2_292_000, "total_snapshots_taken": 746, "total_snapshots_failed": 3,
                   "total_snapshots_deleted": 16, "total_snapshot_deletion_failures": 0,
                   "policy_stats": [b.slm_policies["nightly-full-cluster"]["stats"]]}
    b.cluster_settings["persistent"] = {"slm.retention_schedule": "0 30 3 * * ?", "slm.retention_duration": "1h"}
    b.add_task("es-master-02", "cluster:admin/snapshot/get", "repository [s3-prod-snapshots], snapshots [_all]", running_ms=47_000)
    return b


def s10_orphan_snapshots(T):
    ms = dict(cpus=4, ram_gb=16, heap_gb=8, cpu=11, heap_pct=44)
    b = base(T, 10, 1010, hot=4, warm=0, frozen=2, master_spec=ms, hot_spec=dict(cpu=31, disk_target_pct=72))
    b.add_repository("s3-archive", "s3", {"bucket": "acme-es-archive", "base_path": "logs", "client": "default"})
    current = {"hot": {"min_age": "0ms", "actions": {"rollover": {"max_age": "1d", "max_primary_shard_size": "50gb"}}},
               "frozen": {"min_age": "30d", "actions": {"searchable_snapshot": {"snapshot_repository": "s3-archive", "force_merge_index": True}}},
               "delete": {"min_age": "180d", "actions": {"delete": {"delete_searchable_snapshot": True}}}}
    b.add_ilm_policy("logs-archive", current, version=9, modified_ms=NOW - 3 * DAY_MS)
    old_delete = {"min_age": "180d", "actions": {"wait_for_snapshot": {"policy": "daily-archive"}, "delete": {"delete_searchable_snapshot": False}}}
    hot, frozen = b.tier_nodes("hot"), b.tier_nodes("frozen")
    streams = ["logs-proxy.access-archive", "logs-dns.queries-archive"]
    gens = 0
    for si, ds in enumerate(streams):
        for d in range(900, -1, -1):
            created = NOW - (d + 1) * DAY_MS + 2 * HOUR_MS
            roll = created + DAY_MS if d > 0 else None
            gen = 1_000 + (900 - d)
            name = f".ds-{ds}-{day(created)}-{gen:06d}"
            size = int((210 if si == 0 else 90) * GB)
            docs = int(size / 650)
            age = NOW - (roll or NOW)
            if roll is None or age < 30 * DAY_MS:
                b.add_index(name, 4, 1, created_ms=created, docs=docs, size=size, index_total=docs, index_time_ms=int(docs * 0.05),
                            ds=ds, policy="logs-archive", rollover_ms=roll, action="rollover" if roll is None else "complete",
                            step="check-rollover-ready" if roll is None else "complete", nodes=b.auto_alloc(4, 1, hot, si + d),
                            query_total=40_000, query_time_ms=40_000 * 50)
                continue
            mount = roll + 30 * DAY_MS + HOUR_MS
            snap = f"{day(mount)}-{name}-logs-archive-{b.uid(12).lower().replace('-', 'q').replace('_', 'z')}"
            if age > 180 * DAY_MS + 3 * DAY_MS:
                # deleted by ILM while the policy still had delete_searchable_snapshot: false -> snapshot left behind
                b.add_snapshot(snap, "s3-archive", [name], data_streams=[ds])
                continue
            b.add_snapshot(snap, "s3-archive", [name], data_streams=[ds])
            in_delete = age > 180 * DAY_MS
            pe = None
            if in_delete:
                pe = {"version": 5, "modified": NOW - 400 * DAY_MS, "phase_definition": old_delete}
            elif age > 150 * DAY_MS:
                pe = {"version": 5, "modified": NOW - 400 * DAY_MS, "phase_definition": {"min_age": "30d", "actions": {
                    "searchable_snapshot": {"snapshot_repository": "s3-archive", "force_merge_index": True}}}}
            b.add_index(f"partial-{name}", 4, 0, created_ms=mount, docs=docs, size=[0] * 4, index_total=0, ds=ds,
                        policy="logs-archive", phase="delete" if in_delete else "frozen",
                        action="delete" if in_delete else "complete", step="delete" if in_delete else "complete",
                        step_time_ms=roll + 180 * DAY_MS + 600_000 if in_delete else None,
                        phase_time_ms=roll + 180 * DAY_MS if in_delete else mount - 1_200_000, rollover_ms=roll,
                        nodes=b.auto_alloc(4, 0, frozen, d), tier_pref="data_frozen", phase_exec=pe,
                        settings_extra={"store": {"type": "snapshot", "snapshot": {
                            "snapshot_name": snap, "index_uuid": b.uid(), "repository_uuid": b.repositories["s3-archive"]["uuid"],
                            "index_name": name, "partial": "true", "repository_name": "s3-archive", "snapshot_uuid": b.uid()}},
                            "blocks": {"write": "true"}},
                        ilm_extra={"repository_name": "s3-archive", "snapshot_name": snap},
                        shard_patch={"all": {"store": {"total_data_set_size_in_bytes": size // 4}}})
    # daily SLM "archive" snapshot policy referenced by the old wait_for_snapshot
    b.slm_policies["daily-archive"] = {"version": 1, "modified_date": "2025-03-02T08:00:00.000Z", "modified_date_millis": NOW - 640 * DAY_MS,
                                       "policy": {"name": "<daily-archive-{now/d}>", "schedule": "0 0 2 * * ?", "repository": "s3-archive",
                                                  "config": {"indices": [".kibana*", ".security*"], "include_global_state": True},
                                                  "retention": {"expire_after": "30d", "min_count": 5, "max_count": 50}},
                                       "last_success": {"snapshot_name": f"daily-archive-{day(NOW - 7 * HOUR_MS)}-a", "start_time": NOW - 7 * HOUR_MS, "time": NOW - 7 * HOUR_MS + 90_000},
                                       "last_failure": {"snapshot_name": f"daily-archive-{day(NOW - 31 * HOUR_MS)}-b", "time": NOW - 31 * HOUR_MS,
                                                        "details": "{\"type\":\"concurrent_snapshot_execution_exception\",\"reason\":\"[s3-archive] cannot snapshot while a snapshot deletion is in-progress in [SnapshotDeletionsInProgress[[s3-archive:...]]]\"}"},
                                       "next_execution_millis": NOW + 17 * HOUR_MS, "next_execution": "2026-12-04T02:00:00.000Z",
                                       "stats": {"policy": "daily-archive", "snapshots_taken": 640, "snapshots_failed": 2,
                                                 "snapshots_deleted": 605, "snapshot_deletion_failures": 4}}
    for k in range(30):
        t = NOW - 7 * HOUR_MS - k * DAY_MS
        b.add_snapshot(f"daily-archive-{day(t)}-{b.uid(22).lower()}", "s3-archive", [".kibana_9.3.3_001", ".security-7"])
    b.slm_stats = {"retention_runs": 640, "retention_failed": 3, "retention_timed_out": 11, "retention_deletion_time": "2.1h",
                   "retention_deletion_time_millis": 7_560_000, "total_snapshots_taken": 640, "total_snapshots_failed": 2,
                   "total_snapshots_deleted": 605, "total_snapshot_deletion_failures": 4,
                   "policy_stats": [b.slm_policies["daily-archive"]["stats"]]}
    # the mass deletion launched by an operator script 2h40 ago
    orphans = [s["snapshot"] for s in b.snapshots if s["snapshot"][:10] < day(NOW - 183 * DAY_MS) and "-logs-archive-" in s["snapshot"]]
    desc = "delete snapshots [" + ", ".join(orphans[:12]) + f", ... ({len(orphans) - 12} more)] from repository [s3-archive]"
    b.add_task("es-master-02", "cluster:admin/snapshot/delete", desc, running_ms=2 * HOUR_MS + 40 * MIN_MS)
    for k in range(5):
        b.add_task("es-master-02", "cluster:admin/snapshot/get", "repository [s3-archive], snapshots [_all]",
                   running_ms=b.rng.randint(4, 30) * MIN_MS)
    b.add_task("es-master-02", "cluster:admin/slm/execute", "SLM retention [daily-archive]", running_ms=58 * MIN_MS)
    for k in range(4):
        b.add_task(frozen[k % 2]["name"], "indices:admin/ilm/delete", "", running_ms=b.rng.randint(30, 140) * MIN_MS, cancellable=False)
    pend = [("delete snapshot [s3-archive][%s]" % s, "NORMAL") for s in orphans[12:150]]
    pend += [("ilm-execute-cluster-state-steps [{\"phase\":\"delete\",\"action\":\"delete\",\"name\":\"delete\"} => {\"phase\":\"delete\",\"action\":\"delete\",\"name\":\"complete\"}]", "NORMAL")] * 6
    pend += [("update snapshot state", "NORMAL")] * 40 + [("shard-started StartedShardEntry", "URGENT")] * 3
    pend += [("put-mapping [.ds-logs-proxy.access-archive-%s-001560]" % day(NOW - 10 * HOUR_MS), "HIGH")] * 2
    for k, (src, pr) in enumerate(pend):
        b.add_pending(src, pr, queue_ms=int(26 * MIN_MS * (1 - k / len(pend))) + 900)
    m = b.node("es-master-02")
    m["stats"].update(cpu=94, load=7.8, heap_pct=89, young_gc_per_sec=6.5, old_gc_count=84,
                      tp={"snapshot_meta": {"threads": 12, "active": 12, "queue": 3_412, "rejected": 0},
                          "generic": {"active": 61, "queue": 0}, "management": {"active": 5, "queue": 214}})
    for k in range(4):
        b.add_hot_threads("es-master-02", 89.0 - k * 6, f"elasticsearch[es-master-02][snapshot_meta][T#{k + 1}]",
                          SNAP_META_STACK if k % 2 == 0 else SNAP_DELETE_STACK)
    b.add_hot_threads("es-master-02", 64.0, "elasticsearch[es-master-02][masterService#updateTask][T#1]",
                      [f"{ES}.cluster.service.MasterService.executeAndPublishBatch(MasterService.java:241)",
                       f"{ES}.snapshots.SnapshotsService$SnapshotDeletionStartBatchExecutor.execute(SnapshotsService.java:2891)"] + POOL_TAIL)
    stag = len([i for i in b.indices if i["phase"] == "delete"])
    b.health_overrides["ilm"] = {"status": "yellow", "symptom": f"{stag} indices have stayed on the same action longer than expected.",
                                 "details": {"policies": len(b.ilm_policies), "stagnating_indices": stag, "ilm_status": "RUNNING",
                                             "stagnating_indices_per_action": {"delete": stag}}}
    b.health_overrides["slm"] = {"status": "yellow", "symptom": "Encountered [1] unhealthy snapshot lifecycle management policies.",
                                 "details": {"slm_status": "RUNNING", "policies": 1, "unhealthy_policies": {"count": 1, "invocations_since_last_success": {"daily-archive": 1}}}}
    b.health_overrides["master_is_stable"] = {"status": "green"}
    return b


SCENARIOS = {1: ("01-hotspot-indexation", s01_shard_hotspot), 2: ("02-retard-ingestion", s02_ingest_backlog),
             3: ("03-rollover-frequent", s03_frequent_rollover), 4: ("04-shards-vides", s04_empty_shards),
             5: ("05-saturation-disque", s05_disk_saturation), 6: ("06-pression-jvm", s06_jvm_pressure),
             7: ("07-recherche-io", s07_search_io), 8: ("08-file-force-merge", s08_forcemerge_queue),
             9: ("09-stockage-slm-ilm", s09_slm_ilm_storage), 10: ("10-snapshots-orphelins", s10_orphan_snapshots)}

# Neutral file names for participants (the scenario must not be given away by the name).
PUBLIC_NAME = {k: f"atelier-esdiag-{k:02d}" for k in SCENARIOS}

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Generate the ESDiag workshop bundles")
    ap.add_argument("template", help="elasticsearch-api-diagnostics-9.3.3.zip from the ESDiag repository (tests/archives)")
    ap.add_argument("out", help="output directory")
    ap.add_argument("scenarios", nargs="*", type=int, help="scenario numbers (default: all)")
    ap.add_argument("--date", help="collection date, YYYY-MM-DD (default 2026-12-03); bundles are dated 09:00 UTC that day")
    a = ap.parse_args()
    if a.date:
        NOW = int(dt.datetime.strptime(a.date, "%Y-%m-%d").replace(hour=9, tzinfo=dt.timezone.utc).timestamp() * 1000)
    T = Template(a.template)
    for k in a.scenarios or list(SCENARIOS):
        label, fn = SCENARIOS[k]
        b = fn(T)
        p = b.write_zip(a.out, PUBLIC_NAME[k])
        print(f"{label:28s} -> {p}  nodes={len(b.nodes)} indices={len(b.indices)} "
              f"shards={sum(len(i['shards']) for i in b.indices)} snapshots={len(b.snapshots)}")
