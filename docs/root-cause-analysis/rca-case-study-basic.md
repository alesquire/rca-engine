# Graph RCA on `basic-errors`: A Worked Case Study

<!-- TOC -->
* [Graph RCA on `basic-errors`: A Worked Case Study](#graph-rca-on-basic-errors-a-worked-case-study)
  * [Why this document exists](#why-this-document-exists)
  * [1. The Incident](#1-the-incident)
    * [1.1 System topology](#11-system-topology)
    * [1.2 Metrics catalog (KMR)](#12-metrics-catalog-kmr)
    * [1.3 What happened](#13-what-happened)
    * [1.4 Anomaly events (given input)](#14-anomaly-events-given-input)
    * [1.5 Story (one Story scoped to bt1)](#15-story-one-story-scoped-to-bt1)
  * [2. The graph used for RCA](#2-the-graph-used-for-rca)
    * [2.1 Full topology — four layers](#21-full-topology--four-layers)
    * [2.2 The PPR graph — what the ant actually walks](#22-the-ppr-graph--what-the-ant-actually-walks)
    * [2.3 Why steps replace operations in BT-scoped Stories](#23-why-steps-replace-operations-in-bt-scoped-stories)
  * [3. Graph-based RCA (the "ant game")](#3-graph-based-rca-the-ant-game)
    * [3.1 Core idea](#31-core-idea)
    * [3.2 Step 1 — edge weights](#32-step-1--edge-weights)
      * [3.2.1 The correlation window](#321-the-correlation-window)
      * [3.2.2 anomaly_score per node](#322-anomaly_score-per-node)
      * [3.2.3 What gets correlated? (per-link, not per-anomaly)](#323-what-gets-correlated-per-link-not-per-anomaly)
      * [3.2.4 Eligibility rules: which pairs enter the pool](#324-eligibility-rules-which-pairs-enter-the-pool)
      * [3.2.6 Numerical edge weights for `basic-errors`](#326-numerical-edge-weights-for-basic-errors)
    * [3.3 Step 2 — normalize to choice probabilities](#33-step-2--normalize-to-choice-probabilities)
    * [3.4 Step 3 — Personalized PageRank](#34-step-3--personalized-pagerank)
    * [3.5 Step 4 — read the ranking and verdict](#35-step-4--read-the-ranking-and-verdict)
  * [4. Discussion — what this dataset can and cannot exercise](#4-discussion--what-this-dataset-can-and-cannot-exercise)
    * [4.1 Step-function errors and the stuck-anomalous fallback](#41-step-function-errors-and-the-stuck-anomalous-fallback)
    * [4.2 Baseline latency is small-but-non-zero signal](#42-baseline-latency-is-small-but-non-zero-signal)
    * [4.3 Containment edges are inert here](#43-containment-edges-are-inert-here)
    * [4.4 What the dataset still cannot exercise](#44-what-the-dataset-still-cannot-exercise)
<!-- TOC -->

## Why this document exists

[rca-case-study.md](../../obsolete/rca-case-study.md) walks the full RCA pipeline on a fictional 5-service Online Boutique incident. This document is the same theory, applied to the **smallest concrete dataset we control end-to-end** — [`sample-data/basic-errors`](../../data/sample-data/basic-errors). The point is to reason about the algorithm with every number traceable to a CSV on disk.

Out of scope (intentionally):
* **Anomaly detection** — anomaly events are already in `anomaly_events/`. We start from them.
* **Causal RCA** — Part 2 of the parent document. Not addressed here.
* **Endpoint Clustering** — Part 0a of the parent document. The clustering choices are pre-baked into the dataset's topology and KMR.

The focus is **Part 1: Graph-based RCA** — the topology graph used for correlation, the edge-weight formula, Personalized PageRank, and the resulting ranking.

## 1. The Incident

### 1.1 System topology

Two microservices `A` and `B`. Each carries four operations: `server1`, `server2`, `client1`, `client2`. Cross-service calls form two independent chains:

* `A.client.client1 → B.server.server1`
* `A.client.client2 → B.server.server2`

Two Business Transactions are defined on top, each tracing one of the chains end-to-end:

| BT  | Step | Operation | Parent |
|-----|------|-----------|--------|
| bt1 | S1   | A.server.server1 | — |
| bt1 | S2   | A.client.client1 | S1 |
| bt1 | S3   | B.server.server1 | S2 |
| bt1 | S4   | B.client.client1 | S3 |
| bt2 | S1   | A.server.server2 | — |
| bt2 | S2   | A.client.client2 | S1 |
| bt2 | S3   | B.server.server2 | S2 |
| bt2 | S4   | B.client.client2 | S3 |

This case study runs Graph RCA on **bt1**. bt2 stays silent (no anomalies fire on it) and is ignored.

### 1.2 Metrics catalog (KMR)

Per-operation RED metrics (rate, error, latency-50, latency-90) are BT-scoped — each `(operation, BT, step)` triple owns one column of each type. Per-service USE metric is `availability`. Totals for the dataset:

| Tier | Metric types | Where | Count |
|---|---|---|---|
| RED | rate, error, latency-50, latency-90 | one column per BT-step | 8 steps × 4 = **32** |
| USE | availability | one column per service | 2 services × 1 = **2** |

34 timeseries; 61 samples each (30-min window, 30 s step). `first_incident_time` is at the 15-minute mark.

### 1.3 What happened

A fault appears on `B.server.server1` and is observed via the **`error` metric** at three steps of bt1:

* `S3` = B.server.server1 (the actual root)
* `S2` = A.client.client1 (caller of S3 — error propagates upstream)
* `S1` = A.server.server1 (caller of S2 — error propagates again)

Step `S4` = B.client.client1 is **downstream** of the fault and is unaffected.

Ground truth — from [config.yaml](../../data/sample-data/basic-errors/config.yaml):

```yaml
rca:
  service_id:   service.microservice.basic.B
  operation_id: operation.microservice.basic.B.server.server1
  metric_id:    ...B.server.server1...error
```

So the algorithm must point at **service B / operation B.server.server1 / metric error**.

### 1.4 Anomaly events (given input)

Three open events fire at the same timestamp `t = 1700000900` (= `02:28:20` HH:MM:SS):

| # | entity (op)              | step | metric | anomaly_score | value | pre-incident baseline |
|---|--------------------------|------|--------|---------------|-------|----------------------|
| 1 | A.server.server1         | S1   | error  | 0.880         | 0.30  | 0.00 |
| 2 | A.client.client1         | S2   | error  | 0.880         | 0.30  | 0.00 |
| 3 | B.server.server1         | S3   | error  | 0.880         | 0.30  | 0.00 |

All three are `lifecycle: open`, BT-scoped to `bt1` with their respective `step_id`s set.

Because the dataset is synthetic, propagation is **instantaneous**: every cascading error appears at the same timestamp. No propagation-delay handling is needed.

### 1.5 Story (one Story scoped to bt1)

The three events cluster into one Story (call it `S₁`):

| field | value |
|---|---|
| id            | `story-001` |
| seed_id       | `A.server.server1.error.1700000900` (first event in arrival order) |
| bt_id         | `business_transaction.bt1` (all three events share bt1 → Story is BT-scoped) |
| t_start       | `02:28:20` |
| t_end         | `02:28:20` |
| propagation Δ | 0 s (instant) |
| anomalies     | 3 |

`Story.incident_subgraph` is the BT subgraph of bt1: the BT node, its four step nodes, the four operations they reference, and the two services those operations belong to.

## 2. The graph used for RCA

The user-facing view is "operations call each other and live inside services". The graph RCA walks is a **slice of that view**, specialised for the BT and decorated with the metric attachments that drive correlation. Two diagrams below: the full topology, then the PPR graph that's actually walked.

### 2.1 Full topology — four layers

```plantuml
@startuml
title basic-errors full topology — Service / Operation / Step / Metric layers

skinparam defaultTextAlignment center
skinparam rectangleBorderColor #999999
skinparam linetype ortho

' --- Service tier ---
rectangle "**A**\n(service)" as A #FAFAFA
rectangle "**B**\n(service)" as B #FAFAFA

' --- Service-tier metrics (USE) ---
note left of A
  USE metrics:
  availability  (= 1)
end note
note right of B
  USE metrics:
  availability  (= 1)
end note

' --- Operation tier (bt1 chain only, for clarity) ---
rectangle "A.server.server1" as Oa1
rectangle "A.client.client1" as Oa2
rectangle "B.server.server1" as Ob1
rectangle "B.client.client1" as Ob2

' Containment (operation belongs to service)
A *-- Oa1
A *-- Oa2
B *-- Ob1
B *-- Ob2

' Call edges (cross-service)
Oa2 --> Ob1 : calls

' --- Step tier (bt1) ---
rectangle "S1\nbt1" as S1 #LightYellow
rectangle "S2\nbt1" as S2 #LightYellow
rectangle "S3\nbt1" as S3 #LightYellow
rectangle "S4\nbt1" as S4 #LightYellow

S1 ..> Oa1 : runs
S2 ..> Oa2 : runs
S3 ..> Ob1 : runs
S4 ..> Ob2 : runs

S1 --> S2 : span parent
S2 --> S3 : span parent
S3 --> S4 : span parent

' --- Step-tier metrics (BT-scoped RED) ---
note bottom of S1
  bt1.S1 RED metrics:
   • rate
   • error          ★ anomaly (0.88)
   • latency-50
   • latency-90
end note
note bottom of S2
  bt1.S2 RED metrics:
   • rate
   • error          ★ anomaly (0.88)
   • latency-50
   • latency-90
end note
note bottom of S3
  bt1.S3 RED metrics:
   • rate
   • error          ★ anomaly (0.88)
   • latency-50
   • latency-90
end note
note bottom of S4
  bt1.S4 RED metrics:
   • rate
   • error          (no anomaly)
   • latency-50
   • latency-90
end note

@enduml
```

The picture has four layers (Service, Operation, Step, Metric). Steps and Services own the metric timeseries: a step owns its BT-scoped RED metrics, a service owns its USE metric. Operations themselves don't carry metric columns in a BT-scoped Story — the per-BT instance (the step) is what carries the data, because the same operation can participate in multiple BTs and each instance has its own column.

The fault is at the metric level: **`error` fires on S1, S2, S3** (★). S4's `error` doesn't fire. `availability` is steady at `1` for both services.

### 2.2 The PPR graph — what the ant actually walks

Personalized PageRank doesn't walk the four-layer view. It walks a **reduction** of it built by [`utils/ppr_graph.py`](../../code/rca/engine/utils/ppr_graph.py)`build_ppr_graph`:

* Nodes = the **metric-bearing entities** of the Story's `incident_subgraph` plus the **services** that own them, mapped to KMR `entity_id` (or, for BT-scoped steps, to `step_id`).
* For BT-scoped Stories, **steps supersede their operations** — the step is the per-BT instance that actually carries the column, so the operation node is dropped to avoid double-counting.
* Edges carry a `rel` attribute:
  * **call** — between consecutive steps along the span tree (mirror of the cross-service call graph at step granularity).
  * **containment** — from a step (or operation) to its owning service. Operation/Service → "I belong to this perimeter".

For `bt1` of `basic-errors` the reduction gives 6 nodes and 7 edges:

```plantuml
@startuml
title basic-errors PPR graph for Story S₁ (bt1)

skinparam defaultTextAlignment center
skinparam rectangleBorderColor #777777

rectangle "**A**\n(service)" as A #FAFAFA
rectangle "**B**\n(service)" as B #FAFAFA

rectangle "S1\nA.server.server1\nerror ★ 0.88" as S1 #FFE4B5
rectangle "S2\nA.client.client1\nerror ★ 0.88" as S2 #FFE4B5
rectangle "S3\nB.server.server1\nerror ★ 0.88" as S3 #FFE4B5
rectangle "S4\nB.client.client1\n(no anomaly)" as S4 #DCDCDC

S1 --> S2 : call
S2 --> S3 : call
S3 --> S4 : call

S1 --> A : containment
S2 --> A : containment
S3 --> B : containment
S4 --> B : containment

@enduml
```

This is the structure PPR walks. The metric *columns* are not nodes — they hang off the nodes as data attached to each entity. Pairwise correlations between nodes are computed by looking at the columns of two nodes side-by-side over the correlation window.

### 2.3 Why steps replace operations in BT-scoped Stories

In `basic-errors`, the operation `B.server.server1` appears in bt1 (as step S3) and is **the only operation in bt1's chain on service B**. A larger dataset could have the same operation participate in two BTs (e.g. `cartservice.server.GetCart` in both `purchase` and `view-cart`). Each participation produces its own column with its own anomaly history. The step is the per-BT instance, so step nodes correctly carry the BT-scoped metric and BT-scoped anomalies, while a single bare operation node would conflate the two BTs. For non-BT Stories the graph keeps operation nodes; for BT-scoped Stories the graph uses step nodes.

## 3. Graph-based RCA (the "ant game")

### 3.1 Core idea

Imagine an ant walking on the PPR graph from §2.2 through edges to find which entity is the most broken. 
The first concept important here is **`weighted_anomaly_scores` `r`** . This is a vector with anomaly scores calculated for each node in the graph and weighted to have a vector sum=1 (100%, you can think of this vector as entity K has X% of anomaly along all the entities). For every entity the biggest anomaly_score value is taken from all anomalies on this entity.

We use `weighted_anomaly_scores` to define the probability of which entity to choose as initial one. We don't place an ant (also referred as `walker`) to the graph top. This operation is topology-agnostic. 

The second concept here is **`visits_distribution`** `π` vector that shows how much times ant has visited every entity, also weighted. So it is ment as entity_id was visited X% of cases.  

When ant `visits` entity- it increases number of visits for this entity and re-weights `visits_distribution`.

The third important concept is the **`transition_matrix`** P that defines the probability of moving from one entity to another. It is calculated based on the edge weights and the `weighted_anomaly_scores`.

When an ant is on the entity-it chooses where to go next. There are cases:
* entity has no outgoing edges-choose the next one according to `entity_anomaly_scores`
* with probability `restart_probability` (`ρ = 0.15`) ant chooses the next one according to `weighted_anomaly_scores`
* with probability of 1-`restart_probability` ant chooses the next one according to `transition_matrix`

This cycle continues until changes in `visits_distribution` vector.

This is **Personalized PageRank** (PPR) — also referred to as Random-Walk-with-Restart. Used by MicroRCA, MicroHECL, PyRCA, RCAEval, Watchdog and Davis AI.

### 3.2 Step 1 — edge weights

For every directed edge `(src → dst)` of the PPR graph:

```
weight(src → dst) = dst_anomaly_score(dst) × correlation(src, dst) × λ_factor
```

where `λ_factor = 1` for **call** edges and `λ_factor = λ_perim` (default 3.0) for **containment** edges when the service's USE metric leads the operation's RED metric (lag-aligned). Otherwise `λ_factor = 1`.

#### 3.2.1 The correlation window

`correlation` looks only at the **incident window** of the Story — bounded by `correlation_window_start = min(a.timestamp for a in Story.anomalies)` and `correlation_window_end = config.sample_interval.end_time`. Including the pre-incident baseline manufactures false correlations (services that were quiet together for 15 min look correlated even when they have nothing to do with each other) and dilutes the step-function shape of a real fault so the stuck-anomalous fallback (§3.2.4) never fires.

```mermaid
gantt
    title basic-errors — only the right half (incident window) enters correlation
    dateFormat  HH:mm:ss
    axisFormat  %H:%M
    section S3.error
    pre-incident 0.00 (excluded) :done,   a1, 02:13:20, 15m
    incident 0.30 (in window)    :crit,   a2, 02:28:20, 15m
    section S4.error
    pre-incident 0.00 (excluded) :done,   b1, 02:13:20, 15m
    incident 0.00 (in window)    :active, b2, 02:28:20, 15m
    section A.availability
    pre-incident 1.00 (excluded) :done,   c1, 02:13:20, 15m
    incident 1.00 (in window)    :active, c2, 02:28:20, 15m
```

For Story `S₁`: window = `02:28:20 → 02:43:20`, 900 s, **31 samples** at 30 s step. If the window has fewer than `n_min` samples the correlation factor is neutralised (`correlation` returns 1.0) and edge weights fall back to anomaly-propagation only.

#### 3.2.2 anomaly_score per node

`anomaly_score(node)` is the *maximum* `anomaly_score` across the anomalies that target this node in the Story, floored at `anomaly_score_floor = 0.05`. Rate-family anomalies are pre-scaled by `rate_trigger_kappa` because rate is a workload trigger, not a fault.

| Node | Anomaly on this node                | anomaly_score |
|------|-------------------------------------|---------------|
| S1   | error (0.88)                        | **0.88**      |
| S2   | error (0.88)                        | **0.88**      |
| S3   | error (0.88)                        | **0.88**      |
| S4   | none                                | 0.05 (floor)  |
| A    | none (availability never fired)     | 0.05 (floor)  |
| B    | none                                | 0.05 (floor)  |

#### 3.2.3 What gets correlated? (per-link, not per-anomaly)

The common confusion: an entity can carry **several anomalies** (e.g. `error`, `latency-50`, `latency-90` all firing on the same operation). Do we correlate the anomalies with each other? Per anomaly?

No. **Correlation is a property of every LINK in the PPR graph.** Each link produces exactly *one* `correlation(src, dst)` scalar — max |r| over the compatible metric pairs of the link's two endpoints. Anomalies don't pair with each other; they just contribute candidate metric columns to their endpoint's "side" of each link's comparison.

PPR needs a transition weight on **every** edge it walks — restricting correlation to "only anomalous columns" would leave dangling edges that the random walk has to skip past via teleport. Baseline-against-baseline correlation is small but informative; the algorithm uses it on edges where no anomalous-pair exists.

The PPR graph from §2.2 with **every edge labeled `correlation = ?`** — each of these scalars is a separate computation the algorithm runs:

```plantuml
@startuml
title basic-errors PPR graph — every edge owns one correlation value

skinparam defaultTextAlignment center
skinparam rectangleBorderColor #777777

rectangle "**A**\n(service)" as A #FAFAFA
rectangle "**B**\n(service)" as B #FAFAFA

rectangle "S1\nA.server.server1\nerror ★ 0.88" as S1 #FFE4B5
rectangle "S2\nA.client.client1\nerror ★ 0.88" as S2 #FFE4B5
rectangle "S3\nB.server.server1\nerror ★ 0.88" as S3 #FFE4B5
rectangle "S4\nB.client.client1\n(no anomaly)" as S4 #DCDCDC

S1 --> S2 : call\ncorrelation = ?
S2 --> S3 : call\ncorrelation = ?
S3 --> S4 : call\ncorrelation = ?

S1 --> A : containment\ncorrelation = ?
S2 --> A : containment\ncorrelation = ?
S3 --> B : containment\ncorrelation = ?
S4 --> B : containment\ncorrelation = ?

note right of S2
  Each edge runs its own inner loop:

    for x in src's metric columns:
      for y in dst's metric columns:
        if compatible(x, y, edge_kind):
          remember r(x, y) over the window
    correlation = max |r|

  An entity with N anomalies contributes
  N candidate columns to every incident edge.
  The link picks the strongest pair — the
  weaker pairs don't dilute it.
end note

@enduml
```

Concretely: when `B.server.server1` carries anomalies on `error`, `latency-50`, and `latency-90`, those three columns are candidate inputs on B.server.server1's side of every edge that touches it — `S3 → S4` (as src), `A.client.client1 → S3` (as dst), and `S3 → B` (as src of a containment edge). The link's `correlation` is just `max |r|` across whatever pairs survive the compatibility filter.

#### 3.2.4 Eligibility rules: which pairs enter the pool

One filter and one tiebreaker decide which `(col_src, col_dst)` pairs the link's `max |r|` is taken over.

**Filter — compatible metric pair.** The compatibility matrix:

| edge kind   | src tier | dst tier | rate?          | example pairs                                  |
|-------------|----------|----------|----------------|------------------------------------------------|
| call        | RED      | RED      | **excluded**   | error × error, latency-50 × latency-90, error × latency-50 |
| containment | RED      | USE      | **excluded**   | latency-50 × cpu, error × mem, latency-90 × availability   |
| (any)       | any pair containing **rate** is excluded — rate is a workload trigger, not a fault carrier | | | |

All compatible pairs are candidates — including baseline-vs-baseline pairs of two columns that never fired an anomaly. PPR walks the topology graph, so every edge needs some weight to be navigable; a non-anomalous-yet-correlated baseline is small but still useful structural evidence.

The semantic rationale of the matrix: **RED↔RED on call edges** because two operations talking to each other share request flow, not resource state; **RED×USE on containment edges** because an operation's symptom (latency/error) often follows from its service's resource state (cpu/mem/availability) leading by a small lag — that's the channel the `λ_perim` boost rewards. **Rate is excluded everywhere** because rate is the workload that drives the system, not the system's reaction to a fault.

**Pearson is undefined when either side has zero variance** (`std == 0`) — which happens whenever a metric is pinned at the same value for the whole window. That covers any binary signal (`availability`), any step-onset fault (error pinned at 100 %, latency collapsed to fail-fast), and the degenerate case of a dst Service whose operations stopped reporting altogether.

The real question the algorithm needs answered on every link is *"do anomalous behaviours on these two sides coincide in time?"* — Pearson on the raw signals is one way to answer it when both sides are rich varying signals. When Pearson is inapplicable, the same question can still be answered from the **anomaly-indicator** timeseries (`probe_score[t] ≥ anomaly_score_floor`). That gives one unified three-way classification:

**(a) Both varying — Pearson.** `std(src) > 0`, `std(dst) > 0`, Pearson returned a finite value → outcome `computed`, `|r| = |pearson(src, dst)|`.

```mermaid
xychart-beta
    title "(a) computed — both varying, standard Pearson"
    x-axis "sample" 1 --> 12
    y-axis "value" 0 --> 1
    line [0.30, 0.45, 0.55, 0.50, 0.62, 0.75, 0.70, 0.82, 0.78, 0.86, 0.80, 0.88]
    line [0.25, 0.40, 0.52, 0.48, 0.60, 0.72, 0.68, 0.80, 0.76, 0.84, 0.78, 0.86]
```

**(b) Pearson blocked AND both ends anomalous on their endpoint — anomaly co-occurrence fallback.** Outcome `co_anomalous`. `|r|` becomes the **Jaccard overlap** of the two sides' anomaly indicators inside the correlation window:

$$\lvert r \rvert \;=\; \frac{\bigl|\{t : a_{\text{src}}[t] \land a_{\text{dst}}[t]\}\bigr|}{\bigl|\{t : a_{\text{src}}[t] \lor a_{\text{dst}}[t]\}\bigr|}$$

where $a_i[t] = \mathbb{1}\bigl[\text{probe}_i[t] \geq \text{anomaly\_score\_floor}\bigr]$.

This covers every case Pearson can't handle: both sides flat-and-anomalous (`error=1.0` ∥ `availability=0`, the canonical step-onset shape — Jaccard = 1.0); one side flat-anomalous and the other varying-anomalous (`availability=0` ∥ noisy `error` rising — Jaccard still 1.0 if the rising-error indicator covers the same samples); missing values on one side that still produced an anomaly elsewhere. The Jaccard form is symmetric, bounded in [0, 1], deterministic, and naturally returns 0 when the anomaly windows are disjoint despite both ends firing — so the algorithm can distinguish "co-failure" from "fired separately."

```mermaid
xychart-beta
    title "(b) co_anomalous — Pearson blocked, anomaly windows overlap → Jaccard"
    x-axis "sample" 1 --> 12
    y-axis "value" 0 --> 1
    line [0.05, 0.05, 0.05, 0.05, 0.05, 0.95, 0.95, 0.95, 0.95, 0.95, 0.95, 0.95]
    line [0.05, 0.05, 0.05, 0.05, 0.05, 1.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00]
```

**(c) Pearson blocked AND at least one end never fired an anomaly — skipped.** Outcome `skipped_no_anomaly`. Either both flat-baseline (e.g. `availability = 1` on two healthy services), or one varying while the other stayed quiet on a node that never fired. There's nothing to correlate — pair is dropped (`|r| = 0`).

```mermaid
xychart-beta
    title "(c) skipped_no_anomaly — Pearson blocked, no anomaly on at least one side"
    x-axis "sample" 1 --> 12
    y-axis "value" 0 --> 1
    line [1.00, 1.00, 1.00, 1.00, 1.00, 1.00, 1.00, 1.00, 1.00, 1.00, 1.00, 1.00]
    line [0.30, 0.55, 0.40, 0.70, 0.55, 0.80, 0.65, 0.85, 0.70, 0.78, 0.62, 0.74]
```

**Why this is one principle, not a patchwork.** The three outcomes (`computed`, `co_anomalous`, `skipped_no_anomaly`) form a complete partition of the (varying/flat) × (anomalous/not-anomalous) state space without any per-archetype branching:

| src varying? | dst varying? | src anomalous? | dst anomalous? | outcome |
|---|---|---|---|---|
| yes | yes | — | — | `computed` (Pearson) |
| any combination involving at least one flat side | yes | yes | `co_anomalous` (Jaccard) |
| any combination involving at least one flat side | else | | | `skipped_no_anomaly` |

The pipeline already produces per-sample anomaly probes (§3.1 / §3.2.2), so the Jaccard fallback uses information that's free — no new detector, no extra scan over the timeseries. For the lag-aware containment variant ([RCA design](rca-design.md)), Jaccard naturally degrades to lag-0 since indicator overlap is sample-aligned; the lag-based USE-leads-RED inference stays exclusively in the Pearson branch where it has signal-magnitude information to work with.

#### 3.2.6 Numerical edge weights for `basic-errors`

What each compatible column pair on each edge contributes inside the correlation window:

* **`error × error`** (call edges between S1, S2, S3): all three error series are stuck at 0.3 and all three are anomalous on their endpoint → stuck-anomalous fallback fires → `|r| = 1.0`.
* **`error × error`** on `S3 → S4`: S3's error is anomalous-flat, S4's error is flat baseline (constant 0.0, not anomalous) → mixed flat/baseline → skipped.
* **`latency-50 × latency-50`** between adjacent steps: latency baselines have OU noise + leaf-to-root composition, so `corr ≈ 0.77 – 0.97` between adjacent steps. *Not anomalous*, but still measurable signal — used as the link's correlation only when nothing stronger survives.
* **`error × latency`** and **`latency × error`**: error is flat → mixed → skipped.
* **Containment pairs** (`* × availability`): availability is constant `1` and not anomalous → all USE columns flat-and-baseline → every containment pair skipped → corr = 0.

The §2.2 PPR graph annotated with the resulting correlation on each edge:

```plantuml
@startuml
title basic-errors — PPR graph with edge correlations and weights\n(7 edges = 3 call + 4 containment)

skinparam defaultTextAlignment center
skinparam shadowing false

rectangle "**A**\n(service)\ndst_anomaly_score = 0.05" as A #FAFAFA
rectangle "**B**\n(service)\ndst_anomaly_score = 0.05" as B #FAFAFA

rectangle "**S1**  A.server.server1\nerror★ dst_anomaly_score = 0.88" as S1 #FFE4B5
rectangle "**S2**  A.client.client1\nerror★ dst_anomaly_score = 0.88" as S2 #FFE4B5
rectangle "**S3**  B.server.server1\nerror★ dst_anomaly_score = 0.88" as S3 #FFE4B5
rectangle "**S4**  B.client.client1\ndst_anomaly_score = 0.05" as S4 #DCDCDC

S1 -[#red,thickness=3]-> S2 : **call**\nerror × error  *(stuck-flat fallback)*\n|r| = 1.00,  λ_factor = 1\n**weight = 0.88 × 1.00 × 1 = 0.880**
S2 -[#red,thickness=3]-> S3 : **call**\nerror × error  *(stuck-flat fallback)*\n|r| = 1.00,  λ_factor = 1\n**weight = 0.880**
S3 -[#orange,thickness=2]-> S4 : **call**\nlatency-50 × latency-50 *(baseline)*\n|r| = 0.80,  λ_factor = 1\n**weight = 0.05 × 0.80 × 1 = 0.040**

S1 --> A : **containment**\navailability flat & not anomalous\n|r| = 0,  weight = 0
S2 --> A : **containment**\n|r| = 0,  weight = 0
S3 --> B : **containment**\n|r| = 0,  weight = 0
S4 --> B : **containment**\n|r| = 0,  weight = 0

note bottom of S3
  Three call edges carry signal:
  • S1 → S2 and S2 → S3: the cascading error
    (stuck-flat fallback).
  • S3 → S4: small baseline-latency
    co-movement keeps the chain navigable
    for PPR even though S4 isn't anomalous.
end note

@enduml
```

Tabular form for the 7 edges:

| edge       | kind        | dst_anomaly_score | metrics (src × dst)                        | correlation | λ_factor | weight |
|------------|-------------|-------------------|--------------------------------------------|---------------|----------|--------|
| S1 → S2    | call        | 0.88              | error × error  *(stuck-flat fallback)*     | 1.00          | 1.00     | **0.880** |
| S2 → S3    | call        | 0.88              | error × error  *(stuck-flat fallback)*     | 1.00          | 1.00     | **0.880** |
| S3 → S4    | call        | 0.05              | latency-50 × latency-50  *(baseline)*      | 0.80          | 1.00     | 0.040  |
| S1 → A     | containment | 0.05              | — (no surviving pair: availability flat & not anomalous) | 0 | 1.00 | 0 |
| S2 → A     | containment | 0.05              | —                                          | 0             | 1.00     | 0      |
| S3 → B     | containment | 0.05              | —                                          | 0             | 1.00     | 0      |
| S4 → B     | containment | 0.05              | —                                          | 0             | 1.00     | 0      |

Two observations to take away:

1. The **error cascade** along `S1 → S2 → S3` is what carries most of the edge weight, and the **stuck-anomalous fallback** is what makes that visible — without it `|r|` on flat-flat anomalous pairs would be NaN and the call chain would have zero weight everywhere.
2. The `S3 → S4` edge has a small but **non-zero** weight from baseline latency co-movement. That's the difference from a strict "only anomalous columns" rule, and it matters: without it `S3` is a dangling node, the chain stops at S3, and PPR's only path to S4 is via teleport. The small baseline correlation keeps the graph navigable.

### 3.3 Step 2 — normalize to choice probabilities

At every node, divide each outgoing weight by the sum of all outgoing weights — that gives the `transition_matrix` row: the probability that the ant picks each neighbour from this node.

| at node | outgoing edges                       | raw weights        | transition_matrix row |
|---------|--------------------------------------|--------------------|----------------------|
| S1      | S1→S2 (call), S1→A (containment)     | 0.88, 0            | 100 %, 0 %           |
| S2      | S2→S3 (call), S2→A (containment)     | 0.88, 0            | 100 %, 0 %           |
| S3      | S3→S4 (call), S3→B (containment)     | 0.04, 0            | 100 %, 0 %           |
| S4      | S4→B (containment)                   | 0                  | (dangling)           |
| A       | (no outgoing)                        | —                  | (dangling)           |
| B       | (no outgoing)                        | —                  | (dangling)           |

`S4`, `A`, `B` have all zero outgoing weight. The PPR iteration treats them as dangling — at every step the ant teleports from there via `weighted_anomaly_scores`. This is the standard PPR handling and converges cleanly.

Notice that **every probability that's non-zero in this dataset is 1.0**: the call chain forms a single line, and the containment edges all have zero weight (no USE anomaly fired anywhere). So the ant has no real choice on `S1`, `S2`, or `S3` — it follows the chain deterministically until it hits the dangling `S4`, then teleports back.

### 3.4 Step 3 — Personalized PageRank

At each step the walker, currently at entity $X$:

* with probability $\rho$ **teleports** to a destination drawn from $r$;
* with probability $1 - \rho$ **follows an outgoing edge**, picking the next node from row $X$ of $P$.

The PPR update iterates this rule until $\pi$ stops changing:

$$
\pi_{t+1} \;=\; (1 - \rho)\, P^{\!\top}\, \pi_t \;+\; (1 - \rho)\, m_d\, r \;+\; \rho\, r
$$

Symbols (and the names they have in code):

| symbol | code name | meaning |
|--------|-----------|---------|
| $\pi$  | `visits_distribution`     | how often the walker visits each entity (length $N$, sums to 1) |
| $P$    | `transition_matrix`       | row-stochastic outgoing-edge probabilities, shape $N \times N$ |
| $r$    | `weighted_anomaly_scores` | teleport vector (length $N$, sums to 1) |
| $\rho$ | `restart_probability`     | per-step teleport probability (default $0.15$) |
| $m_d$  | `dangling_mass`           | $\sum_i \pi_i$ over rows of $P$ with no outgoing edges |

Three terms, read left to right:

1. $(1 - \rho)\, P^{\!\top}\, \pi_t$ — **edge follow.** Each entity's new mass is the weighted sum of incoming probabilities from its neighbours.
2. $(1 - \rho)\, m_d\, r$ — **dangling redistribution.** Rows with no outgoing edges would leak mass; instead their share is poured back into $r$ so $\pi$ keeps summing to 1.
3. $\rho\, r$ — **teleport.** With probability $\rho$ the walker restarts at a node drawn from $r$.

The teleport vector is the per-entity anomaly score normalised to sum to 1:

$$ r_i \;=\; \frac{a_i}{\sum_j a_j} $$

where $a_i$ = `absolute_value(node_i)` — the per-entity max `anomaly_score` (with rate down-scaled by `rate_trigger_kappa` and floored at `anomaly_score_floor`).

For `basic-errors`:

| node | absolute_value | weighted_value (= r_i, normalized) |
|------|----------------|------------------------------------|
| S1   | 0.88           | 0.314                              |
| S2   | 0.88           | 0.314                              |
| S3   | 0.88           | 0.314                              |
| S4   | 0.05           | 0.018                              |
| A    | 0.05           | 0.018                              |
| B    | 0.05           | 0.018                              |

So 94 % of the teleport mass lands on S1/S2/S3 evenly, 6 % on the rest. Then the walk slowly flows S1→S2→S3→S4 (each transition has probability 0.85 of being taken before a teleport).

The loop stops when $\lVert \pi_{t+1} - \pi_t \rVert_1 < 10^{-6}$ (the `convergence_threshold` constant), or when iteration count reaches `max_iterations = 60`. On `basic-errors` it converges in **27 iterations** with `final_delta ≈ 8.91 × 10⁻⁷`:

| node                          | visits_distribution |
|-------------------------------|---------------------|
| S3 (B.server.server1)         | **0.331** |
| S4 (B.client.client1)         | **0.288** |
| S2 (A.client.client1)         | 0.238 |
| S1 (A.server.server1)         | 0.129 |
| A                             | 0.007 |
| B                             | 0.007 |

`S3` is the highest single node — mass walks `S1 → S2 → S3` and accumulates on the downstream-most failing step. **`S4` ranks second** even though it has no anomaly: PPR can now walk through `S3 → S4` (`weight = 0.04`) instead of dangling at S3, so mass bleeds further forward along the chain. That's the practical reason for keeping the baseline-latency correlation alive on edges the fault doesn't directly touch.

### 3.5 Step 4 — read the ranking and verdict

`Verdict.from_ppr` rolls per-entity `visits_distribution` up to a **per-service `perimeter_score`**:

```
perimeter_score(service) = visits_distribution(service_node) + Σ visits_distribution(step or operation in that service)
```

For `basic-errors`:

| service | visits_distribution(svc) | + steps                       | perimeter_score |
|---------|--------------------------|-------------------------------|-----------------|
| A       | 0.007                    | S1 (0.129) + S2 (0.238)       | 0.374 |
| B       | 0.007                    | S3 (0.331) + S4 (0.288)       | **0.626** |

This time **service B wins by raw `perimeter_score` rollup alone** — because the S3 → S4 edge now carries non-zero weight, mass propagates downstream into the B perimeter (S3 + S4 + B = 0.626), outweighing the upstream A perimeter (S1 + S2 + A = 0.374). This is the practical payoff of letting every edge carry a correlation: PPR's chain-flow no longer gets blocked at the downstream-most anomalous node, and the perimeter rollup correctly reflects "the fault and its blast radius live in B".

The orchestrator also applies the **structural downstream-most-failing-node rule** as a tiebreaker — among nodes that carry a RED failure (`error` or `latency`) and have no further failing call-successor, pick the one with the highest `perimeter_score`. In our chain the failing steps are `{S1, S2, S3}`; `S1`'s failing call-successor is `S2`, `S2`'s is `S3`, and `S3`'s call-successor is `S4` (not failing). **S3 is the structural origin → service B**.

Both rules independently agree on **service B / B.server.server1 / error**, which matches the dataset's `config.rca` ground truth. The structural rule still matters for graphs where raw perimeter rollup would mislead — its role is now a sanity check rather than a corrective override.

## 4. Discussion — what this dataset can and cannot exercise

### 4.1 Step-function errors and the stuck-anomalous fallback

`basic-errors` deliberately produces step-function error series: pre-incident `0.0`, post-incident `0.3`, constant. The correlation window starts at the spike, so each error series is flat inside the window — `std = 0`, Pearson `r` undefined.

That degeneracy of Pearson is *exactly the case the stuck-anomalous fallback covers*. Flat is not zero information when the anomaly event tells you the metric is pinned by the fault. So the algorithm correctly reads `error × error |r| = 1.0` for the (S1, S2, S3) pairs and gives the call chain edge weights of 0.88. This is not a workaround for the synthetic data — it is the same shape real production errors take when a service starts returning 5xx on every request and the rate stays pinned at 100 % for the whole incident. Availability pinned at 0, cpu pinned at saturation, mem pinned at OOM all benefit from the same rule.

### 4.2 Baseline latency is small-but-non-zero signal

The generator builds latencies leaf-to-root: `S4 = leaf OU walk`, `S3 = S4 + increment`, etc. Consecutive steps therefore share most of their variance by construction. In `basic-errors`, `latency` *isn't* the fault carrier, but it still carries this structural co-movement — `corr(S3.lat50, S4.lat50) ≈ 0.80`. That's the `0.04` weight on `S3 → S4`. Small, but it's what keeps S4 from being a dangling node in the PPR graph.

### 4.3 Containment edges are inert here

`availability` is constant `1` on both services and never fires an anomaly in `basic-errors` — it's not in the anomalous columns pool. Every containment pair gets `corr = 0`, every containment edge weight is 0, and the `λ_perim` boost never triggers.

### 4.4 What the dataset still cannot exercise

* **Propagation delay.** All three anomalies arrive at the same timestamp, so the correlation window has no "early arriving, late arriving" structure. The dataset cannot exercise lag-correlation or the "rising-edge alignment" logic the parent case study discusses at length.
* **Multiple Stories.** Only `bt1` fires; `bt2` is silent. The clustering-into-Stories logic from Part 0 isn't tested.
* **Cross-family pairs.** With only `error` anomalous, no `latency → error` or `cpu → latency` cross-family pair ever forms in `basic-errors`. To exercise those, an anomaly needs to fire on more than one metric type per endpoint.

The Graph RCA algorithm itself — `weight = correlation(src, dst) × dst_anomaly_score(dst) × λ_factor`, normalize, PPR, structural downstream-most rule, perimeter rollup — is unchanged from the parent case study.
