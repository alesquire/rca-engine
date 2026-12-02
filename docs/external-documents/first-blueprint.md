# Building an open-source microservice RCA system: a technical blueprint

**DoWhy's GCM module combined with Personalized PageRank on a service dependency graph is the most practical foundation for a proof-of-concept RCA system.** These two approaches require no labeled training data, work with as few as 5–50 services, and have well-maintained Python implementations. For telemetry generation without running real services, the Lightstep telemetry-generator produces realistic OTLP data from a YAML-defined service topology. Anomaly detection at cold start is best handled with rolling Z-score or EWMA — statistical methods that function within 30 minutes of data collection. The rest of this report details every component needed to wire this together, with specific GitHub URLs, code snippets, and honest maturity assessments.

---

## 1. RCA algorithm implementations that are actually runnable

The open-source RCA landscape divides into three tiers: purpose-built RCA libraries, causal discovery frameworks adaptable to RCA, and academic paper companion code. Only a handful are genuinely runnable.

### PyRCA — the most complete RCA-specific library

**GitHub:** https://github.com/salesforce/PyRCA | **~530 stars** | **Last active: mid-2023** | Install: `pip install sfr-pyrca`

PyRCA bundles both causal graph construction (PC, GES, FGES, LiNGAM, Granger) and root cause localization (Bayesian Inference, Random Walk, Hypothesis Testing, ε-Diagnosis, RCD) under a unified API. Input is **pandas DataFrames** where columns are metric names and rows are time points. Domain knowledge can be injected via YAML files encoding known causal edges.

```python
from pyrca.graphs.causal.pc import PC, PCConfig
from pyrca.analyzers.ht import HT, HTConfig

# Build causal graph from metrics
graph = PC(PCConfig(domain_knowledge_file="knowledge.yaml")).train(train_df)

# Localize root causes
model = HT(HTConfig(graph=graph.to_dict()))
model.train(train_df)
results = model.find_root_causes(anomaly_df)
# Output: [{'root_cause': 'X18', 'score': 46.84, 'paths': ['X18','X15','X11']}]
```

PyRCA also ships a GUI dashboard (`python -m pyrca.tools`) and example notebooks. **Assessment: research prototype, not production-grade.** Development stopped in 2023, 19 open issues unaddressed. But for a PoC it is the only library that bundles graph construction + localization in one package.

### DoWhy GCM — the strongest recommendation

**GitHub:** https://github.com/py-why/dowhy | **~7,200 stars** | **Actively maintained** (Microsoft + Amazon backing)

DoWhy's Graphical Causal Model module was explicitly designed for root cause analysis. It includes a **dedicated microservice RCA notebook** (`gcm_rca_microservice_architecture.ipynb`) demonstrating exactly the use case needed. The approach: define the service dependency graph as a NetworkX DiGraph, fit structural causal mechanisms from normal-period metrics, then attribute anomalies to root causes using **Shapley values**.

```python
import dowhy.gcm as gcm
import networkx as nx

causal_graph = nx.DiGraph([
    ('Customer DB', 'Product Service'),
    ('Product Service', 'API'),
    ('API', 'Website'),
    ('Order DB', 'Order Service'),
    ('Order Service', 'API'),
])
model = gcm.StructuralCausalModel(causal_graph)
gcm.auto.assign_causal_mechanisms(model, training_data)
gcm.fit(model, training_data)

# Attribute an anomaly observation to root causes
contributions = gcm.attribute_anomalies(model, 'Website', anomaly_sample)
# Returns: {'Customer DB': 0.02, 'Order DB': 0.85, ...}
```

**Assessment: production-quality, the best choice for a PoC.** Largest community among causal inference libraries, corporate backing, comprehensive documentation. The GCM module handles both anomaly attribution and distribution change detection.

### causal-learn — best pure causal discovery engine

**GitHub:** https://github.com/py-why/causal-learn | **~1,500 stars** | **Actively maintained** (PyWhy ecosystem)

Implements **PC, FCI, GES, BOSS, LiNGAM, Granger, GIN, GRaSP** and more — the widest algorithm selection for learning causal graph structure from observational data. Granger causality methods handle time-series natively. PCMCI (via tigramite integration) supports time-lagged causal discovery.

```python
from causallearn.search.ConstraintBased.PC import pc
cg = pc(data, alpha=0.05, indep_test='fisherz')
cg.draw_pydot_graph()
```

Use causal-learn when you need to **discover** the dependency graph from metrics rather than using a known topology.

### Other RCA implementations — honest status

| Tool | Stars | Status | What it does |
|------|-------|--------|-------------|
| **MicroRCA** (github.com/elastisys/MicroRCA) | ~70 | Research code, stale | PPR on anomalous subgraph; 89% precision on Sock-Shop |
| **DyCause** (github.com/PanYicheng/dycause_rca) | ~40 | Research code | Bundles 6 baselines: TBAC, NetMedic, CloudRanger, MonitorRank, MicroCause, DyCause |
| **CMDiagnostor** (github.com/NetManAIOps/CMDiagnostor) | 8 | Abandoned (1 commit) | Single-script paper artifact |
| **RCAEval** (github.com/phamquiluan/RCAEval) | Active | `pip install RCAEval` | **15 RCA methods** in unified framework + 735 failure cases; won FSE'24 Best Artifact |
| **BARO** (github.com/phamquiluan/baro) | Active | FSE'24 award | No causal graph needed; statistical ranking from multivariate time series |
| **gCastle** (github.com/huawei-noah/trustworthyAI) | ~700 | Moderate | 20+ causal discovery methods including gradient-based (NOTEARS, DAG-GNN) |
| **CausalNex** (github.com/mckinsey/causalnex) | ~2,200 | Stale (2022) | NOTEARS + Bayesian Networks; known accuracy issues |
| **CauseInfer** | N/A | No public repo | 2014 paper only; referenced widely but no maintained implementation |

**RCAEval deserves special attention** — it provides runnable implementations of `pc_pagerank`, `granger_pagerank`, `lingam_pagerank`, `baro`, `rcd`, `circa`, and more in a single `pip install`. For benchmarking multiple approaches during a PoC, this is the fastest path.

---

## 2. Telemetry generators that don't need real services

The critical gap for any RCA PoC is test data. Running 16+ real microservices just to generate telemetry is expensive. Fortunately, several tools generate synthetic OTLP data from configuration alone.

### Lightstep telemetry-generator — the best match

**GitHub:** https://github.com/lightstep/telemetry-generator | **~70-100 stars** | Built as an OTel Collector custom receiver

This tool generates **realistic, correlated traces and metrics** for a fictional microservice topology defined entirely in YAML. The included `hipster_shop.yaml` replicates a complete e-commerce service graph with configurable latency distributions, error rates, and downstream dependencies per route.

```bash
export OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=your-backend:443
docker run --rm ghcr.io/lightstep/telemetry-generator:latest
```

Each service, route, latency profile, and error rate is declared in YAML — no application code runs. Output is OTLP via the OTel Collector pipeline, so it can feed directly into Jaeger, Prometheus, Grafana Tempo, or any OTLP-compatible backend. **Caveat:** Lightstep was acquired by ServiceNow; maintenance may be uncertain. But the concept is exactly right for a PoC.

### Other generators worth knowing

**telemetrygen** (official OpenTelemetry, part of collector-contrib) generates traces, metrics, and logs at configurable rates via OTLP, but produces flat spans without realistic service topology. Best for pipeline validation.

**Cisco test-telemetry-generator** (github.com/cisco-open/test-telemetry-generator) uses YAML to define exact span hierarchies and metric shapes — more precise than telemetrygen but requires more configuration. Java-based.

**Grafana xk6-client-tracing** (github.com/grafana/xk6-client-tracing) generates templated traces using k6 scripts. The `TemplatedGenerator` mode creates realistic spans with OTel semantic conventions. Traces only, no metrics.

For **real microservice benchmarks** with fault injection, **TrainTicket** (github.com/FudanSELab/train-ticket, 41 services, 22 replicated real-world faults) and **DeathStarBench** (github.com/delimitrou/DeathStarBench, ~2,000 stars, Social Network with 36+ services) produce Jaeger traces and Prometheus metrics but require running the full stack.

**No existing tool generates fully correlated traces + metrics + logs** where trace IDs appear in log records and metric exemplars reference the same traces. The Lightstep generator comes closest for trace-metric correlation. Full three-signal correlation requires either running the OTel Demo app or building a custom generator using OpenTelemetry SDKs programmatically.

---

## 3. How observability tools model service topology

Understanding topology data models is essential because every RCA algorithm operates on a service dependency graph. The industry has converged on a few patterns, and notably, **most APM tools do not use a dedicated graph database**.

### Coroot computes topology dynamically from eBPF metrics

Coroot stores no explicit dependency graph. The `coroot-node-agent` uses eBPF hooks (`sys_connect`, `inet_sock_set_state`, `sys_write/read/sendto/recvfrom`) to trace TCP connections at the kernel level, emitting Prometheus metrics like:

```
container_net_tcp_successful_connects_total{
  container_id="/k8s/default/prometheus-0/prometheus-server",
  actual_destination="10.128.0.43:443"
} 2
```

The backend queries these metrics at render time and constructs the service map in-memory. Services are identified by aggregating containers into applications using `kube-state-metrics` Kubernetes metadata. Storage is **Prometheus** for metrics and **ClickHouse** for logs/traces, with **SQLite or PostgreSQL** for application configuration. NAT resolution uses the kernel conntrack table (or Cilium's eBPF conntrack for Cilium clusters).

### SkyWalking defines the richest entity model

SkyWalking tracks a hierarchy: **Service → Instance → Endpoint → Process**, with directed relationships at each level (ServiceRelation, InstanceRelation, EndpointRelation). The v10 Service Hierarchy feature connects the same logical service across layers (Java agent, K8s, Istio mesh). Topology is built via **STAM** (Streaming Topology Analysis Method) — client spans carry `peer network address`, server spans carry service identity, and the OAP server correlates them via address-to-service mappings. Storage backends include BanyanDB (native), Elasticsearch, MySQL, and PostgreSQL. The GraphQL topology API provides `getGlobalTopology`, `getServiceTopology`, and `getEndpointDependencies` queries.

### OpenTelemetry semantic conventions plus the servicegraph connector

OTel defines service identity through resource attributes: **`service.name`** (stable, logical name), **`service.namespace`**, **`service.instance.id`**, `deployment.environment.name`. Dependencies are encoded in span attributes: `peer.service`, `db.system`, `messaging.system`, `rpc.system`, `server.address`. The **servicegraph connector** in the OTel Collector processes traces and emits metrics representing service-to-service edges by matching client and server spans. Databases and message queues appear as "virtual nodes" when no corresponding server span exists.

### For a PoC, use NetworkX in-memory with a simple adjacency model

No major APM platform uses Neo4j or a dedicated graph database for topology. The practical pattern is:

- **In-memory graph** (NetworkX DiGraph) for algorithm execution — this is what DoWhy, MicroRCA, and RCAEval all use internally
- **Prometheus/ClickHouse** for time-series metric storage
- **PostgreSQL adjacency table** for persisting the topology if needed:

```sql
CREATE TABLE service_dependencies (
  source_service TEXT, target_service TEXT,
  protocol TEXT, call_rate FLOAT, avg_latency_ms FLOAT,
  last_seen TIMESTAMP,
  PRIMARY KEY (source_service, target_service)
);
```

For a **service catalog data model**, Backstage (Spotify) provides the most well-documented open-source schema: Component, API, Resource, System, Domain entities with `dependsOn`, `providesApis`, `consumesApis`, and `ownedBy` relationships, all defined in YAML and stored in SQLite/PostgreSQL.

---

## 4. Which graph RCA algorithms work for a 5-50 service PoC

The research literature contains dozens of approaches, but benchmark evaluations reveal that **simpler methods consistently match or outperform complex ones** for microservice RCA.

### Personalized PageRank is the best starting point

The MicroRCA approach constructs a weighted dependency graph where edge weights represent anomaly correlation (Pearson correlation of response times between connected services). Anomalous nodes are identified via clustering (Birch) or Z-score. A Personalized PageRank walk — biased toward nodes with higher anomaly scores — converges to rank root causes. Implementation requires **~100 lines of Python** using NetworkX:

```python
import networkx as nx

def rca_pagerank(dependency_edges, anomaly_scores, damping=0.85):
    G = nx.DiGraph()
    for src, tgt, weight in dependency_edges:
        G.add_edge(src, tgt, weight=abs(weight))
    personalization = {n: max(anomaly_scores.get(n, 0.01), 0.01) for n in G.nodes()}
    scores = nx.pagerank(G, alpha=damping, personalization=personalization, weight='weight')
    return sorted(scores.items(), key=lambda x: x[1], reverse=True)
```

This needs **no training data**, runs in milliseconds for 50 nodes, and achieved **89% precision** on the Sock-Shop benchmark. It's the single most practical algorithm for a PoC.

### Granger causality builds causal graphs from metrics but needs data

Granger causality tests whether past values of metric X predict future values of metric Y, using the `statsmodels.tsa.stattools.grangercausalitytests` function. The resulting p-values define edges in a causal graph. However, standard Granger requires **~200+ time-series samples** for reliable results and assumes linear, stationary relationships. Benchmark evaluations found that **Granger-based methods "do not perform well on studied datasets"** — performance was inconsistent compared to simpler approaches. Use it as a secondary method after accumulating sufficient data.

### PC and GES learn graph structure but struggle with orientation

Both algorithms are well-implemented in causal-learn and gCastle. PC requires **5-10× samples per variable** (for 50 services, need 250-500+ data points). The critical limitation: PC outputs a CPDAG (partially directed graph) with many undirected edges, and **PC-PageRank achieved only ~9% Top-1 accuracy** in the PRISM benchmark. GES is more robust with non-stationary data but shows similar orientation challenges. Both should be combined with PageRank for ranking and are best used to validate or refine a known topology rather than discover one from scratch.

### GNN approaches are not suitable for a PoC

Graph Neural Networks (GCN, GAT) for RCA — implemented in DiagFusion, CHASE, Eadro, TVDiag — require **hundreds of labeled failure cases** for training. A recent paper (DiagMLP, 2025) showed that **a simple MLP baseline without any graph structure performs competitively with GNN methods**, suggesting GNN components add marginal value when preprocessing already encodes dependency information. For a PoC with no labeled training data, GNNs are impractical.

### Practical tier ranking

**Tier 1 — implement first** (no training data, immediate results): Personalized PageRank with anomaly scores (MicroRCA-style) and DoWhy GCM anomaly attribution with Shapley values. Also consider BARO (github.com/phamquiluan/baro), which needs no causal graph at all — it ranks root causes directly from multivariate time series using statistical hypothesis testing.

**Tier 2 — add later** (needs accumulated data): Granger causality + PageRank, PC/GES + PageRank. Available as `granger_pagerank` and `pc_pagerank` in the RCAEval package.

**Tier 3 — skip for PoC**: GNN-based approaches, deep learning methods requiring labeled datasets.

---

## 5. Anomaly detection that works with hours of data

### Coroot uses SLO burn rates, not statistical anomaly detection

Coroot's open-source anomaly detection is entirely **rule and threshold-based**. It monitors SLO compliance using multi-window burn rate thresholds (from the Google SRE Workbook): availability SLO defaults to 99%, latency SLO to 99% of requests under 500ms. Predefined inspections check CPU throttling, OOM kills, memory leaks, network connectivity loss, and error log patterns — all without ML. The AI-powered root cause analysis requires an LLM integration and is gated behind the enterprise tier.

### Rolling Z-score and EWMA work within 30 minutes

For a PoC with limited historical data, the most practical anomaly detection is a consensus of simple statistical methods:

```python
class MetricAnomalyDetector:
    def __init__(self, zscore_window=30, threshold=3.0, ewma_span=20):
        self.zscore_window = zscore_window
        self.threshold = threshold
        self.ewma_span = ewma_span

    def detect(self, series):
        # Rolling Z-score (works after 30 data points)
        roll_mean = series.rolling(self.zscore_window).mean()
        roll_std = series.rolling(self.zscore_window).std()
        zscore = (series - roll_mean) / roll_std

        # EWMA (works after 5-10 data points)
        ewma = series.ewm(span=self.ewma_span).mean()
        ewm_std = series.ewm(span=self.ewma_span).std()
        ewma_z = (series - ewma) / ewm_std

        # Consensus: anomaly if both methods agree
        is_anomaly = (zscore.abs() > self.threshold) & (ewma_z.abs() > self.threshold)
        anomaly_score = zscore.abs()  # Use as input to RCA graph
        return is_anomaly, anomaly_score
```

This requires **zero training data** and zero external dependencies beyond pandas/numpy. EWMA begins producing useful output after **5-10 data points**; rolling Z-score stabilizes after **30 points** (~30 minutes at 1-minute resolution).

### Libraries ranked by cold-start capability

| Library | Stars | Active? | Min data needed | Best for |
|---------|-------|---------|----------------|----------|
| **Merlion** (github.com/salesforce/Merlion) | ~3,400 | Slowed (2023-24) | Varies; StatThreshold works immediately | Most comprehensive; unified API across 15+ models |
| **PyOD** (github.com/yzhao062/pyod) | ~8,000 | ✅ Active (2025) | ~100 points | Point anomalies (needs feature engineering for time-series) |
| **STUMPY** (github.com/stumpy-dev/stumpy) | ~4,000 | ✅ Active (2025) | 200+ points | Pattern anomalies via matrix profile; streaming support |
| **ADTK** (github.com/arundo/adtk) | ~1,200 | Stale (2020) | 30+ points | Composable pipeline of detectors; cleanest API |
| **Alibi Detect** (github.com/SeldonIO/alibi-detect) | ~2,200 | Active (drift focus) | 0 (Spectral Residual) | Spectral Residual needs no training; good for cold-start |

**Merlion** is the most comprehensive time-series anomaly detection framework — its `StatThreshold` model works with Z-score logic from the first data points, and you can graduate to `DynamicBaseline`, `IsolationForest`, or ensemble models as data accumulates. All share a unified train/predict API.

**ADTK** has the cleanest composable design (detector + transformer + aggregator pipelines) but is unmaintained since 2020. Still functional and installable.

**Alibi Detect's Spectral Residual** detector is notable: it requires **zero training data** and processes time series on-the-fly using FFT-based saliency detection. Excellent for cold-start scenarios.

For methods requiring substantial data: **SARIMA** needs 2-3 full seasonal cycles (2-3 days minimum for daily patterns), **Prophet** needs 2+ weeks, and **LSTM/Autoencoder** approaches need thousands of points. None are suitable for a cold-start PoC.

---

## Conclusion: a recommended PoC architecture

The fastest path to a working RCA PoC combines five specific open-source components. Use the **Lightstep telemetry-generator** with a YAML topology file to produce synthetic OTLP traces and metrics for a fictional 10-20 service application. Feed these into an **OpenTelemetry Collector** with the servicegraph connector to automatically derive the dependency graph. Detect anomalies on each service's latency and error rate using **rolling Z-score + EWMA consensus** (pure pandas/numpy, no library needed at first). Store the dependency graph as a **NetworkX DiGraph** in-memory and run **Personalized PageRank** with anomaly scores as the personalization vector — this takes ~100 lines of Python and needs no training data. For deeper causal analysis, feed the same metrics into **DoWhy's GCM module** with Shapley-based anomaly attribution.

Three non-obvious insights emerged from this research. First, **RCAEval** (`pip install RCAEval`) provides runnable implementations of 15 different RCA algorithms in a single package with 735 labeled failure cases — this alone can save weeks of implementation work. Second, the comprehensive ASE 2024 benchmark found that **simple methods (BARO, NSigma) consistently match or beat causal discovery approaches** on real microservice datasets, especially when the number of metrics exceeds 200. Third, **GNN-based RCA methods likely don't justify their complexity** — a 2025 paper showed a vanilla MLP matches GNN performance, suggesting the graph structure encoded by preprocessing already captures the necessary dependency information. The pragmatic PoC should start simple and add complexity only where benchmarks prove it helps.