# RCA Algorithms Analysis

This document catalogs RCA algorithms used in selected candidates with detailed explanations, proof links, and technical assessment.

<!-- TOC -->
* [RCA Algorithms Analysis](#rca-algorithms-analysis)
  * [Algorithm List](#algorithm-list)
    * [1. Graph Neural Networks (GNN)](#1-graph-neural-networks-gnn)
    * [2. SARIMA (Seasonal AutoRegressive Integrated Moving Average)](#2-sarima-seasonal-autoregressive-integrated-moving-average)
    * [3. Personalized PageRank](#3-personalized-pagerank)
    * [4. Structural Causal Models (SCM) with Shapley Attribution](#4-structural-causal-models-scm-with-shapley-attribution)
    * [5. Fault Tree Analysis](#5-fault-tree-analysis)
    * [6. Multi-Signal Causality Scoring](#6-multi-signal-causality-scoring)
    * [7. Granger Causality](#7-granger-causality)
    * [8. PC Algorithm (Peter-Clark)](#8-pc-algorithm-peter-clark)
    * [9. LiNGAM (Linear Non-Gaussian Acyclic Model)](#9-lingam-linear-non-gaussian-acyclic-model)
    * [10. BARO (Bayesian Approach for Root cause analysis in Online systems)](#10-baro-bayesian-approach-for-root-cause-analysis-in-online-systems)
    * [11. Random Walk with Restart](#11-random-walk-with-restart)
    * [12. Hypothesis Testing (HT)](#12-hypothesis-testing-ht)
    * [13. Bayesian Inference](#13-bayesian-inference)
    * [14. Birch Clustering](#14-birch-clustering)
    * [15. Z-score (Statistical Deviation)](#15-z-score-statistical-deviation)
    * [16. EWMA (Exponentially Weighted Moving Average)](#16-ewma-exponentially-weighted-moving-average)
    * [17. Percentile-based Detection](#17-percentile-based-detection)
    * [18. Holt-Winters Exponential Smoothing](#18-holt-winters-exponential-smoothing)
    * [19. SLO Burn Rate Monitoring](#19-slo-burn-rate-monitoring)
    * [20. Threshold-based Alarms](#20-threshold-based-alarms)
    * [21. RCD (Random Causal Discovery)](#21-rcd-random-causal-discovery)
    * [22. CIRCA (Causal Inference for Root Cause Analysis)](#22-circa-causal-inference-for-root-cause-analysis)
    * [23. GES (Greedy Equivalence Search)](#23-ges-greedy-equivalence-search)
  * [Algorithm Categories](#algorithm-categories)
    * [Graph-based RCA Algorithms](#graph-based-rca-algorithms)
    * [Causal Discovery Algorithms](#causal-discovery-algorithms)
    * [Causal Inference Algorithms](#causal-inference-algorithms)
    * [Statistical RCA Algorithms](#statistical-rca-algorithms)
    * [Anomaly Detection Algorithms](#anomaly-detection-algorithms)
    * [Machine Learning / Deep Learning](#machine-learning--deep-learning)
  * [Algorithm Evaluation Table](#algorithm-evaluation-table)
  * [Candidate-Algorithm Usage Matrix](#candidate-algorithm-usage-matrix)
  * [Key Libraries and References](#key-libraries-and-references)
  * [Reference Model: Datadog Watchdog](#reference-model-datadog-watchdog)
    * [Anomaly Detection Layer](#anomaly-detection-layer)
    * [Story Definition and Grouping Criteria](#story-definition-and-grouping-criteria)
    * [Story Lifecycle](#story-lifecycle)
    * [RCA Enrichment Structure](#rca-enrichment-structure)
    * [Watchdog Explains (Tag Decomposition)](#watchdog-explains-tag-decomposition)
    * [Impact Analysis](#impact-analysis)
    * [Metric Correlations](#metric-correlations)
    * [What is Confirmed vs Reconstructed](#what-is-confirmed-vs-reconstructed)
    * [Implications for Our RCA System](#implications-for-our-rca-system)
<!-- TOC -->

---

## Algorithm List

### 1. Graph Neural Networks (GNN)
**Used in:** Datadog Watchdog (⚠️ unverified — no public Datadog source confirms GNN usage)
**Purpose:** Deep learning on service dependency graphs to classify root causes. Takes service graph with node features (latency, error rate, CPU) and edge features (call relationships), propagates information through graph layers to predict which service is the root cause vs. victim vs. normal.
**Technical:** Message-passing neural network where each node aggregates neighbor features over L layers. Requires labeled training data (historical incidents with known root causes). GPU beneficial for training, CPU sufficient for inference.
**Verification:** Datadog docs describe Watchdog walking upstream through APM service maps to correlate anomalies ([docs](https://docs.datadoghq.com/watchdog/)), but do not publicly confirm GNN specifically. May be graph traversal heuristics instead.
**Complexity:** High — O(V*E*L) for L layers, training requires GPU.

### 2. SARIMA (Seasonal AutoRegressive Integrated Moving Average)
**Used in:** Datadog Watchdog ("Agile" and "Robust" anomaly detection algorithms)
**Purpose:** Time series forecasting to establish baseline behavior and detect anomalies. Model: ARIMA(p,d,q)(P,D,Q)[s] learns seasonal patterns (daily, weekly) and forecasts expected values with confidence intervals. Deviations beyond bounds flagged as anomalies.
**Technical:** Datadog docs confirm three anomaly detection algorithms: "Basic" (EWMA), "Agile" (SARIMA variant, adapts quickly to level shifts), "Robust" (SARIMA variant, downweights recent anomalies in baseline). Seasonality: hourly/daily/weekly/auto.
**Proof:** [Datadog Anomaly Detection docs](https://docs.datadoghq.com/monitors/types/anomaly/)
**Complexity:** Medium — O(n*(p+q+P+Q)^2) for MLE parameter estimation. CPU only.

### 3. Personalized PageRank
**Used in:** MicroRCA, RCAEval (pc_pagerank, granger_pagerank, lingam_pagerank), PyRCA (Random Walk)
**Purpose:** Graph-based root cause ranking. Constructs transition matrix from causal graph edge weights (row-normalized). Performs random walk biased toward anomalous nodes via teleportation: `pi^(t+1) = (1-rho)*T'*pi^(t) + rho*a_normalized`, where rho=0.1-0.3 is teleportation probability. Stationary distribution ranks root causes.
**Technical:** MicroRCA pipeline: (1) build attributed graph from service metrics + call latencies, (2) extract anomalous subgraph via Birch clustering, (3) run PPR on subgraph. Achieved 89% precision, 97% MAP on Sock-Shop benchmark.
**Proof:** [MicroRCA paper (HAL)](https://inria.hal.science/hal-02441640/file/main.pdf), [MicroRCA GitHub](https://github.com/elastisys/MicroRCA)
**Complexity:** Low — O(V+E) per iteration, typically 50-100 iterations to converge. CPU only.

### 4. Structural Causal Models (SCM) with Shapley Attribution
**Used in:** DoWhy GCM
**Purpose:** Causal inference framework to quantify each service's contribution to downstream anomalies. Fits causal mechanisms (conditional distributions) between connected services from normal-period data. During incident, uses Shapley values to attribute observed anomaly to upstream contributions. Identifies which upstream service's deviation explains the most variance in the target anomaly.
**Technical:** DoWhy GCM provides `attribute_anomalies()` API. Example: microservice architecture with Caching Service identified as root cause of downstream latency. Shapley attribution decomposes anomaly into per-node contributions.
**Proof:** [DoWhy GCM RCA notebook](https://www.pywhy.org/dowhy/v0.11.1/example_notebooks/gcm_rca_microservice_architecture.html), [DoWhy GitHub](https://github.com/py-why/dowhy), [AWS Science blog](https://www.amazon.science/blog/aws-contributes-novel-causal-machine-learning-algorithms-to-dowhy)
**Complexity:** High — O(2^n) for exact Shapley (n=number of direct causes). Approximation methods available. CPU only, no GPU needed.

### 5. Fault Tree Analysis
**Used in:** Dynatrace Davis AI
**Purpose:** Deterministic rule-based graph traversal over Smartscape topology to trace failures. When anomalies detected, Davis correlates temporally and topologically related events into a single "problem" entity. Walks Smartscape dependency graph in reverse — from impacted service backward through dependencies (service->process->host->cloud) to find deepest anomalous node as root cause.
**Technical:** Davis AI is marketed as "deterministic AI" — rule-based causal inference, not probabilistic neural networks. Causal rules are built into the engine (e.g., process crash on host precedes downstream service failures + topology confirms dependency = infer process crash as root cause). No training phase, no labeled data needed.
**Proof:** [Davis AI RCA docs](https://docs.dynatrace.com/docs/platform/davis-ai/basics/davis-ai-root-cause-analysis), [Smartscape topology](https://docs.dynatrace.com/docs/platform/smartscape)
**Complexity:** Medium — O(V+E) graph traversal. CPU only, no GPU.

### 6. Multi-Signal Causality Scoring
**Used in:** Datadog Watchdog
**Purpose:** Correlation of multiple signal types to rank root causes: APM traces (latency, errors), infrastructure metrics (CPU, memory), logs (error spikes), deployment events. Watchdog walks upstream through service dependency graph checking temporal correlation of anomalies.
**Technical:** Multi-signal correlation is documented. ⚠️ Specific weights (50-30-15-5 for temporal/graph/event/metric) are NOT publicly documented by Datadog — treat as unverified.
**Proof:** [Watchdog docs](https://docs.datadoghq.com/watchdog/), [Watchdog RCA](https://docs.datadoghq.com/watchdog/rca/)
**Complexity:** Low — O(V) scoring pass after anomaly detection. CPU only.

### 7. Granger Causality
**Used in:** PyRCA, RCAEval (granger_pagerank)
**Purpose:** Causal discovery via temporal predictive testing. Tests whether past values of metric X improve prediction of metric Y beyond Y's own history (Granger, 1969). Uses VAR framework: fits `Y_t = c + A_1*Y_{t-1} + ... + A_p*Y_{t-p} + e_t`, tests joint significance of cross-variable lag coefficients via F-test. Builds directed causal graph where edges = "X Granger-causes Y" at significance level alpha.
**Technical:** Assumes stationarity, linearity, no instantaneous effects. Lag order p selected via AIC/BIC. Implemented in `statsmodels`. Works well when causal effects manifest with time delay (e.g., DB slowdown -> API latency increase 1-2 min later). Simplest and fastest causal discovery method in PyRCA.
**Proof:** [statsmodels Granger](https://www.statsmodels.org/stable/generated/statsmodels.tsa.stattools.grangercausalitytests.html), [PyRCA GitHub](https://github.com/salesforce/PyRCA), [PyRCA paper](https://arxiv.org/abs/2306.11012)
**Complexity:** Medium — O(n^2*p*T) where n=variables, p=lags, T=samples. CPU only.

### 8. PC Algorithm (Peter-Clark)
**Used in:** PyRCA, RCAEval (pc_pagerank)
**Purpose:** Constraint-based causal discovery using conditional independence (CI) tests (Spirtes & Glymour, 1991). Steps: (1) start with complete undirected graph, (2) remove edges via CI tests at increasing conditioning set sizes, (3) orient v-structures (colliders), (4) propagate orientations via Meek's rules. Output: CPDAG (partially directed graph — some edges remain undirected).
**Technical:** Default CI test: Fisher-z (partial correlation, assumes Gaussian/linear). PC-stable variant fixes order-dependence. Assumes causal sufficiency (no latent confounders — use FCI variant if confounders suspected). Implemented in `causal-learn` library.
**Proof:** [causal-learn GitHub](https://github.com/py-why/causal-learn), Spirtes, Glymour, Scheines "Causation, Prediction, and Search" (2000)
**Complexity:** High — O(n^d) where d=max graph degree. For sparse graphs tractable; for dense graphs exponential. CPU only.

### 9. LiNGAM (Linear Non-Gaussian Acyclic Model)
**Used in:** PyRCA, RCAEval (lingam_pagerank)
**Purpose:** Causal discovery exploiting non-Gaussianity to uniquely identify full DAG (not just equivalence class like PC/GES). Model: `X = B*X + e` where e are independent non-Gaussian disturbances. By Darmois-Skitovitch theorem, the mixing matrix is uniquely identifiable from non-Gaussian sources.
**Technical:** DirectLiNGAM variant (used in PyRCA): iteratively finds most exogenous variable by testing independence of regression residuals, removes its effect, repeats. Gives fully directed graph with edge weights (causal effect sizes). IT metrics are often non-Gaussian (heavy-tailed latency, skewed error rates) — exactly what LiNGAM needs. Implemented in `causal-learn` and `lingam` packages.
**Proof:** [LiNGAM paper (JMLR 2006)](https://jmlr.org/papers/v7/shimizu06a.html), [lingam package](https://github.com/cdt15/lingam), [lingam docs](https://lingam.readthedocs.io/)
**Complexity:** Medium — O(V^3*T) for DirectLiNGAM. CPU only, no GPU.

### 10. BARO (Bayesian Approach for Root cause analysis in Online systems)
**Used in:** RCAEval, BARO standalone
**Purpose:** Graph-free statistical ranking using Multivariate Bayesian Online Change Point Detection. Ranks entities by statistical significance of metric deviations without requiring dependency graph. FSE'24 Best Artifact Award.
**Technical:** Benchmarked on 735 failure cases across Online Boutique, Sock Shop, Train Ticket (3 microservice systems). Performance: Avg@5 = 0.91 (CPU faults), 0.96 (MEM faults), 0.95 (DELAY faults). Comparable or better than graph-based methods while requiring no topology.
**Proof:** [BARO GitHub](https://github.com/phamquiluan/baro), [RCAEval GitHub](https://github.com/phamquiluan/RCAEval), [RCAEval paper](https://arxiv.org/pdf/2412.17015)
**Complexity:** Medium — O(V^2*n). CPU only, no GPU.

### 11. Random Walk with Restart
**Used in:** PyRCA
**Purpose:** Graph-based root cause localization (same mathematical foundation as #3 Personalized PageRank). Constructs transition matrix from causal graph, assigns anomaly scores to nodes, performs random walk with teleportation biased toward anomalous nodes. Based on MicroCause/CloudRanger approach.
**Technical:** Key parameter: teleportation probability rho (analogous to PageRank damping). Stationary distribution pi_* ranks root causes. In PyRCA, used as Phase 2 (RCA identification) after Phase 1 (causal graph construction via Granger/PC/LiNGAM).
**Proof:** [PyRCA GitHub](https://github.com/salesforce/PyRCA), Wang et al. "CloudRanger" IEEE CLOUD 2018, Meng et al. "MicroCause" WWW 2020
**Complexity:** Low — O(V^2) per iteration, ~50-100 iterations. CPU only.

### 12. Hypothesis Testing (HT)
**Used in:** PyRCA
**Purpose:** Statistical root cause identification (epsilon-Diagnosis style). For each node in causal graph, performs two-sample test (KS-test, t-test) comparing metric distribution in normal vs. anomalous windows. Propagates scores along causal graph edges — nodes that are both highly anomalous AND have anomalous downstream effects rank highest.
**Proof:** [PyRCA GitHub](https://github.com/salesforce/PyRCA)
**Complexity:** Low — O(V*n). CPU only.

### 13. Bayesian Inference
**Used in:** PyRCA
**Purpose:** Probabilistic reasoning on causal DAG modeled as Bayesian Network. Fits conditional probability distributions (CPDs) from normal data using `pgmpy` library. During incident, computes posterior P(node_i = root_cause | observed_anomalies) via belief propagation or variable elimination.
**Proof:** [PyRCA GitHub](https://github.com/salesforce/PyRCA), [pgmpy](https://github.com/pgmpy/pgmpy)
**Complexity:** High — exponential in graph treewidth for exact inference. For sparse causal graphs, tractable. CPU only.

### 14. Birch Clustering
**Used in:** MicroRCA
**Purpose:** Unsupervised hierarchical clustering to extract anomalous subgraph before RCA. In MicroRCA pipeline: clusters service metrics into normal vs. anomalous groups, then PPR runs only on anomalous subgraph.
**Proof:** [MicroRCA paper](https://inria.hal.science/hal-02441640/file/main.pdf)
**Complexity:** Medium — O(n*d). CPU only, unsupervised ML.

### 15. Z-score (Statistical Deviation)
**Used in:** MicroRCA, anomaly detection in multiple systems
**Purpose:** Statistical anomaly detection: z = (x - mean) / std. Computes rolling mean and standard deviation over time window, flags values exceeding threshold (e.g., 3sigma) as anomalies.
**Complexity:** Low — O(n). CPU only.

### 16. EWMA (Exponentially Weighted Moving Average)
**Used in:** Datadog Watchdog ("Basic" anomaly detection algorithm)
**Purpose:** Adaptive anomaly detection: S_t = alpha*X_t + (1-alpha)*S_{t-1}. No seasonality support. Adapts quickly to level shifts. Detects anomalies as deviations from EWMA baseline.
**Proof:** [Datadog Anomaly Detection docs](https://docs.datadoghq.com/monitors/types/anomaly/)
**Complexity:** Low — O(n). CPU only.

### 17. Percentile-based Detection
**Used in:** Datadog Watchdog (Basic detection)
**Purpose:** Simple anomaly detection using historical percentile bounds. Computes 5th and 95th percentiles from last 72 hours, flags values outside bounds as anomalies, no training required.
**Complexity:** Low — O(n log n). CPU only.

### 18. Holt-Winters Exponential Smoothing
**Used in:** Datadog Watchdog (⚠️ unverified — Datadog docs reference SARIMA, not Holt-Winters by name)
**Purpose:** Time series forecasting with trend and seasonality components. Triple exponential smoothing with level, trend, and seasonal equations (alpha, beta, gamma parameters).
**Verification:** Datadog's "Agile" and "Robust" algorithms are described as SARIMA-based in official docs, not Holt-Winters. These are related but distinct methods.
**Complexity:** Low — O(n*s) where s=seasonal period. CPU only.

### 19. SLO Burn Rate Monitoring
**Used in:** Coroot
**Purpose:** Rule-based anomaly detection using multi-window burn rate (Google SRE Workbook method). Monitors error budget consumption rate, alerts when SLO violation is imminent.
**Complexity:** Low — O(1). CPU only.

### 20. Threshold-based Alarms
**Used in:** Apache SkyWalking, Prometheus+Grafana
**Purpose:** Simple rule-based alerting when metric crosses static threshold (e.g., error_rate > 5%). No learning or adaptation.
**Complexity:** Low — O(1). CPU only.

### 21. RCD (Random Causal Discovery)
**Used in:** RCAEval
**Purpose:** Ensemble causal discovery combining multiple algorithms (PC, GES, etc.) and aggregating results for more robust causal graph.
**Proof:** [RCAEval GitHub](https://github.com/phamquiluan/RCAEval)
**Complexity:** High — sum of constituent methods. CPU only.

### 22. CIRCA (Causal Inference for Root Cause Analysis)
**Used in:** RCAEval
**Purpose:** Combines causal discovery with root cause localization. First discovers causal graph, then localizes root causes by analyzing which nodes have unexplained variance in causal model.
**Proof:** [RCAEval GitHub](https://github.com/phamquiluan/RCAEval)
**Complexity:** High. CPU only.

### 23. GES (Greedy Equivalence Search)
**Used in:** PyRCA
**Purpose:** Score-based causal discovery (Chickering, 2002). Two phases: Forward (greedily add edges to maximize BIC score) and Backward (greedily remove edges). Output: CPDAG. More robust to non-stationary data than PC. Proven consistent for linear Gaussian models.
**Proof:** [GES paper (JMLR 2002)](https://jmlr.org/papers/v3/chickering02b.html), [causal-learn GitHub](https://github.com/py-why/causal-learn)
**Complexity:** High — roughly O(n^4) worst case per step. CPU only.

---

## Algorithm Categories

### Graph-based RCA Algorithms
- Personalized PageRank
- Random Walk with Restart
- Fault Tree Analysis
- Multi-Signal Causality Scoring (graph component)

### Causal Discovery Algorithms
- Granger Causality
- PC Algorithm
- LiNGAM
- GES
- RCD

### Causal Inference Algorithms
- Structural Causal Models (SCM)
- Shapley Attribution
- Bayesian Inference
- CIRCA

### Statistical RCA Algorithms
- BARO
- Hypothesis Testing

### Anomaly Detection Algorithms
- SARIMA
- Z-score
- EWMA
- Percentile-based Detection
- Holt-Winters
- Birch Clustering
- SLO Burn Rate
- Threshold-based Alarms

### Machine Learning / Deep Learning
- Graph Neural Networks (GNN)

---

## Algorithm Evaluation Table

Pipeline layer legend: **Preprocessing** = entity-model refinement; **Detection** = anomaly detection; **Story** = incident scoping; **Graph** = graph-based RCA; **Causal** = causal RCA; **Logs** = log-specific.

| # | Algorithm | Category | Layer | Used In | Uses Topology | Requires Training | LLM/ML | Complexity | Purpose |
|---|-----------|----------|-------|---------|---------------|-------------------|--------|------------|---------|
| 1 | Graph Neural Networks (GNN) | ML/DL | Graph | Datadog Watchdog (⚠️ unverified) | ✅ Required | ✅ Yes (labeled incidents) | ✅ Deep Learning | High (O(V·E·L), GPU) | Root cause classification on service graphs |
| 2 | SARIMA | Anomaly Detection | Detection | Datadog Watchdog (Agile/Robust) | ❌ No | ✅ Auto-fit | ⚠️ Statistical ML | Medium (O(n²)) | Seasonal time series forecasting |
| 3 | Personalized PageRank | Graph-based RCA | Graph | MicroRCA, RCAEval | ✅ Required (DCG) | ❌ No | ❌ No | Low (O(V+E) per iteration) | Fast suspect narrowing on dependency graph |
| 4 | SCM + Shapley Attribution | Causal Inference | Causal | DoWhy GCM | ✅ Required (DAG) | ✅ 2-4 weeks normal data | ❌ No | High (O(2ⁿ) exact, approx available) | Precise root cause with counterfactual explanation |
| 5 | Fault Tree Analysis | Graph-based RCA | Graph | Dynatrace Davis AI | ✅ Required (DCG/DAG) | ❌ Rule-based | ❌ No | Medium (O(V+E)) | Deterministic topology traversal |
| 6 | Multi-Signal Fusion | Graph-based RCA | Graph | Datadog Watchdog | ✅ Required | Optional (ML weights) | ⚠️ Uses ML components | Low (O(V)) | Combine temporal/graph/event/metric signals |
| 7 | Granger Causality | Causal Discovery | Causal | PyRCA, RCAEval | ⚠️ Discovers topology | ✅ Normal data | ❌ No | Medium (O(n²·p·T)) | Temporal causal graph from time series |
| 8 | PC Algorithm | Causal Discovery | Causal | PyRCA, RCAEval | ⚠️ Discovers topology | ✅ Normal data | ❌ No | High (O(Vᵈ)) | Constraint-based causal discovery |
| 9 | LiNGAM | Causal Discovery | Causal | PyRCA, RCAEval | ⚠️ Discovers topology | ✅ Normal data | ❌ No | Medium (O(V³·T)) | Non-Gaussian causal discovery, full DAG |
| 10 | BARO | Statistical RCA | Causal | RCAEval, BARO standalone | ❌ No (graph-free) | ❌ No | ❌ No | Medium (O(V²·n)) | Graph-free Bayesian ranking |
| 11 | Random Walk with Restart | Graph-based RCA | Graph | PyRCA, MicroCause | ✅ Required | ❌ No | ❌ No | Low (O(V²) per iteration) | Probability propagation on graph |
| 12 | Hypothesis Testing (HT) | Statistical RCA | Causal | PyRCA | Optional | ❌ No | ❌ No | Low (O(V·n)) | Statistical significance testing on causal graph |
| 13 | Bayesian Inference | Causal Inference | Causal | PyRCA | ✅ Required (BN) | ✅ CPDs | ❌ No | High (O(2^V) exact) | Probabilistic reasoning on Bayesian Network |
| 14 | Birch Clustering | Anomaly Detection | Detection | MicroRCA | ❌ No | ❌ Unsupervised | ⚠️ Unsupervised ML | Medium (O(n·d)) | Extract anomalous subgraph |
| 15 | Z-score | Anomaly Detection | Detection | MicroRCA, widespread | ❌ No | ❌ No | ❌ No | Low (O(n)) | Statistical deviation detection |
| 16 | EWMA | Anomaly Detection | Detection | Datadog Watchdog (Basic) | ❌ No | ❌ No | ❌ No | Low (O(n)) | Adaptive baseline, no seasonality |
| 17 | Percentile-based | Anomaly Detection | Detection | Datadog Watchdog (Basic) | ❌ No | ❌ No | ❌ No | Low (O(n log n)) | Historical percentile bounds |
| 18 | Holt-Winters | Anomaly Detection | Detection | Datadog Watchdog (⚠️ unverified) | ❌ No | ✅ Auto-fit | ❌ No | Low (O(n·s)) | Trend + seasonality forecasting |
| 19 | SLO Burn Rate | Anomaly Detection | Detection | Coroot | ❌ No | ❌ No | ❌ No | Low (O(1)) | Error budget monitoring |
| 20 | Threshold-based | Anomaly Detection | Detection | SkyWalking, Prometheus | ❌ No | ❌ No | ❌ No | Low (O(1)) | Static threshold alerting |
| 21 | RCD | Causal Discovery | Causal | RCAEval | ⚠️ Discovers topology | ✅ Yes | ❌ No | High (ensemble method) | Ensemble causal discovery |
| 22 | CIRCA | Causal Inference | Causal | RCAEval | ⚠️ Discovers + uses | ✅ Yes | ❌ No | High | Combined discovery + localization |
| 23 | GES | Causal Discovery | Causal | PyRCA, RCAEval | ⚠️ Discovers topology | ✅ Normal data | ❌ No | High (~O(n⁴) worst) | Score-based causal discovery |

**Legend:**
- **V** = Number of services/nodes
- **E** = Number of dependencies/edges
- **n** = Number of time series samples
- **T** = Number of time series samples (in causal discovery context)
- **d** = Max graph degree (PC) or dimensionality of features
- **p** = Number of time lags
- **L** = Number of GNN layers
- **s** = Seasonal period (Holt-Winters)

---

## Candidate-Algorithm Usage Matrix

| Algorithm | Category | Watchdog | Davis AI | DoWhy GCM | MicroRCA | RCAEval | PyRCA | Coroot | SkyWalking |
|-----------|----------|----------|----------|-----------|----------|---------|-------|--------|------------|
| 1. Graph Neural Networks | ML/DL | ⚠️ | — | — | — | — | — | — | — |
| 2. SARIMA | Anomaly Detection | ✅ | — | — | — | — | — | — | — |
| 3. Personalized PageRank | Graph-based RCA | — | — | — | ✅ | ✅ | — | — | — |
| 4. SCM + Shapley Attribution | Causal Inference | — | — | ✅ | — | — | — | — | — |
| 5. Fault Tree Analysis | Graph-based RCA | — | ✅ | — | — | — | — | — | — |
| 6. Multi-Signal Causality Scoring | Graph-based RCA | ✅ | — | — | — | — | — | — | — |
| 7. Granger Causality | Causal Discovery | — | — | — | — | ✅ | ✅ | — | — |
| 8. PC Algorithm | Causal Discovery | — | — | — | — | ✅ | ✅ | — | — |
| 9. LiNGAM | Causal Discovery | — | — | — | — | ✅ | ✅ | — | — |
| 10. BARO | Statistical RCA | — | — | — | — | ✅ | — | — | — |
| 11. Random Walk with Restart | Graph-based RCA | — | — | — | — | ✅ | ✅ | — | — |
| 12. Hypothesis Testing | Statistical RCA | — | — | — | — | — | ✅ | — | — |
| 13. Bayesian Inference | Causal Inference | — | — | — | — | — | ✅ | — | — |
| 14. Birch Clustering | Anomaly Detection | — | — | — | ✅ | — | — | — | — |
| 15. Z-score | Anomaly Detection | — | — | — | ✅ | — | — | — | — |
| 16. EWMA | Anomaly Detection | ✅ | — | — | — | — | — | — | — |
| 17. Percentile-based Detection | Anomaly Detection | ✅ | — | — | — | — | — | — | — |
| 18. Holt-Winters | Anomaly Detection | ⚠️ | — | — | — | — | — | — | — |
| 19. SLO Burn Rate | Anomaly Detection | — | — | — | — | — | — | ✅ | — |
| 20. Threshold-based Alarms | Anomaly Detection | — | — | — | — | — | — | — | ✅ |
| 21. RCD | Causal Discovery | — | — | — | — | ✅ | — | — | — |
| 22. CIRCA | Causal Inference | — | — | — | — | ✅ | — | — | — |
| 23. GES | Causal Discovery | — | — | — | — | ✅ | ✅ | — | — |

**Legend:** ✅ = Used, ⚠️ = Unverified/Claimed, — = Not used

---

## Key Libraries and References

| Library | Used By | Algorithms | URL |
|---------|---------|------------|-----|
| DoWhy (py-why) | DoWhy GCM | SCM, Shapley | [github.com/py-why/dowhy](https://github.com/py-why/dowhy) |
| causal-learn (py-why) | PyRCA, RCAEval | PC, GES, FCI, LiNGAM | [github.com/py-why/causal-learn](https://github.com/py-why/causal-learn) |
| lingam | PyRCA | DirectLiNGAM, VARLiNGAM | [github.com/cdt15/lingam](https://github.com/cdt15/lingam) |
| statsmodels | PyRCA | Granger Causality (VAR) | [statsmodels.org](https://www.statsmodels.org/) |
| pgmpy | PyRCA | Bayesian Inference | [github.com/pgmpy/pgmpy](https://github.com/pgmpy/pgmpy) |
| PyRCA (Salesforce) | — | All PyRCA algorithms | [github.com/salesforce/PyRCA](https://github.com/salesforce/PyRCA) |
| RCAEval | — | 15+ RCA algorithms | [github.com/phamquiluan/RCAEval](https://github.com/phamquiluan/RCAEval) |
| BARO | — | BARO standalone | [github.com/phamquiluan/baro](https://github.com/phamquiluan/baro) |
| MicroRCA | — | PPR + Birch + Z-score | [github.com/elastisys/MicroRCA](https://github.com/elastisys/MicroRCA) |

---

## Reference Model: Datadog Watchdog

Datadog Watchdog is the most complete commercial reference for the detection → scoping → RCA → impact pipeline. It is documented here as a reference for the Story + Graph layers of our design. The reconstructed Story similarity algorithm (with weights) lives in `rca-design.md` §Story Construction and is not repeated here.

**Pipeline:** Anomaly Detection → Story Construction → RCA Enrichment → Impact Analysis.

### Anomaly Detection Layer

Watchdog uses three ML algorithms for metric anomaly detection ([source](https://www.datadoghq.com/blog/introducing-anomaly-detection-datadog/), [source](https://www.datadoghq.com/blog/early-anomaly-detection-datadog-aiops/)):

| Algorithm | Method | Seasonality | Adaptation Speed | Best For |
|-----------|--------|-------------|------------------|----------|
| **Basic** | Rolling quantile computation | No | Fast | Metrics without seasonal patterns |
| **Agile** | Robust SARIMA (Seasonal ARIMA) | Yes | Fast | Seasonal metrics with possible level shifts |
| **Robust** | Seasonal-trend decomposition (STL) | Yes | Slow | Stable seasonal metrics with level baseline |

Bounds: each algorithm computes an expected value range (gray band). The `bounds` parameter (1-4) controls band width, where 2-3 captures most normal points. An anomaly fires when observed value exits the band.

Additional anomaly types Watchdog detects:
- **Log anomalies**: new text patterns, volume changes in existing patterns, error outliers ([source](https://www.datadoghq.com/about/latest-news/press-releases/datadog-expands-its-watchdog-ai-engine-with-root-cause-analysis-and-log-anomaly-detection/))
- **Faulty deployments**: automatic comparison of pre/post-deployment metrics per code version ([source](https://www.datadoghq.com/blog/watchdog-faulty-kubernetes-deployment/))
- **Infrastructure anomalies**: Kubernetes scheduling latency, pod failures, StatefulSet health ([source](https://www.datadoghq.com/blog/watchdog-enhanced-visibility/))

### Story Definition and Grouping Criteria

A Story is a container for a coherent incident ([source](https://www.datadoghq.com/blog/watchdog/), [source](https://www.datadoghq.com/blog/datadog-watchdog-automated-root-cause-analysis/)):

**Story = { Timeframe, Summary, Anomalies, Events, DependencyMap, RCA, Impact }**

| Field | Meaning |
|-------|---------|
| **Timeframe** | Incident time window `[t_start, t_end]` |
| **Summary** | Plain-language description: which resource, where, how long |
| **Anomalies** | Grouped anomaly events (metric/log/trace) |
| **Events** | Correlated change events (deploys, infra changes) |
| **DependencyMap** | Subgraph of service map showing affected topology |
| **RCA** | Root cause + critical failure (added by RCA enrichment) |
| **Impact** | Affected users/views (added by Impact Analysis) |

Watchdog groups anomalies into Stories based on ([source](https://www.datadoghq.com/blog/watchdog-enhanced-visibility/), [source](https://www.datadoghq.com/blog/watchdog/)):

1. **Temporal proximity** — anomalies within a similar time window
2. **Topological proximity** — anomalies affecting the same service or correlated services in the dependency map (derived from traces)
3. **Causal relationship** — anomaly in service A that propagates to downstream service B → same story

Datadog states: "Watchdog automatically groups related APM anomalies across services into unified stories" and replaces "multiple separate stories with a single rich one" to reduce noise. The grouping uses **ML algorithms trained on Datadog's past incidents**.

### Story Lifecycle

- **Active**: `t_end` keeps extending as new anomalies are attached (within sliding window, ~60 min)
- **Closed**: No new anomalies attached within activity window → Story finalizes
- **Enriched**: RCA and Impact Analysis results attached to the Story

### RCA Enrichment Structure

Each Story is enriched with three RCA components ([source](https://www.datadoghq.com/blog/datadog-watchdog-automated-root-cause-analysis/), [source](https://docs.datadoghq.com/watchdog/rca/)):

| Component | Definition | Example |
|-----------|-----------|---------|
| **Root Cause** | State change that initiated the causal chain | Faulty code deployment on DB service |
| **Critical Failure** | First observable sign of failure in the causal chain | DB latency spike (p95: 50ms → 800ms) |
| **Impact** | Downstream consequences visible to users | FE error rate increase, affected user count |

Root cause categories detected: code deployments (pre/post metric comparison per version), traffic anomalies (load spikes propagating), infrastructure failures (unreachable hosts, network issues), resource exhaustion (disk/memory/CPU).

RCA algorithm ([source](https://www.datadoghq.com/blog/datadog-watchdog-automated-root-cause-analysis/)):
1. **Topology mapping** — service dependency map derived from distributed traces
2. **Normal behavior model** — baseline of how components typically interact
3. **Anomaly-to-cause traversal** — traverses dependency map upstream to find the originating change/failure
4. **Evidence collection** — metrics, traces, logs, deployment events

Output includes a dependency map highlighting the root cause and showing propagation path.

### Watchdog Explains (Tag Decomposition)

Complementary to Story-level RCA, **Watchdog Explains** operates on individual metric anomalies ([source](https://www.datadoghq.com/blog/ai-powered-metrics-monitoring/)):

- Compares timeseries across tag groups against the aggregate metric
- Identifies which tag values (e.g., `region:us-east`, `host:db-01`) contribute most to the anomaly
- Uses seasonality-aware comparison (compares Monday 9am with previous Mondays at 9am)

This provides metric-level root cause decomposition within a Story.

### Impact Analysis

Watchdog Impact Analysis automatically links APM anomalies to end-user experience ([source](https://www.datadoghq.com/blog/watchdog-impact-analysis/)):

1. Detects APM anomaly (Story)
2. Cross-references with RUM (Real User Monitoring) data
3. Analyzes latency and error metrics from RUM SDKs
4. Identifies affected views (pages), affected user count, user details
5. Generates dependency map showing propagation from backend anomaly to frontend impact

### Metric Correlations

Separately from Stories, Watchdog provides **Metric Correlations** ([source](https://www.datadoghq.com/blog/metric-correlations/)):

- When an abnormal metric change is detected, searches for irregularities in other metrics over the same time period
- Scans across system metrics, dashboard graphs, integration metrics, APM data, custom metrics
- Surfaces candidate causes by finding correlated metric changes

This can feed Story enrichment by providing additional evidence of correlated system-wide changes.

### What is Confirmed vs Reconstructed

**Confirmed from official sources:**
- Anomaly detection uses SARIMA/STL-based algorithms
- Stories group temporal and topologically related anomalies
- RCA identifies root cause, critical failure, and impact as three components
- Service dependency map (from traces) is central to both grouping and RCA
- ML trained on historical incidents is used for grouping
- Faulty deployment detection uses pre/post metric comparison per code version

**NOT published (reconstructed in `rca-design.md`):**
- Exact similarity function and weights for anomaly grouping
- Whether connected components or hierarchical clustering is used
- Exact temporal windows for event attachment
- Mathematical formulation of the traversal/causal algorithm
- How Graph RCA and Causal RCA interact within a Story

### Implications for Our RCA System

1. Story construction is a **clustering problem** over anomaly events in a multi-dimensional space (time, topology, tags, metric type)
2. The RCA within a Story is **topology-aware traversal** — follows the service map upstream from symptoms to root cause
3. The three-component RCA output (root cause → critical failure → impact) provides a clear narrative structure
4. Event correlation (deploys, infra changes) provides **the strongest causal signal** and should be prioritized
