# RCA Module Architecture

<!-- TOC -->
* [RCA Module Architecture](#rca-module-architecture)
  * [RCA Module Internal Diagram](#rca-module-internal-diagram)
  * [Data Flow](#data-flow)
  * [RCA Topology Storage](#rca-topology-storage)
    * [Core Idea](#core-idea)
    * [Physical Schema](#physical-schema)
  * [Learning](#learning)
  * [Inference](#inference)
  * [Ranking and Summarization](#ranking-and-summarization)
<!-- TOC -->

Self-contained module following DDD. Operates independently given input data via two Kafka buses and sync queries.

**Inputs:** Topology Bus (entity lifecycle events from Catalog), Events Bus (anomalies from Telemetry, deploy events, manual incidents from Incident Management), Catalog API (full topology on demand), Telemetry Storage (historical metrics on demand).

**Output:** `RCAVerdict {root_cause, critical_failure, impact, confidence, attribution}` per Story → Incident Management Module.

## RCA Module Internal Diagram

```plantuml
@startuml
skinparam componentStyle rectangle
skinparam packageStyle rectangle
skinparam linetype ortho
top to bottom direction

queue "Topology Bus\n(Kafka)" as TB #FFE0CC
queue "Events Bus\n(Kafka)" as EB #FFE0CC
database "Catalog\nAPI" as CAPI
database "Telemetry\nStorage" as TS

package "RCA Module" #FFD2D2 {

  database "RCA Topology Storage\n(igraph)" as RTS #CCE5FF {
    [Topology Graph] as TG
    [BT Graph] as BTG
    [Indexes] as IDX
  }

  package "Learning" #FFF2CC {
    [Correlation ML] as CML
    [Statistical ML] as SML
    [Causality Matrix] as CMX
  }

  database "Model Store" as MS #CCE5FF

  package "Inference" #FFF2CC {
    [Story Builder] as SB
    [Events Ranking] as ERN
    [Graph RCA (PPR)] as GRCA
    [Causal RCA (DoWhy)] as CRCA
    [Statistical RCA (BARO)] as SRCA
  }

  package "Ranking and\nSummarization" #FFF2CC {
    [Scoring] as SC
    [Impact Detection] as ID
    [Verdict Composition] as VC
    [LLM Summarizer] as LLM
  }

  CML -down-> MS
  SML -down-> MS
  CMX -down-> MS

  SB -down-> ERN : Story
  ERN -down-> GRCA
  GRCA -down-> CRCA : top-K
  GRCA -down-> SRCA : fallback

  MS -right-> GRCA
  MS -right-> CRCA
  RTS -right-> SB
  RTS -right-> GRCA

  CRCA -down-> SC
  GRCA -down-> SC
  SRCA -down-> SC
  SC -right-> ID
  ID -right-> VC
  VC -right-> LLM
}

' === Async: Kafka buses ===
TB -down-> RTS : topology\nchanges
EB -down-> SB : events
EB -down-> CML : same events

' === Sync: direct queries ===
CAPI .[dashed]down.> RTS : full catalog\n(cold start)
TS .[dashed]down.> CML : historical metrics
TS .[dashed]down.> CMX : normal-period\nmetrics
TS .[dashed]down.> CRCA : incident-window\nmetrics
TS .[dashed]down.> SRCA : incident-window\nmetrics
RTS -down-> CML : edge list
RTS -down-> CMX : DAG structure

VC -down-> [Incident Mgmt] : RCA Verdict

@enduml
```

## Data Flow

Both buses feed a shared internal consumer. Every incoming event is delivered to **both** Learning and Inference:
- **Learning** continuously consumes event stream to update models (correlation weights, baselines, causality matrices)
- **Inference** (Story Builder, see [story-builder.md](story-builder.md)) consumes the same stream to cluster events into Stories and trigger RCA

For historical data (SCM fitting requires 2-4 weeks), Learning additionally queries Telemetry Storage directly.

## RCA Topology Storage

Algorithm-oriented in-memory projection of the Observability Catalog ([data-model.md](../observability-catalog/data-model/data-model.md)). Synced via Topology Bus consumer; cold-started via Catalog API.

### Core Idea

Two igraph instances — 1:1 projection of the [data model](../observability-catalog/data-model/data-model.md):

1. **Topology Graph** — infrastructure and service topology. Stable, changes on deployments/scaling.
2. **BT Graph** — business transaction call sequences. References Topology Graph nodes by `catalog_id`. Changes with traffic pattern discovery.

**Topology Graph size:**

| Node type | Source | Count |
|-----------|--------|-------|
| Service | Service | ~250K |
| ServerAPI | ServerAPI | ~1M |
| Application | Application | ~200 |
| View | View | ~5K |
| AppVersion | AppVersion | ~1K |
| Cluster | Cluster | ~120K |
| Process | Process | ~1M |
| Resource | Resource | ~50K |
| **Total nodes** | | **~2.4M** |

| Edge type | Source | Count |
|-----------|--------|-------|
| CALLS | ServiceDependency | ~1.5M |
| APP_CALLS | ApplicationDependency | ~1K |
| API_OF | Service → ServerAPI | ~1M |
| VIEW_OF | Application → View | ~5K |
| VERSION_OF | Application → AppVersion | ~1K |
| RUNS_ON | Service → Cluster | ~300K |
| CONTAINS | Cluster → Process | ~1M |
| HOSTED_ON | Process → Resource | ~1M |
| PROCESS_DEP | ProcessDependency | ~2.5M |
| **Total edges** | | **~7.3M** |

**BT Graph size:**

| Node type | Source | Count |
|-----------|--------|-------|
| BusinessTransaction | BusinessTransaction | ~5K |
| ServiceOperation | ServiceOperation | ~30K |
| FrontendOperation | FrontendOperation | ~5K |
| **Total nodes** | | **~40K** |

| Edge type | Source | Count |
|-----------|--------|-------|
| HAS_OP | BT → Operation | ~35K |
| PARENT_OF | Operation → Operation | ~30K |
| **Total edges** | | **~65K** |

**igraph memory:** Topology ~400MB, BT ~5MB. Total ~405MB.

### Physical Schema

```plantuml
@startuml
skinparam packageStyle rectangle
skinparam linetype ortho
top to bottom direction

skinparam package {
    BackgroundColor<<TG>> #CCE5FF
    BackgroundColor<<BT>> #FFE0CC
}

package "Topology Graph (igraph)" <<TG>> {
    object "Vertex Table" as TV {
        vertex_id : int
        catalog_id : str
        node_type : enum
        name : str
        attrs : dict
    }

    object "Edge Table" as TE {
        source : int
        target : int
        edge_type : enum
        catalog_id : str | null
        dep_type : enum | null
    }
}

package "BT Graph (igraph)" <<BT>> {
    object "Vertex Table" as BV {
        vertex_id : int
        catalog_id : str
        node_type : enum
        name : str
        ref_catalog_id : str | null
        call_index : int | null
    }

    object "Edge Table" as BE {
        source : int
        target : int
        edge_type : enum
    }
}

BV -[#gray,dashed]-> TV : ref_catalog_id\n→ catalog_id

@enduml
```

Each igraph instance has a vertex table and an edge table. Type-specific attributes stored in a dict column.

**Topology Graph — vertex table:**

| Column | Type | Description |
|--------|------|-------------|
| vertex_id | int | igraph internal index |
| catalog_id | str | PK from Catalog |
| node_type | enum | SERVICE, SERVER_API, APPLICATION, VIEW, APP_VERSION, CLUSTER, PROCESS, RESOURCE |
| name | str | Human-readable label |
| attrs | dict | Type-specific attributes (service_type, role, host, az, etc.) |

**Topology Graph — edge table:**

| Column | Type | Description |
|--------|------|-------------|
| source | int | Source vertex_id |
| target | int | Target vertex_id |
| edge_type | enum | CALLS, APP_CALLS, API_OF, VIEW_OF, VERSION_OF, RUNS_ON, CONTAINS, HOSTED_ON, PROCESS_DEP |
| catalog_id | str∣null | PK from Catalog (null for structural edges) |
| dep_type | enum∣null | HTTP / GRPC / DATABASE / PUBLISH / CONSUME (CALLS and PROCESS_DEP only) |

**BT Graph — vertex table:**

| Column | Type | Description |
|--------|------|-------------|
| vertex_id | int | igraph internal index |
| catalog_id | str | PK from Catalog |
| node_type | enum | BT, SERVICE_OP, FRONTEND_OP |
| name | str | BT name or operation id |
| ref_catalog_id | str∣null | Reference to Topology Graph node (Service or Application catalog_id). Null for BT nodes |
| call_index | int∣null | Sibling order (equal = parallel, different = sequential). Null for BT nodes |

**BT Graph — edge table:**

| Column | Type | Description |
|--------|------|-------------|
| source | int | Source vertex_id |
| target | int | Target vertex_id |
| edge_type | enum | HAS_OP, PARENT_OF |


## Learning

Runs continuously in background. Consumes the same event stream as Inference. Models swapped atomically via Model Store (versioned snapshots, pointer swap).

| Process | Input from event stream | Additional input | Output | Cadence |
|---------|------------------------|------------------|--------|---------|
| **Correlation ML** | Anomaly events with metric values on topology edges | Topology Storage (edge list) | Edge correlation weights `corr(A,B)` ∈ [-1,1] | Rolling window, every 5 min |
| **Statistical ML** | All incoming metric-bearing events | Telemetry Storage (historical metrics for initial baseline) | Z-score baselines, EWMA state, SARIMA parameters | Continuous (EWMA), daily (SARIMA) |
| **Causality Matrix** | Accumulated normal-period observations | Telemetry Storage (2-4 weeks history), Topology Storage (DAG) | Fitted DoWhy GCM SCM per subgraph | Weekly |

## Inference

Event-driven: triggered on Story creation/update. Reads pre-built models from Model Store.

| Step | Component | Processing | Output |
|------|-----------|-----------|--------|
| 1 | **[Story Builder](story-builder.md)** | Online clustering (`sim = 0.4·time + 0.3·topo + 0.2·bt + 0.1·metric`, threshold 0.5). Depth-limited BFS (max 5 hops) for sim_topo. Extract incident_subgraph from Topology Storage. BT context from AnomalyEvent.bt_id. | `Story {id, status, time_window, seed_ids, anomalies[], events[], incident_subgraph, affected_bts, scope_type}` |
| 2 | **Events Ranking & Normalization** | Normalize scores to [0,1]. Attach deploy events by temporal+entity overlap. | Normalized Story |
| 3 | **Graph RCA (PPR)** | Edge weights `w(A→B) = anomaly(B) × corr(A,B)`. PPR with ρ=0.15, 50-100 iterations. | Top-K suspects (3-5) |
| 4a | **Causal RCA (DoWhy)** | Break cycles → DAG. Convert `G_S` to `nx.DiGraph`. `gcm.attribute_anomalies()` on top-K only. | Shapley scores per suspect |
| 4b | **Statistical RCA (BARO)** | Fallback. Change point detection, rank by magnitude. | Candidate list |

**Scoping:** BT-scoped (`G_S` = BT subgraph, 5-15 nodes, higher precision) vs Service-scoped (`G_S` = DCG neighborhood, broader search).

## Ranking and Summarization

| Component | Processing | Output |
|-----------|-----------|--------|
| **Scoring** | `combined = 0.7 × causal + 0.3 × graph`, normalize to [0,1] | Ranked suspects |
| **Impact Detection** | % of degraded BTIs per suspect during anomaly window | BT impact per suspect |
| **Verdict Composition** | Root cause + critical failure + impact. Deploy events highlighted if in top-3 | `RCAVerdict` |
| **LLM Summarizer** | Optional natural language explanation | Human-readable summary |

**Fallback chain:** Graph+Causal → Graph-only → Direct Causal (single node) → Deploy health check (no anomalies).
