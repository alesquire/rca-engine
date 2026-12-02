<!-- TOC -->
    * [Specific Scenarios](#specific-scenarios)
      * [Microservice communication with DB (logical DB and cluster)](#microservice-communication-with-db-logical-db-and-cluster)
      * [Microservices communicate trough load balancer](#microservices-communicate-trough-load-balancer)
      * [Microservices communicate trough Kafka Topics](#microservices-communicate-trough-kafka-topics)
      * [Microservice that contain multiple containers in one pod](#microservice-that-contain-multiple-containers-in-one-pod)
      * [Mobile Application communicate with k8s backend trough balancer](#mobile-application-communicate-with-k8s-backend-trough-balancer)
      * [BusinessTransaction modeling](#businesstransaction-modeling)
        * [Observations](#observations)
      * [Model OpenTelemetry AstroShop architecture](#model-opentelemetry-astroshop-architecture)
<!-- TOC -->

### Specific Scenarios

This document extends [data-model.md](data-model.md) and describes how data model is used to modes specific scenarios. 

#### Microservice communication with DB (logical DB and cluster)

Scenario: Accounting microservice (2 pods) connects to PostgreSQL through PgBouncer connection proxy. PostgreSQL cluster contains 1 primary and 2 standbys. Primary and one standby are in AZ1, one standby in AZ2. All belong to one heterogeneous Cluster (Q6 decision — Option B).

```plantuml
@startuml
title Microservice ↔ DB — All Layers
top to bottom direction

skinparam object {
    BackgroundColor<<Def>> #FFFFCC
    BackgroundColor<<Svc>> #CCE5FF
    BackgroundColor<<Proc>> #E0FFE0
    BackgroundColor<<PG>> #CCFFCC
    BackgroundColor<<Res>> #F0F0F0
    BackgroundColor<<Dep>> #E8E8E8
}

' ── Definition Layer ──
package "Definition Layer" as DL {
    object "Accounting : ServiceDefinition" as acc_def <<Def>> {
        serviceType = GENERAL
    }
    object "PostgreSQL : ServiceDefinition" as pg_def <<Def>> {
        serviceType = DATABASE
    }
}

' ── Service Layer ──
package "Service Layer" as SL {
    object "Accounting/prod : Service" as acc_svc <<Svc>> {
        env = prod
    }
    object "PostgreSQL/prod : Service" as pg_svc <<Svc>> {
        env = prod
    }
    object "dep : ServiceDependency" as dep_sql <<Dep>> {
        type = SQL
        toServerAPI = null
    }
    acc_svc -r-> dep_sql : from
    dep_sql -r-> pg_svc : to
}

' ── Process Layer ──
package "Process Layer" as PL {
    object "Acc-Pods : Cluster" as acc_cl <<Proc>> {
        archetype = K8S_DEPLOYMENT
    }
    object "acc-pod-1 : Process" as acc1 <<Proc>>
    object "acc-pod-2 : Process" as acc2 <<Proc>>
    acc_cl *-d- acc1
    acc_cl *-d- acc2

    object "acc1-peer : Peer" as acc1_peer <<Proc>> {
        address = "pgbouncer.db:6432"
    }
    object "acc2-peer : Peer" as acc2_peer <<Proc>> {
        address = "pgbouncer.db:6432"
    }
    acc1 *-d- acc1_peer
    acc2 *-d- acc2_peer

    object "PG-Cluster : Cluster" as pg_cl <<PG>> {
        archetype = POSTGRESQL
    }
    object "pgbouncer : Process" as pgb <<PG>> {
        role = PROXY
    }
    object "pg-node-1 : Process" as pg1 <<PG>> {
        role = PRIMARY
    }
    object "pg-node-2 : Process" as pg2 <<PG>> {
        role = STANDBY
    }
    object "pg-node-3 : Process" as pg3 <<PG>> {
        role = STANDBY
    }
    pg_cl *-d- pgb
    pg_cl *-d- pg1
    pg_cl *-d- pg2
    pg_cl *-d- pg3

    object "pgb-ep : Endpoint" as ep_pgb <<PG>> {
        address = "10.0.2.1:6432"
    }
    pgb *-d- ep_pgb

    object "pg1-ep : Endpoint" as ep_pg1 <<PG>> {
        address = "10.0.1.1:5432"
    }
    object "pg2-ep : Endpoint" as ep_pg2 <<PG>> {
        address = "10.0.1.2:5432"
    }
    object "pg3-ep : Endpoint" as ep_pg3 <<PG>> {
        address = "10.0.1.3:5432"
    }
    pg1 *-d- ep_pg1
    pg2 *-d- ep_pg2
    pg3 *-d- ep_pg3

    object "pd1 : ProcessDependency" as pd1 <<Dep>> {
        type = SQL
    }
    object "pd2 : ProcessDependency" as pd2 <<Dep>> {
        type = SQL
    }
    acc1 -d-> pd1
    pd1 -d-> pgb
    acc2 -d-> pd2
    pd2 -d-> pgb
}

' ── Resource Layer ──
package "Resource Layer" as RL {
    object "host-az1-a : Resource" as h1 <<Res>> {
        az = AZ1
    }
    object "host-az1-b : Resource" as h2 <<Res>> {
        az = AZ1
    }
    object "host-az2-a : Resource" as h3 <<Res>> {
        az = AZ2
    }
}

' ── Cross-layer links ──
acc_def -d-> acc_svc
pg_def -d-> pg_svc
acc_svc -d-> acc_cl
pg_svc -d-> pg_cl

pd1 .[#gray].> dep_sql : realizes
pd2 .[#gray].> dep_sql : realizes
acc1_peer .[#gray].> ep_pgb : matches

pg1 -d-> h1
pg2 -d-> h2
pg3 -d-> h3

@enduml
```

**Key points:**
- **Service Layer**: Accounting→PostgreSQL is one ServiceDependency (type=SQL). PgBouncer is invisible — caller sees "PostgreSQL" as logical target
- **Process Layer**: PostgreSQL is a heterogeneous Cluster with 4 processes (PROXY, PRIMARY, 2×STANDBY). ProcessDependency goes acc→pgbouncer (the actual connection target). Internal PgBouncer→pg-node routing is within the cluster
- **Resource Layer**: pg-node-1 and pg-node-2 in AZ1, pg-node-3 in AZ2. AZ1 down → 2/3 nodes lost → quorum broken (fault scenario 5)

#### Microservices communicate trough load balancer

Scenario: Frontend calls Product Catalog through an Nginx load balancer. The LB is modeled as a separate Service (serviceType=GENERAL) at Service Layer — it must be identifiable as a root cause (fault scenario 2: LB misconfiguration).

```plantuml
@startuml
title Microservices through Load Balancer — All Layers
top to bottom direction

skinparam object {
    BackgroundColor<<Def>> #FFFFCC
    BackgroundColor<<Svc>> #CCE5FF
    BackgroundColor<<LB>> #FFE0CC
    BackgroundColor<<Proc>> #E0FFE0
    BackgroundColor<<Res>> #F0F0F0
    BackgroundColor<<Dep>> #E8E8E8
}

' ── Definition Layer ──
package "Definition Layer" as DL {
    object "Frontend : ServiceDefinition" as fe_def <<Def>> {
        serviceType = GENERAL
    }
    object "API Gateway : ServiceDefinition" as gw_def <<Def>> {
        serviceType = GENERAL
    }
    object "Product Catalog : ServiceDefinition" as pc_def <<Def>> {
        serviceType = GENERAL
    }
}

' ── Service Layer ──
package "Service Layer" as SL {
    object "Frontend/prod : Service" as fe_svc <<Svc>> {
        env = prod
    }
    object "API Gateway/prod : Service" as gw_svc <<LB>> {
        env = prod
    }
    object "Product Catalog/prod : Service" as pc_svc <<Svc>> {
        env = prod
    }

    object "ListProducts : ServerAPI" as api_list <<Svc>>
    pc_svc *-d- api_list

    object "dep1 : ServiceDependency" as d1 <<Dep>> {
        type = HTTP
        toServerAPI = null
    }
    object "dep2 : ServiceDependency" as d2 <<Dep>> {
        type = HTTP
        toServerAPI = ListProducts
    }

    fe_svc -d-> d1 : from
    d1 -d-> gw_svc : to
    gw_svc -d-> d2 : from
    d2 -d-> pc_svc : to
    d2 -r-> api_list
}

' ── Process Layer ──
package "Process Layer" as PL {
    object "FE-Pods : Cluster" as fe_cl <<Proc>> {
        archetype = K8S_DEPLOYMENT
    }
    object "fe-pod-1 : Process" as fe1 <<Proc>>
    fe_cl *-d- fe1

    object "fe1-peer : Peer" as fe1_peer <<Proc>> {
        address = "gw.lb:443"
    }
    fe1 *-d- fe1_peer

    object "GW-Pods : Cluster" as gw_cl <<LB>> {
        archetype = K8S_DEPLOYMENT
    }
    object "nginx-1 : Process" as gw1 <<LB>>
    object "nginx-2 : Process" as gw2 <<LB>>
    gw_cl *-d- gw1
    gw_cl *-d- gw2

    object "gw1-ep : Endpoint" as ep_gw1 <<LB>> {
        address = "10.0.1.1:443"
    }
    object "gw2-ep : Endpoint" as ep_gw2 <<LB>> {
        address = "10.0.1.2:443"
    }
    gw1 *-d- ep_gw1
    gw2 *-d- ep_gw2

    object "gw1-peer : Peer" as gw1_peer <<LB>> {
        address = "10.0.2.1:8080"
    }
    object "gw2-peer : Peer" as gw2_peer <<LB>> {
        address = "10.0.2.2:8080"
    }
    gw1 *-d- gw1_peer
    gw2 *-d- gw2_peer

    object "PC-Pods : Cluster" as pc_cl <<Proc>> {
        archetype = K8S_DEPLOYMENT
    }
    object "pc-pod-1 : Process" as pc1 <<Proc>>
    object "pc-pod-2 : Process" as pc2 <<Proc>>
    pc_cl *-d- pc1
    pc_cl *-d- pc2

    object "pc1-ep : Endpoint" as ep_pc1 <<Proc>> {
        address = "10.0.2.1:8080"
    }
    object "pc2-ep : Endpoint" as ep_pc2 <<Proc>> {
        address = "10.0.2.2:8080"
    }
    pc1 *-d- ep_pc1
    pc2 *-d- ep_pc2

    object "pd1 : ProcessDependency" as pd1 <<Dep>> {
        type = HTTP
    }
    object "pd2 : ProcessDependency" as pd2 <<Dep>> {
        type = HTTP
    }
    fe1 -d-> pd1
    pd1 -d-> gw1
    gw1 -d-> pd2
    pd2 -d-> pc1
}

' ── Resource Layer ──
package "Resource Layer" as RL {
    object "node-1 : Resource" as r1 <<Res>> {
        host = "k8s-node-1"
    }
    object "node-2 : Resource" as r2 <<Res>> {
        host = "k8s-node-2"
    }
}

' ── Cross-layer links ──
fe_def -d-> fe_svc
gw_def -d-> gw_svc
pc_def -d-> pc_svc
fe_svc -d-> fe_cl
gw_svc -d-> gw_cl
pc_svc -d-> pc_cl

pd1 .[#gray].> d1 : realizes
pd2 .[#gray].> d2 : realizes
fe1_peer .[#gray].> ep_gw1 : matches
gw1_peer .[#gray].> ep_pc1 : matches
gw2_peer .[#gray].> ep_pc2 : matches

@enduml
```

**Key points:**
- **LB is a Service** — API Gateway has its own ServiceDefinition (GENERAL), its own Service, its own Cluster. Visible at Service Layer with two ServiceDependencies: Frontend→GW and GW→ProductCatalog
- **RCA for fault scenario 2** — LB misconfiguration is detectable: anomaly on GW Service's metrics, traced to deployment event on GW. One GW Peer routes to correct backend, the other to a wrong destination
- **Process Layer** — GW processes have both Endpoints (incoming from Frontend) and Peers (outgoing to Product Catalog). Peer↔Endpoint matching shows which backend each GW instance routes to

#### Microservices communicate trough Kafka Topics

Scenario: Checkout publishes order events to Kafka topic. Accounting and Fraud Detection consume from the same topic. Kafka runs as a 3-broker cluster.

```plantuml
@startuml
title Microservices through Kafka — All Layers
top to bottom direction

skinparam object {
    BackgroundColor<<Def>> #FFFFCC
    BackgroundColor<<Svc>> #CCE5FF
    BackgroundColor<<Kafka>> #FFE0CC
    BackgroundColor<<Proc>> #E0FFE0
    BackgroundColor<<Res>> #F0F0F0
    BackgroundColor<<Dep>> #E8E8E8
}

' ── Definition Layer ──
package "Definition Layer" as DL {
    object "Checkout : ServiceDefinition" as co_def <<Def>> {
        serviceType = GENERAL
    }
    object "Kafka Orders : ServiceDefinition" as kf_def <<Def>> {
        serviceType = MESSAGING
    }
    object "Accounting : ServiceDefinition" as acc_def <<Def>> {
        serviceType = GENERAL
    }
    object "Fraud Detection : ServiceDefinition" as fraud_def <<Def>> {
        serviceType = GENERAL
    }
}

' ── Service Layer ──
package "Service Layer" as SL {
    object "Checkout/prod : Service" as co_svc <<Svc>> {
        env = prod
    }
    object "Kafka Orders/prod : Service" as kf_svc <<Kafka>> {
        env = prod
    }
    object "Accounting/prod : Service" as acc_svc <<Svc>> {
        env = prod
    }
    object "Fraud Detection/prod : Service" as fraud_svc <<Svc>> {
        env = prod
    }

    object "dep1 : ServiceDependency" as d1 <<Dep>> {
        type = PUBLISH
        toServerAPI = null
    }
    object "dep2 : ServiceDependency" as d2 <<Dep>> {
        type = CONSUME
        toServerAPI = null
    }
    object "dep3 : ServiceDependency" as d3 <<Dep>> {
        type = CONSUME
        toServerAPI = null
    }

    co_svc -d-> d1 : from
    d1 -d-> kf_svc : to
    kf_svc -d-> d2 : from
    d2 -d-> acc_svc : to
    kf_svc -d-> d3 : from
    d3 -d-> fraud_svc : to
}

' ── Process Layer ──
package "Process Layer" as PL {
    object "CO-Pods : Cluster" as co_cl <<Proc>> {
        archetype = K8S_DEPLOYMENT
    }
    object "co-pod-1 : Process" as co1 <<Proc>>
    co_cl *-d- co1

    object "co1-peer : Peer" as co1_peer <<Proc>> {
        topic = "orders"
        address = "kafka-bootstrap:9092"
    }
    co1 *-d- co1_peer

    object "Kafka-Cluster : Cluster" as kf_cl <<Kafka>> {
        archetype = KAFKA
    }
    object "broker-1 : Process" as br1 <<Kafka>> {
        role = BROKER
    }
    object "broker-2 : Process" as br2 <<Kafka>> {
        role = BROKER
    }
    object "broker-3 : Process" as br3 <<Kafka>> {
        role = BROKER
    }
    kf_cl *-d- br1
    kf_cl *-d- br2
    kf_cl *-d- br3

    object "br1-ep : Endpoint" as ep_br1 <<Kafka>> {
        address = "10.0.3.1:9092"
        topic = "orders"
    }
    br1 *-d- ep_br1

    object "Acc-Pods : Cluster" as acc_cl <<Proc>> {
        archetype = K8S_DEPLOYMENT
    }
    object "acc-pod-1 : Process" as acc1 <<Proc>>
    acc_cl *-d- acc1

    object "acc1-peer : Peer" as acc1_peer <<Proc>> {
        topic = "orders"
        address = "kafka-bootstrap:9092"
    }
    acc1 *-d- acc1_peer

    object "Fraud-Pods : Cluster" as fraud_cl <<Proc>> {
        archetype = K8S_DEPLOYMENT
    }
    object "fraud-pod-1 : Process" as fraud1 <<Proc>>
    fraud_cl *-d- fraud1

    object "fraud1-peer : Peer" as fraud1_peer <<Proc>> {
        topic = "orders"
        address = "kafka-bootstrap:9092"
    }
    fraud1 *-d- fraud1_peer

    object "pd1 : ProcessDependency" as pd1 <<Dep>> {
        type = PUBLISH
    }
    object "pd2 : ProcessDependency" as pd2 <<Dep>> {
        type = CONSUME
    }
    object "pd3 : ProcessDependency" as pd3 <<Dep>> {
        type = CONSUME
    }
    co1 -d-> pd1
    pd1 -d-> br1
    br1 -d-> pd2
    pd2 -d-> acc1
    br1 -d-> pd3
    pd3 -d-> fraud1
}

' ── Cross-layer links ──
co_def -d-> co_svc
kf_def -d-> kf_svc
acc_def -d-> acc_svc
fraud_def -d-> fraud_svc
co_svc -d-> co_cl
kf_svc -d-> kf_cl
acc_svc -d-> acc_cl
fraud_svc -d-> fraud_cl

pd1 .[#gray].> d1 : realizes
pd2 .[#gray].> d2 : realizes
pd3 .[#gray].> d3 : realizes
co1_peer .[#gray].> ep_br1 : matches

@enduml
```

**Key points:**
- **Service Layer**: Kafka is a Service with serviceType=MESSAGING. Two dependency types: PUBLISH (Checkout→Kafka) and CONSUME (Kafka→Consumer). Direction Kafka→Consumer models cause→effect for RCA
- **Process Layer**: Kafka cluster is heterogeneous with 3 BROKER processes. Producers and consumers connect via Peers with `topic` attribute. Endpoint on broker also carries `topic`
- **No ServerAPI on Kafka** — messaging services have no ServerAPI; the topic is an attribute on Peer/Endpoint at Process Layer
- **Fault scenario 5 pattern** — consumer can't connect to Kafka: consumption lag grows, consumer's consumed-messages metric drops to zero

#### Microservice that contain multiple containers in one pod
Scenario: Order Service runs as a k8s Deployment with 2 replicas. Each pod contains 3 containers: `order-app` (main business logic, gRPC server), `order-worker` (background job processor), `envoy-proxy` (sidecar for mTLS/observability). Order Service calls PostgreSQL.

```plantuml
@startuml
title Multi-Container Pod — All Layers
top to bottom direction

skinparam object {
    BackgroundColor<<Def>> #FFFFCC
    BackgroundColor<<Svc>> #CCE5FF
    BackgroundColor<<Proc>> #E0FFE0
    BackgroundColor<<Sidecar>> #FFE0CC
    BackgroundColor<<Res>> #F0F0F0
    BackgroundColor<<Dep>> #E8E8E8
    BackgroundColor<<DB>> #FFFFCC
}

' ══════════════════════════════════════
' Definition Layer
' ══════════════════════════════════════

package "Definition Layer" as DL {
    object "Order API : ServiceDefinition" as order_api_def <<Def>> {
        name = "Order API"
        serviceType = GENERAL
    }
    object "Order Worker : ServiceDefinition" as order_wrk_def <<Def>> {
        name = "Order Worker"
        serviceType = GENERAL
    }
    object "PostgreSQL : ServiceDefinition" as pg_def <<Def>> {
        name = "PostgreSQL"
        serviceType = DATABASE
    }
}

' ══════════════════════════════════════
' Service Layer
' ══════════════════════════════════════

package "Service Layer" as SL {
    object "Order API/prod : Service" as order_api_svc <<Svc>> {
        env = prod
    }
    object "PlaceOrder : ServerAPI" as api_place <<Svc>>
    order_api_svc *-d- api_place

    object "Order Worker/prod : Service" as order_wrk_svc <<Svc>> {
        env = prod
    }
    object "ProcessJob : ServerAPI" as api_job <<Svc>>
    order_wrk_svc *-d- api_job

    object "PostgreSQL/prod : Service" as pg_svc <<Svc>> {
        env = prod
    }

    object "dep1 : ServiceDependency" as dep1 <<Dep>> {
        type = SQL
        toServerAPI = null
    }

    order_api_svc -d-> dep1 : from
    dep1 -d-> pg_svc : to
}

' ══════════════════════════════════════
' Process Layer
' ══════════════════════════════════════

package "Process Layer" as PL {

    object "Order-Pods : Cluster" as order_cl <<Proc>> {
        archetype = K8S_DEPLOYMENT
    }

    ' ── Pod 1: 3 containers ──
    object "order-app-1 : Process" as app1 <<Proc>> {
        version = "2.1.0"
        role = APP
        pod = "order-pod-7f4a"
        container = "order-app"
    }
    object "order-worker-1 : Process" as wrk1 <<Proc>> {
        version = "2.1.0"
        role = WORKER
        pod = "order-pod-7f4a"
        container = "order-worker"
    }
    object "envoy-1 : Process" as envoy1 <<Sidecar>> {
        version = "1.28.0"
        role = SIDECAR
        pod = "order-pod-7f4a"
        container = "envoy-proxy"
    }

    ' ── Pod 2: 3 containers ──
    object "order-app-2 : Process" as app2 <<Proc>> {
        version = "2.1.0"
        role = APP
        pod = "order-pod-9b2c"
        container = "order-app"
    }
    object "order-worker-2 : Process" as wrk2 <<Proc>> {
        version = "2.1.0"
        role = WORKER
        pod = "order-pod-9b2c"
        container = "order-worker"
    }
    object "envoy-2 : Process" as envoy2 <<Sidecar>> {
        version = "1.28.0"
        role = SIDECAR
        pod = "order-pod-9b2c"
        container = "envoy-proxy"
    }

    order_cl *-d- app1
    order_cl *-d- wrk1
    order_cl *-d- envoy1
    order_cl *-d- app2
    order_cl *-d- wrk2
    order_cl *-d- envoy2

    ' ── Endpoints (order-app: gRPC) ──
    object "app1-ep : Endpoint" as ep_app1 <<Proc>> {
        address = "10.0.1.1:8080"
    }
    object "app2-ep : Endpoint" as ep_app2 <<Proc>> {
        address = "10.0.1.2:8080"
    }
    app1 *-d- ep_app1
    app2 *-d- ep_app2

    ' ── Endpoints (order-worker: job queue) ──
    object "wrk1-ep : Endpoint" as ep_wrk1 <<Proc>> {
        address = "10.0.1.1:9090"
    }
    object "wrk2-ep : Endpoint" as ep_wrk2 <<Proc>> {
        address = "10.0.1.2:9090"
    }
    wrk1 *-d- ep_wrk1
    wrk2 *-d- ep_wrk2

    ' ── Peers (order-app to PostgreSQL) ──
    object "app1-peer : Peer" as peer_app1 <<Proc>> {
        address = "pg.db:5432"
    }
    object "app2-peer : Peer" as peer_app2 <<Proc>> {
        address = "pg.db:5432"
    }
    app1 *-d- peer_app1
    app2 *-d- peer_app2

    ' ── PostgreSQL ──
    object "PG-Cluster : Cluster" as pg_cl <<DB>> {
        archetype = POSTGRESQL
    }
    object "pg-node-1 : Process" as pg1 <<DB>> {
        role = PRIMARY
    }
    pg_cl *-d- pg1

    object "pg1-ep : Endpoint" as ep_pg1 <<DB>> {
        address = "10.0.2.1:5432"
    }
    pg1 *-d- ep_pg1

    ' ── ProcessDependency ──
    object "pd1 : ProcessDependency" as pd1 <<Dep>> {
        type = SQL
    }
    object "pd2 : ProcessDependency" as pd2 <<Dep>> {
        type = SQL
    }
    app1 -d-> pd1
    pd1 -d-> pg1
    app2 -d-> pd2
    pd2 -d-> pg1
}

' ══════════════════════════════════════
' Resource Layer
' ══════════════════════════════════════

package "Resource Layer" as RL {
    object "node-1 : Resource" as res1 <<Res>> {
        host = "k8s-node-1"
        k8sCluster = "prod-cluster"
        az = "AZ1"
    }
    object "node-2 : Resource" as res2 <<Res>> {
        host = "k8s-node-2"
        k8sCluster = "prod-cluster"
        az = "AZ2"
    }
}

' ══════════════════════════════════════
' Cross-layer links
' ══════════════════════════════════════

order_api_def -d-> order_api_svc
order_wrk_def -d-> order_wrk_svc
pg_def -d-> pg_svc

order_api_svc -d-> order_cl
order_wrk_svc -d-> order_cl
pg_svc -d-> pg_cl

api_place .[#gray].> ep_app1 : maps to
api_place .[#gray].> ep_app2 : maps to
api_job .[#gray].> ep_wrk1 : maps to
api_job .[#gray].> ep_wrk2 : maps to

pd1 .[#gray].> dep1 : realizes
pd2 .[#gray].> dep1 : realizes

peer_app1 .[#gray].> ep_pg1 : matches
peer_app2 .[#gray].> ep_pg1 : matches

app1 -d-> res1
wrk1 -d-> res1
envoy1 -d-> res1
app2 -d-> res2
wrk2 -d-> res2
envoy2 -d-> res2

note bottom of envoy1
  3 containers share
  pod = "order-pod-7f4a"
  and same Resource
end note

@enduml
```

**How the pod is modeled across layers:**

| Layer | What is visible | Pod |
|---|---|---|
| Definition | Two ServiceDefinitions: Order API (GENERAL), Order Worker (GENERAL). Different logical services, different containers. | Invisible |
| Service | Two Services (Order API/prod, Order Worker/prod), each with its own ServerAPI. Only Order API has ServiceDependency to PostgreSQL. | Invisible |
| Process | 6 Processes in one Cluster (Order-Pods). Pod grouping via `pod` property: 3 containers per pod. Both Services reference the same Cluster. ServerAPI→Endpoint mapping distinguishes which Processes belong to which Service. | `pod` groups containers: processes with same pod value are co-located |
| Resource | Each pod's 3 containers point to the same Resource (same k8s node). | Containers sharing a pod always share a Resource |

**Key modeling points:**
- **Two business containers = two Services** — order-app and order-worker perform different operations (gRPC API vs background jobs), so they are separate Services with separate ServiceDefinitions and separate ServerAPIs
- **Shared Cluster** — both Services reference the same Cluster (Order-Pods, K8S_DEPLOYMENT) because the k8s Deployment is one infrastructure unit deploying pods with all containers together
- **ServerAPI→Endpoint resolves Service-to-Process** — PlaceOrder maps to order-app Endpoints; ProcessJob maps to order-worker Endpoints. This is how the model knows which container belongs to which Service, without a direct Process→Service link
- **Sidecar has no Service** — envoy handles mTLS/metrics transparently; it is a Process in the Cluster with no ServerAPI or Service association
- **Pod = grouping property** — `pod` field on Process. No separate Pod entity. Containers with same `pod` are co-located on the same Resource
- **ProcessDependency only from order-app** — it has Peers to PostgreSQL; worker and sidecar do not


#### Mobile Application communicate with k8s backend trough balancer

Scenario: A mobile banking app (iOS) communicates with the backend API Gateway through a cloud load balancer. API Gateway calls Account Service. The mobile app is modeled as an Application (RUM Layer), not a Service.

```plantuml
@startuml
title Mobile Application → Backend through Balancer — All Layers
top to bottom direction

skinparam object {
    BackgroundColor<<Def>> #FFFFCC
    BackgroundColor<<Svc>> #CCE5FF
    BackgroundColor<<RUM>> #E0CCFF
    BackgroundColor<<LB>> #FFE0CC
    BackgroundColor<<Proc>> #E0FFE0
    BackgroundColor<<Res>> #F0F0F0
    BackgroundColor<<Dep>> #E8E8E8
}

' ── Definition Layer ──
package "Definition Layer" as DL {
    object "API Gateway : ServiceDefinition" as gw_def <<Def>> {
        serviceType = GENERAL
    }
    object "Account : ServiceDefinition" as acc_def <<Def>> {
        serviceType = GENERAL
    }
}

' ── RUM Layer ──
package "RUM Layer" as RUML {
    object "Banking App : Application" as app <<RUM>> {
        name = "Banking App"
        platform = IOS
    }
}

' ── Service Layer ──
package "Service Layer" as SL {
    object "API Gateway/prod : Service" as gw_svc <<Svc>> {
        env = prod
    }
    object "Account/prod : Service" as acc_svc <<Svc>> {
        env = prod
    }

    object "GetBalance : ServerAPI" as api_bal <<Svc>>
    acc_svc *-d- api_bal

    object "dep1 : ApplicationDependency" as ad1 <<Dep>> {
        application = Banking App
        service = API Gateway
        view = null
        toServerAPI = null
        type = HTTPS
    }

    object "dep2 : ServiceDependency" as d2 <<Dep>> {
        from = API Gateway
        type = gRPC
        toServerAPI = GetBalance
    }

    app -d-> ad1
    ad1 -d-> gw_svc : to

    gw_svc -d-> d2 : from
    d2 -d-> acc_svc : to
    d2 -r-> api_bal
}

' ── Process Layer ──
package "Process Layer" as PL {
    object "GW-Pods : Cluster" as gw_cl <<LB>> {
        archetype = K8S_DEPLOYMENT
    }
    object "gw-pod-1 : Process" as gw1 <<LB>>
    object "gw-pod-2 : Process" as gw2 <<LB>>
    gw_cl *-d- gw1
    gw_cl *-d- gw2

    object "gw1-ep : Endpoint" as ep_gw1 <<LB>> {
        address = "10.0.1.1:443"
    }
    object "gw2-ep : Endpoint" as ep_gw2 <<LB>> {
        address = "10.0.1.2:443"
    }
    gw1 *-d- ep_gw1
    gw2 *-d- ep_gw2

    object "Acc-Pods : Cluster" as acc_cl <<Proc>> {
        archetype = K8S_DEPLOYMENT
    }
    object "acc-pod-1 : Process" as acc1 <<Proc>>
    acc_cl *-d- acc1

    object "acc1-ep : Endpoint" as ep_acc1 <<Proc>> {
        address = "10.0.2.1:8080"
    }
    acc1 *-d- ep_acc1

    object "gw1-peer : Peer" as gw1_peer <<LB>> {
        address = "10.0.2.1:8080"
    }
    gw1 *-d- gw1_peer

    object "pd1 : ProcessDependency" as pd1 <<Dep>> {
        type = gRPC
    }
    gw1 -d-> pd1
    pd1 -d-> acc1
}

' ── Resource Layer ──
package "Resource Layer" as RL {
    object "node-1 : Resource" as r1 <<Res>> {
        host = "k8s-node-1"
        k8sCluster = "prod-cluster"
    }
}

' ── Cross-layer links ──
gw_def -d-> gw_svc
acc_def -d-> acc_svc
gw_svc -d-> gw_cl
acc_svc -d-> acc_cl

pd1 .[#gray].> d2 : realizes
gw1_peer .[#gray].> ep_acc1 : matches

@enduml
```

**Key points:**
- **Application is not a Service** — Banking App is an Application (RUM Layer) with `platform=IOS`. It has no ServiceDefinition, no Cluster, no Processes — it runs on user devices outside our infrastructure
- **ApplicationDependency, not ServiceDependency** — dep1 is an `ApplicationDependency` (Application→Service), separate from dep2 which is a `ServiceDependency` (Service→Service). No polymorphism on ServiceDependency.from. ApplicationDependency is discovered by the Trace Assembler from distributed traces
- **No Process Layer for Application** — the mobile app has no Processes or Resources in our model. RUM telemetry (views, sessions, actions) is collected via SDK and correlated to backend traces via trace ID injection
- **RCA trace** — if Banking App users report errors, RCA follows the persisted dependency chain: Application→dep1(ApplicationDependency)→GW Service→dep2(ServiceDependency)→Account Service. The Application is the symptom entry point, not a root cause candidate (it's outside our control)

#### BusinessTransaction modeling
Purchase BT — Call Graph Instance Diagram

Each BT is a DAG of Operation instances. The diagram below models the AstroShop "Purchase" BT — a backend-only BT (no RUM frontend operations, all nodes are `ServiceOperation`). Each ServiceOperation carries `parentOperation` (backward reference to caller) and `incomingDep` (reference to the ServiceDependency that realizes the call from the Service Layer). No separate edge entity is needed.

```plantuml
@startuml
title Purchase BT — ServiceOperation instances (backend-only BT)
top to bottom direction
hide empty methods

skinparam object {
    BackgroundColor<<SvcOp>> #CCE5FF
    BackgroundColor<<SvcOpDB>> #FFFFCC
    BackgroundColor<<SvcOpQ>> #FFE0CC
}

' ══════════════════════════════════════
' Operation instances
' Arrows: child --> parent (parentOperation backward ref)
' ══════════════════════════════════════

object "s1 : ServiceOperation" as s1 <<SvcOp>> {
    operationId = "s1"
    parentOperation = null
    incomingDep = null
    callIndex = null
    service = Frontend
    serverAPI = POST /checkout
}
note top of s1 : entry operation

object "s2 : ServiceOperation" as s2 <<SvcOp>> {
    operationId = "s2"
    parentOperation = "s1"
    incomingDep = dep_fe_co
    callIndex = 1
    service = Checkout
    serverAPI = PlaceOrder
}

object "s3 : ServiceOperation" as s3 <<SvcOp>> {
    operationId = "s3"
    parentOperation = "s2"
    incomingDep = dep_co_cart
    callIndex = 1
    service = Cart
    serverAPI = GetCart
}

object "s4 : ServiceOperation" as s4 <<SvcOp>> {
    operationId = "s4"
    parentOperation = "s2"
    incomingDep = dep_co_cur
    callIndex = 1
    service = Currency
    serverAPI = Convert
}

object "s5 : ServiceOperation" as s5 <<SvcOp>> {
    operationId = "s5"
    parentOperation = "s2"
    incomingDep = dep_co_pay
    callIndex = 1
    service = Payment
    serverAPI = Charge
}

object "s6 : ServiceOperation" as s6 <<SvcOp>> {
    operationId = "s6"
    parentOperation = "s2"
    incomingDep = dep_co_ship
    callIndex = 1
    service = Shipping
    serverAPI = GetQuote
}

object "s7 : ServiceOperation" as s7 <<SvcOp>> {
    operationId = "s7"
    parentOperation = "s2"
    incomingDep = dep_co_email
    callIndex = 1
    service = Email
    serverAPI = SendConfirmation
}

object "s8 : ServiceOperation" as s8 <<SvcOp>> {
    operationId = "s8"
    parentOperation = "s2"
    incomingDep = dep_co_pc
    callIndex = 1
    service = Product Catalog
    serverAPI = ListProducts
}

object "s9 : ServiceOperation" as s9 <<SvcOpQ>> {
    operationId = "s9"
    parentOperation = "s2"
    incomingDep = dep_co_kafka
    callIndex = 2
    service = Kafka orders
    serverAPI = —
}

object "s10 : ServiceOperation" as s10 <<SvcOp>> {
    operationId = "s10"
    parentOperation = "s9"
    incomingDep = dep_kafka_acc
    callIndex = 1
    service = Accounting
    serverAPI = —
}

object "s11 : ServiceOperation" as s11 <<SvcOp>> {
    operationId = "s11"
    parentOperation = "s9"
    incomingDep = dep_kafka_fraud
    callIndex = 1
    service = Fraud Detection
    serverAPI = —
}

object "s12 : ServiceOperation" as s12 <<SvcOpDB>> {
    operationId = "s12"
    parentOperation = "s3"
    incomingDep = dep_cart_valkey
    callIndex = 1
    service = Valkey
    serverAPI = —
}

object "s13 : ServiceOperation" as s13 <<SvcOpDB>> {
    operationId = "s13"
    parentOperation = "s10"
    incomingDep = dep_acc_pg
    callIndex = 1
    service = PostgreSQL
    serverAPI = —
}

' ══════════════════════════════════════
' parentOperation backward references
' Arrow direction: child --> parent
' ══════════════════════════════════════

s2 -u-> s1 : parentOperation
s3 -u-> s2 : parentOperation
s4 -u-> s2 : parentOperation
s5 -u-> s2 : parentOperation
s6 -u-> s2 : parentOperation
s7 -u-> s2 : parentOperation
s8 -u-> s2 : parentOperation
s9 -u-> s2 : parentOperation
s10 -u-> s9 : parentOperation
s11 -u-> s9 : parentOperation
s12 -u-> s3 : parentOperation
s13 -u-> s10 : parentOperation

@enduml
```

The diagram shows 13 ServiceOperation instances (backend-only BT — no FrontendOperation nodes). Each ServiceOperation carries:
- `parentOperation` — backward reference to caller (null for entry); mirrors OpenTelemetry `parentSpanId`
- `incomingDep` — references the ServiceDependency from Service Layer that realizes the call
- `callIndex` — sequence position among siblings: s3–s8 share `callIndex=1` (parallel), s9 has `callIndex=2` (called after the parallel group completes)

##### Observations

| Pattern | BT model | Note |
|---|---|---|
| Synchronous call chain | Child.parentOperation → parent; child.incomingDep → ServiceDependency | Call direction is explicit — Checkout calls Cart, not the other way around |
| Async via message broker | s9 (Kafka).parentOperation = s2 (Checkout); s10 (Accounting).parentOperation = s9 (Kafka) | Kafka step is an intermediary; publish and consume modeled as sequential ServiceOperations |
| DB/Queue as leaf steps | ServiceOperation with serverAPI = null; no other Operation references it as parentOperation | Valkey, PostgreSQL are terminal — no children |
| Parallel fan-out | s3–s8 share `parentOperation=s2` and `callIndex=1` | Equal callIndex = concurrent calls — parallel gateway in BPMN terms |
| Sequential after parallel | s9 has `parentOperation=s2` and `callIndex=2` | Higher callIndex = called after all siblings with lower callIndex complete |
| Same Service in multiple Operations | Same Service+ServerAPI with different operationId and different parentOperation | Allowed by synthetic operationId — each occurrence is independent |
| BT-scoped RCA | Reconstruct DAG by following parentOperation refs; use incomingDep to recover edge weights | Narrows analysis scope and preserves causal direction |
| Mixed frontend+backend BT | FrontendOperation and ServiceOperation interleave in DAG; parentOperation crosses subclass boundary | See "Purchase" RUM instance diagram above |





#### Model OpenTelemetry AstroShop architecture
The diagram below models the "Purchase" BT path from [OpenTelemetry AstroShop](https://opentelemetry.io/docs/demo/architecture/) using strictly our entity model. Every box on this diagram is an instance of one of three classes: `Service`, `ServerAPI`, or `ServiceDependency`. All patterns are demonstrated: gRPC, PUBLISH/CONSUME, SQL, REDIS.

```plantuml
@startuml
skinparam classAttributeIconSize 0
hide empty methods
top to bottom direction

skinparam object {
    BackgroundColor<<Service>> #CCE5FF
    BackgroundColor<<Service_DB>> #FFFFCC
    BackgroundColor<<Service_Q>> #FFE0CC
    BackgroundColor<<ServerAPI>> #FFFFFF
    BackgroundColor<<ServiceDependency>> #F0F0F0
}

' ══════════════════════════════════════
' Service instances
' ══════════════════════════════════════

object "Frontend : Service" as FE <<Service>> {
    serviceType = GENERAL
}

object "Checkout : Service" as CO <<Service>> {
    serviceType = GENERAL
}

object "Cart : Service" as CART <<Service>> {
    serviceType = GENERAL
}

object "Currency : Service" as CUR <<Service>> {
    serviceType = GENERAL
}

object "Payment : Service" as PAY <<Service>> {
    serviceType = GENERAL
}

object "Shipping : Service" as SHIP <<Service>> {
    serviceType = GENERAL
}

object "Email : Service" as EMAIL <<Service>> {
    serviceType = GENERAL
}

object "Accounting : Service" as ACC <<Service>> {
    serviceType = GENERAL
}

object "Fraud Detection : Service" as FRAUD <<Service>> {
    serviceType = GENERAL
}

object "Valkey : Service" as VALKEY <<Service_DB>> {
    serviceType = DATABASE
}

object "PostgreSQL : Service" as PG <<Service_DB>> {
    serviceType = DATABASE
}

object "Kafka orders : Service" as KAFKA <<Service_Q>> {
    serviceType = MESSAGING
}

' ══════════════════════════════════════
' ServerAPI instances (owned by Services)
' ══════════════════════════════════════

object "POST /checkout : ServerAPI" as api_fe <<ServerAPI>>
object "PlaceOrder : ServerAPI" as api_co <<ServerAPI>>
object "GetCart : ServerAPI" as api_cart <<ServerAPI>>
object "Convert : ServerAPI" as api_cur <<ServerAPI>>
object "Charge : ServerAPI" as api_pay <<ServerAPI>>
object "GetQuote : ServerAPI" as api_ship <<ServerAPI>>
object "SendConfirmation : ServerAPI" as api_email <<ServerAPI>>

' ══════════════════════════════════════
' Service owns ServerAPI (composition)
' ══════════════════════════════════════

FE *-d- api_fe
CO *-d- api_co
CART *-d- api_cart
CUR *-d- api_cur
PAY *-d- api_pay
SHIP *-d- api_ship
EMAIL *-d- api_email

' ══════════════════════════════════════
' Dependency instances (first-class objects)
' ══════════════════════════════════════

object "dep1 : ServiceDependency" as d1 <<ServiceDependency>> {
    from = Frontend
    to = Checkout
    toServerAPI = PlaceOrder
    type = gRPC
}

object "dep2 : ServiceDependency" as d2 <<ServiceDependency>> {
    from = Checkout
    to = Cart
    toServerAPI = GetCart
    type = gRPC
}

object "dep3 : ServiceDependency" as d3 <<ServiceDependency>> {
    from = Checkout
    to = Currency
    toServerAPI = Convert
    type = gRPC
}

object "dep4 : ServiceDependency" as d4 <<ServiceDependency>> {
    from = Checkout
    to = Payment
    toServerAPI = Charge
    type = gRPC
}

object "dep5 : ServiceDependency" as d5 <<ServiceDependency>> {
    from = Checkout
    to = Shipping
    toServerAPI = GetQuote
    type = gRPC
}

object "dep6 : ServiceDependency" as d6 <<ServiceDependency>> {
    from = Checkout
    to = Email
    toServerAPI = SendConfirmation
    type = gRPC
}

object "dep7 : ServiceDependency" as d7 <<ServiceDependency>> {
    from = Checkout
    to = Kafka orders
    toServerAPI = <none>
    type = PUBLISH
}

object "dep8 : ServiceDependency" as d8 <<ServiceDependency>> {
    from = Kafka orders
    to = Accounting
    toServerAPI = <none>
    type = CONSUME
}

object "dep9 : ServiceDependency" as d9 <<ServiceDependency>> {
    from = Kafka orders
    to = Fraud Detection
    toServerAPI = <none>
    type = CONSUME
}

object "dep10 : ServiceDependency" as d10 <<ServiceDependency>> {
    from = Cart
    to = Valkey
    toServerAPI = <none>
    type = REDIS
}

object "dep11 : ServiceDependency" as d11 <<ServiceDependency>> {
    from = Accounting
    to = PostgreSQL
    toServerAPI = <none>
    type = SQL
}

' ══════════════════════════════════════
' Dependency links
' from Service --> Dependency --> to Service
' Dependency --> toServerAPI (when exists)
' ══════════════════════════════════════

FE -d-> d1
d1 -d-> CO
d1 -r-> api_co

CO -d-> d2
d2 -d-> CART
d2 -r-> api_cart

CO -d-> d3
d3 -d-> CUR
d3 -r-> api_cur

CO -d-> d4
d4 -d-> PAY
d4 -r-> api_pay

CO -d-> d5
d5 -d-> SHIP
d5 -r-> api_ship

CO -d-> d6
d6 -d-> EMAIL
d6 -r-> api_email

CO -d-> d7
d7 -d-> KAFKA

KAFKA -d-> d8
d8 -d-> ACC

KAFKA -d-> d9
d9 -d-> FRAUD

CART -d-> d10
d10 -d-> VALKEY

ACC -d-> d11
d11 -d-> PG

@enduml
```

