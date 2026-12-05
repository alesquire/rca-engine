# RCA Algorithms: Story + Graph + Causal

<!-- TOC -->
* [RCA Algorithms: Story + Graph + Causal](#rca-algorithms-story--graph--causal)
  * [Purpose](#purpose)
  * [Input Assumptions](#input-assumptions)
  * [High-Level Architecture & Module Contracts](#high-level-architecture--module-contracts)
    * [Module contracts](#module-contracts)
    * [Anomaly event payload](#anomaly-event-payload)
  * [Why Story Is Needed](#why-story-is-needed)
  * [Graph Model](#graph-model)
    * [Entity tiers](#entity-tiers)
    * [Service perimeter](#service-perimeter)
    * [Edge kinds](#edge-kinds)
    * [BT slice](#bt-slice)
    * [Edge semantics on the metric-bearing tier](#edge-semantics-on-the-metric-bearing-tier)
  * [Core Difference: Three Algorithm Families](#core-difference-three-algorithm-families)
  * [Head-to-Head Comparison (Extended)](#head-to-head-comparison-extended)
  * [Combined Pipeline (Extended)](#combined-pipeline-extended)
    * [Fallback chain](#fallback-chain)
    * [Timing](#timing)
  * [Story Construction Algorithm (Detail)](#story-construction-algorithm-detail)
    * [What is a Story](#what-is-a-story)
    * [Anomaly similarity function](#anomaly-similarity-function)
    * [Online clustering algorithm](#online-clustering-algorithm)
    * [Change event attachment](#change-event-attachment)
    * [RCA output structure per Story](#rca-output-structure-per-story)
  * [BT Scoping (Graph Slice)](#bt-scoping-graph-slice)
    * [Why scope to a BT?](#why-scope-to-a-bt)
    * [Graph RCA on the BT slice](#graph-rca-on-the-bt-slice)
    * [Causal RCA on the BT slice](#causal-rca-on-the-bt-slice)
    * [How Story interacts with BT](#how-story-interacts-with-bt)
    * [Combined pipeline with BT scoping (three-layer)](#combined-pipeline-with-bt-scoping-three-layer)
    * [When to use each scoping mode](#when-to-use-each-scoping-mode)
  * [Sample Stories (Input Fixtures for RCA)](#sample-stories-input-fixtures-for-rca)
    * [Sample 1 — Single-chain Story (paymentservice CPU spike)](#sample-1--single-chain-story-paymentservice-cpu-spike)
    * [Sample 2 — BT-scoped Story (BT seed)](#sample-2--bt-scoped-story-bt-seed)
    * [Sample 3 — Two parallel Stories](#sample-3--two-parallel-stories)
  * [Graph RCA Algorithm Detail](#graph-rca-algorithm-detail)
    * [Inputs](#inputs)
    * [Edge-weight computation (the actual unsolved problem)](#edge-weight-computation-the-actual-unsolved-problem)
      * [Metric correlation & priority management](#metric-correlation--priority-management)
      * [Model parameters](#model-parameters)
      * [Maturity & improvement axes](#maturity--improvement-axes)
    * [Algorithm: Personalized PageRank (PPR)](#algorithm-personalized-pagerank-ppr)
    * [Change events as graph nodes](#change-events-as-graph-nodes)
  * [RCA Module Structure (RCAEval-aligned)](#rca-module-structure-rcaeval-aligned)
    * [Algorithm families and chosen RCAEval methods](#algorithm-families-and-chosen-rcaeval-methods)
    * [Wrapping interface](#wrapping-interface)
    * [Adapter responsibilities](#adapter-responsibilities)
  * [Candidate Mapping (Extended)](#candidate-mapping-extended)
  * [Practical Considerations](#practical-considerations)
    * [Metric selection](#metric-selection)
    * [Rare anomalies](#rare-anomalies)
    * [Z-score and anomaly score usage](#z-score-and-anomaly-score-usage)
    * [Correlation computation](#correlation-computation)
    * [Rare events (deploys) without training data](#rare-events-deploys-without-training-data)
    * [Starting point selection](#starting-point-selection)
    * [Story similarity tuning](#story-similarity-tuning)
    * [Story → Graph handoff: starting point selection](#story--graph-handoff-starting-point-selection)
    * [Story deduplication and noise](#story-deduplication-and-noise)
    * [Event attachment edge cases](#event-attachment-edge-cases)
  * [Key Takeaway (Updated)](#key-takeaway-updated)
  * [Recommended Pipeline for PoC](#recommended-pipeline-for-poc)
  * [Implementation Prompt for Future Work](#implementation-prompt-for-future-work)
  * [Key Findings Summary](#key-findings-summary)
<!-- TOC -->

## Purpose

This document defines the RCA algorithm pipeline that runs on Service+Operation inputs supplied externally: **Story-based correlation** (incident scoping), **Graph-based RCA** (suspect narrowing via multi-metric correlation on topology edges), and **Causal RCA** (root cause attribution). It covers algorithm families, their cooperation in a unified pipeline, evaluation tables, candidate mappings, BT scoping, and practical considerations. Single-metric anomaly detection and Operation clustering are out of scope (see [Input Assumptions](#input-assumptions)).

The terms "Service" and "Operation" used throughout this document refer to the entity model in [data-model.md](../observability-catalog/data-model/data-model.md): a Service is a microservice instance; an Operation is an endpoint (HTTP route, gRPC method, queue topic) that the Service exposes (`SERVER` kind) or consumes (`CLIENT` kind). The word "Resource" is reserved for a future infrastructure tier (process, container, host) and is **not** used as a synonym for Operation.

**Related documents**: [watchdog-stories-corelation.md](../../obsolete/watchdog-stories-corelation.md) for Watchdog research, [story-builder.md](../architecture/story-builder.md) for Story Builder design, [rcaeval.md](../analysis/rcaeval/rcaeval.md) for the chosen RCA algorithm framework, [rca-case-study-service-and-operation.ipynb](../../obsolete/rca-case-study-service-and-operation.ipynb) for the worked notebook on the Service+Operation slice, [rca-case-study-bt.ipynb](../../obsolete/rca-case-study-bt.ipynb) for the BT-scoped end-to-end run on `bt_subgraph("purchase")`, [business-transaction-case-study.md](../../obsolete/business-transaction-case-study.md) for the BT design, [service-operation-edge-semantics-case-study.md](service-operation-edge-semantics-case-study.md) for the edge-semantics analysis (Fix A/B/C in [Edge semantics](#edge-semantics-on-the-metric-bearing-tier) below).

## Input Assumptions

The RCA system consumes the following pre-processed inputs from upstream components. None of these are implemented inside the RCA system.

| Input | Producer | Notes |
|-------|----------|-------|
| Service + Operation metrics (USE per Service, RED per Operation) | External metric pipeline | Operations arrive already identified (kind ∈ {SERVER, CLIENT, …}, name). URL templating, endpoint identity are out of scope. |
| `AnomalyRaised` / `AnomalyNormalized` events | External `anomaly-processor` | Two discrete events per anomaly lifecycle (no continuous stream). Single-metric anomaly detection is out of scope. |
| Topology graph (Service ↔ Operation containment + Operation ↔ Operation calls) | External topology builder | Built from traces; we read it. Two edge kinds — see [Edge semantics](#edge-semantics-on-the-metric-bearing-tier). |
| BT membership (BT → Operations) | External BT topology storage | We read it; we do not infer it. |
| Change events (deploy, config change, infra failure) | External event sources (CI/CD, config mgmt) | Normalized into `ChangeEvent` and pushed onto the event bus. |

The RCA system's responsibility starts at multi-metric **correlation** (clustering related anomalies into a Story; computing correlation between metrics across topology edges; attributing root cause).

## High-Level Architecture & Module Contracts

```plantuml
@startuml
title RCA System - High-Level Module View

skinparam component {
  BackgroundColor<<external>> #E8E8E8
  BackgroundColor<<internal>> #B3D9FF
  BackgroundColor<<store>> #FFE0B3
}

package "External (out of scope)" {
  component "anomaly-processor" <<external>> as AP
  database "key-metric-registry" <<store>> as KMR
  database "rca-topology-store" <<store>> as TOPO
  database "bt-topology-store" <<store>> as BT
  component "change-event-sources\n(CI/CD, config mgmt)" <<external>> as CES
}

package "RCA System" {
  queue "rca-event-bus" as BUS
  component "story-builder" <<internal>> as SB
  database "story-store" <<store>> as SS
  component "rca-orchestrator" <<internal>> as ORC
  component "graph-rca\n(RCAEval-wrapped)" <<internal>> as GR
  component "causal-rca\n(RCAEval-wrapped)" <<internal>> as CR
  database "rca-verdict-store" <<store>> as VS
}

KMR --> AP : metric defs
AP --> BUS : AnomalyRaised\nAnomalyNormalized
CES --> BUS : ChangeEvent
BUS --> SB : NormalizedEvent
TOPO --> SB : topology lookups
BT --> SB : BT subgraphs
SB --> SS : Story
SS --> ORC : closed/stable Story
ORC --> GR : Story + subgraph
ORC --> CR : top-K suspects
GR --> ORC : ranked suspects
CR --> ORC : Shapley attribution
ORC --> VS : RCA Verdict

@enduml
```

### Module contracts

| Module | Owner | Input | Output | Responsibility |
|--------|-------|-------|--------|---------------|
| `anomaly-processor` | External | Metric stream + `key-metric-registry` | `AnomalyRaised`, `AnomalyNormalized` | Single-metric anomaly detection (out of scope) |
| `story-builder` | Internal | `NormalizedEvent` (anomaly + change), graph model (Service + Operation + BT + Step) | `Story` (incident container) | Multi-anomaly clustering, change-event attachment, slice extraction |
| `rca-orchestrator` | Internal | `Story` (when stable) | `RCA Verdict` | Pipeline driver: invokes Graph RCA, then Causal RCA on top-K, merges scores |
| `graph-rca` | Internal (wraps RCAEval) | Story subgraph, incident-window metrics | Ranked suspects | Multi-metric correlation on topology edges, PageRank/random walk |
| `causal-rca` | Internal (wraps RCAEval) | Story DAG, top-K suspects, normal-period history | Shapley attribution | Counterfactual root cause attribution |

### Anomaly event payload

A single DTO `AnomalyEvent` carries both `AnomalyRaised` and `AnomalyNormalized` payloads, distinguished by the `lifecycle` field:
See [entity-contracts.md](../contracts/entity-contracts.md#anomaly-event) for contract 

No continuous "metric value crossed threshold" notifications. Only the two transition events. Metric storage remains queryable for Graph RCA correlation computation.
Anomaly score is evaluated by formula 
anomaly_score = max(0.05, 1 − exp(−ratio / 3))
![anomaly_acore.png](anomaly_acore.png)

## Why Story Is Needed

A two-layer pipeline (Graph → Causal) assumes that the incident is already defined — someone (or something) has already determined:
- Which anomalies belong to the same incident
- What time window to analyze
- Which change events (deploys, config changes) are relevant
- Which subgraph of the topology is affected

In practice, anomaly detection produces a **stream of independent anomaly events** — one per metric/service crossing its threshold. A single incident (e.g., bad DB deploy) may produce 10-20 anomaly events across 5 services within 15 minutes. Without grouping, Graph and Causal RCA would either (a) run on each anomaly independently (wasteful, context-poor), or (b) require a human to manually define the incident scope.

**Story construction solves this**: it clusters related anomaly and change events into a coherent **incident container (Story)** that provides the scope, context, and starting point for Graph and Causal RCA. This is what Datadog Watchdog does ([source](https://www.datadoghq.com/blog/watchdog/)) — and what our system needs as a prerequisite to the existing Graph → Causal pipeline.

## Graph Model

The RCA pipeline operates on a single directed graph that unifies four entity tiers and five edge kinds. Every later section (Story Builder, Graph RCA, BT scoping, perimeter roll-up) is expressed as an operation on this same graph — `bt_subgraph(bt_id)` is a slice, PPR is a walk, the perimeter ranking is a roll-up. The graph is built and stored externally; the RCA system only reads it.

### Entity tiers

DTOs in [data-model.md](../observability-catalog/data-model/data-model.md); reference implementation in [topology.py](../../code/rca/engine/dto/topology.py).

| Tier | Entity | Carries metrics? | Role |
|---|---|---|---|
| Metric-bearing | **Service** | USE (`cpu`, `mem`, …) | A microservice instance. Owns its Operations. |
| Metric-bearing | **Operation** | RED (`rate`, `error`, `latency-50`, `latency-90`), optionally per-BT | An endpoint provided (`SERVER`) or consumed (`CLIENT`) by a Service. Other kinds: `PRODUCER`, `CONSUMER`, `INTERNAL`. |
| Scaffolding | **BusinessTransaction** | — | A named user-facing operation type. Statistical aggregate over many BT instances (traces). |
| Scaffolding | **Step** | — | One span position within a BT. Each Step references exactly one Operation; `frequency ∈ [0, 1]` records how often the Step appears across BT instances. |

The two **metric-bearing** tiers (Service, Operation) hold the realtime signal that drives anomaly detection, similarity, and Graph RCA. The two **scaffolding** tiers (BT, Step) carry no metrics of their own — their job is to mark which Operations participate in which BT and in what order. RED metrics exist both per-Operation (overall) and per-(Operation × BT), so BT-scoped RCA needs no re-aggregation of raw traffic.

### Service perimeter

A Service's **perimeter** is the Service node plus all Operations it owns:

$$\text{perim}(\text{svc}) \;=\; \{\text{svc}\} \;\cup\; \{\,\text{Op} : (\text{Op} \to \text{svc}) \in \text{containment}\,\}$$

Service-level RCA verdicts are reported per perimeter so the operator sees one row per Service rather than one row per Operation — see [Graph RCA Algorithm Detail](#graph-rca-algorithm-detail).

### Edge kinds

Five directed edge kinds: two carry causal/correlation signal, three hold the BT slice together.

| Edge | From → To | Tier | Walked by PPR? | Purpose |
|---|---|---|---|---|
| **containment** | Operation → Service | metric-bearing | yes | Operation owned by parent Service. Carries USE×RED correlation along the perimeter. |
| **call** | `caller.client.{X}` → `callee.server.{X}` | metric-bearing | yes | Caller's outbound Operation depends on callee's inbound Operation across the network. When the callee has no Operation tier (e.g. `redis`), the edge targets the callee Service directly: `caller.client.{callee} → {callee}`. |
| **bt-root** | BT → root Step | scaffolding | no | BT contains its span tree. |
| **step-parent** | parent Step → child Step | scaffolding | no | Span tree (mirrors trace parent/child relationships). |
| **step-operation** | Step → Operation | scaffolding | no | Records which Operation a given span position runs. |

The three scaffolding edges hold the BT slice together — they let the system answer "which Operations participate in BT X, in what order?" — but they cannot carry weight in the random walk because at least one endpoint is metric-less. Including them in the walk would create dead-end transitions. Graph RCA therefore walks the **metric-bearing slice** of `incident_subgraph` (see [Graph RCA Algorithm Detail](#graph-rca-algorithm-detail)).

```plantuml
@startuml
title Graph Model — Service + Operation + BT + Step

skinparam class {
  BackgroundColor<<service>> #FFE0B3
  BackgroundColor<<operation>> #B3D9FF
  BackgroundColor<<bt>> #FFF4E1
  BackgroundColor<<step>> #FFE1E1
  BorderColor #333
}

class Service <<service>> {
  entity_id : string
  --
  USE: cpu, mem, ...
}

class Operation <<operation>> {
  entity_id : {svc}.{kind}.{op}
  kind ∈ {SERVER, CLIENT, ...}
  --
  RED (overall): rate, error, latency-50, latency-90
  RED (per-BT): same metrics, scoped by bt_id
}

class BusinessTransaction <<bt>> {
  bt_id : string
  root_step_id : string
}

class Step <<step>> {
  step_id : string
  bt_id : string
  parent_id : string?
  frequency ∈ [0, 1]
}

Service "1" *-- "0..*" Operation : containment
Operation "1" --> "0..*" Operation : call
BusinessTransaction "1" *-- "1" Step : bt-root
Step "1" *-- "0..*" Step : step-parent
Step "1" --> "1" Operation : step-operation
@enduml
```

### BT slice

`bt_subgraph(bt_id)` is the slice that defines a BT's footprint:

$$
\text{bt_subgraph}(\text{bt_id}) =
\{\text{BT}\}
\cup \{\text{Steps of BT}\}
\cup \{\text{Operations referenced by those Steps}\}
\cup \{\text{parent Services of those Operations}\}
$$
with all incident edges between those nodes preserved. Mechanically the BT/Step layer may live in a separate `bt-topology-store` from the Service/Operation layer in `rca-topology-store` (see [High-Level Architecture](#high-level-architecture--module-contracts)); the RCA layer joins them into one logical graph and queries `bt_subgraph(bt_id)` against that view. In the bundled case-study dataset, `bt_subgraph("purchase")` has 55 nodes (1 BT + 24 Steps + 22 Operations + 8 Services) and 80 edges; `bt_subgraph("get-products")` has 23 nodes and 31 edges.

### Edge semantics on the metric-bearing tier

Containment and call edges are physically different couplings and Graph RCA treats them non-uniformly. Detailed reasoning, examples, and diagrams are in [service-operation-edge-semantics-case-study.md](service-operation-edge-semantics-case-study.md). Summary of what's enforced in the algorithm:

| Aspect | Containment `Op → Service` | Call `caller.client.X → callee.server.X` |
|---|---|---|
| Physical meaning | Service's USE drives the Operation's RED (same OS, shared resources, sub-second) | Caller's RED depends on callee's RED via a network round-trip (inter-service) |
| Allowed metric pair set in `correlation` | **USE × RED** (e.g. `cartservice.cpu` ↔ `cartservice.server.GetCart.latency-90`) | **RED × RED** (e.g. `frontend.client.GetCart.latency-90` ↔ `cartservice.server.GetCart.latency-90`) |
| Edge weight in PPR | $\lambda_{\text{perim}} \cdot \text{anomaly_score}(B) \cdot \text{correlation}(A, B)$ where $\lambda_{\text{perim}} \approx 3$ | $\text{anomaly_score}(B) \cdot \text{correlation}(A, B)$ — standard |
| Why it matters | Forbids spurious cross-service `cpu → latency` (Fix A) and lets the Service node hold the perimeter's mass (Fix B) | Keeps cross-service signal honest — only RED↔RED couples across the network |

The closest precedent in the literature is RCAEval's `BackgroundKnowledge` ([`pc.py:6-9`](../../dependencies/rcaeval/RCAEval/graph_construction/pc.py)), which forbids cross-service `cpu/mem → latency` via regex patterns. The graph-model edge-kind rule is the precise version of the same idea: forbid the cross-service USE×RED pair while keeping the legitimate same-service one.

The verdict layer rolls up PPR scores by perimeter into a **perimeter-aggregated ranking** (Fix C):

$$\pi_{\text{perim}}(\text{svc}) \;=\; \pi(\text{svc}) + \sum_{\text{Op}\,\in\,\text{perim}(\text{svc})} \pi(\text{Op})$$

so an operator reads "the cartservice perimeter is the suspect; cpu is the direct signal; the cascade of GetCart/AddItem/EmptyCart latency are the symptoms" instead of seeing the same incident occupy multiple top-K rows.

## Core Difference: Three Algorithm Families

- **Story-based correlation (incident scoping)**
    - Clusters anomaly events and change events into coherent incidents based on temporal, topological, and semantic similarity.
    - Not an RCA algorithm per se — it is the **scoping layer** that defines the incident for downstream RCA.
    - Produces: incident time window, set of anomalous entities, relevant change events, affected topology subgraph.
    - Analogous to: Watchdog "stories" ([source](https://www.datadoghq.com/blog/watchdog/)), Davis AI "problems" ([source](https://docs.dynatrace.com/docs/platform/davis-ai)), MicroHECL's anomalous subgraph construction.
    - Algorithms: similarity-based online clustering (connected components on anomaly similarity graph), temporal windowing, topology-aware event attachment.
    - **Events** (deploys, config changes): attached to Story if temporally and topologically close to anomalous entities. Become first-class inputs to downstream Graph and Causal layers.
    - **Temporal**: explicit — Story time window `[t_start, t_end]` is the incident boundary.

- **Graph-based RCA (topology-driven)**
    - The graph encodes *dependency / correlation*: "service A calls B", "A's anomaly can propagate to B".
    - Edges are not required to be strictly causal; they are influence paths used for propagation or scoring.
    - Requires computing correlation between connected services (from incident-window metrics). Correlation computed only on topology edges between RED metrics.
    - Algorithms: random walk / Personalized PageRank, fault-tree / graph traversal, heuristic multi-signal scoring.
    - **Events** (deploys, config changes): added as special nodes in graph with edges to affected services; scores boosted if anomalies start after event timestamp.
    - **Temporal**: implicit through correlation timing; no explicit time-lag modeling.
    - **Story scope**: operates on `Story.incident_subgraph` (a slice of the [graph model](#graph-model)) instead of the full graph; uses Story's time window for correlation computation and Story's anomaly scores for edge weights.

- **Causal RCA (SCM / causal-graph-driven)**
    - The graph is a **causal graph**: usually a DAG with explicit causal mechanisms, where edges mean "changing parent causes a change in child."
    - The model supports interventions and counterfactuals ("if node X had behaved normally, would the anomaly remain?") and systematic attribution (e.g. Shapley values over an SCM).
    - Requires historical normal data to fit causal mechanisms (2-4 weeks recommended).
    - Algorithms: structural causal models (SCMs), graphical causal models (GCMs), causal discovery (PC, LiNGAM, GES, Granger, neural Granger), Bayesian networks, CIRCA-style causal inference.
    - **Events**: modeled as exogenous time-series variables (e.g., Deploy_DB(t) = 0 before deploy, 1 after) in causal equations.
    - **Temporal**: explicit in temporal causal methods (Granger, Neural Granger) using time-lagged variables (X(t) → Y(t+Δ)). Static SCM methods (DoWhy GCM) ignore temporal ordering.
    - **Story scope**: builds DAG from Story's subgraph, uses Story's time window for counterfactual analysis, evaluates only top-K suspects from Graph layer.

**Story = scope the incident; Graph = narrow the suspects; Causal = attribute the root cause.** (Service+Operation granularity is supplied by upstream; not an RCA layer.)

## Head-to-Head Comparison (Extended)

Three-family comparison with Story column:

| Aspect                | Story-based Correlation                                                    | Graph-based RCA                                                            | Causal RCA                                                           |
|-----------------------|----------------------------------------------------------------------------|----------------------------------------------------------------------------|----------------------------------------------------------------------|
| Role in pipeline      | **Incident scoping** (prerequisite for RCA)                                | **Suspect narrowing** (fast scan)                                          | **Root cause attribution** (precise ranking)                         |
| Graph type            | Global topology (read-only, for similarity)                                | DCG (cycles OK)                                                            | DAG required (workarounds for cycles)                                |
| Math core             | Similarity-based clustering (connected components)                         | Random walk / PageRank                                                     | Counterfactual / Shapley attribution                                 |
| Data needed           | Anomaly event stream + topology + change events                            | Incident-window metrics + correlation computation (on topology edges only) | Normal-period history for model fitting (2-4 weeks)                  |
| Speed                 | Real-time (<100ms per event)                                               | Fast (seconds)                                                             | Slower (seconds to minutes)                                          |
| Output                | Incident container: `{time_window, anomalies, events, subgraph}`           | Ranked suspects: `[(entity, score), ...]`                                  | Attribution: `{entity: "fixing X reduces symptom by Y%"}`            |
| Accuracy              | N/A (scoping, not ranking)                                                 | Good for narrowing suspects                                                | Better for identifying true root cause                               |
| Explainability        | "These 5 anomalies form one incident"                                      | "Node X is most visited"                                                   | "Fixing X reduces symptom by Y%"                                     |
| Events (deploy, etc.) | Attached to Story by temporal+topological proximity                        | Special nodes in graph, timestamp-based boost                              | Exogenous time-series variables in equations                         |
| Temporal modeling     | Explicit (incident time window, event windows)                             | Implicit (correlation timing)                                              | Explicit in Granger/Neural Granger (time lags), absent in static SCM |
| Multi-cause           | Groups all related anomalies (multi-service)                               | Implicit (visit distribution)                                              | Explicit (Shapley fair split)                                        |
| BT scoping            | All anomalies share `bt_id` → Story.bt_id set; `incident_subgraph = bt_subgraph(bt_id)` | Walk metric-bearing slice of `bt_subgraph(bt_id)`; per-(Op × BT) metrics for edge weights | Fit SCM on BT slice + per-(Op × BT) history; symptom = BT RED metric |
| Entity granularity    | Operates on Operations (supplied by upstream)                              | Operates on Operation-level topology — per-Operation edges yield sharper correlations | Operates on Operation-level DAG — Operation metrics give tighter causal mechanisms |
| Runs without others   | Yes (produces incident feed without RCA)                                   | Yes (but needs incident scope from somewhere)                              | Yes (but expensive without Graph pre-filtering)                      |

## Combined Pipeline (Extended)

Neither Graph nor Causal alone is sufficient. The pipeline has three layers, all running on Service+Operation inputs supplied by upstream components:

1. **Story layer** — cluster anomaly + change events into incident container → define scope (time window, subgraph, relevant entities and events). Operates on Service+Operation entities.
2. **Graph layer** — multi-metric correlation on topology edges + PPR/random walk on Story's subgraph + anomaly scores → narrow to top-K suspects (fast scan)
3. **Causal layer** — counterfactual "what-if" on top-K only → precise root cause ranking with Shapley attribution
4. **Merge** — combined_score = w₁ × causal_score + w₂ × graph_score

**What Story adds to the existing pipeline**:
- Graph and Causal no longer need externally defined incident scope — Story provides it automatically
- Edge weight correlation computation is bounded to Story's time window `T` (sharper signal than arbitrary windows)
- Deploy events are pre-attached to the Story, ready for Graph (as special nodes) and Causal (as exogenous variables)
- When a Story contains a single Operation with a single anomaly, Story layer is trivial (pass-through) — Graph+Causal run as before

**Event semantics**: anomaly inputs are discrete `AnomalyRaised` / `AnomalyNormalized` events (see [High-Level Architecture](#high-level-architecture--module-contracts)). Layers operate on event arrival, not by polling metric streams.

```plantuml
@startuml
title Three-Layer RCA Pipeline

skinparam activityDiamondBackgroundColor #LightYellow
skinparam activityBackgroundColor #FFFFFF

start

partition "Layer 1: Story Construction" #LightBlue {
  :Receive AnomalyRaised / AnomalyNormalized / ChangeEvent
  from rca-event-bus;
  :Compute similarity between new event and active Stories
  (temporal × topological × tag × metric compatibility);
  if (max(sim) ≥ θ ?) then (yes)
    :Attach to best-matching Story, extend t_end;
    if (matches multiple Stories?) then (yes)
      :Merge Stories;
    endif
  else (no)
    :Create new Story (event = seed);
  endif
  :Attach change events by temporal+entity overlap;
  :incident_subgraph = bt_subgraph(bt_id) if all anoms share bt_id
  else 1-hop neighbourhood on metric-bearing tier;
}

partition "Layer 2: Graph RCA" #LightCoral {
  :Compute edge weights on incident_subgraph
  = anomaly_score(B) × correlation(A,B,T);
  :Add deploy events as special nodes
  with timestamp-based edge weights;
  :Run Personalized PageRank from Story seeds;
  :Select top-K suspects;
}

partition "Layer 3: Causal RCA" #LightGreen {
  :Build DAG from incident_subgraph (break cycles by temporal order);
  :Instantiate pre-trained SCM on Story's metrics;
  :Run counterfactual per top-K suspect;
  :Compute Shapley attribution;
}

:RCA Verdict per Story
{root_cause, critical_failure, impact, attribution};

stop
@enduml
```

### Fallback chain

| Situation | Behavior |
|-----------|----------|
| Causal model unavailable (new service, no history) | Graph-only verdict. Mark confidence as "graph-only". |
| Story has single anomaly on single service | Skip clustering (pass-through Story). Graph+Causal run on anomaly's 1-hop neighborhood. |
| Graph insufficient (single-node subgraph) | Direct causal on Story subgraph (skip Graph filtering). |
| No anomalies detected but change event present | Create event-only Story. Run Graph with deploy node as seed. |

### Timing

| Layer | When triggered | Latency |
|-------|---------------|---------|
| Story | Real-time, per anomaly/change event | <100ms per event |
| Graph | When Story stabilizes (no new anomalies for 2-5 min) or on demand | 1-5 seconds |
| Causal | After Graph completes, if SCM available and Story severity ≥ threshold | 5-60 seconds |

## Story Construction Algorithm (Detail)

### What is a Story

A Story is an **incident container** — a group of related anomaly and change events that represent one coherent incident. Inspired by Datadog Watchdog stories ([source](https://www.datadoghq.com/blog/watchdog/), [source](https://www.datadoghq.com/blog/datadog-watchdog-automated-root-cause-analysis/)).

**Story = { id, T, seeds, anoms, events, bt_id, incident_subgraph }**

| Field | Type | Meaning |
|---|---|---|
| `id` | string | Unique story identifier |
| `T` | `[t_start, t_end]` | Incident time window (extends as new anomalies attach) |
| `seeds` | list of AnomalyEvent | Triggering anomalies (first events that created the Story) |
| `anoms` | list of AnomalyEvent | All anomalies clustered into this Story |
| `events` | list of ChangeEvent | Attached change events (deploys, config changes, infra failures) |
| `bt_id` | string? | The BT all anomalies share, if any. Set when the Story is BT-scoped; `None` for cross-BT or pure-USE Stories. |
| `incident_subgraph` | DiGraph | Slice of the [graph model](#graph-model). When `bt_id` is set, the slice is `bt_subgraph(bt_id)`; otherwise it is the 1-hop neighbourhood of the anomalous entities on the metric-bearing tier. USE anomalies (no `bt_id`) attach via the neutral `sim_bt = 0.5` rule and ride along whichever slice the Story already has. |

### Anomaly similarity function

Two anomaly events are considered related if they score high on a **weighted multi-dimensional similarity**:

`sim(Ai, Aj) = w_time · sim_time + w_topo · sim_topo + w_tags · sim_tags + w_metric · sim_metric`

| Component | Formula                                                           | Weight | What it means |
|-----------|-------------------------------------------------------------------|--------|---------------|
| `sim_time` | `exp(-\|Δt\| / τ)`, τ=600s | 0.4 | Exponential decay over time difference. τ=600s means anomalies 10 min apart have ~37% time similarity. Anomalies within ~2 min have >80%. |
| `sim_topo` | `1 / (1 + shortest_path(Ai.entity, Aj.entity))`                   | 0.3 | Inverse of graph distance. Adjacent services: 0.5; same service: 1.0; 3 hops away: 0.25. Computed on the metric-bearing tier of the [graph model](#graph-model) — BT/Step scaffolding is not on shortest paths. |
| `sim_tags` | Weighted Jaccard on `{env, region, cluster, BT}`                  | 0.2 | Tag overlap. Weights: env=0.4, region=0.3, cluster=0.2, BT=0.3. Same env+region+BT ≈ 0.9. |
| `sim_metric` | Family-compatibility lookup `_M` | 0.1 | Per-family table below; unlisted pairs default to 0.3. |

**Metric families** (`metric_family`): `latency` (latency-*, duration), `error` (error rate **and** `logs_error` log volume — same reliability symptom), `rate` (rate, workload — a *trigger*, not a fault), `use` (cpu, mem, disk, network), `availability` (availability drop **and** restarts — reliability/health, distinct from request-`error` rate and from `use` resource pressure). Family-compatibility `_M` (symmetric; unlisted → 0.3): latency↔latency 1.0, error↔error 1.0, availability↔availability 1.0, use↔use 0.8, latency↔error 0.7, latency↔use 0.7, availability↔error 0.8, availability↔latency 0.6, availability↔use 0.6, error↔use 0.5, rate↔rate 0.5, latency↔rate 0.4, error↔rate 0.4, use↔rate 0.3. Reference implementation: `code/notebooks/rca-case-study-bt.ipynb` cell A.1.

**Weights source**: reconstructed from Watchdog behavior descriptions and survey documents (see [survey: confirmed and reconstructed Watchdog behavior](../analysis/algorithms-survey-details.md#what-is-confirmed-vs-reconstructed)). Not published by Datadog. Tunable per deployment.

### Online clustering algorithm

Story construction runs in **streaming mode** — processes each anomaly event as it arrives:

1. **New anomaly `A_new` arrives** from detection layer
2. **For each active Story** (not yet closed): compute `max_sim = max(sim(A_new, anom) for anom in story.anoms)`
3. **If `max_sim ≥ θ`** (threshold, default 0.5): attach `A_new` to best-matching Story, update `t_end = max(t_end, A_new.time)`, recompute `incident_subgraph`
4. **If matches multiple Stories**: merge them (union of anomalies, events, subgraphs; `t_start = min`, `t_end = max`)
5. **If no match**: create new Story with `A_new` as seed
6. **Story closes** when no new anomaly attaches for `t_inactive` (default 60 min)

This is equivalent to **incremental connected-components on a similarity graph** where nodes are anomaly events and edges exist where `sim ≥ θ`. Connected component = one Story.

### Change event attachment

Change events (deploys, config changes, infra failures) are **not clustered** — they are **attached** to existing Stories:

- ChangeEvent `E` attaches to Story `S` if **both** conditions hold:
  - **Temporal**: `E.time ∈ [S.t_start - Δ_pre, S.t_end + Δ_post]` where `Δ_pre = 10 min`, `Δ_post = 5 min`
  - **Topological**: `E.entity ∈ {anom.entity for anom in S.anoms}` (event affects an anomalous entity)

Rationale for asymmetric window: deploys typically **precede** anomalies (cause before effect), so the pre-margin is larger.

### RCA output structure per Story

Following the Watchdog pattern ([source](https://www.datadoghq.com/blog/datadog-watchdog-automated-root-cause-analysis/)), each Story after Graph+Causal enrichment produces a **`Verdict`** whose contract surface is a list of up to three **`RootCauseCandidate`** entries — full schema in [entity-contracts.md#verdict](../contracts/entity-contracts.md#verdict). Each candidate carries `score` (the entity's own value in PPR's `visits_distribution`) and `perimeter_score` (`Σ visits_distribution` over the entity's parent service).

Drill-down artefacts — per-Service `perimeters` roll-up, full PPR runtime state, per-edge weight composition, story-clustering routing — live on [`Story.troubleshooting`](../contracts/entity-contracts.md#troubleshooting), not on the Verdict.

**Structural downstream constraint.** Error/latency propagate callee→caller (MicroHECL), so the highest-`perimeter_score` perimeter is often an *upstream aggregator* (the loudest victim), not the origin. The verdict therefore overrides the top-`score` pick with the **most-downstream failing perimeter**: the sink of the failing-call subgraph (call edges between entities carrying a non-trigger error/latency anomaly). Among structural sinks the one with the highest `perimeter_score` is chosen. `rate` is excluded (it is the trigger). This is `Verdict.from_ppr(root_cause_override=…)`; the perimeter list stays ranked by `perimeter_score` for drill-down. Precedent: RCAEval `BackgroundKnowledge` forbids edges into the user-facing node — a structural constraint on what may be a cause.

The Graph layer rolls per-node `visits_distribution` up to the parent Service to produce a **suspect perimeter list** (one row per Service, ranked by `perimeter_score`) with its directly-anomalous metric (if any) and the contributing child Operations as drill-down.

## BT Scoping (Graph Slice)

BT scoping is a slice operation on the [graph model](#graph-model). Story Builder sets `incident_subgraph = bt_subgraph(bt_id)` whenever the Story has a single `bt_id`; Graph RCA and Causal RCA inherit the slice automatically. The slice is just a narrower view of the same logical graph — no additional algorithm or data structure is introduced.

### Why scope to a BT?

| Problem with full-graph RCA | How BT scoping solves it |
|---|---|
| Large graph (100+ services) → PPR spreads visits across irrelevant nodes | BT slice has 5–15 services → focused ranking |
| Service-level metrics average across all transaction types → spikes in one BT masked | Per-(Operation × BT) RED metrics isolate the degraded flow |
| Causal model fitted on mixed traffic → weak causal mechanisms | Model fitted on per-(Operation × BT) data → tighter causal relationships |
| RCA result says "DB is root cause" but no business context | BT-scoped result says "DB is root cause of Checkout degradation, 85% of Checkout BTIs affected" |

### Graph RCA on the BT slice

**Input changes:**
- Graph: `bt_subgraph(bt_id)` instead of the full graph. PPR walks only the metric-bearing tier of the slice (Service + Operation nodes); BT and Step nodes are scaffolding (see [Edge kinds](#edge-kinds)).
- Metrics: per-(Operation × BT) RED metrics replace the cross-BT aggregate.
- Starting node: BT entry-point Service (parent service of the BT root step's operation) instead of the highest-impact SLO violation.

**Algorithm behaviour:**
- PPR runs identically — fewer nodes ⇒ faster convergence.
- Edge weights use BT-scoped correlations. Two services that "move together" within the Checkout flow may not correlate at all in aggregate metrics (because other BTs add noise).
- Deploy events remain as special nodes attached by entity overlap with the slice.

**What changes vs full-graph PPR:**
- Visit distribution concentrates on BT-relevant Services only — no leakage to unrelated services.
- Starting-node choice is unambiguous: BT entry point.
- Result: "within Checkout BT, Order-DB ranks #1 with 38% perimeter mass" (instead of "#2 with 30% in full topology").

### Causal RCA on the BT slice

**Input changes:**
- DAG: `bt_subgraph(bt_id)` slice (cycles broken by topological sort + edge removal). BT slices are often smaller and may already be acyclic.
- Metrics: per-(Operation × BT) history (2–4 weeks) for model fitting.
- Symptom variable: BT RED metric (e.g. Checkout error rate, Checkout p95 latency) instead of a generic service SLO.

**Algorithm behaviour:**
- DoWhy GCM accepts any user-provided DAG — no code changes needed to switch from the full graph to the BT slice.
- Causal mechanisms fitted on BT-specific data: `Checkout_PAY_lat = f(Checkout_DB_lat)` captures how DB latency causes Payment latency *specifically in the Checkout flow*. This is a tighter relationship than `PAY_lat = f(DB_lat)` fitted on all traffic.
- Shapley attribution answers the business question directly: "fixing Order-DB reduces Checkout error rate by 6.5 percentage points."

**Key advantage — BT as the natural unit of causal modelling:**
- A BT represents a well-defined causal chain: user request enters at Service A, flows through B, C, D, and returns. This is exactly what SCMs model.
- The unified graph mixes many causal chains (multiple BTs sharing Services). Fitting one SCM on mixed data conflates different causal mechanisms.
- Training separate causal models per BT aligns model structure with actual causal mechanisms. This is the proposal from step 1.4: "use Graph algorithm to handle dependencies as first step, but have Causal algorithm trained especially on business transactions."

### How Story interacts with BT

| Trigger | Story behaviour | Graph + Causal behaviour |
|---|---|---|
| All anomalies share a single `bt_id` (e.g. all in Checkout) | `Story.bt_id = "checkout"`, `incident_subgraph = bt_subgraph("checkout")`. | Graph + Causal run on the BT slice. Per-(Operation × BT) metrics drive the correlations. |
| Anomalies on Services participating in known BTs but no shared `bt_id` | `Story.bt_id = None`. `incident_subgraph` = 1-hop neighbourhood of anomalous entities on the metric-bearing tier; Story annotated with `affected_bts`. | Graph runs on the neighbourhood slice. Per-affected-BT impact computed post-hoc; optional parallel BT-scoped RCA run per affected BT. |
| Mixed BTs in the same Story | `sim_bt = 0` keeps cross-BT clusters from forming when other signals are weak; if anomalies merge anyway (strong topo + time match), the slice is the union and `bt_id = None`. | Graph runs on the unified slice; per-BT impact reported per affected BT. |

### Combined pipeline with BT scoping (three-layer)

```plantuml
@startuml
title Three-Layer BT-Scoped RCA Pipeline

start

:BT anomaly detected
(Checkout error rate 1% → 15%);

partition "Story Layer" #LightBlue {
  :Create Story S₁ with seed = Checkout BT anomaly;
  :Attach subsequent anomalies on CH, PAY, INV, DB
  (all share bt_id=checkout → sim_bt=1.0, high sim_topo);
  :Attach Deploy_DB event
  (within [t_start-10min, t_end+5min], entity=DB ∈ Checkout);
  :Story.bt_id = "checkout"
  incident_subgraph = bt_subgraph("checkout") (5 services);
}

partition "Graph Layer" #LightCoral {
  :PPR on metric-bearing slice of incident_subgraph;
  note right
    Per-(Op × BT) metrics for correlations
    Starting node = BT entry-point Service
    Deploy_DB as special node
    Result: top-K perimeters within Checkout
  end note
}

partition "Causal Layer" #LightGreen {
  :SCM on Checkout BT DAG;
  note right
    Model fitted on per-(Op × BT) history
    Symptom = Checkout error rate
    Deploy_DB as exogenous variable
    Shapley on top-K suspects
  end note
}

:RCA Verdict for Story S₁:
**Root cause**: Deploy_DB (bad index at 09:45)
**Critical failure**: DB latency spike (09:46)
**Impact**: 85% of Checkout BTIs affected;

stop
@enduml
```

### When to use each scoping mode

| Trigger | Story mode | RCA mode | Rationale |
|---|---|---|---|
| All anomalies share a single `bt_id` | BT-scoped Story (`Story.bt_id` set) | **BT-scoped** | Direct business impact, BT slice is the natural scope |
| Service anomalies span known BTs but with no shared `bt_id` | Neighbourhood Story, annotated with `affected_bts` | **BT-scoped** (per affected BT) | Run RCA on each affected BT slice independently |
| Anomalies on services with no BT membership | Neighbourhood Story | **Full-graph** | Fallback — no BT context available |
| Multiple BTs affected by the same root cause | Single merged Story (anomalies cluster via topology) | **BT-scoped** per BT, then **merge** | Each BT gets its own ranking; the merge identifies the shared root cause |

## Sample Stories (Input Fixtures for RCA)

The RCA Orchestrator consumes Story objects produced by Story Builder. Stories below are the fixtures used in tests, notebooks, and downstream design discussions. Full algorithmic walkthrough is in [story-builder.md §7-8](../architecture/story-builder.md#7-case-study---online-boutique-paymentservice-cpu-spike); the case-study notebook (planned) will replay these end-to-end.

### Sample 1 — Single-chain Story (paymentservice CPU spike)

```yaml
Story:
  id: "story-paymentservice-cpu-001"
  status: ACTIVE
  scope_type: SERVICE_SCOPED
  time_window: { t_start: "2026-04-29T09:45:00Z", t_end: "2026-04-29T09:49:00Z" }
  seed_ids: ["anom-paymentservice-cpu"]
  anomalies:
    - { id: "anom-paymentservice-cpu",      entity: { entity_id: "paymentservice",                      entity_type: service   }, metric: { metric_type: cpu,        value: 0.95,   prediction: 0.35,   lower: 0.20, upper: 0.55 } }
    - { id: "anom-paymentservice-lat",      entity: { entity_id: "paymentservice.server.Charge",        entity_type: operation }, metric: { metric_type: latency-90, value: 2500,   prediction: 80,     lower: 40,   upper: 150 } }
    - { id: "anom-checkoutservice-lat",     entity: { entity_id: "checkoutservice.server.PlaceOrder",   entity_type: operation }, metric: { metric_type: latency-90, value: 3200,   prediction: 150,    lower: 80,   upper: 250 } }
    - { id: "anom-checkoutservice-err",     entity: { entity_id: "checkoutservice.server.PlaceOrder",   entity_type: operation }, metric: { metric_type: error,      value: 0.18,   prediction: 0.005,  lower: 0.0,  upper: 0.02 } }
    - { id: "anom-frontend-checkout-lat",   entity: { entity_id: "frontend.client.PlaceOrder",          entity_type: operation }, metric: { metric_type: latency-90, value: 4500,   prediction: 200,    lower: 100,  upper: 350 } }
    - { id: "anom-bt-checkout-lat",         entity: { entity_id: "BT-Checkout",                         entity_type: bt        }, metric: { metric_type: latency-90, value: 5000,   prediction: 250,    lower: 150,  upper: 400, bt_id: "place-order" } }
  events:
    - { id: "deploy-pay-v2.3.1", entity: { entity_id: "paymentservice", entity_type: service }, event_type: DEPLOYMENT, severity: INFO, details: { version_to: "v2.3.1" }, timestamp: "2026-04-29T09:37:00Z" }
  affected_bts: ["place-order"]
  incident_subgraph:
    nodes:
      - { entity_id: "paymentservice",                            entity_type: service   }
      - { entity_id: "paymentservice.server.Charge",              entity_type: operation }
      - { entity_id: "checkoutservice",                           entity_type: service   }
      - { entity_id: "checkoutservice.server.PlaceOrder",         entity_type: operation }
      - { entity_id: "checkoutservice.client.Charge",             entity_type: operation }
      - { entity_id: "frontend",                                  entity_type: service   }
      - { entity_id: "frontend.client.PlaceOrder",                entity_type: operation }
      - { entity_id: "BT-Checkout",                               entity_type: bt        }
    edges:
      # call edges (cross-service)
      - { from: "frontend.client.PlaceOrder",        to: "checkoutservice.server.PlaceOrder", kind: call,        dependency_type: HTTP }
      - { from: "checkoutservice.client.Charge",     to: "paymentservice.server.Charge",      kind: call,        dependency_type: GRPC }
      # containment edges (Op → parent Service)
      - { from: "frontend.client.PlaceOrder",        to: "frontend",                           kind: containment }
      - { from: "checkoutservice.server.PlaceOrder", to: "checkoutservice",                    kind: containment }
      - { from: "checkoutservice.client.Charge",     to: "checkoutservice",                    kind: containment }
      - { from: "paymentservice.server.Charge",      to: "paymentservice",                     kind: containment }
```

Expected RCA verdict: root_cause = `paymentservice` (with `deploy-pay-v2.3.1` as evidence); critical_failure = `paymentservice` utilization anomaly (earliest in chain); impact = 1 BT (`place-order`).

### Sample 2 — BT-scoped Story (BT seed)

```yaml
Story:
  id: "story-bt-checkout-001"
  status: ACTIVE
  scope_type: BT_SCOPED
  time_window: { t_start: "2026-04-29T10:00:00Z", t_end: "2026-04-29T10:04:00Z" }
  seed_ids: ["anom-bt-checkout-err"]
  anomalies:
    - { id: "anom-bt-checkout-err", entity: { entity_id: "BT-Checkout", entity_type: BT }, metric: { metric_name: error_rate, current_value: 0.15, predicted_value: 0.005, predicted_lower: 0.0, predicted_upper: 0.02, bt_id: "place-order" } }
  events: []
  affected_bts: ["place-order"]
  # incident_subgraph: bt_subgraph("place-order") slice of the graph model (not duplicated here)
```

Expected RCA mode: BT-scoped (per [When to use each scoping mode](#when-to-use-each-scoping-mode)). The Orchestrator computes `bt_subgraph("place-order")` and runs Graph + Causal RCA on it; per-(Operation × BT) metrics drive the correlations.

### Sample 3 — Two parallel Stories

See [story-builder.md §8](../architecture/story-builder.md#8-two-parallel-stories---alignment-with-rca-case-study) for the full DB-deploy + cart-bug scenario. The Orchestrator processes both Stories independently and emits two separate verdicts.

## Graph RCA Algorithm Detail

Graph RCA is the primary problem this system solves. Single-metric anomalies are already detected upstream — what remains is **multi-metric correlation across topology edges** to attribute causality. Story already provides the scope; Graph RCA narrows suspects within it.

### Inputs

| Input | Source | Used for |
|-------|--------|----------|
| Story subgraph | Story Builder | Topology bounds for the algorithm |
| Anomaly scores per node | Story (from `AnomalyRaised` events) | Teleportation/seed weights |
| Incident-window metric history | metric storage (queryable from KMR) | Edge-weight correlation computation |
| Change events (deploys) | Story | Special graph nodes with timestamp-aligned edge weights |

### Edge-weight computation (the actual unsolved problem)

Edge weight on `A → B` (Operations or Services in Story subgraph) is computed from incident-window metric correlation. Edge kind matters — see [Edge semantics](#edge-semantics-on-the-metric-bearing-tier) for the rationale; the formulas are:

```
w_call(A→B)        = anomaly_score(B) · correlation(A, B, kind='call')
w_containment(A→B) = boost · anomaly_score(B) · corr_lead(A, B)
                     boost = λ_perim   if Service-USE *leads* Op-RED at lag>0
                           = 1.0       otherwise   (confounded same-time co-movement)
```

with `λ_perim ≈ 3.0`. Three refinements harden this against a workload-driven false positive (see [step 1.21](../../plan/step.1.21.rca-sharpening-on-real-dataset.md), test_app case study):

1. **Rate is a trigger, not a fault.** `anomaly_score` scales every `rate`/`workload` family anomaly by `RATE_TRIGGER_KAPPA ≈ 0.15`, so a request-rate surge neither seeds the PPR teleportation vector nor becomes a root-cause suspect; it stays visible as impact/context. Precedent: FChain/MicroHECL treat traffic as a distinct anomaly class — a workload surge *reveals* faults, it is not one.
2. **λ_perim is lag-gated.** The containment ×`λ_perim` boost is applied only when the Service's USE (cpu/mem) **leads** its Operation's symptom (latency/error) at a positive lag (`corr_lead` searches lags up to `USE_LEAD_MAX_LAG`, requiring `≥ USE_LEAD_MIN_SAMPLES` lead and `≥ USE_LEAD_MIN_CORR`). A traffic-confounded CPU↔error co-movement peaks at lag 0 and earns no boost; genuine resource saturation that drives latency keeps it. Precedent: RCAEval `BackgroundKnowledge` (cpu/mem are not free causal parents of latency) + MicroRCA (resource node scored by correlation with the symptom) + Granger-style lead testing.
3. **Workload excluded from containment pairs.** `correlation` on containment edges forbids `rate`/`workload` in the USE×RED pair set, so CPU/mem may couple only to the *symptom* (latency/error), never to *workload*.

`correlation` filters its candidate metric pairs by edge kind (Fix A):

| Edge kind                                    | Allowed metric pairs in `correlation`                                                   |
|----------------------------------------------|--------------------------------------------------------------------------------------------|
| **Containment** `Op → parent Service`        | **USE × RED** — Service's CPU/mem genuinely drives the Operation's RED                     |
| **Call** `caller.client.X → callee.server.X` | **RED × RED** — call latency depends on remote RED, not on remote USE                      |

Within each allowed pair set, the only pairs that propagate causally are computed (not Cartesian product):

| Common pair                              | Direction | Rationale                                                |
|------------------------------------------|-----------|----------------------------------------------------------|
| `latency(A) ↔ latency(B)` (RED×RED)      | symmetric | Latency propagates along call edges                      |
| `latency(A) → error(B)` (RED×RED)        | A → B     | Slow caller triggers timeouts on callee                  |
| `error(A) → error(B)` (RED×RED)          | A → B     | Cascading failure                                        |
| `cpu(Service) → latency(its Operation)` (USE×RED, containment-only) | Service → Op | Saturation slows down own operations |
| `mem(Service) → latency(its Operation)` (USE×RED, containment-only) | Service → Op | Memory pressure slows down own operations |

Cross-service `USE → RED` is **forbidden** — `cartservice.cpu` cannot directly cause `checkoutservice.server.PlaceOrder.latency-90`; their joint spike is explained by the call cascade, not direct coupling. This is the precise version of [RCAEval's regex `BackgroundKnowledge`](../../dependencies/rcaeval/RCAEval/graph_construction/pc.py) — the same intent, but enforced via edge-kind awareness so the legitimate same-service pair is preserved.

Correlation method options (RCAEval-compatible):
- **Pearson** on aligned 1-min buckets within Story window — fast, captures linear coupling
- **Granger causality** (RCAEval `granger_pagerank`) — captures lagged causality (X(t) explains Y(t+τ))
- **PC-discovery** edge tests (RCAEval `pc_pagerank`, `circa`) — independence testing produces directed edges

For the PoC: **Pearson on Story window** as baseline; **Granger** as upgrade when latency causation must be ordered.

#### Metric correlation & priority management

Correlation answers *"do A and B move together?"*; **priority management** answers *"given that many things move together during an incident, who is the cause and who is a bystander?"*. Both are required — correlation alone makes a workload surge look like a fault on every entity it touches (the test_app incident).

Every metric plays exactly one of three **roles**:

| Role | Metric families | Causal meaning | May be a root cause? |
|---|---|---|---|
| **Symptom** | `error`, `latency` (RED) | What the user feels; propagates **callee→caller** along call edges | Yes — at the *origin* of the propagation |
| **Resource** | `use` (cpu, mem), `availability` | Can cause a symptom **on its own service only** (containment) | Yes — only if it *leads* the symptom |
| **Trigger** | `rate`, `workload` | A workload change; *reveals* latent faults, is not one | **No** — context/impact only |

Priority is a four-rung ladder, applied in order; each rung removes a class of false positive:

1. **Trigger demotion.** `rate`/`workload` anomaly scores are scaled by `RATE_TRIGGER_KAPPA` and excluded from containment correlation pairs, so a request-rate surge neither seeds PPR nor becomes a suspect.
2. **Resource credibility.** A USE anomaly earns the `λ_perim` containment boost only when it is *significant* (above the detector noise floor) **and** *leads* its Operation's symptom at a positive lag. A traffic-confounded USE↔symptom co-movement peaks at lag 0 → no boost.
3. **Structural origin.** Among entities carrying a real symptom, the root cause is the **most-downstream** node of the failing call-subgraph (symptoms travel callee→caller), not the loudest upstream aggregator.
4. **Temporal tie-break.** Within one scrape interval arrival order is unknowable; the *critical failure* is anchored to the root cause's own symptom, never `min(timestamp)`.

```mermaid
flowchart TD
  ev["Anomaly events"]
  trig["Trigger demotion"]
  corr["Edge-kind correlation"]
  res["Resource credibility"]
  ppr["Personalized PageRank"]
  down["Structural origin"]
  crit["Temporal tie-break"]
  vdt["Verdict"]

  ev-->|classify metric role|trig
  trig-->|down-weighted scores|corr
  corr-->|per-edge coeff, lead lag|res
  res-->|edge-kind-gated weights|ppr
  ppr-->|pi per perimeter|down
  down-->|root-cause perimeter|crit
  crit-->|anchored symptom|vdt
```

**Case-study sample — test_app BT `view-subset`** ([private capture](../../data/sample-data/README.md#pre-existing-datasets) at `sample-data/test_app/hash_id/c2s`; full run in [rca-case-study-bt.ipynb](../../obsolete/rca-case-study-bt.ipynb)). The injected fault is throttling on the downstream provider `Jaeger API`; a request-rate surge is only the trigger.

| Entity | metric | ratio | raw score | role | priority outcome |
|---|---|---|---|---|---|
| `model-test` (service) | cpu | 1.97× | 0.50 | resource | USE↔error best lag = **0** (confounded by traffic) → **no λ_perim boost** (rung 2) |
| `model-test.server.POST …/characteristics/systems` | error | 3.40× | 0.58 | symptom | loudest, but has a failing callee downstream → **not** the origin (rung 3) |
| `Jaeger API.server.http POST` | error | 1.53× | 0.22 | symptom | **sink of the failing call-subgraph → root cause** (rung 3) |
| 21 operations | rate | ≈2× | ≈0.05 *(after κ)* | trigger | demoted, never a suspect (rung 1) |

Verdict: **root cause = `Jaeger API` / `Jaeger API.server.http POST` (error)**; critical failure anchored to the same operation (rung 4), not the earlier-arriving upstream noise.

**Contrast — `sample-data-bt`** (genuine `cartservice` CPU fault). There the `cartservice` USE *leads* its operations' latency at lag > 0 and is significant, so rung 2 *keeps* the `λ_perim` boost and the verdict is correctly **`cartservice` / `cpu`**. Identical code path, no dataset switch — only the data differs.

#### Model parameters

Every coefficient below is a **hand-tuned heuristic prior**, not a learned or theoretically-derived value (PoC maturity — see [Maturity & improvement axes](#maturity--improvement-axes)). Defaults are validated on `sample-data-bt` and `test_app/.../c2s`; treat them as a starting point, tune per deployment on historical incidents.

| Parameter | Where | Default | Role | Tuning sensitivity |
|---|---|---|---|---|
| `W_TIME, W_TOPO, W_BT, W_METRIC` | A.1 (cell 14) | 0.4 / 0.3 / 0.2 / 0.1 | Story-similarity component weights (sum = 1) | ↑`W_TOPO` when many concurrent independent incidents merge by time coincidence |
| `TAU` | A.1 | 600 s | `sim_time` exponential decay scale | ↑ for slow-burn (resource-exhaustion) incidents; ↓ for fast cascades |
| `THETA` | A.1 | 0.5 | Story clustering attach threshold | ↓ → fewer/larger Stories (risk: unrelated merged); ↑ → more/smaller (risk: one incident split) |
| `_M` matrix | A.1 | see table | Cross-family semantic-compatibility priors for `sim_metric` | Calibrated, not learned; unlisted pairs → 0.3 |
| `RATE_TRIGGER_KAPPA` | cell 0 | 0.15 | Multiplier on `rate`/`workload` anomaly score (trigger demotion, rung 1) | ↓ → stronger workload suppression; →1.0 disables the trigger principle |
| `LAMBDA_PERIM` | cell 25 | 3.0 | Containment-edge boost when USE credibly drives RED (rung 2) | ↑ over-favours service-USE roots; ↓ flattens perimeter roll-up |
| `USE_LEAD_MAX_LAG` | cell 0 | 5 samples | Lag-search depth for "USE leads RED" test | Bounded by incident-window length; ↑ costs compute, risks spurious far-lag corr |
| `USE_LEAD_MIN_SAMPLES` | cell 0 | 1 | Minimum positive lead to call USE causal (lag 0 = confounded) | 0 would re-admit confounded same-time USE↔symptom |
| `USE_LEAD_MIN_CORR` | cell 0 | 0.30 | Minimum lag-aligned \|r\| to trust the USE→RED lead | ↑ stricter (more USE faults demoted); dataset-sensitive |
| `ANOM_FLOOR` | cell 25 | 0.05 | Floor for `anomaly_score`; PPR teleport baseline | Keeps disconnected nodes reachable; rarely retuned |
| `N_MIN` | cell 25 | 10 | Min samples to trust a Pearson `r`; below → correlation neutralised (anomaly-only propagation) | Tied to scrape interval × window length |
| `RHO` | cell 29 | 0.15 | PPR restart (teleport-to-anomaly) probability | ↑ localises mass on seeds; ↓ spreads along topology |
| anomaly-score shape | formula | `1−exp(−ratio/3)` | Maps severity `ratio` → [0,1]; the `3` sets the knee | Fixed; documented in [Z-score and anomaly score usage](#z-score-and-anomaly-score-usage) |
| `_USE_SIGNIFICANCE` | `bt_visualization.py` | 0.1 | Min USE score to colour a service lane (visual only, not in the verdict) | Separates real USE faults from noise-floor cpu |
| `Z_THRESH` | cell 7 (compute mode only) | 2.5 | z-threshold for the **external** anomaly detector fallback | Out of RCA scope; unused when `external_anomalies: true` |

#### Maturity & improvement axes

The implementation is a **correct-on-tested-data PoC baseline**, not the final algorithm. Known gaps, roughly by leverage:

1. **Heuristic correlation, not causality.** `correlation` is `max|Pearson|` with a flat-lag scan; it is a proxy for causation. Upgrade path already scoped: RCAEval `granger_pagerank` / PCMCI for principled lagged causality, and the (not-yet-wired) Causal layer for counterfactual attribution — the `λ_perim` prior would then be replaced by a fitted SCM.
2. **Hand-tuned constants, two datasets.** Defaults are validated only on `sample-data-bt` and `c2s`; substep 1 (validate on `c1s`, `c2`) and broader RCAEval benchmarks are required to rule out overfitting. Thresholds (`USE_LEAD_MIN_CORR`, `N_MIN`, `_USE_SIGNIFICANCE`) are dataset-sensitive — auto-calibration from the baseline window (BARO RobustScorer style) would remove these knobs.
3. **Blanket rate κ.** A flat multiplier suppresses the trigger but discards workload information; regressing load out of RED (workload-normalised residuals) is more principled than a constant.
4. **Sub-minute ordering unresolved.** Within-minute simultaneity is *worked around* structurally (callee→caller direction), not solved; true ordering needs higher-resolution telemetry or trace-level happens-before.
5. **Similarity weights are reconstructed**, not learned (Watchdog behaviour description, not published) — candidates for supervised tuning on labelled incident history.

### Algorithm: Personalized PageRank (PPR)

PPR walks the **metric-bearing slice** of `incident_subgraph` — Services and Operations only. BT and Step nodes are scaffolding (see [Edge kinds](#edge-kinds)): they have no anomaly score and no metric series, so they cannot contribute to either factor in $w(A \to B) = \text{anomaly_score}(B) \cdot \text{correlation}(A, B)$. Excluding them avoids dead-end transitions while preserving BT scoping — the surviving Services and Operations are exactly those participating in the focus BT (when the Story is BT-scoped).

Once edge weights are set on the metric-bearing slice, PPR ranks suspects by visit share:

`π^(t+1) = (1-ρ) · T' · π^(t) + ρ · a_norm`

| Symbol | Meaning |
|---|---|
| `T'` | Column-normalized transition matrix from edge weights |
| `a_norm` | Normalized anomaly-score vector (teleportation distribution) |
| `ρ` | Restart probability (default 0.15) |
| `π` | Visit distribution; converges in 50–100 iterations |

Per-node $\pi$ is rolled up by perimeter (see [Service perimeter](#service-perimeter) and Fix C in [Edge semantics](#edge-semantics-on-the-metric-bearing-tier)):

$$\pi_{\text{perim}}(\text{svc}) \;=\; \pi(\text{svc}) + \sum_{\text{Op}\,\in\,\text{perim}(\text{svc})} \pi(\text{Op})$$

so the final ranking is a list of perimeters (one row per Service), not a list of individual nodes. Top-K (K=3–5) by perimeter mass is the suspect list passed to Causal RCA.

### Change events as graph nodes

Deploy / config-change / infra-failure events are added as special nodes in the subgraph:

- Edge from change event to affected entity weighted by **timestamp alignment**: high (0.9–1.0) when anomaly starts 5–30 min after the event; low (0.0–0.2) otherwise.
- Anomaly score for the change-event node is fixed (default 0.9) — no metric data, but high prior.
- This handles deploys without training data — pure timestamp logic.

## RCA Module Structure (RCAEval-aligned)

The RCA module wraps [RCAEval](../analysis/rcaeval/rcaeval.md) implementations rather than reimplementing algorithms (see [algorithms.md](../analysis/rcaeval/algorithms.md) for the full RCAEval catalog).

### Algorithm families and chosen RCAEval methods

| Family | RCAEval method | Used for | Choice rationale |
|--------|---------------|----------|------------------|
| **Graph (primary)** | `pc_pagerank` | PC-discovery + PageRank centrality | Directed edges from independence tests; baseline for the Graph layer |
| **Graph (lagged)** | `granger_pagerank` | Granger causality + PageRank | Adds temporal ordering — needed when latency cascades have measurable lag |
| **Graph (hybrid)** | `circa` | PC + Random Hypothesis Testing | Strong baseline in RCAEval evaluations; useful as fallback |
| **Graph (multimodal)** | `cloudranger` | Trace-derived call graph + PCMCI | Use when traces are richer than topology metadata |
| **Causal (secondary)** | `causalrca` | NN-learned DAG with mask | Used on top-K suspects from Graph layer for Shapley attribution |
| **Metric baseline** | `baro` | Per-metric ranking | Sanity check; bypasses graph entirely |

`n-sigma`, `mscred`, `run`, `torai`, `tracerca` are not part of the primary path. They remain available as RCAEval baselines for evaluation.

### Wrapping interface

```plantuml
@startuml
title RCA Module - RCAEval Wrapping

interface RcaMethod {
  +run(story_subgraph, metrics, anomaly_scores, change_events) : RankedSuspects
}

class GraphRcaWrapper {
  -method: enum { PC_PAGERANK, GRANGER_PAGERANK, CIRCA, CLOUDRANGER }
  +run(...)
}

class CausalRcaWrapper {
  -method: enum { CAUSALRCA }
  +run(top_k_suspects, history_window)
}

class RcaOrchestrator {
  -graph: GraphRcaWrapper
  -causal: CausalRcaWrapper
  +process(story) : RcaVerdict
}

GraphRcaWrapper ..|> RcaMethod
CausalRcaWrapper ..|> RcaMethod
RcaOrchestrator o-> GraphRcaWrapper
RcaOrchestrator o-> CausalRcaWrapper

GraphRcaWrapper ..> "RCAEval.e2e.pc_pagerank/granger_pagerank/circa/cloudranger" : delegate
CausalRcaWrapper ..> "RCAEval.e2e.causalrca" : delegate
@enduml
```

### Adapter responsibilities

The wrapper layer (not RCAEval) handles:
- Converting `Story.incident_subgraph` (NetworkX DiGraph from our topology) into RCAEval input format (metric DataFrame columns named `<service>_<metric>`)
- Slicing metric history to Story time window for incident-period analysis and to a 2–4 week pre-window for Causal model fitting
- Translating change events into either special graph nodes (Graph layer) or exogenous binary time-series (Causal layer)
- Mapping RCAEval `ranks` output back to `Operation` / `Service` identifiers
- Combining Graph and Causal scores: `score_i = w_causal · shapley_i + w_graph · ppr_i` (default `w_causal=0.6`, `w_graph=0.4`)

## Candidate Mapping (Extended)

Which project candidates use which algorithm family, and their temporal/event/BT capabilities. (Service+Operation granularity is assumed as upstream input — not evaluated here.)

| Candidate              | Story/Correlation | Graph-based RCA | Causal RCA            | Temporal         | Events         | BT Support     | Notes |
|------------------------|--------------------|-----------------|-----------------------|------------------|----------------|----------------|-------|
| **Datadog Watchdog**   | ✅ Stories          | ✅ Primary       | ❌                     | ⚠️ Implicit      | ✅ Overlays     | ⚠️ Per-resource | Per-resource anomaly detection. [source](https://docs.datadoghq.com/watchdog/alerts/) |
| **Dynatrace Davis AI** | ✅ Problems         | ✅ Primary       | ❌                     | ⚠️ Implicit      | ✅ Overlays     | ✅ Key Requests | Per-request baselining. [source](https://docs.dynatrace.com/docs/discover-dynatrace/platform/davis-ai/anomaly-detection) |
| **Apache SkyWalking**  | ⚠️ Alarm grouping   | ✅ (topology)    | ❌                     | ⚠️ Implicit      | ✅ Event API    | ⚠️ Topo-only    | OSS reference for service+endpoint topology. [source](https://skywalking.apache.org/docs/main/v8.5.0/en/concepts-and-designs/scope-definitions/) |
| **Coroot**             | ⚠️ Alert grouping   | ✅ (service map) | ❌                     | ⚠️ SLO burn-rate | ✅ Overlays     | ❌              | Service-level SLOs. [source](https://docs.coroot.com/tracing/overview/) |
| **MicroHECL**          | ⚠️ Anomalous subgraph | ✅ Primary    | ❌                     | ⚠️ Implicit      | ❓ Unknown      | ❌              | Service call graph + anomalous subgraph extraction. [source](https://arxiv.org/abs/2103.01782) |
| **MicroRCA**           | ⚠️ Birch clustering | ✅ Primary      | ❌                     | ⚠️ Implicit      | ❌ No           | ❌ (adaptable)  | Service+host graph + Birch-based grouping. [source](https://inria.hal.science/hal-02441640/file/main.pdf) |
| **DoWhy GCM**          | ❌                  | ❌              | ✅ Primary             | ❌ Static         | ✅ Exogenous    | ❌ (adaptable)  | Accepts any DAG. [source](https://www.pywhy.org/dowhy/) |
| **PyRCA**              | ❌                  | ✅ (RW-based)   | ✅ (PC/LiNGAM/Granger) | ✅ Granger        | ⚠️ Via Granger | ❌ (adaptable)  | Accepts any metric set. |
| **RCAEval**            | ❌                  | ✅ Primary (`pc_pagerank`, `granger_pagerank`, `circa`) | ✅ (`causalrca`)         | ✅ Granger        | ⚠️ Dataset-dep | ❌              | **Chosen Graph & Causal provider.** [source](https://arxiv.org/abs/2412.17015) |
| **RUN**                | ❌                  | ✅ PPR          | ✅ Neural Granger      | ✅ Explicit       | ✅ Via temporal | ❌ (adaptable)  | Available as upgrade for lagged causality. |
| **BARO**               | ❌                  | ❌              | ❌                     | ✅ Time-series    | ❌ No           | ❌ (adaptable)  | Used as graph-free baseline / sanity check. |
| **CausalRCA**          | ❌                  | ❌              | ✅ Primary             | ⚠️ Unknown       | ❓ Unknown      | ❓ Unknown      | RCAEval implementation chosen for Causal layer. |
| **TraceRCA**           | ❌                  | ✅ Primary      | ❌                     | ⚠️ Implicit      | ❓ Unknown      | ⚠️ Trace-level  | Trace-derived ranking. [source](https://github.com/NetManAIOps/TraceRCA) |

**Observations**:
- Only **commercial tools** (Watchdog, Davis AI) have full Story/Problem correlation. This is a key differentiation vs. open-source — Story Builder (this project) closes the gap.
- **MicroHECL and MicroRCA** have partial equivalents: anomalous subgraph construction. These serve as templates for the Story Builder logic.
- **All open-source RCA libraries** (DoWhy, PyRCA, RCAEval, RUN, BARO) assume incident scope is pre-defined. Story Builder feeds them the scope.
- **RCAEval is the chosen Graph & Causal provider** (Change 5 in [step.1.17](../../plan/step.1.17.story-builder-and-rca-update.md)). The RCA module wraps RCAEval implementations rather than reimplementing — see [RCA Module Structure](#rca-module-structure-rcaeval-aligned).
- **Service+Operation granularity is supplied by upstream**, so cross-tool comparison on clustering is no longer relevant for our design.

## Practical Considerations

### Metric selection
- RED metrics on Operations (`rate`, `error`, `latency-50`, `latency-90`); USE metrics on Services (`cpu`, `mem`) — see [Service + Operation Granularity](#graph-model).
- Per-Operation and per-(Operation × BT) RED metrics are both available from upstream.
- 5-10 metrics per Service is sufficient for PoC; use the per-edge-kind metric pair matrix from [Edge-weight computation](#edge-weight-computation-the-actual-unsolved-problem) to pick correlation pairs.

### Rare anomalies
- Train causal models on **normal data only** (plenty available).
- During incident: compare observed vs. "what normal would predict."
- Fallback to graph-based method when causal model is unavailable.

### Z-score and anomaly score usage

**Z-score is used ONLY in the external `anomaly-processor` for detection, NOT inside the RCA system.**

| Component | Uses z-score? | Normalizes? | What is used instead |
|-----------|---------------|-------------|---------------------|
| **Anomaly Detection** (external) | ✅ Yes, for detection | ❌ No (threshold Z_THRESH ≈ 2.5) | — |
| **Anomaly Detection** (visualization) | ✅ Yes, for plots | ❌ No (raw z-score) | — |
| **Story Builder** | ❌ No | — | `sim_time`, `sim_topo`, `sim_tags`, `sim_metric` |
| **Graph RCA — anomaly_score** | ❌ No | — | `1 - exp(-ratio/3)` where `ratio = value / baseline_mean` |
| **Graph RCA — correlation** | ❌ No | — | Pearson correlation on raw metrics |
| **Graph RCA — PPR** | ❌ No | — | anomaly_score (ratio-based) for restart vector |
| **Causal RCA** | ❌ No | — | SCM/Shapley on raw metrics |

**Anomaly score formula (used in Graph RCA):**

```python
ANOM_FLOOR = 0.05

RATE_TRIGGER_KAPPA = 0.15

def anomaly_score(entity):
    ss = []
    for a in STORY['anomalies']:
        if a['entity'] != entity:
            continue
        s = max(ANOM_FLOOR, 1 - math.exp(-a['ratio'] / 3))
        if metric_family(a['metric_type']) == 'rate':
            s *= RATE_TRIGGER_KAPPA          # rate is a trigger, not a fault
        ss.append(s)
    return ANOM_FLOOR if not ss else max(ANOM_FLOOR, max(ss))
```

where `ratio = current_value / baseline_mean` (e.g., 2.87x for cartservice_cpu). Rate/workload anomalies are scaled by `RATE_TRIGGER_KAPPA` so a request-rate surge collapses to `ANOM_FLOOR` and cannot dominate the teleportation vector or the ranking (see [Edge-weight computation](#edge-weight-computation-the-actual-unsolved-problem)).

**Why this formula:**
- `ratio = 1.0` (normal) → `score ≈ 0.28`
- `ratio = 3.0` (anomaly) → `score ≈ 0.63`
- `ratio = 5.0` (strong anomaly) → `score ≈ 0.81`
- `ratio → ∞` → `score → 1.0`

**Edge weight computation:**
```python
w(A → B) = anomaly_score(B) × correlation(A, B)
```

where `correlation(A, B) = max(|Pearson r|)` over all metric pairs in the incident window (computed on **raw metrics**, not z-score normalized).

**Documentation note:** Some documentation mentions "normalization to 0-1 range" as a conceptual example for readers. The actual implementation uses the ratio-based formula above, not z-score normalization.

### Correlation computation
- **Which pairs**: Compute only on edges that exist in service topology (from traces). Not Cartesian join of all metrics.
- **Common patterns**: Duration↔Duration (latency propagates), Duration→Errors (timeouts cause errors), Errors↔Errors. Rate usually independent.
- **Typical scale**: 3-5 correlation pairs per service edge, not 3×3=9.
- **Timing**:
  - Incident window (5-15 min) for graph method edge weights — failures amplify correlations.
  - Historical baseline (1-2 hours or more) for causal model training.
  - Hybrid: together(A,B) = incident_correlation × historical_correlation.

### Rare events (deploys) without training data
Deploys cause problems in ~1% of cases — not enough statistical data to train models. Solutions:

**Graph-based (recommended for PoC)**:
- Add deploy as special node with fixed high anomaly score (0.9).
- Timestamp heuristic for edge weight: Deploy_DB → DB gets high correlation (0.9-1.0) if DB anomaly starts 5-30 min after deploy, low (0.0-0.2) otherwise.
- No training needed — pure timestamp alignment logic.

**Causal (if required)**:
- Domain knowledge: manually specify deploy penalty coefficient in equations (e.g., +50ms) instead of learning from data.
- Synthetic data: Chaos Engineering in staging to generate labeled deploy-fault examples.
- Transfer learning: use deploy-impact statistics from similar systems.

**Hybrid (recommended)**:
- Graph flags deploy via timing → SRE reviews → builds evidence database over time.
- Causal uses fixed prior for deploy impact, updates as evidence accumulates.

### Starting point selection
When multiple anomalies detected, pick symptom node by priority:
1. Highest business impact (SLO/SLI violation).
2. Most upstream (entry point in topology).
3. Highest anomaly score (z-score).
4. Fallback: parallel RCA from top 2-3 symptoms, merge rankings.

Story layer refines and extends these base considerations:

### Story similarity tuning

- **Threshold θ**: Controls granularity. Lower θ (0.3) → fewer, larger Stories (risk: unrelated anomalies merged). Higher θ (0.7) → more, smaller Stories (risk: one incident splits into multiple Stories). Default 0.5 is a starting point; tune on historical incidents.
- **Time scale τ**: Controls how fast temporal similarity decays. τ=600s (10 min) works for cascading failures that propagate within minutes. For slow-burn issues (resource exhaustion over hours), increase τ.
- **Weight balance**: The default `w_time=0.4, w_topo=0.3, w_tags=0.2, w_metric=0.1` prioritizes temporal proximity. In environments with many independent concurrent incidents, increase `w_topo` to avoid merging unrelated temporal coincidences.

### Story → Graph handoff: starting point selection

The starting point selection rules above are now informed by Story:
1. **Story seeds** are the natural PPR starting points (they triggered the Story creation)
2. If Story seed is a BT anomaly → starting node = BT entry point (as per BT-scoped rules)
3. If Story has multiple seeds → parallel RCA from top 2-3 seeds, merge rankings (seeds are well-defined by Story, not guessed)

### Story deduplication and noise

- **Anomaly flapping**: If a metric oscillates around the threshold, it may produce rapid on/off anomaly events. Apply debounce (e.g., require 2 consecutive anomaly events within 1 min to trigger Story attachment).
- **Overlapping Stories**: If two Stories share >50% of entities, consider merging them. This handles cases where similarity threshold is too high and splits one incident.
- **Story expiration**: Stories that receive no new events for `t_inactive` (default 60 min) are closed. Closed Stories with no RCA results (e.g., brief transient anomalies that self-resolved) are archived without RCA execution.

### Event attachment edge cases

- **Deploy without subsequent anomaly**: Deploy event cannot attach to a Story (no anomaly entities to match). Optionally: create an event-only Story if anomalies appear within `Δ_pre` window after the deploy. This enables proactive "deploy health check" mode.
- **Deploy affecting multiple services**: If a deploy targets a shared library/infra (e.g., Kubernetes cluster upgrade), its entity field should reflect all affected services. Multiple Stories may attach the same event.

## Key Takeaway (Updated)

- **Scope of this system**: multi-metric **correlation**, scoping, and attribution. Single-metric anomaly detection and Operation clustering are external inputs (see [Input Assumptions](#input-assumptions)).
- **Story-based correlation** fills the critical gap between anomaly detection and RCA: it provides automated incident scoping. Only commercial tools (Watchdog, Davis AI) have this today. Open-source RCA libraries assume incidents are pre-defined — Story Builder closes that gap.
- **Three-layer pipeline** (Story → Graph → Causal):
  - **Story**: real-time clustering of `AnomalyRaised` / `AnomalyNormalized` / `ChangeEvent` into incidents. Provides scope for all downstream analysis.
  - **Graph**: PPR with edge weights from multi-metric correlation across topology edges. Edge weights are non-uniform — containment edges use USE×RED pairs and a `λ_perim` boost; call edges use RED×RED only — see [Edge semantics](#edge-semantics-on-the-metric-bearing-tier). Verdict is rolled up to a perimeter-aggregated ranking (Fix C).
  - **Causal**: counterfactual attribution on top-K suspects.
- **RCAEval is the chosen algorithm provider** for both Graph (`pc_pagerank`, `granger_pagerank`, `circa`, `cloudranger`) and Causal (`causalrca`). The RCA module wraps RCAEval rather than reimplementing — see [RCA Module Structure](#rca-module-structure-rcaeval-aligned).
- **BT scoping** is orthogonal to all three layers — when all anomalies share a `bt_id`, `Story.incident_subgraph = bt_subgraph(bt_id)` (a slice of the [graph model](#graph-model)) and the same pipeline runs on the smaller scope.
- For the PoC: build Story Builder (reference: MicroHECL/MicroRCA anomalous subgraph logic + custom temporal/event clustering); wrap RCAEval `pc_pagerank` as the primary Graph layer; wrap RCAEval `causalrca` as Causal layer on top-K suspects.

---

## Recommended Pipeline for PoC

```plantuml
@startuml
start

:Phase 1: Event Ingestion & Scoping
----
Story Builder consumes:
• AnomalyRaised / AnomalyNormalized (from anomaly-processor)
• ChangeEvent (from CI/CD, config mgmt)
Similarity-based online clustering:
• sim = 0.4·time + 0.3·topo + 0.2·bt + 0.1·metric
• Connected components → Stories
• Attach change events by temporal+entity overlap
Output: Story{time_window, anomalies, events, incident_subgraph};

:Phase 2: Graph RCA (Fast Scan, RCAEval-wrapped)
----
RCAEval pc_pagerank (default) / granger_pagerank (lagged):
• Edge weights: cross-Operation metric correlation on Story subgraph (edge-kind aware: USE×RED for containment with λ_perim boost; RED×RED for calls)
• Deploy events as special nodes (score=0.9, timestamp-aligned edges)
• Teleportation to anomalous nodes (ρ=0.15)
Output: Ranked suspects (top-K=3-5);

:Phase 3: Causal RCA (Precise Attribution)
----
RCAEval causalrca on Story DAG
• Run only on top-K suspects from Graph layer
• Fit causal mechanisms from 2-4 week normal data
• Shapley attribution
Output: {entity: attribution_score, explanation};

:Phase 4: Output
----
Combined ranking: w_causal·shapley + w_graph·ppr
RCA Verdict: (root_cause, critical_failure, impact);

stop
@enduml
```

**Key decisions:**
1. **Story Construction** — groups anomalies, defines RCA scope, attaches change events
2. **Graph first (RCAEval pc_pagerank)** — fast (seconds), handles DCG, narrows suspects via cross-Operation correlation (edge-kind aware)
3. **Causal second (RCAEval causalrca)** — Shapley attribution, slower but precise, runs only on top-K
4. **BT scoping** — when all anomalies share a `bt_id`, `bt_subgraph(bt_id)` drives all layers

---

## Implementation Prompt for Future Work

When implementing RCA algorithms for the PoC, use the following context:

**Test application:** Online Boutique from RCAEval (see [rcaeval.md](../analysis/rcaeval/rcaeval.md) §1.3). 12 microservices that form an e-commerce platform. RCAEval ships labeled fault scenarios and telemetry datasets that can be replayed against the pipeline.

**Entity model (input from upstream):** Operations arrive pre-identified. Each Operation = `(service, kind, operation_name)`, entity_id `{svc}.{kind}.{op}`. RED metrics per Operation; USE metrics per Service. Operation-to-Operation edges (calls) plus Operation-to-Service edges (containment) in topology graph. Per-(Operation × BT) RED metrics also available.

**Anomaly events (input from upstream):** `AnomalyRaised` and `AnomalyNormalized` from external `anomaly-processor`. Payload: `current_value`, `predicted_value`, `predicted_lower/upper`, optional `metric_window`. No continuous metric stream from anomaly-processor.

**Pipeline:**
1. **Story Construction:** Similarity-based online clustering. NormalizedEvent arrives → compute `sim(event, existing_stories)` using temporal (exp decay, τ=10min), topological (1/(1+distance)), bt (match), metric-type (correlation matrix) dimensions. Weights: `[0.4, 0.3, 0.2, 0.1]`. Threshold θ=0.5. Attach change events if within `[t_start-10min, t_end+5min]` and entity overlap. See [story-builder.md](../architecture/story-builder.md) for details.

2. **Graph RCA (RCAEval-wrapped):** On Story subgraph, compute edge weights from incident-window cross-Operation correlation (Pearson default; Granger when lag matters). Filter metric pairs by edge kind: USE×RED for containment (with `λ_perim ≈ 3.0` boost), RED×RED for calls — see [Edge semantics](#edge-semantics-on-the-metric-bearing-tier). Add change-event nodes with fixed score=0.9 and timestamp-aligned edges. Delegate ranking to RCAEval `pc_pagerank` (default) or `granger_pagerank` (lagged). Roll up scores to perimeter-level (Fix C) and return top-K perimeters.

3. **Causal RCA (RCAEval-wrapped):** Convert Story DAG (break cycles via topological sort + edge removal). Fit on 2-4 week normal data for top-K=3 perimeters from Graph. Delegate to RCAEval `causalrca`; map ranks back to Operation/Service IDs. Change events as exogenous binary time-series.

4. **Combined ranking:** `score_i = 0.6·causal_i + 0.4·graph_i`. Top-1 = root cause. Earliest anomaly in Story = critical failure.

**Success criteria (from requirements.md):** ≥2/3 algorithms rank true root cause in top-2 for ≥4/5 scenarios. Algorithms: `pc_pagerank`, `causalrca`, `baro` (graph-free baseline).

**Libraries:** RCAEval (Graph + Causal), NetworkX (graphs), pandas (time-series alignment), scikit-learn (correlation utilities).

**Constraints:** No LLM usage (deterministic only). No GNN (requires labeled data). CPU-only (no GPU). NetworkX in-memory topology + ClickHouse telemetry. Prometheus-compatible metrics.

**BT scoping:** If all anomalies share a `bt_id`, Story Builder sets `Story.bt_id` and `incident_subgraph = bt_subgraph(bt_id)` (slice of the [graph model](#graph-model)). Use per-(Operation × BT) metrics. BT entry-point Service = PPR starting node. PPR walks only the metric-bearing slice (Service + Operation); BT/Step scaffolding is excluded — see [Edge kinds](#edge-kinds).

**Timeline:** Story Builder + RCAEval Graph wrapper first (Weeks 1-2). Causal wrapper (Weeks 3-4). BARO baseline (Week 5).

---

## Key Findings Summary

1. **Industry consensus:** All production systems use deterministic algorithmic RCA (Graph/Causal), with LLM only for post-processing (summarization, remediation). LLM not required for PoC.

2. **System scope:** Single-metric anomaly detection and Operation clustering are external inputs. The RCA system focuses on **multi-metric correlation**, scoping (Story Builder), and attribution (Graph + Causal RCA).

3. **Story Construction is the missing layer:** Graph and Causal RCA assume incident scope is pre-defined. Story groups anomalies, attaches events, defines subgraph. Watchdog's similarity-based clustering is the reference model.

4. **Hybrid Graph+Causal is best practice:** Graph (PPR) narrows suspects in seconds. Causal (SCM+Shapley) provides precise attribution on top-K. Neither alone is sufficient.

5. **BT scoping is the natural unit:** `bt_subgraph(bt_id)` slices align with actual causal chains. Per-(Operation × BT) metrics have tighter causal relationships than service-level aggregates. Both Graph and Causal benefit from BT scope.

6. **Deploy events are the strongest signal:** Timestamp correlation (anomaly starts 5-30min after deploy) provides near-certain causality. Graph layer adds deploy nodes with boosted scores. Causal layer models as exogenous variables.

7. **Log-based RCA complements metric-based:** Template mining (Drain) reduces logs to patterns. Frequency-based anomaly detection on patterns. Granger causality on log time series discovers missing topology. Integration via cross-signal correlation.

8. **Complexity vs accuracy tradeoff:** PPR (O(V+E), seconds) → BARO (O(V²), seconds) → SCM+Shapley (O(2ⁿ) exact, minutes). Fast methods for real-time, slow methods for post-incident analysis.

9. **Data requirements vary:** Graph needs incident-window only. Causal needs 2-4 weeks normal data for model fitting. Story needs `AnomalyRaised`/`AnomalyNormalized` event stream. Logs need template registry from normal operation.

10. **Open-source gaps:** No end-to-end system exists with Story Builder + Graph + Causal + BT scoping that consumes pre-identified Service+Operation inputs with edge-kind-aware correlation. Dynatrace (commercial) is closest. Our PoC fills this gap by composing Story Builder on top of RCAEval algorithms with the non-uniform-edge enhancements (Fix A/B/C — see [edge semantics case study](service-operation-edge-semantics-case-study.md)).
