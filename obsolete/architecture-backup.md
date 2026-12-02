<!-- TOC -->
  * [Module-Level Architecture](#module-level-architecture)
    * [Module Architecture Diagram](#module-architecture-diagram)
    * [Module Roles](#module-roles)
  * [RCA Module Architecture](#rca-module-architecture)
  * [Proposed Event‑Driven RCA PoC Architecture](#proposed-eventdriven-rca-poc-architecture)
    * [1 Event‑Centric Architecture Diagram](#1-eventcentric-architecture-diagram)
    * [2 Data Flow Sequence](#2-data-flow-sequence)
    * [3 Proposed Blocks and Open Source Mapping](#3-proposed-blocks-and-open-source-mapping)
      * [3.1 Telemetry Collection (Existing Platform)](#31-telemetry-collection-existing-platform)
      * [3.2 Telemetry Storage (Existing Platform)](#32-telemetry-storage-existing-platform)
      * [3.3 Topology Discovery (Existing / Optional)](#33-topology-discovery-existing--optional)
      * [3.3a BT Discovery (New)](#33a-bt-discovery-new)
      * [3.3b Endpoint Clustering (New — Entity Preprocessing layer)](#33b-endpoint-clustering-new--entity-preprocessing-layer)
      * [3.4 Topology Storage (Core for RCA)](#34-topology-storage-core-for-rca)
      * [3.4a BT Topology Storage (New)](#34a-bt-topology-storage-new)
      * [3.5 Baseline Learning](#35-baseline-learning)
      * [3.6 Anomaly Detection](#36-anomaly-detection)
      * [3.6a BT Metric Computation (New)](#36a-bt-metric-computation-new)
      * [3.7 Event Normalization](#37-event-normalization)
      * [3.8 RCA Event Bus](#38-rca-event-bus)
      * [3.9 Story Builder (formerly Incident / Problem Correlator)](#39-story-builder-formerly-incident--problem-correlator)
      * [3.10 RCA Orchestrator](#310-rca-orchestrator)
      * [3.11 Graph‑based RCA](#311-graphbased-rca)
      * [3.12 Causal RCA](#312-causal-rca)
      * [3.13 Statistical / Graph‑Free RCA](#313-statistical--graphfree-rca)
      * [3.14 Scoring & Ranking](#314-scoring--ranking)
      * [3.15 Output / Reporting](#315-output--reporting)
  * [4. Summary of Tool–Block Mapping (Proposed Architecture)](#4-summary-of-toolblock-mapping-proposed-architecture)
<!-- TOC -->
## Module-Level Architecture

The system is decomposed into four modules with clearly separated responsibilities. Modules communicate via two dedicated Kafka buses (for RCA input) and a synchronous Catalog API. External telemetry sources feed the system from the left side.

### Module Architecture Diagram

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
  [Telemetry\nStorage] as TS
  [Baseline\nLearning] as BL
  [Anomaly\nDetection] as AD
  [Event\nDetection] as ED

  TC -down-> TS
  TC -down-> ED
  ED -down-> TS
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
  [Entity Catalog\nStorage] as ECS
  [Catalog\nAPI] as CAPI

  DISC -down-> ECS
  ECS -down-> CAPI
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
' External Flows
' ============================================================
actor "Monitored\nApplications" as Apps
actor "Operations\nUser" as User

Apps -down-> TC : metrics, logs,\nevents
Apps -down-> DISC : traces / spans
User -down-> IAPI : manual incidents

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
IT -down-> EB : manual\nincidents

' ============================================================
' Buses → RCA Module
' ============================================================
TB -down-> RTS : topology\nchanges
EB -down-> SB : events
EB -down-> CL : same events

' ============================================================
' Catalog API → RCA (sync queries)
' ============================================================
CAPI .[dashed]down.> RTS : full catalog\n(cold start)
TS .[dashed]down.> CL : historical metrics\n(sync queries)
TS .[dashed]down.> RA : incident-window\nmetrics (sync)

' ============================================================
' RCA → Incident Mgmt
' ============================================================
RO .[dashed]up.> IT : detected\nstories

@enduml
```

### Module Roles

| Module | Responsibility | Key Internal Blocks | Key Sub-components |
|--------|---------------|--------------------|--------------------|
| **Incident Management Module** | Tracks incidents as objects throughout their lifecycle. Stores incident history. Provides alert detection with agreements. Receives RCA results. Source of manually created incidents. | Systems Catalog, Business Services Catalog, Alert detection, Incident Management | Agreements (within Alert detection) |
| **Catalog Module** | Maintains the full entity catalog and performs all discovery. Receives external sources and raw telemetry, dispatches them through rules to discovery processes. Stores discovered entities and their relationships. Provides quality control for catalog data. Logical structure is defined in [data-model.md](../docs/observability-catalog/data-model/data-model.md). | External sources, Dispatcher, Discovery, Catalog, Quality Control, api segmentation | Rules (in Dispatcher); Service Discovery, RUM discovery, Transaction Discovery, API clustering (in Discovery); Services & Apps, Resources, Transactions (in Catalog) |
| **Telemetry Module** | Captures, stores and processes raw telemetry. Performs runtime detection (RED metrics, log-to-metric conversion, event detection). Performs statistical anomaly detection with baselines. Supports pre-configured alert detection rules. | Raw Telemetry, Runtime Detection, Statistical Detection, Alert detection (Pre-configured), Telemetry (storage) | RED Metrics, Logs 2 Metrics, Event Detection (in Runtime Detection); Anomaly, Baselines (in Statistical Detection); Logs, Metrics, Events, Traces (in Telemetry storage) |
| **RCA Module** | Core analytical module. Two phases: Learning (builds statistical/correlation models and causality matrices) and Inference (clusterizes events, ranks them, runs Graph/Causal/Statistical RCA). Produces impact detection and LLM-assisted summarization. Reads dependency graph and telemetry. | Dependency Graph, Events (input), Learning, Inference, Ranking and Summarization | Statistical ML, Correlation ML, Causality Matrix (in Learning); Events clusterization, Events ranking & normalization, Graph RCA, Causal RCA, Statistical RCA (in Inference); Impact detection, LLM summarizer (in Ranking and Summarization) |

---

## RCA Module Architecture

Detailed RCA Module architecture is in a dedicated document: [rca-module-architecture.md](../docs/architecture/rca-module-architecture.md).

---

## Proposed Event‑Driven RCA PoC Architecture

This section defines a target architecture tailored to the PoC requirements and explicitly models events from telemetry to RCA results. It is designed to:

- Integrate with an existing observability platform (OpenTelemetry + VictoriaMetrics + existing anomaly detection).
- Provide a clear event contract between anomaly detection, incident correlation and RCA algorithms.
- Allow plugging in multiple open source RCA engines behind a common interface.

### 1 Event‑Centric Architecture Diagram

```plantuml
@startuml
skinparam componentStyle rectangle
top to bottom direction

' ============================================================
' Layer 1: Existing Observability Platform (data sources)
' ============================================================
package "1. Existing Observability Platform" {
  [Telemetry Collection] as TC
  [Telemetry Storage] as TS
  [Topology Discovery] as TD
  [Topology Storage] as TStore

  TC -down-> TS : metrics, traces, logs, events
  TC -down-> TD : spans (caller -> callee)
  TD -down-> TStore : service topology updates
}

' ============================================================
' Layer 2: Entity Preprocessing (derives endpoint and BT artifacts from telemetry)
' ============================================================
package "2. Entity Preprocessing" #LightBlue {
  [Endpoint Clustering] as EC
  [BT Discovery] as BTD
  [BT Topology Storage] as BTStore
  [BT Metric Computation] as BTM

  BTD -down-> BTStore : BT topologies (subgraphs)
  BTM -down-> TS : BT RED metrics\n(as regular time series)
  EC -down-> TStore : endpoint-level topology
  EC -down-> TS : endpoint-level metrics
}

TS -down-> EC : traces (http.route\n+ span parent-child)
TStore -down-> EC : service topology
TS -down-> BTD : traces with bt-id, bti-id
TStore -down-> BTD : general service topology
TS -down-> BTM : traces + metrics per BT
BTStore -down-> BTM : BT topology context

' ============================================================
' Layer 3: Detection & Correlation (anomalies -> incidents)
' ============================================================
package "3. Detection & Correlation" #LightYellow {
  [Baseline Learning] as BL
  [Anomaly Detection] as AD
  [Event Normalization] as EN
  [RCA Event Bus] as BUS
  [Story Builder] as PC

  BL -down-> AD : baselines
  AD -down-> EN : AnomalyEvent\n(entity = service, endpoint, or BT)
  EN -down-> BUS : NormalizedEvent
  BUS -down-> PC
}

TS -down-> BL : historical metrics (service + BT)
TS -down-> AD : live metrics (service + BT)
TC -down-> EN : DomainEvent (deploy, crash, config)
TStore -down-> EN : TopologyEvent
TStore -down-> PC : dependency graph
BTStore -down-> PC : BT topologies

' ============================================================
' Layer 4: RCA Algorithms (root cause analysis)
' ============================================================
package "4. RCA Algorithms" #LightCoral {
  [RCA Orchestrator] as RO
  [Graph-based RCA] as RCA_GRAPH
  [Causal RCA] as RCA_CAUSAL
  [Statistical RCA] as RCA_STAT

  RO -down-> RCA_GRAPH : RCARequest
  RCA_GRAPH -up-> RO : top-K suspects
  RO -down-> RCA_CAUSAL : top-K + DAG/BT_DAG
  RCA_CAUSAL -up-> RO : Shapley scores
  RO -down-> RCA_STAT : fallback request
  RCA_STAT -up-> RO : candidate list
}

PC -down-> RO : Story\n(T, seeds, anoms, events, G_S, affected_BTs)
TStore -[dashed]down-> RO : DCG / DAG
BTStore -[dashed]down-> RO : BT subgraph
TS -[dashed]down-> RO : metrics (incident window + historical)
BUS -[dashed]down-> RO : deploy events

' ============================================================
' Layer 5: Output (results)
' ============================================================
package "5. Output" #LightGreen {
  [Scoring & Ranking] as SR
  [Output / Reporting] as OUT

  SR -down-> OUT : ranked root causes\n+ causal paths\n+ BT impact %
}

RO -down-> SR : algorithm results + BT impact

@enduml
```

**Diagram notation:**
- **Solid lines** — primary data flow along the processing pipeline (each layer produces output consumed by the next layer).
- **Dashed lines** — reference data reads. RCA Algorithms layer reads topology, metrics, and events from earlier layers on demand (not a continuous stream). These are side inputs, not part of the sequential pipeline.

### 2 Data Flow Sequence

The sequence diagram below shows the end-to-end processing flow for two scenarios: continuous background processing (BT discovery, metric computation) and incident-triggered RCA (both BT-scoped and service-scoped).

```plantuml
@startuml
title Data Flow Sequence

skinparam sequenceMessageAlign center
skinparam maxMessageSize 200

participant "Telemetry\nCollection" as TC
participant "Telemetry\nStorage" as TS
participant "Topology\nDiscovery" as TD
participant "Endpoint\nClustering" as EC
participant "Topology\nStorage" as TStore
participant "BT\nDiscovery" as BTD
participant "BT Topology\nStorage" as BTStore
participant "BT Metric\nComputation" as BTM
participant "Baseline\nLearning" as BL
participant "Anomaly\nDetection" as AD
participant "Event\nNormalization" as EN
participant "Event\nBus" as BUS
participant "Story\nBuilder" as PC
participant "RCA\nOrchestrator" as RO
participant "Graph\nRCA" as GR
participant "Causal\nRCA" as CR
participant "Scoring &\nRanking" as SR
participant "Output" as OUT

== Continuous: Telemetry Ingestion ==

TC -> TS : traces, metrics, logs
TC -> TD : spans
TD -> TStore : service dependency graph

== Continuous: Endpoint Clustering (Entity Preprocessing) ==

TS -> EC : traces (http.route + span parent-child)
TStore -> EC : service topology
note over EC
  Extract endpoint identity from span operation names.
  URL normalization: UUID/{uuid}, numeric/{num}.
  Build endpoint-to-endpoint topology from parent→child spans.
  Compute per-endpoint RED metrics (rate, errors, duration).
  Graceful degradation: fall back to service-level when http.route unavailable.
end note
EC -> TStore : endpoint-level topology\n(endpoint nodes + endpoint-to-endpoint edges)
EC -> TS : endpoint-level RED metrics\n(as regular time series)

== Continuous: BT Processing ==

TS -> BTD : traces with bt-id, bti-id
TStore -> BTD : general topology
BTD -> BTStore : BT topologies (subgraphs)
TS -> BTM : traces + metrics per BT
BTStore -> BTM : BT topology context
BTM -> TS : BT RED metrics\n(as regular time series)

== Continuous: Baseline & Anomaly Detection ==

TS -> BL : historical metrics (service + BT)
BL -> AD : baselines (service + BT)
TS -> AD : live metrics (service + BT)

== Trigger: Anomaly Detected ==

AD -> EN : AnomalyEvent\n(entity=service/endpoint/BT, metric, window)
TC -> EN : DomainEvent\n(deploy, crash, config)
EN -> BUS : NormalizedEvent

== Story Construction ==

BUS -> PC : anomaly + domain events (stream)
TStore -> PC : dependency graph
BTStore -> PC : BT topologies
note over PC
  Story Builder clusters anomalies by
  similarity (time × topology × tags × metric type).
  Attaches change events by temporal+entity overlap.
  Extracts subgraph G_S from topology.
  Queries BTStore for affected BTs.
end note
PC -> PC : create/update Story\n(T, seeds, anoms, events, G_S, affected_BTs)

== RCA: BT-Scoped (entity=BT or BT in affected list) ==

PC -> RO : Story S₁ (bt_id = "Checkout",\nG_S = BT subgraph, anoms, events)
TS --> RO : BT-scoped metrics in Story window T

RO -> GR : RCARequest\n(Story.G_S + BT metrics + Story.events)
note over GR : PPR on Checkout subgraph\n(5 services, BT-scoped correlations)\nDeploy_DB as special node
GR -> RO : top-K suspects within BT

RO -> CR : top-K + BT DAG + BT metric history
note over CR : SCM fitted on Checkout metric history.\nShapley: "fixing Order-DB reduces\nCheckout error rate by 6.5pp"
CR -> RO : Shapley scores

RO -> SR : RCA Verdict {root_cause, critical_failure, impact}
SR -> OUT : ranked root causes\n+ causal paths\n+ "85% of Checkout BTIs affected"

== RCA: Service-Scoped (no BT context) ==

PC -> RO : Story S₂ (no bt_id,\nG_S = neighborhood subgraph,\naffected_BTs = ["Checkout", "Returns"])
TS --> RO : service-level metrics in Story window T

RO -> GR : RCARequest (Story.G_S)
GR -> RO : top-K suspects

RO -> CR : top-K + DAG + historical data
CR -> RO : Shapley scores

RO -> SR : RCA Verdict + affected BTs list
SR -> OUT : ranked root causes\n+ BT impact per affected BT

@enduml
```

**Key event types:**

- `AnomalyEvent` – emitted by Anomaly Detection (single module), identifies abnormal metric, entity, and time window. Entity can be a service (service-level anomaly), an endpoint (endpoint-level anomaly on endpoint RED metrics from Endpoint Clustering), or a BT ID (BT-level anomaly on BT RED metrics). Same detector, different metric streams. Endpoint-level anomalies enable detection of failures masked at service level (see [api clustering.md](../docs/analysis/api-clustering.md)).
- `DomainEvent` – deployment, configuration, crash, maintenance, and topology change events. Deploy events include timestamp and affected service.
- `NormalizedEvent` – unified representation of anomaly and domain events on the event bus.
- `Story` – incident container produced by Story Builder. Groups related anomaly and change events into a coherent incident using similarity-based clustering (see [rca-design.md](../docs/root-cause-analysis/rca-design.md#story-construction-algorithm-detail) for the Story Construction algorithm). Contains: time window `T = [t_start, t_end]`, seed anomalies, all clustered anomalies, attached change events, topology subgraph `G_S`, and `affected_BTs` list. When seed is a BT anomaly, `G_S` = BT subgraph from BT Topology Storage. Replaces the previous `Incident` concept with a formally defined structure.
- `RCARequest` / `RCAResult` – standardized input/output contract between orchestrator and algorithms. RCARequest includes Story context (subgraph, time window, events) and optional `bt_id` field for BT-scoped mode.
- `RCAVerdict` – three-component output per Story: **root cause** (state change that initiated causal chain), **critical failure** (first observable symptom), **impact** (downstream consequences including BT impact %).

**Three-layer pipeline (diagram flow)**:
1. Story Builder clusters anomaly + change events into a Story (incident container with time window, subgraph `G_S`, attached events). Story provides the scope for all downstream analysis.
2. Graph-based RCA receives Story's subgraph `G_S` (DCG or BT subgraph) + Story's metrics in window `T` + Story's events → returns top-K suspects
3. Causal RCA receives DAG (derived from `G_S`) + top-K suspects + historical data + events as exogenous variables → returns Shapley-scored candidates
4. Scoring & Ranking merges results into `RCAVerdict` {root_cause, critical_failure, impact} with weighted ensemble (0.7×causal + 0.3×graph) + BT impact assessment

**BT-scoped vs service-scoped RCA**:
- When triggered by `AnomalyEvent` with entity=BT: RCA Orchestrator extracts BT subgraph from BT Topology Storage and runs algorithms on this subgraph. This narrows the search space and produces BT-specific results.
- When triggered by `AnomalyEvent` with entity=service: RCA runs on full topology. Incident Correlator annotates which BTs are affected. Output includes BT impact percentages.

### 3 Proposed Blocks and Open Source Mapping

Below every block in the proposed architecture is described along with candidate open source tools or libraries that can implement it.

#### 3.1 Telemetry Collection (Existing Platform)

- **Responsibility:** Capture traces, metrics and logs from microservices, databases, queues, load balancers, and hosts.
- **PoC role:** Reused from existing observability system; not the primary target of new development.
- **Open source options:**
  - OpenTelemetry SDKs and Collector (for OTLP export from services).
  - Coroot or Apache SkyWalking agents as alternative collectors in a pure open source stack.

#### 3.2 Telemetry Storage (Existing Platform)

- **Responsibility:** Store metric time series, traces and events needed by baselines, anomaly detection and RCA.
- **PoC role:** VictoriaMetrics (already in place) or Prometheus for metrics; optional Jaeger/Tempo for traces.
- **Open source options:**
  - VictoriaMetrics or Prometheus for metrics.
  - Jaeger or Apache SkyWalking backend for traces.

#### 3.3 Topology Discovery (Existing / Optional)

- **Responsibility:** Build and maintain the service dependency graph from telemetry (traces, metrics) or configuration.
- **PoC role:** Can be derived from Storedog topology definition or traces; full auto‑discovery not mandatory in PoC.
- **Open source options:**
  - OpenTelemetry servicegraph processor (from traces).
  - Coroot or SkyWalking's STAM module for more advanced setups.

#### 3.3a BT Discovery (New)

- **Responsibility:** Build and maintain BT topologies from traces. Consumes traces with `business-transaction-id` and `business-transaction-instance-id` span attributes. Groups BTIs by `bt-id`, aggregates service paths, builds BT subgraph (services with ≥1% BTI participation). Updates BT topology on sliding 24h window.
- **PoC role:** Core new component. Produces BT topologies that feed into BT-scoped RCA. Reference model: Dynatrace Request Naming Rules + Service Flow (adapted for data-driven discovery from span attributes instead of config-driven naming rules).
- **Open source options:**
  - Custom Python service using OpenTelemetry trace data + NetworkX for subgraph construction.
  - No existing open-source tool provides this capability (see [business-transactions.md](../docs/analysis/business-transactions.md) §7.4).

#### 3.3b Endpoint Clustering (New — Entity Preprocessing layer)

- **Responsibility:** Refine entity model from service-level to endpoint-level. Part of the **Entity Preprocessing** layer (Layer 2) alongside BT Discovery. Consumes traces from Telemetry Storage and service topology from Topology Storage. Extracts endpoint identity from trace spans (OTel `http.route` attribute or operation name), applies URL normalization (UUIDs → `{uuid}`, numeric IDs → `{num}`, via regex-based rules), builds endpoint-to-endpoint topology from parent→child span relationships, and computes per-endpoint RED metrics (rate, errors, p95/p99 duration). Writes endpoint-level topology to Topology Storage and endpoint-level metrics to Telemetry Storage as regular time series — making endpoint metrics indistinguishable from service metrics for downstream consumers (Baseline Learning, Anomaly Detection, RCA). Reference models: Dynatrace per-request baselining + SDv2 endpoint detection ([source](https://docs.dynatrace.com/docs/observe/application-observability/services/service-detection/service-detection-v2/endpoint-detection-v2)), SkyWalking STAM endpoint topology ([source](https://skywalking.apache.org/blog/2020-08-03-skywalking8-1-release/)).
- **Graceful degradation:** When `http.route` is unavailable (e.g., eBPF-captured spans without framework instrumentation), the system falls back to service-level entities. Endpoint clustering is an enhancement — the pipeline works at service-level without it.
- **Minimum traffic threshold:** Endpoints below ~0.5 rps are aggregated into an "other" group per service to avoid noisy anomaly detection on sparse data.
- **PoC role:** Preprocessing step that enables detection of failures masked at service level (see [api clustering.md](../docs/analysis/api-clustering.md) for the masking problem). Since PoC uses synthetic traces with controlled operation names, endpoint identity is deterministic.
- **Open source options:**
  - SkyWalking's STAM module as conceptual reference for endpoint topology derivation from traces.
  - Custom Python service using OTel trace data + regex URL normalization + NetworkX for endpoint-level graph construction.
  - OTel Collector OTTL transform processor for URL normalization at collection time.

#### 3.4 Topology Storage (Core for RCA)

- **Responsibility:** Persist the dependency graph between entities with metadata. Stores two levels of topology: **service-level** (from Topology Discovery) and **endpoint-level** (from Endpoint Clustering). Endpoint-level topology has endpoint nodes (e.g., `GW:/checkout`, `CH:/process`) and endpoint-to-endpoint edges derived from trace spans. Both levels coexist — service-level is the fallback when endpoint clustering is unavailable.
- **PoC role:** Central input to all graph‑based and causal RCA algorithms. Endpoint-level topology enables more precise RCA when available.
- **Open source options:**
  - NetworkX DiGraph (in‑memory) with SQLite/PostgreSQL backing, as used by DoWhy GCM and MicroRCA. Endpoint-level and service-level graphs stored as separate DiGraph instances.
  - Graph DBs (Neo4j) could be used in the future, but are not necessary for the PoC.

#### 3.4a BT Topology Storage (New)

- **Responsibility:** Persist BT topologies — one subgraph per BT. Each BT topology is a subset of the general service topology with BT-specific metadata: per-service participation rate (% of BTIs), per-edge call frequency within BT, BT entry point service. Supports queries: "which BTs does service X participate in?", "what is the subgraph for BT Y?"
- **PoC role:** Enables BT-scoped RCA and BT impact analysis.
- **Open source options:**
  - NetworkX subgraphs stored alongside general topology in the same backing store (SQLite/PostgreSQL).
  - No existing open-source tool provides persistent BT topology storage.

#### 3.5 Baseline Learning

- **Responsibility:** Learn normal behavior from historical metrics to support advanced anomaly detection.
- **PoC role:** Optional enhancement over existing Holt‑Winters anomaly detection; can be limited to a small set of key metrics.
- **Open source options:**
  - Statsmodels for SARIMA and Holt‑Winters models.
  - DoWhy GCM’s mechanism fitting if we choose to fit causal mechanisms as part of baseline.

#### 3.6 Anomaly Detection

- **Responsibility:** Compare live metrics against baselines or statistical expectations to emit `AnomalyEvent`s. Consumes **all metric streams uniformly** — service-level metrics, endpoint-level RED metrics (produced by Endpoint Clustering), and BT RED metrics (produced by BT Metric Computation). All are stored in Telemetry Storage as regular time series. When an endpoint metric is anomalous, the emitted `AnomalyEvent` has entity=endpoint (e.g., `GW:/checkout`), enabling detection of failures masked at service level. When a BT metric is anomalous, entity=BT ID, which downstream triggers BT-scoped RCA.
- **PoC role:** Single anomaly detection module for service, endpoint, and BT metrics. Either reuse existing implementation (Holt‑Winters) or add simple Z‑score/EWMA detectors for key metrics.
- **Open source options:**
  - Custom Python implementation using pandas/numpy for Z‑score and EWMA.
  - BARO's change‑point detection as an alternative anomaly detector.
  - Coroot's SLO burn‑rate style logic as a conceptual reference.

#### 3.6a BT Metric Computation (New)

- **Responsibility:** Compute BT-level RED metrics from trace data: BTI throughput (rate), BTI error rate, BTI end-to-end latency (p95/p99). Also compute per-service metrics in BT context: service call rate within BT, service error rate within BT, service latency contribution to BT duration. **Writes output as regular time series to Telemetry Storage** — making BT metrics indistinguishable from service metrics for downstream consumers (Baseline Learning, Anomaly Detection). Reference model: Dynatrace Key Request metrics.
- **PoC role:** Produces BT metric time series. The shared Anomaly Detection module then monitors these alongside service metrics — no separate BT anomaly detector needed.
- **Open source options:**
  - Custom Python aggregation over trace spans grouped by `bt-id`. Output as time series to Telemetry Storage.
  - No existing open-source tool computes cross-service BT-level metrics.

#### 3.7 Event Normalization

- **Responsibility:** Transform diverse raw events (anomalies, deploy logs, crash events, topology changes) into a unified `NormalizedEvent` schema. Deploy events: capture from CI/CD webhooks, extract timestamp + affected service, assign fixed anomaly score 0.9.
- **PoC role:** First new event‑centric component; decouples producers from correlation/RCA logic.
- **Open source options:**
  - Custom Python/YAML schema and transformer, implemented as a small service.
  - OpenTelemetry Collector's processors (attributes, filters) as an event normalization pipeline if we want to stay in OTLP.

#### 3.8 RCA Event Bus

- **Responsibility:** Transport `NormalizedEvent`s to consumers (Incident Correlator, RCA Orchestrator) reliably.
- **PoC role:** Can be a simple in‑process queue for PoC; Kafka/RabbitMQ only if we need durability and scale.
- **Open source options:**
  - Python in‑memory queue for the simplest PoC.
  - Apache Kafka or RabbitMQ with a thin event envelope for a more realistic deployment.

#### 3.9 Story Builder (formerly Incident / Problem Correlator)

Detailed design: **[story-builder.md](../docs/architecture/story-builder.md)**

- **Responsibility:** Clusters related anomaly and change events into **Stories** (incident containers) using streaming online clustering. Each incoming NormalizedEvent is compared against active Stories via weighted similarity: `sim(Ai, Aj) = 0.4·sim_time + 0.3·sim_topo + 0.2·sim_bt + 0.1·sim_metric`. Attaches change events by temporal + entity overlap. Extracts incident subgraph from topology. BT context (`bt_id`, `operation_id`) arrives in AnomalyEvent — Story Builder collects `affected_bts` as union of all `bt_id` values. Endpoint clustering enables separation of co-temporal failures on shared services.
- **Story output:** `Story = {id, status, time_window, seed_ids, anomalies[], events[], incident_subgraph, affected_bts, scope_type, metadata}`
- **Metrics:** 7 metric types across RED (request_rate, error_rate, p95_latency), USE (utilization, saturation, log_error_count), and availability. RED metrics are endpoint-scoped, USE/availability are entity-global. See [story-builder.md §3.2](../docs/architecture/story-builder.md) for full metric definitions and correlation matrix.
- **NFR:** <100ms processing latency per event, <1MB memory at peak (15 parallel Stories). Depth-limited BFS (max 5 hops) for topology similarity.
- **PoC role:** Scoping layer of the three-layer pipeline (Story → Graph → Causal). Custom Python + NetworkX.
- **Open source references:** MicroHECL subgraph construction, MicroRCA Birch-based anomaly grouping.

#### 3.10 RCA Orchestrator

- **Responsibility:** Receives a **Story** from Story Builder and executes the three-layer pipeline (see [rca-design.md](../docs/root-cause-analysis/rca-design.md#combined-pipeline-extended) §Combined Pipeline). Two scoping modes:
  - **BT-scoped mode** (when Story has `bt_id`): (1) Use Story's `G_S` = BT subgraph. (2) Run Graph-based RCA on `G_S` with BT-scoped metrics in Story window `T` → get top-K suspects. (3) Convert `G_S` to DAG (break cycles by temporal order of anomalies in Story). (4) Run Causal RCA on top-K only with BT DAG + BT metric history + Story events as exogenous variables. (5) Compose `RCAVerdict` {root_cause, critical_failure, impact} and pass to Scoring & Ranking.
  - **Service-scoped mode** (when Story has no `bt_id`): (1) Use Story's `G_S` = neighborhood subgraph. (2) Run Graph-based RCA on `G_S` → top-K suspects. (3) Convert to DAG. (4) Run Causal RCA on top-K. (5) Compose `RCAVerdict` with affected BTs list from Story.

  BT-scoped mode benefits: narrower search space (5-10 services instead of 100+), BT-specific metrics improve signal-to-noise, causal model trained on BT data is more precise.

  **Fallback chain**: Causal model unavailable → Graph-only verdict (lower confidence). Single-node Story → direct causal on subgraph (skip Graph). No anomalies but change event present → deploy health check mode.
- **PoC role:** Core coordination component implementing three-layer pipeline in both scoping modes.
- **Open source options:**
  - RCAEval's orchestration model as a conceptual blueprint (one incident – many algorithms – comparison of results).
  - Custom Python service that loads pluggable algorithm adapters for DoWhy GCM, MicroRCA‑style PPR, BARO, and RCAEval routines.

#### 3.11 Graph‑based RCA

- **Responsibility:** Personalized PageRank on DCG (service-scoped) or BT subgraph (BT-scoped). Edge weights = anomaly_score(target) × correlation(source,target) from incident window. Deploy events as special nodes with timestamp-based edge weights (high if anomaly starts 5-30min after deploy).
- **BT-scoped behavior:** When receiving BT subgraph, PPR runs on the smaller graph using BT-specific metrics (per-service metrics computed within BT context). Starting node = BT entry point service. Produces more focused ranking because irrelevant services are excluded.
- **PoC role:** First‑class RCA method; returns top-K suspects to Causal RCA.
- **Open source options:**
  - MicroRCA algorithms (Birch + Personalized PageRank) reimplemented against our topology model. PPR accepts any NetworkX graph — works on BT subgraph without modification.
  - NetworkX PageRank / random walk primitives.
  - Fault‑tree‑like traversal similar to Dynatrace Davis AI (implemented in-house using NetworkX).

#### 3.12 Causal RCA

- **Responsibility:** SCM + Shapley attribution on DAG (cycles broken via time-unrolling or approximation). Fits causal mechanisms from 2-4 weeks historical data. Deploy events as exogenous time-series variables. Runs on top-K suspects only.
- **BT-scoped behavior:** When receiving BT DAG, causal model is fitted on BT-specific metric history (per-service metrics within BT context over 2-4 weeks). This produces a causal model specialized for the BT's behavior patterns. Symptom variable = BT RED metric (e.g., Checkout error rate). Shapley attribution answers: "fixing service X reduces Checkout error rate by Y%."
- **PoC role:** Precision layer after graph-based filtering. Returns Shapley scores ("fixing X reduces symptom by Y%"). BT-scoped mode is the primary use case — causal models trained on BT data are expected to be more precise than models trained on general service metrics.
- **Open source options:**
  - DoWhy GCM module for SCM + Shapley attribution (static, Phase 1). Accepts any user-provided DAG — works on BT subgraph without modification.
  - PyRCA Granger-based causal discovery for temporal modeling (Phase 2).

#### 3.13 Statistical / Graph‑Free RCA

- **Responsibility:** Rank entities purely by statistical evidence in their metric deviations, without relying on topology.
- **PoC role:** Baseline method and fallback when topology is incomplete or unreliable.
- **Open source options:**
  - BARO implementation (Bayesian Online Change Point Detection‑based RCA).
  - Simple hypothesis‑testing based scorers inspired by PyRCA.

#### 3.14 Scoring & Ranking

- **Responsibility:** Compose `RCAVerdict` from Graph + Causal outputs. Weighted ensemble: combined_score = 0.7×causal_score + 0.3×graph_score. Normalize to 0-1 range. Add confidence metric (algorithm agreement, "graph-only" vs "graph+causal"). Identify **root cause** (highest-scored entity/event), **critical failure** (earliest Story seed anomaly traceable to root cause), **impact** (affected services + BT impact %). Highlight deploy events if in top-3.
- **BT impact scoring:** For each root cause candidate, compute: "X% of BTIs of BT Y passed through this service during the anomaly window and experienced degradation." This is the primary business-impact metric.
- **PoC role:** Provide a clear, deterministic `RCAVerdict` even when algorithms disagree. Three-component output translates technical RCA into business language.
- **Open source options:**
  - Custom ensembling in Python (e.g., weighted voting over normalized scores from Graph‑based, Causal, and Statistical RCA).
  - RCAEval's evaluation metrics (Top‑K accuracy, MAP) as inspiration for internal scoring, though not directly reused.

#### 3.15 Output / Reporting

- **Responsibility:** Expose `RCAVerdict` per Story via CLI or simple API. Each verdict contains three components (following Watchdog pattern, see [rca-design.md](../docs/root-cause-analysis/rca-design.md#rca-output-structure-per-story) §RCA output structure per Story):
  - **Root cause**: state change that initiated the causal chain (deploy, traffic spike, infra failure) with evidence (Shapley value, timestamp correlation)
  - **Critical failure**: first observable symptom (earliest anomaly traceable to root cause) with metric and timestamp
  - **Impact**: affected services, affected BTs (% of BTIs degraded), user impact if available
  BT-scoped output additionally includes: which BT is affected, BT RED metric anomaly details, ranked root causes within BT topology.
- **PoC role:** Directly tied to success criteria: human‑readable explanation that traces symptom → root cause, with business impact context.
- **Open source options:**
  - Custom Python CLI (e.g., `run_scenario.py`) and YAML/JSON output format.
  - Optional integration with existing observability UI in later phases.

---

## 4. Summary of Tool–Block Mapping (Proposed Architecture)

For quick reference, the table below summarizes one or more suggested open source components per block in the proposed event‑driven architecture.

| Block                         | Main Role                   | Suggested Open Source Components                                                    |
|-------------------------------|-----------------------------|-------------------------------------------------------------------------------------|
| Telemetry Collection          | Capture traces/metrics/logs | OpenTelemetry SDKs + Collector; Coroot or SkyWalking agents (optional)              |
| Telemetry Storage             | Store metrics/traces        | VictoriaMetrics or Prometheus; Jaeger or SkyWalking backend for traces              |
| Topology Discovery            | Build service graph         | OTel servicegraph processor; Coroot; SkyWalking STAM; or static Storedog topology   |
| **Endpoint Clustering** (new) | Refine entities to endpoint level | Custom Python (OTel http.route + regex URL normalization + NetworkX). Reference: SkyWalking STAM, Dynatrace SDv2 |
| **BT Discovery** (new)        | Build BT topologies from traces | Custom Python service (no existing open-source tool). Reference: Dynatrace Request Naming |
| Topology Storage              | Persist graph (service + endpoint level) | NetworkX DiGraph + SQLite/PostgreSQL                                      |
| **BT Topology Storage** (new) | Persist BT subgraphs        | NetworkX subgraphs + same backing store as general topology                         |
| Baseline Learning             | Learn normal behavior       | Statsmodels (SARIMA, Holt‑Winters); DoWhy GCM mechanisms (optional)                 |
| Anomaly Detection             | Emit `AnomalyEvent`s (service + endpoint + BT) | Custom Z‑score/EWMA in Python; BARO change‑point; reuse existing Holt‑Winters. Single module for all metric levels. |
| **BT Metric Computation** (new) | Compute BT RED metrics → Telemetry Storage | Custom Python aggregation over trace spans grouped by `bt-id`               |
| Event Normalization           | Unify event schema          | Custom Python service; OTel Collector processors for attribute mapping              |
| RCA Event Bus                 | Route normalized events     | In‑memory queue (PoC); Apache Kafka or RabbitMQ (future)                            |
| **Story Builder** (updated)   | Story construction + BT impact | Story algorithm from rca-algorithms.md; MicroHECL/MicroRCA subgraph logic as template; custom Python + NetworkX |
| RCA Orchestrator              | Coordinate algorithms (service-scoped + BT-scoped) | Custom Python orchestrator; RCAEval orchestration design as reference |
| Graph‑based RCA               | PPR on DCG or BT subgraph   | MicroRCA (PPR); NetworkX PageRank/random walks; fault‑tree traversal logic          |
| Causal RCA                    | SCM on DAG or BT DAG        | DoWhy GCM (accepts any DAG); optional RCAEval/PyRCA (PC, LiNGAM, GES)              |
| Statistical RCA               | Graph‑free RCA              | BARO; simple hypothesis‑testing based scorers                                       |
| Scoring & Ranking             | Compose RCAVerdict + BT impact % | Custom ensemble in Python; RCAEval metrics as guidance                              |
| Output / Reporting            | RCAVerdict {root_cause, critical_failure, impact} | Custom Python CLI + YAML/JSON; later integration with observability UI              |
