# Data Model Q&A

<!-- TOC -->
* [Data Model Q&A](#data-model-qa)
  * [Q1. Service vs distinct entity types for DB/Queue — Closed](#q1-service-vs-distinct-entity-types-for-dbqueue--closed)
  * [Q3. Dependency target: Service + optional ServerAPI — Closed](#q3-dependency-target-service--optional-serverapi--closed)
  * [Q2. ServerAPI vs Endpoint granularity — Closed](#q2-serverapi-vs-endpoint-granularity--closed)
  * [Q4. RUM layer scope — Closed](#q4-rum-layer-scope--closed)
  * [Q6. Process/Cluster semantics — Closed](#q6-processcluster-semantics--closed)
    * [Option A — Homogeneous clusters only](#option-a--homogeneous-clusters-only)
    * [Option B — Heterogeneous cluster](#option-b--heterogeneous-cluster)
    * [Comparison](#comparison)
  * [Q7. Resource layer entities — Closed](#q7-resource-layer-entities--closed)
  * [Q8. Service vs ServiceInstance — Closed](#q8-service-vs-serviceinstance--closed)
    * [Option 1 diagram — Environment baked into Service identity](#option-1-diagram--environment-baked-into-service-identity)
    * [Option 3 diagram — Service + ServiceInstance](#option-3-diagram--service--serviceinstance)
    * [Option 1 vs Option 3 — Comparison](#option-1-vs-option-3--comparison)
    * [Option 4 — ServiceDefinition + Service (env-scoped) + version on Process](#option-4--servicedefinition--service-env-scoped--version-on-process)
    * [Full comparison](#full-comparison)
<!-- TOC -->

Clarification questions for step 2.1. Data Model elaboration.

| # | Topic | Status |
|---|-------|--------|
| Q1 | Service vs distinct entity types for DB/Queue | Closed |
| Q2 | ServerAPI vs Endpoint granularity | Closed |
| Q3 | Dependency target: Service + optional ServerAPI | Closed |
| Q4 | RUM layer scope | Closed |
| Q5 | Ownership layer scope | Skipped |
| Q6 | Process/Cluster semantics | Closed |
| Q7 | Resource layer entities | Closed |
| Q8 | Service vs ServiceInstance | Closed |

---

## Q1. Service vs distinct entity types for DB/Queue — Closed

**Context:** Current model has `Service` with `serviceType: Enum`. The open question from step description: *"Is it worth to have distinct entities for Service, Database and Queue (like DataDog does), or are they subtypes of Service?"*

**How candidates do it:**
- **Dynatrace**: Single `SERVICE` entity type with `serviceType` property (e.g., `DATABASE_SERVICE`, `MESSAGING_SERVICE`, `CUSTOM_SERVICE`). All participate uniformly in Smartscape topology. [Docs](https://docs.dynatrace.com/docs/observe/application-observability/services-classic/service-types)
- **DataDog**: Distinct entity kinds in Software Catalog: `service`, `datastore`, `queue`. Datastores and queues are "inferred entities" auto-detected from span peer tags (`peer.db.name`, `peer.messaging.destination`). They have different property sets. [Docs](https://docs.datadoghq.com/tracing/services/inferred_services/)
- **Coroot**: Single `Application` entity. DB/queue connections are detected but modeled as connection properties, not separate entity types.

**Recommendation:** Keep single `Service` entity with `serviceType` enum (Dynatrace approach). Reasons:
1. RCA graph algorithms treat all nodes uniformly — node type doesn't affect PPR, DoWhy GCM, or BARO
2. Simpler data model — one entity table, one set of relationships
3. Type-specific behavior (which metrics apply, which properties exist) is controlled by `serviceType` enum value
4. DataDog's separation is driven by UI/catalog concerns, not by RCA needs

**Trade-off:** With single entity, the model loses compile-time distinction (a dependency could point from Service to Service instead of Service to Database). This is acceptable for PoC.

**Decision:** Option C adopted. Single `Service` entity with `serviceType` enum. ServiceDependency is Service→Service with optional `toServerAPI` reference. Validated on AstroShop "Purchase" BT (see `data model.md` diagram). Key properties:
- `ServiceDependency.from`: Service (required)
- `ServiceDependency.to`: Service (required)
- `ServiceDependency.toServerAPI`: ServerAPI (optional, null for DB/Queue targets)
- `ServiceDependency.type`: Enum (gRPC, HTTP, SQL, REDIS, PUBLISH, CONSUME)

This also resolves Q3 — ServiceDependency is a first-class entity with `from`, `to`, `toServerAPI`, `type`.

---

## Q3. Dependency target: Service + optional ServerAPI — Closed

Resolved together with Q1. See decision above.

---

## Q2. ServerAPI vs Endpoint granularity — Closed

**Context:** Is ServerAPI = one endpoint or a group of endpoints?

**Decision:** Two distinct levels:
- **ServerAPI** (Service Layer) = aggregated logical pattern, e.g., `POST /checkout`. One per logical operation. Produced by URL normalization/clustering from raw Endpoints.
- **Endpoint** (Process Layer) = concrete URL on a specific process instance, e.g., `http://10.0.1.5:8080/checkout`. One per process.
- **Relationship**: ServerAPI `1` → `0..*` Endpoint (ServerAPI aggregates Endpoints across cluster processes).

---

## Q4. RUM layer scope — Closed

**Context:** What RUM entities to include and how to bridge RUM to backend?

**Decision:** Application is a **separate class** (not a Service), because its sub-entities are structurally different from Service's sub-entities.

RUM Layer entities:
- **Application** — web or mobile app. Separate class from Service.
- **View** — page (web) or screen (mobile). Optional sub-entity of Application. Used for impact analysis drill-down, not as dependency source.
- **Session** — user journey grouping Views.
- **Action** — user interaction within a View.

Bridge to Service Layer:
- **Application participates in Dependency as `from` source**, same as Service. Dependency.from is polymorphic (Service or Application).
- Application→backend is discovered via RUM-to-APM trace correlation (trace ID injection).
- View is not a dependency source — dependency is at Application level.

**Known debt:** Polymorphic `Dependency.from` (Service | Application) will create complexity in physical data model (step 2.2). Possible solutions: shared base table, union view, or nullable FKs.

---

## Q6. Process/Cluster semantics — Closed

**Context:** Current model has `Cluster` with `archetype: Enum` containing `Process` instances. Should Cluster group only homogeneous processes (same role) or also heterogeneous ones (different roles within one infrastructure unit)?

**Scenario from requirements:** *"DB with 3 replicas. 2 replicas in AZ1, 1 in AZ2. AZ1 down → 2 replicas (majority) down → DB becomes stale."*

**Additional scenario:** DB has a connection pooler/proxy (PgBouncer) in front of it. Microservice connects to PgBouncer, not directly to PostgreSQL nodes. How is this modeled at Service and Process layers?

### Option A — Homogeneous clusters only

Each Cluster contains identical-role processes. Different roles → different clusters. Endpoints and Peers shown.

```plantuml
@startuml
title Option A: Homogeneous Clusters (with Endpoints, Peers, PgBouncer)
top to bottom direction

skinparam object {
    BackgroundColor<<AccBlue>> #CCE5FF
    BackgroundColor<<PgGreen>> #CCFFCC
    BackgroundColor<<Neutral>> #F0F0F0
}

' ══════════════════════════════════════
' Service Layer (top)
' ══════════════════════════════════════

package "Service Layer" as SL {
    object "Accounting : Service" as acc_svc <<AccBlue>> {
        serviceType = MICROSERVICE
    }
    object "PostgreSQL : Service" as pg_svc <<PgGreen>> {
        serviceType = DATABASE
    }
    object "dep : ServiceDependency" as dep_sql <<Neutral>> {
        from = Accounting
        to = PostgreSQL
        type = SQL
    }
    acc_svc -r-> dep_sql
    dep_sql -r-> pg_svc
}

' ══════════════════════════════════════
' Process Layer (middle)
' ══════════════════════════════════════

package "Process Layer" as PL {

    object "Acc-Pods : Cluster" as acc_cl <<AccBlue>> {
        archetype = K8S_DEPLOYMENT
    }
    object "acc-pod-1 : Process" as acc1 <<AccBlue>>
    object "acc-pod-2 : Process" as acc2 <<AccBlue>>
    acc_cl *-d- acc1
    acc_cl *-d- acc2

    object "acc1-peer : Peer" as acc1_peer <<AccBlue>> {
        address = "pgbouncer.db:6432"
    }
    object "acc2-peer : Peer" as acc2_peer <<AccBlue>> {
        address = "pgbouncer.db:6432"
    }
    acc1 *-d- acc1_peer
    acc2 *-d- acc2_peer

    ' ── PG clusters (Option A: 3 separate clusters) ──

    object "PG-Primary : Cluster" as pg_primary_cl <<PgGreen>> {
        archetype = DB_PRIMARY
    }
    object "PG-Standbys : Cluster" as pg_standby_cl <<PgGreen>> {
        archetype = DB_STANDBY
    }
    object "PgBouncer-Pool : Cluster" as pgb_cl <<PgGreen>> {
        archetype = CONNECTION_PROXY
    }

    object "pg-node-1 : Process" as pg1 <<PgGreen>> {
        role = PRIMARY
    }
    object "pg-node-2 : Process" as pg2 <<PgGreen>> {
        role = STANDBY
    }
    object "pg-node-3 : Process" as pg3 <<PgGreen>> {
        role = STANDBY
    }
    object "pgbouncer : Process" as pgb <<PgGreen>> {
        role = PROXY
    }

    pg_primary_cl *-d- pg1
    pg_standby_cl *-d- pg2
    pg_standby_cl *-d- pg3
    pgb_cl *-d- pgb

    object "pg1-ep : Endpoint" as ep_pg1 <<PgGreen>> {
        address = "10.0.1.1:5432"
    }
    object "pg2-ep : Endpoint" as ep_pg2 <<PgGreen>> {
        address = "10.0.1.2:5432"
    }
    object "pg3-ep : Endpoint" as ep_pg3 <<PgGreen>> {
        address = "10.0.1.3:5432"
    }
    object "pgb-ep : Endpoint" as ep_pgb <<PgGreen>> {
        address = "10.0.2.1:6432"
    }

    pg1 *-d- ep_pg1
    pg2 *-d- ep_pg2
    pg3 *-d- ep_pg3
    pgb *-d- ep_pgb

    object "pgb-peer1 : Peer" as pgb_peer1 <<PgGreen>> {
        address = "10.0.1.1:5432"
    }
    object "pgb-peer2 : Peer" as pgb_peer2 <<PgGreen>> {
        address = "10.0.1.2:5432"
    }
    object "pgb-peer3 : Peer" as pgb_peer3 <<PgGreen>> {
        address = "10.0.1.3:5432"
    }
    pgb *-d- pgb_peer1
    pgb *-d- pgb_peer2
    pgb *-d- pgb_peer3

    ' ── ProcessDependency (inter-service) ──

    object "pd1 : ProcessDependency" as pd1 <<Neutral>> {
        from = acc-pod-1
        to = pgbouncer
        dependency = dep
        type = SQL
    }
    object "pd2 : ProcessDependency" as pd2 <<Neutral>> {
        from = acc-pod-2
        to = pgbouncer
        dependency = dep
        type = SQL
    }

    acc1 -d-> pd1
    pd1 -d-> pgb

    acc2 -d-> pd2
    pd2 -d-> pgb
}

' ══════════════════════════════════════
' Resource Layer (bottom)
' ══════════════════════════════════════

package "Resource Layer" as RL {
    object "host-az1-a : Resource" as h1 {
        az = AZ1
    }
    object "host-az1-b : Resource" as h2 {
        az = AZ1
    }
    object "host-az2-a : Resource" as h3 {
        az = AZ2
    }
}

' ══════════════════════════════════════
' Cross-layer links
' ══════════════════════════════════════

acc_svc -d-> acc_cl
pg_svc -d-> pg_primary_cl
pg_svc -d-> pg_standby_cl
pg_svc -d-> pgb_cl

pd1 .[#gray].> dep_sql : realizes
pd2 .[#gray].> dep_sql : realizes

acc1_peer .[#gray].> ep_pgb : matches
acc2_peer .[#gray].> ep_pgb : matches
pgb_peer1 .[#gray].> ep_pg1 : matches
pgb_peer2 .[#gray].> ep_pg2 : matches
pgb_peer3 .[#gray].> ep_pg3 : matches

pg1 -d-> h1
pg2 -d-> h2
pg3 -d-> h3

note bottom of pgb_cl
  PgBouncer is neither Primary
  nor Standby. Needs a 3rd cluster.
  3 clusters for one logical DB.
end note

@enduml
```

### Option B — Heterogeneous cluster

One Cluster groups all processes that form one infrastructure unit. Process `role` property distinguishes members. PgBouncer is just another process in the cluster.

```plantuml
@startuml
title Option B: Heterogeneous Cluster (with Endpoints, Peers, PgBouncer)
top to bottom direction

skinparam object {
    BackgroundColor<<AccBlue>> #CCE5FF
    BackgroundColor<<PgGreen>> #CCFFCC
    BackgroundColor<<Neutral>> #F0F0F0
}

' ══════════════════════════════════════
' Service Layer (top)
' ══════════════════════════════════════

package "Service Layer" as SL {
    object "Accounting : Service" as acc_svc <<AccBlue>> {
        serviceType = MICROSERVICE
    }
    object "PostgreSQL : Service" as pg_svc <<PgGreen>> {
        serviceType = DATABASE
    }
    object "dep : ServiceDependency" as dep_sql <<Neutral>> {
        from = Accounting
        to = PostgreSQL
        type = SQL
    }
    acc_svc -r-> dep_sql
    dep_sql -r-> pg_svc
}

' ══════════════════════════════════════
' Process Layer (middle)
' ══════════════════════════════════════

package "Process Layer" as PL {

    object "Acc-Pods : Cluster" as acc_cl <<AccBlue>> {
        archetype = K8S_DEPLOYMENT
    }
    object "acc-pod-1 : Process" as acc1 <<AccBlue>>
    object "acc-pod-2 : Process" as acc2 <<AccBlue>>
    acc_cl *-d- acc1
    acc_cl *-d- acc2

    object "acc1-peer : Peer" as acc1_peer <<AccBlue>> {
        address = "pgbouncer.db:6432"
    }
    object "acc2-peer : Peer" as acc2_peer <<AccBlue>> {
        address = "pgbouncer.db:6432"
    }
    acc1 *-d- acc1_peer
    acc2 *-d- acc2_peer

    ' ── PG cluster (Option B: single heterogeneous cluster) ──

    object "PG-Cluster : Cluster" as pg_cl <<PgGreen>> {
        archetype = POSTGRESQL
    }

    object "pgbouncer : Process" as pgb <<PgGreen>> {
        role = PROXY
    }
    object "pg-node-1 : Process" as pg1 <<PgGreen>> {
        role = PRIMARY
    }
    object "pg-node-2 : Process" as pg2 <<PgGreen>> {
        role = STANDBY
    }
    object "pg-node-3 : Process" as pg3 <<PgGreen>> {
        role = STANDBY
    }

    pg_cl *-d- pgb
    pg_cl *-d- pg1
    pg_cl *-d- pg2
    pg_cl *-d- pg3

    object "pgb-ep : Endpoint" as ep_pgb <<PgGreen>> {
        address = "10.0.2.1:6432"
    }
    object "pg1-ep : Endpoint" as ep_pg1 <<PgGreen>> {
        address = "10.0.1.1:5432"
    }
    object "pg2-ep : Endpoint" as ep_pg2 <<PgGreen>> {
        address = "10.0.1.2:5432"
    }
    object "pg3-ep : Endpoint" as ep_pg3 <<PgGreen>> {
        address = "10.0.1.3:5432"
    }

    pgb *-d- ep_pgb
    pg1 *-d- ep_pg1
    pg2 *-d- ep_pg2
    pg3 *-d- ep_pg3

    object "pgb-peer1 : Peer" as pgb_peer1 <<PgGreen>> {
        address = "10.0.1.1:5432"
    }
    object "pgb-peer2 : Peer" as pgb_peer2 <<PgGreen>> {
        address = "10.0.1.2:5432"
    }
    object "pgb-peer3 : Peer" as pgb_peer3 <<PgGreen>> {
        address = "10.0.1.3:5432"
    }
    pgb *-d- pgb_peer1
    pgb *-d- pgb_peer2
    pgb *-d- pgb_peer3

    ' ── ProcessDependency (inter-service) ──

    object "pd1 : ProcessDependency" as pd1 <<Neutral>> {
        from = acc-pod-1
        to = pgbouncer
        dependency = dep
        type = SQL
    }
    object "pd2 : ProcessDependency" as pd2 <<Neutral>> {
        from = acc-pod-2
        to = pgbouncer
        dependency = dep
        type = SQL
    }

    acc1 -d-> pd1
    pd1 -d-> pgb

    acc2 -d-> pd2
    pd2 -d-> pgb
}

' ══════════════════════════════════════
' Resource Layer (bottom)
' ══════════════════════════════════════

package "Resource Layer" as RL {
    object "host-az1-a : Resource" as h1 {
        az = AZ1
    }
    object "host-az1-b : Resource" as h2 {
        az = AZ1
    }
    object "host-az2-a : Resource" as h3 {
        az = AZ2
    }
}

' ══════════════════════════════════════
' Cross-layer links
' ══════════════════════════════════════

acc_svc -d-> acc_cl
pg_svc -d-> pg_cl

pd1 .[#gray].> dep_sql : realizes
pd2 .[#gray].> dep_sql : realizes

acc1_peer .[#gray].> ep_pgb : matches
acc2_peer .[#gray].> ep_pgb : matches
pgb_peer1 .[#gray].> ep_pg1 : matches
pgb_peer2 .[#gray].> ep_pg2 : matches
pgb_peer3 .[#gray].> ep_pg3 : matches

pg1 -d-> h1
pg2 -d-> h2
pg3 -d-> h3

@enduml
```

**How microservice-to-DB connection works across layers:**

| Layer | What is visible | PgBouncer |
|-------|----------------|-----------|
| Service | Accounting → PostgreSQL (ServiceDependency, type=SQL) | Invisible. Caller sees "PostgreSQL" as logical target |
| Process | ProcessDependency(acc-pod-1 → pgbouncer) realizes ServiceDependency. Intra-service: pgbouncer Peers(`10.0.1.x:5432`) → match pg-node Endpoints via Peer↔Endpoint | Visible as Process with role=PROXY inside PG-Cluster |
| Resource | pg-node-1 → host-az1-a, pg-node-2 → host-az1-b, pg-node-3 → host-az2-a | pgbouncer → its own host (omitted for brevity) |

**RCA trace through PgBouncer (fault scenario 5):**
1. Anomaly detected: Accounting SQL latency ↑ (Service Layer)
2. Drill to Process Layer: acc-pod Peers → pgbouncer Endpoint → pgbouncer Peers → pg-node Endpoints
3. pg-node-1, pg-node-2 on hosts in AZ1 → AZ1 down → 2/3 nodes lost → quorum broken
4. All visible within single PG-Cluster

### Comparison

| Aspect | Option A (Homogeneous) | Option B (Heterogeneous) |
|--------|----------------------|------------------------|
| PostgreSQL modeling | 2 clusters: PG-Primary (1 node), PG-Standbys (2 nodes) | 1 cluster: PG-Cluster (3 nodes with `role` property) |
| PgBouncer modeling | **3rd cluster** needed (PgBouncer-Pool). 3 clusters for one logical DB | Process with `role=PROXY` inside PG-Cluster. Natural fit |
| Kafka modeling | 2 clusters: Kafka-Brokers, ZK-Nodes. No way to link ZK→Kafka | 1 cluster: Kafka-Cluster (6 nodes with `role`). ZK→Broker internal |
| Fault scenario 5 (2 replicas down) | Must reason across 2-3 clusters to understand quorum loss | Single cluster — all nodes visible, quorum logic straightforward |
| k8s Deployment (3 Cart pods) | 1 cluster: Cart-Pods (homogeneous, clean fit) | 1 cluster: Cart-Pods (same, no difference for homogeneous case) |
| RCA trace through proxy | Peer→Endpoint chain crosses cluster boundaries | Peer→Endpoint chain stays within one cluster |
| Endpoint/Peer discovery | Matching works the same in both options | Same mechanism |
| Complexity | More clusters, needs inter-cluster relationships | Fewer clusters, `role` property on Process |

**Recommendation:** Option B. PgBouncer scenario reinforces this — in Option A, PgBouncer doesn't fit into either Primary or Standby cluster, forcing a 3rd cluster for a single DB. Option B keeps proxy, primary, and standbys as one infrastructure unit.

**Decision:** Option B adopted. Heterogeneous clusters. Cluster groups all processes of one infrastructure unit regardless of role. Process `role` property distinguishes members (PRIMARY, STANDBY, PROXY, BROKER, ZOOKEEPER etc.). Cluster `archetype` identifies the technology (POSTGRESQL, KAFKA, K8S_DEPLOYMENT etc.).

---

## Q7. Resource layer entities — Closed

**Context:** What entities does the Resource layer need?

**Decision:** Naive flat approach. Single `Resource` entity with properties:
- `host`: string — hostname or VM/node name
- `k8sCluster`: string [0..1] — Kubernetes cluster name (null if bare-metal/VM)
- `dataCenter`: string [0..1] — data center identifier
- `availabilityZone`: string [0..1] — AZ identifier

No separate entity types for Host, K8sCluster, DataCenter. All modeled as properties of one `Resource` class. Sufficient for fault scenario 5 (filter processes by AZ via their Resource). Can be decomposed into separate entities later if needed.

---

## Q8. Service vs ServiceInstance — Closed

**Context:** Current model has `Service` as a purely logical entity (e.g., "Payment Service"). But in real systems the same logical service may run in multiple environments (prod, staging) and in multiple versions simultaneously (canary, blue/green). Should we introduce `ServiceInstance` to represent "Payment Service v1.4.3 running in pre-production"?

**How candidates do it:**

**Dynatrace** — explicit two-level model ([Docs](https://docs.dynatrace.com/docs/observe/application-observability/services/services-concepts)):
- `SERVICE` — logical, spans hosts. Detected within a Process Group (PG is the detection boundary). Same code in different PGs → different services.
- `SERVICE_INSTANCE` — physical instantiation of SERVICE on a single PROCESS_GROUP_INSTANCE (and thus on a single host). One SERVICE has many SERVICE_INSTANCEs.
- Parallel to PROCESS_GROUP (logical) / PROCESS_GROUP_INSTANCE (physical per host).
- Key relationships: SERVICE → PROCESS_GROUP (`runsOn`), SERVICE_INSTANCE → PROCESS_GROUP_INSTANCE (`runs_on`), SERVICE_INSTANCE → HOST (`runs_on`).
- Environment/version are NOT what distinguishes SERVICE_INSTANCE. SI is per-host physical split. Environment is a management zone / tag concern.

**DataDog** — tag-driven, no ServiceInstance entity ([Docs](https://docs.datadoghq.com/getting_started/tagging/unified_service_tagging/)):
- `service` is identified by `(service, env)` tag pair. "order-service in prod" and "order-service in staging" are **separate APM services** because `env` tag differs.
- `version` (`DD_VERSION`) is a tag on traces/metrics, not a separate entity. Used for deployment tracking (Watchdog correlates anomaly onset with version change).
- No SERVICE_INSTANCE entity. Instance-level details (`host`, `pod_name`, `container_id`) are tags on traces/metrics.
- Result: environment is baked into service identity; version is a metric dimension.

**Coroot** — single `Application` entity, no instance concept.

**Analysis for our model:**

Our model already has two layers that partially cover this:
- `Service` (Service Layer) — logical: "Payment Service"
- `Process` (Process Layer) — physical instance: specific pod/container running Payment Service code

The question is whether there's a meaningful gap between these two levels.

| Scenario | Service only | Service + ServiceInstance |
|----------|-------------|--------------------------|
| Same service, 2 environments (prod, staging) | Two separate Service entities (like DataDog): "Payment (prod)", "Payment (staging)" | One Service "Payment", two ServiceInstances: "Payment/prod", "Payment/staging" |
| Canary deploy (v1.4 + v1.5 side by side) | One Service, version is a Process-level tag. Anomaly detection compares versions via process metrics. | One Service, two ServiceInstances per version. Each SI has its own metrics/anomalies. |
| RCA: "which version caused the regression?" | Must group processes by version tag, compare metrics | ServiceInstance already groups processes by version, direct comparison |
| Model complexity | Simpler. Service→Cluster→Process is enough. Version/env on Process or Cluster. | Extra entity. Service→ServiceInstance→Cluster→Process. More joins. |
| BT impact | BT references Service + ServerAPI. No change. | BT must reference ServiceInstance? Or still Service? Ambiguity. |

### Option 1 diagram — Environment baked into Service identity

Subset of AstroShop (Checkout → Cart → Valkey) in 2 environments. Each env is an independent topology.

```plantuml
@startuml
title Option 1: Environment in Service Identity (subset: Checkout → Cart → Valkey)
top to bottom direction

skinparam object {
    BackgroundColor<<Prod>> #CCE5FF
    BackgroundColor<<Staging>> #CCFFCC
    BackgroundColor<<Neutral>> #F0F0F0
}

package "prod topology" as PROD {

    object "Checkout : Service" as co_prod <<Prod>> {
        name = "Checkout"
        env = prod
        version = 1.4.0
        serviceType = MICROSERVICE
    }

    object "Cart : Service" as cart_prod <<Prod>> {
        name = "Cart"
        env = prod
        serviceType = MICROSERVICE
    }

    object "Valkey : Service" as valkey_prod <<Prod>> {
        name = "Valkey"
        env = prod
        serviceType = DATABASE
    }

    object "PlaceOrder : ServerAPI" as api_co_prod <<Prod>>
    object "GetCart : ServerAPI" as api_cart_prod <<Prod>>

    co_prod *-d- api_co_prod
    cart_prod *-d- api_cart_prod

    object "dep1 : ServiceDependency" as d1_prod <<Neutral>> {
        type = gRPC
    }
    object "dep2 : ServiceDependency" as d2_prod <<Neutral>> {
        type = REDIS
    }

    co_prod -d-> d1_prod
    d1_prod -d-> cart_prod
    d1_prod -r-> api_cart_prod
    cart_prod -d-> d2_prod
    d2_prod -d-> valkey_prod

    object "Checkout-Pods : Cluster" as co_cl_prod <<Prod>> {
        archetype = K8S_DEPLOYMENT
    }
    object "co-pod-1 : Process" as co_p1_prod <<Prod>>
    object "co-pod-2 : Process" as co_p2_prod <<Prod>>
    co_prod -d-> co_cl_prod
    co_cl_prod *-d- co_p1_prod
    co_cl_prod *-d- co_p2_prod
}

package "staging topology" as STAGING {

    object "Checkout : Service" as co_stg <<Staging>> {
        name = "Checkout"
        env = staging
        version = 1.5.0-rc1
        serviceType = MICROSERVICE
    }

    object "Cart : Service" as cart_stg <<Staging>> {
        name = "Cart"
        env = staging
        serviceType = MICROSERVICE
    }

    object "Valkey : Service" as valkey_stg <<Staging>> {
        name = "Valkey"
        env = staging
        serviceType = DATABASE
    }

    object "PlaceOrder : ServerAPI" as api_co_stg <<Staging>>
    object "GetCart : ServerAPI" as api_cart_stg <<Staging>>

    co_stg *-d- api_co_stg
    cart_stg *-d- api_cart_stg

    object "dep1 : ServiceDependency" as d1_stg <<Neutral>> {
        type = gRPC
    }
    object "dep2 : ServiceDependency" as d2_stg <<Neutral>> {
        type = REDIS
    }

    co_stg -d-> d1_stg
    d1_stg -d-> cart_stg
    d1_stg -r-> api_cart_stg
    cart_stg -d-> d2_stg
    d2_stg -d-> valkey_stg

    object "Checkout-Pods : Cluster" as co_cl_stg <<Staging>> {
        archetype = K8S_DEPLOYMENT
    }
    object "co-pod-1 : Process" as co_p1_stg <<Staging>>
    co_stg -d-> co_cl_stg
    co_cl_stg *-d- co_p1_stg
}

note bottom of PROD
  No link between prod and staging.
  Config (alert thresholds, ServerAPI
  definitions, ownership) must be
  duplicated and kept in sync manually.
end note

@enduml
```

### Option 3 diagram — Service + ServiceInstance

Same subset. Service is a shared template; ServiceInstance is the per-env runtime.

```plantuml
@startuml
title Option 3: Service + ServiceInstance (subset: Checkout → Cart → Valkey)
top to bottom direction

skinparam object {
    BackgroundColor<<Template>> #FFFFCC
    BackgroundColor<<Prod>> #CCE5FF
    BackgroundColor<<Staging>> #CCFFCC
    BackgroundColor<<Neutral>> #F0F0F0
}

' ══════════════════════════════════════
' Service level — shared templates (yellow)
' ══════════════════════════════════════

package "Service (template)" as SVC {
    object "Checkout : Service" as co_svc <<Template>> {
        name = "Checkout"
        serviceType = MICROSERVICE
        alertThreshold = 500ms
        owner = "team-checkout"
    }
    object "Cart : Service" as cart_svc <<Template>> {
        name = "Cart"
        serviceType = MICROSERVICE
    }
    object "Valkey : Service" as valkey_svc <<Template>> {
        name = "Valkey"
        serviceType = DATABASE
    }

    object "PlaceOrder : ServerAPI" as api_co <<Template>>
    object "GetCart : ServerAPI" as api_cart <<Template>>

    co_svc *-d- api_co
    cart_svc *-d- api_cart
}

' ══════════════════════════════════════
' ServiceInstance level — per-env runtime
' ══════════════════════════════════════

package "ServiceInstance (prod)" as SI_PROD {
    object "Checkout/prod : ServiceInstance" as co_prod <<Prod>> {
        env = prod
        version = 1.4.0
    }
    object "Cart/prod : ServiceInstance" as cart_prod <<Prod>> {
        env = prod
    }
    object "Valkey/prod : ServiceInstance" as valkey_prod <<Prod>> {
        env = prod
    }

    object "dep1 : ServiceDependency" as d1_prod <<Neutral>> {
        type = gRPC
        toServerAPI = PlaceOrder
    }
    object "dep2 : ServiceDependency" as d2_prod <<Neutral>> {
        type = REDIS
    }

    co_prod -r-> d1_prod
    d1_prod -r-> cart_prod
    cart_prod -d-> d2_prod
    d2_prod -d-> valkey_prod
}

package "ServiceInstance (staging)" as SI_STG {
    object "Checkout/staging : ServiceInstance" as co_stg <<Staging>> {
        env = staging
        version = 1.5.0-rc1
    }
    object "Cart/staging : ServiceInstance" as cart_stg <<Staging>> {
        env = staging
    }
    object "Valkey/staging : ServiceInstance" as valkey_stg <<Staging>> {
        env = staging
    }

    object "dep1 : ServiceDependency" as d1_stg <<Neutral>> {
        type = gRPC
        toServerAPI = PlaceOrder
    }
    object "dep2 : ServiceDependency" as d2_stg <<Neutral>> {
        type = REDIS
    }

    co_stg -r-> d1_stg
    d1_stg -r-> cart_stg
    cart_stg -d-> d2_stg
    d2_stg -d-> valkey_stg
}

' ══════════════════════════════════════
' Process level (only prod shown for brevity)
' ══════════════════════════════════════

package "Process (prod)" as PL_PROD {
    object "Checkout-Pods : Cluster" as co_cl_prod <<Prod>> {
        archetype = K8S_DEPLOYMENT
    }
    object "co-pod-1 : Process" as co_p1_prod <<Prod>>
    object "co-pod-2 : Process" as co_p2_prod <<Prod>>
    co_cl_prod *-d- co_p1_prod
    co_cl_prod *-d- co_p2_prod
}

' ══════════════════════════════════════
' Links: Service → ServiceInstance → Cluster
' ══════════════════════════════════════

co_svc -d-> co_prod
co_svc -d-> co_stg
cart_svc -d-> cart_prod
cart_svc -d-> cart_stg
valkey_svc -d-> valkey_prod
valkey_svc -d-> valkey_stg

co_prod -d-> co_cl_prod

@enduml
```

### Option 1 vs Option 3 — Comparison

| Aspect | Option 1 (env in Service) | Option 3 (Service + ServiceInstance) |
|--------|--------------------------|--------------------------------------|
| Shared config | No parent. Must duplicate alert thresholds, ownership, ServerAPI definitions per env | Service holds shared config. ServiceInstances inherit. |
| Per-env dependencies | ServiceDependency between Services (each env-scoped) | ServiceDependency between ServiceInstances |
| ServerAPI | Duplicated per env (N copies of PlaceOrder) | Defined once on Service. Referenced by ServiceDependency via toServerAPI. |
| RCA isolation | Full — separate topology graphs | Full — anomaly is on ServiceInstance level |
| Cross-env comparison | Compare unrelated entities, no structural link | Compare sibling ServiceInstances under same parent Service |
| "Which envs run this service?" | Query by name tag, hope for consistency | Navigate Service → ServiceInstances |
| Model complexity | Flat: Service → Cluster → Process | One extra level: Service → ServiceInstance → Cluster → Process |
| Identity | Service: (name, env) | Service: (name). ServiceInstance: (service, env) |

### Option 4 — ServiceDefinition + Service (env-scoped) + version on Process

**Rationale:** Version is a process-level attribute, not a service-level one. A blue-green or canary deployment has multiple versions running simultaneously within the same environment — this is a property of individual pods/containers, not of the service. Meanwhile, environment is a service-level concern: "Cart in prod" and "Cart in staging" are separate runtime topologies. Shared cross-env configuration (ownership, alert thresholds, ServerAPI definitions) belongs to a template entity referenced by all env-scoped Services.

**Entities:**
- **ServiceDefinition** — env-independent template. Holds: name, ownership, alert thresholds, ServerAPI definitions. ServiceGroup aggregates ServiceDefinitions (not Services).
- **Service** — runtime entity scoped to one environment. Identity: `(serviceDefinition, env)`. Holds env-specific config. ServiceDependency connects Services.
- **Process** — has `version: string` property. During canary, two Processes in the same Cluster have different versions.

**Chain:** ServiceGroup → ServiceDefinition → Service (per env) → Cluster → Process (has version)

```plantuml
@startuml
title Option 4: ServiceDefinition + Service (subset: Checkout → Cart → Valkey)
top to bottom direction

skinparam object {
    BackgroundColor<<Template>> #FFFFCC
    BackgroundColor<<Prod>> #CCE5FF
    BackgroundColor<<Staging>> #CCFFCC
    BackgroundColor<<Neutral>> #F0F0F0
}

' ══════════════════════════════════════
' ServiceDefinition level — shared templates (yellow)
' ══════════════════════════════════════

package "ServiceDefinition (shared)" as SDEF {
    object "Checkout : ServiceDefinition" as co_def <<Template>> {
        name = "Checkout"
        serviceType = MICROSERVICE
        alertThreshold = 500ms
        owner = "team-checkout"
    }
    object "Cart : ServiceDefinition" as cart_def <<Template>> {
        name = "Cart"
        serviceType = MICROSERVICE
    }
    object "Valkey : ServiceDefinition" as valkey_def <<Template>> {
        name = "Valkey"
        serviceType = DATABASE
    }

    object "PlaceOrder : ServerAPI" as api_co <<Template>>
    object "GetCart : ServerAPI" as api_cart <<Template>>

    co_def *-d- api_co
    cart_def *-d- api_cart
}

' ══════════════════════════════════════
' Service level — per-env runtime
' ══════════════════════════════════════

package "Service (prod)" as SVC_PROD {
    object "Checkout/prod : Service" as co_prod <<Prod>> {
        env = prod
    }
    object "Cart/prod : Service" as cart_prod <<Prod>> {
        env = prod
    }
    object "Valkey/prod : Service" as valkey_prod <<Prod>> {
        env = prod
    }

    object "dep1 : ServiceDependency" as d1_prod <<Neutral>> {
        type = gRPC
        toServerAPI = PlaceOrder
    }
    object "dep2 : ServiceDependency" as d2_prod <<Neutral>> {
        type = REDIS
    }

    co_prod -r-> d1_prod
    d1_prod -r-> cart_prod
    cart_prod -d-> d2_prod
    d2_prod -d-> valkey_prod
}

package "Service (staging)" as SVC_STG {
    object "Checkout/staging : Service" as co_stg <<Staging>> {
        env = staging
    }
    object "Cart/staging : Service" as cart_stg <<Staging>> {
        env = staging
    }
    object "Valkey/staging : Service" as valkey_stg <<Staging>> {
        env = staging
    }

    object "dep1 : ServiceDependency" as d1_stg <<Neutral>> {
        type = gRPC
        toServerAPI = PlaceOrder
    }
    object "dep2 : ServiceDependency" as d2_stg <<Neutral>> {
        type = REDIS
    }

    co_stg -r-> d1_stg
    d1_stg -r-> cart_stg
    cart_stg -d-> d2_stg
    d2_stg -d-> valkey_stg
}

' ══════════════════════════════════════
' Process level (prod only, showing canary)
' ══════════════════════════════════════

package "Process (prod)" as PL_PROD {
    object "Checkout-Pods : Cluster" as co_cl_prod <<Prod>> {
        archetype = K8S_DEPLOYMENT
    }
    object "co-pod-1 : Process" as co_p1_prod <<Prod>> {
        version = "1.4.0"
    }
    object "co-pod-2 : Process" as co_p2_prod <<Prod>> {
        version = "1.5.0-rc1"
    }
    co_cl_prod *-d- co_p1_prod
    co_cl_prod *-d- co_p2_prod
}

' ══════════════════════════════════════
' Links: ServiceDefinition → Service → Cluster
' ══════════════════════════════════════

co_def -d-> co_prod
co_def -d-> co_stg
cart_def -d-> cart_prod
cart_def -d-> cart_stg
valkey_def -d-> valkey_prod
valkey_def -d-> valkey_stg

co_prod -d-> co_cl_prod

note bottom of co_p2_prod
  Canary: two versions
  in same Cluster.
  Version is on Process,
  not on Service.
end note

@enduml
```

### Full comparison

| Aspect | Option 1 (env in Service) | Option 3 (Service+SI) | **Option 4 (ServiceDefinition+Service)** |
|--------|--------------------------|----------------------|------------------------------------------|
| Version location | Service property (can't model canary) | ServiceInstance property (can't model canary within same env) | **Process property** (correct — each pod has its own version) |
| Environment | In Service identity | On ServiceInstance | In Service identity |
| Shared config | Duplicated per env | On Service (template) | On ServiceDefinition |
| ServerAPI defined at | Duplicated per env | On Service (template) | On ServiceDefinition |
| ServiceGroup applies to | Service (env-scoped — wrong grouping) | Service (template — correct) | **ServiceDefinition** (correct) |
| Per-env dependencies | ServiceDependency between Services | ServiceDependency between SIs | ServiceDependency between Services |
| RCA isolation | Full — separate topology graphs | Full | Full — separate topology graphs per env |
| Cross-env comparison | No structural link | Navigate Service → SIs | Navigate ServiceDefinition → Services |
| Canary RCA | Cannot distinguish versions | Cannot distinguish within env | **Group Processes by version, compare metrics** |
| Entity chain | Service → Cluster → Process | Service → SI → Cluster → Process | ServiceDefinition → Service → Cluster → Process |
| Identity | Service: (name, env) | Service: (name), SI: (service, env) | ServiceDefinition: (name), Service: (definition, env) |

**Decision:** Option 4 adopted.
- **ServiceDefinition**: env-independent shared template. Owns ServerAPI definitions. ServiceGroup aggregates ServiceDefinitions.
- **Service**: runtime entity, identity = (serviceDefinition, env). ServiceDependency connects Services.
- **version**: property of Process (not Service or ServiceDefinition). Correctly models canary/blue-green where multiple versions coexist in same environment.
- This resolves Q8.
