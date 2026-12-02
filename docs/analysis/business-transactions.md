# Business Transactions in RCA

This document defines the Business Transaction (BT) concept, its composition from traces, its relationship to the general service topology, and its role in Root Cause Analysis.

---

## 1. Definitions

| Term | Definition |
|------|-----------|
| **Business Transaction (BT)** | A named transaction type representing a typical business operation (e.g., "Checkout", "Product Search"). Defined statistically from traces sharing the same `business-transaction-id` span attribute over a time window (typically 24h). BT is an infinite statistical concept — "this operation is USUALLY done like this." |
| **Business Transaction Instance (BTI)** | A single execution of a BT by a specific user at a specific time. Identified by `business-transaction-instance-id` span attribute. All spans/traces with the same instance ID belong to one BTI. BTI is a finite concept — "John Doe purchased a Toyota car today." |
| **BT Topology** | A subgraph of the general service topology containing only services involved in a specific BT. A service belongs to BT topology if it participates in ≥x% (default: 1%) of BTIs over the observation window. |
| **BT RED Metrics** | Rate, Errors, Duration metrics computed specifically for a BT: BTI throughput, BTI error rate, BTI end-to-end latency (p95/p99). |

---

## 2. BT Composition from Traces

### 2.1 From Spans to BTI

A BTI is assembled from all trace spans that share the same `business-transaction-instance-id`:

```
Span 1: {service: API-GW,    bt-id: "checkout", bti-id: "bti-0042", ...}
Span 2: {service: Order-Svc,  bt-id: "checkout", bti-id: "bti-0042", ...}
Span 3: {service: Payment-Svc, bt-id: "checkout", bti-id: "bti-0042", ...}
Span 4: {service: Order-DB,   bt-id: "checkout", bti-id: "bti-0042", ...}
```

Result: BTI `bti-0042` of BT `checkout` traversed services: API-GW → Order-Svc → Payment-Svc → Order-DB.

### 2.2 From BTIs to BT Topology

Over the observation window, thousands of BTIs are collected for each BT. The BT topology is built by aggregating individual BTI paths:

| Service | BTIs involving this service | % of total BTIs | In BT topology? |
|---------|---------------------------|-----------------|------------------|
| API-GW | 10,000 | 100% | Yes |
| Order-Svc | 10,000 | 100% | Yes |
| Payment-Svc | 9,800 | 98% | Yes |
| Fraud-Check | 500 | 5% | Yes (>1%) |
| Recommendation-Svc | 50 | 0.5% | No (<1%) |

Edges in the BT topology are derived from caller→callee relationships within BTI traces. Edge frequency (how often this call occurs within the BT) is stored as metadata.

### 2.3 BT Topology Properties

- **Subgraph relationship**: BT topology ⊆ General service topology. Every node and edge in BT topology exists in the general topology, but not vice versa.
- **Multiple BTs share services**: A service (e.g., API-GW, Order-DB) can participate in many BTs simultaneously.
- **BT topologies can overlap**: Two BTs (e.g., "Checkout" and "Returns") may share some services (API-GW, Order-Svc) but differ in others (Payment-Svc vs. Refund-Svc).

```plantuml
@startuml
title General Topology vs BT Topologies

skinparam componentStyle rectangle

package "General Service Topology" #LightGray {
  [API-GW] as GW
  [Product-Svc] as PROD
  [Order-Svc] as ORD
  [Payment-Svc] as PAY
  [Cart-Svc] as CART
  [Search-Svc] as SEARCH
  [Refund-Svc] as REFUND
  [Order-DB] as ODB
  [Product-DB] as PDB
  [Cart-Cache] as CACHE

  GW --> PROD
  GW --> ORD
  GW --> CART
  GW --> SEARCH
  GW --> REFUND
  PROD --> PDB
  ORD --> PAY
  ORD --> ODB
  CART --> CACHE
  REFUND --> ODB
}

note right of GW
  BT "Checkout" subgraph:
  GW → ORD → PAY
            → ODB

  BT "Browse Catalog" subgraph:
  GW → PROD → PDB
     → SEARCH

  BT "Return Order" subgraph:
  GW → REFUND → ODB
end note

@enduml
```

---

## 3. BT RED Metrics

Each BT has its own RED metrics computed from BTIs:

| Metric | Definition | Computation |
|--------|-----------|-------------|
| **BT Rate** | BTI throughput (BTIs/min) | Count of completed BTIs per time window |
| **BT Errors** | BTI error rate (%) | BTIs with error status / total BTIs |
| **BT Duration** | End-to-end BTI latency (p95/p99) | Time from first span to last span within BTI |

Additionally, per-service metrics are computed **in terms of BT**:

| Metric | Example |
|--------|---------|
| Service call rate within BT | "Order-DB receives 3.2 calls per Checkout BTI on average" |
| Service error rate within BT | "Payment-Svc fails in 2% of Checkout BTIs" |
| Service latency contribution to BT | "Payment-Svc contributes 45% of Checkout BT p95 latency" |

These BT-scoped metrics are essential for RCA: they allow detecting that a service degrades specifically within one BT context while remaining healthy in others.

---

## 4. BT–Anomaly Relationship

### 4.1 Service Anomaly → BT Impact (Forward Impact)

An anomaly in a service can affect multiple BTs simultaneously. The impact depends on whether the service participates in a given BT and how critical it is within that BT's topology.

| Anomaly source | BT "Checkout" | BT "Browse Catalog" | BT "Return Order" |
|---------------|---------------|---------------------|-------------------|
| Order-DB slow | Impacted (on critical path) | Not impacted (not in BT) | Impacted (on critical path) |
| Search-Svc down | Not impacted | Impacted | Not impacted |
| API-GW latency | Impacted (shared entry point) | Impacted | Impacted |

**Impact Analysis**: For a given root cause, the system should compute: "X% of BTIs of BT Y are affected by this anomaly." This is computed by matching the anomaly time window against BTI traces passing through the affected service.

### 4.2 BT Degradation → Root Cause (Reverse Analysis)

When BT RED metrics show anomaly (e.g., Checkout error rate jumps from 1% to 15%), RCA should:

1. Identify the BT's sub-topology
2. Compute anomaly scores for services **within that BT topology**
3. Run RCA algorithms (Graph, Causal) scoped to the BT subgraph
4. Return the service(s) causing the BT degradation

This is the primary RCA trigger — BT degradation represents direct business impact.

### 4.3 Anomaly Prioritization

**Essential anomalies**: Anomalies that impact at least one BT. These have direct business impact and should trigger RCA immediately.

**Secondary anomalies**: Anomalies in services not participating in any BT (infrastructure services, batch jobs, internal tooling). These are monitored but do not trigger BT-scoped RCA.

Priority of RCA processing:

1. BT RED metric anomaly detected → trigger BT-scoped RCA (highest priority)
2. Service anomaly detected → compute BT impact, trigger RCA for affected BTs
3. Service anomaly with no BT impact → log, monitor, lower priority

---

## 5. BT Lifecycle

```plantuml
@startuml
title BT Lifecycle: From Traces to RCA

skinparam activityStyle partition

start

:Traces arrive with bt-id and bti-id\nin span attributes;

:Group spans by bti-id\n→ reconstruct BTI paths;

:Aggregate BTIs by bt-id\nover 24h window;

:Build BT topology\n(services with ≥1% participation);

:Compute BT RED metrics\n(rate, errors, duration);

if (BT RED metric anomaly?) then (yes)
  :Extract BT sub-topology;
  :Compute per-service anomaly scores\nwithin BT scope;
  :Run Graph-based RCA on BT subgraph;
  :Run Causal RCA trained on BT data;
  :Output: ranked root causes\n+ BT impact assessment;
else (no)
  :Continue monitoring;
endif

stop
@enduml
```

---

## 6. Storedog BT Examples

Based on the Storedog topology from requirements, the following BTs are expected:

| BT Name | Services in BT Topology | Expected BTI Rate |
|---------|------------------------|-------------------|
| **Browse Catalog** | Web Frontend → API-GW → Product-Svc → Product-DB, API-GW → Search-Svc → Search-Index | High (~1000/min) |
| **Add to Cart** | Web Frontend → API-GW → Cart-Svc → Cart-Cache | High (~500/min) |
| **Checkout** | Web Frontend → API-GW → Order-Svc → Order-DB, Order-Svc → Payment-Svc → Payment-Provider | Medium (~100/min) |
| **User Login** | Web Frontend → API-GW → User-Svc → User-DB | Medium (~200/min) |
| **Send Notification** | Order-Svc → Notification-Svc → Message-Queue | Medium (~100/min) |

Fault Scenario 2 ("Latency spike — Payment Provider slow") would primarily impact BT "Checkout", while BTs "Browse Catalog" and "Add to Cart" remain unaffected. RCA scoped to Checkout BT topology would narrow analysis to 5 services instead of 12+.

---

## 7. How Candidates Handle Business Transactions

### 7.1 Commercial APM Tools

#### Dynatrace Davis AI — Reference Model for BT

Dynatrace has the **closest formal BT implementation** among all candidates:

| Concept | Dynatrace implementation |
|---------|-------------------------|
| BT definition | **Request Naming Rules** — configurable rules that group PurePaths (distributed traces) into named transaction types based on URL patterns, request attributes, headers, etc. ([docs](https://docs.dynatrace.com/docs/observe/application-observability/services-classic/monitor-key-requests)) |
| BTI | **PurePath** — end-to-end distributed trace of a single request. Each PurePath gets a unique ID that travels with the request from tier to tier. ([product page](https://www.dynatrace.com/platform/purepath/)) |
| BT topology | **Service Flow** — per-transaction topology visualization. Shows the specific service sequence for any request type. Supports advanced multi-faceted filtering by request attributes, response time, HTTP method, call sequence. ([product page](https://www.dynatrace.com/platform/service-flow/)) |
| BT-scoped anomaly detection | **Key Requests** — critical transaction types marked for special monitoring. Key Requests get their own anomaly detection baselines and thresholds that override service-level settings. ([community](https://community.dynatrace.com/t5/Alerting/Davis-AI-Key-Request-vs-Service-baseline/m-p/116438)) |
| BT-scoped RCA | Davis AI uses Smartscape topology + Service Flow for RCA drill-down. Service Flow can be filtered to specific request types. RCA follows PurePath chains from symptom to root cause. |
| Impact analysis | Davis problems include impact assessment — affected users, affected service methods. Service Flow shows per-service contribution to end-to-end response time. |

**Key takeaway**: Dynatrace's Key Requests + Request Naming Rules + Service Flow is the reference architecture for our BT design. The main difference: Dynatrace defines BTs via naming rules (config-driven), while our design defines BTs from `business-transaction-id` span attributes (data-driven).

#### Datadog Watchdog — Building Blocks Without Formal BT

Datadog has components that could support BT analysis but **no formal BT abstraction**:

| Concept | Datadog implementation |
|---------|----------------------|
| BT definition | None. Uses **Resource** = individual endpoint/operation within a service (e.g., `GET /checkout`). Auto-grouped from traces. Not a cross-service concept. ([docs](https://docs.datadoghq.com/tracing/services/resource_page/)) |
| BTI | Individual trace. No persistent grouping into named transaction types. |
| BT topology | **Trace Queries + Flow Map** — ad-hoc filtering of traces by any span tag, with topology visualization of matching traces. Not a stored/persistent BT topology. ([blog](https://www.datadoghq.com/blog/trace-queries/)) |
| BT-scoped anomaly detection | Watchdog detects anomalies at service AND resource/endpoint level. No cross-service BT-level anomaly detection. |
| BT-scoped RCA | Watchdog RCA operates at **service level** on dependency map. No scoping to a specific transaction type. ([blog](https://www.datadoghq.com/blog/datadog-watchdog-automated-root-cause-analysis/)) |
| Impact analysis | **Watchdog Impact Analysis** connects APM anomalies to RUM pages/views (user-facing). Answers "which pages are affected" rather than "which BTs are affected." ([blog](https://www.datadoghq.com/blog/watchdog-impact-analysis/)) |

**Key takeaway**: Datadog's Trace Queries provide powerful ad-hoc transaction analysis but lack persistent BT topology and BT-scoped RCA. The gap between Datadog and our design is larger than with Dynatrace.

### 7.2 Open-Source Observability Platforms

#### Apache SkyWalking — Endpoint-Level Topology

| Concept | SkyWalking implementation |
|---------|--------------------------|
| BT definition | None. Has **endpoint grouping** — parameterized URI grouping via OpenAPI spec or custom rules (e.g., `/prod/{order-id}`). Per-service concept only. ([docs](https://skywalking.apache.org/docs/main/latest/en/setup/backend/endpoint-grouping-rules/)) |
| BT topology | **Endpoint topology** via GraphQL API (`getEndpointDependencies`). Shows endpoint-level dependencies. Virtual database/cache nodes included. Not a cross-service BT subgraph. ([docs](https://skywalking.apache.org/docs/main/latest/en/api/query-protocol/)) |
| BT-scoped RCA | No RCA capability. |
| BT RED metrics | Per-endpoint RED metrics (rate, latency, success rate). No end-to-end BT metrics. |

#### Coroot — Service-Level Only

| Concept | Coroot implementation |
|---------|----------------------|
| BT definition | None. Operates at **application/service level** only. ([blog](https://coroot.com/blog/engineering/just-define-your-slos-no-other-configuration-is-needed-to-automate-incident-investigation/)) |
| BT topology | Automatic service-level topology discovery via eBPF. No transaction-scoped view. |
| BT-scoped RCA | RCA via correlation of SLO violations with subsystem metrics (CPU, memory, storage, network, DB, logs). Service-level only. |
| BT RED metrics | Per-service SLO (availability 99%, latency <500ms). No per-transaction metrics. ([docs](https://docs.coroot.com/inspections/slo/)) |

### 7.3 Academic/Opensource RCA Algorithms

No academic RCA tool explicitly implements BT-scoped analysis. However, some have **adaptable mechanisms**:

| Tool | BT relevance | Adaptability for BT |
|------|-------------|---------------------|
| **MicroHECL** | Extracts **anomalous subgraph** from full service topology based on anomaly propagation chains. Conceptually similar to BT scoping but driven by anomaly pattern, not by business definition. ([paper](https://www.semanticscholar.org/paper/MicroHECL:-High-Efficient-Root-Cause-Localization-Liu-He/7d8af057590e4057990a3409e2231a31b922ae4c)) | Medium. Subgraph extraction logic could be reused, but needs BT-driven input instead of anomaly-driven. |
| **MicroRCA** | Birch clustering extracts **anomalous subgraph**, then PPR ranks nodes within it. Subgraph is anomaly-driven, not transaction-driven. ([paper](https://inria.hal.science/hal-02441640/file/main.pdf)) | Medium. PPR can run on any subgraph. Feed it BT topology → get BT-scoped ranking. |
| **DoWhy GCM** | Accepts **any user-provided DAG** + metric set. No built-in topology discovery. ([example](https://www.pywhy.org/dowhy/v0.8/example_notebooks/rca_microservice_architecture.html)) | **High**. Most flexible. Provide BT subgraph as DAG + BT-scoped metrics → get BT-scoped Shapley attribution. |
| **RCAEval** | 15+ algorithms benchmarked at service level. Some trace-based methods (TraceRCA, TraceContrast) work with individual trace paths — closest to BTI analysis. ([github](https://github.com/phamquiluan/RCAEval)) | Low-Medium. Algorithms work on provided data, but benchmark infrastructure assumes full topology. |
| **BARO** | Purely statistical (Bayesian change-point). No topology. | Medium. Apply to BT-specific time series instead of service-level time series. |
| **RUN** | Neural Granger temporal causal discovery → PPR ranking. | Medium. Run on BT-scoped metrics → BT-scoped causal graph + ranking. |

### 7.4 Summary: BT Capability Coverage

| Capability | Dynatrace | Datadog | SkyWalking | Coroot | MicroHECL/MicroRCA | DoWhy GCM |
|-----------|-----------|---------|------------|--------|-------------------|-----------|
| BT definition from traces | ✅ Request Naming Rules | ⚠️ Ad-hoc Trace Queries | ❌ | ❌ | ❌ | ❌ |
| Persistent BT topology | ✅ Service Flow | ❌ | ⚠️ Endpoint topology | ❌ | ❌ | ❌ (user provides) |
| BT-scoped anomaly detection | ✅ Key Requests | ⚠️ Per-resource only | ❌ | ❌ | ❌ | ❌ |
| BT-scoped RCA | ✅ Davis AI | ❌ | ❌ | ❌ | ⚠️ Anomalous subgraph | ✅ Any DAG |
| BT impact analysis | ✅ | ⚠️ RUM-based | ❌ | ❌ | ❌ | ⚠️ Shapley % |
| BT RED metrics | ✅ Per-key-request | ⚠️ Per-resource | ⚠️ Per-endpoint | ❌ | ❌ | ❌ |

**Legend**: ✅ Explicit support, ⚠️ Partial/building blocks, ❌ Not supported

### 7.5 Implications for Our Design

1. **Dynatrace is the reference model** for BT lifecycle (definition → topology → anomaly detection → RCA). Our design should mirror the Key Requests + Service Flow pattern, adapted for data-driven BT discovery via span attributes.
2. **DoWhy GCM is the best fit for BT-scoped Causal RCA** — its DAG-agnostic interface allows direct BT subgraph input.
3. **MicroRCA's PPR is adaptable for BT-scoped Graph RCA** — run PPR on BT subgraph instead of full topology.
4. **BT-scoped RCA is a novel contribution in the opensource space** — no existing open-source tool provides this end-to-end. Closest is combining MicroRCA subgraph extraction with DoWhy GCM's flexible DAG input.
5. **BT topology storage is a new component** not present in any open-source candidate. Must be designed from scratch (Section 2 of this document defines the model).
