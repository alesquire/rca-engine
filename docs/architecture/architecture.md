<!-- TOC -->
  * [1. Architecture Diagram](#1-architecture-diagram)
  * [2. Module Descriptions](#2-module-descriptions)
  * [3. Catalog Module](#3-catalog-module)
    * [3.1 Topology Discovery](#31-topology-discovery)
    * [3.2 API Clustering](#32-api-clustering)
    * [3.3 BT Discovery](#33-bt-discovery)
    * [3.4 Entity Catalog Storage](#34-entity-catalog-storage)
  * [4. Telemetry Module](#4-telemetry-module)
    * [4.1 Telemetry Collection](#41-telemetry-collection)
    * [4.2 Telemetry Storage](#42-telemetry-storage)
    * [4.3 Key Metrics Registry](#43-key-metrics-registry)
    * [4.4 RED Metrics Computation](#44-red-metrics-computation)
    * [4.5 Baseline Learning](#45-baseline-learning)
    * [4.6 Anomaly Detection](#46-anomaly-detection)
    * [4.7 Event Detection](#47-event-detection)
  * [5. RCA Module](#5-rca-module)
    * [5.1 RCA Topology Storage](#51-rca-topology-storage)
    * [5.2 Model Store](#52-model-store)
    * [5.3 Story Builder](#53-story-builder)
    * [5.4 Learning](#54-learning)
    * [5.5 RCA Orchestrator](#55-rca-orchestrator)
    * [5.6 RCA Algorithms](#56-rca-algorithms)
    * [5.7 Ranking & Summarization](#57-ranking--summarization)
  * [6. End-to-End Processing Flow](#6-end-to-end-processing-flow)
  * [7. Tool-Block Mapping](#7-tool-block-mapping)
<!-- TOC -->

The system is decomposed into four modules with clearly separated responsibilities. Modules communicate via two dedicated Kafka buses (for RCA input) and a synchronous Catalog API. External telemetry sources feed the system from the left side.

## 1. Architecture Diagram

```plantuml
@startuml
skinparam componentStyle rectangle
skinparam packageStyle rectangle
skinparam linetype ortho
top to bottom direction

' ============================================================
' Telemetry Module
' ============================================================
package "Telemetry Module" #FFF2CC {
  [Telemetry\nCollection\n(OTel Collector)] as TC
  database "Telemetry Storage\n(Primary + Secondary)" as TS
  [Key Metrics\nRegistry] as KM
  [RED Metrics\nComputation] as RM
  [Baseline\nLearning] as BL
  [Anomaly\nDetection] as AD
  [Event\nDetection] as ED

  TC -down-> TS : primary\ntelemetry
  TS -down-> RM : primary traces
  TS -down-> ED : primary logs,\nmetrics
  RM .[#blue]up.> TS : secondary\n(RED metrics)
  ED .[#blue]up.> TS : secondary\n(events)
  KM -right-> RM
  KM -right-> BL
  TS -down-> BL
  BL -right-> AD
  TS -right-> AD
}

' ============================================================
' Catalog Module
' ============================================================
package "Catalog Module" #E8FFE8 {
  package "Discovery" as DISC {
    [Topology\nDiscovery] as TD
    [API\nClustering] as AC
    [BT\nDiscovery] as BTD
  }
  database "Entity Catalog\nStorage" as ECS

  DISC -down-> ECS
}

' ============================================================
' Kafka Buses
' ============================================================
queue "Topology Bus\n(Kafka)" as TB #FFE0CC
queue "Events Bus\n(Kafka)" as EB #FFE0CC

' ============================================================
' RCA Module
' ============================================================
package "RCA Module" #FFD2D2 {
  database "RCA Topology\nStorage" as RTS
  database "Model\nStore" as MS

  [Story\nBuilder] as SB
  [Learning\n(Correlation, Statistical,\nCausality)] as CL
  [RCA\nOrchestrator] as RO
  [RCA Algorithms\n(Graph, Causal,\nStatistical)] as RA
  [Ranking &\nSummarization] as RS

  SB -down-> RO
  CL -down-> MS
  MS -right-> RA
  RTS -right-> SB
  RTS -right-> RA
  RO -down-> RA
  RA -down-> RS
}

' ============================================================
' Incident Management Module
' ============================================================
package "Incident Management Module" #FFFACD {
  [Incident\nTracker] as IT
  [Incident\nAPI] as IAPI

  IT -down-> IAPI
}

' ============================================================
' External Flows
' ============================================================
actor "Monitored\nApplications" as Apps
actor "Operations\nUser" as User

Apps -down-> TC : traces, metrics,\nlogs, events
User -down-> IAPI : manual incidents

' ============================================================
' Telemetry → Catalog (catalog discovery reads from storage)
' ============================================================
TS .[dashed]down.> DISC : traces\n(catalog discovery)

' ============================================================
' Catalog → Key Metrics (entity types inform metric selection)
' ============================================================
ECS .[dashed]right.> KM : entity types

' ============================================================
' Catalog → Topology Bus
' ============================================================
ECS -down-> TB : entity created /\nupdated / deleted

' ============================================================
' Telemetry → Events Bus
' ============================================================
AD -down-> EB : unranked\nanomalies
ED -down-> EB : deploy / config\nchange events

' ============================================================
' Incident Mgmt → Events Bus
' ============================================================
IT -up-> EB : manual\nincidents

' ============================================================
' Buses → RCA Module
' ============================================================
TB -down-> RTS : topology\nchanges
EB -down-> SB : events
EB -down-> CL : same events

' ============================================================
' Catalog API → RCA (sync queries)
' ============================================================
ECS .[dashed]down.> RTS : full catalog\n(cold start)
ECS .[dashed]down.> RM : endpoint\ndefinitions
TS .[dashed]down.> CL : historical metrics\n(sync queries)
TS .[dashed]down.> RA : incident-window\nmetrics (sync)

' ============================================================
' RCA → Incident Mgmt
' ============================================================
RO .[dashed]down.> IT : detected\nstories

@enduml
```

**Diagram notation:**
- **Solid black lines** — primary data flow along the processing pipeline.
- **Dashed black lines** — reference data reads (sync queries, not continuous stream).
- **Dashed blue lines** — secondary telemetry write-back to Telemetry Storage.

---

## 2. Module Descriptions

| Module                         | Responsibility                                                                                                                                                                                                                                                                                                                                       | Blocks                                                                                                                                        |
|--------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------|
| **Catalog Module**             | Discovers and maintains the full entity catalog: service topology, API endpoints, BT topologies. Publishes catalog changes to Topology Bus. Logical structure: [data-model.md](../observability-catalog/data-model/data-model.md).                                                                                                                   | Topology Discovery, API Clustering, BT Discovery, Entity Catalog Storage                                                                      |
| **Telemetry Module**           | Single entry point for all telemetry (OTel). Stores Primary Telemetry (raw). Produces Secondary Telemetry: RED metrics per endpoint and BT, detected events. Maintains Key Metrics Registry per entity type. Learns baselines for dynamic-threshold Key Metrics, detects anomalies on all Key Metrics. Publishes anomalies and events to Events Bus. | Telemetry Collection, Telemetry Storage, Key Metrics Registry, RED Metrics Computation, Baseline Learning, Anomaly Detection, Event Detection |
| **RCA Module**                 | Consumes events and topology. Two parallel paths: Learning (continuous model building from events and historical metrics) and Inference (incident-triggered: cluster events into Stories, run Graph/Causal/Statistical RCA, produce scored verdicts). Detailed design: [rca-module-architecture.md](rca-module-architecture.md).                     | RCA Topology Storage, Model Store, Story Builder, Learning, RCA Orchestrator, RCA Algorithms, Ranking & Summarization                         |
| **Incident Management Module** | Tracks incidents through their lifecycle. Receives detected Stories and RCA results from RCA Module. Source of manually created incidents. Exposes incident data via API.                                                                                                                                                                            | Incident Tracker, Incident API                                                                                                                |

---

## 3. Catalog Module

### 3.1 Topology Discovery

- **Responsibility:** Build and maintain the service dependency graph from telemetry (traces, metrics) or configuration. Reads Primary Telemetry from Telemetry Storage.
- **Entity type detection:** Each discovered Service/Resource is classified by type: `microservice`, `database`, `message_queue` (topic), `cache`, `load_balancer`, `external_api`, `host`. Type is inferred from OTel resource and span attributes (e.g., `db.system`, `messaging.system`, `server.address`) and stored in Entity Catalog. Entity type determines which **Key Metrics** are assigned to the entity (see §4.3).

### 3.2 API Clustering

Detailed analysis: **[api-clustering.md](../analysis/api-clustering.md)**.

- **Responsibility:** Refine entity model from service-level to endpoint-level so low-traffic endpoint anomalies are not masked by high-traffic siblings. Extracts endpoint identity from trace spans (OTel `http.route`, OTTL regex fallback), derives endpoint-to-endpoint edges from parent→child spans, aggregates per-edge call counts and latency. Writes endpoint definitions and endpoint-level topology to Entity Catalog Storage; consumed by RED Metrics Computation (§4.4).
- **Reference models:** Dynatrace SDv2 (per-request baselining), SkyWalking STAM (endpoint topology from traces).
- **Degradation:** Without `http.route`, falls back to service-level. Endpoints <0.5 rps aggregated into an "other" bucket per service (threshold from Datadog Watchdog).

### 3.3 BT Discovery

- **Responsibility:** Build and maintain BT topologies from traces. Consumes traces with `business-transaction-id` and `business-transaction-instance-id` span attributes. Groups BTIs by `bt-id`, aggregates service paths, builds BT subgraph (services with ≥1% BTI participation). Updates BT topology on sliding 24h window. Reference model: Dynatrace Request Naming Rules + Service Flow (adapted for data-driven discovery from span attributes instead of config-driven naming rules). No existing open-source tool provides this capability (see [business transactions.md](../analysis/business-transactions.md) §7.4).

### 3.4 Entity Catalog Storage

- **Responsibility:** Central persistent store for the full entity catalog. Contains:
  - **Service topology:** dependency graph between services with metadata (from Topology Discovery). Two levels: service-level and endpoint-level (from API Clustering). Endpoint-level topology has endpoint nodes (e.g., `GW:/checkout`, `CH:/process`) and endpoint-to-endpoint edges. Service-level is the fallback when API Clustering is unavailable.
  - **Endpoint definitions:** clustered API endpoints per service with URL normalization rules. Consumed by RED Metrics Computation (Telemetry Module) for per-endpoint metric computation.
  - **BT topologies:** one subgraph per BT. Each BT topology is a subset of the service topology with BT-specific metadata: per-service participation rate (% of BTIs), per-edge call frequency within BT, BT entry point service. Supports queries: "which BTs does service X participate in?", "what is the subgraph for BT Y?"
  Publishes entity changes to Topology Bus. Provides full catalog snapshot to RCA Topology Storage on cold start.

---

## 4. Telemetry Module

### 4.1 Telemetry Collection

- **Responsibility:** Single entry point for all telemetry entering the RCA system. Captures traces, metrics, logs and events from microservices, databases, queues, load balancers, and hosts via OpenTelemetry protocol (OTLP).
- **Telemetry Identity:** Every incoming telemetry record carries an identity — a composite key that identifies the source **Service** and **Resource**. Identity is derived from OTel resource attributes (e.g., `service.name`, `service.namespace`, `deployment.environment`, `host.name`, `k8s.pod.name`). Identity links telemetry to the corresponding `ServiceDefinition` in Entity Catalog (see [data-model.md](../observability-catalog/data-model/data-model.md)).
- **Primary Telemetry:** All received telemetry is stored to Telemetry Storage as-is and treated as **Primary Telemetry** — raw, unprocessed data exactly as received from the source. Primary Telemetry feeds two downstream processing flows: **Catalog Discovery** and **Secondary Telemetry Production**.

### 4.2 Telemetry Storage

- **Responsibility:** Unified store for both **Primary** and **Secondary Telemetry**.
  - **Primary Telemetry** — raw traces, metrics, logs and events as received from Telemetry Collection. Consumed by Catalog Discovery (for entity and topology extraction) and by Secondary Telemetry producers.
  - **Secondary Telemetry** — data derived from Primary Telemetry during analysis and written back to the same storage: RED metrics per endpoint/BT, detected events (deploy, restart), baseline models. Secondary Telemetry is indistinguishable from Primary for downstream consumers (Baseline Learning, Anomaly Detection, RCA).

### 4.3 Key Metrics Registry

- **Responsibility:** Configuration-driven mapping `entity_type → [Key Metric, threshold_type, source]`. Defines which metrics the system monitors per entity type. Consumed by RED Metrics Computation (§4.4), Baseline Learning (§4.5), and Anomaly Detection (§4.6). Exact per-type lists are finalized during PoC (Phase 2).
- **Patterns:** **RED** (Rate, Error rate, Duration) for request-processing entities (microservice, endpoint, BT); **USE** (Utilization, Saturation, Errors) for resource entities (database, queue, cache, host).
- **Threshold classification:** Each Key Metric is either **static** (known bounds, anomaly = threshold crossed) or **dynamic** (seasonal, anomaly = deviation from learned baseline). Dynamic-threshold metrics auto-enroll into Baseline Learning on entity creation.
- **Examples** (indicative — final list in Phase 2):

| Entity type | Key Metric | Pattern | Threshold | Source |
|---|---|---|---|---|
| Microservice / Endpoint | request_rate | RED-R | dynamic | traces (§4.4) |
| Microservice / Endpoint | error_rate | RED-E | static (e.g. >5%) | traces (§4.4) |
| Microservice / Endpoint | p95_latency | RED-D | dynamic | traces (§4.4) |
| Business Transaction | BTI throughput | RED-R | dynamic | traces (§4.4) |
| Business Transaction | BTI end-to-end p95 | RED-D | dynamic | traces (§4.4) |
| Database | connection pool saturation | USE-S | static (e.g. >90%) | primary metrics |
| Database | query error rate | USE-E | static | primary metrics |
| Message queue / topic | consumer lag | USE-S | dynamic | primary metrics |
| Host | cpu_utilization | USE-U | static (>90%) | primary metrics |
| Host | memory_saturation | USE-S | static (>95%) | primary metrics |

### 4.4 RED Metrics Computation

- **Responsibility:** Compute RED metrics (request rate, error rate, p95/p99 latency) from trace data at two scopes:
  - **Endpoint-level RED metrics:** Uses endpoint definitions from Entity Catalog Storage (produced by API Clustering). Groups trace spans by endpoint identity, computes per-endpoint RED metrics. Reference model: Dynatrace per-request baselining.
  - **BT-level RED metrics:** BTI throughput (rate), BTI error rate, BTI end-to-end latency (p95/p99). Also per-service metrics in BT context: service call rate within BT, service error rate within BT, service latency contribution to BT duration. Reference model: Dynatrace Key Request metrics.
  Writes all output as regular time series to Telemetry Storage — making endpoint and BT metrics indistinguishable from service metrics for downstream consumers (Baseline Learning, Anomaly Detection). No separate anomaly detectors needed per scope.

### 4.5 Baseline Learning

- **Responsibility:** Learn normal behavior from historical Key Metrics to support anomaly detection on **dynamic threshold** metrics.
- **Auto-enrollment:** When Catalog Discovery registers a new entity, all its dynamic-threshold Key Metrics are automatically enrolled into Baseline Learning. No manual configuration is required — the entity type → Key Metrics mapping (§4.3) drives enrollment.

### 4.6 Anomaly Detection

- **Responsibility:** Compare live Key Metrics against thresholds or baselines to emit `AnomalyEvent`s. Two detection modes aligned with Key Metrics threshold classification (§4.3):
  - **Static threshold detection** — fires when a metric crosses its preconfigured boundary (e.g., CPU > 90%, error rate > 5%).
  - **Dynamic threshold detection** — fires when a metric deviates from the learned baseline beyond a configured sensitivity (e.g., Z-score > 3, EWMA breach). Requires a trained baseline from Baseline Learning (§4.5).
  Single module for service, endpoint, and BT metrics. Consumes all metric streams uniformly — service-level metrics, endpoint-level RED metrics, and BT RED metrics (all produced by RED Metrics Computation, §4.4). All are stored in Telemetry Storage as regular time series. When an endpoint metric is anomalous, the emitted `AnomalyEvent` has entity=endpoint (e.g., `GW:/checkout`), enabling detection of failures masked at service level. When a BT metric is anomalous, entity=BT ID, which downstream triggers BT-scoped RCA.

### 4.7 Event Detection

- **Responsibility:** Detect non-metric events from telemetry: deployment events (from CI/CD webhooks or log patterns), configuration changes, crash events, restart events. Publishes detected events to Events Bus. These events serve as change-event candidates in RCA (e.g., deploy correlated with anomaly onset).

---

## 5. RCA Module

Events entering the RCA Module from Events Bus are first normalized into a unified `NormalizedEvent` schema (transforming anomalies, deploy logs, crash events, topology changes into a common format with entity, timestamp, anomaly_score fields). Deploy events get fixed anomaly score 0.9. Normalization decouples producers from RCA logic. Implementation: custom Python/YAML transformer or OTel Collector processors.

### 5.1 RCA Topology Storage

- **Responsibility:** Local copy of the entity catalog topology within the RCA Module. Receives topology changes from Topology Bus in real-time and full catalog snapshot from Entity Catalog Storage on cold start. Provides Story Builder and RCA Algorithms with topology data without cross-module synchronous calls during incident processing.

### 5.2 Model Store

- **Responsibility:** Persist pre-learned models produced by the Learning block: correlation matrices, statistical baselines, causal mechanisms (SCM). Read by RCA Algorithms during inference.

### 5.3 Story Builder

Detailed design: **[story-builder.md](story-builder.md)**

- **Responsibility:** Clusters related anomaly and change events into **Stories** (incident containers) using streaming online clustering. Each incoming NormalizedEvent is compared against active Stories via weighted similarity: `sim(Ai, Aj) = 0.4*sim_time + 0.3*sim_topo + 0.2*sim_bt + 0.1*sim_metric`. Attaches change events by temporal + entity overlap. Extracts incident subgraph from topology. BT context (`bt_id`, `operation_id`) arrives in AnomalyEvent — Story Builder collects `affected_bts` as union of all `bt_id` values. Endpoint clustering enables separation of co-temporal failures on shared services.
- **Story output:** `Story = {id, status, time_window, seed_ids, anomalies[], events[], incident_subgraph, affected_bts, scope_type, metadata}`
- **Metrics:** 7 metric types across RED (request_rate, error_rate, p95_latency), USE (utilization, saturation, log_error_count), and availability. RED metrics are endpoint-scoped, USE/availability are entity-global. See [story-builder.md §3.2](story-builder.md) for full metric definitions and correlation matrix.
- **NFR:** <100ms processing latency per event, <1MB memory at peak (15 parallel Stories). Depth-limited BFS (max 5 hops) for topology similarity.
- **Implementation:** Custom Python + NetworkX. Scoping layer of the pipeline (Story → Graph → Causal).

### 5.4 Learning

- **Responsibility:** Continuous background process that builds and updates analytical models from incoming events (via Events Bus) and historical metrics (via Telemetry Storage). Three sub-processes:
  - **Correlation Learning:** Computes pairwise metric correlations across services within sliding windows. Produces correlation matrices used by Graph-based RCA for edge weighting.
  - **Statistical Learning:** Fits statistical models (change-point detection parameters, distribution profiles) on metric time series. Produces baselines used by Statistical RCA.
  - **Causality Learning:** Fits Structural Causal Models (SCM) from 2-4 weeks historical metric data per topology subgraph. Produces causal mechanisms used by Causal RCA during inference.
  All models are persisted in Model Store.

### 5.5 RCA Orchestrator

- **Responsibility:** Receives a **Story** from Story Builder and executes the inference pipeline (see [rca-design.md](../root-cause-analysis/rca-design.md) §Combined Pipeline). Two scoping modes:
  - **BT-scoped mode** (when Story has `bt_id`): (1) Use Story's `G_S` = BT subgraph. (2) Run Graph-based RCA on `G_S` with BT-scoped metrics in Story window `T` → get top-K suspects. (3) Convert `G_S` to DAG (break cycles by temporal order of anomalies in Story). (4) Run Causal RCA on top-K only with BT DAG + BT metric history + Story events as exogenous variables. (5) Pass results to Ranking & Summarization.
  - **Service-scoped mode** (when Story has no `bt_id`): (1) Use Story's `G_S` = neighborhood subgraph. (2) Run Graph-based RCA on `G_S` → top-K suspects. (3) Convert to DAG. (4) Run Causal RCA on top-K. (5) Pass results to Ranking & Summarization with affected BTs list from Story.

  BT-scoped mode benefits: narrower search space (5-10 services instead of 100+), BT-specific metrics improve signal-to-noise, causal model trained on BT data is more precise.

  **Fallback chain**: Causal model unavailable → Graph-only verdict (lower confidence). Single-node Story → direct causal on subgraph (skip Graph). No anomalies but change event present → deploy health check mode.
- **Implementation:** Core coordination component implementing the pipeline in both scoping modes.

### 5.6 RCA Algorithms

Three algorithm families, executed by RCA Orchestrator. All read pre-learned models from Model Store and topology from RCA Topology Storage.

**Graph-based RCA.** Personalized PageRank on DCG (service-scoped) or BT subgraph (BT-scoped). Edge weights = anomaly_score(target) × correlation(source,target) from incident window. Deploy events as special nodes with timestamp-based edge weights (high if anomaly starts 5-30min after deploy). First-class RCA method; returns top-K suspects to Causal RCA.
- BT-scoped: PPR runs on BT subgraph using BT-specific metrics. Starting node = BT entry point service. Produces more focused ranking because irrelevant services are excluded.

**Causal RCA.** SCM + Shapley attribution on DAG (cycles broken via time-unrolling or approximation). Uses pre-learned causal mechanisms from Model Store. Deploy events as exogenous time-series variables. Runs on top-K suspects only. Precision layer after graph-based filtering — returns Shapley scores ("fixing X reduces symptom by Y%").
- BT-scoped: causal model fitted on BT-specific metric history (per-service metrics within BT context over 2-4 weeks). Symptom variable = BT RED metric (e.g., Checkout error rate). BT-scoped mode is the primary use case — causal models trained on BT data are more precise than models trained on general service metrics.

**Statistical RCA.** Rank entities purely by statistical evidence in their metric deviations, without relying on topology. Baseline method and fallback when topology is incomplete or unreliable.

### 5.7 Ranking & Summarization

- **Responsibility:** Compose `RCAVerdict` from algorithm outputs and expose results. Two stages:
  - **Scoring:** Weighted ensemble: combined_score = 0.7×causal_score + 0.3×graph_score. Normalize to 0-1 range. Add confidence metric (algorithm agreement, "graph-only" vs "graph+causal"). Identify **root cause** (highest-scored entity/event), **critical failure** (earliest Story seed anomaly traceable to root cause), **impact** (affected services + BT impact %). Highlight deploy events if in top-3.
  - **Output:** Expose `RCAVerdict` per Story via API. Each verdict contains three components (following Watchdog pattern, see [rca-design.md](../root-cause-analysis/rca-design.md) §RCA output structure per Story):
    - **Root cause**: state change that initiated the causal chain (deploy, traffic spike, infra failure) with evidence (Shapley value, timestamp correlation)
    - **Critical failure**: first observable symptom (earliest anomaly traceable to root cause) with metric and timestamp
    - **Impact**: affected services, affected BTs (% of BTIs degraded), user impact if available
    BT-scoped output additionally includes: which BT is affected, BT RED metric anomaly details, ranked root causes within BT topology.
- **BT impact scoring:** For each root cause candidate, compute: "X% of BTIs of BT Y passed through this service during the anomaly window and experienced degradation." This is the primary business-impact metric.

---

## 6. End-to-End Processing Flow

```plantuml
@startuml
title End-to-End RCA Processing Flow

start

partition "Primary Telemetry Ingestion" {
  :OTel Collection;
  note right
    OTel Collector receives **all** telemetry
    (traces, metrics, logs, events).
    Stores to Telemetry Storage as
    **Primary Telemetry** (raw, unprocessed).
    Each record carries **Telemetry Identity**
    (service + resource attributes).
  end note
}

fork
  partition "Catalog Discovery (reads Primary Telemetry)" {
    :Topology Discovery;
    note right
      Builds service dependency graph from traces.
      Detects **entity type** per service/resource
      (microservice, database, topic, etc.)
      -> Entity Catalog Storage.
    end note

    :Entity Preprocessing;
    note right
      API Clustering: endpoint-level topology.
      BT Discovery: BT subgraphs from
      traces with bt-id / bti-id attributes.
      -> Entity Catalog Storage.
    end note
  }
fork again
  partition "Secondary Telemetry Production (reads Primary, writes back)" {
    :Key Metrics Assignment;
    note right
      Entity type (from Catalog) determines
      **Key Metrics** set (RED / USE patterns).
      Each Key Metric classified as
      **static** or **dynamic** threshold.
    end note

    :RED Metrics Computation;
    note right
      Computes per-endpoint and BT RED metrics
      from primary traces. Written to Telemetry
      Storage as **Secondary Telemetry**.
    end note

    :Event Detection;
    note right
      Detects deploy, restart, config change
      events from primary logs/metrics.
      Written as **Secondary Telemetry**.
    end note

    :Baseline Learning;
    note right
      Learns baselines for **dynamic threshold**
      Key Metrics. Auto-enrolls new entities.
    end note
  }
end fork

fork
  partition "Learning (continuous)" {
    :Correlation & Causality Learning;
    note right
      Receives events from Event Bus.
      Builds statistical / correlation models
      and causality matrices from historical
      metrics and event patterns.
      Stores models in Model Store.
    end note
  }
fork again
  partition "Inference (incident-triggered)" {
    :Anomaly Detection;
    note right
      Live metrics vs. baselines.
      Emits AnomalyEvent:
      entity = service | endpoint | BT ID.
      Single module for all metric levels.
    end note

    :Event Normalization;
    note right
      AnomalyEvents + DomainEvents
      (deploy, crash, config change)
      -> unified NormalizedEvent schema.
    end note

    :Story Builder;
    note right
      Clusters NormalizedEvents by
      time x topology x BT x metric similarity.
      Attaches change events by temporal + entity overlap.
      Extracts incident subgraph G_S from topology.
      Output: Story{T, seeds, anomalies,
      events, G_S, affected_BTs}.
    end note

    :Graph-based RCA;
    note right
      PPR on Story subgraph G_S
      (service neighborhood or BT subgraph).
      Edge weights from anomaly scores
      and metric correlations.
      Output: top-K suspect services.
    end note

    :Causal RCA;
    note right
      Uses pre-learned causal models from
      Model Store.
      SCM on DAG derived from G_S.
      Shapley attribution: "fixing service X
      reduces symptom metric by Y%."
      Runs on top-K suspects only.
    end note

    :Ranking & Summarization;
    note right
      combined_score = 0.7 x causal + 0.3 x graph.
      Identify root_cause, critical_failure, impact.
      Add confidence and BT impact %.
      Output RCAVerdict per Story:
      - Root cause (state change + Shapley evidence)
      - Critical failure (earliest symptom + timestamp)
      - Impact (affected services + BT impact %)
    end note
  }
end fork

stop

@enduml
```

**Key event types:**

- `AnomalyEvent` – emitted by Anomaly Detection, identifies abnormal metric, entity, and time window. Entity can be a service, an endpoint (endpoint-level anomaly on endpoint RED metrics from API Clustering), or a BT ID (BT-level anomaly on BT RED metrics). Same detector, different metric streams. Endpoint-level anomalies enable detection of failures masked at service level (see [api-clustering.md](../analysis/api-clustering.md)).
- `DomainEvent` – deployment, configuration, crash, maintenance, and topology change events. Deploy events include timestamp and affected service.
- `NormalizedEvent` – unified representation of anomaly and domain events on the event bus.
- `Story` – incident container produced by Story Builder. Groups related anomaly and change events into a coherent incident using similarity-based clustering (see [rca-design.md](../root-cause-analysis/rca-design.md) for the Story Construction algorithm). Contains: time window `T = [t_start, t_end]`, seed anomalies, all clustered anomalies, attached change events, topology subgraph `G_S`, and `affected_BTs` list. When seed is a BT anomaly, `G_S` = BT subgraph from Entity Catalog Storage.
- `RCARequest` / `RCAResult` – standardized input/output contract between orchestrator and algorithms. RCARequest includes Story context (subgraph, time window, events) and optional `bt_id` field for BT-scoped mode.
- `RCAVerdict` – three-component output per Story: **root cause** (state change that initiated causal chain), **critical failure** (first observable symptom), **impact** (downstream consequences, including BT impact %).

**Learning path (continuous):** Events from the Event Bus feed the Learning subsystem, which builds statistical/correlation models and causality matrices from historical metrics. Models are stored in Model Store and consumed by RCA algorithms during inference.

**Inference path (incident-triggered):**
1. Story Builder clusters anomaly + change events into a Story (incident container with time window, subgraph `G_S`, attached events). Story provides the scope for all downstream analysis.
2. Graph-based RCA receives Story's subgraph `G_S` + Story's metrics in window `T` + Story's events → returns top-K suspects.
3. Causal RCA receives DAG (derived from `G_S`) + top-K suspects + pre-learned models + events as exogenous variables → returns Shapley-scored candidates.
4. Ranking & Summarization merges results into `RCAVerdict` {root_cause, critical_failure, impact} with weighted ensemble (0.7×causal + 0.3×graph) + BT impact assessment.

---

## 7. Tool-Block Mapping

| Block                   | Module        | Main Role                                   | Suggested Open Source Components                                                                           |
|-------------------------|---------------|---------------------------------------------|------------------------------------------------------------------------------------------------------------|
| Telemetry Collection    | Telemetry     | Single entry point, all OTel telemetry      | OpenTelemetry SDKs + Collector; Coroot or SkyWalking agents                                                |
| Telemetry Storage       | Telemetry     | Store Primary + Secondary telemetry         | VictoriaMetrics or Prometheus; Jaeger or SkyWalking backend for traces                                     |
| Key Metrics Registry    | Telemetry     | Entity-type → Key Metrics mapping           | Configuration-driven registry (YAML/DB). Defines RED/USE metrics per entity type, threshold classification |
| RED Metrics Computation | Telemetry     | Endpoint + BT RED metrics from traces       | Custom Python aggregation using endpoint definitions from Catalog and BT grouping by `bt-id`               |
| Baseline Learning       | Telemetry     | Learn baselines for dynamic Key Metrics     | Statsmodels (SARIMA, Holt-Winters); DoWhy GCM mechanisms (optional)                                        |
| Anomaly Detection       | Telemetry     | Static + dynamic threshold detection        | Custom Z-score/EWMA in Python; BARO change-point; Holt-Winters                                             |
| Event Detection         | Telemetry     | Detect deploys, config changes              | Custom Python service; OTel Collector processors                                                           |
| Topology Discovery      | Catalog       | Build service graph                         | [OpenTelemetry Service Graph Connector](https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/main/connector/servicegraphconnector); Coroot; SkyWalking STAM |
| API Clustering          | Catalog       | Discover endpoints, build endpoint topology | Custom Python (OTel http.route + regex URL normalization + NetworkX). Ref: SkyWalking STAM, Dynatrace SDv2 |
| BT Discovery            | Catalog       | Build BT topologies from traces             | Custom Python service. Ref: Dynatrace Request Naming                                                       |
| Entity Catalog Storage  | Catalog       | Persist entities, topologies, endpoints     | [ArangoDB](https://docs.arangodb.com/stable/graphs/) as an external graph store option; NetworkX DiGraph + SQLite/PostgreSQL; Neo4j for production scale |
| RCA Topology Storage    | RCA           | Local topology copy for RCA                 | NetworkX DiGraph + SQLite/PostgreSQL; Neo4j for production scale                                           |
| Model Store             | RCA           | Persist learned models                      | File-based (pickle/joblib) + SQLite metadata; MLflow Model Registry at scale                               |
| Story Builder           | RCA           | Cluster events into Stories                 | Custom Python + NetworkX; MicroHECL/MicroRCA subgraph logic                                                |
| Learning                | RCA           | Build correlation/statistical/causal models | DoWhy GCM; Statsmodels; custom Python pandas/numpy                                                         |
| RCA Orchestrator        | RCA           | Coordinate inference pipeline               | Custom Python orchestrator; RCAEval orchestration design as reference                                      |
| RCA Algorithms          | RCA           | Graph + Causal + Statistical RCA            | MicroRCA PPR; DoWhy GCM; BARO; NetworkX; PyRCA                                                             |
| Ranking & Summarization | RCA           | Compose RCAVerdict + output                 | Custom ensemble in Python; RCAEval metrics as guidance; optional observability UI integration              |
| Incident Tracker        | Incident Mgmt | Track incident lifecycle                    | Custom Python service                                                                                      |
| Incident API            | Incident Mgmt | Expose incident data                        | REST API (Flask/FastAPI)                                                                                   |
