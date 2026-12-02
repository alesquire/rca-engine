# Datadog Topology Storage Architecture

<!-- TOC -->
* [Datadog Topology Storage Architecture](#datadog-topology-storage-architecture)
  * [1. Logical Data Structure](#1-logical-data-structure)
    * [1.1 Topology Surfaces](#11-topology-surfaces)
      * [Software Catalog — the entity store](#software-catalog--the-entity-store)
      * [Service Map — the runtime dependency visualization](#service-map--the-runtime-dependency-visualization)
      * [Relationship between Catalog and Service Map](#relationship-between-catalog-and-service-map)
      * [Key contrast with Dynatrace](#key-contrast-with-dynatrace)
    * [1.2 Entity Types by Domain](#12-entity-types-by-domain)
      * [Software Catalog Native Entity Kinds](#software-catalog-native-entity-kinds)
      * [Service–Resource Hierarchy Diagram](#serviceresource-hierarchy-diagram)
      * [Inferred entities (APM auto-detection)](#inferred-entities-apm-auto-detection)
      * [Common schema structure (all kinds)](#common-schema-structure-all-kinds)
      * [Infrastructure Domain](#infrastructure-domain)
      * [Application / RUM Domain](#application--rum-domain)
    * [1.3 Entity ID Format](#13-entity-id-format)
      * [Service Naming and Name Collision](#service-naming-and-name-collision)
    * [1.4 Relationship Types](#14-relationship-types)
    * [1.5 Business Transactions in Topology](#15-business-transactions-in-topology)
    * [1.6 Logical Model Diagram](#16-logical-model-diagram)
  * [2. Kubernetes Entities](#2-kubernetes-entities)
    * [2.1 K8s Entity Mapping](#21-k8s-entity-mapping)
    * [2.2 K8s Topology Diagram](#22-k8s-topology-diagram)
  * [3. Physical Data Structure](#3-physical-data-structure)
    * [3.1 High-level Stores](#31-high-level-stores)
    * [3.2 Metrics Storage (Monocle)](#32-metrics-storage-monocle)
    * [3.3 Event / Log Storage (Husky)](#33-event--log-storage-husky)
    * [3.4 Metadata Store (FoundationDB)](#34-metadata-store-foundationdb)
      * [Why FoundationDB](#why-foundationdb)
      * [What FoundationDB stores](#what-foundationdb-stores)
      * [FoundationDB data model pattern](#foundationdb-data-model-pattern)
    * [3.5 Software Catalog Storage](#35-software-catalog-storage)
      * [What is documented](#what-is-documented)
      * [What is NOT documented](#what-is-not-documented)
    * [3.6 Service Map Dependency Storage](#36-service-map-dependency-storage)
    * [3.7 RCA-Specific Storage Considerations](#37-rca-specific-storage-considerations)
    * [3.8 Physical Model Diagram](#38-physical-model-diagram)
  * [4. Topology Usage for RCA (Watchdog)](#4-topology-usage-for-rca-watchdog)
    * [4.1 Direct Usage](#41-direct-usage)
    * [4.2 RCA Mechanism](#42-rca-mechanism)
    * [4.3 Key Design Decisions](#43-key-design-decisions)
  * [5. Specific Cases](#5-specific-cases)
    * [5.1 Load Balancing](#51-load-balancing)
      * [Scenario Architecture](#scenario-architecture)
      * [Entity Mapping](#entity-mapping)
      * [Key Modeling Decisions](#key-modeling-decisions)
      * [Dependencies](#dependencies)
      * [Diagram](#diagram)
    * [5.2 Communication Through Kafka Topic](#52-communication-through-kafka-topic)
      * [Scenario Architecture](#scenario-architecture-1)
      * [Entity Mapping](#entity-mapping-1)
      * [Trace Context Propagation](#trace-context-propagation)
      * [Single Consumer Service (vs Dynatrace's Two-Service Pattern)](#single-consumer-service-vs-dynatraces-two-service-pattern)
      * [Dependencies](#dependencies-1)
      * [Diagram](#diagram-1)
    * [5.3 Communication with Database](#53-communication-with-database)
      * [Scenario Architecture](#scenario-architecture-2)
      * [Key Concept: Trace-Driven DB Discovery](#key-concept-trace-driven-db-discovery)
      * [Entity Mapping](#entity-mapping-2)
      * [Primary vs Standby Replicas](#primary-vs-standby-replicas)
      * [Dependencies](#dependencies-2)
      * [Diagram](#diagram-2)
      * [Comparison with Dynatrace](#comparison-with-dynatrace)
    * [5.4 Web and Mobile Applications](#54-web-and-mobile-applications)
      * [Scenario Architecture](#scenario-architecture-3)
      * [Entity Mapping](#entity-mapping-3)
      * [RUM-to-APM Correlation](#rum-to-apm-correlation)
      * [RUM in Watchdog RCA](#rum-in-watchdog-rca)
      * [RUM Telemetry Storage](#rum-telemetry-storage)
      * [Dependencies](#dependencies-3)
      * [Diagram](#diagram-3)
<!-- TOC -->

## 1. Logical Data Structure

### 1.1 Topology Surfaces

Datadog does **not** have a single named topology database like Dynatrace Smartscape. Instead, the topology model is built around **Software Catalog** as the central entity store, with multiple detection sources feeding entities into it and multiple views exposing different aspects of the topology.

#### Software Catalog — the entity store

**Software Catalog** (formerly "Service Catalog", expanded in v3.0 to support entity types beyond services) is a centralized, dynamic registry of all software components in the organization. [Docs](https://docs.datadoghq.com/internal_developer_portal/software_catalog/)

It stores entities of different kinds (services, datastores, queues, frontends, systems, APIs, custom kinds) with their metadata: ownership, lifecycle, dependencies, links. Entities are populated from three complementary sources:

| Source | What it detects | How | Auto or manual |
|--------|----------------|-----|----------------|
| **APM** (Application Performance Monitoring) | Services, datastores, queues, external providers, endpoints. Detected from instrumented traces. | APM SDKs instrument code, generate spans. Peer tags on spans (`peer.db.name`, `peer.messaging.destination`, etc.) identify dependencies. Datadog Agent (≥7.60.0) infers dependency entities automatically. | **Auto.** All detected entities appear in Software Catalog without manual action. [Docs](https://docs.datadoghq.com/tracing/services/inferred_services/) |
| **USM** (Universal Service Monitoring) | Services. Detected from kernel-level network traffic without code instrumentation. | Datadog Agent uses **eBPF** to parse HTTP(S) traffic from kernel network stack. RED metrics (requests, errors, duration) collected. | **Auto.** Services appear in Catalog within ~5 minutes. [Docs](https://docs.datadoghq.com/universal_service_monitoring/) |
| **RUM** (Real User Monitoring) | Frontend applications. | RUM JS/mobile SDK reports views, sessions, actions, errors. | **Auto.** Frontend apps appear in Catalog. |
| **Manual definitions** | Any entity kind (services, systems, APIs, custom kinds). | YAML/JSON entity definitions (`apiVersion: v3`) submitted via API, Git, or imports from Backstage/ServiceNow. | **Manual.** Adds ownership, `dependsOn`, `componentOf`, lifecycle metadata. [Docs](https://docs.datadoghq.com/internal_developer_portal/software_catalog/set_up/create_entities/) |

**Key point:** "In Datadog APM, a service is an identifier used to group traces and aggregate metrics." When this APM service is detected, it **automatically becomes an entry** in the Software Catalog. Manual definitions can then enrich it with ownership, links, and explicit dependencies. There is no separate "APM entity store" — the Catalog is the single entity registry. [Docs](https://docs.datadoghq.com/internal_developer_portal/software_catalog/set_up/discover_entities/)

If an entity is detected by both APM and USM, the performance view shows APM trace metrics (richer). If only USM detects it, USM metrics (`universal.http.*`) are shown. USM-detected services have operation names `universal.http.server` / `universal.http.client` (vs APM-specific operation names).

#### Service Map — the runtime dependency visualization

**Service Map** is a real-time visualization that draws observed dependencies between services. [Docs](https://docs.datadoghq.com/tracing/services/services_map/)

- **Nodes** in Service Map "represent services exactly as instrumented in APM and **match those in your Software Catalog**." (direct quote from docs)
- **Edges** represent aggregate calls between services, derived from distributed trace flame graphs.
- Service Map is **computed on-the-fly from traces** — dependencies are not stored as persistent graph edges.
- Services appear within moments of instrumentation and age out after 30 days with no traces.
- Node borders colored by **Service Health** (consolidates Watchdog anomalies, paging monitors, incidents).
- Service Map can be **grouped by team or application** — using metadata from Software Catalog. [Blog](https://www.datadoghq.com/blog/service-map-team-application-boundaries/)

The **Service Dependencies API** provides programmatic access to the same runtime dependency graph. [API docs](https://docs.datadoghq.com/api/latest/service-dependencies/)

#### Relationship between Catalog and Service Map

| Aspect | Software Catalog | Service Map |
|--------|-----------------|-------------|
| **Role** | Entity store (registry of all components) | Runtime dependency visualization |
| **What it contains** | Entities: services, datastores, queues, frontends, systems, APIs, teams, custom kinds | Nodes: services (from Catalog). Edges: calls (from traces). |
| **Entity lifecycle** | Persistent. Entities exist until removed. | Transient. Nodes appear/disappear based on trace activity (30-day TTL). |
| **Dependencies** | Declared (`dependsOn` in YAML) + auto-detected (APM inferred). "Include Detected" toggle controls visibility. | Runtime only — derived from traces on-the-fly. |
| **Metadata** | Ownership, lifecycle, tier, links, integrations. | Service Health (Watchdog + monitors + incidents). |
| **Data flow** | APM/USM/RUM → auto-populate entities. Manual → enrich metadata. | APM traces → compute edges at query time. Catalog metadata → team/app grouping overlays. |
| **Use case** | "Who owns this?", "What depends on what?", governance, scorecards, incident routing. | "How does traffic flow?", "Which services are unhealthy right now?", bottleneck identification. |

**Data flow between the two:**
- **Catalog → Service Map**: team assignments, application boundaries used for grouping/filtering.
- **APM → Catalog**: detected services, inferred entities (datastores, queues) auto-populated.
- **APM → Service Map**: trace data used to compute runtime dependency edges.

There is no reverse flow from Service Map to Catalog — Service Map does not write back discovered dependencies as `dependsOn` relationships.

#### Key contrast with Dynatrace

| Aspect | Dynatrace | Datadog |
|--------|-----------|---------|
| **Entity store** | Smartscape — persistent, agent-discovered graph (all entities + edges stored) | Software Catalog — entity registry populated from APM/USM/RUM + manual |
| **Runtime topology** | Same Smartscape graph (entities + relationships both stored) | Service Map — edges computed on-the-fly from traces, not stored |
| **Discovery** | OneAgent discovers all processes/services on every host automatically | APM (instrumentation) + USM (eBPF) + manual. Only what is detected is visible. |
| **Metadata enrichment** | Tags and management zones on Smartscape entities | Software Catalog entity definitions (v3 YAML) with ownership, lifecycle, dependsOn |

### 1.2 Entity Types by Domain

Since Software Catalog is the single entity store (see 1.1), entity types below are organized by the **domain they belong to**, not by which subsystem detects them. All entities live in the Catalog.

#### Software Catalog Native Entity Kinds

Source: [Native entities](https://docs.datadoghq.com/internal_developer_portal/software_catalog/entity_model/native_entities/), [Entity model](https://docs.datadoghq.com/internal_developer_portal/software_catalog/entity_model/), [Inferred services](https://docs.datadoghq.com/tracing/services/inferred_services/)

Software Catalog (v3.0 schema) defines **six native entity kinds** plus user-defined custom kinds. Auto-detected entities from APM/USM/RUM coexist with manually defined ones in the same Catalog.

| Entity Kind | Description | Primary Key / Key Rules | Detection |
|-------------|-------------|------------------------|-----------|
| `service` | Group of related endpoints, queries, or jobs. Core entity — node in Service Map. | `metadata.name` (unique within org per kind). Identity: `(service, env)` tag pair from unified service tagging. | **APM** (instrumented traces), **USM** (eBPF, no code changes), or **manual** YAML/import. [Docs](https://docs.datadoghq.com/getting_started/tagging/unified_service_tagging/) |
| `datastore` | Data storage: relational DB, NoSQL, cache, warehouse. | `metadata.name`. Auto-inferred name matches peer tags. | **APM auto-inferred** from outgoing DB call spans via peer tags. Or **manual** YAML. [Docs](https://docs.datadoghq.com/internal_developer_portal/software_catalog/entity_model/native_entities/) |
| `queue` | Message queue or stream: Kafka, SQS, RabbitMQ, Pub/Sub. | `metadata.name`. Auto-inferred name matches peer tags. | **APM auto-inferred** from producer/consumer spans via peer tags. Or **manual** YAML. |
| `frontend` | Frontend application: browser SPA or mobile app. | `metadata.name`. Links to RUM application by name or ID. | **RUM** auto-detected. Or **manual** YAML. |
| `system` | Group of entities cooperating to perform a broader function. | `metadata.name`. Contains references to child entities via `spec.components`. | **Manual** only (organizational grouping). |
| `api` | Collection of logically related endpoints. Supports OpenAPI spec. | `metadata.name`. `spec.implementedBy` references implementing services. | **Manual** only. |
| Custom kinds | User-defined entity types (library, pipeline, etc.). | `(kind, metadata.name)`. | **Manual** only. [Docs](https://docs.datadoghq.com/internal_developer_portal/software_catalog/entity_model/custom_entities/) |

**No SERVICE_INSTANCE entity type.** Datadog does not model individual service instances as first-class entities. Instance-level details (which pod, which host) appear as **tags** (`host`, `pod_name`, `container_id`) on traces and metrics. There is no equivalent to Dynatrace's PROCESS_GROUP / PROCESS_GROUP_INSTANCE abstraction.

**APM Service detection granularity.** Services are determined **per-tracer instance**, not per pod or deployment. Each container runs its own tracer (if instrumented), and the service name comes from the `service` tag set in that tracer's configuration. Consequences for multi-container pods:

- If only the business logic container is instrumented (common sidecar pattern) → **one APM service**. The sidecar contributes infra metrics and logs but no traces or service entity.
- If both containers are instrumented with different `DD_SERVICE` values → **two separate APM services**, appearing as separate nodes in Service Map. They are linked via traces if they communicate internally.
- Pod-level unified tagging label `tags.datadoghq.com/service` sets the **default** service name per container, but each container's tracer can override it independently. [Docs](https://docs.datadoghq.com/getting_started/tagging/unified_service_tagging/)

**Infrastructure vs APM distinction:** Container-level infra metrics (CPU, memory) are always tracked per `container_name` in Containers Explorer regardless of APM instrumentation — but these are infrastructure entities, not APM services. [Docs](https://docs.datadoghq.com/containers/)

**Resource** — a specific endpoint, query, or job within a service (e.g., `GET /productpage`, `SELECT * FROM users`). Resources are the primary sub-service granularity unit in Datadog APM. [Docs](https://docs.datadoghq.com/tracing/glossary/#resources)

- **Identity key**: `(env, service, operation_name, resource)`. A resource is always scoped to one service within one environment. [Docs](https://docs.datadoghq.com/tracing/troubleshooting/)
- **Env scoping**: the same resource name (e.g., `GET /checkout`) under different environments (e.g., `env=prod` vs `env=staging`) produces **separate resource instances** with independent metrics. The UI shows one environment at a time. [Docs](https://docs.datadoghq.com/tracing/services/services_map/)
- **Version independence**: `version` is **not** part of the resource identity key. Multiple versions of the same `(env, service)` share the same resource set. Version is a separate tag dimension keyed as `(env, service, version)`, used for filtering and comparison (e.g., splitting `GET /checkout` latency by `version:1.2.3` vs `version:1.2.4`). [Docs](https://docs.datadoghq.com/tracing/metrics/metrics_namespace/)
- **Cardinality limits** (per 40-minute interval): [Docs](https://docs.datadoghq.com/tracing/troubleshooting/)

| Dimension | Limit |
|-----------|-------|
| Unique `(env, service)` combinations | 5 000 |
| Unique `operation_name` per `(env, service)` | 100 |
| Unique `resource` per `(env, service, operation_name)` | 1 000 |
| Unique `version` per `(env, service)` | 30 |

- **Not a Catalog entity**: Resources are not modeled as separate Software Catalog entity kinds. They are tracked as span attributes and grouped on Service pages and dashboards. [Docs](https://docs.datadoghq.com/tracing/services/service_page/)

#### Service–Resource Hierarchy Diagram

The diagram below shows how Services, Resources, Operations, and Versions relate to each other, and how `env` creates hard scoping boundaries while `version` acts as a soft filtering dimension.

```plantuml
@startuml
skinparam linetype ortho
skinparam packageStyle rectangle

title Datadog APM: Service–Resource Hierarchy and Scoping

package "env = prod" as ENV_PROD #LightGreen {
  package "service = order-service" as SVC_PROD #LightBlue {
    rectangle "Operations" as OPS_PROD {
      rectangle "operation: http.request" as OP1_PROD {
        card "resource:\nGET /checkout" as R1_PROD
        card "resource:\nPOST /order" as R2_PROD
      }
      rectangle "operation: db.query" as OP2_PROD {
        card "resource:\nSELECT orders" as R3_PROD
      }
    }

    rectangle "Versions\n(tag dimension, not identity)" as VER_PROD #Wheat {
      card "version: 1.2.3" as V1_PROD
      card "version: 1.2.4" as V2_PROD
    }
  }
}

package "env = staging" as ENV_STG #LightYellow {
  package "service = order-service" as SVC_STG #LightBlue {
    rectangle "Operations" as OPS_STG {
      rectangle "operation: http.request" as OP1_STG {
        card "resource:\nGET /checkout" as R1_STG
        card "resource:\nPOST /order" as R2_STG
      }
    }

    rectangle "Versions" as VER_STG #Wheat {
      card "version: 1.3.0-rc1" as V1_STG
    }
  }
}

note right of ENV_PROD
  **Hard boundary**: env creates
  fully independent scopes.
  Same resource name in different
  envs → separate instances with
  independent metrics.
end note

note bottom of VER_PROD
  **Soft dimension**: versions share
  all resources within (env, service).
  Metrics can be sliced by version tag
  for canary/blue-green comparison.
end note

note as CARD
  **Cardinality limits (per 40 min)**
  • 5 000 unique (env, service)
  • 100 operations per (env, service)
  • 1 000 resources per (env, service, operation)
  • 30 versions per (env, service)
end note

@enduml
```

#### Inferred entities (APM auto-detection)

Datadog APM SDKs analyze outbound requests from instrumented services and **infer** dependency entities — even if those dependencies are not directly instrumented. Agent ≥7.60.0 enables this by default (settings `apm_config.compute_stats_by_span_kind` and `apm_config.peer_tags_aggregation`). [Docs](https://docs.datadoghq.com/tracing/services/inferred_services/)

Peer tags used for inference:

| Peer Tag | Source Span Attributes | Inferred Entity Kind |
|----------|----------------------|---------------------|
| `peer.db.name` | `db.name`, `mongodb.db`, `db.instance`, `cassandra.keyspace`, `db.namespace` | `datastore` |
| `peer.db.system` | `db.system` | `datastore` |
| `peer.messaging.destination` | `topicname`, `messaging.destination`, `messaging.destination.name`, `messaging.rabbitmq.exchange`, `amqp.queue`, `aws.queue.name` | `queue` |
| `peer.messaging.system` | `messaging.system` | `queue` |
| `peer.kafka.bootstrap.servers` | `messaging.kafka.bootstrap.servers` | `queue` |
| `peer.hostname` | `peer.hostname`, `net.peer.name`, `db.hostname`, `server.address`, `http.host` | external service |
| `peer.aws.s3.bucket` | `bucketname`, `aws.s3.bucket` | `datastore` |
| `peer.aws.dynamodb.table` | `tablename` | `datastore` |
| `peer.aws.sqs.queue` | `queuename` | `queue` |
| `peer.aws.kinesis.stream` | `streamname` | `queue` |
| `peer.rpc.service` | `rpc.service` | external service |

**Manual enrichment.** Auto-inferred entities can be enriched with manual YAML definitions to add ownership, lifecycle, `dependsOn`, and other metadata. Manual definitions do not replace auto-detected data — they augment it. The Software Catalog UI offers an "Include Detected" toggle to control whether auto-detected dependencies are shown alongside manually declared ones. [Docs](https://docs.datadoghq.com/internal_developer_portal/use_cases/dependency_management/)

#### Common schema structure (all kinds)

```yaml
apiVersion: v3
kind: <entity_kind>
metadata:
  name: <unique_name>
  displayName: <human_name>
  owner: <team_name>
  additionalOwners: [...]
  tags: [...]
  links: [...]
spec:
  lifecycle: production | experimental | deprecated
  tier: <string>
  dependsOn: [<kind>:<name>, ...]
  componentOf: [<kind>:<name>, ...]
  # kind-specific fields
integrations:
  pagerduty: ...
```

**Entity reference format:** `<kind>:<name>` (e.g., `service:shopping-cart`, `datastore:users-db`).

#### Infrastructure Domain

Source: [Infrastructure docs](https://docs.datadoghq.com/infrastructure/), [Containers docs](https://docs.datadoghq.com/containers/kubernetes/)

| Entity | Description | Primary Key / Key Rules |
|--------|-------------|------------------------|
| Host | Physical/virtual machine monitored by Datadog Agent. | Hostname from agent or cloud provider metadata. Tag: `host:<hostname>`. [Docs](https://docs.datadoghq.com/infrastructure/) |
| Container | Docker/containerd container. | Container ID. Tag: `container_id:<id>`. |
| Process | Running process on a host. | Process name + PID. Discovered by host agent process collection. |

**Key pattern:** Infrastructure entities are **optional**. Many deployments run tag-based-only topology (services tagged with `host`/`pod_name`) without deep infrastructure discovery. This contrasts with Dynatrace which enforces OneAgent-based discovery on every host.

#### Application / RUM Domain

Source: [RUM docs](https://docs.datadoghq.com/real_user_monitoring/), [Connect RUM and Traces](https://docs.datadoghq.com/tracing/other_telemetry/rum/)

| Entity | Description | Primary Key / Key Rules |
|--------|-------------|------------------------|
| RUM Application | Web or mobile application instrumented with RUM JS/SDK. | Application name/ID configured in RUM setup. |
| View | Page (web) or screen (mobile) within application. | URL or screen name. Part of session. |
| Session | User journey combining all related events. Max 4h duration, 15min inactivity timeout. | Session ID (UUID generated by RUM agent). |
| Action | User interaction tracked within application (click, tap, etc.). | Action name + type. |

**RUM event types:** Views, Actions, Resources (network requests), Errors. All events belong to a session.

**RUM-to-APM correlation:** RUM and APM are linked through trace IDs injected into RUM beacons. Backend traces are tagged with frontend session ID, view ID, and view path group. Configured via `allowedTracingUrls` initialization parameter. [Docs](https://docs.datadoghq.com/tracing/other_telemetry/rum/)

### 1.3 Entity ID Format

Datadog uses **names and tags** as primary identifiers — fundamentally different from Dynatrace's opaque hex IDs.

**Unified Service Tagging** — three reserved tags that tie all telemetry together:

| Tag | Purpose | Source |
|-----|---------|--------|
| `service` | Service name | `DD_SERVICE` env var or instrumentation |
| `env` | Environment (prod, staging, etc.) | `DD_ENV` env var |
| `version` | Application code version | `DD_VERSION` env var |

[Unified Service Tagging docs](https://docs.datadoghq.com/getting_started/tagging/unified_service_tagging/)

**Identity patterns by entity type:**

| Entity type | Identity key | Example |
|------------|----------|---------|
| APM Service | `(env, service)` | `service:order-service`, `env:prod` |
| APM Resource | `(env, service, operation_name, resource)` | `env:prod`, `service:order-service`, `resource:GET /checkout` |
| APM Version | `(env, service, version)` — separate dimension, not part of Resource identity | `service:order-service`, `env:prod`, `version:1.2.3` |
| Software Catalog entity | `(kind, metadata.name)` | `service:order-service` |
| Host | `host` tag | `host:web-server-01` |
| K8s Pod | `pod_name` + `kube_namespace` tags | `pod_name:order-svc-abc123`, `kube_namespace:production` |
| K8s Workload | `kube_deployment` (or `kube_statefulset`, etc.) + `kube_namespace` | `kube_deployment:order-service` |
| RUM Application | Application name or ID | Configured in RUM setup |

**General rule:** Entities are identified by **tag combinations**, not dedicated entity IDs. This means topology is **tag-driven**.

**Key scoping rule:** `env` is a **hard boundary** — the same service in different environments produces fully independent entity scopes with separate resource sets and metrics. `version` is a **soft dimension** — it does not create new entities or resources; instead, it acts as a filterable tag on existing `(env, service)` entities. This design allows version-to-version metric comparison (e.g., canary vs baseline) without inflating the entity model. [Docs](https://docs.datadoghq.com/tracing/troubleshooting/)

#### Service Naming and Name Collision

`DD_SERVICE` is a **globally-flat logical identifier** scoped only by `env`. It is not a container name or instance ID — it is an arbitrary string describing the service's function (e.g., `order-service`, `payment-api`). All replicas (pods/containers) sharing the same `DD_SERVICE` + `DD_ENV` have their APM data **merged into one service entity**. Instance-level disambiguation relies on infra tags (`pod_name`, `container_id`, `host`).

**No built-in namespace mechanism.** Datadog does **not** have a "service namespace" concept in APM. The identity is the flat tuple `(env, service)`. Tags like `kube_namespace` and `kube_cluster_name` are auto-collected for infrastructure metrics but are **not part of the APM trace metrics tag set** — they cannot scope or partition service identity. [Docs](https://docs.datadoghq.com/tracing/guide/setting_primary_tags_to_scope/)

**Name collision consequence:** If two teams both deploy `DD_SERVICE=api-gateway` with `DD_ENV=production`, their trace data **silently merges** into a single service in the Service Map, Service Page, and all APM views. There is no warning or error.

**Naming anti-patterns** (from Datadog troubleshooting docs): [Docs](https://docs.datadoghq.com/tracing/troubleshooting/)
- Do **not** embed environment in service name (e.g., `prod-web-store`) — use `env` tag instead.
- Do **not** embed region/cluster in service name (e.g., `web-store-us-1`) — use primary tags instead.

**Disambiguation mechanisms:**

| Mechanism | What it does | Limitations |
|-----------|-------------|-------------|
| **Naming conventions** | Organizational policy: prefix with team/domain (e.g., `payments-checkout`, `orders-api`). | No technical enforcement by Datadog. Relies on CI/CD validation or governance. |
| **Second primary tag** | One additional scoping tag beyond `env` (e.g., `kube_cluster_name` or `datacenter`). Partitions APM UI views. | Max **100 unique values**. Not part of service identity — data still merges internally. [Docs](https://docs.datadoghq.com/tracing/guide/setting_primary_tags_to_scope/) |
| **DD_SERVICE_MAPPING** | Renames integration-generated service names per process (e.g., `mysql:orders-mysql-db`). | Only for integration services (DB clients, caches), not application services. [Docs](https://docs.datadoghq.com/tracing/guide/service_overrides/) |
| **Software Catalog governance** | Team ownership metadata, scorecards, and GitOps-style management of `service.datadog.yaml`. | Metadata-only — does not affect data routing or prevent name collisions. |

**Practical constraint:** The 5,000 unique `(env, service)` limit per 40-minute interval, combined with the flat naming model, means ultra-large deployments must carefully manage service name cardinality through organizational discipline rather than platform features.

### 1.4 Relationship Types

There are two complementary dependency models:

**1. Runtime dependency graph (Service Map)** — derived from traces:

| Relationship | Direction | Detection |
|-------------|-----------|-----------|
| `calls` / `called_by` | Service ↔ Service | APM traces: caller's span references callee's service tag. |
| `depends_on` (datastore) | Service → Datastore | Trace spans with `db.system`, `db.name` peer tags. |
| `depends_on` (queue) | Service → Queue | Trace spans with `messaging.system`, `messaging.destination` peer tags. |
| `runs_on` (implicit) | Service → Container/Host | Tag correlation: service identity is per-container (DD_SERVICE env var per process). `container_id` available at high cardinality; `pod_name` at orchestrator cardinality (default). |

**2. Catalog dependency graph (Software Catalog)** — declared in entity definitions:

| Relationship | Direction | Description |
|-------------|-----------|-------------|
| `dependsOn` | Entity → Entity | Explicit downstream dependency declared in spec. |
| `componentOf` | Entity → System | Entity belongs to a system. |
| `components` | System → Entity[] | System contains child entities. |
| `implementedBy` | API → Service[] | Which services implement an API. |
| `owner` / `additionalOwners` | Team → Entity | Ownership. |

**Key difference from Dynatrace:** Datadog does NOT store runtime relationships as explicit graph edges. Service Map edges are **derived on-the-fly** from trace data. The Catalog graph stores explicit `dependsOn` edges, but these are configuration-level, not runtime-observed.

**Coexistence in Software Catalog UI.** The Catalog dependency management view has an "Include Detected" toggle: when disabled, only manually declared `dependsOn` relationships are shown; when enabled, auto-detected runtime dependencies (from APM traces) are appended below the manual ones. [Docs](https://docs.datadoghq.com/internal_developer_portal/use_cases/dependency_management/)

### 1.5 Business Transactions in Topology

Like Dynatrace, Datadog does **not** model Business Transactions as dedicated topology entities:

| Concept | How It Works | Topology Role |
|---------|-------------|---------------|
| **Resource** (Endpoint / Operation) | A specific endpoint, query, or job within a service (e.g., `GET /checkout`). Identity: `(env, service, operation_name, resource)`. Inferred from trace spans. Aggregated on Service pages. | Sub-service grouping. Not a separate topology node or Catalog entity. |
| **Distributed Trace** | End-to-end trace of a request across services. Equivalent of a BT instance. | Stored in trace storage, not in topology graph. |
| **Service Flow** | APM visualization of request paths through services. | View derived from traces + Service Map. Not stored. |
| **Monitors / SLOs** | User-defined alerting on endpoint metrics (latency, error rate, throughput). | Alert rules, not topology entities. |

**Comparison:** Dynatrace has explicit SERVICE_METHOD entities for key requests. Datadog tracks at the Resource level — keyed by `(env, service, operation_name, resource)` — with implicit grouping from span names. Resources are not topology entities but provide sub-service granularity for metrics and monitoring.

### 1.6 Logical Model Diagram

The diagram reflects the architecture described in 1.1: Software Catalog is the central entity store. APM, USM, and RUM auto-populate entities into it. Service Map is a visualization of runtime dependencies between Catalog entities.

```plantuml
@startuml
!include https://raw.githubusercontent.com/plantuml-stdlib/C4-PlantUML/master/C4_Component.puml

LAYOUT_WITH_LEGEND()

title Datadog Topology Architecture - Entity Store Model

Container_Boundary(detect, "Detection Sources") {
  Component(apm, "APM", "Trace Instrumentation", "Detects services, datastores, queues via peer tags on spans")
  Component(usm, "USM", "eBPF", "Detects uninstrumented services from kernel network traffic")
  Component(rum, "RUM", "JS/Mobile SDK", "Detects frontend applications, views, sessions")
  Component(manual, "Manual", "YAML/API", "Entity definitions, ownership, dependsOn relationships")
}

System_Boundary(catalog, "Software Catalog v3 - Central Entity Store") {
  Component(svc, "Service Entity", "kind: service", "Identity: (service, env) tags. Node in Service Map. No process-level abstraction.")
  Component(ds, "Datastore Entity", "kind: datastore", "Auto-inferred from peer.db.name, peer.db.system")
  Component(queue, "Queue Entity", "kind: queue", "Auto-inferred from peer.messaging.destination")
  Component(fe, "Frontend Entity", "kind: frontend", "Links to RUM application")
  Component(sys, "System Entity", "kind: system", "Groups child entities via spec.components")
  Component(team, "Team Entity", "ownership", "Owns services and systems")
}

Container_Boundary(viz, "Visualization Layer") {
  Component(svcmap, "Service Map", "Runtime View", "Nodes from Catalog. Edges from traces. On-the-fly. 30-day TTL.")
}

System_Boundary(infra, "Infrastructure (Tag-Based)") {
  Component(pod, "Pod", "K8s", "pod_name, kube_namespace tags")
  Component(host, "Host", "Infrastructure", "host tag")
}

' Detection → Catalog
Rel(apm, svc, "auto-detect services", "")
Rel(apm, ds, "infer datastores", "peer tags")
Rel(apm, queue, "infer queues", "peer tags")
Rel(usm, svc, "detect services", "eBPF")
Rel(rum, fe, "detect frontends", "")
Rel(manual, svc, "enrich metadata", "YAML")
Rel(manual, sys, "define systems", "YAML")
Rel(manual, team, "define teams", "YAML")

' Catalog internal
Rel(team, svc, "owns", "")
Rel(team, sys, "owns", "")
Rel(sys, svc, "components", "")
Rel(sys, ds, "components", "")
Rel(svc, ds, "dependsOn", "declared")
Rel(svc, queue, "dependsOn", "declared")

' Frontend to backend
Rel(fe, svc, "calls backend", "trace ID injection")

' Service Map
Rel(svc, svcmap, "provides nodes", "")
Rel(apm, svcmap, "provides edges", "from traces")

' Infrastructure
Rel(svc, pod, "runs_on", "tag correlation")
Rel(pod, host, "scheduled to", "")

SHOW_LEGEND()

@enduml
```

## 2. Kubernetes Entities

### 2.1 K8s Entity Mapping

Datadog discovers K8s objects via **Cluster Agent** (centralized K8s API reader) and **Node Agents** with autodiscovery. K8s objects are represented as **tags** on metrics, traces, and logs — not as dedicated graph nodes.

Source: [K8s Tag Extraction](https://docs.datadoghq.com/containers/kubernetes/tag/), [K8s Integration](https://docs.datadoghq.com/containers/kubernetes/), [k8s datasets](https://docs.datadoghq.com/ddsql_reference/data_directory/k8s/k8s.deployments.dataset/)

| K8s Object | Datadog Tag(s) | Source | Notes |
|-----------|---------------|--------|-------|
| Cluster | `kube_cluster_name` | Cluster Agent / API server | Cluster-scoped views |
| Node | `kube_node`, `kube_node_role` | K8s API Node object | Maps to Host entity |
| Namespace | `kube_namespace` | Pod metadata | |
| Deployment | `kube_deployment` | Owner refs on pod | |
| StatefulSet | `kube_stateful_set` | Owner refs on pod | |
| DaemonSet | `kube_daemon_set` | Owner refs on pod | |
| ReplicaSet | `kube_replica_set` | Owner refs on pod | |
| Job / CronJob | `kube_job`, `kube_cronjob` | Owner refs on pod | |
| Pod | `pod_name`, `pod_phase` | K8s API / kubelet | Labels auto-applied as tags |
| Container | `container_id`, `kube_container_name`, `image_name`, `image_tag` | Container runtime | |
| K8s Service | `kube_service` | K8s Service object | |

**Additional auto-extracted tags from K8s standard labels:**
- `kube_app_name` (from `app.kubernetes.io/name`)
- `kube_app_instance`, `kube_app_version`, `kube_app_component`
- `kube_app_part_of`, `kube_app_managed_by`

**Unified Service Tagging in K8s** — applied via pod labels:
```yaml
labels:
  tags.datadoghq.com/env: "<ENV>"
  tags.datadoghq.com/service: "<SERVICE>"
  tags.datadoghq.com/version: "<VERSION>"
```
These labels are injected into container env vars (`DD_ENV`, `DD_SERVICE`, `DD_VERSION`) via downward API. [Docs](https://docs.datadoghq.com/getting_started/tagging/unified_service_tagging/)

**Important:** Tags do **not** cascade from workload to child resources automatically. Labels on a Deployment are not automatically applied to logs from its child Pods — pod-level labels are required. [Docs](https://docs.datadoghq.com/containers/kubernetes/tag/)

### 2.2 K8s Topology Diagram

```plantuml
@startuml
skinparam linetype ortho

package "Kubernetes" #LightCyan {
  entity "Cluster" as KC {
    kube_cluster_name
  }

  entity "Namespace" as NS {
    kube_namespace
  }

  entity "Workload" as WL {
    kube_deployment |
    kube_stateful_set |
    kube_daemon_set
  }

  entity "Pod" as POD {
    pod_name
    pod_phase
  }

  entity "Container" as CTR {
    container_id
    kube_container_name
    image_name, image_tag
  }
}

package "Infrastructure" #LightGreen {
  entity "Node / Host" as NODE {
    host
    kube_node
    kube_node_role
  }
}

package "APM" #LightBlue {
  entity "APM Service" as SVC {
    service (DD_SERVICE)
    env (DD_ENV)
    version (DD_VERSION)
  }
}

KC -down-> NS : "contains"
KC -down-> NODE : "has node"
NS -down-> WL : "controls"
WL -down-> POD : "creates"
POD -down-> CTR : "contains"
CTR -down-> NODE : "runs on"

SVC -left-> CTR : "tag correlation\n(service + container_id)"

note bottom of SVC
  Service identity is **per-container**:
  (1) DD_SERVICE env var read by tracer per process
  (2) K8s labels (tags.datadoghq.com/<container>.service)
      allow different services per container in one pod
  (3) Fallback: kube_app_name from standard labels
end note

note right of WL
  Tags do NOT cascade
  from workload to pods
  automatically. Pod-level
  labels required.
end note

note left of CTR
  pod_name: orchestrator cardinality (default)
  container_id: high cardinality (opt-in)
  Multi-container pods can map to
  multiple APM services.
end note

@enduml
```

## 3. Physical Data Structure

### 3.1 High-level Stores

Datadog does **not** publish internal ER diagrams. The realistic view is: metrics, traces, logs, and events are stored in separate large-scale backends; topology is **computed** from those backends; catalog entities live in a separate metadata store.

| Store | Purpose | Technology | Source |
|-------|---------|------------|--------|
| Monocle (RTDB) | Real-time metrics (~last 24h, dashboards, alerts) | Rust-based LSM-tree, shard-per-core | [Engineering blog](https://www.datadoghq.com/blog/engineering/rust-timeseries-engine/) |
| Husky | Events/logs store (third-generation) | Columnar on S3 + FoundationDB metadata + Kafka ingestion | [Engineering blog](https://www.datadoghq.com/blog/engineering/introducing-husky/) |
| Trace store | Distributed traces (spans) | Not publicly detailed | |
| Metadata store | Entity metadata, dedup IDs, catalog definitions | FoundationDB-based (confirmed by Husky articles) | [InfoQ](https://www.infoq.com/news/2023/06/datadog-husky-data-ingestion/) |
| Software Catalog store | Entity definitions (YAML/JSON) | Surfaced via Catalog API; internal backend not documented | [Catalog API](https://docs.datadoghq.com/api/latest/software-catalog/) |

### 3.2 Metrics Storage (Monocle)

Source: [Datadog Engineering blog](https://www.datadoghq.com/blog/engineering/rust-timeseries-engine/), [InfoQ](https://www.infoq.com/news/2025/09/datadog-monocle-timeseries-db/)

| Aspect | Implementation |
|--------|----------------|
| **Engine** | **Monocle** — Rust-based, unified real-time metrics engine. Replaces multiple prior generations. |
| **Architecture** | **Shard-per-core**: each storage worker owns its shard and runs on a single CPU core, managing its own LSM-tree. No inter-thread coordination on write path. |
| **Storage layout** | LSM-tree: writes buffered in private memtable, flushed to immutable on-disk files, tiered compaction in background. |
| **Data model** | `(timeseries_id, timestamp, value)`. Supports scalar metrics, DDSketch distributions, HyperLogLog counters. |
| **Kafka integration** | N async workers (one per Kafka partition) read incoming data, route to storage shards via message-passing (MPSC channels). |
| **Indexing** | Bloom filters + time-range metadata per file. No B-trees. |
| **Performance** | 60x higher ingestion throughput, 5x lower query latency vs previous generation. |

This is **metrics storage** — it does not store topology nodes. But tag indexes underpin all tag-based queries (e.g. "show CPU for `service:X` in `env:Y`") that Watchdog uses for anomaly detection.

### 3.3 Event / Log Storage (Husky)

Source: [Introducing Husky](https://www.datadoghq.com/blog/engineering/introducing-husky/), [Husky deep dive](https://www.datadoghq.com/blog/engineering/husky-deep-dive/), [InfoQ](https://www.infoq.com/news/2023/06/datadog-husky-data-ingestion/)

| Aspect | Implementation |
|--------|----------------|
| **Engine** | **Husky** — third-generation event store for logs/events. |
| **Architecture** | Separates ingestion, compaction, and querying — scaled independently. |
| **Storage format** | Custom columnar format on **S3** (similar to Parquet, optimized for observability data). |
| **Metadata** | **FoundationDB** — distributed, ACID-compliant KV store for event IDs, routing, and deduplication. |
| **Ingestion** | Kafka-based: writers consume from Kafka, generate columnar files in blob storage, commit to FoundationDB. |
| **Guarantees** | Exactly-once ingestion semantics. Multi-tenant with per-tenant sharding. |

### 3.4 Metadata Store (FoundationDB)

Source: [Introducing Husky](https://www.datadoghq.com/blog/engineering/introducing-husky/), [Husky deep dive](https://www.datadoghq.com/blog/engineering/husky-deep-dive/), [HN discussion](https://news.ycombinator.com/item?id=36576775)

#### Why FoundationDB

Datadog selected FoundationDB as their metadata backbone because it satisfies four requirements that are hard to meet simultaneously:

| Requirement | Why it matters for Datadog | FoundationDB property |
|-------------|--------------------------|----------------------|
| **Distributed & horizontally scalable** | Multi-tenant platform must grow without architectural rework. | Native distributed KV store; scales by adding machines. |
| **Strict serializability** | Metadata correctness is critical — e.g. event deduplication, shard ownership transitions. A relaxed consistency model would allow duplicate events or lost data. | "Strictly serializable and interactive transactions with no fine print." |
| **Exhaustive reliability** | Metadata store is the single source of truth for file visibility and dedup IDs. Any data loss here propagates to all downstream consumers. | Deterministic simulation testing "virtually guarantees" no isolation violations. |
| **Production-proven** | Must run at Datadog's scale (billions of events/sec). | Used in production at Apple; validated by Datadog's internal testing. |

#### What FoundationDB stores

FoundationDB is a **key-value store** — it stores ordered `(key, value)` pairs with ACID transactions. Datadog uses it for metadata across multiple subsystems. From published sources we can confirm the following data categories:

| Data category | What is stored | Confirmed source |
|--------------|----------------|-----------------|
| **Husky file visibility** | Which columnar data files on S3 are currently visible to each tenant. "The most important" role of the metadata layer. | [Husky intro](https://www.datadoghq.com/blog/engineering/introducing-husky/) |
| **Event dedup IDs** | Per-shard tables of previously processed event IDs, partitioned by time. Used for exactly-once ingestion. Writers page them via LRU cache. | [Husky deep dive](https://www.datadoghq.com/blog/engineering/husky-deep-dive/) |
| **Shard placements** | Time-bounded, immutable assignments mapping tenants to shards. Indexed by `(tenant_id, timestamp)`. Enable deterministic routing across distributed Shard Router nodes. | [Husky deep dive](https://www.datadoghq.com/blog/engineering/husky-deep-dive/) |
| **Conflict versions** | FoundationDB version stamps used for optimistic concurrency during shard reassignments. If a writer detects a conflict, it discards its local ID cache and resets consumer progress. | [Husky deep dive](https://www.datadoghq.com/blog/engineering/husky-deep-dive/) |
| **Timeseries metadata** | Series metadata for Monocle metrics (tag indexes, series IDs). Confirmed implicitly — Monocle needs persistent metadata for series, and Datadog engineering articles place FoundationDB as the metadata store. | Inferred from [Monocle blog](https://www.datadoghq.com/blog/engineering/rust-timeseries-engine/) |

#### FoundationDB data model pattern

FoundationDB itself is a bare ordered KV store — no tables, no schema. Applications build their data models by encoding structure into key prefixes. From Husky articles, the pattern Datadog uses is:

```
Key:   <namespace>/<tenant_id>/<shard_id>/<time_partition>/...
Value: <metadata blob (event IDs, file paths, placement info)>
```

**Example — Husky event dedup IDs:**
- Event IDs stored in "separate Husky tables per shard" (a "table" in FoundationDB is just a key prefix).
- Partitioned by time with configurable TTL.
- Writers maintain in-memory LRU cache, lazily paging in time intervals from FoundationDB as needed.
- Commit is atomic: event data (to S3) + event IDs (to FoundationDB) in a single transaction.

### 3.5 Software Catalog Storage

The Software Catalog API supports CRUD operations on entities (upsert, list, delete). [API docs](https://docs.datadoghq.com/api/latest/software-catalog/)

#### What is documented

| Aspect | Detail |
|--------|--------|
| **Entity persistence** | Entities are persisted by Datadog's internal metadata systems. The API accepts entity definitions as YAML/JSON and returns them on query. Upsert semantics: creates a new entity or updates existing one matching `(kind, metadata.name)`. |
| **Schema validation** | Datadog validates entity definitions against JSON Schema for each `kind`. Invalid definitions are rejected. [Docs](https://docs.datadoghq.com/internal_developer_portal/software_catalog/entity_model/) |
| **Data sources** | Entities come from: (1) APM/USM/RUM auto-detection, (2) manual YAML via API/Git/Terraform, (3) imports from Backstage/ServiceNow. Auto-detected and manual data coexist and merge. |
| **Relationship storage** | `dependsOn`, `componentOf`, `implementedBy` references stored as part of the entity definition (`spec` section). These are **explicit, declared edges** — unlike Service Map edges which are computed from traces. |
| **Retention** | Entity definitions are persistent (no TTL). Span summaries and service statistics retained for 30 days. |
| **API operations** | Upsert entity definition, list entities (with filtering by kind, owner, tag), delete entity. |

#### What is NOT documented

Datadog does **not** publish:
- The physical database or schema used for Catalog entity storage.
- Whether Catalog uses FoundationDB directly, or a separate transactional store.
- How auto-detected entities (from APM inferred services) are merged with manual definitions internally.
- Whether `dependsOn` edges are stored as a graph or as embedded references within entity documents.

**Reasonable inference** (marked as such): Given that Datadog uses FoundationDB as a strongly-consistent metadata store for Husky (event IDs, shard placements) and likely for Monocle (series metadata), it is plausible that Catalog entity definitions are also backed by FoundationDB or a similar transactional KV store. The Catalog API's upsert-by-name semantics and ACID requirements (no duplicate entities, consistent reads after writes) align with FoundationDB's properties. However, this is **not confirmed** by any published source.

### 3.6 Service Map Dependency Storage

Service Map dependencies are **not stored as a persistent graph**. From official sources:

| Aspect | Detail | Source |
|--------|--------|--------|
| **Computation** | "By aggregating data from all the requests in your application, Datadog can represent... all the higher-level dependencies between services." Edges are computed from trace aggregation. | [Service Map blog](https://www.datadoghq.com/blog/service-map/) |
| **Underlying data** | The Agent computes precomputed **trace metrics** (`trace.<SPAN_NAME>.hits`, `.errors`, `.duration`) with tags `service`, `env`, `resource`. These per-service metrics are stored in Monocle. | [Trace Metrics docs](https://docs.datadoghq.com/tracing/metrics/metrics_namespace/) |
| **Dependency inference** | Service A→B edge exists when traces contain spans where A calls B (parent span service=A, child span service=B). This is derived at query time from trace data and/or precomputed trace metrics. | [Service Map docs](https://docs.datadoghq.com/tracing/services/services_map/) |
| **Retention** | Services age out after 30 days with no traces. Edges disappear when no recent traces show the dependency. | [Service Map docs](https://docs.datadoghq.com/tracing/services/services_map/) |
| **API access** | Service Dependencies API returns `{service → [dependencies]}` lists. This is likely a query over trace-derived data, not a read from a persistent graph table. | [API docs](https://docs.datadoghq.com/api/latest/service-dependencies/) |

**Key insight for PoC:** There is no separate "topology database" to replicate. The dependency graph is an emergent property of trace aggregation. To replicate this pattern, our PoC would compute service dependencies from traces at query time (or periodically materialize them from trace metrics).

### 3.7 RCA-Specific Storage Considerations

Watchdog RCA does **not** have a documented dedicated storage layer. From what is published:

| Aspect | What Watchdog reads | Storage it comes from |
|--------|-------------------|---------------------|
| **Service anomalies** | APM metrics (error rate, latency, hit rate) with anomaly baselines. Watchdog "computes a baseline of expected behavior" using "up to three weeks" of historical data. | Monocle (real-time metrics) + long-term metrics store. [Docs](https://docs.datadoghq.com/watchdog/) |
| **Service dependencies** | Which services call which — needed to distinguish root cause from impact. | Service Map / trace-derived graph (see 3.6 above). |
| **Deployment events** | APM Deployment Tracking captures `version` tag changes. Watchdog correlates anomaly onset with deployment time. | Event store (Husky) or APM-specific event storage. |
| **Infrastructure metrics** | Host CPU, memory, disk, AWS EC2 status. | Monocle (infra metrics from Agent). |
| **RUM data** | Frontend view latency and error rates, for impact assessment. | RUM event storage (likely Husky). |
| **Precomputed alerts** | "Watchdog returns pre-calculated alerts matching active search queries." Alerts are precomputed and stored. | Internal alert/anomaly store (not publicly documented). |

**No special topology tricks for RCA.** Unlike Dynatrace Davis which traverses a persistent Smartscape graph using fault-tree methodology, Watchdog RCA operates over **signals** (metrics, events, traces) rather than a stored topology graph. Its "knowledge of how components interact" is derived from the same runtime data (Service Map, tags, traces) that powers the rest of the platform. The ML models that identify causal relationships are not publicly documented.

### 3.8 Physical Model Diagram

```plantuml
!include https://raw.githubusercontent.com/plantuml-stdlib/C4-PlantUML/master/C4_Component.puml

LAYOUT_WITH_LEGEND()

title Datadog - Physical Data Stores

Person(agent, "Datadog Agent", "Collects metrics, traces, logs. Tags: DD_SERVICE, DD_ENV, DD_VERSION")

Container_Boundary(ingest, "Ingestion Layer") {
  Component(edge, "Edge / Intake", "HTTP/gRPC", "Receives data from agents")
  Component(kafka, "Apache Kafka", "Message Bus", "Separate topics for metrics, traces, logs, events")
}

System_Boundary(storage, "Storage Layer") {
  Component(mono, "Monocle (RTDB)", "Rust, LSM-tree", "Real-time metrics. Shard-per-core. (timeseries_id, ts, value). Trace metrics: trace.*.hits/errors/duration")
  Component(husky, "Husky", "Columnar on S3", "Events/logs. Exactly-once semantics. Writers consume Kafka, write columnar files to S3.")
  Component(trace, "Trace Store", "Internal", "Distributed traces (spans). Not publicly detailed.")
}

System_Boundary(meta, "Metadata Layer (FoundationDB)") {
  Component(fdb_husky, "Husky Metadata", "FoundationDB", "File visibility per tenant. Event dedup IDs (per shard, time-partitioned). Shard placements (tenant→shard, time-bounded).")
  Component(fdb_series, "Series Metadata", "FoundationDB (inferred)", "Timeseries IDs, tag indexes for Monocle.")
  Component(fdb_catalog, "Catalog Store", "Transactional KV (likely FDB)", "Entity definitions (v3 YAML). Kinds: service, datastore, queue, frontend, system, api. Relationships: dependsOn, componentOf, owner.")
}

Container_Boundary(derived, "Derived / Computed") {
  Component(svcmap, "Service Map", "Query-time", "Dependency graph computed from trace metrics. Not stored as persistent graph. 30-day TTL.")
  Component(watchdog, "Watchdog RCA", "ML", "Reads: Monocle metrics, Service Map deps, deployment events, RUM. Precomputes anomaly alerts. No dedicated topology store.")
}

Rel(agent, edge, "Sends telemetry")
Rel(edge, kafka, "Produces")

Rel(kafka, mono, "Metrics topics")
Rel(kafka, husky, "Event/log topics")
Rel(kafka, trace, "Trace topics")

Rel(husky, fdb_husky, "Commit file metadata + dedup IDs", "atomic txn")
Rel(mono, fdb_series, "Series metadata", "")
Rel(fdb_catalog, svcmap, "Entity metadata", "")

Rel(mono, svcmap, "Trace metrics (trace.*.hits)", "")
Rel(trace, svcmap, "Span data for deps", "")
Rel(fdb_catalog, svcmap, "Team/app grouping", "")

Rel(mono, watchdog, "Anomaly baselines", "")
Rel(svcmap, watchdog, "Service dependencies", "")
Rel(husky, watchdog, "Deployment events", "")

SHOW_LEGEND()

@enduml
```

## 4. Topology Usage for RCA (Watchdog)

### 4.1 Direct Usage

Watchdog RCA does **not** traverse a pre-computed topology graph like Dynatrace Davis. Instead, it:
1. Detects anomalies in APM/infrastructure metrics using ML-based anomaly detection (no manual thresholds).
2. Groups related anomalies into **stories**.
3. Uses its **learned model of application and infrastructure interactions** (from Service Map, infra tags, deployment events) to identify causal relationships.

Source: [Watchdog RCA docs](https://docs.datadoghq.com/watchdog/rca/), [Watchdog RCA blog](https://www.datadoghq.com/blog/datadog-watchdog-automated-root-cause-analysis/)

### 4.2 RCA Mechanism

| Step | Description | Data Sources |
|------|-------------|--------------|
| 1. Anomaly detection | Watchdog detects metric/error anomalies across services and infrastructure without manual thresholds. | APM metrics (error rate, latency, hit rate), infrastructure metrics (CPU, memory, disk), log patterns. |
| 2. Story creation | Related anomalies grouped into a story with time window and impacted entities. | Service Map nodes, infra hosts, RUM views. |
| 3. Root cause identification | RCA evaluates **state changes** that could cause degraded performance. Explicitly excludes degraded performance itself as root cause. | Deployment events (via APM Deployment Tracking), traffic metrics, AWS EC2 status checks, disk metrics. |
| 4. Impact analysis | Identifies indirectly affected services and end-user impact. | RUM view paths, downstream service dependencies. |
| 5. Evidence surfacing | Presents root cause + critical failure + impact with supporting evidence. | Traces, logs, infra metrics, deployment details. |

**RCA output structure (3 components):**
- **Root cause**: State change initiating performance issues (e.g., faulty deployment).
- **Critical failure**: Where and how the root cause first causes degraded performance (always latency or error rate increase).
- **Impact**: Services and users indirectly affected.

**Supported root cause types:**

| Root Cause Type | Detection Source |
|----------------|-----------------|
| Version changes (faulty deployment) | APM Deployment Tracking |
| Increased client traffic | Hit rate metrics |
| AWS instance failures | EC2 integration metrics |
| Disk space exhaustion | System disk metrics |

Planned: CPU saturation, memory leaks, more infrastructure causes.

**Requirements:** APM (mandatory). Unified Service Tagging (recommended).

### 4.3 Key Design Decisions

| Aspect | Dynatrace Davis | Datadog Watchdog RCA |
|--------|----------------|---------------------|
| **Approach** | Deterministic fault-tree traversal over explicit Smartscape graph (NASA/FAA methodology). | ML-based anomaly detection + correlation over derived topology, changes, and signals. |
| **Topology** | Reads pre-existing, agent-discovered Smartscape graph directly. | Uses learned model of service/infra interactions from traces + tags. No pre-built graph. |
| **Discovery** | Host-level: OneAgent discovers all processes/services on every host. | Trace-level: only instrumented services visible. Uninstrumented services are invisible. |
| **Root cause types** | Any entity in fault tree (host, process, service, network). | Specific root cause categories: deployments, traffic, infra failures. |
| **Infrastructure depth** | Deep: Service → Process Group → PGI → Host → Disk/Network. | Shallow: Service → Host (via tags). No process-level abstraction. |

## 5. Specific Cases

### 5.1 Load Balancing

#### Scenario Architecture

Microservice A calls Microservices B and C through HAProxy (L4, TCP) → Nginx (L7, HTTP). Both balancers clustered. Nginx routes `orders.myco.com` → B, `users.myco.com` → C.

#### Entity Mapping

| Scenario Element | Datadog Entity | Identity | Notes |
|-----------------|----------------|----------|-------|
| Microservice A | APM Service | `service:service-a`, `env:prod` | All instances share same `service` tag. No Process Group equivalent. |
| Microservice B | APM Service | `service:service-b`, `env:prod` | |
| Microservice C | APM Service | `service:service-c`, `env:prod` | |
| HAProxy (L4) — **uninstrumented** | Not in Service Map | Only `host` tag if agent on HAProxy hosts | **No SERVICE entity.** HAProxy is invisible in topology unless instrumented with APM. Only appears in host-level process monitoring. |
| HAProxy (L4) — **instrumented** | APM Service | `service:haproxy-frontend` | Requires explicit APM instrumentation. Then becomes normal Service Map node. |
| Nginx (L7) — **uninstrumented** | Not in Service Map | Only `host` tag if agent on Nginx hosts | Same as HAProxy. Vhost routing rules (`orders.myco.com`, `users.myco.com`) are **not modeled** in topology. |
| Nginx (L7) — **instrumented** | APM Service | `service:nginx-edge` | Requires APM instrumentation. With proper trace context propagation, intermediate spans show HTTP routing. |
| HAProxy hosts | Host (infra) | `host:haproxy-1`, `host:haproxy-2` | Only if Datadog Agent installed. |
| Nginx hosts | Host (infra) | `host:nginx-1`, `host:nginx-2` | Only if Datadog Agent installed. |
| Microservice A pods | Pod (K8s) | `pod_name:service-a-xyz` + `kube_namespace:...` | Multiple pods share `service:service-a` tag. |

#### Key Modeling Decisions

**HAProxy (L4) and Nginx (L7) — invisible unless instrumented.** Without APM instrumentation:
- Service Map shows **A → B** and **A → C** directly. Load balancers are not visible.
- Traces propagate through HAProxy transparently (TCP forwarding preserves headers).
- Nginx vhost routing rules are **not auto-detected** — unlike Dynatrace where OneAgent reads Nginx `server_name` config.

**With instrumentation:** HAProxy/Nginx become normal APM services. Request flow becomes **A → HAProxy → Nginx → B/C** with explicit spans.

**No vhost-level service splitting.** Dynatrace can create separate services per Nginx vhost (via `webServerName` detection). Datadog has no equivalent automatic mechanism. If Nginx is instrumented, it appears as a single service unless the instrumentation is configured to emit different `service` tags per vhost.

#### Dependencies

| From | To | Relationship | Notes |
|------|----|-------------|-------|
| service-a | service-b | `calls` (traces) | HAProxy/Nginx transparent if uninstrumented. |
| service-a | service-c | `calls` (traces) | |
| service-a | Pod/Host | `runs_on` (tag correlation) | `service:service-a` + `pod_name:...` |

#### Diagram

```plantuml
@startuml
skinparam linetype ortho
title Datadog Topology: Load Balancing Scenario

package "APM Services (Service Map)" #LightBlue {
  entity "SERVICE\nservice-a" as SVCA {
    service:service-a
    env:prod
  }
  entity "SERVICE\nservice-b" as SVCB {
    service:service-b
    env:prod
  }
  entity "SERVICE\nservice-c" as SVCC {
    service:service-c
    env:prod
  }
}

package "Load Balancers (uninstrumented)" #LightGray {
  entity "HAProxy\n(PROCESS on hosts)" as HAP {
    Not in Service Map
    L4 TCP: transparent
  }
  entity "Nginx\n(PROCESS on hosts)" as NGX {
    Not in Service Map
    L7 HTTP: vhosts not modeled
  }
}

package "Infrastructure" #LightGreen {
  entity "HOST\nhaproxy-1,2" as HHA
  entity "HOST\nnginx-1,2" as HN
  entity "POD\nservice-a pods" as PA
  entity "POD\nservice-b pods" as PB
  entity "POD\nservice-c pods" as PC
}

' Service calls (from traces — LBs invisible)
SVCA -right-> SVCB : "calls"
SVCA -right-> SVCC : "calls"

' Infra mapping (tags)
SVCA -down-> PA : "runs_on\n(tag correlation)"
SVCB -down-> PB : "runs_on"
SVCC -down-> PC : "runs_on"
HAP -down-> HHA : "runs_on"
NGX -down-> HN : "runs_on"

note bottom of HAP
  HAProxy: L4 TCP.
  Invisible in Service Map
  unless APM-instrumented.
  No vhost detection.
end note

note bottom of NGX
  Nginx: L7 HTTP.
  Same as HAProxy.
  Vhost routing rules
  NOT auto-detected
  (unlike Dynatrace OneAgent).
end note

@enduml
```

### 5.2 Communication Through Kafka Topic

#### Scenario Architecture

Microservice A (producer) → Kafka topic T → Microservice B (consumer). Kafka broker clustered on several hosts. Microservices A and B in K8s with multiple pods. Multiple partitions, each B pod consumes dedicated partitions.

#### Entity Mapping

| Scenario Element | Datadog Entity | Identity | Notes |
|-----------------|----------------|----------|-------|
| Microservice A (producer) | APM Service | `service:service-a`, `env:prod` | |
| Producer span | Trace span | `messaging.system=kafka`, `messaging.destination=T`, `span.kind=producer` | Span stored in Trace store. Queue entity inferred from peer tags. |
| Kafka topic T | **Queue** (Catalog, auto-inferred) | `peer.messaging.destination=T`, `peer.messaging.system=kafka` | Auto-inferred as `kind:queue` in Software Catalog via peer tag matching. Shown as external node in Service Map. [Docs](https://docs.datadoghq.com/internal_developer_portal/software_catalog/entity_model/native_entities/) |
| Kafka broker cluster | Host (infra, if agent installed) | `host:kafka-broker-1,2,3` | **No dedicated Kafka entity type.** Brokers are regular hosts. Kafka integration provides metrics (broker lag, replicas) but not topology entities. |
| Kafka partitions | Not modeled in topology | Partition-level metrics via Kafka integration. | Partitions are metric dimensions, not topology nodes. |
| Microservice B (consumer) | APM Service | `service:service-b`, `env:prod` | **Single service** — unlike Dynatrace which creates separate Listener + Consumer services. |
| Consumer span | Trace span | `messaging.system=kafka`, `messaging.destination=T`, `span.kind=consumer` | |
| K8s workloads A, B | K8s Deployment | `kube_deployment:service-a`, `kube_deployment:service-b` | |
| Pod-to-partition assignment | Not modeled | | Invisible to Datadog topology. |

#### Trace Context Propagation

Datadog propagates trace context through Kafka message headers (W3C Trace Context or Datadog headers):
- Producer span injects `x-datadog-trace-id` and `x-datadog-parent-id` into message headers.
- Consumer reads headers, creates child span in same trace.
- Result: single end-to-end trace from producer through consumer.

#### Single Consumer Service (vs Dynatrace's Two-Service Pattern)

Dynatrace creates **two services** per consumer Process Group: Queue Listener (dequeue counting) + Messaging Service (message processing). Datadog creates **one service** for the consumer with different span types:
- `kafka.receive` / `kafka.consume` (dequeue operation)
- `kafka.process` (message handling)

Both are spans within the same `service:service-b` service.

#### Dependencies

| From | To | Relationship | Detection |
|------|----|-------------|-----------|
| service-a | Queue (topic T) | `produces` | Trace span: `messaging.system=kafka`, `span.kind=producer` |
| Queue (topic T) | service-b | `consumed_by` | Trace span: `messaging.system=kafka`, `span.kind=consumer` |
| service-a | service-b | `calls` (implicit) | Same trace ID links producer and consumer spans |

#### Diagram

```plantuml
@startuml
skinparam linetype ortho
title Datadog Topology: Kafka Communication

package "APM Services" #LightBlue {
  entity "SERVICE\nservice-a (producer)" as SVCA {
    service:service-a
    env:prod
  }
  entity "SERVICE\nservice-b (consumer)" as SVCB {
    service:service-b
    env:prod
    --
    Single service (unlike
    Dynatrace's Listener +
    Consumer pattern)
  }
}

package "Queue (auto-inferred)" #Orange {
  entity "QUEUE\ntopic T" as QT {
    kind: queue (Catalog)
    peer.messaging.destination: T
    peer.messaging.system: kafka
  }
}

package "Infrastructure" #LightGreen {
  entity "K8S_DEPLOYMENT\nservice-a" as DA
  entity "K8S_DEPLOYMENT\nservice-b" as DB
  entity "HOST\nkafka-broker-1,2,3" as HK {
    No dedicated Kafka entity.
    Metrics via integration.
  }
}

SVCA -right-> QT : "produces\n(from trace span)"
QT -right-> SVCB : "consumed_by\n(from trace span)"

SVCA -down-> DA : "runs_on\n(tag correlation)"
SVCB -down-> DB : "runs_on"

note bottom of QT
  Auto-inferred from peer tags
  on APM spans.
  Partitions not modeled
  in topology (metrics only).
end note

note bottom of HK
  Kafka brokers: regular hosts.
  No dedicated entity type.
  Broker/partition metrics via
  Kafka integration, separate
  from Service Map.
end note

@enduml
```

### 5.3 Communication with Database

#### Scenario Architecture

PostgreSQL cluster: 1 primary + 2 standby replicas on 3 hosts. Logical DBs: db-a (Microservice A), db-b (Microservice B).

#### Key Concept: Trace-Driven DB Discovery

Datadog discovers databases through **APM trace instrumentation**, not through agents on DB servers:
- APM agent intercepts outgoing SQL calls (driver-level: JDBC, psycopg2, etc.).
- Extracts `db.system`, `db.name`, `net.peer.name`, `net.peer.port` from connection/span.
- **Datastore entity** auto-inferred in Software Catalog via peer tag matching (`peer.db.name`, `peer.db.system`).
- No separate DATABASE_SERVICE entity type (unlike Dynatrace's DATASTORE + DATABASE_SERVICE distinction).

**Database Monitoring (DBM)** is a separate product that monitors query performance, explain plans, and DB host metrics. DBM connects to APM via trace ID propagation in SQL comments (`DD_DBM_PROPAGATION_MODE`). DBM data is shown on APM Service pages (downstream DB dependencies), but DBM is **not part of the Service Map topology graph**. [Docs](https://docs.datadoghq.com/database_monitoring/connect_dbm_and_apm/)

#### Entity Mapping

| Scenario Element | Datadog Entity | Identity | Notes |
|-----------------|----------------|----------|-------|
| Microservice A | APM Service | `service:service-a` | Caller side |
| Microservice B | APM Service | `service:service-b` | Caller side |
| DB endpoint db-a | Datastore (Catalog, auto-inferred) | `peer.db.name=db-a`, `peer.db.system=postgresql` | External node in Service Map. Auto-inferred `kind:datastore` in Catalog. |
| DB endpoint db-b | Datastore (Catalog, auto-inferred) | `peer.db.name=db-b`, `peer.db.system=postgresql` | Separate datastore entity (different `peer.db.name`). |
| Primary host (db-prod-1) | Host (infra) | `host:db-prod-1` | Only if Datadog Agent installed on DB host. |
| Standby hosts (db-prod-2,3) | Host (infra) | `host:db-prod-2,3` | Only if Agent installed. |
| Replication topology | **Not modeled** | | Primary/standby relationship not part of Service Map or Catalog. Available only via DBM or PostgreSQL integration metrics. |

#### Primary vs Standby Replicas

Datadog does **not** model replication topology in Service Map:
- Only the connection endpoint (primary) appears as a datastore node.
- If services connect to different endpoints (primary for writes, standby for reads via different `net.peer.name`), each endpoint creates a **separate datastore entity**.
- Primary-replica relationships are invisible to topology. Only visible via DBM or PostgreSQL integration metrics.

#### Dependencies

| From | To | Relationship | Detection |
|------|----|-------------|-----------|
| service-a | Datastore (db-a) | `queries` | Trace span: `db.system=postgresql`, `db.name=db-a` |
| service-b | Datastore (db-b) | `queries` | Trace span: `db.system=postgresql`, `db.name=db-b` |

#### Diagram

```plantuml
@startuml
skinparam linetype ortho
title Datadog Topology: Database Communication

package "APM Services" #LightBlue {
  entity "SERVICE\nservice-a" as SVCA {
    service:service-a
    env:prod
  }
  entity "SERVICE\nservice-b" as SVCB {
    service:service-b
    env:prod
  }
}

package "Datastores (auto-inferred)" #Orange {
  entity "DATASTORE\npostgresql/db-a" as DSA {
    kind: datastore (Catalog)
    peer.db.name: db-a
    peer.db.system: postgresql
  }
  entity "DATASTORE\npostgresql/db-b" as DSB {
    kind: datastore (Catalog)
    peer.db.name: db-b
    peer.db.system: postgresql
  }
}

package "Infrastructure (optional)" #LightGreen {
  entity "HOST\ndb-prod-1 (primary)" as H1
  entity "HOST\ndb-prod-2,3 (standby)" as H2 {
    Replication hidden
    from topology
  }
}

SVCA -right-> DSA : "queries\n(from trace span)"
SVCB -right-> DSB : "queries\n(from trace span)"

H1 -left-> DSA : "hosts (implicit)"
H1 -left-> DSB : "hosts (implicit)"

note bottom of DSA
  Auto-inferred from peer tags.
  No agent required on DB host.
  No separate DATABASE_SERVICE
  (unlike Dynatrace).
  Replication topology not modeled.
end note

note bottom of H2
  Standby replicas: not in
  Service Map topology.
  Visible only via DBM
  or PostgreSQL integration.
end note

@enduml
```

#### Comparison with Dynatrace

| Aspect | Dynatrace | Datadog |
|--------|-----------|---------|
| **DB discovery** | OneAgent on DB host → PROCESS_GROUP + DATABASE_SERVICE | Trace instrumentation on caller → DATASTORE (auto-inferred) |
| **Entity types** | DATASTORE (caller's view) + DATABASE_SERVICE (traced calls) + `sql:postgres_instance` (extension) | Single Datastore entity (auto-inferred from peer tags) |
| **Replication** | Multiple PGIs if OneAgent on replicas. No dedicated replication model. | Single datastore per unique connection endpoint. Replicas hidden. |
| **DB-to-APM link** | SERVICE → DATABASE_SERVICE via `calls` edge in Smartscape | SERVICE → Datastore via trace spans. DBM → APM via SQL comment trace propagation. |
| **Infrastructure depth** | Full: DATABASE_SERVICE → PG → PGI → HOST | Shallow: Datastore is opaque endpoint. Host linkage only if Agent on DB server. |

### 5.4 Web and Mobile Applications

#### Scenario Architecture

Two client applications (Web and Mobile) communicate with different backend services. They belong to the RUM domain. Pages/views generate telemetry important for RCA.

#### Entity Mapping

| Scenario Element | Datadog Entity | Identity | Notes |
|-----------------|----------------|----------|-------|
| Web application | **Frontend** (Catalog, `kind:frontend`) + **RUM Application** | `metadata.name` in Catalog. Application name/ID in RUM. | `spec.type: browser`. Linked to RUM data by name/ID. [Docs](https://docs.datadoghq.com/real_user_monitoring/) |
| Mobile application | **Frontend** (Catalog, `kind:frontend`) + **RUM Application** | Same as web. | `spec.type: mobile` (Android, iOS, Flutter, React Native, etc.) |
| Web page | **RUM View** | URL pattern | Navigation event. Core Web Vitals tracked for web. |
| Mobile screen | **RUM View** | Screen name | Mobile vitals tracked (startup time, render, etc.) |
| User session | **RUM Session** | Session ID (UUID) | Max 4h duration, 15min inactivity timeout, max 10M events. |
| User interaction | **RUM Action** | Action name + type (click, tap, etc.) | Tracked within session. |
| Network request from app | **RUM Resource** | URL pattern | HTTP calls from frontend. |
| Frontend error | **RUM Error** | Error message/type | Crashes, JS errors, mobile errors. |
| Backend service | APM Service | `service:backend-api` | Backend handling frontend requests. |

#### RUM-to-APM Correlation

RUM and APM are linked through **trace ID injection**:
1. RUM SDK is configured with `allowedTracingUrls` (list of first-party backend origins).
2. For requests matching those URLs, RUM injects trace headers (`x-datadog-trace-id`, etc.).
3. Backend APM traces are tagged with frontend `session_id`, `view.id`, and `view.url_path_group`.
4. Result: bidirectional correlation — from RUM session → backend traces, and from backend trace → RUM session.

[Docs](https://docs.datadoghq.com/tracing/other_telemetry/rum/)

Sampling controlled via `traceSampleRate` initialization parameter.

#### RUM in Watchdog RCA

Watchdog RCA uses RUM data for **impact assessment**:
- When an APM anomaly is detected, RCA evaluates whether end-user views are impacted.
- RUM view paths and user impact metrics are included in the **Impact** section of RCA output.
- Users can pivot from RCA to Session Replay for deeper investigation.

[Docs](https://docs.datadoghq.com/watchdog/rca/)

#### RUM Telemetry Storage

RUM events (views, actions, resources, errors) are stored separately from APM traces:
- RUM events flow through Kafka-based ingestion.
- Stored in event/log storage systems (Husky or similar).
- Correlation with APM is via shared trace IDs and session/view tags.

Datadog does not publish a detailed physical schema for RUM storage.

#### Dependencies

| From | To | Relationship | Detection |
|------|----|-------------|-----------|
| Frontend (Web) | APM Service (backend-web) | `calls` | Trace ID injected via RUM SDK → matched in APM. |
| Frontend (Mobile) | APM Service (backend-mobile) | `calls` | Same mechanism via mobile SDK. |
| RUM View | Backend trace | correlation | `session_id` + `view.id` tags on backend traces. |

#### Diagram

```plantuml
@startuml
skinparam linetype ortho
title Datadog Topology: Web and Mobile Applications

package "RUM Domain" #LightYellow {
  entity "FRONTEND\nWeb App" as FWEB {
    kind: frontend
    spec.type: browser
    --
    RUM Application
  }
  entity "FRONTEND\nMobile App" as FMOB {
    kind: frontend
    spec.type: mobile
    --
    RUM Application
  }
  entity "RUM View\n(page/screen)" as VIEW {
    url / screen_name
    Core Web Vitals (web)
    Mobile Vitals (mobile)
  }
  entity "RUM Session" as SESS {
    session_id : UUID
    max 4h, 15min timeout
  }
}

package "APM Services" #LightBlue {
  entity "SERVICE\nbackend-web" as SVCW {
    service:backend-web
  }
  entity "SERVICE\nbackend-mobile" as SVCM {
    service:backend-mobile
  }
}

package "Software Catalog" #LightGray {
  entity "SYSTEM\ne-commerce" as SYS {
    groups frontends + services
  }
}

FWEB -down-> VIEW : "contains views"
FMOB -down-> VIEW : "contains views"
VIEW -down-> SESS : "part of session"

FWEB -right-> SVCW : "calls backend\n(trace ID injection\nvia allowedTracingUrls)"
FMOB -right-> SVCM : "calls backend\n(trace ID injection\nvia mobile SDK)"

SYS -down-> FWEB : "component"
SYS -down-> FMOB : "component"
SYS -down-> SVCW : "component"
SYS -down-> SVCM : "component"

note bottom of VIEW
  RUM events (views, actions,
  resources, errors) stored
  in event storage (Husky).
  Correlation to APM via
  shared trace_id + session_id.
end note

note right of SVCW
  Backend traces tagged with:
  - session_id
  - view.id
  - view.url_path_group
  from RUM correlation.
end note

@enduml
```
