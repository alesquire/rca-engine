# RCA Algorithms Research: Complete Summary

## Table of Contents

### 1. [algorithms-survey-details.md](../docs/analysis/algorithms-survey-details.md)
**Core catalog of 23 RCA algorithms** with detailed explanations, proof links, complexity analysis, and usage matrix. Covers graph-based RCA (PPR, Random Walk), causal discovery (PC, LiNGAM, Granger), causal inference (SCM, Shapley), statistical methods (BARO, HT), and anomaly detection (SARIMA, Z-score, EWMA). Includes evaluation table showing which algorithms are used by each candidate (Watchdog, Davis, DoWhy GCM, MicroRCA, RCAEval, PyRCA, Coroot, SkyWalking) and key libraries (DoWhy, causal-learn, lingam, statsmodels, pgmpy). Essential reference for algorithm selection and implementation.

### 2. [rca-design.md](../docs/root-cause-analysis/rca-design.md)
**Complete pipeline architecture** covering four layers: Endpoint Clustering (entity refinement), Story Construction (incident scoping), Graph-based RCA (suspect narrowing), and Causal RCA (root cause attribution). Explains why each layer is needed, how they cooperate, and their applicability to Business Transaction (BT) scoping. Includes head-to-head comparison table, candidate mapping, and practical implementation guidelines. Critical for understanding the full RCA system architecture beyond individual algorithms.

### 3. [graph and causal summary.md](graph-and-causal-summary.md)
**Focused comparison** of Graph-based vs Causal RCA families. Explains core mathematical differences (random walk/PageRank vs counterfactual/Shapley), data requirements (incident-window correlations vs 2-4 week history), temporal modeling approaches, and event handling (deploy, config changes). Demonstrates BT-scoped RCA concept showing how both families work on BT subgraphs. Recommends hybrid pipeline (Graph for filtering + Causal for precision) with detailed applicability scenarios.

### 4. [api-clustering.md](../docs/analysis/api-clustering.md)
**Endpoint-level granularity analysis** solving the masking problem where low-traffic endpoint failures (1% of traffic with 100% errors) are hidden in service-level aggregates (1% service error rate). Documents how Datadog (Resource entity), Dynatrace (per-request baselining + Key Requests), SkyWalking (endpoint-level scope + STAM topology), and Coroot handle endpoint detection, URL normalization, and endpoint-level anomaly detection/topology/RCA. Includes evaluation table and findings that academic RCA systems (MicroHECL, MicroRCA, TraceRCA) operate at service level only. Essential for PoC entity model design.

### 5. [llm-role.md](../docs/analysis/llm-role.md)
**Boundary analysis** between algorithmic RCA and LLM usage. Documents industry pattern (Coroot, Dynatrace, Datadog): deterministic algorithms (graph/causal) perform detection and root cause ranking; LLM performs summarization, remediation suggestions, and unstructured log interpretation. Includes applicability table showing which tasks require LLM (stacktrace analysis, cross-domain reasoning, runbook matching) vs algorithms alone (anomaly detection, graph propagation, metric correlation). Confirms PoC scope (5 fault scenarios) does not require LLM; LLM becomes essential for production incidents with unstructured evidence.

### 6. [log-based-rca.md](../docs/analysis/log-based-rca.md)
**End-to-end log analytics pipeline** from raw logs to RCA verdict. Six stages: (1) Collection & Enrichment (source tagging, timestamp normalization), (2) Parsing (Grok, JSON flattening), (3) Template Mining (Drain, Spell, LenMa algorithms reducing millions of lines to thousands of patterns), (4) Anomaly Detection (frequency-based, new pattern, semantic, DeepLog LSTM), (5) Correlation Engine (temporal co-occurrence, tag-based, cross-signal), (6) Causal Reasoning (topology traversal, Granger causality, Bayesian inference, GNN). Includes algorithm selection guide and complexity analysis. Critical for understanding how logs integrate with metric-based RCA.

### 7. [rca-case-study.md](rca-case-study.md)
**Worked example** demonstrating all RCA pipeline stages step-by-step on an 8-service online shop with two independent failures (DB bad index after deploy + Cart service bug). Tutorial format explaining Endpoint Clustering (how GW serves 98% Site + 1% Checkout + 1% Cart, masking both problems), Story Construction (similarity-based grouping), Graph RCA (PPR walk mathematics with concrete numbers), and Causal RCA (Shapley attribution). Includes PlantUML diagrams, detailed math explanations for non-mathematicians, and shows why BT-scoped RCA is necessary (Checkout BT subgraph isolates DB root cause from Cart bug).

### 8. [watchdog stories corelation.md](watchdog-stories-corelation.md)
**Datadog Watchdog research** documenting Story Construction algorithm (anomaly similarity across time/topology/tags/metric-type dimensions → connected components clustering), RCA Enrichment (Root Cause → Critical Failure → Impact), and Impact Analysis (APM-to-RUM correlation). Reconstructs unpublished grouping algorithm from official blog posts with suggested weights: `sim = 0.4·time + 0.3·topo + 0.2·tags + 0.1·metric_type`. Documents three anomaly detection algorithms (Basic/Agile/Robust SARIMA), faulty deployment detection, and Watchdog Explains tag decomposition. Reference model for our Story construction design.

---

## Unified Algorithm Evaluation Table

| # | Algorithm | Category | Layer | Uses Topology | Requires Training | Complexity | Key Use Cases | Used By |
|---|-----------|----------|-------|---------------|-------------------|-----------|---------------|---------|
| 1 | **Story Clustering** | Incident Scoping | Story | Read-only (similarity) | Optional (weights) | Low (O(A²) for A anomalies) | Group related anomalies into coherent incidents | Watchdog, Davis |
| 2 | **Endpoint Clustering** | Entity Refinement | Preprocessing | Required (trace topology) | No (rule-based) | Low (O(1) per span) | URL normalization, endpoint-to-endpoint topology | Dynatrace, Datadog, SkyWalking |
| 3 | **Personalized PageRank** | Graph RCA | Graph | Required (DCG) | No | Low (O(V+E) per iteration) | Fast suspect narrowing on dependency graph | MicroRCA, RCAEval |
| 4 | **Random Walk with Restart** | Graph RCA | Graph | Required (DCG) | No | Low (O(V²) per iteration) | Same as PPR, different formulation | PyRCA, MicroCause |
| 5 | **Fault Tree Analysis** | Graph RCA | Graph | Required (DCG/DAG) | No (rule-based) | Medium (O(V+E)) | Deterministic topology traversal | Davis AI |
| 6 | **Multi-Signal Fusion** | Graph RCA | Graph | Required | Optional (ML weights) | Low (O(V)) | Combine temporal/graph/event/metric signals | Watchdog |
| 7 | **SCM + Shapley Attribution** | Causal Inference | Causal | Required (DAG) | Yes (2-4 weeks) | High (O(2ⁿ) exact, approx available) | Precise root cause with counterfactual explanation | DoWhy GCM |
| 8 | **Granger Causality** | Causal Discovery | Causal | Discovers | Yes (normal data) | Medium (O(n²·p·T)) | Temporal causal graph from time series | PyRCA, RCAEval |
| 9 | **PC Algorithm** | Causal Discovery | Causal | Discovers | Yes (normal data) | High (O(Vᵈ)) | Constraint-based causal discovery | PyRCA, RCAEval |
| 10 | **LiNGAM** | Causal Discovery | Causal | Discovers | Yes (normal data) | Medium (O(V³·T)) | Non-Gaussian causal discovery, full DAG | PyRCA, RCAEval |
| 11 | **GES** | Causal Discovery | Causal | Discovers | Yes (normal data) | High (O(n⁴) worst) | Score-based causal discovery | PyRCA |
| 12 | **BARO** | Statistical RCA | Causal | No (graph-free) | No | Medium (O(V²·n)) | Graph-free Bayesian ranking | RCAEval |
| 13 | **Hypothesis Testing** | Statistical RCA | Causal | Optional | No | Low (O(V·n)) | Statistical significance testing on causal graph | PyRCA |
| 14 | **Bayesian Inference** | Causal Inference | Causal | Required (BN) | Yes (CPDs) | High (O(2^V) exact) | Probabilistic reasoning on Bayesian Network | PyRCA |
| 15 | **SARIMA** | Anomaly Detection | Detection | No | Yes (auto-fit) | Medium (O(n²)) | Seasonal time series forecasting | Watchdog (Agile/Robust) |
| 16 | **Z-score** | Anomaly Detection | Detection | No | No | Low (O(n)) | Statistical deviation detection | MicroRCA, widespread |
| 17 | **EWMA** | Anomaly Detection | Detection | No | No | Low (O(n)) | Adaptive baseline, no seasonality | Watchdog (Basic) |
| 18 | **Birch Clustering** | Anomaly Detection | Detection | No | No (unsupervised) | Medium (O(n·d)) | Extract anomalous subgraph | MicroRCA |
| 19 | **Drain** | Log Template Mining | Logs | No | No | Low (O(1) amortized) | Real-time log pattern extraction | Log analytics systems |
| 20 | **DeepLog** | Log Sequence Detection | Logs | No | Yes (LSTM) | High (O(k·h²·T)) | Log sequence anomaly (LSTM) | Selective (critical paths) |
| 21 | **Granger on Logs** | Log Causal Discovery | Logs | Discovers | Yes | Medium | Causal graph from log pattern time series | Research |
| 22 | **GNN** | ML/DL RCA | Graph | Required | Yes (labeled incidents) | High (O(V·E·L), GPU) | Learn RCA from labeled historical incidents | Watchdog (unverified) |
| 23 | **Neural Granger** | Temporal Causal Discovery | Causal | Discovers | Yes | High (GPU beneficial) | Non-linear temporal causality | RUN |

**Legend**: V=services, E=edges, n=samples, T=time series length, d=dimensions, p=lags, A=anomalies, h=hidden units, L=GNN layers, k=sequence window

---

## Candidate-Algorithm-Layer Mapping

| Candidate            |  Endpoint Clustering  |  Story Construction   |   Graph RCA    |         Causal RCA         |  Anomaly Detection  | Notes                                |
|----------------------|:---------------------:|:---------------------:|:--------------:|:--------------------------:|:-------------------:|--------------------------------------|
| **Datadog Watchdog** |      ✅ Resource       |       ✅ Stories       | ✅ Multi-Signal |             ❌              |    ✅ SARIMA/EWMA    | Reference model for Story + Graph    |
| **Dynatrace Davis**  | ✅ SDv2 + Key Requests |      ✅ Problems       |  ✅ Fault Tree  |             ❌              | ✅ Adaptive baseline | Reference model for Endpoint + Graph |
| **DoWhy GCM**        |           ❌           |           ❌           |       ❌        |      ✅ SCM + Shapley       |          ❌          | Pure causal inference library        |
| **MicroRCA**         |           ❌           | ⚠️ Anomalous subgraph |     ✅ PPR      |             ❌              |  ✅ Birch + Z-score  | Graph-based only                     |
| **RCAEval**          |           ❌           |           ❌           |  ✅ Baselines   |        ✅ 15 methods        |          ❌          | Benchmark suite                      |
| **PyRCA**            |           ❌           |           ❌           | ✅ Random Walk  | ✅ PC/LiNGAM/Granger/GES/BI |          ❌          | Hybrid Graph + Causal                |
| **RUN**              |           ❌           |           ❌           |     ✅ PPR      |      ✅ Neural Granger      |          ❌          | Hybrid with temporal                 |
| **BARO**             |           ❌           |           ❌           |       ❌        |       ✅ Statistical        |          ❌          | Graph-free ranking                   |
| **Coroot**           |    ⚠️ Traces only     |           ❌           | ⚠️ Service map |             ❌              |   ✅ SLO burn-rate   | eBPF-based, limited RCA              |
| **SkyWalking**       |   ✅ Endpoint scope    |           ❌           |  ⚠️ Topology   |             ❌              |   ✅ Threshold/ML    | Strong endpoint support, weak RCA    |

---

## Recommended Pipeline for PoC

Based on analysis across all documents:

```plantuml
@startuml
start

:Phase 0: Entity Model (Preprocessing)
----
Endpoint Clustering
• URL normalization (http.route from OTel + OTTL regex)
• Endpoint-to-endpoint topology from traces
• Per-endpoint RED metrics;

:Phase 1: Detection & Scoping
----
Anomaly Detection: Z-score + EWMA
Story Construction: Similarity-based clustering
• sim = 0.4·time + 0.3·topo + 0.2·tags + 0.1·metric
• Connected components → Stories
• Attach deploy/change events
Output: Story{time_window, anomalies, events, subgraph_G_S};

:Phase 2: Graph-based RCA (Fast Scan)
----
Personalized PageRank on Story subgraph G_S
• Edge weights: incident-window correlation (Pearson)
• Deploy events as special nodes (score=0.9)
• Teleportation to anomalous nodes (ρ=0.15)
Output: Ranked suspects (top-K=3-5);

:Phase 3: Causal RCA (Precise Attribution)
----
DoWhy GCM on Story DAG
• Run only on top-K suspects from Graph layer
• Fit causal mechanisms from 2-4 week normal data
• Shapley attribution
Output: {entity: attribution_score, explanation};

:Phase 4: Output
----
Combined ranking: w₁·causal + w₂·graph
RCA Verdict: (root_cause, critical_failure, impact);

stop
@enduml
```

**Key decisions:**
1. **Endpoint Clustering** — mandatory to avoid masking low-traffic failures
2. **Story Construction** — groups anomalies, defines RCA scope, attaches change events
3. **Graph first** — PPR is fast (seconds), handles DCG, narrows suspects
4. **Causal second** — SCM+Shapley is slower but precise, runs only on top-K
5. **BT scoping** — when BT anomaly detected, use BT subgraph for all layers

---

## Implementation Prompt for Future Work

When implementing RCA algorithms for the PoC, use the following context:

**System:** Microservice architecture with 12-15 services, 5 fault scenarios (DB down, latency spike, resource exhaustion, deployment regression, cascading failure). Telemetry: metrics (Prometheus), traces (OTel), logs (OTel). Topology: NetworkX DiGraph from traces.

**Entity model:** Start with endpoint-level entities. Each endpoint = `(service, http.route)`. Per-endpoint RED metrics. Endpoint-to-endpoint topology from parent→child span relationships. URL normalization via OTel `http.route` + OTTL regex fallback.

**Pipeline:**
1. **Story Construction:** Implement similarity-based online clustering. Anomaly event arrives → compute `sim(event, existing_stories)` using temporal (exp decay, τ=10min), topological (1/(1+distance)), tag (Jaccard), metric-type (latency↔latency=1.0, latency↔error=0.5) dimensions. Weights: `[0.4, 0.3, 0.2, 0.1]`. Threshold θ=0.5 for grouping. Attach deploy events if within `[t_start-10min, t_end+5min]` and entity overlap.

2. **Graph RCA (PPR):** On Story subgraph `G_S`, compute edge weights from incident-window Pearson correlation between endpoint RED metrics (only on existing topology edges, not Cartesian product). Add deploy nodes with fixed score=0.9, edges to affected services weighted by timestamp proximity. Run PPR: `pi^(t+1) = (1-ρ)·T'·pi^(t) + ρ·a_norm` where ρ=0.15, `a` = anomaly scores. Iterate 50-100 times until `||Δpi|| < 1e-6`. Return top-5 by visit share.

3. **Causal RCA (DoWhy GCM):** Convert Story DAG (break cycles via topological sort + edge removal). Fit SCM on 2-4 week normal data for top-K=3 suspects from PPR. Use DoWhy `attribute_anomalies(target=symptom_metric, anomaly_samples=incident_window)`. Shapley attribution outputs contribution scores. Deploy events as exogenous binary time-series `Deploy_X(t) ∈ {0,1}`.

4. **Combined ranking:** `score_i = 0.6·shapley_i + 0.4·ppr_i`. Top-1 = root cause. Earliest anomaly in Story = critical failure.

**Success criteria (from requirements.md):** ≥2/3 algorithms rank true root cause in top-2 for ≥4/5 scenarios. Algorithms: PPR, DoWhy GCM, BARO (graph-free baseline). Target: PPR+GCM both rank correctly.

**Libraries:** DoWhy (causal), causal-learn (PC/LiNGAM if needed), NetworkX (graphs), statsmodels (Granger if needed), scikit-learn (correlation, anomaly detection).

**Constraints:** No LLM usage (deterministic only). No GNN (requires labeled data). CPU-only (no GPU). SQLite topology store + ClickHouse telemetry (per Coroot research). Prometheus-compatible metrics.

**BT scoping:** If BT anomaly detected, extract BT subgraph from full topology, use BT-scoped metrics (computed within BT trace context), run full pipeline (Story→Graph→Causal) on BT scope. BT entry point = PPR starting node.

**Endpoint-level detail:** For PoC, implement 2-3 endpoints per key service (e.g., GW:`/checkout`, GW:`/cart`, GW:`/site`). Demonstrate that endpoint-level topology detects masked failures (1% traffic, 100% error) while service-level misses them.

**Timeline:** Implement Story + Graph (PPR) first (Weeks 1-2). Add Causal (DoWhy GCM) second (Weeks 3-4). BARO baseline (Week 5). Endpoint clustering can be done in parallel with Story (uses trace spans, independent of anomaly detection).

---

## Key Findings Summary

1. **Industry consensus:** All production systems use deterministic algorithmic RCA (Graph/Causal), with LLM only for post-processing (summarization, remediation). LLM not required for PoC.

2. **Endpoint clustering is critical:** Service-level metrics mask low-traffic failures. Dynatrace (per-request baselining), Datadog (Resource entity), SkyWalking (endpoint scope) all solve this. Academic RCA ignores it entirely.

3. **Story Construction is the missing layer:** Graph and Causal RCA assume incident scope is pre-defined. Story groups anomalies, attaches events, defines subgraph. Watchdog's similarity-based clustering is the reference model.

4. **Hybrid Graph+Causal is best practice:** Graph (PPR) narrows suspects in seconds. Causal (SCM+Shapley) provides precise attribution on top-K. Neither alone is sufficient.

5. **BT scoping is the natural unit:** Business Transaction subgraphs align with actual causal chains. BT-scoped metrics have tighter causal relationships than service-level aggregates. Both Graph and Causal benefit from BT scope.

6. **Deploy events are the strongest signal:** Timestamp correlation (anomaly starts 5-30min after deploy) provides near-certain causality. Graph layer adds deploy nodes with boosted scores. Causal layer models as exogenous variables.

7. **Log-based RCA complements metric-based:** Template mining (Drain) reduces logs to patterns. Frequency-based anomaly detection on patterns. Granger causality on log time series discovers missing topology. Integration via cross-signal correlation.

8. **Complexity vs accuracy tradeoff:** PPR (O(V+E), seconds) → BARO (O(V²), seconds) → SCM+Shapley (O(2ⁿ) exact, minutes). Fast methods for real-time, slow methods for post-incident analysis.

9. **Data requirements vary:** Graph needs incident-window only. Causal needs 2-4 weeks normal data for model fitting. Story needs anomaly event stream. Logs need template registry from normal operation.

10. **Open-source gaps:** No end-to-end system exists with Endpoint Clustering + Story + Graph + Causal + BT scoping. Dynatrace (commercial) is closest. Our PoC fills this gap.
