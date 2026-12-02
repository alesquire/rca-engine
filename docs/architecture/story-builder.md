# Story Builder - Detailed Design
<!-- TOC -->
* [Story Builder - Detailed Design](#story-builder---detailed-design)
  * [1. Story Data Format](#1-story-data-format)
    * [Scope type rules](#scope-type-rules)
    * [Resource × Business Transaction relationship](#resource--business-transaction-relationship)
  * [2. Input Data Format](#2-input-data-format)
    * [NormalizedEvent (Event Bus input)](#normalizedevent-event-bus-input)
  * [3. Story Preparation Algorithm](#3-story-preparation-algorithm)
    * [3.1 Anomaly Similarity Function](#31-anomaly-similarity-function)
    * [3.2 Metrics](#32-metrics)
    * [Metric Correlation Matrix](#metric-correlation-matrix)
    * [3.3 Online Clustering Algorithm](#33-online-clustering-algorithm)
    * [3.4 Algorithm Parameters](#34-algorithm-parameters)
    * [3.5 Incident Subgraph Extraction](#35-incident-subgraph-extraction)
    * [3.6 Story Merge](#36-story-merge)
  * [4. Story Builder NFR Calculation](#4-story-builder-nfr-calculation)
    * [Input volumetrics (from requirements.md)](#input-volumetrics-from-requirementsmd)
    * [Similarity computation load](#similarity-computation-load)
    * [Per-comparison cost](#per-comparison-cost)
    * [Throughput estimate](#throughput-estimate)
    * [Shortest-path cache](#shortest-path-cache)
    * [Memory estimate](#memory-estimate)
    * [Latency budget](#latency-budget)
    * [NFR summary](#nfr-summary)
  * [5. RCA Topology Store - Requirements from Story Builder](#5-rca-topology-store---requirements-from-story-builder)
    * [Required operations](#required-operations)
    * [Non-functional requirements](#non-functional-requirements)
    * [Framework recommendation](#framework-recommendation)
  * [6. Story Storage](#6-story-storage)
    * [Requirements](#requirements)
    * [Query operations](#query-operations)
    * [PoC implementation](#poc-implementation)
  * [7. Case Study - Online Boutique: paymentservice CPU Spike](#7-case-study---online-boutique-paymentservice-cpu-spike)
    * [Scenario](#scenario)
    * [Event timeline](#event-timeline)
    * [Story construction walkthrough](#story-construction-walkthrough)
    * [Resulting Story S1](#resulting-story-s1)
    * [Incident subgraph](#incident-subgraph)
    * [Observations](#observations)
  * [8. Two Parallel Stories - Alignment with RCA Case Study](#8-two-parallel-stories---alignment-with-rca-case-study)
    * [Scenario: DB Deploy + Independent Cart Bug](#scenario-db-deploy--independent-cart-bug)
    * [Mapping to RCAEval Case Study](#mapping-to-rcaeval-case-study)
    * [Event timeline (merged)](#event-timeline-merged)
    * [Why two Stories form (not one)](#why-two-stories-form-not-one)
    * [Resulting Stories](#resulting-stories)
    * [Change event attachment](#change-event-attachment)
    * [Topology diagram](#topology-diagram)
    * [Alignment with RCAEval Case Study algorithms](#alignment-with-rcaeval-case-study-algorithms)
<!-- TOC -->

## 1. Story Data Format

Story is an incident container that groups related anomaly and change events into a coherent incident scope for downstream RCA layers.

```yaml
Story:
 id: string # unique identifier, e.g. "story-2024-01-15-001"
 status: enum # ACTIVE | CLOSED
 time_window:
 t_start: timestamp # earliest event time
 t_end: timestamp # latest event time (extends as new anomalies attach)
 seed_ids: # IDs of triggering anomalies (subset of anomalies)
 - string # references AnomalyEvent.id
 anomalies: # all anomalies clustered into this Story (including seeds)
 - AnomalyEvent
 events: # attached change events
 - ChangeEvent
 incident_subgraph: # topology subgraph scoped to this incident
 nodes: # anomalous entities + 1-hop neighbors
 - entity_id: string
 entity_type: enum # SERVICE | RESOURCE | BT
 edges:
 - from: string
 to: string
 dependency_type: enum # HTTP | GRPC | DATABASE | PUBLISH | CONSUME
 affected_bts: # BT IDs whose topology overlaps with incident_subgraph
 - bt_id: string
 scope_type: enum # BT_SCOPED | SERVICE_SCOPED
 metadata:
 created_at: timestamp
 last_updated_at: timestamp

AnomalyEvent:
 id: string # unique event id
 lifecycle: enum # ANOMALY_RAISED | ANOMALY_NORMALIZED
 timestamp: timestamp # when anomaly was detected (RAISED) or cleared (NORMALIZED)
 entity:
 entity_id: string # Service, Resource, or BT identifier
 entity_type: enum # SERVICE | RESOURCE | BT
 metric:
 metric_name: enum # request_rate | error_rate | p95_latency | utilization | saturation | log_error_count | availability
 current_value: float # observed value at detection
 predicted_value: float # baseline value from anomaly-processor
 predicted_lower: float # lower bound of predicted interval
 predicted_upper: float # upper bound of predicted interval
 metric_window: list # optional, last N points of the metric series
 bt_id: string # optional, present if metric is BT-scoped
 operation_id: string # optional, specific operation within BT (e.g. "payment-charge")
 # env, region, cluster are resolved from topology by entity_id
 # severity is derived from distance between current_value and predicted interval bounds

ChangeEvent:
 id: string
 timestamp: timestamp
 entity:
 entity_id: string
 entity_type: enum # SERVICE | RESOURCE | CLUSTER
 event_type: enum # DEPLOYMENT | CONFIG_CHANGE | CRASH | INFRA_FAILURE | MAINTENANCE | TOPOLOGY_CHANGE
 severity: enum # INFO | WARNING | CRITICAL
 details:
 description: string
 version_from: string # for DEPLOYMENT
 version_to: string # for DEPLOYMENT
 change_diff: string # for CONFIG_CHANGE
 error_message: string # for CRASH
 # env, region, cluster are resolved from topology by entity_id
```

The `AnomalyEvent` payload mirrors the `AnomalyRaised` / `AnomalyNormalized` contract emitted by the external `anomaly-processor` — see [rca-design.md, High-Level Architecture & Module Contracts](../root-cause-analysis/rca-design.md#high-level-architecture--module-contracts). Only two events are emitted per anomaly lifecycle (raised and normalized); there is no continuous metric stream.

### Scope type rules

| Condition | scope_type | incident_subgraph source |
|--------------------------------------------|----------------|----------------------------------------------|
| Seed anomaly entity is a BT ID | BT_SCOPED | BT subgraph from BT Topology Storage |
| Seed anomaly entity is a Service or Resource | SERVICE_SCOPED | Neighborhood extraction from global topology |

### Resource × Business Transaction relationship

A Resource is an operation (HTTP route, gRPC method, queue topic) provided or consumed by a Service. A single Resource can participate in zero or many Business Transactions:

- Login API may serve transactions A, B, C — and also serve calls outside any known BT.
- The Resource itself does not store a list of BTs; the relationship is held in BT Topology Storage.

Metrics are computed at three levels:

| Level | Owner | Used by Story Builder |
|-------|-------|----------------------|
| Per-Resource (overall) | Resource | sim_topo on Resource topology; Story default scope |
| Per-(Resource × BT) | Resource within BT context | sim_bt clustering signal; BT-scoped subgraph extraction |
| Per-Service | Service (USE metrics only) | Capacity context; not used for sim_topo |

Story Builder uses the `bt_id` field on incoming AnomalyEvents to compute `sim_bt` and to populate `Story.affected_bts`. BT detection logic itself runs upstream.

## 2. Input Data Format

AnomalyEvent and ChangeEvent structures are defined in chapter 1 as part of the Story model. This chapter defines the transport wrapper.

### NormalizedEvent (Event Bus input)

Story Builder receives NormalizedEvents from the RCA Event Bus. This is a transport wrapper that unifies the discrete anomaly lifecycle events emitted by `anomaly-processor` and the change events emitted by CI/CD and config-management sources.

```yaml
NormalizedEvent:
 id: string
 source_type: enum # ANOMALY_RAISED | ANOMALY_NORMALIZED | CHANGE
 timestamp: timestamp
 entity:
  entity_id: string
  entity_type: enum # SERVICE | RESOURCE | BT | CLUSTER
  bt_id: string # optional, BT this event belongs to
  operation_id: string # optional, operation within BT
 # exactly one of the following is populated
 anomaly: AnomalyEvent # if source_type = ANOMALY_RAISED or ANOMALY_NORMALIZED
 change: ChangeEvent # if source_type = CHANGE
```

`ANOMALY_RAISED` opens the active period of an anomaly; `ANOMALY_NORMALIZED` closes it. No intermediate updates are sent. BT relationship (`bt_id`, `operation_id`) arrives in AnomalyEvent and is propagated to NormalizedEvent. Story Builder collects `affected_bts` as a union of all `bt_id` values from its anomalies. BT detection logic is outside Story Builder scope.

## 3. Story Preparation Algorithm

### 3.1 Anomaly Similarity Function

Two anomaly events are considered related if they score high on a weighted multi-dimensional similarity:

`sim(Ai, Aj) = w_time * sim_time + w_topo * sim_topo + w_bt * sim_bt + w_metric * sim_metric`

| Component | Formula | Weight | Meaning |
|--------------|--------------------------------------------------|--------|-------------------------------------------------------------------------------------|
| `sim_time` | `exp(-\|delta_t\| / tau)`, tau=600s | 0.4 | Exponential decay over time gap. Within 2 min -> 80%, 10 min -> ~37%, 30 min -> ~5% |
| `sim_topo` | `1 / (1 + shortest_path(Ai.entity, Aj.entity))` | 0.3 | Inverse graph distance. Same entity: 1.0, adjacent: 0.5, 2 hops: 0.33 |
| `sim_bt` | bt_id match (see below) | 0.2 | Same business transaction context -> strong clustering signal |
| `sim_metric` | Correlation matrix lookup (see Section 3.2) | 0.1 | Correlation between metric types |

**Threshold:** `theta = 0.5`. Two anomalies with `sim >= theta` belong to the same Story.

**sim_topo details:**
- Computed on the Resource-level topology supplied by upstream (Service nodes also present for USE-only signals)
- Infrastructure hierarchy (region -> AZ -> data center -> cluster -> host) is part of the graph, so `sim_topo` captures infrastructure proximity automatically
- **Depth-limited BFS** with `max_depth = 5`. If target not found within 5 hops -> `sim_topo = 0`. Rationale: at distance 5, `sim_topo = 1/(1+5) = 0.17`, contribution after weighting = 0.05 - negligible. Entities >5 hops apart are unlikely part of the same incident
- With average graph degree ~5 and max_depth=5, BFS visits at most ~3,000 nodes per query - fast even in Python (~3ms)
- Results cached with TTL = 5 min (aligned to topology update frequency)
- Disconnected entities -> not found within max_depth -> `sim_topo = 0`

**sim_bt details:**
- `bt_id` is taken from AnomalyEvent directly

| Ai.bt_id | Aj.bt_id | sim_bt | Rationale |
|----------|----------|--------|------------------------------------------------------|
| X | X | 1.0 | Same BT - very likely same incident |
| X | Y | 0.0 | Different BTs - unlikely related |
| X | empty | 0.5 | One is BT-scoped, other is not - neutral |
| empty | empty | 0.5 | Neither is BT-scoped - neutral, rely on other signals |

### 3.2 Metrics

Metrics follow two standard methodologies mapped to architecture layers:
- **RED** (Rate, Errors, Duration) - for request-driven entities (Resource, BT)
- **USE** (Utilization, Saturation, Errors) - for resource-driven entities (Service, Cluster)

| Metric | Method | Applicable entities | Scope | Unit | Description |
|-----------------|--------|--------------------------------|------------------|--------------|---------------------------------------------------------------------|
| request_rate | RED-R | Resource, BT | Resource (and Resource × BT) | requests/sec | Request throughput |
| error_rate | RED-E | Resource, BT | Resource (and Resource × BT) | ratio (0-1) | Fraction of error responses (5xx, gRPC errors) |
| p95_latency | RED-D | Resource, BT | Resource (and Resource × BT) | ms | 95th percentile response time |
| utilization | USE-U | Service, Cluster | Service-global | ratio (0-1) | CPU/memory usage ratio |
| saturation | USE-S | Service, Cluster | Service-global | ratio (0-1) | Queue depth, connection pool exhaustion |
| log_error_count | USE-E | Service | Service-global | errors/min | Error-level log entries |
| availability | - | Service, Cluster | Service-global | ratio (0-1) | Health state. 0.0=down, 1.0=healthy. Cluster: fraction of alive members |

**Scope** defines where the metric is measured:
- **Resource**: per Resource (e.g., the `checkout` Resource on `frontend` has its own metrics). Enables Resource-level Story clustering.
- **Resource × BT**: same Resource viewed within a specific Business Transaction context.
- **Service-global**: per Service instance, not tied to any single Resource.

**Layer applicability:**
- RED metrics don't apply to Service-global layer - measured per Resource
- USE metrics don't apply to Resource layer - Resources don't own CPU/memory
- availability applies to Service and Cluster

**Cluster availability** is not binary - it is the fraction of healthy members. A 3-node DB cluster with 2 nodes down has availability = 0.33. Below quorum threshold -> effective outage even though one node is alive.

### Metric Correlation Matrix

`sim_metric` value is looked up from this symmetric matrix. Metrics from different methods (RED vs USE) have lower correlation because they measure different aspects. availability has moderate correlation with most metrics because an outage produces cascading anomalies.

| Metric A \ Metric B | request_rate | error_rate | p95_latency | utilization | saturation | log_error_count | availability |
|-----------------------|--------------|------------|-------------|-------------|------------|-----------------|--------------|
| **request_rate** | 1.0 | 0.7 | 0.6 | 0.4 | 0.5 | 0.3 | 0.5 |
| **error_rate** | 0.7 | 1.0 | 0.7 | 0.3 | 0.4 | 0.8 | 0.7 |
| **p95_latency** | 0.6 | 0.7 | 1.0 | 0.7 | 0.7 | 0.5 | 0.5 |
| **utilization** | 0.4 | 0.3 | 0.7 | 1.0 | 0.8 | 0.3 | 0.4 |
| **saturation** | 0.5 | 0.4 | 0.7 | 0.8 | 1.0 | 0.3 | 0.4 |
| **log_error_count** | 0.3 | 0.8 | 0.5 | 0.3 | 0.3 | 1.0 | 0.6 |
| **availability** | 0.5 | 0.7 | 0.5 | 0.4 | 0.4 | 0.6 | 1.0 |

**Key correlation rationale:**
- error_rate -> log_error_count (0.8): log errors and response errors co-occur - same root cause produces both
- utilization -> saturation (0.8): resource usage and queue buildup are tightly coupled
- error_rate -> availability (0.7): downstream outage directly causes upstream error responses
- error_rate -> p95_latency (0.7): overloaded services return errors slowly; timeouts cause both
- p95_latency -> utilization (0.7): CPU/memory pressure directly increases latency
- p95_latency -> saturation (0.7): queue buildup increases wait time
- request_rate -> error_rate (0.7): traffic spikes trigger errors; error-induced retries increase rate
- log_error_count -> availability (0.6): outage generates burst of error logs before and after failure
- request_rate -> availability (0.5): outage causes request_rate to drop (or spike via retries)
- utilization -> error_rate (0.3): high resource usage rarely causes errors directly (saturation does)

### 3.3 Online Clustering Algorithm

Story construction runs in **streaming mode** - processes each NormalizedEvent as it arrives.

```plantuml
@startuml
title Story Builder - Online Clustering

start

:NormalizedEvent arrives from Event Bus;

if (source_type?) then (ANOMALY)
 :Extract AnomalyEvent A_new;
 
 :For each active Story:\ncompute max_sim = max(sim(A_new, anom))\nfor all anom in story.anomalies;
 
 :Find best match across all active Stories;
 
 if (max_sim >= theta?) then (yes)
 :Collect all Stories where any sim >= theta;
 
 if (matches > 1 Story?) then (yes)
 :Merge all matching Stories:\n- union anomalies and events\n- t_start = min(all t_start)\n- t_end = max(all t_end)\n- keep oldest Story ID\n- recompute incident_subgraph;
 else (no)
 :Attach A_new to matching Story:\n- add to anomalies list\n- t_end = max(t_end, A_new.time);
 endif
 
 :Recompute incident_subgraph;
 :Update affected_bts from A_new.bt_id;
 
 else (no match)
 :Create new Story:\n- A_new becomes seed\n- t_start = t_end = A_new.time\n- compute initial incident_subgraph;
 endif

else (CHANGE)
 :Extract ChangeEvent E;
 
 :For each active Story S, attach E if both hold:;
 note right
 Temporal: E.time in [S.t_start - delta_pre, S.t_end + delta_post]
 Entity: E.entity in anomalous entities of S
 end note
 
endif

:Check all active Stories:\nif no new anomaly for t_inactive -> CLOSE;

:Emit updated/new Story to RCA Orchestrator;

stop

@enduml
```

### 3.4 Algorithm Parameters

| Parameter | Default | Description |
|----------------------------------|---------|------------------------------------------------------------------------|
| theta (similarity threshold) | 0.5 | Minimum similarity to attach anomaly to Story |
| tau (time decay constant) | 600s | Controls temporal similarity decay speed |
| t_inactive (inactivity timeout) | 60 min | Story closes after this period without new anomalies |
| delta_pre (change event pre-margin) | 10 min | Look for change events this far before Story start |
| delta_post (change event post-margin)| 5 min | Look for change events this far after Story end |

delta_pre > delta_post because deploys typically **precede** anomalies (cause before effect).

### 3.5 Incident Subgraph Extraction

Incident subgraph is the topology scope relevant to the Story.

**Extraction rules:**
1. Collect all unique `entity_id` from `story.anomalies`
2. For each anomalous entity, add all 1-hop neighbors (upstream and downstream) from global topology
3. Include all edges between collected nodes (induced subgraph)
4. **BT override:** if `scope_type = BT_SCOPED`, replace with BT subgraph from BT Topology Storage

```plantuml
@startuml
title Incident Subgraph Extraction

rectangle "Global Topology" {
 node A
 node B
 node C
 node D
 node E
 node F
 node G
 
 A --> B
 B --> C
 B --> D
 C --> E
 D --> E
 E --> F
 F --> G
}

note right of B : anomalous
note right of E : anomalous

rectangle "Extracted incident_subgraph" #LightBlue {
 node A2
 node B2 #Pink
 node C2
 node D2
 node E2 #Pink
 node F2
 
 A2 --> B2
 B2 --> C2
 B2 --> D2
 C2 --> E2
 D2 --> E2
 E2 --> F2
}

note bottom of "Extracted incident_subgraph"
 Pink = anomalous entity
 Blue = 1-hop neighbor
 G excluded (2 hops from nearest anomaly)
end note

@enduml
```

### 3.6 Story Merge

When a new anomaly matches multiple active Stories, they ust be merged.

**Merge rules:**
- Story ID: keep the oldest (first created)
- `anomalies`: union of all anomalies from merged Stories
- `events`: union of all change events
- `seed_ids`: union of all seed IDs
- `t_start`: min across all Stories
- `t_end`: max across all Stories
- `incident_subgraph`: recomputed from merged anomaly set
- `affected_bts`: union of all bt_ids
- `scope_type`: BT_SCOPED if any merged Story was BT_SCOPED, otherwise SERVICE_SCOPED
- Merged (absorbed) Story IDs are recorded for traceability

## 4. Story Builder NFR Calculation

### Input volumetrics (from requirements.md)

| Parameter | Value |
|--------------------------------|--------------------------|
| Average anomaly rate | 1 event/min |
| Peak anomaly rate | 10 events/sec for 15 min |
| Peak burst volume | 9,000 events in 15 min |
| Max parallel Stories | 15 |
| Total topology entities | ~330k |
| E2E reaction latency | < 1 min |

### Similarity computation load

For each incoming anomaly, Story Builder computes similarity against all anomalies in all active Stories.

| Scenario | Active Stories | Avg anomalies/Story | Comparisons per event | Event rate | Comparisons/sec |
|-------------------|---------------|---------------------|-----------------------|------------|-----------------|
| Normal | 3 | 5 | 15 | 1/min | 0.25 |
| Moderate incident | 5 | 20 | 100 | 1/sec | 100 |
| Peak burst | 15 | 50 | 750 | 10/sec | 7,500 |

### Per-comparison cost

| Operation | Complexity | Notes |
|------------|----------------|----------------------------------------------------------------|
| sim_time | O(1) | Arithmetic: subtraction + exp |
| sim_topo | O(1) amortized | Cache lookup. Cache miss: depth-limited BFS (max ~3k nodes, ~3ms) |
| sim_bt | O(1) | String equality check |
| sim_metric | O(1) | Lookup in 7x7 matrix |
| **Total** | **O(1) amortized** | |

### Throughput estimate

| Metric | Normal | Peak |
|----------------------------|------------|-------------|
| Comparisons/sec | 0.25 | 7,500 |
| CPU time per comparison | ~1us | ~1us |
| Total CPU for similarity | negligible | ~7.5ms/sec |
| Graph cache lookups/sec | 0.25 | 7,500 |
| Subgraph recomputation/sec | 0.017 | 10 |

Similarity computation is not a bottleneck. At peak, 7,500 comparisons/sec at ~1us each consumes <1% CPU.

### Shortest-path cache

BFS is depth-limited to 5 hops (max ~3,000 nodes visited, ~3ms per uncached query). Still, at peak rate (7,500 comparisons/sec) cache misses would be expensive.

**Mitigation:**
- Cache shortest paths with TTL = 5 min (topology changes are infrequent)
- Only compute paths between entities that appear in anomaly events (not all pairs)
- Active entities during incident: typically 5-50 per Story. Unique pairs per Story: at most ~1,225 (50x49/2)
- Cache size at peak: 15 Stories x 1,225 pairs x 8 bytes - 150 KB
- Cache miss rate in practice: low - same entities recur across anomalies within an incident

### Memory estimate

| Component | Normal | Peak |
|------------------------|-----------|-------------------|
| Active Stories | 3 x ~2 KB | 15 x ~10 KB = 150 KB |
| Shortest-path cache | ~10 KB | ~150 KB |
| Incident subgraphs | 3 x ~5 KB | 15 x ~50 KB = 750 KB |
| **Total** | **~25 KB** | **~1 MB** |

### Latency budget

E2E requirement: < 1 min. Story Builder share:

| Stage | Budget |
|--------------------------|----------|
| Event from bus | ~0 (in-memory queue for PoC) |
| Similarity computation | < 10ms |
| Subgraph recomputation | < 50ms |
| BT subgraph query | < 20ms |
| **Total Story Builder** | **< 100ms** |

Story Builder is well within the 1-min E2E budget. Dominant latency consumers are upstream (anomaly detection) and downstream (Graph + Causal RCA).

### NFR summary

| Requirement | Target | Story Builder capability |
|--------------------------|-----------------|---------------------------------------|
| Throughput (events/sec) | 10 (peak) | >1,000 (single-threaded Python) |
| Processing latency | < 1 sec | < 100ms |
| Memory | < 100 MB | < 1 MB at peak |
| Max parallel Stories | 15 | Limited by configuration, not resources |
| Horizontal scalability | Not required | Partition by entity hash if needed |

## 5. RCA Topology Store - Requirements from Story Builder

### Required operations

Story Builder is a **read-only consumer** of the RCA Topology Store. The following operations are required:

| Operation | Input | Output | Usage in Story Builder |
|--------------------------------------------|--------------------------|-------------------------------|--------------------------------------------------------------|
| `shortest_path_length(entity_a, entity_b)` | Two entity IDs | Integer (hop count) | sim_topo calculation |
| `get_neighbors(entity_id, depth=1)` | Entity ID, depth | Set of entity IDs + edges | Incident subgraph extraction (1-hop neighbors) |
| `get_induced_subgraph(entity_ids)` | Set of entity IDs | Subgraph (nodes + edges) | Incident subgraph construction from anomalous entities + neighbors |
| `get_bt_subgraph(bt_id)` | BT identifier | BT topology subgraph | Incident subgraph for BT_SCOPED Stories |
| `get_entity_tags(entity_id)` | Entity ID | Map (env, region, cluster) | sim_bt tag resolution (if needed beyond bt_id) |

### Non-functional requirements

| Requirement | Value | Rationale |
|-----------------------|-------------|----------------------------------------------------------------|
| Read latency | < 10ms | Story Builder processes events in < 100ms total |
| Graph size | ~330k nodes, ~1.6M edges | Full topology at target volumetrics |
| Update frequency | Minutes | Topology changes are infrequent; Story Builder uses cached paths |
| Consistency | Eventual | Seconds-stale topology is acceptable for incident scoping |
| Concurrent readers | 1 (PoC), N (target) | Single Story Builder instance for PoC |

### Framework recommendation

| Option | Pros | Cons | Fit |
|---------------------------|----------------------------------------------------------------------|--------------------------------------------------|-----------------|
| **NetworkX (in-memory)** | Native Python, rich API (shortest_path, subgraph, BFS), zero deploy | Full graph in memory (~200MB for 330k nodes) | **Best for PoC** |
| igraph | Faster than NetworkX for large graphs (C backend), Python bindings | Less intuitive API | If NetworkX too slow |
| Neo4j | Cypher queries, built-in shortest path, scales to millions | External dependency, deployment overhead | Overkill for PoC |
| SQLite + adjacency table | Persistent, zero-config | Manual graph algorithms, no native graph ops | Too low-level |

**Recommendation: NetworkX DiGraph** for PoC. All required operations are built-in:

```
nx.shortest_path_length(G, source, target) -> sim_topo
nx.ego_graph(G, node, radius=1) -> 1-hop neighbors
G.subgraph(nodes).copy() -> induced subgraph
```

BT subgraphs: separate NetworkX DiGraph per BT, loaded from BT Topology Storage.

**Target system (330k nodes):** NetworkX will consume ~200MB RAM for the full graph. Acceptable for a single-instance deployment. If memory or performance becomes an issue, migrate to igraph (same API pattern, C backend, ~10x faster for BFS/shortest path).

## 6. Story Storage

### Requirements

| Requirement | Description |
|----------------------|----------------------------------------------------------------------------------|
| Story lifetime | Typically ~1 hour (from first anomaly to closure after t_inactive=60 min) |
| Mutation frequency | Frequent during active phase (anomalies/events attach, subgraph recomputed) |
| Persistence | Active Stories ust survive process restart |
| Retention | Closed Stories retained at least 7 days for post-mortem analysis |
| Concurrent access | Single writer (Story Builder), multiple readers (RCA Orchestrator, Reporting) |

### Query operations

| Operation | Input | Output | Used by |
|----------------------------------------------|------------------------|----------------|----------------------|
| `save(story)` | Story | void | Story Builder |
| `close(story_id)` | string | void | Story Builder |
| `merge(story_ids)` | list of string | Story | Story Builder |
| `get(story_id)` | string | Story | Orchestrator |
| `get_active()` | - | list of Story | Story Builder, Orchestrator |
| `find_by_time_window(t_start, t_end)` | two timestamps | list of Story | Reporting |
| `find_by_entity(entity_id)` | string | list of Story | Reporting |
| `find_by_bt(bt_id)` | string | list of Story | Reporting |
| `get_closed(since)` | timestamp | list of Story | Reporting |

### PoC implementation

```plantuml
@startuml
title Story Storage - PoC Architecture

package "In-Memory" {
 collections "Active Stories\ndict[id -> Story]" as active
}

package "File Storage" {
 database "YAML files\n{story_id}.yaml" as files
}

[Story Builder] -right -> active : save / update / merge
active -down -> files : on close()
active -right -> [RCA Orchestrator] : get_active, get
files -right -> [Reporting] : find_by_*, get_closed

note bottom of active
 Active Stories: dict lookup O(1)
 Queries on active: linear scan
 (acceptable for - 15 Stories)
end note

note bottom of files
 One YAML file per closed Story
 ~20 Stories/day x 7 days = ~140 files
 find_by_*: load + filter (acceptable at PoC scale)
end note

@enduml
```

**PoC approach:**
- **Active Stories**: Python `dict` keyed by story_id. All queries on active Stories are O(1) lookup or linear scan over - 15 entries
- **On close**: serialize Story to YAML file in a designated directory. File name: `{story_id}.yaml`
- **On startup**: load all YAML files with status=ACTIVE back into memory (crash recovery)
- **Historical queries**: load and filter closed Story files. ~20 Stories/day x 7 days = ~140 files - trivially fast
## 7. Case Study - Online Boutique: paymentservice CPU Spike

### Scenario

This case study uses the **Google Online Boutique** application - the reference microservices demo from RCAEval. The system consists of 12 microservices that form an e-commerce platform.

**Incident:** `paymentservice` experiences a CPU spike due to a memory leak in the payment processing library. This causes latency degradation in payment operations, which propagates through the checkout flow to frontend users.

**Online Boutique Topology** (simplified call graph):

```
frontend -> checkoutservice -> paymentservice -> (external payment gateway)
 -> 
 -> cartservice -> redis
 -> productcatalogservice -> database
 -> recommendationservice -> productcatalogservice
 -> adservice
 -> shippingservice -> database
 -> emailservice
```

**Propagation path (bottom-up):**

```
Service: paymentservice (cpu_utilization anomaly)
 -> GRPC dependency
Service: checkoutservice (latency + error_rate anomalies)
 -> GRPC dependency
Service: frontend (latency + error_rate anomalies)
 -> part of
BT: BT-Checkout PlaceOrder
```

### Event timeline

| Time | Event | Type | Entity | Metric | Value |
|--------|-------------------------------------------|---------------|---------------------------|-----------------|-----------------|
| T+0 | paymentservice CPU spikes | AnomalyEvent | paymentservice | cpu_utilization | 0.95 (norm: 0.35) |
| T+1min | paymentservice latency increases | AnomalyEvent | paymentservice | p95_latency | 2500ms (norm: 80ms) |
| T+2min | checkoutservice latency spikes | AnomalyEvent | checkoutservice | p95_latency | 3200ms (norm: 150ms) |
| T+2min | checkoutservice error rate rises | AnomalyEvent | checkoutservice | error_rate | 0.18 |
| T+3min | frontend latency anomaly | AnomalyEvent | frontend | p95_latency | 4500ms |
| T+3min | frontend error rate rises | AnomalyEvent | frontend | error_rate | 0.12 |
| T+4min | BT-Checkout PlaceOrder latency anomaly | AnomalyEvent | BT-Checkout | p95_latency | 5000ms |
| T+4min | BT-Checkout error rate anomaly | AnomalyEvent | BT-Checkout | error_rate | 0.15 |

**ChangeEvent:** Deployment event detected 8 minutes before the anomaly:

| Time | Event | Type | Entity | Details |
|--------|-------------------------------------------|---------------|---------------------------|-----------------|
| T-8min | paymentservice deployed v2.3.1 | ChangeEvent | paymentservice | version_to: "v2.3.1" |

### Story construction walkthrough

**T+0 - paymentservice cpu_utilization = 0.95:**

No active Stories. Create Story S1:
- seed: paymentservice (cpu_utilization anomaly)
- T = [T+0, T+0]
- incident_subgraph: paymentservice + 1-hop neighbors (checkoutservice)
- scope_type: SERVICE_SCOPED

**T+1min - paymentservice p95_latency anomaly:**

```
sim(paymentservice [p95_latency], paymentservice [cpu_utilization]):
 sim_time = exp(-60/600) = 0.90 x 0.4 = 0.36
 sim_topo = 1/(1+0) = 1.0 x 0.3 = 0.30 (same entity)
 sim_bt = both empty = 0.5 x 0.2 = 0.10
 sim_metric = p95_latency -> cpu_utilization = 0.7 x 0.1 = 0.07
 total = 0.83 >= theta(0.5) -> ATTACH to S1
```

**T+2min - checkoutservice p95_latency anomaly:**

```
sim(checkoutservice, paymentservice [p95_latency]):
 sim_time = exp(-60/600) = 0.90 x 0.4 = 0.36
 sim_topo = 1/(1+1) = 0.5 x 0.3 = 0.15 (checkout -> paymentservice = 1 hop)
 sim_bt = both empty = 0.5 x 0.2 = 0.10
 sim_metric = p95_latency -> p95_latency = 1.0 x 0.1 = 0.10
 total = 0.71 >= theta -> ATTACH to S1
```

**T+2min - checkoutservice error_rate anomaly:**

```
sim(checkoutservice [error_rate], checkoutservice [p95_latency]):
 sim_time = exp(0/600) = 1.0 x 0.4 = 0.40
 sim_topo = 1/(1+0) = 1.0 x 0.3 = 0.30 (same entity)
 sim_bt = both empty = 0.5 x 0.2 = 0.10
 sim_metric = error_rate -> p95_latency = 0.7 x 0.1 = 0.07
 total = 0.87 >= theta -> ATTACH to S1
```

**T+3min - frontend p95_latency anomaly:**

```
sim(frontend, checkoutservice [p95_latency]):
 sim_time = exp(-60/600) = 0.90 x 0.4 = 0.36
 sim_topo = 1/(1+1) = 0.5 x 0.3 = 0.15 (frontend -> checkout = 1 hop)
 sim_bt = both empty = 0.5 x 0.2 = 0.10
 sim_metric = p95_latency -> p95_latency = 1.0 x 0.1 = 0.10
 total = 0.71 >= theta -> ATTACH to S1
```

**T+3min - frontend error_rate, T+4min - BT-Checkout anomalies:** all attach via similar calculations (close in time, within 1-2 hops of existing anomalies).

**T+4min - ChangeEvent attachment (paymentservice deploy v2.3.1):**

```
Temporal: T-8min in [S1.t_start - 10min, S1.t_end + 5min] = [T-10min, T+9min] -> YES
Entity: paymentservice in S1.anomalous_entities -> YES
 -> ATTACH to S1
```

### Resulting Story S1

```yaml
Story:
 id: "story-paymentservice-cpu-001"
 status: ACTIVE
 time_window:
 t_start: "T+0:00"
 t_end: "T+4:00"
 seed_ids: ["anom-paymentservice-cpu"]
 anomalies:
 # Service layer (paymentservice)
 - {entity: paymentservice, metric: cpu_utilization, value: 0.95, anomaly_score: 0.95}
 - {entity: paymentservice, metric: p95_latency, value: 2500ms, anomaly_score: 0.90}
 # Service layer (checkoutservice)
 - {entity: checkoutservice, metric: p95_latency, value: 3200ms, anomaly_score: 0.85}
 - {entity: checkoutservice, metric: error_rate, value: 0.18, anomaly_score: 0.75}
 # Service layer (frontend)
 - {entity: frontend, metric: p95_latency, value: 4500ms, anomaly_score: 0.80}
 - {entity: frontend, metric: error_rate, value: 0.12, anomaly_score: 0.65}
 # BT layer
 - {entity: BT-Checkout, metric: p95_latency, value: 5000ms, bt_id: "place-order", anomaly_score: 0.85}
 - {entity: BT-Checkout, metric: error_rate, value: 0.15, bt_id: "place-order", anomaly_score: 0.70}
 events:
 - {entity: paymentservice, event_type: DEPLOYMENT, version_to: "v2.3.1", timestamp: "T-8min"}
 affected_bts: ["place-order"]
 scope_type: SERVICE_SCOPED
```

### Incident subgraph

```plantuml
@startuml
title "Story S1 - paymentservice CPU Spike Incident Subgraph"

skinparam rectangle {
 BackgroundColor<<anomalous>> #FFB3B3
 BackgroundColor<<neighbor>> #B3D9FF
 BackgroundColor<<bt>> #D9FFB3
}

rectangle "Service Layer" {
 rectangle "frontend" <<anomalous>> as FE
 rectangle "checkoutservice" <<anomalous>> as CH
 rectangle "paymentservice" <<anomalous>> as PAY
 rectangle "cartservice" <<neighbor>> as CA
 rectangle "productcatalogservice" <<neighbor>> as PC
 rectangle "recommendationservice" <<neighbor>> as REC
 rectangle "adservice" <<neighbor>> as AD
 rectangle "shippingservice" <<neighbor>> as SHIP
 rectangle "emailservice" <<neighbor>> as EMAIL
}

rectangle "Data Layer" {
 rectangle "redis" <<neighbor>> as REDIS
 rectangle "database" <<neighbor>> as DB
}

rectangle "BT Layer" {
 rectangle "BT-Checkout PlaceOrder" <<bt>> as BT1
}

FE - -> CH : HTTP
FE - -> CA : HTTP
FE - -> PC : HTTP
FE - -> REC : HTTP
FE - -> AD : HTTP
FE - -> SHIP : HTTP
FE - -> EMAIL : HTTP
CH - -> PAY : GRPC
CA - -> REDIS : TCP
PC - -> DB : SQL
SHIP - -> DB : SQL

BT1 .down.> FE
BT1 .down.> CH
BT1 .down.> PAY

legend right
 |= Color |= Meaning |
 | <#FFB3B3> | Anomalous entity |
 | <#B3D9FF> | 1-hop neighbor |
 | <#D9FFB3> | Affected BT |
endlegend

@enduml
```

### Observations

1. **Single root cause chain**: The Story captures a clean causal chain from paymentservice (root cause) -> checkoutservice (immediate downstream) -> frontend (user-facing) -> BT-Checkout (business impact).

2. **ChangeEvent attachment**: The deployment event (paymentservice v2.3.1) is attached to S1 because:
 - Temporal: deploy occurred 8 min before first anomaly (within delta_pre = 10 min pre-margin)
 - Entity: paymentservice is the first anomalous entity in the chain
 - This provides strong evidence that the deploy caused the incident

3. **Multiple metrics per entity**: paymentservice has both cpu_utilization and p95_latency anomalies. Same-entity anomalies have sim_topo=1.0, guaranteeing they cluster together.

4. **BT impact**: One BT affected (BT-Checkout PlaceOrder), which directly depends on the paymentservice. This is a linear propagation pattern - one root cause impacts one business flow.

5. **Seed anomaly is the root cause**: paymentservice cpu_utilization is both the Story seed (first anomaly) and the actual root cause. The attached ChangeEvent (deploy v2.3.1) provides additional evidence for the root cause hypothesis.

## 8. Two Parallel Stories - Alignment with RCA Case Study

This section demonstrates how Story Builder handles **two independent incidents** occurring within the same time window. This pattern is critical for real-world scenarios where multiple unrelated failures can co-occur.

### Scenario: DB Deploy + Independent Cart Bug

Two independent failures occur within a 5-minute window in Online Boutique:

| # | Root cause | Time | Entity | Nature |
|---|-----------|------|--------|--------|
| 1 | Database deploy (bad index) | T+0 | database | Bad deploy causes full table scan on `orders` table |
| 2 | Cart service bug | T+3min | cartservice | Code bug causes 50% errors on AddItem calls |

These are independent:
- **Chain 1 (DB deploy)**: database -> paymentservice -> checkoutservice -> frontend -> BT-Checkout
- **Chain 2 (Cart bug)**: cartservice -> frontend -> BT-Cart

### Mapping to RCAEval Case Study

| RCAEval Case Study | Online Boutique Demo |
|---------------|----------------------|
| DB deploy (bad index) -> root cause #1 | database deploy (bad index) -> root cause #1 |
| Cart bug -> root cause #2 | cartservice bug -> root cause #2 |
| Story S - (checkout chain) | Story S - (paymentservice chain) |
| Story S - (cart chain) | Story S - (cartservice chain) |
| GW:/checkout and GW:/cart separated | `frontend.checkout` and `frontend.cart` Resources separated (supplied pre-clustered by upstream) |
| Deploy_DB attaches to S - only | database deploy attaches to S - only |
| Cart bug event attaches to S - only | cartservice bug attaches to S - only |

### Event timeline (merged)

| Time | Event | Type | Entity | Metric | Root cause |
|---------|----------------------------------------|---------------|-----------------------|-----------------|------------|
| T+0 | database deploy v3.1 applied | ChangeEvent | database | - | #1 |
| T+1min | database latency spikes | AnomalyEvent | database | p95_latency | #1 |
| T+2min | paymentservice latency increases | AnomalyEvent | paymentservice | p95_latency | #1 |
| T+3min | cartservice error rate spikes | AnomalyEvent | cartservice | error_rate | #2 |
| T+3min | checkoutservice latency spikes | AnomalyEvent | checkoutservice | p95_latency | #1 |
| T+4min | frontend.checkout Resource error rate rises | AnomalyEvent | frontend.checkout | error_rate | #1 |
| T+4min | frontend.cart Resource error rate rises | AnomalyEvent | frontend.cart | error_rate | #2 |
| T+5min | BT-Checkout PlaceOrder latency anomaly | AnomalyEvent | BT-Checkout | p95_latency | #1 |
| T+5min | BT-Cart AddItem error rate anomaly | AnomalyEvent | BT-Cart | error_rate | #2 |

### Why two Stories form (not one)

The key separation point is **topological distance** between the two failure chains.

**Chain 1 (DB deploy):** database -> paymentservice -> checkoutservice -> frontend.checkout
**Chain 2 (Cart bug):** cartservice -> frontend.cart

The Resources arrive pre-clustered from upstream, so:
- `frontend.checkout` and `frontend.cart` are **separate entities** in the Resource-level topology
- `cartservice` and `paymentservice` are **not directly connected** (no dependency edge between them)
- `cartservice` uses `redis`, while `paymentservice` uses `database` - different data stores

When the cartservice error_rate anomaly (T+3min) arrives and is compared to Story S - anomalies:

```
sim(cartservice, paymentservice):
 sim_time = exp(-60/600) = 0.90 x 0.4 = 0.36
 sim_topo = 1/(1+ in ) = 0.0 x 0.3 = 0.00 (no path within 5 hops)
 sim_bt = both empty = 0.5 x 0.2 = 0.10
 sim_metric = error_rate -> p95_latency = 0.7 x 0.1 = 0.07
 total = 0.53 - borderline, but sim_topo=0 is the decisive signal
```

```
sim(cartservice, checkoutservice):
 sim_time = exp(0/600) = 1.0 x 0.4 = 0.40
 sim_topo = 0.0 x 0.3 = 0.00 (no direct dependency)
 sim_bt = both empty = 0.5 x 0.2 = 0.10
 sim_metric = error_rate -> p95_latency = 0.7 x 0.1 = 0.07
 total = 0.57
```

0.57 is above theta=0.5, but when the `frontend.cart` Resource anomaly arrives (T+4min), it matches cartservice much better:

```
sim(frontend.cart, cartservice):
 sim_time = exp(-60/600) = 0.90 x 0.4 = 0.36
 sim_topo = 1/(1+1) = 0.50 x 0.3 = 0.15 (direct dependency)
 sim_bt = both empty = 0.5 x 0.2 = 0.10
 sim_metric = error_rate -> error_rate = 1.0 x 0.1 = 0.10
 total = 0.71 -> ATTACH to S - 
```

And `frontend.cart` vs S - anomalies (`frontend.checkout`):

```
sim(frontend.cart, frontend.checkout):
 sim_time = exp(0/600) = 1.0 x 0.4 = 0.40
 sim_topo = 1/(1+2) = 0.33 x 0.3 = 0.10 (different Resource subgraphs)
 sim_bt = both empty = 0.5 x 0.2 = 0.10
 sim_metric = error_rate -> error_rate = 1.0 x 0.1 = 0.10
 total = 0.70
```

Both scores are above theta. But S - is a better topological fit (cartservice -> frontend.cart = 1 hop direct dependency). The cartservice anomaly was already placed in S - , and frontend.cart attaches to it.

**Critical point:** Resource-level granularity (supplied by upstream) is what makes this separation possible. If the upstream pipeline aggregated frontend's traffic at Service level only, both error streams would merge into one anomaly and the two failures would be clustered into a single Story - mixing two independent root causes. The Resource model is therefore an input contract, not an option.

### Resulting Stories

**Story S - (DB deploy chain):**

```yaml
Story:
 id: "story-db-deploy-001"
 status: ACTIVE
 time_window: {t_start: "T+1min", t_end: "T+5min"}
 seed_ids: ["anom-database-latency"]
 anomalies:
 - {entity: database, metric: p95_latency, value: 150ms, anomaly_score: 0.90}
 - {entity: paymentservice, metric: p95_latency, value: 2500ms, anomaly_score: 0.85}
 - {entity: checkoutservice, metric: p95_latency, value: 3200ms, anomaly_score: 0.80}
 - {entity: "frontend.checkout", metric: error_rate, value: 0.12, anomaly_score: 0.65}
 - {entity: BT-Checkout, metric: p95_latency, value: 5000ms, bt_id: "place-order", anomaly_score: 0.85}
 events:
 - {entity: database, event_type: DEPLOYMENT, version_to: "v3.1", timestamp: "T+0"}
 affected_bts: ["place-order"]
 scope_type: SERVICE_SCOPED
```

**Story S - (cart bug chain):**

```yaml
Story:
 id: "story-cart-bug-002"
 status: ACTIVE
 time_window: {t_start: "T+3min", t_end: "T+5min"}
 seed_ids: ["anom-cartservice-error-rate"]
 anomalies:
 - {entity: cartservice, metric: error_rate, value: 0.50, anomaly_score: 0.90}
 - {entity: "frontend.cart", metric: error_rate, value: 0.35, anomaly_score: 0.70}
 - {entity: BT-Cart, metric: error_rate, value: 0.40, bt_id: "add-to-cart", anomaly_score: 0.75}
 events: [] # No change event - code bug without deployment record
 affected_bts: ["add-to-cart"]
 scope_type: SERVICE_SCOPED
```

### Change event attachment

- **Database deploy event** (v3.1, T+0):
 - S - : Temporal T+0 in [S - .t_start - 10min, S - .t_end + 5min] = [T-9min, T+10min] -> yes. Entity: database in S - anomalous entities -> yes. **Attached.**
 - S - : Entity: database in S - anomalous entities -> **not attached.** No cross-contamination.

- **Cart bug** (no change event detected):
 - This is a code bug without a corresponding deployment record (e.g., hotfix, feature flag, or undetected deploy). Story S - has no attached ChangeEvent, but the anomaly chain (cartservice -> frontend.cart -> BT-Cart) still provides sufficient evidence for RCA.

### Topology diagram

```plantuml
@startuml
title "Two Parallel Stories on Online Boutique Topology"

skinparam rectangle {
 BackgroundColor<<s1>> #FFB3B3
 BackgroundColor<<s2>> #B3B3FF
 BackgroundColor<<neighbor>> #E8E8E8
 BackgroundColor<<shared>> #FFE0B3
}

rectangle "Story S - - DB Deploy" <<s1>> as S1_LABEL
rectangle "Story S - - Cart Bug" <<s2>> as S2_LABEL

rectangle "Service Layer" {
 rectangle "database" <<s1>> as DB
 rectangle "paymentservice" <<s1>> as PAY
 rectangle "checkoutservice" <<s1>> as CH
 rectangle "cartservice" <<s2>> as CA
 rectangle "redis" <<neighbor>> as REDIS
 rectangle "frontend-proxy" <<neighbor>> as FP
}

rectangle "Resource Layer" {
 rectangle "frontend.checkout" <<s1>> as FEC
 rectangle "frontend.cart" <<s2>> as FEA
}

rectangle "BT Layer" {
 rectangle "BT-Checkout PlaceOrder" <<s1>> as BT1
 rectangle "BT-Cart AddItem" <<s2>> as BT2
}

PAY - -> DB : SQL
CH - -> PAY : GRPC
CA - -> REDIS : TCP
FP -down -> FEC
FP -down -> FEA
FEC - -> CH : HTTP
FEA - -> CA : HTTP
BT1 .down.> FEC
BT1 .down.> CH
BT1 .down.> PAY
BT2 .down.> FEA
BT2 .down.> CA

legend right
 |= Color |= Meaning |
 | <#FFB3B3> | Story S - (DB deploy) |
 | <#B3B3FF> | Story S - (Cart bug) |
 | <#E8E8E8> | 1-hop neighbor |
endlegend

@enduml
```

### Alignment with RCAEval Case Study algorithms

The two-Story pattern demonstrated here preserves the algorithms from the RCAEval case study:

1. **Resource-level inputs** (assumed pre-clustered): frontend traffic arrives split into `frontend.checkout` and `frontend.cart` Resources - same principle as GW split into GW:/checkout and GW:/cart in the RCAEval case study. Without this upstream guarantee, both failure chains merge into one Story.

2. **Story construction** (Part 0): online clustering with sim_topo as the primary separation signal - same algorithm. The sim_bt component provides additional separation when anomalies belong to different BTs.

3. **Change event attachment** (Step 3): temporal + entity overlap rules are identical. Database deploy attaches only to S - (paymentservice chain), not to S - - same cross-contamination prevention.

4. **Downstream RCA**: Each Story is passed independently to RCA Orchestrator. S - runs Graph+Causal RCA on the DB deploy chain. S - runs Graph+Causal RCA on the cart chain. Same three-layer pipeline (Story -> Graph -> Causal) as in the RCAEval case study.

5. **Key insight**: The Story Builder successfully separates two independent incidents that occur within the same 5-minute window, even when they share some infrastructure (frontend Service). This is achieved through:
 - **Resource model**: Different Resources of the same Service are treated as separate entities (input contract from upstream)
 - **Topological similarity**: sim_topo captures the structural distance between failure chains
 - **BT context**: Different affected BTs provide additional separation signal


