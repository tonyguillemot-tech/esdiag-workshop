# Atelier ESDiag : corrigé pour l'animateur

10 bundles de diagnostic synthétiques (Elasticsearch 9.3.3, collecte au 3 décembre 2026, 09:00 UTC). Chaque bundle simule **un** dysfonctionnement principal sur un cluster d'apparence normale : masters dédiés, tiers hot/warm/frozen, data streams « de fond » sains et index système. Le participant doit donc chercher le problème ; il ne lui est pas donné d'emblée.

Les fichiers portent des noms neutres (`atelier-esdiag-01.zip` … `-10.zip`) et le nom du cluster ne trahit pas le scénario.

| Bundle | Scénario | Niveau | Dashboards ESDiag d'entrée |
|---|---|---|---|
| 01 | Hotspot d'indexation sur un seul shard | Fréquent | Shard Indexing Hotspots, Elasticsearch Indexing Hotspots - Nodes |
| 02 | Retard d'ingestion / backlog massif | Fréquent | Indexing Pressure, Bulk Tasks Overview, Hosts Overview |
| 03 | Rollover ILM trop fréquent | Fréquent | Lifecycle Overview, Data Stream Detail, Daily Indexing Overview |
| 04 | Shards vides qui faussent l'équilibrage | Fréquent / configuration | Shards Size Overview, Allocation Overview, Nodes Summary |
| 05 | Saturation disque et déséquilibre des nœuds | Fréquent | Allocation Overview, Elasticsearch Cluster Report, Index Settings Overview |
| 06 | Pression JVM déguisée en problème CPU | Intermédiaire | Nodes Summary, Node Detail, Search Nodes Overview |
| 07 | Recherche lente due aux I/O et au page cache | Intermédiaire / tricky | Search Nodes Overview, Host Activity - Storage / Compute |
| 08 | File d'attente de force merge | Avancé | Lifecycle Overview, Allocation Overview, Nodes Summary |
| 09 | Surcoût de snapshots par confusion SLM / ILM | Avancé | Lifecycle Overview, Data Summary, Daily Indexing Overview + Discover/ES\|QL sur `logs-snapshot-esdiag` |
| 10 | Snapshots orphelins après évolution d'une politique ILM | Le plus tricky | Node Tasks Overview, Lifecycle Overview + ES\|QL sur `logs-snapshot-esdiag` |

Les chiffres ci-dessous sont **ceux présents dans les bundles**. Les régénérer avec `--date` ne change que les dates, pas les valeurs.

> Requêtes ES|QL : remplacer `<ID>` par le `diagnostic.id` affiché dans le dashboard *Diagnostic List*. Les noms de champs viennent des processeurs ESDiag (`snapshot.*`, `slm.*`, `index.*`). Vérifiez-les une fois sur votre instance avant l'atelier.

---

## 01 · Hotspot d'indexation sur un seul shard

**Cluster** : 3 masters, 6 hot (16 vCPU, 30 Go de heap), 3 warm.

**Ce que le participant doit trouver**
- **es-hot-03 (CPU 97 %) et es-hot-05 (CPU 88 %)** portent environ 96 % du temps d'indexation du cluster. Les 4 autres nœuds hot sont entre 20 et 27 % de CPU.
- **Pool `write`** sur es-hot-03 : 16/16 threads actifs, queue de 2 310, **48 212 rejets**, et 3 904 `primary_rejections` dans l'indexing pressure. Sur es-hot-05 : queue de 780 et 2 104 rejets.
- **Index dominant** : `.ds-logs-panw.panos-prod-…-000326`, le write index, avec **`number_of_shards: 1`** et `write_load` ≈ 8 (8 threads d'indexation en continu pour un seul shard).
- **Historique du data stream** : toutes les générations récentes sont mono-shard, posées sur la même paire es-hot-03/es-hot-05. Le hotspot suit le write index.
- **Hot threads** : es-hot-03 et es-hot-05 sont saturés de threads `[write]` dans `InternalEngine.index`. Les tâches montrent des `bulk[s][p]` qui durent jusqu'à 38 s.

**Cause racine** : un data stream à fort volume (~240 Go/jour, ~500 M docs/jour) dont le template impose **un seul primary**. Toute l'écriture passe par 2 nœuds (primary + replica), quel que soit le nombre de nœuds hot.

**Remédiation**
- Passer `number_of_shards` à 6 (un par nœud hot, ou un multiple) dans le template, puis faire un rollover manuel pour l'appliquer tout de suite.
- En 8.x/9.x, vérifier la répartition par write load (desired balance).
- Option : `index.routing.allocation.total_shards_per_node` sur ce data stream.

**Relances** :
- « Pourquoi ajouter des nœuds hot ne servirait à rien ? »
- « Que montrerait le même diagnostic si le flux avait 6 primaries ? »

---

## 02 · Retard d'ingestion / backlog massif

**Cluster** : 4 hot conteneurisés (quota cgroup de **8 CPU**, `node.processors: 8`, 32 Go de RAM, 16 Go de heap), 2 warm.

**Ce que le participant doit trouver**
- **Tâche `indices:data/write/reindex`** démarrée il y a **9,5 h** : `created` = 171 M sur `total` = 452 M, soit 38 %. Un test de charge prévu pour durer quelques minutes en durera plus de 24.
- **Un write index absorbe ~86 % du temps d'indexation** : `.ds-logs-loadtest.events-perf-…-000001`, avec **1 primary**, 88 Go, `write_load` ≈ 7,6, `is_throttled: true` et ~2 h de `throttle_time`. Il a 61 segments, 4 merges en cours et 2,5 M d'opérations non commitées dans le translog.
- **es-hot-02 et es-hot-04** (primary et replica de cet index) :
  - CPU à 98-99 %, avec **CPU throttling cgroup à 41 % et 38 %** des périodes (`number_of_times_throttled` / `number_of_elapsed_periods`) ;
  - pool `write` plein (queue 10 000, **612 455 rejets**) ;
  - indexing pressure : 1,5 Go en `coordinating`, soit la limite de 10 % de la heap, et 88 310 `coordinating_rejections`.
- **es-hot-01 et es-hot-03** sont à ~60 % de CPU. Ils ne sont **pas** saturés.
- **40 tâches `bulk[s]`** de 20 s à 3 min, plus 38 211 retries bulk dans le statut du reindex.
- **Paramètres de l'index** : `refresh_interval: 1s`, `translog.durability: request` et un `default_pipeline`, des réglages coûteux pour un chargement massif.

**Cause racine** : 3 facteurs se cumulent.
1. Toute la charge est envoyée vers un seul shard (1 primary), donc sur 2 nœuds.
2. Ces nœuds sont **bridés par le quota CPU du conteneur** : 8 CPU, throttlés plus d'un tiers du temps.
3. Les réglages de l'index ne sont pas adaptés à un bulk load : refresh à 1 s, translog synchrone, merges qui prennent du retard (d'où l'*index throttling*).

L'écart « 9,5 h au lieu de quelques minutes » vient de là, pas d'un manque global de ressources.

**Remédiation**
- Pour le chargement : plusieurs primaries, `refresh_interval: -1` et `number_of_replicas: 0`, puis rétablir ensuite.
- `translog.durability: async` si c'est acceptable, et un reindex `slices=auto`.
- Revoir les limites CPU des pods (requests = limits, ou plus de CPU).
- Vérifier le coût du pipeline d'ingest.

**Relances** :
- « Le CPU à 99 % est-il le vrai plafond ? » Non : le cgroup throttle, donc le pod n'obtient même pas ses 8 CPU de façon continue.
- « Où voit-on que les deux autres nœuds hot sont sous-utilisés ? »

---

## 03 · Rollover ILM trop fréquent

**Cluster** : 4 hot, 2 warm, avec les flux de fond.

**Ce que le participant doit trouver**
- Data stream `logs-kubernetes.container_logs-prod` en **génération 1 534**, avec **133 backing indices sur 7 jours**.
- **17 rollovers sur les dernières 24 h**, environ un toutes les 76 min (entre 72 et 94 min).
- Politique `logs-k8s-prod` : rollover à `max_primary_shard_size: 30gb` / `max_age: 1d`, **1 primary**. Chaque génération plafonne à ~28-30 Go en 75 min, soit ~650 Go/jour sur un seul shard.
- **Compression médiocre** : ~1,5 Ko par document sur disque, en mode `standard` (`_source` stocké, codec `default`). Le mapping est dynamique avec ~330 champs `kubernetes.labels.*` / `annotations.*` (limite relevée à 5 000).
- **Conséquences** :
  - 266 shards pour ce seul flux ;
  - un forcemerge en warm pour chaque petite génération ;
  - des tâches `rollover_index` et `ilm-execute-cluster-state-steps` dans les pending tasks ;
  - des warm nodes avec 136 shards chacun.

**Cause racine** : le volume journalier est concentré sur **un seul primary**, avec un plafond de taille abaissé (30 Go). En plus, **le format de stockage n'est pas compressé** : ni LogsDB, ni synthetic source, avec des labels Kubernetes indexés en masse.

**Remédiation**
- Passer à 3-4 primaries et revenir au `max_primary_shard_size: 50gb` par défaut.
- Activer `index.mode: logsdb` : synthetic source et index sorting, couramment ~50-65 % de stockage en moins.
- Mapper `kubernetes.labels` en `flattened`.
- **Objectif** : un rollover toutes les ~8-12 h et 3 à 4 fois moins de shards.

**Relances** :
- « Combien de rollovers par jour avec 4 primaries ? Et avec LogsDB en plus ? »
- « Pourquoi 17 rollovers par jour, c'est un problème pour le master et pour ILM ? »

---

## 04 · Shards vides qui faussent l'équilibrage

**Cluster** : 4 hot (3,9 To de disque), 2 warm. `cluster.max_shards_per_node` relevé à **1 500**.

**Ce que le participant doit trouver**
- **2 792 shards, dont 2 378 vides (85 %)**, dans 487 index.
- **Le nombre de shards paraît parfaitement équilibré**, mais le disque ne l'est pas du tout :

  | Nœud | Shards | Shards vides | Disque | CPU |
  |---|---|---|---|---|
  | es-hot-01 / es-hot-02 | 688 | ~550 | **76 %** | ~70 % |
  | es-hot-03 / es-hot-04 | 687 | ~640 | **4 %** | 12-14 % |

- **Index `saas-audit-<tenant>-YYYY.MM.dd`** à 3 primaries + 1 replica, **un par tenant et par jour, pour 45 tenants**. Seuls 9 tenants écrivent, et 2 d'entre eux (t101, t104) produisent des shards de ~60 Go.
- **Indice clé** : il existe des index **datés de jours futurs** (J+1 à J+3), et des `create-index […-2026.12.07]` dans les pending tasks. Un script pré-crée les index pour tous les tenants.

**Cause racine** :
- Le pré-provisionnement d'index journaliers, multiplié par le nombre de tenants inactifs, génère des milliers de shards vides.
- Ces shards consomment des slots d'allocation : le balancer voit 688 shards partout et considère le cluster équilibré. Les gros shards actifs restent concentrés sur es-hot-01/02.
- Le relèvement de `max_shards_per_node` a masqué le symptôme.

**Remédiation**
- Supprimer le pré-provisionnement et passer à des data streams, éventuellement un par tenant actif, avec `min_docs` et ILM. Un index n'est alors créé que s'il reçoit des données.
- Mettre 1 primary pour les petits tenants.
- Supprimer les index vides et redescendre `max_shards_per_node`.

**Relances** :
- « Pourquoi le balancer ne déplace-t-il rien ? »
- « Combien de heap et d'état cluster coûtent ces 2 378 shards ? »

---

## 05 · Saturation disque et déséquilibre des nœuds

**Cluster** : 6 hot, 2 warm. **Statut RED.**

**Ce que le participant doit trouver**
- **es-hot-01 à 94,1 %** (au-dessus du high watermark à 90 %) et **es-hot-02 à 95,8 %** (au-dessus du flood stage à 95 %). Les 4 autres nœuds hot sont à **38 %**.
- **Index legacy `app-transactions-000002` à `000009`** : shards de **105 à 159 Go**. La politique `app-legacy` fait un rollover à `max_age: 30d` **sans `max_primary_shard_size`**.
- **Réglage d'index `index.routing.allocation.include._name: es-hot-01,es-hot-02`**, hérité d'un ancien template : tout ce flux est épinglé sur 2 nœuds.
- **Bloc `read_only_allow_delete`** sur tous les `app-transactions-*` à cause du flood stage, et 15 544 rejets `write`.
- **Nouveau write index `app-transactions-000010`** créé par le rollover : son **primary du shard 1 est non assigné**. Les seuls nœuds autorisés dépassent le high watermark. Le cluster est **RED**, avec 3 shards non assignés.
- **Health report** : `disk` et `shards_availability` en rouge, avec un diagnostic qui cite le filtre `include._name`.

**Cause racine** : un filtre d'allocation statique concentre un flux volumineux sur 2 nœuds, avec des shards jamais plafonnés en taille. Les 4 autres nœuds hot ne peuvent pas soulager les deux premiers.

**Remédiation**
1. **Retirer le filtre `_name`** : le balancer redistribue alors vers les nœuds à 38 %.
2. Une fois sous le high watermark, le bloc est levé automatiquement (depuis 7.4).
3. Ajouter `max_primary_shard_size: 50gb` à la politique et migrer vers un data stream.
4. En urgence : supprimer ou snapshotter les index les plus anciens.

**Relances** :
- « Pourquoi le cluster est-il rouge alors que la majorité du disque est libre ? »
- « Que se passe-t-il au prochain rollover si l'on ne fait rien ? »

---

## 06 · Pression mémoire JVM déguisée en problème CPU

**Cluster** : 5 nœuds hot/content, machines de **32 vCPU et 128 Go de RAM**, mais **heap de 4 Go** (`-Xmx4096m`) et **`node.processors: 4`**.

**Ce que le participant doit trouver**
- **CPU 88-97 %, load ~30**. Le réflexe serait d'ajouter du CPU.
- **JVM** :
  - heap à **91 %** ;
  - **170 à 230 young GC par seconde** (`collection_count` / `uptime` : ~119 M de young GC en 6 jours) ;
  - 1 940 old GC ;
  - **342 déclenchements du parent circuit breaker**.
- **Pool `search` de 7 threads** sur une machine de 32 cœurs : la valeur par défaut serait 49 avec 32 processeurs, mais `node.processors: 4` donne 4 × 3/2 + 1 = 7. La queue est pleine (1 000) avec **86 420 rejets**. `search_coordination` a 3 118 rejets.
- **Hot threads** : les threads `[search]` ne pèsent que 6 à 11 % chacun, alors que le CPU est à plus de 90 %. Le CPU qui manque est consommé hors threads Java applicatifs, **par le GC**.
- **RAM** : 128 Go par nœud, dont 4 Go seulement de heap.

**Cause racine** : le heap est sous-dimensionné et le nombre de processeurs bridé, sans doute par des réglages copiés d'un environnement de test. Les agrégations remplissent la heap de 4 Go, ce qui provoque des centaines de young GC par seconde : c'est le GC qui consomme le CPU. Le faible nombre de threads de recherche ajoute de la file d'attente et des rejets.

**Remédiation**
- Heap à ~31 Go : moins de 50 % de la RAM et sous le seuil des compressed oops.
- Retirer `node.processors`.
- Revoir les agrégations coûteuses (cardinalité des `terms`).
- Ajouter du CPU ne servirait à rien.

**Relances** :
- « Comment prouver que c'est le GC et pas la recherche qui brûle le CPU ? » Comparer la somme des hot threads au CPU total, et calculer la fréquence de GC.
- « Pourquoi 7 threads de recherche ? »

---

## 07 · Recherche lente due aux I/O et au page cache, pas au CPU

**Cluster** : 3 hot, **3 warm de 16 vCPU / 64 Go de RAM / 31 Go de heap**, chacun avec **~10,5 To de données** sur disque HDD/st1 (14 To). Un dashboard SOC interroge les **90 derniers jours** de `logs-fortinet.firewall-soc`.

**Ce que le participant doit trouver**
- **Pool `search` des warm** : 25/25 actifs, queue de 640, 1 210 rejets. Le temps moyen de requête est ~1,85 s.
- **Mais CPU à 24-36 %**, GC faible (0,6/s) et heap à 52 %. Ce n'est ni le CPU ni la JVM.
- **Hot threads des warm** : threads `[search]` à **88-99 % de « other » et 3-10 % de CPU**, dans `MemorySegmentIndexInput.readBytes` / `readByte`. Les threads attendent des lectures de pages mmap.
- **SAR de es-warm-02** (`syscalls/sar.txt`, dashboards *Host Activity*) :
  - %usr 12-17 % mais **%iowait 38-46 %** ;
  - **3 200 à 4 400 `majflt/s`** ;
  - disque à **97-99 % d'utilisation**, `await` de 31 à 48 ms ;
  - 24 à 31 processus bloqués.
- **`fs.io_stats`** : `io_time` proche de 100 % de l'uptime et des milliards d'opérations de lecture.
- **Ratio mémoire/données** : (64 − 31) Go de page cache pour **10,5 To**, soit **~1:320**. Le working set de la requête « 90 jours » ne tient pas en cache.

**Cause racine** : un problème de **densité de données et d'I/O**. Chaque recherche relit le disque (défauts de page majeurs) sur des volumes lents. Les threads de recherche sont occupés à attendre, sans calculer.

**Remédiation**
- Réduire la période par défaut du dashboard, et utiliser des runtime fields ou des agrégations pré-calculées (transforms, downsampling).
- Déplacer les données anciennes vers le frozen tier, avec un cache local adapté.
- Disques plus rapides, ou plus de RAM / plus de nœuds pour réduire le ratio.
- Inutile d'augmenter le pool de threads : cela ajouterait de la contention I/O.

**Relances** :
- « Pourquoi “threads saturés + CPU bas” doit-il faire penser aux I/O ? »
- « Que signifie `other=94%` dans les hot threads ? »

---

## 08 · File d'attente de force merge menaçant la disponibilité

**Cluster** : 4 hot, **3 warm de 8 vCPU**. Politique `logs-endpoint` : warm à 1 j avec `migrate` + **`forcemerge: max_num_segments 1`** + `shrink`.

**Ce que le participant doit trouver**
- **Pool `force_merge` des warm** : **1 thread** (8 CPU / 8), **queues de 16 + 15 + 14 = 45 opérations**, 212 terminées depuis le démarrage.
- **ILM** : **45 index bloqués à l'étape `forcemerge`**, dont certains depuis 14 jours. Ces shards de 30 à 46 Go ont 55 à 96 segments. Le health report ILM est jaune : `stagnating_indices: 45`.
- **Tâches** : `indices:admin/forcemerge[n]` qui tournent depuis 5 à 9 h. Les hot threads montrent un `Lucene Merge Thread` à 97 % et le thread `force_merge` en attente (`IndexWriter.doWait`).
- **Effet cascade** :
  - **disque warm à 86,2 / 85,6 / 90,8 %** : au-dessus du low watermark, et du high watermark pour es-warm-03 ;
  - 9 index restent coincés en **`migrate` / `check-migration`** sur le hot, avec le message *waiting for [2] shards to be moved to the [data_warm] tier* ;
  - **disque hot à 81-84 %**.
- Si rien ne change : warm plein → hot qui se remplit → flood stage → ingestion bloquée.

**Cause racine** : le débit de force merge sur le warm (1 thread par nœud, gros shards, disques lents) est très inférieur au rythme d'arrivée (3 index par jour). Les merges en attente gardent les anciens segments sur disque, voire le double pendant le merge, ce qui pousse le warm puis le hot vers les watermarks.

**Remédiation**
- Faire le **forcemerge en phase hot** (après rollover, sur du matériel rapide) au lieu du warm, ou le supprimer si LogsDB / les tailles de shards le permettent.
- Ajouter de la capacité warm.
- Surveiller `thread_pool.force_merge.queue`.
- À court terme : désactiver l'action forcemerge dans la politique et libérer de l'espace warm.

**Relances** :
- « Pourquoi le hot se remplit alors que le problème est sur le warm ? »
- « Quel indicateur aurait alerté 2 semaines plus tôt ? »

---

## 09 · Surcoût de stockage de snapshots par confusion SLM / ILM

**Cluster** : 6 hot, 2 frozen. Dépôt S3 `s3-prod-snapshots`. **~2,1 To de données primaires par jour** sur 3 data streams `*-secops`.

**Ce que le participant doit trouver**
- **ILM `logs-secops`** :
  - rollover quotidien ;
  - **frozen à 7 j** via `searchable_snapshot` dans `s3-prod-snapshots` ;
  - **suppression à 90 j** avec `delete_searchable_snapshot: true`.
  - Ici, ILM fait correctement son travail : 249 index `partial-*` montés et 249 snapshots ILM.
- **SLM `nightly-full-cluster`** :
  - **`indices: ["*"]`, `include_global_state: true`**, dans **le même dépôt** ;
  - **rétention `expire_after: 730d`**, `max_count: 1000` ;
  - **730 snapshots** du 4 décembre 2024 à hier, avec ~277 index chacun.
- **Calcul attendu** (*Daily Indexing Overview*, `est_bytes_per_day` des write index) :
  - environ 2,1 To/jour de données primaires ;
  - un snapshot SLM conserve les segments de chaque index pendant **730 jours** ;
  - ILM en garde une seconde copie, force-mergée, pendant 90 jours ;
  - estimation ≈ 2,1 To × (730 + 90) ≈ **1,7 Po** dans le dépôt, pour des données dont la rétention métier est de **90 jours**.
  - Le cas réel ayant inspiré le scénario atteignait 2,5 Po.
- `slm_stats` : 746 snapshots pris et seulement **16 supprimés**.

**Cause racine** : on a confondu *sauvegarde* (SLM) et *tiering / rétention* (ILM + searchable snapshots). La sauvegarde complète du cluster garde 2 ans de données qu'ILM supprime à 90 jours. Pour la période où les deux coexistent, chaque index est stocké 2 fois.

**Remédiation**
- Limiter SLM à ce qui n'est pas déjà protégé : état global, index système, `.kibana*`, `.security*`, et données hot non encore montées.
- Aligner sa rétention sur le besoin de restauration réel (par exemple 7-30 j).
- Laisser ILM gérer la copie longue durée.
- Éventuellement, utiliser un dépôt séparé pour les searchable snapshots, afin d'en mesurer le coût.

**ES|QL utile** :
```esql
FROM logs-snapshot-esdiag*
| WHERE diagnostic.id == "<ID>"
| EVAL type = CASE(STARTS_WITH(snapshot.name, "nightly-full"), "SLM", "ILM searchable snapshot")
| STATS snapshots = COUNT(*), plus_ancien = MIN(snapshot.date), plus_recent = MAX(snapshot.date) BY type
```

**Relances** :
- « Pourquoi un snapshot incrémental ne protège-t-il pas de cette dérive ? »
- « Quelle rétention SLM pour un RPO de 24 h ? »

---

## 10 · Snapshots orphelins après évolution d'une politique ILM (le plus tricky)

**Cluster** : 3 masters de **4 vCPU / 8 Go de heap**, 4 hot, 2 frozen. Dépôt `s3-archive`.

**Ce que le participant doit trouver**
- **Politique `logs-archive` en version 9**, modifiée **il y a 3 jours** : frozen à 30 j, delete à 180 j avec `delete_searchable_snapshot: true`.
- **1 740 snapshots ILM dans `s3-archive`, dont 1 434 orphelins** : leur index n'existe plus dans le cluster, ni en `.ds-…` ni en `partial-…`. Ces snapshots datent de **juillet 2024 à juillet 2026**, bien au-delà de la rétention de 180 jours.
- **Indice historique** : 6 index en phase `delete` ont un `phase_execution` en **version 5**, avec `delete: {delete_searchable_snapshot: false}` et `wait_for_snapshot`. ILM met en cache la définition de phase à l'entrée dans la phase : c'est l'ancien comportement qui a laissé les snapshots derrière lui.
- **Master saturé par la purge en cours** :
  - tâche **`cluster:admin/snapshot/delete` depuis 2 h 40** sur environ 1 434 snapshots, lancée en un seul appel ;
  - **189 pending tasks**, jusqu'à **26 min d'attente** (`delete snapshot …`, `update snapshot state`, `ilm-execute-cluster-state-steps`) ;
  - es-master-02 : CPU 94 %, heap 89 % ;
  - pool `snapshot_meta` 12/12 avec **3 412 en file**, et `management` avec 214 en file.
- **Effets de bord** :
  - ILM bloqué : 6 index stagnants, health ILM jaune ;
  - SLM `daily-archive` en échec : *cannot snapshot while a snapshot deletion is in-progress* ;
  - rétention SLM en timeout (11 fois) ;
  - opérations `put-mapping` retardées.

**Cause racine** :
1. Les versions précédentes de la politique supprimaient les index **sans** supprimer leurs searchable snapshots, ce qui a laissé ~1 400 snapshots orphelins (coût de stockage).
2. La politique a été corrigée, puis on a tenté de rattraper l'historique **en une seule suppression massive**. Celle-ci monopolise le master (métadonnées du dépôt, cluster state) et bloque ILM, SLM et les mises à jour de mapping.

**Remédiation**
- Supprimer les orphelins **par lots** (quelques dizaines par appel, hors heures de pointe), en surveillant `pending_tasks` et `snapshot_meta`.
- Utiliser des masters dédiés mieux dimensionnés.
- Après la purge, lancer `POST _snapshot/s3-archive/_cleanup`.
- Documenter tout changement de `delete_searchable_snapshot` et auditer les orphelins : snapshots ILM sans index `partial-*` correspondant.

**ES|QL utile** (orphelins candidats : snapshots ILM plus vieux que la rétention) :
```esql
FROM logs-snapshot-esdiag*
| WHERE diagnostic.id == "<ID>" AND snapshot.name LIKE "*-logs-archive-*"
| STATS snapshots = COUNT(*) BY snapshot.date
| SORT snapshot.date
```

**Relances** :
- « Pourquoi la correction de la politique ne supprime-t-elle pas les anciens snapshots ? »
- « Comment purger sans impacter la production ? »

---

## Limites à connaître

- Ce sont des données **synthétiques** : les compteurs sont cohérents entre fichiers (shards ↔ nœuds ↔ settings ↔ ILM ↔ data streams) mais ne viennent pas d'un vrai cluster. Les hot threads et le SAR sont réalistes sans être des captures réelles.
- Les fichiers non traités par ESDiag (cluster_state, desired_balance, recovery…) sont volontairement absents du bundle.
- Les bundles ont été validés contre les structures de désérialisation d'ESDiag et sa logique d'enrichissement (code source du dépôt `elastic/esdiag`). **Ils n'ont pas été passés dans un binaire ESDiag** : lancez `smoke-test.sh` une fois avant l'atelier.
