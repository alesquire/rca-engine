# Graph-based RCA vs Causal RCA: Summary

## Purpose
This document summarizes two fundamental RCA algorithm families — **Graph-based** and **Causal** — their abilities, limitations, and mapping to project candidates. It serves as a reference for architecture and implementation decisions.

## Core Difference: Semantics and Math

- **Graph-based RCA (topology-driven)**
    - The graph encodes *dependency / correlation*: "service A calls B", "A's anomaly can propagate to B".
    - Edges are not required to be strictly causal; they are influence paths used for propagation or scoring.
    - Requires computing correlation between connected services (from incident-window metrics). Correlation computed only on topology edges between RED metrics (partially)
    - **Events** (deploys, config changes): added as special nodes in graph with edges to affected services; scores boosted if anomalies start after event timestamp.
    - **Temporal**: implicit through correlation timing; no explicit time-lag modeling.
    - Algorithms: random walk / Personalized PageRank, fault-tree / graph traversal, heuristic multi-signal scoring.
- **Causal RCA (SCM / causal-graph-driven)**
    - The graph is a **causal graph**: usually a DAG with explicit causal mechanisms, where edges mean "changing parent causes a change in child."
    - The model supports interventions and counterfactuals ("if node X had behaved normally, would the anomaly remain?") and systematic attribution (e.g. Shapley values over an SCM).
    - Requires historical normal data to fit causal mechanisms (2-4 weeks recommended).
    - **Events**: modeled as exogenous time-series variables (e.g., Deploy_DB(t) = 0 before deploy, 1 after) in causal equations.
    - **Temporal**: explicit in temporal causal methods (Granger, Neural Granger) using time-lagged variables (X(t) → Y(t+Δ)). Static SCM methods (DoWhy GCM) ignore temporal ordering.
    - Algorithms: structural causal models (SCMs), graphical causal models (GCMs), causal discovery (PC, LiNGAM, GES, Granger, neural Granger), Bayesian networks, CIRCA-style causal inference.

**Graph-based RCA = propagate anomaly scores on a dependency graph; Causal RCA = build and reason on a causal generative model, often over a derived (usually acyclic) graph.**

## Head-to-Head Comparison

| Aspect                | Graph-based RCA                                                            | Causal RCA                                                           |
|-----------------------|----------------------------------------------------------------------------|----------------------------------------------------------------------|
| Graph type            | DCG (cycles OK)                                                            | DAG required (workarounds for cycles)                                |
| Math core             | Random walk / PageRank                                                     | Counterfactual / Shapley attribution                                 |
| Data needed           | Incident-window metrics + correlation computation (on topology edges only) | Normal-period history for model fitting (2-4 weeks)                  |
| Speed                 | Fast (seconds)                                                             | Slower (seconds to minutes)                                          |
| Accuracy              | Good for narrowing suspects                                                | Better for identifying true root cause                               |
| Explainability        | "Node X is most visited"                                                   | "Fixing X reduces symptom by Y%"                                     |
| Events (deploy, etc.) | Special nodes in graph, timestamp-based boost                              | Exogenous time-series variables in equations                         |
| Temporal modeling     | Implicit (correlation timing)                                              | Explicit in Granger/Neural Granger (time lags), absent in static SCM |
| Multi-cause           | Implicit (visit distribution)                                              | Explicit (Shapley fair split)                                        |
| BT scoping            | Run PPR on BT subgraph; BT-scoped metrics for edge weights                | Fit SCM on BT DAG + BT metric history; symptom = BT RED metric      |

## Combined Pipeline (Recommended)

Neither family alone is sufficient. The recommended approach (used by RUN, emerging in production):

1. **Graph layer** — PPR/random walk on DCG + anomaly scores → narrow to top-K suspects (fast scan)
2. **Causal layer** — counterfactual "what-if" on top-K only → precise root cause ranking
3. **Merge** — combined_score = w₁ × causal_score + w₂ × graph_score

This avoids running expensive causal inference on all nodes while getting counterfactual precision on suspects.

## BT-Scoped RCA: Applying Algorithms to Business Transactions

Both algorithm families operate on a graph + metrics. Neither requires the graph to be the full service topology — any subgraph works. This makes them directly applicable to BT topologies (see [business-transactions.md](../docs/analysis/business-transactions.md) for BT definitions).

### Why scope RCA to BT?

| Problem with full-topology RCA | How BT scoping solves it |
|-------------------------------|--------------------------|
| Large graph (100+ services) → PPR spreads visits across irrelevant nodes | BT subgraph has 5-15 services → focused ranking |
| Service-level metrics average across all transaction types → spikes in one BT masked | BT-scoped metrics isolate the degraded flow |
| Causal model fitted on mixed traffic → weak causal mechanisms | Model fitted on BT-specific data → tighter causal relationships |
| RCA result says "DB is root cause" but no business context | BT-scoped result says "DB is root cause of Checkout degradation, 85% of Checkout BTIs affected" |

### Graph-based RCA on BT subgraph

**Input changes:**
- Graph: BT subgraph (from BT Topology Storage) instead of full DCG. Same format (NetworkX DiGraph), just smaller.
- Metrics: Per-service metrics computed within BT context (e.g., Payment-Svc latency measured only on Checkout BTI traces) instead of aggregate service metrics.
- Starting node: BT entry point service (e.g., API-GW for Checkout) instead of highest-impact SLO violation.

**Algorithm behavior:**
- PPR runs identically — it accepts any graph. Fewer nodes → fewer random walk steps needed → faster convergence.
- Edge weights use BT-scoped correlations. Two services that "move together" within the Checkout flow may not correlate at all in aggregate metrics (because other BTs add noise). BT scoping improves signal quality.
- Deploy events remain as special nodes. A deploy on Order-DB affects Checkout BT subgraph if Order-DB ∈ Checkout topology.

**What changes vs full-topology PPR:**
- Visit distribution concentrates on BT-relevant services only. No visits "leak" to unrelated services.
- The starting-node choice is unambiguous: BT entry point.
- Result: "within Checkout BT, Order-DB ranks #1 with 38% visit share" (instead of "#2 with 30% in full topology").

### Causal RCA on BT subgraph

**Input changes:**
- DAG: BT subgraph converted to DAG (break cycles). BT subgraphs are often smaller and may already be acyclic.
- Metrics: BT-scoped metric history (2-4 weeks) for model fitting. Per-service-within-BT metrics have better signal — they capture the causal relationship between services specifically within the BT flow.
- Symptom variable: BT RED metric (e.g., Checkout error rate, Checkout p95 latency) instead of generic service SLO.

**Algorithm behavior:**
- DoWhy GCM accepts any user-provided DAG — no code changes needed to switch from full topology to BT subgraph.
- Causal mechanisms fitted on BT-specific data: `Checkout_PAY_lat = f(Checkout_DB_lat)` captures how DB latency causes Payment latency specifically in Checkout flow. This is a tighter relationship than `PAY_lat = f(DB_lat)` fitted on all traffic.
- Shapley attribution answers the business question directly: "fixing Order-DB reduces Checkout error rate by 6.5 percentage points."

**Key advantage — BT as the natural unit of causal modeling:**
- A BT represents a well-defined causal chain: user request enters at service A, flows through B, C, D, and returns. This is exactly what SCMs model.
- General service topology mixes many causal chains (multiple BTs sharing services). Fitting one SCM on mixed data conflates different causal mechanisms.
- Training separate causal models per BT aligns model structure with actual causal mechanisms. This is the proposal from step 1.4: "use Graph algorithm to handle dependencies as first step, but have Causal algorithm trained especially on business transactions."

### Combined pipeline with BT scoping

```plantuml
@startuml
start
:BT anomaly detected (Checkout error rate 1% → 15%);
:1. Extract Checkout BT subgraph (5 services);
:2a. Graph layer: PPR on BT subgraph;
note right
  - BT-scoped metrics + correlations
  - Starting node = API-GW (BT entry point)
  - Result: top-K suspects within Checkout
end note
:2b. Causal layer: SCM on BT DAG;
note right
  - Model fitted on Checkout metric history
  - Symptom = Checkout error rate
  - Shapley on top-K suspects
  - Result: "fixing Order-DB reduces Checkout errors by 6.5pp"
end note
:3. Output: ranked causes + Checkout BT impact (85% BTIs affected);
stop
@enduml
```

### When to use BT-scoped vs full-topology RCA

| Trigger | RCA mode | Rationale |
|---------|----------|-----------|
| AnomalyEvent on BT RED metric (entity=BT) | **BT-scoped** | Direct business impact, BT subgraph is the natural scope |
| Service anomaly affecting known BTs | **BT-scoped** (per affected BT) | Run RCA on each affected BT subgraph independently |
| Service anomaly with no BT impact | **Full-topology** | Fallback — no BT context available |
| Multiple BTs affected by same anomaly | **BT-scoped** per BT, then **merge** | Each BT gets its own ranking; merge identifies shared root cause |

## Practical Considerations (from research)

### Metric selection
- Use RED metrics first: Rate, Errors, Duration (p95/p99)
- Go endpoint-level, not service-level (avoid averaging hiding spikes)
- 5-10 metrics per service is sufficient for PoC

### Rare anomalies
- Train causal models on **normal data only** (plenty available)
- During incident: compare observed vs. "what normal would predict"
- Fallback to graph-based method when causal model is unavailable

### Correlation computation
- **Which pairs**: Compute only on edges that exist in service topology (from traces). Not Cartesian join of all metrics.
- **Common patterns**: Duration↔Duration (latency propagates), Duration→Errors (timeouts cause errors), Errors↔Errors. Rate usually independent.
- **Typical scale**: 3-5 correlation pairs per service edge, not 3×3=9.
- **Timing**:
  - Incident window (5-15 min) for graph method edge weights — failures amplify correlations
  - Historical baseline (1-2 hours or more) for causal model training
  - Hybrid: together(A,B) = incident_correlation × historical_correlation

### Rare events (deploys) without training data
Deploys cause problems in ~1% of cases — not enough statistical data to train models. Solutions:

**Graph-based (recommended for PoC)**:
- Add deploy as special node with fixed high anomaly score (0.9)
- Timestamp heuristic for edge weight: Deploy_DB → DB gets high correlation (0.9-1.0) if DB anomaly starts 5-30 min after deploy, low (0.0-0.2) otherwise
- No training needed — pure timestamp alignment logic

**Causal (if required)**:
- Domain knowledge: manually specify deploy penalty coefficient in equations (e.g., +50ms) instead of learning from data
- Synthetic data: Chaos Engineering in staging to generate labeled deploy-fault examples
- Transfer learning: use deploy-impact statistics from similar systems

**Hybrid (recommended)**:
- Graph flags deploy via timing → SRE reviews → builds evidence database over time
- Causal uses fixed prior for deploy impact, updates as evidence accumulates

### Starting point selection
When multiple anomalies detected, pick symptom node by priority:
1. Highest business impact (SLO/SLI violation)
2. Most upstream (entry point in topology)
3. Highest anomaly score (z-score)
4. Fallback: parallel RCA from top 2-3 symptoms, merge rankings

## Candidate Mapping

Which project candidates use which algorithm family, and their temporal/event/BT capabilities:

| Candidate              | Graph-based RCA | Causal RCA            | Temporal         | Events         | BT Support     | Notes                                                                         |
|------------------------|-----------------|-----------------------|------------------|----------------|----------------|-------------------------------------------------------------------------------|
| **Datadog Watchdog**   | ✅ Primary       | ❌                     | ⚠️ Implicit      | ✅ Overlays     | ⚠️ Per-resource | Heuristic multi-signal scoring on service map, correlates with deploys. Ad-hoc Trace Queries + Flow Map, no persistent BT. |
| **Dynatrace Davis AI** | ✅ Primary       | ❌                     | ⚠️ Implicit      | ✅ Overlays     | ✅ Key Requests | Fault-tree traversal on Smartscape. Key Requests = BT-scoped anomaly detection + Service Flow topology. Reference model. |
| **MicroHECL**          | ✅ Primary       | ❌                     | ⚠️ Implicit      | ❓ Unknown      | ❌              | Anomaly propagation chains on service call graph (DCG-native). Anomalous subgraph ≈ BT concept. |
| **MicroRCA**           | ✅ Primary       | ❌                     | ⚠️ Implicit      | ❌ No           | ❌ (adaptable)  | PPR on attributed service+host graph. PPR works on any subgraph — feed BT topology directly. |
| **DoWhy GCM**          | ❌               | ✅ Primary             | ❌ Static         | ✅ Exogenous    | ❌ (most adaptable) | SCM + Shapley on any user-provided DAG. Feed BT DAG + BT metrics → BT-scoped causal RCA. |
| **PyRCA**              | ✅ (RW-based)    | ✅ (PC/LiNGAM/Granger) | ✅ Granger        | ⚠️ Via Granger | ❌ (adaptable)  | Hybrid. Accepts any metric set — can use BT-scoped metrics. |
| **RCAEval**            | ✅ (baselines)   | ✅ (baselines)         | ✅ Granger        | ⚠️ Dataset-dep | ❌              | Benchmark with 15 methods. Datasets are service-level. |
| **RUN**                | ✅ PPR           | ✅ Neural Granger      | ✅ Explicit       | ✅ Via temporal | ❌ (adaptable)  | Hybrid: Neural Granger → PPR. Could run on BT-scoped metrics. |
| **BARO**               | ❌               | ❌                     | ✅ Time-series    | ❌ No           | ❌ (adaptable)  | Statistical. Apply to BT-specific time series instead of service-level. |
| **Coroot**             | ✅ (service map) | ❌                     | ⚠️ SLO burn-rate | ✅ Overlays     | ❌              | SLO burn-rate at service level only. |
| **Apache SkyWalking**  | ✅ (topology)    | ❌                     | ⚠️ Implicit      | ✅ Event API    | ⚠️ Endpoint topo | Endpoint-level topology via GraphQL. No BT-scoped RCA (RCA is weak/absent). |
| **CausalRCA**          | ❌               | ✅ Primary             | ⚠️ Unknown       | ❓ Unknown      | ❓ Unknown      | Fine-grained causal inference (Alibaba, paper-only) |
| **TraceRCA**           | ✅ Primary       | ❌                     | ⚠️ Implicit      | ❓ Unknown      | ⚠️ Trace-level  | Trace-based graph analysis. Works on individual trace paths ≈ BTI analysis. |

**Legend**:
- ✅ Explicit support
- ⚠️ Implicit or partial
- ❌ Not supported (with note on adaptability where applicable)
- ❓ Unknown (paper doesn't specify)

## Key Takeaway

- **Graph-based RCA** is the workhorse of production APM systems (Watchdog, Davis, SkyWalking, Coroot, MicroHECL, MicroRCA). It is fast, DCG-compatible, and requires no training.
- **Causal RCA** provides deeper root-cause precision through counterfactual reasoning but needs DAG structure and historical data. DoWhy GCM is the reference implementation.
- **Hybrid approach** (graph for filtering + causal for precision) is the emerging best practice, exemplified by RUN and PyRCA's dual capabilities.
- **BT scoping** is the primary mode of operation for our PoC. Both algorithm families work on any subgraph — BT topology is the natural subgraph for business-impacting RCA. Graph-based RCA narrows suspects within BT; Causal RCA trained on BT-specific data provides tighter causal mechanisms. No existing open-source tool provides BT-scoped RCA end-to-end; Dynatrace (Key Requests + Service Flow) is the closest reference model.
- For the PoC: implement graph-based PPR as primary (on BT subgraph), add causal (DoWhy GCM on BT DAG with BT-scoped metrics) as secondary layer on top-K suspects.
