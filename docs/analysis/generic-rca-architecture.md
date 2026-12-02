## 1. As‑Is Architecture Across Existing Frameworks

This section reuses the common architectural blocks identified earlier but makes explicit how they are realized in current commercial and open source tools.

### 1.1 Common Architectural Blocks

```plantuml
@startuml
skinparam componentStyle rectangle

package "RCA System Common Architecture (As‑Is)" {

  [1. Telemetry Collection] as TC
  [2. Telemetry Storage] as TS
  [3. Topology Discovery] as TD
  [4. Topology Storage] as TStore
  [5. Baseline Learning] as BL
  [6. Anomaly Detection] as AD
  [7. Anomaly Correlation] as AC
  [8. Root Cause Analysis] as RCA
  [9. Scoring & Ranking] as SR
  [10. Output / Reporting] as OUT
}

TC --> TS : traces, metrics, logs, events
TC --> TD : spans (caller -> callee)
TD --> TStore : dependency graph
TS --> BL : historical metrics
BL --> AD : baselines
TS --> AD : live metrics
AD --> AC : anomaly events
TStore --> AC : topology context
AC --> RCA : incident / problem + graph
TStore --> RCA : dependency graph
TS --> RCA : metrics in incident window
RCA --> SR : candidate root causes
SR --> OUT : ranked list + paths

@enduml
```

**Event view (implicit in many products):**

- Telemetry Collection and Storage produce continuous metric and trace streams.
- Anomaly Detection turns metric streams into **Anomaly Events** ("metric X on entity Y abnormal between t0–t1"). Entity can be a service, an endpoint, or a BT.
- Operational changes (deploys, config changes, crashes) appear as **Domain Events**.
- Anomaly Correlation groups anomaly and domain events into an **Incident/Problem** entity.
- Root Cause Analysis consumes an Incident/Problem plus topology and metrics, and emits an **RCA Result** (ranked causes, causal paths).

### 1.2 Block–Candidate Coverage (As‑Is)

The table below summarizes how each architecture block is implemented in the selected candidates.

| Block                   | Datadog Watchdog                                 | Dynatrace Davis AI                       | MicroHECL                                  | DoWhy GCM                           | MicroRCA                                  | RCAEval                                         | BARO                              | Coroot                                 | Apache SkyWalking               |
|-------------------------|--------------------------------------------------|------------------------------------------|--------------------------------------------|-------------------------------------|-------------------------------------------|-------------------------------------------------|-----------------------------------|----------------------------------------|---------------------------------|
| 1. Telemetry Collection | APM/RUM/log agents                               | OneAgent auto‑instrumentation            | Assumes traces present                     | External                            | External                                  | External                                        | External                          | eBPF agents                            | Language/infra agents           |
| 2. Telemetry Storage    | Kafka + Cassandra + columnar store               | Proprietary TSDB + events store          | In‑memory structures                       | DataFrames provided by user         | In‑memory datasets                        | CSV/DataFrame inputs                            | DataFrame inputs                  | Prometheus + ClickHouse                | BanyanDB, Elasticsearch, others |
| 3. Topology Discovery   | Trace‑based service map                          | Smartscape (auto discovery)              | Dynamic call graph from traces             | Manual DAG provided by user         | Manual service graph                      | Manual or benchmark graphs                      | Not used                          | eBPF + metric-based discovery          | STAM trace analysis             |
| 4. Topology Storage     | APM service map graph                            | Smartscape graph DB                      | In‑memory call graph                       | NetworkX DiGraph                    | NetworkX DiGraph                          | Input graphs per dataset                        | Not used                          | Internal topology derived from metrics | GraphQL service graph API       |
| 5. Baseline Learning    | SARIMA-based 14‑day baselines; EWMA; percentiles | Auto‑adaptive ML baselines               | None (relies on short history)             | Causal mechanisms fitted per edge   | None (online anomaly scores)              | None (uses provided anomalies)                  | None (change‑point only)          | SLO target/error budget definitions    | Static or simple thresholds     |
| 6. Anomaly Detection    | SARIMA, EWMA, percentile, Holt‑Winters variants  | ML anomaly detectors                     | Per‑service anomaly scoring on metrics     | `anomaly_scores()` over time series | Z‑score + Birch clustering                | External (datasets include anomaly windows)     | Bayesian change‑point detection   | SLO burn‑rate and RED metrics          | Threshold alarms and rules      |
| 7. Story Construction (Anomaly Correlation)  | ✅ Temporal + spatial grouping into Stories (ML-trained) | ✅ Problem consolidation over Smartscape    | ⚠️ Anomalous edge traversal to build subgraph | ❌ Not present                         | ⚠️ Birch-based anomalous subgraph extraction | ❌ Not present                                     | ❌ Not present                       | ⚠️ Predefined inspections and checks      | ⚠️ Alarm grouping heuristics       |
| 8. Root Cause Analysis  | Multi‑signal graph traversal (GNN/heuristics)    | Deterministic fault tree over Smartscape | Graph correlation ranking                  | SCM + Shapley attribution           | Personalized PageRank ranking             | 15+ RCA algorithms (graph‑based and graph‑free) | Statistical ranking over entities | Minimal, rule‑based                    | None or very weak               |
| 9. Scoring & Ranking    | Multi‑signal fusion scoring                      | Problem severity and impact scoring      | Correlation score                          | Shapley contribution % per node     | PPR stationary distribution               | Top‑K accuracy metrics                          | Bayesian score per entity         | SLO status only                        | Alert severity only             |
| 10. Output / Reporting  | UI dashboards, Watchdog stories, API             | UI + Problems API                        | Research figures and logs                  | Python API                          | Python API                                | Benchmark reports                               | Python API                        | Web UI + APIs                          | Web UI + GraphQL                |
| **BT Support**          | ⚠️ Ad-hoc Trace Queries + Flow Map; per-resource RED; no formal BT | ✅ Key Requests + Request Naming + Service Flow; BT-scoped anomaly detection | ❌ Service-level only | ❌ (but DAG-agnostic — accepts any subgraph) | ❌ Service-level (PPR on full graph) | ❌ Service-level benchmarks | ❌ No topology | ❌ Service-level SLO only | ⚠️ Endpoint grouping + endpoint topology |
| **Endpoint Clustering** | ✅ Resource-as-entity, auto-quantization ([source](https://docs.datadoghq.com/tracing/troubleshooting/quantization/)) | ✅ Per-request baselining + SDv2 ([source](https://docs.dynatrace.com/docs/discover-dynatrace/platform/davis-ai/anomaly-detection)) | ❌ Service-level only | ❌ (agnostic — accepts any DAG) | ❌ Service-level only | ❌ Service-level | ❌ (agnostic — any time-series) | ⚠️ Trace visibility only ([source](https://docs.coroot.com/tracing/overview/)) | ✅ Endpoint scope + STAM topology ([source](https://skywalking.apache.org/docs/main/v8.5.0/en/concepts-and-designs/scope-definitions/)) |

**High‑level observations:**

- Commercial tools (Watchdog, Davis AI) implement all blocks end‑to‑end, including **Story construction** (block 7) and RCA.
- **Only commercial tools have full Story/incident correlation** (Watchdog Stories, Davis Problems). MicroHECL and MicroRCA have partial equivalents (anomalous subgraph construction). All other open-source RCA libraries assume incident scope is pre-defined. Story construction must be built as a new component (see [rca-design.md](../root-cause-analysis/rca-design.md) for the algorithm).
- Open source RCA libraries (DoWhy GCM, MicroRCA, RCAEval, BARO, MicroHECL) assume telemetry, topology, and anomalies are already prepared and expose only blocks 8–9 (sometimes 6–8–9).
- Observability platforms (Coroot, SkyWalking) implement telemetry, topology, and anomaly detection well but have weak or no RCA.
- **Only Dynatrace has near-formal BT support** (Key Requests + Service Flow + scoped anomaly detection). Datadog has building blocks but no persistent BT abstraction. No open-source tool provides BT-scoped RCA. See [business-transactions.md](business-transactions.md) §7 for detailed candidate analysis.
- **Endpoint clustering is solved by commercial tools** (Dynatrace: per-request baselining; Datadog: Resource-as-entity). SkyWalking is the strongest OSS option (first-class endpoint scope + STAM endpoint topology). Academic RCA systems operate at service level exclusively. See [api-clustering.md](api-clustering.md) for detailed analysis.

