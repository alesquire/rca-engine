# Coroot Topology Storage Architecture

<!-- TOC -->
* [Coroot Topology Storage Architecture](#coroot-topology-storage-architecture)
  * [1. Logical Data Structure](#1-logical-data-structure)
    * [1.1 Core Abstraction: World Model](#11-core-abstraction-world-model)
    * [1.2 Entity Types by Domain](#12-entity-types-by-domain)
      * [APM / Application Domain](#apm--application-domain)
      * [Infrastructure Domain](#infrastructure-domain)
      * [Database Domain](#database-domain)
      * [Connection / Dependency Domain](#connection--dependency-domain)
    * [1.3 Entity ID Format](#13-entity-id-format)
    * [1.4 Relationship Types](#14-relationship-types)
    * [1.5 Logical Model Diagram](#15-logical-model-diagram)
  * [2. Kubernetes Entities](#2-kubernetes-entities)
    * [2.1 K8s Entity Mapping](#21-k8s-entity-mapping)
    * [2.2 K8s Topology Diagram](#22-k8s-topology-diagram)
  * [3. Physical Data Structure](#3-physical-data-structure)
    * [3.1 Storage Engines Overview](#31-storage-engines-overview)
    * [3.2 Metadata Store (SQLite / PostgreSQL)](#32-metadata-store-sqlite--postgresql)
    * [3.3 Metrics Store (Prometheus or ClickHouse)](#33-metrics-store-prometheus-or-clickhouse)
    * [3.4 ClickHouse Telemetry Tables](#34-clickhouse-telemetry-tables)
    * [3.5 Physical Model Diagram](#35-physical-model-diagram)
  * [4. Topology Usage for RCA](#4-topology-usage-for-rca)
    * [4.1 Direct Usage](#41-direct-usage)
    * [4.2 RCA Mechanism](#42-rca-mechanism)
    * [4.3 Key Design Decisions](#43-key-design-decisions)
  * [5. Specific Cases](#5-specific-cases)
    * [5.1 Load Balancing](#51-load-balancing)
    * [5.2 Communication Through Kafka Topic](#52-communication-through-kafka-topic)
    * [5.3 Communication with Database](#53-communication-with-database)
    * [5.4 Web and Mobile Applications](#54-web-and-mobile-applications)
<!-- TOC -->

## 1. Logical Data Structure

### 1.1 Core Abstraction: World Model

Coroot builds a complete in-memory model called **World** on every query. World is constructed by the `Constructor.LoadWorld()` method that executes 244+ Prometheus queries, merges results with K8s metadata, and returns a graph of Applications, Instances, Nodes, and Connections. [Source](https://pkg.go.dev/github.com/coroot/coroot/constructor)

There is **no persistent topology database**. The topology is **reconstructed from time-series metrics every time** a user opens a dashboard or an inspection runs. The metrics themselves (collected via eBPF + kube-state-metrics) carry enough label information to rebuild the full graph.

### 1.2 Entity Types by Domain

#### APM / Application Domain

| Entity | Description | Primary Key / Key Rules |
|--------|-------------|------------------------|
| **Application** | Central abstraction. Multiple instances of the same program performing the same function. Groups containers into a logical service. Covers both user services and infrastructure services (databases, caches). | `ApplicationId{ClusterId, Namespace, Kind, Name}`. For K8s: Kind = Deployment\|StatefulSet\|DaemonSet\|CronJob, Name = workload name. For non-K8s: grouped by container/systemd unit name. [Docs](https://coroot.com/blog/engineering/getting-started-with-coroot-concepts-and-terminology/) |
| **Instance** | Single running copy of an Application. Maps to a K8s Pod or a standalone container/process. Owns one or more Containers. | `Instance.Name` — string, unique within Application. For K8s = pod name. Created via `app.GetOrCreateInstance(name, node)`. |
| **Container** | OS-level container within an Instance. | `Container{Id, Name}` — Id is the container runtime ID (Docker/containerd). |
| **ApplicationDeployment** | Rollout event: tracks version changes, instance counts (desired/ready/updated), status timeline. | Identified by hash of version metadata. Created at deploy time, linked to Application. |
| **External Endpoint** | Destination discovered via network traffic that is not instrumented by Coroot. Represents third-party services or uninstrumented internal services. | Identified by FQDN or IP:port. [Docs](https://coroot.com/blog/engineering/getting-started-with-coroot-concepts-and-terminology/) |

#### Infrastructure Domain

| Entity | Description | Primary Key / Key Rules |
|--------|-------------|------------------------|
| **Node** | Physical machine, VM, or cloud instance. | `NodeId{MachineId, SystemUUID}` — composed from `/etc/machine-id` and DMI system UUID. Globally unique. [Source](https://pkg.go.dev/github.com/coroot/coroot/model) |

Coroot has a **flat infrastructure model** — no Host Groups, Hypervisors, Datacenters, or Network Interface entities. All infrastructure detail is captured as metric labels on Node (cloud provider, instance type, availability zone).

#### Database Domain

Coroot has dedicated sub-models for monitored databases. Each is a struct attached to the parent Application:

| Entity | Description | Primary Key |
|--------|-------------|-------------|
| **Postgres** | PostgreSQL cluster. Contains instances with roles (primary/standby), replication lag, query stats from `pg_stat_statements`. | Attached to Application. Instances identified by pod/container. [Docs](https://coroot.com/blog/engineering/advanced-postgres-monitoring/) |
| **Mysql** | MySQL instances with replication info. | Same pattern as Postgres. |
| **Mongodb** | MongoDB instances. | Same pattern. |
| **Redis** | Redis instances. | Same pattern. |
| **Memcached** | Memcached instances. | Same pattern. |
| **Rds** | AWS RDS instance (via coroot-cluster-agent). | Identified by AWS resource metadata. |
| **Elasticache** | AWS ElastiCache instance. | Identified by AWS resource metadata. |

#### Connection / Dependency Domain

| Entity | Description | Primary Key |
|--------|-------------|-------------|
| **AppToAppConnection** | Directed edge between two Applications. Carries traffic metrics by protocol, connection errors, latency, first/last seen timestamps. | `{Source *Application, Destination *Application}`. Derived from eBPF TCP connection tracing + conntrack NAT resolution. |
| **Connection** | Low-level connection from an Instance to a remote IP:port. Carries per-protocol traffic stats. | `{RemoteIp, RemotePort}` within an Instance. Resolves to a destination Application via `RemoteApplication()`. |

### 1.3 Entity ID Format

| Entity | ID Format | Example |
|--------|-----------|---------|
| Application | `ClusterId/Namespace/Kind/Name` | `prod-cluster/payments/Deployment/payment-service` |
| Application (non-K8s) | `ClusterId//standalone/container-name` | `bare-metal-1//standalone/nginx` |
| Node | `{MachineId, SystemUUID}` composite | Derived from `/etc/machine-id` + DMI UUID |
| Instance | String name within Application | `payment-service-7b8c9d-x2k4f` (pod name) |
| Container | Runtime container ID | `containerd://a1b2c3d4...` |

Application ID is the **primary topology key**. It is deterministic: same workload always gets the same ID. Custom application names can override the default via `coroot.com/custom-application-name` K8s annotation. [Docs](https://docs.coroot.com/configuration/custom-applications/)

### 1.4 Relationship Types

Coroot has a **single relationship type**: directed network connection (AppToAppConnection). All dependencies are discovered from actual TCP traffic, not declared.

| Relationship | How Discovered | Details |
|-------------|---------------|---------|
| **App → App** (call) | eBPF `sock:inet_sock_set_state` tracepoint captures all TCP state transitions. conntrack resolves K8s Service VIPs to actual pod IPs. | Carries per-protocol stats (HTTP, Postgres, Redis, etc.). [Docs](https://coroot.com/blog/engineering/building-a-service-map-using-ebpf/) |
| **App → External Endpoint** | Same eBPF mechanism. Destination IP does not resolve to any known Instance. | Labeled with FQDN if DNS resolution available. |
| **Instance → Node** (runs on) | Implicit via `Instance.Node` reference. Derived from K8s pod scheduling or process-to-host mapping. | Not a separate edge entity. |
| **Application → Deployment** | K8s metadata: kube-state-metrics labels. | Deployment/StatefulSet/DaemonSet association. |

There are no explicit `dependsOn`, `componentOf`, or `runsOn` relationship types. The topology is purely **connection-based**.

### 1.5 Logical Model Diagram

```plantuml
@startuml
skinparam linetype ortho

package "World (in-memory, per-query)" {
  class World {
    from, to : Time
    step : Duration
    +GetApplication(id) : Application
    +GetNode(name) : Node
  }

  class ApplicationId {
    ClusterId : string
    Namespace : string
    Kind : ApplicationKind
    Name : string
  }

  class Application {
    Id : ApplicationId
    Category : ApplicationCategory
    Settings : ApplicationSettings
    Instances : map[string]*Instance
    Connections : []*AppToAppConnection
    Deployments : []*ApplicationDeployment
    Incidents : []*ApplicationIncident
    Reports : map[AuditReportName]*AuditReport
    +IsK8s() : bool
    +IsDatabase() : bool
    +SLOStatus() : Status
    +ApplicationType() : ApplicationType
  }

  class Instance {
    Name : string
    Owner : *Application
    Node : *Node
    Containers : map[string]*Container
    +IsUp() : bool
    +ClusterRole() : TimeSeries
    +NodeName() : string
  }

  class Container {
    Id : string
    Name : string
  }

  class Node {
    ClusterId : string
    Id : NodeId
    +IsUp() : bool
    +IsAgentInstalled() : bool
    +GetName() : string
  }

  class AppToAppConnection {
    Source : *Application
    Destination : *Application
    +Status() : (Status, string)
    +HasConnectivityIssues() : bool
  }

  class Connection {
    RemoteIp : string
    RemotePort : string
    LastSeen : Time
    +RemoteApplication() : *Application
  }

  class ExternalEndpoint <<discovered>> {
    FQDN or IP:Port
  }

  class ApplicationDeployment {
    CreatedAt : Time
    +Hash() : string
    +Version() : string
  }

  class AuditReport {
    Name : AuditReportName
    Checks : map[CheckId]*Check
  }

  class Check {
    Status : Status
    Value : float32
    Message : string
  }
}

World "1" *-- "*" Application
World "1" *-- "*" Node
Application "1" *-- "*" Instance
Application "1" *-- "*" AppToAppConnection : Connections
Application "1" *-- "*" ApplicationDeployment
Application "1" *-- "*" AuditReport : Reports
Instance "1" *-- "*" Container
Instance "*" --> "1" Node : runs on
Instance "1" *-- "*" Connection
AppToAppConnection --> Application : Source
AppToAppConnection --> Application : Destination
Connection ..> Application : RemoteApplication()
Connection ..> ExternalEndpoint : if unresolved
Application --> ApplicationId : Id

@enduml
```

## 2. Kubernetes Entities

### 2.1 K8s Entity Mapping

Coroot does **not** maintain a separate K8s entity store. K8s metadata is used as labels to group containers into Applications.

| K8s Resource | Coroot Mapping | How Used |
|-------------|---------------|----------|
| **Namespace** | `ApplicationId.Namespace` | Part of Application identity. |
| **Deployment** | `ApplicationId.Kind = "Deployment"` | Defines Application kind. All pods of a Deployment = one Application. |
| **StatefulSet** | `ApplicationId.Kind = "StatefulSet"` | Same grouping logic. |
| **DaemonSet** | `ApplicationId.Kind = "DaemonSet"` | Same grouping logic. |
| **CronJob** | `ApplicationId.Kind = "CronJob"` | Same grouping logic. |
| **Pod** | `Instance` | One Pod = one Instance within its parent Application. |
| **Container** (within Pod) | `Container` | Nested within Instance. |
| **Node** | `Node` | Direct mapping. |
| **Service** (ClusterIP) | Not a separate entity | Transparent. eBPF + conntrack resolves Service VIP to actual pod IP. The Service itself is invisible in the topology. |
| **Ingress** | Not a separate entity | Traffic passes through; eBPF traces actual connections. |

Data source: `kube-state-metrics` exporter provides the labels that map containers → pods → workloads. [Docs](https://coroot.com/blog/engineering/building-a-service-map-using-ebpf/)

### 2.2 K8s Topology Diagram

```plantuml
@startuml
skinparam linetype ortho

package "Kubernetes Cluster" {
  package "Namespace: payments" {
    rectangle "Deployment: payment-svc" as dep1 {
      rectangle "Pod: payment-svc-abc" as pod1
      rectangle "Pod: payment-svc-def" as pod2
    }
    rectangle "StatefulSet: postgres" as ss1 {
      rectangle "Pod: postgres-0" as pod3
      rectangle "Pod: postgres-1" as pod4
    }
  }

  rectangle "Node: worker-1" as n1
  rectangle "Node: worker-2" as n2
}

package "Coroot Model" {
  rectangle "Application\npayments/Deployment/payment-svc" as app1 {
    rectangle "Instance: payment-svc-abc" as i1
    rectangle "Instance: payment-svc-def" as i2
  }
  rectangle "Application\npayments/StatefulSet/postgres" as app2 {
    rectangle "Instance: postgres-0" as i3
    rectangle "Instance: postgres-1" as i4
  }
  rectangle "Node: worker-1" as cn1
  rectangle "Node: worker-2" as cn2
}

pod1 ..> i1 : maps to
pod2 ..> i2 : maps to
pod3 ..> i3 : maps to
pod4 ..> i4 : maps to
n1 ..> cn1 : maps to
n2 ..> cn2 : maps to
dep1 ..> app1 : becomes Application
ss1 ..> app2 : becomes Application

i1 --> cn1 : runs on
i2 --> cn2 : runs on
i3 --> cn1 : runs on
i4 --> cn2 : runs on

app1 --> app2 : AppToAppConnection\n(discovered via eBPF)

@enduml
```

## 3. Physical Data Structure

### 3.1 Storage Engines Overview

Coroot uses a **multi-engine architecture** with clear separation of concerns:

| Store | Engine | Data Stored | Mandatory |
|-------|--------|-------------|-----------|
| **Metadata** | SQLite (default) or PostgreSQL | Project configs, Prometheus/ClickHouse connection settings, check configs, application settings | Yes |
| **Metrics** | Prometheus (default) or ClickHouse | Time-series metrics from coroot-node-agent, kube-state-metrics, coroot-cluster-agent | Yes |
| **Traces** | ClickHouse | OpenTelemetry spans (OTLP/HTTP) | Optional |
| **Logs** | ClickHouse | OpenTelemetry logs (OTLP/HTTP) | Optional |
| **Profiles** | ClickHouse | Continuous profiling data (custom HTTP protocol) | Optional |

[Architecture docs](https://docs.coroot.com/installation/architecture/)

**Key architectural point**: the **topology itself is not stored**. It is **computed on-the-fly** from metrics. Coroot maintains an on-disk metrics cache and treats the time-series DB as a backing store for cache updates.

### 3.2 Metadata Store (SQLite / PostgreSQL)

Default: embedded SQLite. Production recommendation: PostgreSQL. [Docs](https://docs.coroot.com/configuration/database/)

Stores: project configurations, data source connection strings, check/SLO configurations, application category assignments, custom application name overrides. No topology or telemetry data.

### 3.3 Metrics Store (Prometheus or ClickHouse)

Metrics are the **primary topology data source**. The coroot-node-agent exports Prometheus-format metrics. Key topology-relevant metrics:

| Metric | Description |
|--------|-------------|
| `container_net_tcp_successful_connects_total` | Outbound TCP connections per container, labeled with destination IP:port |
| `container_net_tcp_active_connections` | Current active connections |
| `container_net_tcp_listen_info` | Listening sockets per container |
| `container_net_tcp_bytes_sent_total` | Network traffic volume |
| `container_net_tcp_bytes_received_total` | Network traffic volume |

These metrics carry labels like `container_id`, `actual_destination` (conntrack-resolved), `destination`, enabling the Constructor to rebuild the full connection graph.

Compatible backends: Prometheus, VictoriaMetrics, Thanos, Grafana Mimir, or ClickHouse. [Docs](https://docs.coroot.com/configuration/prometheus/)

### 3.4 ClickHouse Telemetry Tables

Coroot auto-creates and manages its ClickHouse schema. In multi-tenancy mode, a dedicated database is created per project. [Docs](https://docs.coroot.com/configuration/clickhouse/)

**otel_traces** — OpenTelemetry spans

| Column | Type | Notes |
|--------|------|-------|
| Timestamp | DateTime64(9) | Span start |
| TraceId | String | |
| SpanId | String | |
| ParentSpanId | String | |
| ServiceName | LowCardinality(String) | |
| SpanName | LowCardinality(String) | |
| SpanKind | LowCardinality(String) | |
| Duration | Int64 | Nanoseconds |
| StatusCode | LowCardinality(String) | |
| ResourceAttributes | Map(String, String) | |
| SpanAttributes | Map(String, String) | |
| Events.Timestamp | Array(DateTime64) | |
| Events.Name | Array(String) | |

Engine: MergeTree. Partition: `toDate(Timestamp)`. Order: `(ServiceName, SpanName, toUnixTimestamp(Timestamp), TraceId)`. TTL: 7d default. [Source](https://coroot.com/blog/engineering/youre-overpaying-for-opentelemetrys-verbosity-by-at-least-30/)

**otel_logs** — OpenTelemetry logs

| Column | Type | Notes |
|--------|------|-------|
| Timestamp | DateTime64(9) | |
| TraceId | String | Correlation |
| ServiceName | LowCardinality(String) | |
| SeverityText | LowCardinality(String) | |
| Body | String | Log message |
| ResourceAttributes | Map(String, String) | |
| LogAttributes | Map(String, String) | |

Engine: MergeTree. Partition: `toDate(Timestamp)`. Order: `(ServiceName, SeverityText, toUnixTimestamp(Timestamp), TraceId)`. [Source](https://coroot.com/blog/size-capped-telemetry-storage-with-clickhouse-and-coroot/)

**profiling_samples** — Profiling measurements

| Column | Type | Notes |
|--------|------|-------|
| ServiceName | LowCardinality(String) | |
| Type | LowCardinality(String) | cpu, memory, etc. |
| Start | DateTime64 | Delta+ZSTD compressed |
| End | DateTime64 | Delta+ZSTD compressed |
| Labels | Map(String, String) | |
| StackHash | UInt64 | FK to profiling_stacks |
| Value | Int64 | Sample value |

**profiling_stacks** — Unique call stacks

| Column | Type | Notes |
|--------|------|-------|
| ServiceName | LowCardinality(String) | |
| Hash | UInt64 | PK |
| LastSeen | DateTime64 | |
| Stack | Array(String) | Function names |

Engine: ReplacingMergeTree (deduplicates stacks). [Source](https://coroot.com/blog/engineering/storing-continuous-profiling-data-in-clickhouse/)

### 3.5 Physical Model Diagram

```plantuml
@startuml
skinparam linetype ortho

package "Coroot Server" {
  rectangle "Constructor\n(builds World)" as constructor
  rectangle "Metrics Cache\n(on-disk)" as cache
  rectangle "Auditor\n(inspections)" as auditor
}

database "SQLite / PostgreSQL" as metadb {
  rectangle "projects" as t1
  rectangle "check_configs" as t2
  rectangle "app_settings" as t3
}

database "Prometheus / ClickHouse\n(metrics)" as metricsdb {
  rectangle "container_net_tcp_*" as m1
  rectangle "container_cpu_*" as m2
  rectangle "kube_*" as m3
  rectangle "node_*" as m4
}

database "ClickHouse\n(telemetry)" as chdb {
  rectangle "otel_traces" as ch1
  rectangle "otel_logs" as ch2
  rectangle "profiling_samples" as ch3
  rectangle "profiling_stacks" as ch4
}

rectangle "coroot-node-agent\n(eBPF, DaemonSet)" as agent
rectangle "coroot-cluster-agent\n(DB discovery)" as cagent
rectangle "OTel SDK / Collector" as otel

agent --> metricsdb : Prometheus Remote Write\nor scrape
agent --> chdb : logs (OTLP)
cagent --> metricsdb : DB metrics
otel --> chdb : traces, logs (OTLP/HTTP)
agent --> chdb : profiles (HTTP)

constructor --> cache : read/update
cache --> metricsdb : query
constructor --> metadb : read configs
auditor --> constructor : World

@enduml
```

## 4. Topology Usage for RCA

### 4.1 Direct Usage

The World model (topology graph) is the **primary input for RCA**. There is no separate RCA-specific topology store. The same `LoadWorld()` call that renders dashboards also feeds the RCA engine.

The inspection system (called **Auditor**) evaluates every Application against a set of predefined checks using the World model. Each Application gets an `AuditReport` with check results for: SLO, Instances, CPU, GPU, Memory, Storage, Network, Logs, JVM, .NET, Python, Postgres, MongoDB, MySQL, Memcached, Redis, Deployments. [Docs](https://docs.coroot.com/inspections/overview/)

### 4.2 RCA Mechanism

1. **SLO-based anomaly detection**: user defines Availability SLO (default: 99% requests without errors) and Latency SLO (default: 99% requests < 500ms). When SLO is violated, Coroot triggers investigation. [Docs](https://docs.coroot.com/inspections/slo/)
2. **Dependency graph traversal**: starting from the affected Application, Coroot traverses `AppToAppConnection` edges through the dependency chain (typical depth: ~5 levels for 50-service systems).
3. **Hypothesis validation**: at each hop, the system runs inspections (CPU, memory, storage, network, logs, DB-specific checks) and compares telemetry patterns with the detected anomaly using ML techniques (not LLMs).
4. **LLM summarization** (optional): after ML-based root cause identification, an LLM summarizes findings and suggests remediation steps. [Docs](https://coroot.com/blog/we-built-ai-powered-root-cause-analysis-that-actually-works/)

Inspections are split into two categories:
- **Symptom-based** (SLO, Postgres, Redis, etc.) — detect user-facing issues
- **Supplementary** (CPU, Memory, Network, Logs, etc.) — support cause analysis

[Docs](https://coroot.com/blog/engineering/app-centric-inspections/)

### 4.3 Key Design Decisions

| Decision | Detail |
|----------|--------|
| **No persistent topology store** | Topology is ephemeral, rebuilt per query from metrics. Eliminates staleness and consistency problems. |
| **eBPF-first discovery** | 100% coverage with no code instrumentation. Discovers all TCP connections at kernel level. |
| **Single relationship type** | Only network connections. No manual dependency declarations. Simplifies the model but limits non-network dependencies (e.g., shared filesystem). |
| **Application = unit of health** | All inspections, SLOs, and alerts are scoped to Application, not individual instances or containers. |
| **No RUM domain** | Coroot does not have Real User Monitoring. No frontend/mobile application entities. |
| **No business transaction model** | No concept of end-to-end business transactions spanning multiple services. |

## 5. Specific Cases

### 5.1 Load Balancing

**Architecture**: Microservice A → HAProxy (L4) → Nginx (L7) → Microservices B, C

**Coroot modeling**:

Coroot discovers all components via eBPF TCP connection tracing. Each component that runs as a separate process/container becomes an Application:

| Component | Coroot Entity |
|-----------|--------------|
| HAProxy cluster (multiple hosts) | Application `haproxy` with N Instances (one per host/pod) |
| Nginx cluster (multiple hosts) | Application `nginx` with N Instances |
| Microservice A | Application `service-a` |
| Microservice B | Application `service-b` |
| Microservice C | Application `service-c` |

**Dependencies discovered**:
- `service-a` → `haproxy` (AppToAppConnection)
- `haproxy` → `nginx` (AppToAppConnection)
- `nginx` → `service-b` (AppToAppConnection)
- `nginx` → `service-c` (AppToAppConnection)

**NAT resolution**: when HAProxy or Nginx perform DNAT, Coroot's eBPF agent queries the conntrack table to resolve the actual destination IP. For K8s Services, this resolves ClusterIP → pod IP. For bare metal, the agent reads the root namespace conntrack. [Docs](https://coroot.com/blog/engineering/a-deep-dive-into-service-to-service-communications/)

**L7 routing (vhosts)**: Coroot does not model vhost-level routing. Both `orders.myco.com` → service-b and `users.myco.com` → service-c appear as separate `nginx → service-b` and `nginx → service-c` connections, but the domain-level distinction is not captured unless OpenTelemetry traces carry this information in span attributes.

```plantuml
@startuml
rectangle "service-a\n(Application)" as A
rectangle "haproxy\n(Application, N instances)" as HAP
rectangle "nginx\n(Application, N instances)" as NGX
rectangle "service-b\n(Application)" as B
rectangle "service-c\n(Application)" as C

A --> HAP : TCP (eBPF)
HAP --> NGX : TCP (conntrack resolved)
NGX --> B : TCP (conntrack resolved)
NGX --> C : TCP (conntrack resolved)
@enduml
```

### 5.2 Communication Through Kafka Topic

**Architecture**: Microservice A (producer) → Kafka topic T → Microservice B (consumer), with Kafka broker replicas on multiple hosts, multiple partitions, services in K8s with multiple pods.

**Coroot modeling**:

| Component | Coroot Entity |
|-----------|--------------|
| Kafka broker (3 replicas) | Application `kafka` with 3 Instances (one per broker pod/host) |
| Microservice A (producer, multiple pods) | Application `service-a` with N Instances |
| Microservice B (consumer, multiple pods) | Application `service-b` with M Instances |

**Dependencies discovered**:
- `service-a` → `kafka` (AppToAppConnection). eBPF sees TCP connections from producer pods to broker pods.
- `kafka` → `service-b` — **not directly visible**. Kafka consumers initiate connections to brokers, so Coroot sees `service-b` → `kafka`, not the reverse.

**Limitations**:
- **No topic-level granularity**: Coroot sees TCP connections to Kafka brokers but does not parse the Kafka wire protocol to extract topic names. All communication appears as `app → kafka` regardless of topic.
- **No partition-level mapping**: individual partition-to-consumer assignments are not modeled.
- **No producer-consumer linking**: Coroot cannot link producer A to consumer B through a specific topic. They appear as two independent connections to the `kafka` Application.
- **Consumer group lag**: not natively tracked (would require JMX/Kafka exporter integration).

```plantuml
@startuml
rectangle "service-a\n(Application, N pods)" as A
rectangle "kafka\n(Application, 3 brokers)" as K
rectangle "service-b\n(Application, M pods)" as B

A --> K : TCP (producer connections)
B --> K : TCP (consumer connections)

note right of K
  Topic T, partitions, consumer
  groups are NOT modeled.
  Only TCP connections visible.
end note
@enduml
```

### 5.3 Communication with Database

**Architecture**: PostgreSQL cluster (3 hosts: 1 primary, 2 standby), two logical DBs (db-a, db-b). Microservice A uses db-a, Microservice B uses db-b.

**Coroot modeling**:

| Component | Coroot Entity |
|-----------|--------------|
| PostgreSQL cluster | Application `postgres` with 3 Instances |
| Instance postgres-0 | Instance with `ClusterRole = primary` (tracked via TimeSeries) |
| Instance postgres-1, postgres-2 | Instances with `ClusterRole = standby` |
| Microservice A | Application `service-a` |
| Microservice B | Application `service-b` |

**Dependencies discovered**:
- `service-a` → `postgres` (AppToAppConnection). eBPF traces TCP connections and parses PostgreSQL wire protocol for query metrics.
- `service-b` → `postgres` (AppToAppConnection).

**Enhanced monitoring** (via coroot-cluster-agent):
- Cluster role tracking: primary/standby status per Instance, with switchover detection. [Docs](https://coroot.com/blog/engineering/advanced-postgres-monitoring/)
- Replication lag per standby Instance.
- Query stats from `pg_stat_statements`.
- Connection usage and availability metrics.

**Limitations**:
- **No logical database distinction**: Coroot models the PostgreSQL cluster as one Application. `db-a` and `db-b` are not separate entities. Both `service-a` and `service-b` appear connected to the same `postgres` Application.
- **No schema/table-level modeling**: no visibility into which tables or schemas are accessed.

```plantuml
@startuml
rectangle "service-a\n(Application)" as A
rectangle "service-b\n(Application)" as B
rectangle "postgres\n(Application)" as PG {
  rectangle "postgres-0\nrole=primary" as pg0
  rectangle "postgres-1\nrole=standby" as pg1
  rectangle "postgres-2\nrole=standby" as pg2
}

A --> PG : TCP + PG wire protocol\n(eBPF)
B --> PG : TCP + PG wire protocol\n(eBPF)
pg1 --> pg0 : replication
pg2 --> pg0 : replication
@enduml
```

### 5.4 Web and Mobile Applications

**Coroot does not support RUM (Real User Monitoring).** There are no entities for web or mobile frontend applications, pages, views, user sessions, or client-side telemetry.

Coroot is a **backend-focused** observability tool. Client-side visibility is limited to:
- Discovering external inbound connections to backend services via eBPF.
- If a frontend application sends OpenTelemetry traces to Coroot, those traces are stored in ClickHouse `otel_traces` table and can be viewed, but there is no dedicated RUM entity model, page/view tracking, or client-side performance analysis.

This is a fundamental architectural difference from Datadog (which has RUM SDK, Session Replay, frontend Application entities) and Dynatrace (which has APPLICATION, USER_ACTION, USER_SESSION entities in Smartscape).
