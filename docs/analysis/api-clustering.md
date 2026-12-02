# API Clustering: Endpoint-Level Granularity for RCA

Architecture placement: **[architecture.md §3.2 API Clustering](../architecture/architecture.md#32-api-clustering)** (Catalog Module).

## Problem Statement

A service exposing N APIs aggregates metrics across all endpoints. When a low-traffic endpoint (1% of total flow) experiences 100% error increase, the service-level error rate rises by only 1% — hidden in noise. This makes it impossible to:

1. **Detect** the anomaly (service-level anomaly detector ignores 1% shift)
2. **Separate** co-temporal failures on different endpoints (two independent root causes appear as one service problem)
3. **Correlate** correctly (service-level metrics mix causal signals from unrelated flows)

**Example from step description:** Gateway serves Site (98% traffic), Checkout (1%), Shopping Cart (1%). Checkout fails due to DB bad index; Cart fails independently. Service-level Gateway metrics show ~2% error increase — below most anomaly thresholds. Both problems are masked and indistinguishable.

**Solution:** Treat each API endpoint (or endpoint group) as a separate entity with its own anomaly detection, correlation, and RCA participation.

## How Candidates Solve This

### Datadog Watchdog

**Approach: Resource-as-Entity**

Datadog introduces the **Resource** abstraction — a specific action within a service, typically an HTTP endpoint or DB query. Each Resource gets independent RED metrics tracked on the [Resource Page](https://docs.datadoghq.com/tracing/services/resource_page/).

- **Anomaly detection granularity:** Watchdog detects anomalies at the endpoint/resource level. Per [Watchdog docs](https://docs.datadoghq.com/watchdog/alerts/): it monitors "elevated error rates on any of your endpoints." Minimum threshold: **0.5 requests/second** per endpoint.
- **URL normalization (Quantization):** The Datadog Agent automatically replaces GUIDs with `{guid}`, numeric IDs (6+ digits) with `{num}`, query parameter values with `{val}`. Alphanumeric path parameters require manual configuration (`DD_TRACE_RESOURCE_URI_FRAGMENT_REGEX`). [Quantization docs](https://docs.datadoghq.com/tracing/troubleshooting/quantization/)
- **Per-endpoint alerting:** APM Monitors can [group by `@resource.name`](https://docs.datadoghq.com/monitors/types/apm/), generating a separate alert per resource. This isolates low-traffic endpoint spikes from high-traffic siblings.

**Limitation:** Endpoints below 0.5 rps are not covered by automatic anomaly detection.

### Dynatrace Davis AI

**Approach: Per-Request Baselining + Key Requests**

Dynatrace treats endpoint granularity as a core capability at two levels:

- **Automatic per-request baselining:** Davis AI [baselines individual requests independently](https://docs.dynatrace.com/docs/discover-dynatrace/platform/davis-ai/anomaly-detection). E.g., it knows `orange.jsf` has 200ms median while `orange-booking-payment.jsf` has 25ms, and alerts if either deviates from its own baseline. This is automatic for all detected endpoints.
- **Key Requests:** Any endpoint can be [manually elevated to a Key Request](https://docs.dynatrace.com/docs/observe/application-observability/services-classic/monitor-key-requests), gaining: dedicated performance trend lines, individual response-time baselines, separate anomaly detection thresholds that **override** service-level thresholds.
- **Endpoint detection:** [Service Detection v2](https://docs.dynatrace.com/docs/observe/application-observability/services/service-detection/service-detection-v2/endpoint-detection-v2) automatically identifies endpoints from span attributes (`span.kind == server`).
- **URL normalization:** Automatic replacement of UUIDs, IPs, IBANs with tokens (e.g., `/users/3fa85f64.../orders` → `/users/{UUID}/orders`). Custom [Request Naming Rules](https://docs.dynatrace.com/docs/observe/application-observability/services/service-detection/service-detection-v1/set-up-request-naming) for regex-based grouping.
- **Error masking protection:** Dual-threshold error detection requires both relative percentage increase AND absolute percentage to be violated. Per-request baselining ensures low-traffic endpoints are monitored independently.

**Reference model:** Dynatrace is the most mature implementation — every endpoint is baselined individually by default, Key Requests add explicit SLO-grade monitoring.

### Apache SkyWalking

**Approach: Endpoint as First-Class Scope**

SkyWalking treats Endpoint as a [first-class scope](https://skywalking.apache.org/docs/main/v8.5.0/en/concepts-and-designs/scope-definitions/) alongside Service and ServiceInstance:

- **Per-endpoint metrics:** `endpoint_cpm`, `endpoint_resp_time`, `endpoint_sla` tracked by default. Custom metrics definable via [OAL](https://skywalking.apache.org/docs/main/next/en/concepts-and-designs/oal/).
- **Auto-detection:** Endpoints identified from EntrySpan operation name in traces. No manual registration. [Overview docs](https://skywalking.apache.org/docs/main/v9.4.0/en/concepts-and-designs/overview/)
- **Endpoint grouping:** Via [OpenAPI definition files or custom grouping rules](https://skywalking.apache.org/docs/main/next/en/setup/backend/endpoint-grouping-rules/). Priority: exact paths → fewest variables → longest path.
- **Endpoint-level topology:** Since [v8.1](https://skywalking.apache.org/blog/2020-08-03-skywalking8-1-release/), auto-detects endpoint dependencies using STAM (Service Topology Auto-Mapping). Exposed via `getEndpointDependencies` GraphQL query.
- **Endpoint-level alerting:** Alarm rules in `alarm-settings.yml` can target Endpoint scope using MQE expressions. Since [v10.2.0](https://skywalking.apache.org/blog/2025-02-24-improving-alert-accuracy-with-dynamic-baselines/), ML-based baseline anomaly detection is supported at endpoint level.

**Strength:** Full endpoint-level pipeline (metrics → topology → alerting). Weakest at RCA — no causal/graph RCA algorithm at endpoint level.

### Coroot

**Approach: Endpoint Visibility via Tracing**

Coroot provides endpoint-level metrics but operates RCA at service level:

- **Per-endpoint RED metrics:** Tracked via distributed tracing (eBPF + OpenTelemetry). [HeatMap charts](https://coroot.com/blog/product-updates/coroot-v1-0-revolutionizing-distributed-tracing-analysis/) show per-endpoint latency and error distributions.
- **Endpoint discovery:** [`coroot-node-agent`](https://github.com/coroot/coroot-node-agent) uses eBPF to auto-instrument HTTP, Postgres, MySQL, Redis, MongoDB by hooking syscalls. Richer endpoint names require OpenTelemetry SDK.
- **No built-in URL normalization:** eBPF agent captures raw paths. Normalization depends on OTel SDK instrumentation (`http.route` attribute) or Collector-level OTTL transforms.
- **Topology:** [Service-level only](https://coroot.com/blog/engineering/building-a-service-map-using-ebpf/) (eBPF TCP connections via conntrack). No endpoint-level dependency graph.
- **SLOs:** [Service-level](https://docs.coroot.com/alerting/slo-monitoring/) (99% availability, 99% <500ms). Not configurable per endpoint natively.

**Gap:** Endpoint visibility exists (via tracing) but topology, SLOs, and anomaly detection remain service-scoped.

### Academic RCA Systems

**Finding: Nearly all academic RCA operates at service level.**

| System | Input granularity | Output granularity | Endpoint handling |
|--------|------------------|--------------------|-------------------|
| **MicroHECL** | Service call graph | Service ranking | None. Nodes = services. [arXiv:2103.01782](https://arxiv.org/abs/2103.01782) |
| **MicroRCA** | Service + host graph | Service ranking | None. All traffic aggregated per service. [HAL/Inria](https://inria.hal.science/hal-02441640/file/main.pdf) |
| **TraceRCA** | Span-level (endpoint-aware) | **Service ranking** | Span data used as evidence but aggregated to service level. [GitHub](https://github.com/NetManAIOps/TraceRCA) |
| **RCAEval** (15 methods) | Varies | Service or metric level | "Fine-grained" = which metric, not which endpoint. [arXiv:2412.17015](https://arxiv.org/abs/2412.17015) |
| **BARO** | Time-series | Metric ranking | Metric-level, agnostic to endpoint vs service |
| **DoWhy GCM** | User-provided DAG + metrics | Node ranking | Agnostic — works on any DAG. Endpoint nodes possible if provided |

**Key gap:** Endpoint-level RCA is underexplored in academic literature. The [LO2 dataset](https://arxiv.org/abs/2504.12067) (PROMISE 2025) is one of few providing API-level anomaly ground truth.

## URL Normalization Approaches

Treating each raw URL as a separate entity causes cardinality explosion (`/users/123`, `/users/456` → thousands of "endpoints"). Normalization groups them into endpoint templates.

| Approach | Mechanism | Auto/Manual | Example |
|----------|-----------|-------------|---------|
| **Framework `http.route`** | Web framework provides parameterized route template | Auto (if OTel SDK instrumented) | `/users/{id}/orders` |
| **Regex replacement** | Agent/Collector replaces UUIDs, numeric IDs | Auto (common patterns) + Manual (custom) | `/users/{uuid}/orders/{num}` |
| **OpenAPI schema** | Match paths against OpenAPI spec | Manual (spec must exist) | Exact match to spec paths |
| **Trie-based router** | Hierarchical segment matching; variable segments detected by diversity | Auto | `/users/:id` (many distinct values at position 2 → variable) |
| **OTTL transform** | OpenTelemetry Collector transform processor with regex | Manual config, auto execution | `replace_pattern(attributes["url.path"], "/users/[0-9]+", "/users/{id}")` |

**For PoC:** OTel `http.route` semantic convention is the primary source. Regex-based OTTL transform in Collector as fallback for eBPF-captured spans without route templates.

## Implications for Our RCA Pipeline

### Where Endpoint Clustering Fits

Endpoint clustering is **not an RCA algorithm** — it is a **data preprocessing step** that changes the entity model from services to endpoints. Every downstream component benefits:

| Pipeline stage | Without endpoint clustering | With endpoint clustering |
|---------------|---------------------------|------------------------|
| **Anomaly detection** | Service-level: 1% error rise hidden | Endpoint-level: 100% error rise on `/checkout` detected |
| **Story construction** | Two problems merged into one Story (same service, close in time) | Two separate Stories (different endpoints, different anomaly patterns) |
| **Graph topology** | GW → CH is one edge | GW:`/checkout` → CH:`/process` and GW:`/cart` → CA:`/add` are separate edges |
| **PPR** | Visits spread across all GW traffic | Visits focused on affected endpoint subgraph |
| **Causal model** | Mixed signal: CH and CA anomalies conflated | Clean signal: separate causal chains per endpoint |
| **BT scoping** | BT = service subgraph | BT = endpoint subgraph (tighter, more precise) |

### Entity Model Change

```plantuml
@startuml
title Entity Model: Service-Level vs Endpoint-Level

skinparam rectangle {
  BackgroundColor #DDDDFF
  BorderColor #333366
}

rectangle "Service-Level Entity Model" {
  rectangle "GW\n(all traffic)" as GW1
  rectangle "CH" as CH1
  rectangle "CA" as CA1
  GW1 --> CH1
  GW1 --> CA1
}

rectangle "Endpoint-Level Entity Model" {
  rectangle "GW:/checkout\n(1% traffic)" as GWC
  rectangle "GW:/cart\n(1% traffic)" as GWA
  rectangle "GW:/site\n(98% traffic)" as GWS
  rectangle "CH:/process" as CHP
  rectangle "CA:/add" as CAA
  GWC --> CHP
  GWA --> CAA
}

@enduml
```

### How to Build Endpoint-Level Topology

The endpoint-level topology is derived from **distributed traces**, not from service discovery:

1. **Trace spans carry endpoint identity.** Each span has an operation name (e.g., `GET /checkout`) derived from `http.route` or equivalent.
2. **Parent-child span relationships encode endpoint-to-endpoint edges.** If span A (`GW: GET /checkout`) calls span B (`CH: POST /process`), the edge is `GW:/checkout → CH:/process`.
3. **Aggregation over trace window** produces the endpoint-level call graph with call counts and latency distributions per edge.

This is exactly what SkyWalking STAM does (since v8.1) and what Dynatrace Service Detection v2 does. Both derive endpoint topology from traces.

**For PoC:** Since we generate synthetic traces, we control operation names. Each trace span includes the endpoint template. Topology builder extracts endpoint-level edges from parent→child span pairs.

## Evaluation Table

| Candidate | Endpoint detection | URL normalization | Endpoint-level anomaly detection | Endpoint-level topology | Endpoint-level RCA |
|-----------|--------------------|-------------------|----------------------------------|------------------------|--------------------|
| **Dynatrace** | Auto (SDv2) | Auto (UUID, IP, IBAN) + custom rules | Yes (per-request baselining + Key Requests) | Yes (Service Flow) | Yes (Davis on Key Requests) |
| **Datadog** | Auto (Resource) | Auto (quantization: GUID, num) + manual regex | Yes (Watchdog per-resource, min 0.5 rps) | Partial (Resource page, no endpoint topology map) | Yes (Watchdog Stories per-resource) |
| **SkyWalking** | Auto (EntrySpan) | OpenAPI + custom rules | Yes (endpoint scope alerting + ML baselines v10.2) | Yes (STAM, `getEndpointDependencies`) | No (no RCA algorithm) |
| **Coroot** | Auto (eBPF + OTel) | No (depends on OTel SDK / Collector) | No (service-level SLOs only) | No (service-level TCP map) | No |
| **MicroHECL** | No | N/A | No (service-level) | No (service call graph) | No (service-level) |
| **MicroRCA** | No | N/A | No (service-level) | No (service + host graph) | No (service-level) |
| **TraceRCA** | Yes (span-level input) | N/A | Partial (span anomaly detection) | Partial (trace structure) | No (output = service ranking) |
| **DoWhy GCM** | Agnostic | N/A | Agnostic (accepts any metric) | Agnostic (accepts any DAG) | Yes (if given endpoint DAG + metrics) |
| **BARO** | Agnostic | N/A | Agnostic (accepts any time-series) | N/A (no graph) | Yes (if given endpoint metrics) |

### Key Findings

1. **Commercial tools solve this well.** Dynatrace (per-request baselining) and Datadog (Resource + Watchdog) treat endpoints as first-class monitored entities with independent anomaly detection. Dynatrace is the reference model.
2. **SkyWalking is the strongest open-source option** for endpoint-level monitoring: first-class endpoint scope, auto-detection from traces, endpoint topology (STAM), endpoint alerting. Missing only the RCA algorithm.
3. **Academic RCA systems ignore endpoint granularity.** All produce service-level rankings. This is a gap our PoC addresses.
4. **Algorithm-agnostic tools (DoWhy, BARO) work at any granularity** — they accept whatever graph/metrics are provided. Endpoint-level RCA requires endpoint-level inputs, not algorithm changes.
5. **URL normalization is a prerequisite.** Without it, cardinality explosion makes metrics meaningless. `http.route` from OTel instrumentation is the primary mechanism; regex-based OTTL transform is the fallback.
6. **Endpoint topology comes from traces.** Parent→child span relationships encode endpoint-to-endpoint dependencies. This is trace-derived, not configuration-based.
