# Advanced Metrics Discovery from Tracing

<!-- TOC -->
* [Advanced Metrics Discovery from Tracing](#advanced-metrics-discovery-from-tracing)
  * [1. Problem Statement](#1-problem-statement)
  * [2. OpenTelemetry Baseline](#2-opentelemetry-baseline)
    * [2.1 SpanKind semantics](#21-spankind-semantics)
    * [2.2 Client vs. Server HTTP metric conventions](#22-client-vs-server-http-metric-conventions)
    * [2.3 What OTel guarantees vs. leaves open](#23-what-otel-guarantees-vs-leaves-open)
  * [3. How Datadog Discovers Metrics from Traces](#3-how-datadog-discovers-metrics-from-traces)
    * [3.1 Resource: identity and storage](#31-resource-identity-and-storage)
    * [3.2 Client/server split and inferred services](#32-clientserver-split-and-inferred-services)
    * [3.3 Missing-side handling](#33-missing-side-handling)
    * [3.4 Resource and multiple transaction contexts](#34-resource-and-multiple-transaction-contexts)
  * [4. How Dynatrace Discovers Metrics from Traces](#4-how-dynatrace-discovers-metrics-from-traces)
    * [4.1 Three distinct concepts: endpoint, request name, key request](#41-three-distinct-concepts-endpoint-request-name-key-request)
    * [4.2 Client and server metric series](#42-client-and-server-metric-series)
    * [4.3 Missing-side handling](#43-missing-side-handling)
    * [4.4 SERVICE_METHOD and multiple transaction types](#44-service_method-and-multiple-transaction-types)
  * [5. Side-by-side summary (Datadog, Dynatrace)](#5-side-by-side-summary-datadog-dynatrace)
  * [6. Wider Industry Practice — Validation](#6-wider-industry-practice--validation)
    * [6.1 OTel Collector `servicegraph` connector — the canonical reference](#61-otel-collector-servicegraph-connector--the-canonical-reference)
    * [6.2 OTel Collector `spanmetrics` connector](#62-otel-collector-spanmetrics-connector)
    * [6.3 Grafana Tempo metrics-generator](#63-grafana-tempo-metrics-generator)
    * [6.4 Pinpoint — explicit dual storage predates OTel](#64-pinpoint--explicit-dual-storage-predates-otel)
    * [6.5 Elastic APM — transactions vs. spans, destination.service](#65-elastic-apm--transactions-vs-spans-destinationservice)
    * [6.6 SkyWalking, SigNoz, Coroot](#66-skywalking-signoz-coroot)
    * [6.7 Synthesis](#67-synthesis)
  * [7. Gaps in Our Current Design](#7-gaps-in-our-current-design)
  * [8. Proposed Direction](#8-proposed-direction)
    * [8.1 Two catalog entities: ServiceEndpoint and ServicePeer](#81-two-catalog-entities-serviceendpoint-and-servicepeer)
    * [8.2 Absent-side handling: InferredService and quality flag](#82-absent-side-handling-inferredservice-and-quality-flag)
    * [8.3 ServiceEndpoint ↔ BT multiplicity](#83-serviceendpoint--bt-multiplicity)
    * [8.4 Pairing and synthesis: from two raw events to one edge signal](#84-pairing-and-synthesis-from-two-raw-events-to-one-edge-signal)
    * [8.5 Impact on Story Builder](#85-impact-on-story-builder)
    * [8.6 Impact on Graph RCA (PPR)](#86-impact-on-graph-rca-ppr)
    * [8.7 Impact on Causal RCA (DoWhy GCM / Shapley)](#87-impact-on-causal-rca-dowhy-gcm--shapley)
    * [8.8 Cardinality and storage impact](#88-cardinality-and-storage-impact)
  * [9. Open Questions](#9-open-questions)
<!-- TOC -->

## 1. Problem Statement

Our RCA design (see [rca-design.md](../root-cause-analysis/rca-design.md), [data-model.md](../observability-catalog/data-model/data-model.md)) assumes one RED metric series per API. OpenTelemetry produces **two spans per call** — a `CLIENT` span on the caller, a `SERVER` span on the callee — both describing the same logical call but from different perspectives ([OTel SpanKind](https://opentelemetry.io/docs/specs/otel/trace/api/#spankind)). Four unresolved questions follow:

1. **Dual perspective** — the client and server observations of the same call can diverge (e.g., network error: client times out, server never sees the request). How should RED metrics, anomaly detection, Story construction, and RCA handle two sources of truth?
2. **Absent side** — one span may be missing: external third-party (no server span), untraced caller (no client span), async messaging (untraced consumer). How do we keep the pipeline consistent?
3. **Resource / Endpoint grounding** — Datadog's `Resource` and Dynatrace's `SERVICE_METHOD` are the vendor equivalents of our `ServerAPI`. What are their precise discovery, identity, and storage semantics, and does our model match?
4. **Multi-BT participation** — one API (e.g., `POST /checkout`) can participate in multiple business transactions. Do vendors decompose its metrics per BT, or do they keep a single series?

This document answers each question with vendor evidence, then proposes a direction for our model.

**Terminology note (applies from §7 onward).** Per user decision, our catalog will carry **two** API entities instead of one, mirroring Datadog's per-service Resource (a service has both inbound Resources and outbound Resources pointing at peers). We rename accordingly:

| Old | New | Perspective |
|---|---|---|
| `ServerAPI` | **`ServiceEndpoint`** | server-side — calls a service accepts |
| `ClientAPI` (proposed) | **`ServicePeer`** | client-side — outbound call a service makes to a peer |

Architecture changes (data-model, rca-design, catalog-and-telemetry, api-clustering, glossary) are deferred until the direction in §7 is approved.

## 2. OpenTelemetry Baseline

### 2.1 SpanKind semantics

OTel defines five SpanKind values ([OTel Trace API — SpanKind](https://opentelemetry.io/docs/specs/otel/trace/api/#spankind)):

| Kind | Meaning (quoted) |
|---|---|
| `CLIENT` | "the span describes a request to a remote service where the client awaits a response" |
| `SERVER` | "the span covers server-side handling of a remote request while the client awaits a response" |
| `PRODUCER` | "the span describes the initiation or scheduling of a local or remote operation. This initiating span often ends before the correlated CONSUMER span" |
| `CONSUMER` | "the span represents the processing of an operation initiated by a producer, where the producer does not wait for the outcome" |
| `INTERNAL` | "the span represents an internal operation within an application" |

A `CLIENT` span's SpanContext is propagated to the remote service and "usually becomes a parent of a remote SERVER span" ([OTel Trace API — SpanKind](https://opentelemetry.io/docs/specs/otel/trace/api/#spankind)). A single logical call therefore produces a **parent/child span pair** with matching trace-id but different span-ids and different SpanKind.

### 2.2 Client vs. Server HTTP metric conventions

OTel HTTP semantic conventions define **separate metric families per side** by design ([OTel HTTP metrics](https://opentelemetry.io/docs/specs/semconv/http/http-metrics/)):

| Metric | Side | Unit | Stability |
|---|---|---|---|
| `http.server.request.duration` | server | s | Stable |
| `http.server.active_requests` | server | {request} | Development |
| `http.server.request.body.size` | server | By | Development |
| `http.server.response.body.size` | server | By | Development |
| `http.client.request.duration` | client | s | Stable |
| `http.client.active_requests` | client | {request} | Development |
| `http.client.open_connections` | client | {connection} | Development |
| `http.client.connection.duration` | client | s | Development |

Server-side required attributes include `http.route` (parameterized path template) and `http.response.status_code`. Client-side required attributes include `server.address` and `server.port` (the remote side the client dials) ([OTel HTTP metrics](https://opentelemetry.io/docs/specs/semconv/http/http-metrics/)).

### 2.3 What OTel guarantees vs. leaves open

**Guaranteed:** Per-side metric streams exist with distinct names. Client metrics are keyed by the remote address; server metrics are keyed by the local route. A client span and its server counterpart share `trace.id` and have parent-child relationship, so a backend can correlate them.

**Open:** OTel does not define how a backend should *reconcile* divergent client/server observations of the same call, how to account for **absent-side** cases, or how to cluster raw URL paths into a stable endpoint identity when `http.route` is missing. Each vendor solves this differently. The next two sections capture how.

## 3. How Datadog Discovers Metrics from Traces

### 3.1 Resource: identity and storage

A **Resource** is "a particular domain of a customer application" — for example `GET /productpage`, `ShoppingCartController#checkout`, or a SQL query template ([Datadog APM Glossary](https://docs.datadoghq.com/tracing/glossary/)). The distinction from **Operation** (span name) is that operation is the static span type (`web.request`, `db.query`) while resource is the per-call specificity (method + route, actual query) ([Datadog APM Glossary](https://docs.datadoghq.com/tracing/glossary/)).

Resources are **not** Software Catalog entities. Only `Service` entities appear in the Software Catalog ([Datadog APM Glossary](https://docs.datadoghq.com/tracing/glossary/)); Resources surface as span-attribute aggregations on the Service Page and dedicated Resource Page ([Datadog Resource Page](https://docs.datadoghq.com/tracing/services/resource_page/)). A single composite-identity line for Resource was not found in primary docs; from metric tags ([Datadog Trace Metrics](https://docs.datadoghq.com/tracing/metrics/metrics_namespace/)) the effective key is the combination of `env`, `service`, `resource` (optionally `version`).

URL cardinality is controlled by **Quantization** at the Agent: GUIDs → `{guid}`, six-plus-digit numeric IDs → `{num}`, query-param values → `{val}` ([Datadog Quantization](https://docs.datadoghq.com/tracing/troubleshooting/quantization/)). Quantization rewrites "trace metric names, resource name tags on metrics, and resource and span names for all ingested spans" — i.e., normalization happens **before** metric aggregation.

### 3.2 Client/server split and inferred services

Datadog publishes five `trace.<span_name>.*` metric families: `.hits`, `.hits.by_http_status`, `.errors`, `.apdex`, and the latency histogram `trace.<span_name>` ([Datadog Trace Metrics](https://docs.datadoghq.com/tracing/metrics/metrics_namespace/)). Tags include `env`, `service`, `version`, `resource`, `resource_name`, `http.status_code`, `rpc.grpc.status_code`, and host/primary tags.

`span.kind` is **not** listed as a `trace.*` metric tag in the public namespace docs ([Datadog Trace Metrics](https://docs.datadoghq.com/tracing/metrics/metrics_namespace/)) — so the two sides do not produce formally tagged client-vs-server variants at the metric level. What the `apm_config.compute_stats_by_span_kind` flag (default-on since Agent 7.60) *does* drive is **inferred-service discovery** from client/producer spans, not a per-side metric split ([Datadog Inferred Services](https://docs.datadoghq.com/tracing/services/inferred_services/)).

Whether the Service Page separates incoming and outgoing RED panels — and how Datadog behaves when client and server observations of the same call diverge — is **not stated** in primary docs.

### 3.3 Missing-side handling

**Outbound to uninstrumented third-party** (client span only) — Datadog creates an **inferred service** from the client span's `peer.*` attributes using the precedence `peer.service > peer.rpc.service > ...` ([Datadog Inferred Services](https://docs.datadoghq.com/tracing/services/inferred_services/)). Inferred services "appear in the Software Catalog and on service pages tailored by entity type (database, queue, or third-party API)" (same source).

**Async messaging** with untraced consumer — an inferred queue service is created using `peer.messaging.destination > peer.messaging.system`, with provider-specific attributes like `peer.kafka.bootstrap.servers` or `peer.aws.sqs.queue` ([Datadog Inferred Services](https://docs.datadoghq.com/tracing/services/inferred_services/)). Datadog explicitly "never sets `peer.service` for inferred databases and queues" (same source).

**Inbound from untraced caller** (server span only) — the Inferred Services doc covers only outbound (callee) inference. Caller-side inference is **not documented** in primary sources.

### 3.4 Resource and multiple transaction contexts

Datadog has no formal Business Transaction primitive. The closest mechanism is **Trace Queries**, which compose span queries via `&&`, `->` (indirect ancestor), `=>` (direct parent-child) into structural patterns that identify traces ([Datadog Trace Queries](https://docs.datadoghq.com/tracing/trace_explorer/trace_queries/)). Pre-computed per-BT decomposition of a Resource's RED is **not** documented; per-tag breakdown is available through **custom metrics generated from spans** ([Datadog Generate Metrics from Spans](https://docs.datadoghq.com/tracing/trace_pipeline/generate_metrics/)).

A single Resource therefore exists once per `(env, service, resource)`, and business-context decomposition is ad-hoc at query time rather than a first-class catalog relationship.

**Watchdog detection granularity.** Watchdog scans "all services and resources" for anomalies on error rate, latency, and hits, with a minimum of **0.5 rps per endpoint** and at least two weeks of history ([Datadog Watchdog Alerts](https://docs.datadoghq.com/watchdog/alerts/?tab=apm)) — i.e., detection runs per Resource, not only per Service.

## 4. How Dynatrace Discovers Metrics from Traces

### 4.1 Three distinct concepts: endpoint, request name, key request

Three Dynatrace concepts are easily conflated. Differentiating them is essential:

| Concept | What it is | Produces topology node? | Produces metric dimension? | Config/alert scope |
|---|---|---|---|---|
| **Service Detection v2 endpoint** (from `span.kind == server` or `== consumer`) | Auto-detected endpoint that scopes per-endpoint metrics on a Service ([Dynatrace Endpoint Detection v2](https://docs.dynatrace.com/docs/observe/application-observability/services/service-detection/service-detection-v2/endpoint-detection-v2)) | Not stated as automatic SERVICE_METHOD creation for every endpoint | Yes — per-endpoint metrics | Yes (detection rules) |
| **Request Naming Rule** | User-configured rule that groups requests into named types ([Dynatrace Request Naming](https://docs.dynatrace.com/docs/platform-modules/applications-and-microservices/services/service-monitoring-settings/set-up-request-naming)) | Named requests become "independently baselined and monitored" and surface as SERVICE_METHOD via top-X / key-request queue | Yes — request name is a dimension | Yes |
| **Key Request** | Flag/promotion on an existing request name ([Dynatrace Key Requests](https://docs.dynatrace.com/docs/observe/application-observability/services-classic/monitor-key-requests)) | No new entity — guarantees existing SERVICE_METHOD is materialized with its own baseline | Yes — separate `builtin:service.keyRequest.*` metric family | Yes — alerting enabled even below 1% throughput; 5-year retention |

**SERVICE_METHOD entity coverage is bounded.** The Monitored Entities API v2 returns SERVICE_METHOD only for: "(i) Key requests, (ii) top-X requests used for baselining, (iii) requests that have caused a problem" ([Dynatrace Entities API](https://docs.dynatrace.com/docs/dynatrace-api/environment-api/entity-v2/get-entities-list)). SERVICE_METHOD is **not listed** as a Smartscape topology node ([Dynatrace Smartscape — Service](https://docs.dynatrace.com/docs/observe/application-observability/services/services-smartscape)). It is a metric/monitoring dimension, not a graph node.

### 4.2 Client and server metric series

Dynatrace exposes **three distinct request-count series** for the same service ([Dynatrace community — request count metrics](https://community.dynatrace.com/t5/Open-Q-A/difference-Request-count-vs-Request-count-server-vs-Request/td-p/164654)):

| Metric | Side |
|---|---|
| `builtin:service.requestCount.total` | both |
| `builtin:service.requestCount.server` | server-side only |
| `builtin:service.requestCount.client` | client-side only |

Response-time series are similarly split: `builtin:service.response.time` (default) vs. `builtin:service.response.client` (client-side), plus key-request variants ([Dynatrace built-in metrics](https://docs.dynatrace.com/docs/analyze-explore-automate/metrics-classic/built-in-metrics)). The Service detail page exposes incoming vs. outgoing relationships as distinct "calling" / "called by" cards ([Dynatrace Service Analysis](https://docs.dynatrace.com/docs/observe/application-observability/services-classic/service-analysis-new)).

Davis AI's multi-dimensional baselining learns reference values per dimension, including per `service method` and `service method group` ([Dynatrace multi-dimensional baselining](https://docs.dynatrace.com/docs/platform/davis-ai/anomaly-detection/concepts/automated-multidimensional-baselining)). Explicit behaviour under client/server divergence (e.g., network partition) is **not stated** in primary docs.

### 4.3 Missing-side handling

| Case | Representation | Source |
|---|---|---|
| Outbound to uninstrumented 3rd-party | Aggregated by default into a synthetic service **"Requests to public networks"**; can be promoted to a standalone service, which then "appears in Smartscape, Service flow, and elsewhere as a standalone service" | [Dynatrace Monitor 3rd-Party Services](https://docs.dynatrace.com/docs/platform-modules/applications-and-microservices/services/service-monitoring-settings/monitor-3rd-party-services) |
| Outbound alt. | **Opaque services** — detected from client-side only; bound to destination host/port; used for availability-dependency visualisation | [Dynatrace Opaque Web Request rule](https://www.dynatrace.com/support/help/dynatrace-api/configuration-api/service-api/detection-rules/opaque-web-request/put-a-rule) |
| Inbound from untraced caller | Server-side service still generates its server-perspective entity and metrics; upstream simply absent from Smartscape. Explicit placeholder entity not documented | Source not found |
| Async messaging, consumer uninstrumented | OneAgent detects queues only when instrumented clients interact; non-instrumented consumers require a **Custom messaging service** to be materialised | [Dynatrace Message Processing](https://docs.dynatrace.com/docs/observe/application-observability/services/monitor-service-message-processing); [Custom Messaging Services](https://www.dynatrace.com/support/help/how-to-use-dynatrace/services/custom-services/define-messaging-services) |

### 4.4 SERVICE_METHOD and multiple transaction types

Request Naming Rules apply **first-match-wins**: "all requests that match the specified criteria will be named based on the defined naming pattern" ([Dynatrace Request Naming](https://docs.dynatrace.com/docs/platform-modules/applications-and-microservices/services/set-up-request-naming)). A single invocation therefore collapses into exactly one SERVICE_METHOD name.

Business-transaction differentiation is achieved by authoring **multiple naming rules that match different request attributes** (headers, parameters, method arguments) — producing distinct SERVICE_METHOD names per business flow ([Dynatrace Track Business Transactions via Request Naming](https://www.dynatrace.com/news/blog/track-business-transactions-using-advanced-request-naming-rules/)). There is **no per-BT metric dimension** on a single SERVICE_METHOD; the differentiation happens upstream at naming time.

Whether the same underlying endpoint can simultaneously back multiple SERVICE_METHOD entities: **not stated**.

## 5. Side-by-side summary (Datadog, Dynatrace)

| Topic | OTel (convention) | Datadog | Dynatrace |
|---|---|---|---|
| Per-side metric split | Separate `http.client.*` vs. `http.server.*` metric families | Single `trace.<span>.*` namespace; `span.kind` not a formal metric tag | Three series: `requestCount.total`, `.server`, `.client`; response-time split too |
| Endpoint/API entity | Not defined — instrumentation scope | **Resource** = span-attribute aggregation, not a Catalog entity, keyed by `(env, service, resource)` | **SERVICE_METHOD** = monitored entity but bounded coverage (key requests, top-X, problem-causing); not a Smartscape topology node |
| URL normalization | `http.route` attribute if instrumented | Agent Quantization (GUID, numeric, query-val) rewrites span/resource names | Service Detection v2 + Request Naming Rules |
| Missing server side | — | Inferred service from client `peer.*` attributes | "Public networks" aggregate or promoted standalone / "Opaque" service |
| Missing client side | — | Not documented | Not documented |
| Multi-BT per API | — | No BT primitive; ad-hoc via Trace Queries or custom span-metrics | Multiple Request Naming rules → multiple named requests on one endpoint |
| Per-endpoint anomaly detection | — | Watchdog, min 0.5 rps | Davis multi-dimensional baseline; Key Requests alert below 1% throughput |

## 6. Wider Industry Practice — Validation

The Datadog + Dynatrace comparison above is narrow. To address whether our proposed direction (§8) is aligned with the wider market or drifting from it, this section surveys the OTel ecosystem, adjacent OSS tools, and commercial APMs beyond DD/DT. The headline finding: **every mainstream tool that exposes per-edge data keeps client and server as separate series or separate entities**; none collapses to one side by design; none currently surfaces divergence between the two sides as a first-class signal.

### 6.1 OTel Collector `servicegraph` connector — the canonical reference

The `servicegraph` connector is the OTel-endorsed reference implementation for deriving per-edge metrics from spans. It emits six metrics keyed by `(client, server, connection_type)` ([OTel `servicegraphconnector`](https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/main/connector/servicegraphconnector)):

| Metric | Side | Purpose |
|---|---|---|
| `traces_service_graph_request_total` | edge | call count per (client, server) pair |
| `traces_service_graph_request_failed_total` | edge | failures per pair |
| `traces_service_graph_request_server` | **server** | server-side latency histogram |
| `traces_service_graph_request_client` | **client** | client-side latency histogram |
| `traces_service_graph_unpaired_spans_total` | diagnostic | spans that could not be paired within the join window |
| `traces_service_graph_dropped_spans_total` | diagnostic | spans dropped before pairing |

Key observations (all quoted from the connector README):
- **Two separate histograms per edge** (`_client` and `_server`) — the connector explicitly keeps both sides.
- **Custom dimensions receive `client_` and `server_` prefixes** depending on the span origin — side preservation is built into the label model.
- An optional `virtual_node` label "with values of `client` or `server`" marks "which node is the uninstrumented one" — direct analogue of our proposed `metricQuality=server-only / client-only` flag (§8.2).

This is the strongest validator of our direction. The OTel community — whose spec governs the traces our system consumes — has already settled on dual-series + uninstrumented-side marking as the canonical representation.

### 6.2 OTel Collector `spanmetrics` connector

The sibling `spanmetrics` connector produces three metric streams (`Calls`, `Duration`, `Events`) with default dimensions ([OTel `spanmetricsconnector`](https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/main/connector/spanmetricsconnector)):

> "Each metric will have _at least_ the following dimensions because they are common across all spans: `service.name`, `span.name`, **`span.kind`**, `status.code`, `collector.instance.id`."

`span.kind` as a default dimension means every span produces a separate time-series per kind (CLIENT / SERVER / PRODUCER / CONSUMER / INTERNAL). Client and server metrics are **never merged at source**.

### 6.3 Grafana Tempo metrics-generator

Tempo's `metrics-generator` wraps both connectors above and ships with per-edge dual-perspective output as the default configuration ([Grafana Tempo metrics-generator](https://grafana.com/docs/tempo/latest/metrics-generator/)). Anyone running Tempo inherits the same dual model without code changes.

### 6.4 Pinpoint — explicit dual storage predates OTel

Pinpoint (a pre-OTel Java APM) stores edge statistics in three physically separate HBase tables ([Pinpoint `hbase-create.hbase`](https://github.com/pinpoint-apm/pinpoint/blob/master/hbase/scripts/hbase-create.hbase)):

| Table | Perspective |
|---|---|
| `ApplicationMapStatisticsCaller_Ver2` | **outbound** from this application (client-side) |
| `ApplicationMapStatisticsCallee_Ver2` | **inbound** to this application (server-side) |
| `ApplicationMapStatisticsSelf_Ver2` | self-metrics (neither client nor server) |

Evidence that dual-perspective storage is a natural choice even without OTel's span.kind machinery — Pinpoint reached the same conclusion independently.

### 6.5 Elastic APM — transactions vs. spans, destination.service

Elastic APM's data model maps OTel SpanKind to two document types ([Elastic APM data model — spans](https://www.elastic.co/guide/en/observability/current/apm-data-model-spans.html)):

| OTel SpanKind | Elastic entity | Perspective |
|---|---|---|
| `SERVER`, `CONSUMER` | **transaction** (root span) | server |
| `CLIENT`, `PRODUCER`, `INTERNAL` | **span** (child) | client |

Client spans carry a `destination.service` block (`name`, `resource`, `type`) identifying the remote peer — direct parallel of Datadog's `peer.*` attributes and our proposed `ServicePeer` identity. This is the closest commercial equivalent of our `ServiceEndpoint`+`ServicePeer` split: Elastic splits client and server into two distinct entity types *in storage*, not merely as tags.

### 6.6 SkyWalking, SigNoz, Coroot

- **SkyWalking** — categorises probes into `EntrySpan` (server side) and `ExitSpan` (client side) ([SkyWalking Probe Introduction](https://skywalking.apache.org/docs/main/latest/en/concepts-and-designs/probe-introduction/)). Metric aggregation leans server-side on the service page, but the trace model keeps the two categories distinct.
- **SigNoz** — built on top of the OTel Collector connectors described in §6.1–6.2 ([SigNoz docs](https://signoz.io/docs/)). Inherits dual-perspective semantics by construction.
- **Coroot** — eBPF-based, collects client-side metrics only for uninstrumented workloads ([Coroot architecture](https://coroot.com/docs/architecture/)). The one surveyed tool that collapses to a single side — and it does so by instrumentation constraint, not design preference.

### 6.7 Synthesis

Tool-by-tool position on the "client/server metrics" question:

| Tool | Category | Per-side metrics kept separate? | Per-edge dual storage? | Closest analogue to our model |
|---|---|---|---|---|
| OTel Collector `servicegraph` | OSS / spec | Yes — `_client`/`_server` histograms | Yes — one row per edge | `ServiceEndpoint` ↔ `ServicePeer` edge + `virtual_node` ≡ InferredService |
| OTel Collector `spanmetrics` | OSS / spec | Yes — `span.kind` default dim | No — per-span series | Dual series by construction |
| Grafana Tempo | OSS | Yes (via the two connectors) | Yes | Matches `servicegraph` |
| Pinpoint | OSS | Yes — separate HBase tables | Yes — Caller/Callee tables | Closest OSS precedent for dual entities |
| SkyWalking | OSS | Yes — Entry/Exit probe category | Partial | Entry ≈ ServiceEndpoint, Exit ≈ ServicePeer |
| SigNoz | OSS | Yes (inherits OTel) | Yes | Matches `servicegraph` |
| Coroot | OSS | Client-only (eBPF constraint) | N/A | n/a (single-sided by necessity) |
| Datadog | Commercial | Partial — Resource per service; `span.kind` not formal metric tag | Yes — outbound vs. inbound Resources | Inferred Services ≡ InferredService |
| Dynatrace | Commercial | Yes — `requestCount.server`/`.client` | Partial — bounded SERVICE_METHOD | Opaque/Public-networks services ≡ InferredService |
| Elastic APM | Commercial | Yes — transaction vs. span | Yes — two document types | **Closest commercial mirror of our design** |

Conclusions:

1. **Dual-perspective storage is the mainstream default**, not an outlier. Every tool with per-edge data preserves both sides; the only single-sided case is an instrumentation-technology constraint (Coroot/eBPF), not a modelling choice.
2. **Our proposed `ServiceEndpoint` + `ServicePeer` split aligns with the OTel-endorsed reference implementation** (`servicegraph` connector) and has the strongest commercial precedent in Elastic APM. The direction is not drift.
3. **Divergence-as-first-class-signal is market whitespace.** Every surveyed tool *stores* both sides but none *surfaces* the gap between them as an automated root-cause signal. The closest any tool comes is the `virtual_node` / "Opaque service" concept, which flags an uninstrumented side but does not detect divergence when both sides are present. The pairing-and-synthesis stage in §8.4 (especially `EdgeDivergenceAnomaly`) is novel added value built on top of an industry-standard storage model — not drift from industry, but a gap the industry hasn't filled.

## 7. Gaps in Our Current Design

| Current design element | Gap exposed by §§3–4 |
|---|---|
| `ServerAPI` as single entity with one RED metric series ([data-model.md](../observability-catalog/data-model/data-model.md)) | Models only the server perspective. OTel guarantees two separate metric streams per call; Datadog's Resource lives on **both** caller and callee services; Dynatrace exposes `requestCount.client` and `requestCount.server` as distinct series. We need a client-side peer entity too. |
| Naming — `ServerAPI` implies "API on the server side only" | Ambiguous when the catalog needs both sides. Rename to `ServiceEndpoint` (server) and introduce `ServicePeer` (client) removes the ambiguity. |
| "RED metrics are produced from traces upon ServerAPIs" ([step.1.12](../../plan/step.1.12.catalog-and-telemetry-module.md)) | Ambiguous on which span (client or server) feeds the metric and what happens when they disagree. Must be restated per perspective. |
| URL normalization to build ServerAPI ([api-clustering.md](api-clustering.md)) | Matches vendor behaviour on the server side, but normalization of client-side peer targets (what URL the caller dialed) is not covered. |
| BT ↔ Service relationship ([business-transactions.md](business-transactions.md)) | BT is modelled per Service, not per endpoint. Dynatrace differentiates BT at **request-name** (endpoint-level) granularity; our model should decide whether BT attaches to Service, ServiceEndpoint, or both. |
| No concept of "inferred service" / opaque peer | External third-party calls and untraced queues have no place in our catalog. Datadog and Dynatrace both materialise them. |
| No concept of absent-side or single-perspective metric quality | Anomaly detection and correlation will silently treat a single-sided metric as equivalent to a dual-sided one. |
| Anomaly pipeline assumes one event per (metric, entity) tuple | With dual perspectives, every call produces up to **two anomaly events** per underlying problem. The pipeline has no dedup/pairing stage. |

The endpoint-clustering design in `api-clustering.md` and the three-layer RCA pipeline in `rca-design.md` remain correct. The gaps are localized to **metric identity** and **entity inventory**, not algorithm choice.

## 8. Proposed Direction

### 8.1 Two catalog entities: ServiceEndpoint and ServicePeer

Aligned with Datadog's Resource model — where a service owns inbound Resources (server spans) and outbound Resources that point at its peers (client spans) — our catalog carries two API-level entities, each a first-class citizen of the Service layer:

| Entity | Perspective | Owned by | Identity | Metric source |
|---|---|---|---|---|
| **`ServiceEndpoint`** | server | the callee Service | `(env, service, route)` where `route` comes from `http.route` or URL normalization | `SERVER` spans arriving at this endpoint |
| **`ServicePeer`** | client | the caller Service | `(env, callerService, targetService, targetRoute)` | `CLIENT` spans the caller emits toward the target |

Key relationships (to be formalised in `data-model.md` later):
- `Service 1 --o 0..* ServiceEndpoint` — a service exposes zero or more endpoints.
- `Service 1 --o 0..* ServicePeer` — a service calls zero or more peers.
- `ServicePeer 0..* --> 0..1 ServiceEndpoint` — each peer points at the endpoint it consumes, when the callee is instrumented; null when the peer is an `InferredService`.

**Why two entities instead of two perspectives on one entity?**

- **Ownership differs.** The endpoint is the callee's entity; the peer is the caller's entity. They have different lifecycles (a service keeps its endpoints after its callers disappear; it keeps its peers after a callee goes down).
- **Cardinality differs.** One endpoint can be consumed by N callers — each caller has its own `ServicePeer`, but there is only one `ServiceEndpoint`. Modelling both as perspectives on a single entity either loses per-caller granularity or bloats one entity with N metric streams.
- **BT attachment.** A BT traverses `ServicePeer` → `ServiceEndpoint` → next `ServicePeer` … — the pair forms the edge, not the node. Keeping them as distinct catalog entities makes BT-as-path natural.
- **Vendor alignment.** Datadog's Resource already works this way: a caller service's outbound Resources are separate from the callee service's inbound Resources; they are linked by dependency edges, not merged into one entity ([Datadog Inferred Services](https://docs.datadoghq.com/tracing/services/inferred_services/)).

Every A→B call materialises **one `ServicePeer` on A** (keyed by the target) and **one `ServiceEndpoint` on B** (keyed by the route). Each carries its own RED metric series; the two are explicitly linked in the catalog.

### 8.2 Absent-side handling: InferredService and quality flag

`ServicePeer` exists whenever a CLIENT span is emitted, regardless of whether a paired SERVER span was captured. When no matching SERVER span is seen within a join window, the peer's target is an **`InferredService`** — a flat entity with `host`, `port`, optional `peer.service`, `peer.messaging.destination`, `peer.db.name`. It lives in the Service layer parallel to `Service` and is the direct equivalent of Datadog's inferred services ([Datadog Inferred Services](https://docs.datadoghq.com/tracing/services/inferred_services/)) and Dynatrace's opaque / public-networks services ([Dynatrace Monitor 3rd-Party Services](https://docs.dynatrace.com/docs/platform-modules/applications-and-microservices/services/service-monitoring-settings/monitor-3rd-party-services)).

A `metricQuality` attribute is added to every edge (peer + endpoint pair):

| `metricQuality` | Condition | Downstream behaviour |
|---|---|---|
| `both` | `ServicePeer` and paired `ServiceEndpoint` both present | Detection runs on both; pairing reconciles them (§8.4). |
| `server-only` | `ServiceEndpoint` exists but no matching `ServicePeer` | Untraced caller. Detection runs only on the endpoint; Story seed tagged `confidence=server-only`. |
| `client-only` | `ServicePeer` exists but no `ServiceEndpoint` | Target is an `InferredService`. Detection runs only on the peer; Graph/Causal treat the target as exogenous. |

### 8.3 ServiceEndpoint ↔ BT multiplicity

Our `business-transactions.md` models BT participation at Service level. Vendors differentiate at endpoint / request-name level:
- Dynatrace: each Request Naming rule produces a distinct named request; Key Requests baseline each separately ([Dynatrace Request Naming](https://docs.dynatrace.com/docs/platform-modules/applications-and-microservices/services/service-monitoring-settings/set-up-request-naming)).
- Datadog: no native BT, so no precedent.

Propose: promote BT participation to **ServiceEndpoint ↔ BT**, multi-valued (0..N). BT-scoped metrics become `(serviceEndpoint, bt)`-dimensioned. The BT subgraph becomes a walk over `ServicePeer → ServiceEndpoint → ServicePeer → …`, i.e., the BT becomes an **edge-sequence**, not a service-sequence.

This is the minimal change that preserves the existing BT-scoped RCA algorithm in [rca-design.md](../root-cause-analysis/rca-design.md); the BT subgraph simply uses endpoint/peer nodes instead of service nodes.

### 8.4 Pairing and synthesis: from two raw events to one edge signal

For every A→B call our pipeline now has four metric streams and two anomaly-detection runs:
- RED on `ServicePeer[A→B]` (client perspective).
- RED on `ServiceEndpoint[B/route]` (server perspective).
- Independent detection on each → up to two raw anomaly events per underlying problem.

Three canonical situations:

| Situation | `ServicePeer[A→B]` anomaly? | `ServiceEndpoint[B/route]` anomaly? | Interpretation |
|---|---|---|---|
| **Congruent** | Yes — matching severity & direction | Yes — matching severity & direction | Real degradation on B's endpoint. Both sides observe it. Must not be double-counted. |
| **Client-excess** | Yes (higher latency, errors) | No, or much smaller | Gap is between the two — network, TLS, resolver, A's connection pool, proxy. Localizes outside B. |
| **Server-excess** | No / slight | Yes | Rare. Often a measurement-window artefact or long post-response teardown on B. |

**Three pipeline options:**

| Option | Where pairing happens | Story Builder sees | Pros | Cons |
|---|---|---|---|---|
| **P1 — pair-merge in Story Builder** | Inside Story Builder via a tuned similarity function | Raw per-perspective events | No new pipeline stage | Couples Story Builder to edge semantics; risk of pair-partner events not clustering if `sim_time` fails. |
| **P2 — pre-synthesis stage** (recommended) | A new stage between Detection and Story Builder | Synthesized **edge events** (congruent) and **divergence events** (client-excess / server-excess) | Story Builder unchanged; divergence becomes a first-class signal; matches how Datadog presents one Resource view per call even with both sides captured | One new stage to build and test |
| **P3 — no synthesis, independent events** | Nowhere | Raw per-perspective events | Simplest | Likely to split one incident into two Stories, or mask divergence inside one Story with congruent partners. |

**Recommendation: P2.** Synthesis rules (compact form):

- **Pairing key** = `(callerService, targetService, targetRoute)` within a join window `Δ_pair = 60 s`.
- **Congruent** if both events present AND `|sev_peer − sev_endpoint| ≤ ε_sev` AND `sign_peer == sign_endpoint`. Emit one `EdgeAnomaly` with `severity = max(sev_peer, sev_endpoint)`.
- **Client-excess** if `sev_peer − sev_endpoint > ε_sev`. Emit `EdgeDivergenceAnomaly(kind=client-excess)`. This is the signal "problem is on the wire between A and B", with strong localization value.
- **Server-excess** (rare) — emit `EdgeDivergenceAnomaly(kind=server-excess)`.
- **Unpaired** (only one side arrives within `Δ_pair`) — emit a `SinglePerspectiveAnomaly` tagged with `metricQuality`.

All synthesized events carry: `edge = (callerService, targetService, targetRoute)`, `serverEndpoint`, `servicePeer`, `severity`, `kind`, `sourceSpans`. Story Builder's input is this synthesized stream.

### 8.5 Impact on Story Builder

The impact depends on the pairing choice from §8.4. Under the recommended P2:

**Unchanged:**
- Similarity function structure (`sim = w_time·sim_time + w_topo·sim_topo + w_tags·sim_tags + w_metric·sim_metric`) ([rca-design.md](../root-cause-analysis/rca-design.md) §Anomaly similarity function).
- Online clustering algorithm and threshold θ.
- Change-event attachment.

**Changed / added:**
- `sim_topo` definition — graph distance is now measured on an edge-aware topology. Two `EdgeAnomaly`s on the same edge have `sim_topo = 1.0`. Two on adjacent edges (share an endpoint) have `sim_topo ≈ 0.5`. This replaces the node-only distance metric.
- **Divergence-seed rule** — an `EdgeDivergenceAnomaly` is a **stronger Story seed** than a congruent `EdgeAnomaly` because it already carries localization ("problem is on the wire between A and B"). When a Story contains only divergence events, the RCA verdict's root cause can be pre-set to "network/infra between A and B" before Graph/Causal runs.
- **Impact field extension** — Story Impact now enumerates affected `ServiceEndpoint`s (callee-side incident) AND affected `ServicePeer`s (caller-side observation). One edge-anomaly affects both.
- **Debounce** — the current 2-consecutive-events debounce happens per-event. With synthesis, debounce moves **before** synthesis, independently on peer and endpoint streams, so a flapping metric on one side doesn't generate paired divergence events.

Under P1/P3 (not recommended), more changes are required: `sim_topo` must treat peer and paired endpoint as distance zero; `sim_metric` must recognise that `client_lat` and `server_lat` are the same metric viewed from two sides; `w_topo` may need to rise from 0.3 to 0.4 to force pair-partner clustering. P2 avoids all of this.

**Expected Story count change.** Without synthesis, every congruent edge problem risked producing two parallel Stories, one per perspective. With P2, Story count is **the same** as today's single-perspective design; additional Stories appear only when divergence events occur (new incident type, not duplication).

### 8.6 Impact on Graph RCA (PPR)

Topology redefinition:
- **Before** — nodes are Services; edge A→B is one topology edge with one correlation value.
- **After** — nodes are `Service ∪ ServiceEndpoint ∪ InferredService`. Each A→B call produces two topology edges: `A ─(owns)─ ServicePeer[A→B]` and `ServicePeer[A→B] ─(calls)─ ServiceEndpoint[B/route]`. `ServiceEndpoint` is owned by B via `B ─(owns)─ ServiceEndpoint[B/route]`.

Two modelling options for PPR:

| Option | Node set for PPR | Edge weights | Pros | Cons |
|---|---|---|---|---|
| **G1 — dual-node** | Services + ServiceEndpoints + ServicePeers | intra-edge (peer↔endpoint) weight = client/server correlation; inter-edge weights = normal correlation | Maximum fidelity; divergence explicitly on an intra-edge | 2-3× graph size; PPR slower; edge-weight semantics for intra vs inter edges differ |
| **G2 — collapsed edge** (recommended for PoC) | Services + ServiceEndpoints (peer collapsed into endpoint for RCA purposes) | Normal topology edges; divergence stored as a **node attribute** (`divergence_score` on ServiceEndpoint) that boosts the node's anomaly score | Graph size same as endpoint-clustering-only design; PPR formula unchanged; divergence still affects scoring | Loses the per-caller view within PPR (caller identity remains in node attributes) |

**Recommendation: G2 for PoC, consider G1 for production when per-caller localization matters.**

Correlation computation:
- Current design computes 3-5 correlation pairs per topology edge ([rca-design.md](../root-cause-analysis/rca-design.md) §Correlation computation). With dual perspectives, one **new intra-edge correlation** is added: `client_lat ↔ server_lat` on the same logical call. This single correlation is the strongest diagnostic of network/infra problems — if it drops below a threshold, divergence is present.
- Under G2, this correlation becomes the `divergence_score` node attribute.
- Under G1, it is the edge weight on the peer↔endpoint intra-edge.

`InferredService` nodes in the Graph layer: they participate in PPR as regular nodes with anomaly scores derived from the peer's client-side metrics, but they have no outgoing edges (they are sinks). Matches Dynatrace's opaque-service model.

**Complexity.** With G2, graph size and PPR runtime match the endpoint-clustering-only design (no regression). With G1, node count grows ~2×; PPR converges in similar iteration counts but each iteration touches more nodes → ~2× runtime. Both remain in the "seconds" range for a 100-service topology.

### 8.7 Impact on Causal RCA (DoWhy GCM / Shapley)

SCM variables, per edge A→B:
- `server_lat[B/route]`, `server_err[B/route]`, `server_rate[B/route]` — observable from SERVER span.
- `client_lat[A→B/route]`, `client_err[A→B/route]`, `client_rate[A→B/route]` — observable from CLIENT span.

The new causal question is how to model the gap between the two. Two options:

| Option | Modelling | Shapley attribution output |
|---|---|---|
| **C1 — explicit network variable** (recommended) | Introduce a **latent exogenous node** per edge: `network_lat[A→B] = client_lat − server_lat` (conceptually; fit on baseline data as "client-residual-after-server"). Same pattern as deploy events already modelled as exogenous binary variables ([rca-design.md](../root-cause-analysis/rca-design.md) §Causal RCA). | A nameable root cause — "network/infra between A and B degraded" — ranks in Shapley alongside "B's runtime degraded" and "A's deploy caused it". |
| **C2 — implicit via residual** | Train SCM on `client_lat` and `server_lat` as independent variables with no explicit network node. Divergence manifests as **unexplained variance** in the counterfactual "client_lat if server_lat had been normal". | Shapley returns "unexplained variance on the edge", which is not actionable as a root-cause label. |

**Recommendation: C1.** The RCA Verdict in `rca-design.md` §RCA output structure requires Root Cause to be a **state change** (deploy, traffic spike, infra failure, resource exhaustion). "Network between A and B degraded" is a valid state; "unexplained variance" is not. C1 makes network a first-class attribution target; C2 hides it.

DAG construction:
- DAG breaks cycles as today. With endpoint-level nodes, cycles are already rarer than at service-level.
- The edge graph is **bipartite-ish**: `ServicePeer → ServiceEndpoint → ServicePeer → …`. Native DAG structure; no new cycle-breaking rules.
- `network_lat` variables attach as exogenous inputs to `client_lat` equations.

Training data impact:
- 2-4 weeks of per-perspective history is needed instead of per-service history. Metric storage in ClickHouse roughly doubles (one extra series per edge). Causal training time grows linearly with variable count — ~2× fitting time.
- Inference is unchanged — Shapley scales with the top-K suspect count from Graph, not the full variable set.

BT-scoped Causal RCA: the BT DAG becomes an alternating chain of peer/endpoint nodes. Shapley on this DAG with `network_lat` variables directly answers "how much of the Checkout BT degradation is network-caused vs. app-caused" — currently not expressible.

### 8.8 Cardinality and storage impact

Order-of-magnitude for a 100-service production topology with average 3 endpoints per service and average 5 peers per service:

| Dimension | Current design | Dual-entity design | Growth |
|---|---|---|---|
| Catalog entities | 100 Services + 300 ServerAPIs = 400 | 100 Services + 300 ServiceEndpoints + 500 ServicePeers + ~20 InferredServices = ~920 | ~2.3× |
| RED metric series | 300 (per ServerAPI) | 300 server + 500 client = 800 | ~2.7× |
| Topology edges | ~500 Service→Service | ~500 Service→ServicePeer + ~500 ServicePeer→ServiceEndpoint = ~1000 | ~2× |
| Anomaly-event stream (rate) | 1× | 2× raw, then reduced to 1–1.3× after synthesis | ~1.2× after P2 |
| Causal SCM variables | 3 per service (RED) | 6 per edge (3 client + 3 server) + 1 `network_lat` | ~2–3× |

All within capacity of the chosen stores (SQLite catalog for PoC per [rca-design.md](../root-cause-analysis/rca-design.md), ClickHouse telemetry).

## 9. Open Questions

Decisions needed before we update `data-model.md`, `rca-design.md`, `catalog-and-telemetry-module`, and `api-clustering.md`:

1. **Synthesis option (§8.4)** — P1 (pair-merge in Story Builder) vs. **P2 (pre-synthesis stage, recommended)** vs. P3 (no synthesis). This is the single most consequential choice; it sets the interface between Detection and Story Builder.
2. **Graph modelling (§8.6)** — **G2 (collapsed edge, recommended for PoC)** vs. G1 (dual-node, higher fidelity). Can start with G2 and promote to G1 in Phase 3.
3. **Causal network variable (§8.7)** — **C1 (explicit `network_lat`, recommended)** vs. C2 (implicit residual). C1 is compatible with `rca-design.md`'s RCA Verdict contract.
4. **`InferredService` as first-class entity (§8.2)** vs. peer target stored as attributes on `ServicePeer`. The first matches Datadog; the second is simpler but loses the ability to aggregate across callers of the same third-party.
5. **BT attachment point (§8.3)** — promote to ServiceEndpoint level (edge-sequence BT subgraph), or keep Service-level with an optional endpoint filter?
6. **Client-side detection cardinality (§8.1 / §8.4)** — run detection per `ServicePeer` (precise, cardinality = peers) or aggregate all peers targeting the same endpoint before detection (lower cardinality, hides per-caller failures)?
7. **Scope of the next step** — update all downstream documents in one follow-up pass, or promote (1)–(3) to closed decisions in `model-qa.md` first and defer the architecture edits to a separate step?

Items marked "Source not found" in §§3–4 (client/server divergence policy on both vendors; Datadog caller-side inferred services; SERVICE_METHOD identity fields; multi-SERVICE_METHOD per endpoint) remain unresolved from public docs — decisions rest on OTel convention and our own design choice.