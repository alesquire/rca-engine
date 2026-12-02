# Endpoint Clustering, Story, Graph and Causal RCA: Case Study

<!-- TOC -->
* [Endpoint Clustering, Story, Graph and Causal RCA: Case Study](#endpoint-clustering-story-graph-and-causal-rca-case-study)
  * [The Incident](#the-incident)
    * [System topology](#system-topology)
    * [What happened](#what-happened)
    * [What is an anomaly score?](#what-is-an-anomaly-score)
  * [Part 0a: Endpoint Clustering (the "Lens Swap")](#part-0a-endpoint-clustering-the-lens-swap)
    * [Core idea](#core-idea)
    * [Step 0a.1: Extract endpoint identity from traces](#step-0a1-extract-endpoint-identity-from-traces)
    * [Step 0a.2: Build endpoint-level topology from traces](#step-0a2-build-endpoint-level-topology-from-traces)
    * [Step 0a.3: The result — two independent failure subgraphs](#step-0a3-the-result--two-independent-failure-subgraphs)
    * [Step 0a.4: Impact on anomaly detection](#step-0a4-impact-on-anomaly-detection)
    * [What endpoint clustering does NOT do](#what-endpoint-clustering-does-not-do)
    * [Impact on downstream pipeline (preview)](#impact-on-downstream-pipeline-preview)
  * [Part 0: Story Construction (the "Sorting Hat")](#part-0-story-construction-the-sorting-hat)
    * [Core idea](#core-idea-1)
    * [Step 0: Anomaly events arrive (in temporal order)](#step-0-anomaly-events-arrive-in-temporal-order)
    * [Step 1: Compute similarity between anomalies](#step-1-compute-similarity-between-anomalies)
    * [Step 2: Process all anomalies (online clustering)](#step-2-process-all-anomalies-online-clustering)
    * [Step 3: Attach change events](#step-3-attach-change-events)
    * [Step 4: Extract story subgraph](#step-4-extract-story-subgraph)
    * [Story S₁ summary](#story-s-summary)
    * [Story S₂ summary](#story-s-summary-1)
  * [Part 1: Graph-based RCA (the "Ant Game")](#part-1-graph-based-rca-the-ant-game)
    * [Core idea](#core-idea-2)
    * [Step 1: Compute edge weights](#step-1-compute-edge-weights)
      * [What does "move together" mean?](#what-does-move-together-mean)
      * [How `move_together(A, B)` is computed](#how-move_togethera-b-is-computed)
      * [Important: Use incident window only (not baseline)](#important-use-incident-window-only-not-baseline)
      * [Handling different anomaly start times (propagation delay)](#handling-different-anomaly-start-times-propagation-delay)
      * [Computing the weight](#computing-the-weight)
      * [Our example numbers](#our-example-numbers)
    * [Step 2: Normalize to choice probabilities](#step-2-normalize-to-choice-probabilities)
    * [Step 3: Run the ant walk](#step-3-run-the-ant-walk)
      * [Where does the ant start?](#where-does-the-ant-start)
      * [How the walk proceeds](#how-the-walk-proceeds)
    * [Step 4: Read the ranking](#step-4-read-the-ranking)
  * [Part 2: Causal RCA (the "What-If Simulator")](#part-2-causal-rca-the-what-if-simulator)
    * [Core idea](#core-idea-3)
    * [Step 1: Build a causal graph between metrics](#step-1-build-a-causal-graph-between-metrics)
    * [Step 2: Fit causal equations from historical data](#step-2-fit-causal-equations-from-historical-data)
      * [What is a "causal equation"?](#what-is-a-causal-equation)
      * [Our example equations (static version)](#our-example-equations-static-version)
    * [Step 3: Predict incident using the model](#step-3-predict-incident-using-the-model)
    * [Step 4: Counterfactual — "What if I fix X?"](#step-4-counterfactual--what-if-i-fix-x)
      * [Counterfactual 0: What if no deploy? (fix Deploy_DB)](#counterfactual-0-what-if-no-deploy-fix-deploy_db)
      * [Counterfactual 1: Fix DB (set DB_latency back to 20 ms, keep deploy)](#counterfactual-1-fix-db-set-db_latency-back-to-20-ms-keep-deploy)
      * [Counterfactual 2: Fix PAY (set PAY_latency back to 29 ms, keep DB broken)](#counterfactual-2-fix-pay-set-pay_latency-back-to-29-ms-keep-db-broken)
      * [Counterfactual 3: Fix INV (set INV_latency back to 34 ms, keep everything else broken)](#counterfactual-3-fix-inv-set-inv_latency-back-to-34-ms-keep-everything-else-broken)
    * [Step 5: Shapley attribution (fair credit splitting)](#step-5-shapley-attribution-fair-credit-splitting)
      * [What is the problem?](#what-is-the-problem)
      * [What are Shapley values?](#what-are-shapley-values)
      * [Computing Shapley values for our example](#computing-shapley-values-for-our-example)
      * [Final Shapley-based ranking](#final-shapley-based-ranking)
  * [Part 2b: Temporal Causal Discovery (the "Time Machine")](#part-2b-temporal-causal-discovery-the-time-machine)
    * [The cycle problem](#the-cycle-problem)
    * [What is Granger causality?](#what-is-granger-causality)
    * [Granger causality step by step (our example)](#granger-causality-step-by-step-our-example)
      * [Step G1: Collect time-series data](#step-g1-collect-time-series-data)
      * [Step G2: Build the "Y-only" model (baseline)](#step-g2-build-the-y-only-model-baseline)
      * [Step G3: Build the "Y + X" model (extended)](#step-g3-build-the-y--x-model-extended)
      * [Step G4: Statistical test (F-test)](#step-g4-statistical-test-f-test)
      * [Step G5: Check the reverse direction](#step-g5-check-the-reverse-direction)
    * [The PAY↔CH cycle: how time resolves it](#the-paych-cycle-how-time-resolves-it)
    * [Time-unrolled graph: why it's always a DAG](#time-unrolled-graph-why-its-always-a-dag)
    * [Vector Autoregressive (VAR) model: Granger for multiple variables at once](#vector-autoregressive-var-model-granger-for-multiple-variables-at-once)
    * [VAR applied to our example](#var-applied-to-our-example)
    * [Temporal causal equations (replacing static equations)](#temporal-causal-equations-replacing-static-equations)
    * [Temporal counterfactuals](#temporal-counterfactuals)
    * [Neural Granger: handling nonlinear relationships](#neural-granger-handling-nonlinear-relationships)
    * [Neural Granger applied to our example](#neural-granger-applied-to-our-example)
    * [When to use which method](#when-to-use-which-method)
    * [How temporal causal discovery feeds into the three-layer pipeline](#how-temporal-causal-discovery-feeds-into-the-three-layer-pipeline)
    * [Practical considerations for temporal causal discovery](#practical-considerations-for-temporal-causal-discovery)
  * [Part 3: Comparing Results](#part-3-comparing-results)
  * [Part 4: Combined Three-Layer Pipeline](#part-4-combined-three-layer-pipeline)
    * [Applying the pipeline to our example](#applying-the-pipeline-to-our-example)
    * [How events (like deploys) fit in](#how-events-like-deploys-fit-in)
    * [RCA Verdicts](#rca-verdicts)
  * [Key Takeaways: Endpoint Clustering, Story, Temporal and Event Handling](#key-takeaways-endpoint-clustering-story-temporal-and-event-handling)
    * [Endpoint Clustering](#endpoint-clustering)
    * [Story Construction](#story-construction)
    * [Temporal Propagation](#temporal-propagation)
    * [Event Handling (Deploys, Config Changes)](#event-handling-deploys-config-changes)
    * [Training on Rare Events (Deploy Problem)](#training-on-rare-events-deploy-problem)
  * [Glossary](#glossary)
<!-- TOC -->

A tutorial explaining how all RCA pipeline stages work, step by step, using an incident example. Covers Endpoint Clustering (entity refinement), Story Construction (incident scoping), Graph-based RCA (suspect narrowing), and Causal RCA (root cause attribution). All math is explained from first principles for non-mathematicians.

## The Incident

### System topology

Eight components in an online shop:

| Service | Role                                  |
|---------|---------------------------------------|
| **FE**  | Frontend — serves user HTTP requests  |
| **GW**  | Gateway — routes API requests to backends |
| **CH**  | Checkout — orchestrates order flow    |
| **SIT** | Site — serves product pages, search   |
| **CA**  | Shopping Cart — manages cart items    |
| **PAY** | Payment — processes payments          |
| **INV** | Inventory — checks stock availability |
| **DB**  | Database — shared storage             |

Call graph (arrow = "calls"):

- FE → GW (frontend calls gateway)
- GW → CH (gateway routes to checkout) — **1% of GW traffic**
- GW → SIT (gateway routes to site) — **98% of GW traffic**
- GW → CA (gateway routes to shopping cart) — **1% of GW traffic**
- CH → PAY (checkout calls payment)
- CH → INV (checkout also calls inventory) — **fork**
- PAY → DB (payment queries database)
- INV → DB (inventory queries database)
- PAY → CH (retry/callback) — **loop** (makes graph cyclic)

```plantuml
@startuml
title System Topology with Two Independent Failures (Directed Cyclic Graph)

skinparam componentStyle rectangle
skinparam component {
  BackgroundColor #DDDDFF
  BorderColor #333366
}

component "FE\nFrontend" as FE
component "GW\nGateway" as GW
component "CH\nCheckout" as CH
component "SIT\nSite" as SIT
component "CA\nShopping Cart" as CA
component "PAY\nPayment" as PAY
component "INV\nInventory" as INV
component "DB\nDatabase" as DB

cloud "Deploy_DB\n(09:45, v2.1)" as DEP #LightYellow
cloud "Cart Bug\n(since 09:40)" as BUG #LightYellow

DEP --> DB : triggers\n(bad index)
BUG --> CA : independent\nbug
FE --> GW : HTTP
GW --> CH : HTTP (1%)
GW --> SIT : HTTP (98%)
GW --> CA : HTTP (1%)
CH --> PAY : gRPC
CH --> INV : REST
PAY --> DB : SQL
INV --> DB : SQL
PAY --> CH : retry/callback\n(creates cycle)

note bottom of DB
  Root cause #1:
  DB has a bad index
  after a deploy at 09:45.
end note

note bottom of CA
  Root cause #2:
  Cart has independent bug
  since 09:40 (unrelated).
end note

note right of GW
  GW serves 3 APIs:
  /site (98%), /checkout (1%),
  /cart (1%).
  Both /checkout and /cart
  have problems, but hidden
  in GW's aggregate metrics.
end note
@enduml
```

**Traffic distribution matters.** GW routes 98% of traffic to SIT (healthy), 1% to CH (broken via DB deploy), and 1% to CA (broken via independent bug). At the service level, GW's aggregate error rate rises by only ~2% — masked by the healthy SIT flow. This is the **masking problem** that endpoint clustering solves.

> **Note on scope:** Parts 0-2 of the tutorial use the **inner topology** (CH→PAY→DB, CH→INV→DB) for the main RCA walkthrough, keeping the math tractable. Part 0a (Endpoint Clustering) uses the **full topology** including GW, SIT, CA to demonstrate the masking problem and its resolution.

### What happened

**Timeline**:
- **09:40** — Cart service introduces a bug (code push or config change) causing 50% of `/cart` requests to fail
- **09:45** — Database team deploys new version (v2.1) with a bad index on the `orders` table
- **09:46-09:59** — DB latency gradually increases; PAY and CH start slowing down
- **10:00** — Alert fires: **FE error rate jumped from 1% to 8%** (timeouts accumulate)

Investigation reveals anomalies across the system:

| Service | Metric | Normal value | Incident value | Anomaly score (0-1) | Notes |
|---|---|---|---|---|---|
| FE | Error rate (%) | 1 | 8 | 0.4 | Timeout errors from CH + cart errors |
| GW | Error rate (%) | 0.5 | **2.5** | **0.15** | **Masked!** 98% healthy SIT traffic dilutes the signal |
| GW:`/checkout` | Error rate (%) | 2 | **45** | **0.9** | **Visible at endpoint level** |
| GW:`/cart` | Error rate (%) | 1 | **50** | **0.95** | **Visible at endpoint level** |
| GW:`/site` | Error rate (%) | 0.3 | 0.4 | 0.02 | Healthy (no anomaly) |
| CH | Latency p95 (ms) | 50 | 120 | 0.6 | Waits for PAY and INV |
| CA | Error rate (%) | 1 | 50 | 0.85 | Independent bug |
| PAY | Latency p95 (ms) | 40 | 150 | 0.9 | Blocked by slow DB queries |
| INV | Latency p95 (ms) | 45 | 60 | 0.3 | Less impacted (different query) |
| DB | Latency p95 (ms) | 20 | 80 | 0.8 | Bad index causes full table scan |

**The masking problem (rows 2 vs 3-5):** GW's service-level error rate rises from 0.5% to 2.5% — anomaly score 0.15, below most detection thresholds. But at the endpoint level, GW:`/checkout` jumps to 45% errors (score 0.9) and GW:`/cart` to 50% errors (score 0.95). Service-level metrics hide two severe problems.

**Events detected**: Deploy_DB at 09:45 (from deployment log). Cart bug at 09:40 (from error logs).

**Two true root causes** (independent):
1. **DB deploy** (bad index): DB (09:46) → PAY (09:48) → CH (09:52) → GW:`/checkout` → FE errors (10:00)
2. **Cart bug** (09:40): CA → GW:`/cart` → FE errors

### What is an anomaly score?

An anomaly score is a number between 0 and 1 that says "how unusual is this service right now compared to its normal behavior."

- **0** = completely normal
- **1** = extremely abnormal

How to compute it (simplest method — **z-score normalized to 0-1 range**):

1. From history, compute the average and spread of each metric during normal operation
2. During incident, measure how far the current value is from average, in units of "spread"
3. Normalize to 0-1 range

**Example for DB latency**:
- Normal average: 20 ms, normal spread (standard deviation): 5 ms
- Incident value: 80 ms
- Distance from normal: (80 - 20) / 5 = 12 spread-units (very far from normal)
- After normalization: 0.8 (out of 1.0)

The exact normalization formula doesn't matter for understanding RCA. What matters: higher score = more broken.

---

## Part 0a: Endpoint Clustering (the "Lens Swap")

### Core idea

Before any anomaly detection or RCA runs, we need to decide what **entity** we monitor. By default, the entity is a service (GW, CH, PAY...). But as the incident table above shows, GW's service-level error rate (2.5%) hides two severe endpoint-level problems (`/checkout` at 45%, `/cart` at 50%).

Endpoint clustering swaps the lens: instead of monitoring "GW" as one entity, we monitor "GW:`/checkout`", "GW:`/cart`", "GW:`/site`" as separate entities. Each gets its own metrics, its own anomaly detection, and its own edges in the topology graph.

Think of it as splitting a blurry group photo into individual portraits — each face is now clearly visible.

This is what **Dynatrace** does with per-request baselining ([source](https://docs.dynatrace.com/docs/discover-dynatrace/platform/davis-ai/anomaly-detection)) and **Datadog** does with Resources ([source](https://docs.datadoghq.com/watchdog/alerts/)). See [api-clustering.md](../docs/analysis/api-clustering.md) for full research.

### Step 0a.1: Extract endpoint identity from traces

Every trace span carries an operation name. For HTTP services, this comes from the OTel `http.route` attribute (the parameterized URL template):

| Span | Service | Operation (http.route) | Endpoint entity |
|------|---------|----------------------|-----------------|
| span-1 | GW | `GET /checkout` | GW:`/checkout` |
| span-2 | GW | `GET /site/products` | GW:`/site` |
| span-3 | GW | `GET /cart/items` | GW:`/cart` |
| span-4 | CH | `POST /process` | CH:`/process` |
| span-5 | CA | `GET /items` | CA:`/items` |
| span-6 | PAY | `POST /charge` | PAY:`/charge` |
| span-7 | INV | `GET /check` | INV:`/check` |

**URL normalization** handles parameterized paths: `/cart/items/12345` → `/cart/items/{id}` (via regex replacement of numeric IDs). Without this, each item ID would create a separate entity — cardinality explosion.

### Step 0a.2: Build endpoint-level topology from traces

Parent→child span relationships in traces encode endpoint-to-endpoint edges:

| Parent span | Child span | Endpoint edge |
|-------------|-----------|---------------|
| FE → span-1 | span-1 (GW:`/checkout`) | FE → GW:`/checkout` |
| FE → span-2 | span-2 (GW:`/site`) | FE → GW:`/site` |
| FE → span-3 | span-3 (GW:`/cart`) | FE → GW:`/cart` |
| span-1 (GW:`/checkout`) → span-4 | span-4 (CH:`/process`) | GW:`/checkout` → CH:`/process` |
| span-3 (GW:`/cart`) → span-5 | span-5 (CA:`/items`) | GW:`/cart` → CA:`/items` |
| span-4 (CH:`/process`) → span-6 | span-6 (PAY:`/charge`) | CH:`/process` → PAY:`/charge` |
| span-4 (CH:`/process`) → span-7 | span-7 (INV:`/check`) | CH:`/process` → INV:`/check` |

The resulting endpoint-level topology:

```plantuml
@startuml
title Endpoint-Level Topology (from traces)

skinparam componentStyle rectangle
skinparam component {
  BackgroundColor #DDDDFF
  BorderColor #333366
}

component "FE" as FE

package "GW endpoints" {
  component "GW:/checkout\n(1% traffic)" as GWC #LightYellow
  component "GW:/site\n(98% traffic)" as GWS #LightGreen
  component "GW:/cart\n(1% traffic)" as GWA #LightYellow
}

component "CH:/process" as CHP
component "CA:/items" as CAI
component "SIT" as SIT
component "PAY:/charge" as PAYC
component "INV:/check" as INVC
component "DB" as DB

FE --> GWC
FE --> GWS
FE --> GWA
GWC --> CHP
GWS --> SIT
GWA --> CAI
CHP --> PAYC
CHP --> INVC
PAYC --> DB
INVC --> DB

note bottom
  **Key observation**: GW is split into 3 endpoint entities.
  /checkout and /cart are on SEPARATE subgraphs.
  Failures in one do NOT contaminate the other's metrics.
  /site (98% traffic) is isolated — its healthy traffic
  no longer masks the problems.
end note
@enduml
```

### Step 0a.3: The result — two independent failure subgraphs

With endpoint-level entities, the two independent failures are **structurally separated**:

**Failure subgraph 1** (DB deploy): FE → GW:`/checkout` → CH:`/process` → PAY:`/charge` → DB, CH:`/process` → INV:`/check` → DB

**Failure subgraph 2** (Cart bug): FE → GW:`/cart` → CA:`/items`

**Healthy subgraph** (no failure): FE → GW:`/site` → SIT

Compare this with service-level topology where GW is one node — both failures flow through it, mixed together.

### Step 0a.4: Impact on anomaly detection

| Entity level | GW anomaly score | Detection result |
|-------------|-----------------|-----------------|
| **Service-level** | 0.15 (2.5% error rate, masked by 98% healthy /site traffic) | **Missed** — below threshold |
| **Endpoint-level: GW:`/checkout`** | 0.90 (45% error rate) | **Detected** |
| **Endpoint-level: GW:`/cart`** | 0.95 (50% error rate) | **Detected** |
| **Endpoint-level: GW:`/site`** | 0.02 (0.4% error rate, healthy) | No anomaly (correct) |

Endpoint clustering enables anomaly detection to fire on GW:`/checkout` and GW:`/cart` independently. These become separate `AnomalyEvent`s that feed into Story Construction (Part 0).

### What endpoint clustering does NOT do

Endpoint clustering is **not an RCA algorithm**. It does not rank root causes or compute Shapley values. It is a **preprocessing step** that:
- Refines the entity model (services → endpoints)
- Produces per-endpoint metrics and topology
- Enables anomaly detection at endpoint granularity
- Feeds higher-quality entities into Story, Graph, and Causal layers

All downstream algorithms (PPR, DoWhy GCM, BARO) work unchanged — they accept any graph and any metrics. The improvement comes from better input, not algorithm changes.

### Impact on downstream pipeline (preview)

With endpoint clustering active, the downstream pipeline changes as follows (detailed in Parts 0-2):

| Pipeline stage | Without endpoint clustering | With endpoint clustering |
|---------------|---------------------------|------------------------|
| **Anomaly detection** | GW anomaly missed (score 0.15) | Two separate anomalies: GW:`/checkout` (0.90) + GW:`/cart` (0.95) |
| **Story construction** | All failures merged into one Story (same GW service, close in time) | **Two separate Stories**: S₁ (checkout chain) and S₂ (cart chain), because GW:`/checkout` and GW:`/cart` are on different subgraphs (low `sim_topo`) |
| **Graph RCA** | PPR on mixed subgraph with GW as hub — visits spread | PPR on checkout-only subgraph — focused ranking |
| **Causal RCA** | Mixed causal model conflates two independent chains | Separate models per Story — clean causal chains |
| **RCA Verdict** | One verdict mixing two root causes | Two verdicts: "Deploy_DB caused checkout failure" + "Cart bug caused cart failure" |

> **The remaining Parts (0-2) continue with the checkout failure chain** (Story S₁). The endpoint clustering step has already separated it from the cart failure. The same RCA process would run independently on Story S₂ (cart chain), producing a separate verdict pointing to the cart bug.

---

## Part 0: Story Construction (the "Sorting Hat")

### Core idea

Before we can analyze root causes, we need to answer: "which anomalies belong to the same incident?" In our example, 5 services report anomalies and 1 deploy event is detected — all within 15 minutes. A human engineer would immediately group these into one incident. Story Construction automates this grouping.

Think of it as a sorting hat: each anomaly event arrives one by one, and the algorithm decides whether it belongs to an existing Story (incident) or starts a new one. The decision is based on how **similar** the new anomaly is to anomalies already in existing Stories — similar in time, close in topology, matching tags, compatible metric types.

This is what **Datadog Watchdog** does when it groups anomalies into "stories" ([source](https://www.datadoghq.com/blog/watchdog/)). See [rca-design.md](../docs/root-cause-analysis/rca-design.md) for the full algorithm.

### Step 0: Anomaly events arrive (in temporal order)

With endpoint clustering active (Part 0a), the anomaly detector fires events at **endpoint granularity** where available. Note that GW generates endpoint-level events (GW:`/checkout`, GW:`/cart`) instead of a single service-level event:

| Event | Time | Entity | Metric | Severity | Tags |
|-------|------|--------|--------|----------|------|
| A₀ | 09:42 | CA:`/items` | error_rate | 0.85 | env:prod, region:us-east |
| A₁ | 09:43 | GW:`/cart` | error_rate | 0.95 | env:prod, region:us-east |
| A₂ | 09:48 | DB | latency_p95 | 0.8 | env:prod, region:us-east |
| A₃ | 09:50 | PAY:`/charge` | latency_p95 | 0.9 | env:prod, region:us-east |
| A₄ | 09:50 | INV:`/check` | latency_p95 | 0.3 | env:prod, region:us-east |
| A₅ | 09:52 | GW:`/checkout` | error_rate | 0.9 | env:prod, region:us-east |
| A₆ | 09:55 | CH:`/process` | latency_p95 | 0.6 | env:prod, region:us-east |
| A₇ | 10:00 | FE | error_rate | 0.4 | env:prod, region:us-east |

Change events (from CI/CD webhook and error logs):

| Event | Time | Entity | Type | Metadata |
|-------|------|--------|------|----------|
| E₁ | 09:45 | DB | deploy | version=v2.1, change="bad index on orders" |
| E₂ | 09:40 | CA | bug | cart item rendering bug |

> **Without endpoint clustering**, the GW:`/cart` and GW:`/checkout` anomalies would not exist (GW's service-level score is 0.15 — below threshold). The anomaly detector would fire only on DB, PAY, INV, CH, CA, and FE — missing the gateway's role entirely.

### Step 1: Compute similarity between anomalies

The similarity function combines four dimensions (see [rca-design.md](../docs/root-cause-analysis/rca-design.md) §Anomaly similarity function):

`sim(Ai, Aj) = 0.4·sim_time + 0.3·sim_topo + 0.2·sim_tags + 0.1·sim_metric`

**Example 1**: When A₃ (PAY:`/charge`, 09:50) arrives and we compare it to A₂ (DB, 09:48):

| Component | Computation                                                                              | Value                   |
|-----------|------------------------------------------------------------------------------------------|-------------------------|
| `sim_time` | `exp(-\|2min\| / 10min)` = `exp(-0.2)` | 0.82 |
| `sim_topo` | `1 / (1 + 1)` (PAY:`/charge`→DB = 1 hop in endpoint topology)                            | 0.50                    |
| `sim_tags` | Same env, region → Jaccard ≈ 1.0                                                         | 1.00                    |
| `sim_metric` | latency↔latency = same category                                                          | 1.00                    |
| **sim(A₃, A₂)** | 0.4×0.82 + 0.3×0.50 + 0.2×1.0 + 0.1×1.0                                                  | **0.78**                |

0.78 > threshold (0.5) → **A₃ joins the same Story as A₂**.

**Example 2 (the key case)**: When A₁ (GW:`/cart`, 09:43) arrives, we compare it to A₀ (CA:`/items`, 09:42):

| Component | Computation                                                                 | Value |
|-----------|-----------------------------------------------------------------------------|-------|
| `sim_time` | `exp(-\|1min\| / 10min)` = `exp(-0.1)` | 0.90 |
| `sim_topo` | `1 / (1 + 1)` (GW:`/cart` → CA:`/items` = 1 hop)                            | 0.50 |
| `sim_tags` | Same env, region                                                            | 1.00 |
| `sim_metric` | error↔error = same category                                                 | 1.00 |
| **sim(A₁, A₀)** | 0.4×0.90 + 0.3×0.50 + 0.2×1.0 + 0.1×1.0                                     | **0.81** |

0.81 > threshold → **A₁ joins Story S₂ with A₀** (the cart failure chain).

**But can A₁ (GW:`/cart`) also match A₂ (DB, 09:48)?** Let's check:

| Component | Computation                                                                                    | Value                          |
|-----------|------------------------------------------------------------------------------------------------|--------------------------------|
| `sim_time` | `exp(-\| 5min\| / 10min)` = `exp(-0.5)`                                                        | 0.61 |
| `sim_topo` | `1 / (1 + 4)` (GW:`/cart` → CA → ... → DB = **4+ hops** in endpoint topology, or ∞ if no path) | **0.20**                       |
| `sim_tags` | Same env, region                                                                               | 1.00                           |
| `sim_metric` | error↔latency = different category                                                             | 0.70                           |
| **sim(A₁, A₂)** | 0.4×0.61 + 0.3×0.20 + 0.2×1.0 + 0.1×0.70                                                       | **0.57**                       |

0.57 is above threshold (0.5), but **lower** than the match to A₀ (0.81). More importantly: in the endpoint topology, GW:`/cart` and DB are on **different subgraphs** — there is no direct path from the cart chain to the checkout chain through GW. The topological similarity is very low (0.20).

**This is the critical separation.** Without endpoint clustering, GW is one node connecting both chains — `sim_topo` between any GW anomaly and DB would be higher (~0.33 for 2 hops). With endpoint clustering, GW:`/cart` and DB are topologically distant → they cluster into separate Stories.

### Step 2: Process all anomalies (online clustering)

Each anomaly is processed as it arrives. The algorithm attaches it to the best-matching active Story or creates a new one. With endpoint-level entities, the clustering produces **two Stories**:

| Event arrives | Best match in active Stories | sim score | Action |
|---------------|------------------------------|-----------|--------|
| A₀ (CA:`/items`, 09:42) | No active Stories | — | **Create Story S₂**, seed=A₀ |
| A₁ (GW:`/cart`, 09:43) | S₂ via A₀ (CA:`/items`) | 0.81 | Attach to S₂ (GW:`/cart`→CA = 1 hop) |
| A₂ (DB, 09:48) | S₂ via A₀: 0.57 (low topo sim) | 0.57 | **Create Story S₁**, seed=A₂ (better to start new — DB is topologically far from cart chain) |
| A₃ (PAY:`/charge`, 09:50) | S₁ via A₂ (DB) | 0.78 | Attach to S₁ (PAY→DB = 1 hop) |
| A₄ (INV:`/check`, 09:50) | S₁ via A₂ (DB) | 0.76 | Attach to S₁ (INV→DB = 1 hop) |
| A₅ (GW:`/checkout`, 09:52) | S₁ via A₃ (PAY) | 0.65 | Attach to S₁ (GW:`/checkout`→CH→PAY = 2 hops) |
| A₆ (CH:`/process`, 09:55) | S₁ via A₃ (PAY) | 0.69 | Attach to S₁ (CH→PAY = 1 hop) |
| A₇ (FE, 10:00) | S₁ via A₅ (GW:`/checkout`) | 0.61 | Attach to S₁ (FE→GW:`/checkout` = 1 hop) |

**Result: two separate Stories.**

- **Story S₁** (checkout chain): A₂(DB), A₃(PAY), A₄(INV), A₅(GW:`/checkout`), A₆(CH), A₇(FE) — 6 anomalies caused by DB deploy
- **Story S₂** (cart chain): A₀(CA), A₁(GW:`/cart`) — 2 anomalies caused by cart bug

**Why endpoint clustering makes the difference:** Without it, GW is one node. Both A₁ and A₅ would be "GW anomaly" — topologically close to both DB and CA. All anomalies would cluster into one Story, mixing two independent root causes. With endpoint clustering, GW:`/cart` and GW:`/checkout` are on different subgraphs → low topological similarity → separate Stories.

> **The remaining tutorial follows Story S₁** (the checkout failure chain). Story S₂ would follow the same RCA process independently, yielding a verdict pointing to the cart bug.

### Step 3: Attach change events

Deploy event E₁ (DB, 09:45) is checked against both Stories:
- **Story S₁**: Temporal 09:45 ∈ [09:48 - 10min, 10:00 + 5min] = [09:38, 10:05] → yes. Entity: DB ∈ S₁ entities → yes. **Attach E₁ to S₁.**
- **Story S₂**: Temporal 09:45 ∈ [09:42 - 10min, 09:43 + 5min] = [09:32, 09:48] → yes. Entity: DB ∉ {CA, GW:`/cart`} → **no**. E₁ not attached to S₂.

Cart bug event E₂ (CA, 09:40) is checked:
- **Story S₂**: Temporal 09:40 ∈ [09:32, 09:48] → yes. Entity: CA ∈ S₂ entities → yes. **Attach E₂ to S₂.**
- **Story S₁**: Entity: CA ∉ S₁ entities → **no**. E₂ not attached to S₁.

**Result**: Each Story gets only its relevant change event. No cross-contamination.

### Step 4: Extract story subgraph

From the global service topology, extract the induced subgraph over all entities in S₁ plus their 1-hop neighbors. In this case, all 5 services are already in the Story, so `G_S` = the full topology:

```plantuml
@startuml
title Story S₁: Subgraph G_S (all entities anomalous)

skinparam componentStyle rectangle

cloud "Deploy_DB\n(09:45)" as DEP #LightYellow
component "FE\n(anom: 0.4, 10:00)" as FE #LightYellow
component "CH\n(anom: 0.6, 09:55)" as CH #LightYellow
component "PAY\n(anom: 0.9, 09:50)" as PAY #Salmon
component "INV\n(anom: 0.3, 09:50)" as INV #LightGreen
component "DB\n(anom: 0.8, 09:48)" as DB #Salmon

DEP --> DB : attached event
FE --> CH
CH --> PAY
CH --> INV
PAY --> DB
INV --> DB
PAY --> CH : cycle

note bottom
  **Story S₁**
  T = [09:48, 10:00]
  Seeds = [A₁ (DB)]
  Anomalies = [DB, PAY, INV, CH, FE]
  Events = [Deploy_DB]
  G_S = this subgraph
end note

@enduml
```

### Story S₁ summary

| Field | Value |
|-------|-------|
| id | S₁ |
| T | [09:48, 10:00] (12-minute incident window) |
| seeds | [A₂: DB latency anomaly at 09:48] |
| anoms | [A₂(DB), A₃(PAY), A₄(INV), A₅(GW:`/checkout`), A₆(CH), A₇(FE)] — 6 anomalies |
| events | [E₁: Deploy_DB at 09:45] |
| G_S | Endpoint-level subgraph: FE→GW:`/checkout`→CH→PAY→DB, CH→INV→DB, PAY→CH cycle |

### Story S₂ summary

| Field  | Value                                              |
|--------|----------------------------------------------------|
| id     | S₂                                                 |
| T      | [09:42, 09:43] (1-minute window)                   |
| seeds  | [A₀: CA:`/items` error anomaly at 09:42]           |
| anoms  | [A₀(CA:`/items`), A₁(GW:`/cart`)] — 2 anomalies    |
| events | [E₂: Cart bug at 09:40]                            |
| G_S    | Endpoint-level subgraph: FE→GW:`/cart`→CA:`/items` |

**Story S₁ is the input to Graph and Causal RCA** (Parts 1-2). The time window `T = [09:48, 10:00]` is used for correlation computation. The subgraph `G_S` is the graph that PPR walks. The deploy event `E₁` is passed to both Graph (as special node) and Causal (as exogenous variable).

> **Note**: Parts 1 and 2 below use service-level names (DB, PAY, CH, INV, FE) for readability. With endpoint clustering, these would be endpoint-level entities (PAY:`/charge`, CH:`/process`, etc.), but the algorithm mechanics are identical — PPR and Shapley work on any graph.

---

## Part 1: Graph-based RCA (the "Ant Game")

> **Runs within Story S₁ scope.** The graph is `G_S` from Part 0. Correlations are computed **only within the Story time window T = [09:48, 10:00]** — NOT on baseline or "last N minutes". The deploy event `E₁` is included as a special node.

### Core idea

Imagine an ant walking on the service graph. The ant starts from where the user sees the problem (FE) and walks along service connections, preferring to visit services that are (a) more broken and (b) move together with the current service during the incident. After thousands of steps, the services the ant visits most often are the most likely root causes.

This is what algorithms like **Personalized PageRank** and **Random Walk with Restart** do. Used by: MicroRCA, MicroHECL, PyRCA, Watchdog, Davis AI.

### Step 1: Compute edge weights

An **edge weight** answers: "If the ant is at service A, how attractive is neighbor B?"

We want high weight only when:
- B looks broken (high anomaly score), AND
- A and B "move together" during the incident

#### What does "move together" mean?

During the incident (Story window T = [09:48, 10:00], a 12-minute window), we collect latency measurements every few seconds. If two services consistently spike at the same moments and drop at the same moments, they "move together" — their metrics are correlated.

**Important**: Correlation is computed only on edges that exist in the service topology (from traces), not on all possible metric pairs. For RED metrics (Rate, Errors, Duration), typical patterns:
- Duration ↔ Duration (latency propagates upstream)
- Duration → Errors (high latency causes timeouts → errors)
- Errors ↔ Errors (error propagation)
- Rate is usually independent

Think of it as synchronization:
- **High correlation (close to 1)**: when A spikes, B spikes at the same time. They are in sync.
- **Low correlation (close to 0)**: A and B move independently — no visible pattern.

#### How `move_together(A, B)` is computed

Take one metric from A and one from B. Line up their samples on the same timestamps inside the Story window. At each timestamp ask: *are both above their own window average, or both below?* That is one moment of agreement. The correlation score `r` summarizes the share of agreements across the whole window, normalized so the answer is in `[-1, +1]`:

- `r ≈ +1` — they rise and fall together (e.g. PAY latency tracks DB latency).
- `r ≈  0` — no consistent alignment (e.g. PAY latency vs SIT latency).
- `r ≈ -1` — they move in opposite directions (still co-movement; we use absolute value).

That is the essence of **Pearson correlation** — it weights each timestamp's pair of deviations by how far each value is from its own mean and divides by the spread of each series, so two series of different magnitudes (e.g. 200 ms vs 0.95 CPU) still produce the same answer when their shape matches.

```plantuml
@startuml
title "Move Together" Intuition

skinparam defaultTextAlignment center

note as N1
  High correlation (≈ 0.9):
  ─────────────────────────
  A: ─╱╲──╱╲──╱╲──
  B: ─╱╲──╱╲──╱╲──
  (Both spike at same moments)
end note

note as N2
  Low correlation (≈ 0.2):
  ─────────────────────────
  A: ─╱╲──╱╲──╱╲──
  B: ──╲╱───╱╲────╱
  (No visible pattern)
end note
@enduml
```

A and B usually have several metrics each (`cpu`, `mem`, `latency-90`). We compute `r` for each *compatible* pair (latency↔latency, latency→error, … per the metric matrix in [story-builder.md §3.2](../docs/architecture/story-builder.md#32-metrics)) and keep the strongest:

> **`move_together(A, B) = max |r|`** over compatible metric pairs of A and B.

**Implementation.** We do not write the correlation code ourselves. RCAEval ([`pc_pagerank`](https://github.com/phamquiluan/RCAEval), `granger_pagerank`, `circa`) computes per-edge correlations internally while building its dependency graph. We pass the Story-scoped metric DataFrame in and read ranked suspects out — see [rca-design.md, RCA Module Structure](../docs/root-cause-analysis/rca-design.md#rca-module-structure-rcaeval-aligned).

#### Important: Use incident window only (not baseline)

**Critical**: Correlation MUST be computed only on metrics from the **incident window T** (from Story S₁), NOT on "last 15 minutes" or baseline data.

**Why?** Including baseline (normal) data creates false correlations:

| Service | Baseline (09:30-09:48) | Incident (09:48-10:00) |
|---------|----------------------|----------------------|
| DB | stable 20ms | spike to 80ms |
| PAY | stable 40ms | spike to 150ms |
| SIT | stable 30ms | stable 30ms (healthy) |

If you correlate on the **full 30-minute window**:
- `corr(DB, PAY)` ≈ 0.85 ✓ (both spiked)
- `corr(DB, SIT)` ≈ 0.70 ✗ (both were stable for 18 min — false positive!)

If you correlate on **incident window only** (09:48-10:00):
- `corr(DB, PAY)` ≈ 0.85 ✓ (both spiked together)
- `corr(DB, SIT)` ≈ 0.10 ✓ (DB spiking, SIT stable — correctly low)

**Rule**: `T = [min(anomaly_time), max(anomaly_time)]` for all anomalies in the Story. Use only metric data points within T.

**Visual comparison:**

```mermaid
gantt
    title Wrong Approach: Correlation on Full Window (includes baseline)
    dateFormat HH:mm
    axisFormat %H:%M
    section DB
    stable 20ms :done, db1, 09:30, 18m
    spike 80ms :crit, db2, 09:48, 12m
    section PAY
    stable 40ms :done, pay1, 09:30, 18m
    spike 150ms :crit, pay2, 09:48, 12m
    section SIT
    stable 30ms :active, sit1, 09:30, 30m
```

*Note: DB and SIT both stable for 18 min → False correlation ~0.70!*

```mermaid
gantt
    title Correct Approach: Correlation on Incident Window Only
    dateFormat HH:mm
    axisFormat %H:%M
    section DB
    spike 80ms :crit, db, 09:48, 12m
    section PAY
    spike 150ms :crit, pay, 09:48, 12m
    section SIT
    stable 30ms :active, sit, 09:48, 12m
```

*Note: DB and PAY both spike → True correlation ~0.85. SIT stable, DB spikes → Correct low correlation ~0.10.*

#### Handling different anomaly start times (propagation delay)

Services don't become anomalous simultaneously — the failure propagates:

| Service | Anomaly started | Delay from DB |
|---------|----------------|---------------|
| DB | 09:48 | 0 min (root cause) |
| PAY | 09:50 | +2 min |
| CH | 09:55 | +7 min |
| FE | 10:00 | +12 min |

This creates a challenge: when correlating DB (starts 09:48) with FE (starts 10:00), the first 12 minutes show "DB spiking, FE normal" — which artificially lowers correlation.

**Propagation timeline:**

```mermaid
gantt
    title Failure Propagation Timeline (Story S₁)
    dateFormat HH:mm
    axisFormat %H:%M
    section DB
    anomaly starts :crit, db, 09:48, 12m
    section PAY
    anomaly starts :active, pay, 09:50, 10m
    section CH
    anomaly starts :active, ch, 09:55, 5m
    section FE
    anomaly starts :active, fe, 10:00, 1m
    section Window
    Correlation window T :milestone, t1, 09:48, 0m
    Correlation window T :milestone, t2, 10:00, 0m
```

*Delays: PAY +2 min, CH +7 min, FE +12 min (alert fires). All correlations computed within window T [09:48-10:00].*

**The problem illustrated:**

```mermaid
gantt
    title Correlation Challenge: DB vs FE (12 min delay)
    dateFormat HH:mm
    axisFormat %H:%M
    section DB
    spiking :crit, db, 09:48, 12m
    section FE
    normal :active, fe1, 09:48, 12m
    spiking :crit, fe2, 10:00, 1m
```

*First 12 minutes: DB spiking, FE normal → Artificially lowers correlation!*

**Three approaches:**

| Approach | Description | Complexity | Accuracy | Recommendation |
|----------|-------------|------------|----------|----------------|
| **Union window** | Use full Story window T for all pairs | Low | Medium | ✅ Start here |
| **Intersection window** | Use only overlapping anomaly periods | Low | Low (loses data) | ❌ Not recommended |
| **Time-shifted correlation** | Slide one metric to find optimal alignment | High | High | ✅ For production after MVP |

**Union window (recommended for MVP):**

```mermaid
gantt
    title Union Window Approach (MVP)
    dateFormat HH:mm
    axisFormat %H:%M
    section Window
    Story window T :milestone, t1, 09:48, 0m
    Story window T :milestone, t2, 10:00, 0m
    section DB
    metrics :crit, db, 09:48, 12m
    section FE
    metrics :active, fe, 09:48, 12m
```

*Use full window T for both. corr(DB, FE) ≈ 0.6 (somewhat lowered by delay).*

```python
T = [09:48, 10:00]  # Full Story window
metrics_DB = get_metrics(DB, T)  # 72 points at 10-sec interval
metrics_FE = get_metrics(FE, T)  # 72 points
corr = pearson(metrics_DB, metrics_FE)  # ~0.6 (somewhat lowered by delay)
```

**Intersection window (not recommended — loses data):**

```mermaid
gantt
    title Intersection Window Approach (loses data)
    dateFormat HH:mm
    axisFormat %H:%M
    section DB
    anomaly :crit, db, 09:48, 12m
    section FE
    anomaly :active, fe, 10:00, 1m
    section Overlap
    intersection :milestone, i, 10:00, 0m
```

*Only 0 minutes overlap! corr(DB, FE) = undefined (no data points).*

**Time-shifted correlation (for production):**

```mermaid
gantt
    title Time-Shifted Correlation (production)
    dateFormat HH:mm
    axisFormat %H:%M
    section DB
    original :crit, db, 09:48, 12m
    section FE
    original :active, fe, 10:00, 1m
    shifted -12min :done, fes, 09:48, 1m
```

*Shift FE left by 12 min to align with DB start. corr(DB, FE_shifted) ≈ 0.85 (much higher!).*

```python
# For pairs with delay > 2 min, search for optimal shift
best_corr = 0
best_shift = 0
for shift in [0, 1, 2, ..., 15] minutes:
    FE_shifted = shift_left(FE, shift)  # FE starts at 09:48 instead of 10:00
    corr = pearson(DB, FE_shifted)
    if corr > best_corr:
        best_corr = corr
        best_shift = shift
# Result: best_corr = 0.85 at shift = 12 min
```

**Hybrid approach (recommended):**
```python
def compute_edge_weight(A, B, story_T, anomaly_times):
    # 1. Use union window for all pairs
    metrics_A = get_metrics(A, story_T)
    metrics_B = get_metrics(B, story_T)
    
    # 2. Compute base correlation
    base_corr = pearson(metrics_A, metrics_B)
    
    # 3. For pairs with large delay, try time-shifted correlation
    delay = abs(anomaly_times[A] - anomaly_times[B])
    if delay > 2 minutes:
        shifted_corr = max_shifted_correlation(metrics_A, metrics_B, max_shift=15)
        corr = max(base_corr, shifted_corr)  # Use the better one
    else:
        corr = base_corr
    
    # 4. Edge weight = correlation × anomaly
    weight = corr × max(anomaly_score(A), anomaly_score(B))
    return weight
```

#### Computing the weight

For each edge A → B:

> **edge_weight(A → B) = anomaly_score(B) × move_together(A, B)**

This ensures:
- If B is normal (anomaly ≈ 0) → weight is low, even if B normally tracks A
- If A and B don't move together now (correlation ≈ 0) → weight is low, even if B is broken
- High weight = B is broken AND its behavior tracks A's behavior

#### Our example numbers

Assume these "move together" scores (measured from incident window metrics):

| Edge | move_together | anomaly(target) | edge_weight |
|---|---|---|---|
| FE → CH | 0.70 | 0.6 | 0.42 |
| CH → PAY | 0.90 | 0.9 | 0.81 |
| CH → INV | 0.20 | 0.3 | 0.06 |
| PAY → DB | 0.95 | 0.8 | 0.76 |
| INV → DB | 0.50 | 0.8 | 0.40 |
| PAY → CH | 0.40 | 0.6 | 0.24 |

```plantuml
@startuml
title Step 1: Edge Weights Computed (with Deploy Event)

skinparam componentStyle rectangle

cloud "Deploy_DB\n(09:45)" as DEP #LightYellow
component "FE\n(anom: 0.4)" as FE #LightYellow
component "CH\n(anom: 0.6)" as CH #LightYellow
component "PAY\n(anom: 0.9)" as PAY #Salmon
component "INV\n(anom: 0.3)" as INV #LightGreen
component "DB\n(anom: 0.8)" as DB #Salmon

DEP --> DB : w=0.95\n(timestamp match:\nanomaly starts\n15min after deploy)
FE --> CH : w=0.42
CH --> PAY : **w=0.81**
CH --> INV : w=0.06
PAY --> DB : **w=0.76**
INV --> DB : w=0.40
PAY --> CH : w=0.24

note right of DEP
  Deploy event treated as
  special node. High weight
  to DB because DB anomaly
  starts right after deploy.
end note

note right of PAY
  Heaviest service edges:
  CH→PAY (0.81) and
  PAY→DB (0.76)
  form the main
  anomaly propagation path
end note
@enduml
```

### Step 2: Normalize to choice probabilities

The ant at each node must choose one neighbor. We convert raw weights to probabilities (chances that sum to 100%).

**Rule**: At node A, probability of choosing neighbor B = weight(A→B) / sum of all outgoing weights from A.

| At node | Outgoing options | Raw weights | Probabilities |
|---|---|---|---|
| FE | → CH | 0.42 | 100% (only option) |
| CH | → PAY, → INV | 0.81, 0.06 | 93%, 7% |
| PAY | → DB, → CH | 0.76, 0.24 | 76%, 24% |
| INV | → DB | 0.40 | 100% (only option) |
| DB | (no outgoing) | — | teleport back to FE |

```plantuml
@startuml
title Step 2: Choice Probabilities

skinparam componentStyle rectangle

component "FE" as FE
component "CH" as CH
component "PAY" as PAY
component "INV" as INV
component "DB" as DB

FE --> CH : 100%
CH --> PAY : **93%**
CH --> INV : 7%
PAY --> DB : **76%**
PAY --> CH : 24%
INV --> DB : 100%

note bottom of DB
  DB has no outgoing edges.
  Ant teleports back to FE.
end note
@enduml
```

### Step 3: Run the ant walk

#### Where does the ant start?

PPR doesn't really have *one* starting node — it has a **restart distribution** `r`. The ant teleports back to a node sampled from `r` with probability ρ at every step, so `r` is the actual decision. The first iteration's vector is irrelevant — PPR converges to the same equilibrium regardless of how it's initialized.

Three standard recipes for `r`, in increasing specificity:

| Recipe | `r` definition | When to use |
|---|---|---|
| **Anomaly-weighted** | `r_i = anomaly_score(node_i) / Σ anomaly_score(node_j)` | Default. Most-broken nodes attract teleports without nominating any "symptom"; matches MicroRCA, Watchdog-style PPR, RCAEval `pc_pagerank`. |
| **Seed-weighted** | `r` concentrated on the Story seeds (the first anomalies that triggered Story creation) | Trusts arrival timestamps from the realtime detector — early anomalies are usually closest to the root. |
| **Symptom-based** | `r` lives on the user-facing service (or BT entry point) | Cleanest when the system designates a symptom node; ant walks "backwards" from impact toward cause. |

The walk in this case study uses the **symptom-based** flavour for clarity (`r` = FE only), so the visual narrative is "ant explores from where the user feels the pain". In production we recommend **anomaly-weighted** — no need to pick a symptom and severity is already in `[0, 1]` from §B.1.c.

When a Story has multiple disconnected seeds, run PPR once per seed cluster and merge the rankings rather than smearing `r` across them.

#### How the walk proceeds

At each step:
- With 85% chance: follow an outgoing edge using the probabilities above
- With 15% chance: **teleport** to a node sampled from `r` (here = FE)

The 15% teleport is a standard technique called "damping factor" in PageRank. It prevents the ant from getting stuck in loops and guarantees convergence to a unique stationary distribution.

```plantuml
@startuml
title Step 3: Ant Walk Simulation (conceptual)

skinparam defaultTextAlignment center

actor "Ant" as Ant
participant "FE" as FE
participant "CH" as CH
participant "PAY" as PAY
participant "INV" as INV
participant "DB" as DB

== Round 1 ==
Ant -> FE : Start here (symptom)
FE -> CH : 100% → go to CH
CH -> PAY : 93% → go to PAY
PAY -> DB : 76% → go to DB
note over DB : Dead end → teleport to FE

== Round 2 ==
Ant -> FE : Teleport back
FE -> CH : → CH
CH -> PAY : 93% → PAY again
PAY -> CH : 24% → back to CH (loop!)
CH -> PAY : 93% → PAY again
PAY -> DB : 76% → DB

== After 10,000 steps ==
note over FE, DB
  Visit counts (approximate):
  ───────────────────────────
  FE:  1200  (12%)
  CH:  2100  (21%)
  PAY: 3500  (35%) ← highest
  INV:  200   (2%)
  DB:  3000  (30%) ← second
  ───────────────────────────
  Ranking: PAY > DB > CH > FE > INV
end note
@enduml
```

### Step 4: Read the ranking

After many steps, services visited most often are the most suspicious:

| Rank | Service | Visit share | Interpretation |
|---|---|---|---|
| 1 | PAY | ~35% | Most anomalous + on main propagation path |
| 2 | DB | ~30% | Highly anomalous, reached via heavy PAY→DB edge |
| 3 | CH | ~21% | Moderately anomalous, hub node |
| 4 | FE | ~12% | Symptom node (gets visits from teleports) |
| 5 | INV | ~2% | Barely involved (low correlation with CH) |

**Graph-based verdict**: PAY and DB are the main suspects. INV is cleared.

**Limitation visible here**: PAY ranks above DB because it sits at a well-connected junction (receives traffic from CH, sends to DB, loops back to CH). The graph method cannot distinguish "PAY is broken because DB is broken" from "PAY is the origin." This is where causal RCA adds value.

---

## Part 2: Causal RCA (the "What-If Simulator")

> **Runs within Story S₁ scope, on top-K suspects from Part 1.** The DAG is derived from Story's `G_S` (cycles broken by temporal order of anomalies). The deploy event `E₁` is modeled as an exogenous variable.

### Core idea

Build a simple model of how metrics depend on each other. Then ask: "If I magically fix service X to its normal state, how much does the user-visible problem (FE error rate) improve?" The service whose fix helps the most is the root cause.

This is what **DoWhy GCM**, **PyRCA (causal mode)**, and **RUN** do.

### Step 1: Build a causal graph between metrics

Instead of modeling services, we model **metrics** and their causal relationships. An edge means "changes in the parent **cause** changes in the child."

For our example:

- DB_latency → PAY_latency (slow DB causes slow PAY)
- DB_latency → INV_latency (slow DB causes slightly slow INV)
- PAY_latency → CH_latency (slow PAY causes slow CH)
- INV_latency → CH_latency (slow INV contributes to slow CH)
- CH_latency → FE_error_rate (slow CH causes FE timeouts → errors)

**Important**: This graph must be a **DAG** (no cycles). Even though the service topology has a cycle (PAY → CH), the causal graph models the dominant direction of metric influence, which flows from DB upward to FE.

```plantuml
@startuml
title Step 1: Causal Graph with Deploy Event and Temporal Ordering

skinparam rectangle {
  BackgroundColor #FFEEEE
  BorderColor #663333
}

cloud "Deploy_DB(t)\n09:45" as DEP #LightYellow
rectangle "DB_latency(t)\n20 → 80 ms" as DBL
rectangle "PAY_latency(t+2min)\n40 → 150 ms" as PAYL
rectangle "INV_latency(t+2min)\n45 → 60 ms" as INVL
rectangle "CH_latency(t+6min)\n50 → 120 ms" as CHL
rectangle "FE_error_rate(t+15min)\n1% → 8%" as FEE

DEP --> DBL : causes\n(exogenous)
DBL --> PAYL : causes\n(~2min lag)
DBL --> INVL : causes\n(~2min lag)
PAYL --> CHL : causes\n(~4min lag)
INVL --> CHL : causes\n(minor)
CHL --> FEE  : causes\n(~9min lag)

note bottom
  Temporal causal graph with time lags.
  Deploy at 09:45 → DB slow at 09:46
  → PAY slow at 09:48 → CH slow at 09:52
  → FE errors at 10:00 (15min total).

  This is a DAG (no cycles).
  Deploy is an exogenous variable.
end note
@enduml
```

**How is the causal graph built?** Three approaches:
- **From topology**: Take service dependency graph, break cycles (e.g., remove PAY→CH loop), map to metric-level edges
- **Temporal causal discovery**: Use Granger causality or Neural Granger to learn time-lagged edges (X(t) → Y(t+Δ)) from metrics. Naturally acyclic across time.
- **Static causal discovery**: Use PC, LiNGAM, GES on snapshot data (ignores temporal order)

**Note on temporality**: The example uses simplified static equations for readability. Real implementations should use temporal methods (Granger) to capture propagation delays (09:45→10:00).

### Step 2: Fit causal equations from historical data

Using weeks of **normal operation data**, the system learns simple equations for how each metric depends on its parents.

Think of it as: "normally, when DB_latency is X ms, what is PAY_latency?"

#### What is a "causal equation"?

A causal equation describes the relationship between a metric and its causes. The simplest form is a linear equation (like from high school math):

> output = baseline + coefficient × input + noise

Where:
- **baseline** = the value when input is zero (intercept)
- **coefficient** = how much the output changes per unit change in input (slope)
- **noise** = random fluctuations that the model can't explain

#### Our example equations (static version)

Learned from 4 weeks of normal data. **Note**: These are simplified static equations. A temporal model would include time lags (see Granger causality).

| Equation | Meaning |
|---|---|
| DB_lat = 15 + 0.25 × DB_load + **45 × Deploy_DB** + noise | DB latency depends on load and deploy. Deploy adds 45ms penalty (bad index) |
| PAY_lat = 5 + 1.2 × DB_lat + noise | For every 1ms DB slows down, PAY slows by 1.2ms |
| INV_lat = 30 + 0.2 × DB_lat + noise | INV is less sensitive to DB (different queries) |
| CH_lat = 8 + 0.7 × PAY_lat + 0.3 × INV_lat + noise | CH depends on both PAY and INV |
| FE_err = -2 + 0.08 × CH_lat + noise | Higher CH latency → more FE timeouts → higher error rate |

Where **Deploy_DB** is a time-series variable:
- Deploy_DB(t) = 0 for t < 09:45
- Deploy_DB(t) = 1 for t ≥ 09:45

```plantuml
@startuml
title Step 2: Causal Equations (learned from normal data)

start
:Learn equations from 4 weeks\nof normal operation data;

note right
  Deploy_DB(t) = 0 before 09:45, 1 after
  DB_lat = 15 + 0.25×DB_load + 45×Deploy_DB
  PAY_lat = 5 + 1.2 × DB_lat
  INV_lat = 30 + 0.2 × DB_lat
  CH_lat  = 8 + 0.7 × PAY_lat + 0.3 × INV_lat
  FE_err  = -2 + 0.08 × CH_lat
end note

:Verify on normal data;
note right
  DB_lat = 20 ms (normal)
  ─────────────────────────
  PAY_lat = 5 + 1.2×20 = 29 ms ✓
  INV_lat = 30 + 0.2×20 = 34 ms ✓
  CH_lat = 8 + 0.7×29 + 0.3×34 = 38.5 ms ✓
  FE_err = -2 + 0.08×38.5 = 1.08% ✓
end note

stop
@enduml
```

### Step 3: Predict incident using the model

Feed the incident DB_latency (80 ms) into the equations:

| Step | Computation | Result |
|---|---|---|
| DB_latency (observed) | 80 ms | input |
| PAY_lat | 5 + 1.2 × 80 | **101 ms** |
| INV_lat | 30 + 0.2 × 80 | **46 ms** |
| CH_lat | 8 + 0.7 × 101 + 0.3 × 46 | **92.5 ms** |
| FE_err | -2 + 0.08 × 92.5 | **5.4%** |

Model predicts FE error of 5.4% if DB alone is the cause. Actual FE error is 8%, so other factors (noise, PAY's own issues) also contribute. This gap is expected and handled by the Shapley attribution step.

### Step 4: Counterfactual — "What if I fix X?"

For each suspect (including the deploy event), ask: "What if this service/event had been normal during the incident?"

#### Counterfactual 0: What if no deploy? (fix Deploy_DB)

Set Deploy_DB := 0 (as if the deploy never happened):

| Step | Computation | Result |
|---|---|---|
| Deploy_DB (fixed) | 0 | no deploy |
| DB_lat | 15 + 0.25 × normal_load + 45 × 0 | **20 ms** (normal) |
| PAY_lat | 5 + 1.2 × 20 | 29 ms |
| INV_lat | 30 + 0.2 × 20 | 34 ms |
| CH_lat | 8 + 0.7 × 29 + 0.3 × 34 | 38.5 ms |
| FE_err | -2 + 0.08 × 38.5 | **1.08%** |

**Effect of preventing deploy**: FE error drops from 8% to 1.08% → improvement of **6.92 pp**. The deploy is the ultimate root cause.

#### Counterfactual 1: Fix DB (set DB_latency back to 20 ms, keep deploy)

| Step | Computation | Result |
|---|---|---|
| DB_lat (fixed) | 20 ms | forced normal |
| PAY_lat | 5 + 1.2 × 20 | 29 ms |
| INV_lat | 30 + 0.2 × 20 | 34 ms |
| CH_lat | 8 + 0.7 × 29 + 0.3 × 34 | 38.5 ms |
| FE_err | -2 + 0.08 × 38.5 | **1.08%** |

**Effect of fixing DB**: FE error drops from 8% to 1.08% → improvement of **6.92 percentage points**.

#### Counterfactual 2: Fix PAY (set PAY_latency back to 29 ms, keep DB broken)

Here we force PAY to its normal value but leave DB slow. This tests: "is PAY independently causing problems, or just propagating DB's problem?"

| Step | Computation | Result |
|---|---|---|
| DB_lat (still broken) | 80 ms | not fixed |
| PAY_lat (fixed) | 29 ms | forced normal |
| INV_lat | 30 + 0.2 × 80 | 46 ms |
| CH_lat | 8 + 0.7 × 29 + 0.3 × 46 | 42.1 ms |
| FE_err | -2 + 0.08 × 42.1 | **1.37%** |

**Effect of fixing PAY alone**: FE error drops from 8% to 1.37% → improvement of **6.63 pp**.

#### Counterfactual 3: Fix INV (set INV_latency back to 34 ms, keep everything else broken)

| Step | Computation | Result |
|---|---|---|
| DB_lat (still broken) | 80 ms | not fixed |
| PAY_lat | 5 + 1.2 × 80 | 101 ms |
| INV_lat (fixed) | 34 ms | forced normal |
| CH_lat | 8 + 0.7 × 101 + 0.3 × 34 | 89.0 ms |
| FE_err | -2 + 0.08 × 89.0 | **5.12%** |

**Effect of fixing INV alone**: FE error drops from 8% to 5.12% → improvement of **2.88 pp**.

```plantuml
@startuml
title Step 4: Counterfactual Results

skinparam defaultTextAlignment center

actor "SRE" as SRE
participant "Causal\nEngine" as CE

SRE -> CE : "Why is FE error at 8%?"

== Counterfactual 0: No deploy ==
CE -> CE : Set Deploy_DB := 0\nRecompute from DB onward
CE --> SRE : FE_err drops to 1.08%\n**Improvement: 6.92 pp**\nDeploy is root cause!

== Counterfactual 1: Fix DB ==
CE -> CE : Set DB_lat := 20 ms\n(but keep Deploy_DB=1)\nRecompute downstream
CE --> SRE : FE_err drops to 1.08%\n**Improvement: 6.92 pp**

== Counterfactual 2: Fix PAY ==
CE -> CE : Set PAY_lat := 29 ms\n(keep DB broken)\nRecompute downstream
CE --> SRE : FE_err drops to 1.37%\n**Improvement: 6.63 pp**

== Counterfactual 3: Fix INV ==
CE -> CE : Set INV_lat := 34 ms\n(keep DB broken)\nRecompute downstream
CE --> SRE : FE_err drops to 5.12%\n**Improvement: 2.88 pp**

note over CE
  Simple ranking by improvement:
  0. Deploy_DB — 6.92 pp (ultimate cause)
  1. DB  — 6.92 pp (same as deploy)
  2. PAY — 6.63 pp
  3. INV — 2.88 pp
end note
@enduml
```

### Step 5: Shapley attribution (fair credit splitting)

The simple "fix one at a time" approach has a problem: **DB and PAY scores are close** because fixing PAY also cuts off DB's propagation path. We need a fairer method.

#### What is the problem?

When Deploy_DB is the ultimate root cause and DB/PAY are just propagating the deploy's effect, simple counterfactuals give similar scores to all three (6.92, 6.92, 6.63 pp). Simple one-at-a-time scoring can't distinguish the ultimate cause from propagators.

#### What are Shapley values?

Shapley values come from game theory (invented by Lloyd Shapley, Nobel Prize 2012). The idea is simple:

> To fairly assign credit to each player, check what happens when you add each player to **every possible combination** of other players.

In RCA context:
- "Players" = suspects (Deploy_DB event, DB, PAY, INV services)
- "Game value" = how much FE error improves when a set is fixed
- Shapley value of suspect X = average improvement X adds across all combinations

#### Computing Shapley values for our example

With 4 suspects (Deploy_DB, DB, PAY, INV), we evaluate all combinations. **Simplification**: Since fixing Deploy_DB is equivalent to fixing DB (both bring DB_lat to 20ms), we'll compute Shapley for 3 suspects (DB, PAY, INV) and note that Deploy_DB would get the same score as DB in a full analysis.

| Fixed services | FE_err | Improvement vs. no fix (8%) |
|---|---|---|
| None | 8.00% | 0.00 pp |
| {DB} | 1.08% | 6.92 pp |
| {PAY} | 1.37% | 6.63 pp |
| {INV} | 5.12% | 2.88 pp |
| {DB, PAY} | 1.08% | 6.92 pp |
| {DB, INV} | 1.08% | 6.92 pp |
| {PAY, INV} | 1.08% | 6.92 pp |
| {DB, PAY, INV} | 1.08% | 6.92 pp |

Note: {DB, PAY} gives same result as {DB} alone — because fixing DB already normalizes PAY through the causal chain.

**Shapley calculation for DB** (check DB's marginal contribution in each ordering):

| Add DB to... | Without DB | With DB | DB's marginal contribution |
|---|---|---|---|
| {} (empty) | 8.00% | 1.08% | 6.92 pp |
| {PAY} | 1.37% | 1.08% | 0.29 pp |
| {INV} | 5.12% | 1.08% | 4.04 pp |
| {PAY, INV} | 1.08% | 1.08% | 0.00 pp |

Average marginal contribution of DB = (6.92 + 0.29 + 4.04 + 0.00) / 4 = **2.81 pp**

**Shapley calculation for PAY**:

| Add PAY to... | Without PAY | With PAY | PAY's marginal contribution |
|---|---|---|---|
| {} | 8.00% | 1.37% | 6.63 pp |
| {DB} | 1.08% | 1.08% | 0.00 pp |
| {INV} | 5.12% | 1.08% | 4.04 pp |
| {DB, INV} | 1.08% | 1.08% | 0.00 pp |

Average = (6.63 + 0.00 + 4.04 + 0.00) / 4 = **2.67 pp**

**Shapley calculation for INV**:

| Add INV to... | Without INV | With INV | INV's marginal contribution |
|---|---|---|---|
| {} | 8.00% | 5.12% | 2.88 pp |
| {DB} | 1.08% | 1.08% | 0.00 pp |
| {PAY} | 1.37% | 1.08% | 0.29 pp |
| {DB, PAY} | 1.08% | 1.08% | 0.00 pp |

Average = (2.88 + 0.00 + 0.29 + 0.00) / 4 = **0.79 pp**

#### Final Shapley-based ranking

| Rank | Service/Event | Shapley value | Interpretation |
|---|---|---|---|
| 0 | **Deploy_DB** | ~2.81 pp | Ultimate root cause (would score same as DB in full analysis) |
| 1 | **DB** | 2.81 pp | Largest fair contribution among services |
| 2 | PAY | 2.67 pp | High because it propagates DB's problem |
| 3 | INV | 0.79 pp | Minor contributor |

Shapley values sum to: 2.81 + 2.67 + 0.79 = 6.27 pp (close to total improvement of 6.92 pp; gap is due to nonlinear interactions and rounding).

**Note**: In a full Shapley analysis including Deploy_DB as a player, it would score ~2.81 pp (same as DB) because they are causally equivalent in this model.

```plantuml
@startuml
title Step 5: Shapley Attribution Result

skinparam defaultTextAlignment center

rectangle "Total FE error improvement: 6.92 pp" as Total #LightGray

cloud "Deploy_DB\nShapley: ~2.81 pp\n(41%)" as DEP #Gold
rectangle "DB\nShapley: 2.81 pp\n(41%)" as DB #Salmon
rectangle "PAY\nShapley: 2.67 pp\n(39%)" as PAY #LightYellow
rectangle "INV\nShapley: 0.79 pp\n(12%)" as INV #LightGreen

Total --> DEP
Total --> DB
Total --> PAY
Total --> INV

note bottom of DEP
  Deploy_DB is the
  ULTIMATE ROOT CAUSE
  (bad index deployed at 09:45)
end note

note bottom of DB
  DB has highest service
  Shapley value (proximate cause)
end note

note bottom of PAY
  PAY score is close to DB
  because it propagates DB's problem.
  But Shapley correctly ranks DB higher.
end note
@enduml
```

**Key insight**: Shapley values correctly identify DB as the root cause even though PAY's simple counterfactual score (6.63 pp) was almost as high as DB's (6.92 pp). The fair averaging across combinations reveals that DB's contribution is more fundamental.

---

## Part 2b: Temporal Causal Discovery (the "Time Machine")

### The cycle problem

Part 2 used a **static causal graph** — a DAG built by hand from the service topology with cycles removed. We simply dropped the PAY→CH retry edge because "the dominant causal direction flows from DB to FE." This works for a 5-service example, but in real systems it breaks down:

| Problem | Example | Why it matters |
|---------|---------|---------------|
| Real topologies have many cycles | A→B→C→A, retries, callbacks, shared caches, bidirectional gRPC streams | You can't just "pick the dominant direction" — both directions may carry causal influence at different times |
| Cycle breaking is arbitrary | Remove PAY→CH? Or CH→PAY? Different choices → different DAGs → different Shapley values | Results depend on a human judgment call, not data |
| Multiple causal paths coexist | During normal operation CH→PAY (request), during overload PAY→CH (backpressure/retry) | Static models can't represent that causality direction changes depending on system state |
| Scale | 50+ services, 200+ edges, dozens of cycles | Manual cycle-breaking is impractical |

**Temporal causal discovery solves this** by adding a dimension that makes cycles impossible: **time**. Instead of asking "does PAY cause CH?" (ambiguous if both directions exist), we ask "does PAY's **past** predict CH's **future**?" This is always a one-way question — the past can influence the future, never the reverse. Even in a fully cyclic service graph, the time-unrolled version is always a DAG.

### What is Granger causality?

Granger causality (Clive Granger, Nobel Prize 2003) is a statistical test for whether one time series **helps predict** another:

> **X Granger-causes Y** if: knowing the past values of X (in addition to the past values of Y itself) improves the prediction of Y's future values.

Key distinction from regular correlation:
- **Correlation**: "X and Y move together" (could be X→Y, Y→X, or both caused by Z)
- **Granger causality**: "X's past predicts Y's future better than Y's own past alone" (directional, temporal)

### Granger causality step by step (our example)

We want to check: does DB_latency Granger-cause PAY_latency? In plain English: do past DB latency values help predict future PAY latency, beyond what PAY's own history already tells us?

#### Step G1: Collect time-series data

From 4 weeks of normal operation, sample metrics every 1 minute. We get two time series:

| Time (t) | DB_lat(t) | PAY_lat(t) |
|-----------|-----------|------------|
| 00:00 | 19 ms | 28 ms |
| 00:01 | 21 ms | 29 ms |
| 00:02 | 18 ms | 27 ms |
| 00:03 | 22 ms | 31 ms |
| 00:04 | 20 ms | 29 ms |
| ... | ... | ... |

Thousands of rows over 4 weeks.

#### Step G2: Build the "Y-only" model (baseline)

First, try to predict PAY_lat using only PAY's own past values. This is called an **autoregressive model** — "auto" = self, "regressive" = predicting from past.

The simplest form with 3 time lags:

> PAY_lat(t) = a₁·PAY_lat(t-1) + a₂·PAY_lat(t-2) + a₃·PAY_lat(t-3) + noise

**What are time lags?** A time lag means "the value from N steps ago." If we sample every 1 minute:
- `PAY_lat(t-1)` = PAY latency 1 minute ago
- `PAY_lat(t-2)` = PAY latency 2 minutes ago
- `PAY_lat(t-3)` = PAY latency 3 minutes ago

The model learns coefficients `a₁, a₂, a₃` from historical data using ordinary linear regression (fitting a straight line through data points, but in multiple dimensions).

Suppose the fitted model gives:
> PAY_lat(t) = 0.6·PAY_lat(t-1) + 0.25·PAY_lat(t-2) + 0.1·PAY_lat(t-3)

This model's prediction error (how far off it is on average) = **RSS_baseline = 450** (sum of squared errors over the test period).

#### Step G3: Build the "Y + X" model (extended)

Now add DB_latency's past to the prediction:

> PAY_lat(t) = a₁·PAY_lat(t-1) + a₂·PAY_lat(t-2) + a₃·PAY_lat(t-3)
>            + b₁·DB_lat(t-1) + b₂·DB_lat(t-2) + b₃·DB_lat(t-3) + noise

Same linear regression, but with 6 inputs instead of 3. The model now has access to DB's past — if DB's past helps predict PAY's future, it will use it.

Suppose the fitted model gives:
> PAY_lat(t) = 0.3·PAY_lat(t-1) + 0.1·PAY_lat(t-2) + 0.05·PAY_lat(t-3)
>            + **0.8·DB_lat(t-1)** + **0.35·DB_lat(t-2)** + 0.05·DB_lat(t-3)

This model's prediction error = **RSS_extended = 180**.

Notice: the coefficient on `DB_lat(t-1)` is 0.8 — DB's latency 1 minute ago is the strongest predictor of PAY's current latency. This makes physical sense: PAY queries DB, so when DB slows down, PAY slows down ~1 minute later.

#### Step G4: Statistical test (F-test)

Compare the two models:
- Baseline (PAY only): RSS = 450
- Extended (PAY + DB): RSS = 180

The **F-test** asks: "Is the improvement from 450 to 180 statistically significant, or could it be random chance?"

> F = ((RSS_baseline - RSS_extended) / number_of_added_variables) / (RSS_extended / degrees_of_freedom)
> F = ((450 - 180) / 3) / (180 / (N - 6)) = 90 / (180 / (N - 6))

For large N (thousands of data points), this F-value is very large → **p-value ≈ 0.0001** (extremely unlikely to be chance).

**Conclusion: DB_latency Granger-causes PAY_latency** (p < 0.05). The past of DB helps predict the future of PAY.

#### Step G5: Check the reverse direction

Now test: does PAY Granger-cause DB? Build:
> DB_lat(t) = ... + b₁·PAY_lat(t-1) + b₂·PAY_lat(t-2) + b₃·PAY_lat(t-3)

If adding PAY's past does **not** significantly improve DB prediction → PAY does NOT Granger-cause DB.

In our example: DB is the upstream database. PAY's latency doesn't cause DB to slow down (it's the other way around). So the F-test gives a low F-value → p > 0.05 → **no Granger causality from PAY to DB**.

**This is how Granger resolves cycles**: even though the service graph has PAY→DB and DB←PAY (bidirectional at the service level), the Granger test finds that **only** DB→PAY is causal in the temporal sense. The cycle is broken by data, not by human judgment.

### The PAY↔CH cycle: how time resolves it

The most interesting case in our topology is the PAY→CH→PAY cycle (PAY calls CH during retry/callback). In the static model, we arbitrarily dropped one direction. Granger causality resolves this properly:

**Test 1: Does PAY Granger-cause CH?**

During normal operation, when PAY slows down, CH slows down ~4 minutes later (CH waits for PAY responses). PAY's past predicts CH's future → **yes, PAY Granger-causes CH** with lag ~4 min.

**Test 2: Does CH Granger-cause PAY?**

During overload, CH may send retry requests to PAY, adding load. But this is a weak, intermittent effect. CH's past does NOT significantly improve PAY prediction → **no, CH does not Granger-cause PAY** (p > 0.05).

Result: the temporal causal graph has PAY→CH but **not** CH→PAY. The cycle is broken by the data itself.

**But what if both directions are significant?** In some systems, both CH→PAY and PAY→CH could be Granger-causal (e.g., bidirectional gRPC streaming). Then:
- Both edges appear in the temporal graph, but at **different time lags**: PAY(t) → CH(t+4min) and CH(t) → PAY(t+1min)
- In the time-unrolled graph (see below), these are edges between different time slices → **still no cycle**

### Time-unrolled graph: why it's always a DAG

The key insight: when we add time, we can "unroll" the graph across time slices. Each service gets a separate node per time step. Edges only go forward in time → **impossible to form a cycle**.

```plantuml
@startuml
title Time-Unrolled Graph (always a DAG, even with service-level cycles)

skinparam rectangle {
  BackgroundColor #EEEEFF
  BorderColor #333366
}

rectangle "t = 09:45" as T0 {
  rectangle "Deploy_DB" as DEP_0 #LightYellow
}

rectangle "t = 09:46" as T1 {
  rectangle "DB(09:46)" as DB_1 #Salmon
  rectangle "PAY(09:46)" as PAY_1
  rectangle "CH(09:46)" as CH_1
}

rectangle "t = 09:48" as T2 {
  rectangle "DB(09:48)" as DB_2 #Salmon
  rectangle "PAY(09:48)" as PAY_2 #Salmon
  rectangle "INV(09:48)" as INV_2
}

rectangle "t = 09:52" as T3 {
  rectangle "PAY(09:52)" as PAY_3 #Salmon
  rectangle "CH(09:52)" as CH_3 #LightYellow
  rectangle "INV(09:52)" as INV_3
}

rectangle "t = 10:00" as T4 {
  rectangle "CH(10:00)" as CH_4 #LightYellow
  rectangle "FE(10:00)" as FE_4 #LightYellow
}

DEP_0 -down-> DB_1 : deploy causes\nDB degradation\n(1 min lag)

DB_1 -down-> PAY_2 : DB(t) → PAY(t+2)\nGranger-causal
DB_1 -down-> INV_2 : DB(t) → INV(t+2)\nGranger-causal

PAY_2 -down-> CH_3 : PAY(t) → CH(t+4)\nGranger-causal

INV_2 -down-> CH_3 : INV(t) → CH(t+4)\nweak Granger

CH_3 -down-> FE_4 : CH(t) → FE(t+8)\nGranger-causal

note bottom
  **Key observation**: All edges go DOWN (forward in time).
  Even though PAY↔CH is cyclic in the service graph,
  in the time-unrolled graph PAY(09:48) → CH(09:52)
  is a one-way edge. There is NO CH → PAY edge
  because CH does not Granger-cause PAY in data.

  This graph is always a DAG — no manual cycle-breaking needed.
end note
@enduml
```

Compare this with the static DAG from Part 2 Step 1:

| Aspect | Static DAG (Part 2) | Time-unrolled DAG (Part 2b) |
|--------|---------------------|---------------------------|
| How built | From topology, cycles broken manually | From Granger causality tests on historical data |
| Cycle handling | Drop PAY→CH edge (human judgment) | Granger test finds PAY→CH but not CH→PAY (data-driven) |
| Time lags | Ignored (all edges assumed instantaneous) | Explicit: DB(t)→PAY(t+2min), PAY(t)→CH(t+4min) |
| Node representation | One node per metric (DB_lat, PAY_lat, ...) | One node per metric **per time step** (DB_lat_09:46, PAY_lat_09:48, ...) |
| Always a DAG? | Only if cycle-breaking is correct | **Always** (edges only go forward in time) |
| Data required | Domain knowledge (which edges to drop) | 2-4 weeks of normal metric history |

### Vector Autoregressive (VAR) model: Granger for multiple variables at once

In practice, we don't test pairs one by one. We fit a **VAR model** — a system of equations where every variable's future depends on every variable's past.

**What is a VAR model?** Think of it as the "autoregressive model" from Step G2, but applied to all metrics simultaneously:

> DB_lat(t) = Σ_lag [ a₁₁·DB_lat(t-lag) + a₁₂·PAY_lat(t-lag) + a₁₃·INV_lat(t-lag) + a₁₄·CH_lat(t-lag) + a₁₅·FE_err(t-lag) ] + noise
> PAY_lat(t) = Σ_lag [ a₂₁·DB_lat(t-lag) + a₂₂·PAY_lat(t-lag) + ... ] + noise
> ... (one equation per metric)

Each coefficient `aᵢⱼ` at each lag tells us: "how much does metric j's past at this lag predict metric i's future?" If `a₂₁` (DB→PAY) is significant but `a₁₂` (PAY→DB) is not → DB Granger-causes PAY but not vice versa.

For our 5-service example with 3 lags, the VAR model has 5 equations × 5 variables × 3 lags = 75 coefficients. This is fitted by standard multivariate linear regression on historical data.

**The resulting coefficient matrix directly gives us the causal graph**: every significant coefficient `aᵢⱼ` at lag `k` becomes a time-lagged edge `j(t-k) → i(t)` in the temporal causal graph.

### VAR applied to our example

Fitting a VAR(3) model (3 lags of 1 minute each) on 4 weeks of normal data:

| Equation (target) | Significant predictors | Lag | Coefficient | Interpretation |
|---|---|---|---|---|
| DB_lat(t) | DB_lat(t-1) | 1 min | 0.85 | DB is mostly self-driven (autoregressive) |
| PAY_lat(t) | DB_lat(t-1) | 1 min | **0.80** | DB strongly predicts PAY (1 min lag) |
| PAY_lat(t) | DB_lat(t-2) | 2 min | **0.35** | DB still predicts PAY at 2 min lag |
| PAY_lat(t) | PAY_lat(t-1) | 1 min | 0.30 | PAY's own past (weaker than DB's influence) |
| INV_lat(t) | DB_lat(t-1) | 1 min | 0.20 | DB weakly predicts INV |
| CH_lat(t) | PAY_lat(t-2) | 2 min | **0.70** | PAY strongly predicts CH (2 min lag) |
| CH_lat(t) | INV_lat(t-2) | 2 min | 0.15 | INV weakly predicts CH |
| FE_err(t) | CH_lat(t-3) | 3 min | **0.65** | CH strongly predicts FE errors (3 min lag) |

**Not significant** (p > 0.05): PAY→DB, CH→PAY, FE→anything, INV→PAY. These edges are absent from the temporal causal graph.

The discovered temporal causal graph:

```plantuml
@startuml
title Granger Causal Graph (discovered from data)

skinparam rectangle {
  BackgroundColor #FFEEEE
  BorderColor #663333
}

rectangle "DB_lat" as DB
rectangle "PAY_lat" as PAY
rectangle "INV_lat" as INV
rectangle "CH_lat" as CH
rectangle "FE_err" as FE

DB --> PAY : lag 1-2 min\ncoeff 0.80, 0.35
DB --> INV : lag 1 min\ncoeff 0.20
PAY --> CH : lag 2 min\ncoeff 0.70
INV --> CH : lag 2 min\ncoeff 0.15
CH --> FE : lag 3 min\ncoeff 0.65

note bottom
  **No CH→PAY edge**: Granger test found
  that CH's past does NOT help predict
  PAY's future. The service-level cycle
  (PAY↔CH) is resolved: only PAY→CH
  is temporally causal.

  This graph is a DAG — discovered
  automatically from data, no manual
  cycle-breaking needed.
end note
@enduml
```

This is the **same structure** as the hand-built DAG from Part 2 Step 1 — but discovered automatically from data, with explicit time lags and statistical significance.

### Temporal causal equations (replacing static equations)

The VAR coefficients become the causal equations. Replacing the static equations from Part 2 Step 2 with temporal ones:

**Static (Part 2)**:
> PAY_lat = 5 + 1.2 × DB_lat + noise  *(instantaneous, no time lag)*

**Temporal (Part 2b)**:
> PAY_lat(t) = 5 + **0.80 × DB_lat(t-1)** + **0.35 × DB_lat(t-2)** + 0.30 × PAY_lat(t-1) + noise
> *(PAY at time t depends on DB 1-2 minutes ago, plus its own momentum)*

The temporal version captures two things the static version misses:
1. **Propagation delay**: DB's effect on PAY takes 1-2 minutes to manifest
2. **Momentum**: PAY's own past contributes (once PAY is slow, it tends to stay slow for a while — queues build up)

Full temporal equations for our example:

| Equation | Meaning |
|---|---|
| DB_lat(t) = 0.85 × DB_lat(t-1) + **45 × Deploy_DB(t-1)** + noise | DB is self-driven; deploy adds 45ms with 1-min lag |
| PAY_lat(t) = 0.80 × DB_lat(t-1) + 0.35 × DB_lat(t-2) + 0.30 × PAY_lat(t-1) + noise | PAY driven by DB's past (1-2 min) |
| INV_lat(t) = 0.20 × DB_lat(t-1) + 0.75 × INV_lat(t-1) + noise | INV weakly driven by DB, mostly self-driven |
| CH_lat(t) = 0.70 × PAY_lat(t-2) + 0.15 × INV_lat(t-2) + 0.20 × CH_lat(t-1) + noise | CH driven by PAY's past (2 min lag) |
| FE_err(t) = 0.65 × CH_lat(t-3) + 0.10 × FE_err(t-1) + noise | FE errors driven by CH's past (3 min lag) |

### Temporal counterfactuals

Counterfactual reasoning works the same way as in Part 2, but now we propagate **through time**:

**"What if DB had been normal from 09:46 onward?"**

| Time | DB_lat (fixed) | PAY_lat (propagated) | CH_lat (propagated) | FE_err (propagated) |
|------|---------------|---------------------|--------------------|--------------------|
| 09:46 | **20 ms** (forced normal) | — (no change yet — lag!) | — | — |
| 09:47 | **20 ms** | 0.80×20 + 0.35×20 + 0.30×28 = **31 ms** (normal) | — | — |
| 09:48 | **20 ms** | 31 ms (stays normal) | — | — |
| 09:50 | 20 ms | 30 ms | 0.70×30 + 0.15×34 = **26 ms** (normal) | — |
| 09:53 | 20 ms | 30 ms | 26 ms (stays normal) | 0.65×26 = **16.9** → ~1.1% (normal) |

**Compare with actual**: FE_err reached 8% by 10:00. Fixing DB from 09:46 brings it back to ~1.1%.

**Key difference from static counterfactual**: the temporal version shows **when** the fix takes effect. After fixing DB at 09:46:
- PAY normalizes at ~09:47 (1 min lag)
- CH normalizes at ~09:50 (2 min lag after PAY)
- FE normalizes at ~09:53 (3 min lag after CH)
- Total recovery time: ~7 minutes

The static model from Part 2 couldn't provide this timing information — it predicted instant recovery.

### Neural Granger: handling nonlinear relationships

Standard Granger uses linear equations (VAR). Real microservice relationships are often **nonlinear**:

| Nonlinear pattern | Example | Why linear model fails |
|-------------------|---------|----------------------|
| **Threshold effects** | DB latency up to 50ms → PAY OK. Above 50ms → PAY latency explodes (connection pool exhaustion) | Linear model predicts gradual increase, misses the cliff |
| **Saturation** | Adding more load to DB increases latency, but only up to a point (after queue is full, latency plateaus at timeout) | Linear model predicts infinite growth |
| **Interaction effects** | PAY degrades only when BOTH DB is slow AND traffic is high (neither alone causes problems) | Linear model can't capture combined conditions |

**Neural Granger** replaces the linear equations with a **neural network** (a flexible mathematical function that can learn any shape of relationship):

> Standard Granger: PAY_lat(t) = Σ (linear coefficients × past values) + noise
> Neural Granger: PAY_lat(t) = **NeuralNet**(past values of all metrics) + noise

**How does it determine causality?** The neural network has separate **input groups** — one per source metric. After training, if zeroing out the DB input group significantly worsens predictions for PAY → DB Granger-causes PAY. This is tested by comparing prediction errors with and without each input group (same logic as the F-test, but applied to neural network components).

Algorithms: **TCDF** (Temporal Causal Discovery Framework), **Neural Granger** (as used in RUN framework), **cMLP/cLSTM** (componentwise MLP/LSTM).

### Neural Granger applied to our example

The threshold effect in our system: DB latency below 50ms → PAY barely affected (connection pool handles it). Above 50ms → PAY latency spikes (pool exhaustion, queries queue up).

| DB_lat | PAY_lat (linear prediction) | PAY_lat (neural prediction) | PAY_lat (actual) |
|--------|----------------------------|---------------------------|-----------------|
| 20 ms | 29 ms | 28 ms | 28 ms |
| 40 ms | 53 ms | 35 ms | 36 ms |
| 50 ms | 65 ms | 42 ms | 43 ms |
| 60 ms | 77 ms | **95 ms** | **92 ms** |
| 80 ms | 101 ms | **155 ms** | **150 ms** |

The neural model captures the nonlinear jump at 50ms that the linear model misses. This matters for counterfactuals: the neural model correctly predicts that "fixing DB from 80ms to 20ms" has a much larger effect than "fixing DB from 80ms to 60ms" — because the threshold at 50ms is the critical boundary.

### When to use which method

| Method | Strengths | Weaknesses | Use when |
|--------|-----------|------------|----------|
| **Static DAG (Part 2)** | Simple, fast, no training data needed | Manual cycle-breaking, no time lags, no nonlinearity | PoC Phase 1; small topologies where domain expert can manually construct DAG |
| **Linear Granger (VAR)** | Automatic cycle resolution, explicit time lags, well-understood statistics | Assumes linear relationships, needs 2-4 weeks of data | PoC Phase 2; production systems with stable linear behavior |
| **Neural Granger** | Handles nonlinearity, automatic structure discovery | Needs more data (4+ weeks), harder to interpret, slower training | Phase 3 / production; systems with known threshold effects or complex dynamics |

### How temporal causal discovery feeds into the three-layer pipeline

The temporal causal graph replaces the manually constructed DAG in the Causal RCA layer (Part 2 / Layer 3 in [rca-design.md](../docs/root-cause-analysis/rca-design.md)):

```plantuml
@startuml
title Temporal Causal Discovery in the Pipeline

skinparam componentStyle rectangle

package "Background (offline)" #LightGray {
  [Collect 2-4 weeks\nof normal metric data] as Collect
  [Fit VAR model or\ntrain Neural Granger] as Fit
  [Extract significant\nGranger-causal edges] as Extract
  [Store temporal\ncausal graph] as Store

  Collect --> Fit
  Fit --> Extract
  Extract --> Store
}

package "Layer 2: Graph RCA" #LightBlue {
  [PPR on Story subgraph\n→ top-K suspects] as PPR
}

package "Layer 3: Causal RCA\n(now uses temporal graph)" #LightCoral {
  [Load temporal causal graph\n(pre-computed, from Store)] as LoadGraph
  [Restrict to top-K suspects\n+ their temporal neighbors] as Restrict
  [Run temporal counterfactuals\n(propagate through time)] as Temporal
  [Compute Shapley attribution\n(same as Part 2 Step 5)] as Shapley
}

Store -[dashed]-> LoadGraph : pre-trained\ntemporal graph
PPR --> Restrict : top-K suspects
LoadGraph --> Restrict
Restrict --> Temporal
Temporal --> Shapley

note right of Fit
  **Offline step**: done once,
  updated periodically.
  NOT during incident.
end note

note right of Temporal
  Temporal counterfactuals answer:
  "If DB was fixed at 09:46,
  when does FE recover?"
  (answer: ~09:53, 7 min later)
end note
@enduml
```

**What changes vs. static approach:**

| Pipeline step | Static (Part 2) | Temporal (Part 2b) |
|---------------|-----------------|-------------------|
| DAG source | Manual from topology (cycle-breaking by human) | Granger/Neural Granger from historical data (cycle-breaking by statistics) |
| Training | Not needed (domain knowledge only) | 2-4 weeks normal data, offline |
| Counterfactual propagation | Instantaneous (all equations evaluated once) | Through time (propagate minute-by-minute) |
| Output: root cause ranking | Shapley values (same) | Shapley values (same) |
| Output: additional info | — | **Recovery timeline**: "fix at 09:46 → FE recovers by 09:53" |

**Shapley computation is unchanged**: whether the underlying model is static or temporal, Shapley values work the same way. The only difference is that temporal counterfactuals propagate through time steps instead of through a single pass of equations. The combinatorial logic ("try all subsets, compute marginal contributions") is identical.

### Practical considerations for temporal causal discovery

**Lag selection**: How many time lags to include in the VAR model?
- Too few lags → miss slow propagation chains (e.g., DB→FE takes 15 min across 4 hops)
- Too many lags → model overfits, spurious edges appear
- Rule of thumb: max_lag = 2 × (expected longest propagation path in minutes / sampling_interval)
- For our example: longest path DB→FE ≈ 15 min, sampling = 1 min → max_lag = 30. In practice, use information criteria (AIC/BIC) to select — these are automatic model selection methods that balance prediction accuracy against model complexity.

**Sampling interval**: How often to sample metrics?
- 1-minute intervals: good for service-level analysis (captures propagation in minutes)
- 10-second intervals: needed if propagation is faster (e.g., in-memory cache chains)
- Coarser than 5 minutes: will miss short propagation chains

**Stationarity**: Granger causality assumes metric time series are **stationary** — their statistical properties (average, spread) don't change over time.
- Problem: metrics often have trends (growing traffic) and seasonality (daily patterns)
- Solution: **differencing** — instead of modeling raw DB_lat(t), model the change ΔDB_lat(t) = DB_lat(t) - DB_lat(t-1). This removes trends. For seasonality, subtract the seasonal component first.

**False positives**: With many metrics (50+ services × 3 metrics each = 150+ time series), some Granger-causal edges will appear by chance.
- Solution: **Bonferroni correction** or **FDR (False Discovery Rate)** — adjust the p-value threshold to account for the number of tests. With 150 variables and 22,500 possible pairs, use p < 0.05/22,500 ≈ 0.000002 instead of p < 0.05.

**Confounders**: If Z causes both X and Y, Granger may find a spurious X→Y edge (because X's past correlates with Y's future — but only because both are driven by Z).
- Solution: **Conditional Granger causality** — test "does X predict Y **after controlling for Z**?" The VAR model naturally handles this when all relevant variables are included.

---

## Part 3: Comparing Results

| Aspect | Endpoint Clustering (Lens Swap) | Story (Sorting Hat) | Graph-based (Ant Walk) | Causal (What-If + Shapley) |
|---|---|---|---|---|
| Role | Entity refinement (preprocessing) | Incident scoping | Suspect narrowing | Root cause attribution |
| Output | Endpoint-level topology + metrics | **Two Stories**: S₁ (checkout chain, 6 anomalies) + S₂ (cart chain, 2 anomalies) | 1. PAY, 2. DB, 3. CH (within S₁) | 1. DB, 2. PAY, 3. INV (within S₁) |
| Found true root cause? | N/A (preprocessing) | N/A (scoping, not ranking) | #2 (close but not #1) | **#1 (correct)** |
| Key contribution | **Separated two independent failures** that would be merged without it | Grouped related anomalies, excluded cart anomalies from checkout Story | Narrowed suspects within S₁ | Precisely attributed DB as root cause |
| Speed | Continuous (background) | Real-time (<100ms/event) | Fast (milliseconds) | Slower (needs model + combinatorial Shapley) |
| Training needed | No | No | No (incident data only) | Yes (normal-period history) |

---

## Part 4: Combined Three-Layer Pipeline

In practice, no single method is ideal. The recommended approach is a three-layer pipeline where Story provides the scope, Graph narrows the suspects, and Causal provides precise attribution (see [rca-design.md](../docs/root-cause-analysis/rca-design.md) for the full algorithm definition):

```plantuml
@startuml
title Combined Endpoint Clustering + Story + Graph + Causal RCA Pipeline

skinparam componentStyle rectangle

package "Input" {
  [Traces] as Traces
  [Metrics] as Metrics
  [Events\n(deploys, configs)] as Events
}

package "0. Endpoint Clustering (entity refinement)" #LightGray {
  [Extract endpoint identity\nfrom trace spans\n(http.route + URL normalization)] as ExtractEndpoint
  [Build endpoint-level\ntopology from\nparent→child spans] as EndpointTopo
  [Compute per-endpoint\nRED metrics] as EndpointMetrics
  [Anomaly Detection\n(per-endpoint)] as AnomalyDet
}

Traces --> ExtractEndpoint
ExtractEndpoint --> EndpointTopo
ExtractEndpoint --> EndpointMetrics
Metrics --> EndpointMetrics
EndpointMetrics --> AnomalyDet

package "1. Story Layer (incident scoping)" #LightYellow {
  [Compute anomaly\nsimilarity] as Similarity
  [Cluster into Stories\n(online, per event)] as Cluster
  [Attach change events\n(deploys, configs)] as AttachEvents
  [Extract subgraph G_S\nfrom topology] as ExtractSubgraph
}

package "2. Graph Layer (fast filter)" #LightBlue {
  [Compute edge weights\n= anomaly × correlation\n(within Story window T)] as EdgeWeights
  [Add deploy events\nas special nodes] as DeployNodes
  [Run PageRank\n(ant walk on G_S)] as PageRank
  [Select top-K suspects] as TopK
}

package "3. Causal Layer (precise ranking)" #LightCoral {
  [Build causal DAG\nfrom G_S (break cycles\nby temporal order)] as CausalDAG
  [Fit equations from\nnormal history] as FitModel
  [Run counterfactual\nfor each suspect] as Counterfactual
  [Compute Shapley\nattribution] as Shapley
}

package "4. Output" #LightGreen {
  [RCA Verdict per Story\n{root_cause, critical_failure, impact}] as Output
}

Traces --> AnomalyDet
Metrics --> AnomalyDet
AnomalyDet --> Similarity : AnomalyEvents
Events --> AttachEvents : ChangeEvents
Similarity --> Cluster
Cluster --> AttachEvents
AttachEvents --> ExtractSubgraph

ExtractSubgraph --> EdgeWeights : Story S\n(G_S, T, anoms, events)
ExtractSubgraph --> DeployNodes
EdgeWeights --> PageRank
DeployNodes --> PageRank
PageRank --> TopK

ExtractSubgraph --> CausalDAG
Metrics --> FitModel
CausalDAG --> FitModel
TopK --> Counterfactual : top-K only
FitModel --> Counterfactual
AttachEvents --> Counterfactual : events as\nexogenous variables
Counterfactual --> Shapley
Shapley --> Output

note right of Cluster
  Story layer groups
  related anomalies into
  one incident container.
  Provides scope for all
  downstream analysis.
end note

note right of TopK
  Graph layer reduces
  search space from
  100s of services
  to top 5-10 suspects
end note

note right of Shapley
  Causal layer provides
  precise "why" answer
  with explainable scores
end note
@enduml
```

### Applying the pipeline to our example

| Stage | What happens | Result for our incident |
|-------|-------------|------------------------|
| **Endpoint Clustering** (Part 0a) | GW split into GW:`/checkout`, GW:`/cart`, GW:`/site`. Per-endpoint anomaly detection fires. | GW:`/checkout` (0.90) and GW:`/cart` (0.95) detected; GW service-level (0.15) would be missed |
| **Story** (Part 0) | 8 anomaly events + 2 change events clustered into **two Stories** by similarity | S₁: checkout chain (6 anomalies, Deploy_DB). S₂: cart chain (2 anomalies, Cart bug). |
| **Graph** (Part 1, on S₁) | PPR on S₁'s G_S within Story window T → ranked suspects | PAY (35%), DB (30%), CH (21%), FE (12%), INV (2%) |
| **Causal** (Part 2, on S₁) | Counterfactual + Shapley on top-3 (DB, PAY, INV) | DB: 2.81pp, PAY: 2.67pp, INV: 0.79pp |
| **Verdict S₁** | Compose three-component output | Root cause: Deploy_DB. Critical failure: DB latency spike at 09:48. Impact: FE error rate 1%→8%. |
| **Verdict S₂** | Same pipeline on S₂ (independent) | Root cause: Cart bug. Critical failure: CA error spike at 09:42. Impact: GW:`/cart` error rate 1%→50%. |

### How events (like deploys) fit in

A deploy at 09:45 on DB can be modeled as an **exogenous variable** in the causal model:

- Add variable: Deploy_DB (0 before deploy, 1 after)
- Modified equation: DB_lat = 15 + 0.25 × DB_load + 45 × Deploy_DB + noise
- Counterfactual "what if no deploy?": Set Deploy_DB := 0, recompute everything
- If FE error recovers → the deploy is the root cause event

```plantuml
@startuml
title How Events Enter the Causal Model

skinparam rectangle {
  BackgroundColor #EEFFEE
  BorderColor #336633
}

rectangle "Deploy_DB\n(09:45, v2.1)" as DEP #LightYellow
rectangle "DB_latency" as DBL
rectangle "PAY_latency" as PAYL
rectangle "INV_latency" as INVL
rectangle "CH_latency" as CHL
rectangle "FE_error_rate" as FEE

DEP --> DBL : causes\n(bad index)
DBL --> PAYL
DBL --> INVL
PAYL --> CHL
INVL --> CHL
CHL --> FEE

note right of DEP
  Counterfactual:
  "What if Deploy_DB = 0?"
  → DB_lat returns to 20ms
  → FE_err returns to 1%
  → Deploy is the root cause event
end note
@enduml
```

---

### RCA Verdicts

With endpoint clustering producing two separate Stories, we get **two independent verdicts** (following the Watchdog pattern):

**Verdict for Story S₁ (checkout chain):**

| Component | Value | Source |
|-----------|-------|--------|
| **Root Cause** | Deploy_DB (bad index deployed at 09:45, v2.1) | Causal layer: Deploy_DB as exogenous variable, highest counterfactual improvement (6.92pp) |
| **Critical Failure** | DB latency spike: 20ms → 80ms at 09:48 | Story layer: earliest seed anomaly (A₂) |
| **Impact** | FE error rate 1%→8%; GW:`/checkout` error rate 2%→45%; 6 services affected; propagation chain DB→PAY→CH→GW:`/checkout`→FE over 15 min | Story layer (anomaly list) + Causal layer (Shapley: DB 41%, PAY 39%, INV 12%) |

**Verdict for Story S₂ (cart chain):**

| Component | Value | Source |
|-----------|-------|--------|
| **Root Cause** | Cart bug (code/config issue at 09:40) | Causal layer or direct attribution (simple 2-node chain) |
| **Critical Failure** | CA:`/items` error spike: 1% → 50% at 09:42 | Story layer: earliest seed anomaly (A₀) |
| **Impact** | GW:`/cart` error rate 1%→50%; 2 entities affected; propagation CA→GW:`/cart`→FE | Story layer (anomaly list) |

**Without endpoint clustering**, there would be a single confused verdict mixing both root causes — or worse, the GW anomaly would be missed entirely (service-level score 0.15).

---

## Key Takeaways: Endpoint Clustering, Story, Temporal and Event Handling

### Endpoint Clustering

This example demonstrates the masking problem and its solution:
- **Without endpoint clustering**: GW's service-level error rate rises by only 2% (score 0.15) — below detection threshold. Both checkout and cart failures are invisible at the gateway level. All anomalies would merge into one Story, mixing two independent root causes.
- **With endpoint clustering**: GW is split into three endpoint entities. GW:`/checkout` (score 0.90) and GW:`/cart` (score 0.95) fire independently. The topological separation in the endpoint graph ensures they cluster into **separate Stories**, each analyzed independently with its own RCA verdict.
- **Key enabler**: Endpoint identity comes from traces (`http.route`). Endpoint topology comes from parent→child span relationships. URL normalization prevents cardinality explosion. All downstream algorithms (PPR, Shapley) work unchanged — the improvement comes from better entity granularity.

### Story Construction

This example demonstrates how Story Construction works in practice:
- 5 anomaly events arriving over 12 minutes were automatically grouped into one Story by similarity-based clustering
- The deploy event was attached by temporal+entity overlap
- The Story provided: time window for correlation computation, subgraph for PPR, and context (deploy event) for causal analysis
- Without Story construction, an SRE would see 5 independent alerts and 1 deploy notification, requiring manual correlation

### Temporal Propagation

This example includes temporal ordering: Deploy at 09:45 → DB slow at 09:46 → PAY slow at 09:48 → CH slow at 09:52 → FE errors at 10:00 (15-minute total propagation).

**Graph-based RCA**: Temporal ordering is **implicit** — captured through correlation timing. No explicit time-lag modeling. Works because incident-window correlations (10:00-10:15) naturally reflect synchronized anomalies.

**Causal RCA**: Temporal modeling depends on algorithm:
- **Static SCM** (DoWhy GCM as shown): Ignores time lags. Equations like `PAY_lat = f(DB_lat)` assume instant propagation. Still works for root cause ranking but misses propagation delays.
- **Temporal causal methods** (Granger, Neural Granger, RUN): Explicitly model time lags: `PAY_lat(t) = f(DB_lat(t-2min))`. Captures the 09:45→10:00 timeline naturally. Required for precise temporal reasoning.

**Recommendation**: For PoC, start with static SCM (simpler). Add Granger-based temporal modeling in Phase 2 if propagation timing is critical.

### Event Handling (Deploys, Config Changes)

**Graph-based RCA**:
- Add event as special node (Deploy_DB) with edge to affected service (DB)
- Compute edge weight based on timestamp match: high weight if anomaly starts shortly after event
- Heuristic but effective — used by Watchdog, Davis AI, Coroot, SkyWalking

**Causal RCA**:
- Model event as **exogenous time-series variable**: Deploy_DB(t) = 0 before 09:45, 1 after
- Include in causal equations: `DB_lat = baseline + load_effect + deploy_penalty × Deploy_DB(t)`
- Counterfactual "what if no deploy?" directly tests event causality
- More principled than graph heuristic — used by DoWhy GCM, PyRCA (via Granger with event as input series)

**Both methods benefit from events being first-class inputs, not afterthoughts.**

### Training on Rare Events (Deploy Problem)

**Challenge**: Deploys cause problems in only ~1% of cases. Not enough historical deploy-fault data to train statistical models.

**Solutions used in this example**:

**Graph-based approach** (no training needed):
- Deploy_DB added as special node with fixed anomaly score = 0.9 (high, because "deploy is dangerous")
- Edge weight Deploy_DB → DB computed by **timestamp heuristic**:
  - If DB anomaly starts 5-30 minutes after deploy → correlation = 0.9-1.0 (high)
  - Otherwise → correlation = 0.0-0.2 (low)
- This is pure **structural detection** (timing + domain knowledge), not statistical learning
- Used by Watchdog, Davis AI, Coroot

**Causal approach** (domain knowledge instead of data):
- Deploy penalty coefficient (+45ms in `DB_lat = 15 + 0.25×load + 45×Deploy_DB`) is **expert-provided**, not learned
- Alternative: Chaos Engineering in staging to generate synthetic deploy-fault examples for training
- Alternative: Transfer learning from other systems' deploy-impact statistics
- DoWhy GCM supports fixed priors for exogenous variables

**Practical recommendation for PoC**: Use graph-based timestamp heuristic. SRE reviews deploy-flagged incidents → builds evidence database → can train causal models later when sufficient data accumulates.

---

## Glossary

| Term | Plain English |
|---|---|
| **Story** | An incident container — a group of related anomaly and change events that represent one coherent incident. Produced by Story Construction. |
| **Story Construction** | Clustering algorithm that groups anomaly events into Stories based on similarity (time, topology, tags, metric type). Runs in real-time as events arrive. |
| **Similarity function** | Weighted sum measuring how likely two anomalies belong to the same incident: time proximity + topology proximity + tag overlap + metric compatibility |
| **Connected component** | A group of nodes in a graph where every node can reach every other node through edges. Stories = connected components in the anomaly similarity graph. |
| **RCA Verdict** | Three-component output per Story: root cause (state change), critical failure (first symptom), impact (downstream consequences) |
| **Endpoint clustering** | Preprocessing step that splits services into endpoint-level entities (e.g., GW → GW:`/checkout` + GW:`/cart` + GW:`/site`), each with own metrics and topology edges |
| **Masking problem** | When a low-traffic endpoint's failures are hidden in the service's aggregate metrics because high-traffic healthy endpoints dilute the signal |
| **URL normalization** | Replacing variable path segments with placeholders (e.g., `/users/123` → `/users/{id}`) to prevent cardinality explosion |
| **http.route** | OpenTelemetry semantic convention: the parameterized URL template provided by web frameworks (e.g., `/users/{id}/orders`) |
| **Anomaly score** | How unusual a metric is right now (0 = normal, 1 = very broken) |
| **Correlation / "move together"** | How much two metrics rise and fall at the same time (0 = independent, 1 = perfectly in sync) |
| **Edge weight** | How attractive a graph edge is for the random walker = anomaly × correlation |
| **Personalized PageRank** | Random walk biased toward a starting node; used to rank graph nodes by importance |
| **Teleport / damping** | Chance the ant jumps back to start, preventing it from getting stuck in loops |
| **DAG** | Directed Acyclic Graph — a graph with no loops. Required by causal methods |
| **DCG** | Directed Cyclic Graph — a graph that may have loops. Service topologies are usually DCGs |
| **SCM** | Structural Causal Model — a set of equations describing how variables cause each other |
| **Counterfactual** | "What would have happened if X had been different?" — computed by changing one variable and propagating through equations |
| **Shapley value** | Fair credit splitting: average marginal contribution of a player across all possible coalitions |
| **Exogenous variable** | External cause (like a deploy) that is not caused by other variables in the model |
| **Granger causality** | Temporal causal method: X(t) Granger-causes Y(t+Δ) if past values of X help predict Y better than Y's own past alone |
| **Temporal causal discovery** | Learning time-lagged causal graphs (X(t) → Y(t+Δ)) from time-series data using Granger or Neural Granger |
