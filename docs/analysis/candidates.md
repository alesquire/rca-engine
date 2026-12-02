<!-- TOC -->
* [RCA/APM/Observability System Candidates](#rcaapmobservability-system-candidates)
  * [Commercial RCA Systems](#commercial-rca-systems)
    * [Datadog Watchdog](#datadog-watchdog)
    * [Dynatrace Davis AI](#dynatrace-davis-ai)
    * [New Relic Applied Intelligence](#new-relic-applied-intelligence)
  * [Open-Source Complete Systems](#open-source-complete-systems)
    * [Apache SkyWalking](#apache-skywalking)
    * [Coroot](#coroot)
    * [Prometheus + Grafana Ecosystem](#prometheus--grafana-ecosystem)
  * [Open-Source RCA Libraries/Frameworks](#open-source-rca-librariesframeworks)
    * [PyRCA](#pyrca)
    * [RCAEval](#rcaeval)
    * [DoWhy (GCM Module)](#dowhy-gcm-module)
    * [MicroRCA](#microrca)
    * [BARO](#baro)
    * [MicroHECL](#microhecl)
    * [RUN (Neural Granger Causal Discovery)](#run-neural-granger-causal-discovery)
    * [TraceRCA](#tracerca)
    * [CausalRCA](#causalrca)
    * [Jaeger + OpenTelemetry](#jaeger--opentelemetry)
  * [Hybrid/Emerging Systems](#hybridemerging-systems)
    * [Chaos Mesh](#chaos-mesh)
    * [OpenTelemetry Demo (Astronomy Shop)](#opentelemetry-demo-astronomy-shop)
  * [Evaluation Table](#evaluation-table)
  * [Supporting Tools (non-RCA)](#supporting-tools-non-rca)
  * [Recommendation for PoC](#recommendation-for-poc)
    * [Tier 1 Candidates (Core RCA Algorithms):](#tier-1-candidates-core-rca-algorithms)
    * [Tier 2 Candidates (Supporting Infrastructure):](#tier-2-candidates-supporting-infrastructure)
    * [Reference Architectures:](#reference-architectures)
    * [Not Recommended for PoC:](#not-recommended-for-poc)
  * [Next Steps](#next-steps)
<!-- TOC -->

# RCA/APM/Observability System Candidates

This document evaluates candidate systems that could serve as reference architectures or implementation foundations for our RCA PoC.

---

## Commercial RCA Systems

### Datadog Watchdog

**Type:** Commercial APM with ML-driven RCA
**Documentation:** https://docs.datadoghq.com/watchdog/
**Status:** Production, actively developed

Watchdog provides automated anomaly detection and root cause analysis using multi-algorithm approach (SARIMA baseline learning, GNN-based causality, temporal/spatial correlation). Key features:
- 6-phase pipeline: data collection → baseline learning → anomaly detection → correlation → RCA → continuous learning
- Zero-configuration ML anomaly detection (3 algorithms: Basic percentile, Robust SARIMA, Agile Holt-Winters)
- Graph Neural Network for root cause classification (GCN + GAT layers)
- Multi-signal causality scoring (50% temporal, 30% graph, 15% deployment events, 5% ML)
- Continuous learning from feedback (weekly retraining on ~1000 incidents)

**Functional Requirements Compliance:**
- ✅ Causality (graph): GNN operates on service dependency graph, backward graph traversal for upstream causes
- ✅ Temporal dependency: Primary signal (50% weight), earliest anomaly scores highest with exponential decay
- ✅ Statistics: SARIMA baseline learning (14 days history), statistical deviation detection
- ✅ Metric anomalies: Detects latency, error rate, throughput anomalies
- ✅ Event correlation: Deployment/config change events integrated (15% weight), deployment within 10min → score 1.0

**LLM/ML Usage:** ✅ Yes - GNN (Graph Neural Networks) for root cause classification, SARIMA (statistical ML) for baseline learning, continuous learning from feedback

**Assessment:** Well-documented architecture via research materials. SARIMA + GNN approach requires substantial infrastructure. 91-94% accuracy in production. Suitable as reference architecture but not directly reusable (proprietary).

**Reference:** APM Research/external-documents/watchdog-automatic-rca-architecture/watchdog-rca-complete.md

---

### Dynatrace Davis AI

**Type:** Commercial APM with topology-aware AI
**Documentation:** https://docs.dynatrace.com/docs/platform-modules/automations/davis-ai
**Status:** Production, actively developed

Davis AI performs root cause analysis using fault tree analysis on Smartscape topology. Key features:
- Automatic entity discovery via OneAgent (applications, services, processes, hosts, infrastructure)
- Real-time topology updates (<1 minute via PurePath technology)
- Topology-aware fault tree construction
- Problem consolidation (5 anomaly events → 1 root cause)
- Predictive analytics for resource exhaustion
- 95% out-of-box effectiveness

**Functional Requirements Compliance:**
- ✅ Causality (graph): Fault tree explicitly uses Smartscape topology for causal reasoning
- ✅ Temporal dependency: Problem timeline tracks event sequence, identifies first failure
- ⚠️ Statistics: Baseline learning for anomaly detection but fault tree is topology-driven
- ✅ Metric anomalies: All entity metrics monitored, fault tree links anomalies across dependencies
- ✅ Event correlation: Deployments, config changes integrated into fault tree as potential root causes

**LLM/ML Usage:** ✅ Yes - ML-based baseline learning, predictive analytics for resource exhaustion, AI-powered anomaly detection

**Assessment:** Proprietary agent-based architecture. Relies on bytecode instrumentation for guaranteed correlation accuracy. Suitable as reference for topology-aware RCA approach but not open-source.

**Reference:** APM Research/APM survey results/APM General - markdown and pictures/APM-Technical-Survey.md (Section 1.1, Section 4.1)

---

### New Relic Applied Intelligence

**Type:** Commercial APM with AI/ML anomaly detection
**Documentation:** https://docs.newrelic.com/docs/alerts-applied-intelligence/
**Status:** Production, actively developed

Applied Intelligence provides anomaly detection, incident correlation, and RCA suggestions. Key features:
- Baseline learning from historical metrics
- Topology correlation via service maps
- Incident correlation across multiple signals
- Root cause suggestions based on recent deployments and anomaly timing
- Teams framework for ownership-aware alerting

**Functional Requirements Compliance:**
- ⚠️ Causality (graph): Tag-based correlation, weaker than explicit graph traversal
- ⚠️ Temporal dependency: Considers anomaly timing but less sophisticated than Watchdog temporal signal
- ⚠️ Statistics: Baseline learning from historical metrics
- ✅ Metric anomalies: Standard APM metric anomaly detection
- ⚠️ Event correlation: Recent deployment correlation but less systematic than Watchdog

**LLM/ML Usage:** ✅ Yes - ML-based baseline learning, Applied Intelligence uses AI/ML for anomaly detection and incident correlation

**Assessment:** Moderate out-of-box effectiveness (~60-70%), requires tuning. Topology model uses tag-based correlation. Less documented architecture compared to Watchdog/Davis.

**Reference:** APM Research/APM survey results/APM General - markdown and pictures/APM-Technical-Survey.md (Section 1.3)

---

## Open-Source Complete Systems

### Apache SkyWalking

**Type:** Open-source APM with topology analysis
**GitHub:** https://github.com/apache/skywalking | **~24,000 stars**
**Status:** Active, Apache project

SkyWalking provides distributed tracing, metrics, and topology analysis. Key features:
- Rich entity model: Service → Instance → Endpoint → Process
- STAM (Streaming Topology Analysis Method) for automatic topology discovery
- Service hierarchy across layers (Java agent, K8s, Istio mesh)
- Storage backends: BanyanDB (native), Elasticsearch, MySQL, PostgreSQL
- GraphQL topology API (getGlobalTopology, getServiceTopology, getEndpointDependencies)
- Alarm system with correlation (basic, not ML-driven)

**Functional Requirements Compliance:**
- ⚠️ Causality (graph): Service topology available via STAM but no sophisticated graph-based RCA
- ⚠️ Temporal dependency: Alarm timestamps available but not used for temporal causality
- ⚠️ Statistics: Basic statistical baselines for thresholds, no advanced learning
- ✅ Metric anomalies: Threshold-based anomaly detection
- ⚠️ Event correlation: Events API supports custom events but limited correlation

**LLM/ML Usage:** ❌ No - Threshold-based alarms only, no ML/AI components in RCA

**Assessment:** Production-grade APM platform with strong topology modeling. No sophisticated RCA algorithms (alarms are threshold-based). Could serve as telemetry collection + topology discovery foundation, but RCA algorithms would need to be added.

**Reference:** APM Research/external-documents/first-blueprint.md (Section 3.2)

---

### Coroot

**Type:** Open-source eBPF-based observability platform
**GitHub:** https://github.com/coroot/coroot | **~5,000 stars**
**Status:** Active development

Coroot uses eBPF for kernel-level telemetry collection and dynamic topology discovery. Key features:
- eBPF hooks for TCP connection tracking (sys_connect, inet_sock_set_state)
- Dynamic topology computed from metrics (no static graph storage)
- Storage: Prometheus (metrics), ClickHouse (logs/traces), SQLite/PostgreSQL (config)
- SLO burn rate monitoring (rule-based, not ML)
- Predefined inspections (CPU throttling, OOM kills, memory leaks, network issues)
- AI-powered RCA requires LLM integration (enterprise tier, not open-source)

**Functional Requirements Compliance:**
- ⚠️ Causality (graph): Dynamic topology discovery but RCA is rule-based (SLO burn rate), not graph-based causality
- ⚠️ Temporal dependency: Limited temporal analysis in predefined inspections
- ⚠️ Statistics: Basic SLO monitoring, no advanced statistical learning
- ✅ Metric anomalies: Predefined inspections detect some anomaly patterns
- ⚠️ Event correlation: Detects some events (OOM kills, restarts) but no general event correlation

**LLM/ML Usage:** ⚠️ Partial - LLM-powered RCA in enterprise tier (not open-source), OSS version is rule-based only. See [doc](https://docs.coroot.com/ai/overview) RCA is done in two steps:
* define initial candidate events/anomalies via internal algorithms and ML. Doesn't involve LLM
* analyze candidates via LLM. Is done by external LLM provider (Anthropic, OpenAI etc- you specify your API key)

**Assessment:** Innovative eBPF-based approach for topology discovery. Rule-based anomaly detection (no ML in OSS version). Strong observability foundation but lacks open-source RCA algorithms.

**Reference:** APM Research/external-documents/first-blueprint.md (Section 3.1, Section 5.1)

---

### Prometheus + Grafana Ecosystem

**Type:** Open-source metrics collection and visualization
**GitHub:** https://github.com/prometheus/prometheus (~55k stars), https://github.com/grafana/grafana (~65k stars)
**Status:** Active, CNCF graduated projects

Standard metrics collection and alerting stack. Key features:
- Time-series metrics storage with PromQL query language
- Static or dynamic service discovery (Kubernetes, Consul, etc.)
- Rule-based alerting (no ML anomaly detection)
- Grafana for visualization and dashboards
- Alertmanager for alert routing and silencing
- No built-in topology discovery or RCA

**Functional Requirements Compliance:**
- ❌ Causality (graph): No RCA capabilities, rule-based alerts only
- ❌ Temporal dependency: No temporal causality analysis
- ❌ Statistics: No historical learning beyond recording rules
- ⚠️ Metric anomalies: Threshold-based only, no statistical detection
- ⚠️ Event correlation: Events can be stored as metrics but no RCA correlation

**LLM/ML Usage:** ❌ No - Rule-based alerting only, no ML/AI components

**Assessment:** Industry-standard metrics infrastructure but not an RCA system. Could serve as telemetry storage layer. Requires custom RCA algorithms on top.

---

## Open-Source RCA Libraries/Frameworks

### PyRCA

**Type:** Research-grade RCA library
**GitHub:** https://github.com/salesforce/PyRCA | **~530 stars**
**Status:** Stale (development stopped mid-2023)

PyRCA bundles causal graph construction and root cause localization. Key features:
- Causal graph construction: PC, GES, FGES, LiNGAM, Granger
- Root cause localization: Bayesian Inference, Random Walk, Hypothesis Testing, ε-Diagnosis, RCD
- Unified API with pandas DataFrame input
- GUI dashboard (`python -m pyrca.tools`)
- Domain knowledge injection via YAML

**Functional Requirements Compliance:**
- ✅ Causality (graph): Supports causal graph construction and graph-based localization (Random Walk, RCD)
- ✅ Temporal dependency: Granger causality tests temporal relationships (past X predicts future Y)
- ✅ Statistics: Hypothesis Testing, Bayesian Inference use statistical methods on historical data
- ✅ Metric anomalies: Pandas DataFrame input designed for metric time series
- ⚠️ Event correlation: Primarily metric-focused, event integration requires preprocessing

**LLM/ML Usage:** ❌ No - Traditional statistical methods (Bayesian, hypothesis testing, causal discovery), no deep learning or LLM

**Assessment:** Research prototype, not production-grade. Development stopped in 2023, 19 open issues unaddressed. Only library bundling graph construction + localization in single package. Good reference for algorithm integration patterns.

**Reference:** APM Research/external-documents/first-blueprint.md (Section 1.1)

---

### RCAEval

**Type:** RCA algorithm benchmark framework
**GitHub:** https://github.com/phamquiluan/RCAEval | **FSE'24 Best Artifact Award**
**Status:** Active

RCAEval provides unified framework for RCA algorithm comparison. Key features:
- 15+ runnable RCA method implementations (pc_pagerank, granger_pagerank, lingam_pagerank, baro, rcd, circa)
- 735 labeled failure cases for benchmarking
- Standardized evaluation metrics (Top-1/Top-3 accuracy, NDCG@5, F1)
- Single `pip install RCAEval` installation

**Functional Requirements Compliance:**
- ✅ Causality (graph): Supports graph-based methods (pc_pagerank, granger_pagerank, lingam_pagerank)
- ✅ Temporal dependency: Granger methods capture temporal causality, PageRank uses anomaly timestamps
- ✅ Statistics: Multiple statistical methods (BARO, RCD, CIRCA), all operate on historical metrics
- ✅ Metric anomalies: Framework designed for metric time series input
- ⚠️ Event correlation: Metric-focused, event integration requires preprocessing

**LLM/ML Usage:** ❌ No - Statistical methods and graph algorithms, no deep learning or LLM (some methods use traditional ML like causal discovery)

**Assessment:** Excellent for algorithm comparison and benchmarking. Not a complete RCA system (no telemetry collection, topology discovery, anomaly detection). Best used as algorithm library + benchmark dataset.

**Reference:** APM Research/external-documents/first-blueprint.md (Section 1.1, Section 1.7)

---

### DoWhy (GCM Module)

**Type:** Causal inference library with RCA capabilities
**GitHub:** https://github.com/py-why/dowhy | **~7,200 stars**
**Status:** Active, Microsoft + Amazon backing

DoWhy's Graphical Causal Model module supports root cause analysis. Key features:
- Dedicated microservice RCA notebook (gcm_rca_microservice_architecture.ipynb)
- Structural Causal Model with Shapley attribution for anomalies
- NetworkX DiGraph input for service dependencies
- Automatic causal mechanism assignment
- Anomaly attribution and distribution change detection

**Functional Requirements Compliance:**
- ⚠️ Causality (graph): SCM operates on NetworkX DiGraph with Shapley attribution, but **DAG-only — no cyclic graph (DCG) support** ([paper](https://arxiv.org/html/2206.06821v2))
- ❌ Temporal dependency: No temporal RCA — i.i.d. snapshots only, no time-series causality. Maintainer confirms: "raw time-series data would violate the i.i.d. assumption" ([GitHub #174](https://github.com/py-why/dowhy/issues/174)). For temporal causal inference, PyWhy ecosystem points to [Tigramite](https://github.com/jakobrunge/tigramite)
- ✅ Statistics: Fits causal mechanisms (ANM, post-nonlinear models) from observational data via `gcm.fit()`. Auto-selects best model per node
- ✅ Metric anomalies: Three methods — `anomaly_scores()` for detection, `attribute_anomalies()` for per-sample Shapley attribution, `distribution_change()` for aggregate shift attribution ([API docs](https://www.pywhy.org/dowhy/v0.12/dowhy.gcm.html))
- ⚠️ Event correlation: Events must be pre-encoded as binary/categorical columns in DataFrame. No native event stream processing ([online shop example](https://github.com/py-why/dowhy/blob/main/docs/source/example_notebooks/gcm_online_shop.ipynb) shows binary "Shopping Event?" variable)

**LLM/ML Usage:** ❌ No — Causal inference using statistical methods (Shapley values, SCM with scikit-learn regressors), no deep learning or LLM

**Assessment:** Production-quality library (Microsoft + Amazon backing) with anomaly detection AND attribution. **Key limitations: DAG-only (no DCG) and no temporal RCA (batch i.i.d. only, no streaming).** Service dependencies with mutual effects (A↔B) cannot be modeled directly. Input is tabular Pandas DataFrame, not time-series. Still valuable for Shapley attribution on acyclic subgraphs, but cannot be the sole RCA engine given DCG and temporal requirements.

**Reference:** APM Research/external-documents/first-blueprint.md (Section 1.2)

---

### MicroRCA

**Type:** Research implementation of Personalized PageRank RCA
**GitHub:** https://github.com/elastisys/MicroRCA | **~70 stars**
**Status:** Stale (research code)

MicroRCA implements Personalized PageRank on anomalous service graphs. Key features:
- Weighted dependency graph with anomaly correlation edges
- Anomaly detection via Birch clustering or Z-score
- Personalized PageRank biased toward anomalous nodes
- ~100 lines of Python using NetworkX
- 89% precision on Sock-Shop benchmark

**Functional Requirements Compliance:**
- ✅ Causality (graph): Personalized PageRank explicitly propagates through dependency graph
- ✅ Temporal dependency: Anomaly timestamps weight graph edges (earlier anomalies have higher influence)
- ✅ Statistics: Correlation-based edge weighting uses historical metric relationships (Pearson correlation)
- ✅ Metric anomalies: Z-score or Birch clustering identifies metric anomalies per service
- ❌ Event correlation: Focus on metric anomalies, no explicit event handling

**LLM/ML Usage:** ⚠️ Partial - Birch clustering (unsupervised ML) for anomaly detection, but PageRank is graph algorithm (not ML)

**Assessment:** Research code, not maintained. Algorithm is simple and effective. Implementation serves as good reference for PPR-based RCA.

**Reference:** APM Research/external-documents/first-blueprint.md (Section 1.7, Section 4.1)

---

### BARO

**Type:** Statistical RCA method (no causal graph needed)
**GitHub:** https://github.com/phamquiluan/baro | **FSE'24 award**
**Status:** Active

BARO performs root cause ranking directly from multivariate time series without requiring a causal graph. Key features:
- Statistical hypothesis testing on multivariate time series
- No dependency graph required
- Comparable accuracy to graph-based methods (per ASE 2024 benchmark)
- Simple implementation

**Functional Requirements Compliance:**
- ❌ Causality (graph): Explicitly graph-free method - ranks root causes without topology
- ✅ Temporal dependency: Statistical hypothesis testing on time series captures temporal patterns
- ✅ Statistics: Core capability - statistical ranking from multivariate time series historical patterns
- ✅ Metric anomalies: Ranks entities by statistical analysis of metric time series deviations
- ⚠️ Event correlation: Designed for continuous metrics, discrete events need encoding as binary time series

**LLM/ML Usage:** ❌ No - Statistical hypothesis testing on time series, no deep learning or LLM

**Assessment:** Active research project with award recognition. Novel approach not requiring topology. Good candidate for comparison against graph-based methods.

**Reference:** APM Research/external-documents/first-blueprint.md (Section 1.7, Section 4.6)

---

### MicroHECL

**Type:** Research RCA system (Alibaba)
**Paper:** https://netman.aiops.org/~peidan/ANM2023/11.CausalInference/ICSE-2021-MicroHECL.pdf
**Status:** Research (ICSE 2021), tested in Alibaba production

RCA approach for large-scale microservice systems using call graph traversal and correlation analysis. Key features:
- Builds service call graph dynamically from traces (last 30 min window)
- Traverses graph along anomalous call edges from symptom service to find propagation chains
- Ranks candidates using correlation analysis between symptom and upstream/downstream services
- Detects anomaly types: performance, reliability, or traffic anomaly per service
- Pruning strategies to avoid infinite traversal in cyclic graphs

**Functional Requirements Compliance:**
- ✅ Causality (graph): Call graph traversal from symptom to root cause along anomalous edges
- ✅ Temporal dependency: Time-windowed analysis (30 min), traversal follows temporal ordering
- ✅ Statistics: Correlation analysis between service metrics for ranking
- ✅ Metric anomalies: Detects performance/reliability/traffic anomalies per service
- ⚠️ Event correlation: Trace-focused, no explicit event handling

**LLM/ML Usage:** ❌ No — Statistical correlation and graph traversal, no ML/DL

**Assessment:** Closest open-source equivalent to Davis AI approach. Explicitly handles cyclic dependencies. Tested at Alibaba scale (hundreds of services). No maintained GitHub repository found — algorithm would need reimplementation.

---

### RUN (Neural Granger Causal Discovery)

**Type:** Open-source research paper with published code [see](https://arxiv.org/abs/2402.01140)
**Citation:** Lin et al., arXiv:2402.01140, AAAI 2024
**Repository:** https://github.com/zmlin1998/RUN (referenced in paper)
**Status:** Active research, accepted to AAAI 2024 main track

RUN proposes a hybrid approach combining neural Granger causal discovery with Personalized PageRank for efficient top-k root cause ranking. Key innovations:

**Algorithm:**
- **Neural Granger Causal Discovery:** Learns time-lagged causal relationships from time-series metrics using a forecasting-based neural model with contrastive learning
- **Contrastive Learning:** Enhances encoder with contextual time-series information to improve causal inference robustness
- **Personalized PageRank (PPR):** Applies PPR with a personalization vector biased toward symptom nodes to efficiently recommend top-k root causes
- **Time-Lagged Reasoning:** Explicitly captures temporal causality (e.g., CPU spike at t0 → latency spike at t1), addressing limitations of synchronous causal methods

**Functional Requirements Compliance:**
- ✅ Causality: Full (neural Granger discovers causal edges, PPR ranks on discovered graph)
- ✅ Temporal dependency: **Excellent** (time-lagged causality is core feature, addresses PC-algorithm limitation)
- ✅ Statistics: Neural model with statistical learning
- ✅ Metric anomalies: Any time-series metric
- ⚠️ Event correlation: Not explicitly handled, but infrastructure events could be modeled as metrics

**LLM/ML Usage:** ✅ Yes (Neural forecasting model with contrastive learning encoder)

**Key Strengths:**
- Addresses critical limitation of static causal methods: temporal order of anomalies
- Example from paper: CPU spike causes latency spike *one moment later*, but PC-algorithm fails because it assumes simultaneous correlation
- Combines causal discovery (stronger than static graphs) with efficient ranking (PPR)
- Validated on sock-shop microservices benchmark and real-world datasets
- Outperforms state-of-the-art methods (MicroRCA, MicroHECL, baselines) in Top-K accuracy

**Key Limitations:**
- Requires historical time-series data to train neural Granger model
- Training cost may be prohibitive for very high-dimensional metrics (thousands of services)
- Contrastive learning setup requires careful tuning of loss functions
- Code publicly available but research-quality (may need refactoring for production)

**Assessment:** **Excellent for PoC as hybrid reference.** Combines strengths of graph-based RCA (PPR efficiency) with neural causal discovery (temporal robustness). Addresses known limitation of PC/GES algorithms. Recommended for evaluation alongside DoWhy GCM (handles temporal better) and RCAEval baselines.



---

### TraceRCA

**Type:** Research RCA system (trace-based)
**Paper:** https://netman.aiops.org/wp-content/uploads/2021/05/1570705191.pdf
**Status:** Research

Trace-based RCA system designed for production environments with cyclic dependencies. Key features:
- Unsupervised multi-metric anomaly detection with adaptive feature selection
- Invocation anomaly detection and trace anomaly inference
- Root-cause localization by analyzing anomalous invocation patterns
- Explicitly handles cyclic service graphs (unlike MicroScope which fails on cycles)
- Evaluated on 222 faults in 10 fault categories across 2 benchmarks

**Functional Requirements Compliance:**
- ✅ Causality (graph): Traces capture invocation chains, anomalous patterns reveal causal paths
- ✅ Temporal dependency: Trace-based temporal ordering of invocations
- ✅ Statistics: Multi-metric statistical anomaly detection with adaptive feature selection
- ✅ Metric anomalies: Multi-dimensional service metric anomaly detection
- ⚠️ Event correlation: Trace-focused, no explicit event handling

**LLM/ML Usage:** ❌ No — Unsupervised statistical methods

**Assessment:** Strong cycle handling, trace-based approach. Research code only — no maintained GitHub repository found. Trace-heavy approach may not align with our metrics-first Tier 1 algorithms.

---

### CausalRCA

**Type:** Research RCA framework (causal inference)
**GitHub:** https://github.com/AXinx/CausalRCA_code
**Paper:** https://pure.uva.nl/ws/files/166189852/CausalRCA.pdf
**Status:** Research

Causal-inference-based RCA providing fine-grained localization (identifies both faulty service AND specific resource — CPU, memory, network). Key features:
- Gradient-based causal structure learning to capture anomaly propagation paths
- Builds causal graph from metrics (can incorporate known topology as constraints)
- Root cause inference at service + metric level (e.g., "memory leak in Service X")
- Fine-grained output vs. service-level-only tools

**Functional Requirements Compliance:**
- ✅ Causality (graph): Causal structure learning builds propagation graph, topology as constraints
- ⚠️ Temporal dependency: Partial — causal graph captures dependencies but not explicit temporal ordering
- ✅ Statistics: Gradient-based causal structure learning from metric distributions
- ✅ Metric anomalies: Fine-grained metric-level localization (CPU, memory, network)
- ⚠️ Event correlation: Metric-focused, no explicit event handling

**LLM/ML Usage:** ⚠️ Partial — Gradient-based causal structure learning (neural network component)

**Assessment:** Unique fine-grained localization (service + resource). GitHub code available. Partial cycle handling. Similar to DoWhy in causal approach but adds gradient-based structure learning.

---

### Jaeger + OpenTelemetry

**Type:** Distributed tracing infrastructure
**GitHub:** https://github.com/jaegertracing/jaeger (~20k stars), https://github.com/open-telemetry/opentelemetry-collector (~4.5k stars)
**Status:** Active, CNCF projects

Standard distributed tracing stack with OpenTelemetry instrumentation. Key features:
- OTLP protocol for traces, metrics, logs
- OTel semantic conventions (service.name, peer.service, db.system, etc.)
- Servicegraph connector for automatic topology discovery from traces
- Jaeger for trace storage and visualization
- No anomaly detection or RCA capabilities

**Functional Requirements Compliance:**
- ⚠️ Causality (graph): Servicegraph connector discovers topology but no RCA algorithms
- ⚠️ Temporal dependency: Trace timestamps capture request flow but no causality analysis
- ❌ Statistics: No historical learning or statistical analysis
- ❌ Metric anomalies: No anomaly detection capabilities
- ⚠️ Event correlation: Can capture events via OTLP but no correlation logic

**LLM/ML Usage:** ❌ No - Infrastructure for telemetry collection only, no RCA or ML components

**Assessment:** Industry-standard telemetry infrastructure. Provides telemetry collection and topology discovery but no RCA. Good foundation layer.

---

## Hybrid/Emerging Systems

### Chaos Mesh

**Type:** Chaos engineering platform with observability
**GitHub:** https://github.com/chaos-mesh/chaos-mesh | **~6,700 stars**
**Status:** Active, CNCF project

Chaos Mesh injects faults into Kubernetes clusters for resilience testing. Key features:
- Fault injection: pod failures, network delays, stress tests, etc.
- Integration with Prometheus for metrics collection
- Fault scenario orchestration
- No RCA algorithms (used for testing, not diagnosis)

**Functional Requirements Compliance:**
- ❌ Causality (graph): No RCA capabilities
- ❌ Temporal dependency: No RCA capabilities
- ❌ Statistics: No RCA capabilities
- ❌ Metric anomalies: Generates faults but does not detect or analyze them
- ❌ Event correlation: No RCA capabilities

**LLM/ML Usage:** ❌ No - Fault injection tool only, no RCA or ML components

**Assessment:** Excellent for generating realistic fault scenarios and testing RCA systems. Not an RCA system itself but valuable for PoC validation.

---

### OpenTelemetry Demo (Astronomy Shop)

**Type:** Reference microservice application with full observability
**GitHub:** https://github.com/open-telemetry/opentelemetry-demo | **~2,000 stars**
**Status:** Active, CNCF project

Astronomy Shop is a complete e-commerce microservice application with OTLP instrumentation. Key features:
- 11+ services with realistic interactions
- Full OTel instrumentation (traces, metrics, logs with correlation)
- Feature flags for controlled fault injection
- Load generator for realistic traffic
- Pre-configured with Jaeger, Prometheus, Grafana

**Functional Requirements Compliance:**
- ⚠️ Causality (graph): OTel semantic conventions enable topology discovery but no RCA
- ⚠️ Temporal dependency: Trace correlation shows request flow but no causality analysis
- ❌ Statistics: No RCA capabilities
- ❌ Metric anomalies: Generates telemetry but does not analyze
- ⚠️ Event correlation: Feature flags generate events but no correlation logic

**LLM/ML Usage:** ❌ No - Reference application for telemetry generation only, no RCA or ML components

**Assessment:** Production-quality reference application. Provides realistic telemetry but no RCA system. Excellent for generating test data for RCA PoC.

---

## Evaluation Table

| Candidate              | Type           | Stars | Support        | LLM/ML                | RCA Algorithms                       | Topology Discovery    | Anomaly Detection       | Telemetry                  | Causality           | Temporal         | Statistics      | Metric Anomalies | Events      | Production   | OSS      | PoC Suitability       | Fit (Arch) | Fit (Code) | Code Reason                     | Gap (missing ❌ requirements) |
|------------------------|----------------|-------|----------------|-----------------------|--------------------------------------|-----------------------|-------------------------|----------------------------|---------------------|------------------|-----------------|------------------|-------------|--------------|----------|-----------------------|------------|------------|---------------------------------|------------------------------|
| **Datadog Watchdog**   | Commercial APM | N/A   | ✅ Active       | ✅ Yes (GNN, SARIMA)   | GNN, Multi-signal fusion             | Automatic (APM agent) | SARIMA, Percentile, H-W | APM/RUM/Logs agents        | ✅ Full (GNN)        | ✅ Full (50%)     | ✅ Full (SARIMA) | ✅ Yes            | ✅ Yes (15%) | ✅ Yes        | ❌ No     | Reference only        | 95%        | 0%         | Proprietary, no source          | —                            |
| **Dynatrace Davis AI** | Commercial APM | N/A   | ✅ Active       | ✅ Yes (ML baseline)   | Fault tree, Topology-aware           | Automatic (OneAgent)  | Baseline + ML           | OneAgent                   | ✅ Full (fault tree) | ✅ Full           | ⚠️ Partial      | ✅ Yes            | ✅ Yes       | ✅ Yes        | ❌ No     | Reference only        | 85%        | 0%         | Proprietary, no source          | —                            |
| **New Relic AI**       | Commercial APM | N/A   | ✅ Active       | ✅ Yes (AI/ML)         | Correlation-based                    | Tag-based             | Baseline learning       | APM agents                 | ⚠️ Partial (tags)   | ⚠️ Partial       | ⚠️ Partial      | ✅ Yes            | ⚠️ Partial  | ✅ Yes        | ❌ No     | Reference only        | 55%        | 0%         | Proprietary, no source          | DCG                          |
| **SkyWalking**         | OSS APM        | ~24k  | ✅ Active       | ❌ No                  | Threshold-based alarms               | STAM (from traces)    | Threshold-based         | Java/Go/Python agents      | ⚠️ Partial          | ⚠️ Partial       | ⚠️ Partial      | ✅ Yes            | ⚠️ Partial  | ✅ Yes        | ✅ Yes    | Topology foundation   | 60%        | 60%        | Production Java, Apache active  | — (all ⚠️, no ❌)             |
| **Coroot**             | OSS APM        | ~5k   | ✅ Active       | ⚠️ LLM (enterprise)   | Rule-based (LLM enterprise)          | eBPF dynamic          | SLO burn rate           | eBPF agents                | ⚠️ Partial          | ⚠️ Partial       | ⚠️ Partial      | ✅ Yes            | ⚠️ Limited  | ⚠️ Growing   | ✅ Yes    | Topology foundation   | 55%        | 55%        | Production Go, active dev       | — (all ⚠️, no ❌)             |
| **PyRCA**              | OSS Library    | ~530  | ❌ Stale (2023) | ❌ No                  | PC/GES/LiNGAM + HT/RCD               | None (input required) | None                    | None                       | ✅ Full              | ✅ Full (Granger) | ✅ Full          | ✅ Yes            | ⚠️ Partial  | ❌ No         | ✅ Yes    | Algorithm reference   | 70%        | 55%        | Stale 2023, 19 open issues      | —                            |
| **RCAEval**            | OSS Framework  | N/A   | ✅ Active       | ❌ No                  | 15+ methods (PPR, BARO, etc.)        | None (input required) | None                    | None                       | ✅ Full (PPR)        | ✅ Full           | ✅ Full          | ✅ Yes            | ⚠️ Partial  | ⚠️ Research  | ✅ Yes    | **Algorithm library** | 70%        | 65%        | Active, pip, FSE'24 award       | —                            |
| **DoWhy GCM**          | OSS Library    | ~7.2k | ✅ Active       | ❌ No                  | Shapley attribution + anomaly scores | None (input required) | anomaly_scores()        | Tabular DataFrame (i.i.d.) | ⚠️ DAG-only         | ❌ No temporal    | ✅ Full          | ✅ Yes            | ⚠️ Partial  | ✅ Yes        | ✅ Yes    | RCA core (DAG limit)  | 40%        | 40%        | Active, MS+Amazon, production   | Temporal, DCG, Realtime      |
| **MicroRCA**           | OSS Research   | ~70   | ❌ Stale        | ⚠️ Partial (Birch)    | Personalized PageRank                | None (input required) | Birch/Z-score           | None                       | ✅ Full (PageRank)   | ✅ Full           | ✅ Full          | ✅ Yes            | ❌ No        | ❌ No         | ✅ Yes    | Algorithm reference   | 65%        | 35%        | ~100 lines, stale, unmaintained | Events                       |
| **BARO**               | OSS Research   | N/A   | ✅ Active       | ❌ No                  | Statistical ranking                  | Not needed            | None                    | None                       | ❌ No (graph-free)   | ✅ Full           | ✅ Full          | ✅ Yes            | ⚠️ Partial  | ⚠️ Research  | ✅ Yes    | **Graph-free RCA**    | 55%        | 50%        | Active, pip install             | Causality, Topology          |
| **MicroHECL**          | OSS Research   | N/A   | ❌ Research     | ❌ No                  | Graph traversal + correlation        | From traces (dynamic) | Per-service anomaly     | Traces + metrics           | ✅ Full              | ✅ Full           | ✅ Full          | ✅ Yes            | ⚠️ Partial  | ✅ Alibaba    | ⚠️ Paper | **Cycle-aware RCA**   | 85%        | 0%         | Paper only, no repo             | —                            |
| **RUN**                | OSS Research   | 40    | ❌ Research     | ❌ No                  | Neural Granger + PPR                 | None (input required) | None                    | Time-series metrics        | ✅ Full (temporal)   | ✅ Full (lagged)  | ✅ Full          | ✅ Yes            | ⚠️ Partial  | ⚠️ AAAI 2024 | ✅ Yes    | **Hybrid temporal**   | 75%        | 40%        | AAAI 2024, GitHub reference     | —                            |
| **TraceRCA**           | OSS Research   | N/A   | ❌ Research     | ❌ No                  | Trace anomaly + localization         | From traces           | Multi-metric adaptive   | Traces + metrics           | ✅ Full              | ✅ Full           | ✅ Full          | ✅ Yes            | ⚠️ Partial  | ⚠️ Research  | ⚠️ Paper | Trace-based RCA       | 75%        | 0%         | Paper only, no repo             | —                            |
| **CausalRCA**          | OSS Research   | N/A   | ❌ Research     | ⚠️ Partial (gradient) | Causal structure + scoring           | Causal learning       | Gradient-based          | Metrics                    | ✅ Full              | ⚠️ Partial       | ✅ Full          | ✅ Yes (fine)     | ⚠️ Partial  | ⚠️ Research  | ✅ Yes    | Fine-grained RCA      | 60%        | 35%        | GitHub, research quality        | —                            |

---

## Supporting Tools (non-RCA)

These tools don't contain RCA algorithms but may be used as infrastructure components in the PoC.

| Tool | Type | Stars | Role in PoC | Key Feature |
|------|------|-------|-------------|-------------|
| **Prometheus+Grafana** | Metrics storage + visualization | ~55k/65k | Metrics storage layer | PromQL, CNCF graduated, production-proven |
| **Jaeger+OTel** | Distributed tracing | ~20k/4.5k | Telemetry collection + topology discovery | OTLP protocol, Servicegraph connector |
| **Chaos Mesh** | Chaos engineering | ~6.7k | Fault injection for RCA validation | K8s-native, CNCF project |
| **OTel Demo** | Reference microservice app | ~2k | Realistic telemetry source for testing | 11+ services, full OTel instrumentation, feature flags |

---

## Recommendation for PoC

Based on evaluation, the optimal PoC approach combines:

### Tier 1 Candidates (Core RCA Algorithms):
1. **DoWhy GCM** - Production-quality causal inference with Shapley attribution
2. **RCAEval** - 15+ algorithm implementations for comparison + 735 benchmark cases
3. **BARO** - Graph-free statistical approach for comparison

### Tier 2 Candidates (Supporting Infrastructure):
4. **Jaeger + OpenTelemetry** - Telemetry collection and topology discovery
5. **OTel Demo (Astronomy Shop)** - Realistic telemetry source for testing

### Reference Architectures:
6. **Datadog Watchdog** - Multi-phase pipeline design (data → baseline → anomaly → correlation → RCA → learning)
7. **Dynatrace Davis AI** - Topology-aware fault tree approach

### Not Recommended for PoC:
- **PyRCA**: Stale, unmaintained
- **MicroRCA**: Stale, research code (algorithm concept is valuable, use RCAEval's PPR implementation instead)
- **Commercial systems**: Cannot be directly used (proprietary), valuable as reference only
- **SkyWalking/Coroot**: Production APM platforms but lack sophisticated RCA algorithms (threshold-based only)

---

## Next Steps

Discuss evaluation table and select 5 candidates for deeper architecture analysis (Task 1.3).

