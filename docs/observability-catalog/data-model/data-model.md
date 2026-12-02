<!-- TOC -->
  * [Logical Data Model](#logical-data-model)
    * [General observability catalog options](#general-observability-catalog-options)
    * [Conceptual Model](#conceptual-model)
      * [Layers](#layers)
      * [Entities](#entities)
        * [Definition Layer Entities](#definition-layer-entities)
        * [Service Layer Entities](#service-layer-entities)
        * [Process Layer Entities](#process-layer-entities)
        * [Business Transaction Layer Entities](#business-transaction-layer-entities)
        * [RUM Layer Entities](#rum-layer-entities)
        * [RUM-to-Service Layer Dependency](#rum-to-service-layer-dependency)
        * [Business Transaction Layer — RUM Integration](#business-transaction-layer--rum-integration)
        * ["Purchase" BT — RUM Instance Diagram](#purchase-bt--rum-instance-diagram)
        * [RUM Telemetry Processing Model](#rum-telemetry-processing-model)
        * [Infrastructure Layer Entities](#infrastructure-layer-entities)
    * [Telemetry relationship with Layers](#telemetry-relationship-with-layers)
      * [Service hierarchy](#service-hierarchy)
<!-- TOC -->

## Logical Data Model

### General observability catalog options
Observability catalog reflects real world services that work on a hardware. This reflection could be exact (every process is tracked with most details as Datadog and Dynatrace does), or simplified. Level of details influences catalog size, data actualization throughput and availability requirements. Table below provides rough estimation on major sizing and throughput expectations produced by NFRs from [article](../../../requirements.md#non-functional-requirements).

| Level of Details                                     | Description                                                                                                                                                                                                                                                              | Service object creation per second | Pod object creation per second | Service catalog size | Process catalog size |
|------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|------------------------------------|--------------------------------|----------------------|----------------------|
| High. <br> Process instance, versioned Services      | Process cardinality: Every process and pod container is stored in catalog with their version and retained for several days even after termination. <br> Service cardinality: Service object is created for every new version deployment                                  | 0.117                              | 0.882                          | 240 000              | 1 400 000            |
| Moderate <br> Process version, non-versioned Service | Process cardinality: Process instance is stored per version and cluster. If there are 10 pods in cluster with the same version- there will be one process record. <br> Service cardinality: Service Object is created per logical service per env. Versions are ignored. | 0.001                              | 0.116                          | 101 400              | 240 000              |
| Low <br> Deployment, non-versioned Service           | Process cardinality: Process record is created once per deployment in every k8s cluster. Pod replicas number and versions are ignored. <br> Service cardinality: Service is created once per env, versions are ignored                                                   | 0.001                              | 0.001                          | 101 400              | 101 400              |

Other important catalog structure-related observations:
* In Datadog Service Instance is identified by Service + Env. Version is only a tag on telemetry. I.e. all resources, relationships and catalog objects are created for Service + Env, not for Service + Env + Version. 

### Conceptual Model

```plantuml
@startuml
hide empty methods
skinparam nodesep 20
skinparam ranksep 40
skinparam classAttributeIconSize 0
skinparam packageStyle rectangle
skinparam linetype ortho

skinparam package {
    BackgroundColor<<Def>> #F0F8FF
    BackgroundColor<<Svc>> #CCE5FF
    BackgroundColor<<BT>> #FFE0CC
    BackgroundColor<<Proc>> #E8FFE8
    BackgroundColor<<Infra>> #FFF8E0
    BackgroundColor<<RUM>> #E0CCFF
}

' ══════════════════════════════════════
' Layer 1: Definition Layer (top)
' ══════════════════════════════════════

package "Definition Layer" as DefinitionLayer <<Def>> {
    class ServiceGroup

    class ServiceDefinition {
        id: ServiceDefinitionId
        serviceType: Enum
        tenant: string
        applicationName: string
        componentName: string
        serviceName: string
        k8sNamespace: string
        k8sWorkloadName: string
        k8sContainerName: string
    }

    note bottom of ServiceDefinition : Service Identity is stored here

    ServiceGroup "1..*" o-r-> "0..*" ServiceDefinition
    ServiceGroup "0..*" o-d-> "0..*" ServiceGroup
}

' ══════════════════════════════════════
' Layer 2: RUM Layer
' ══════════════════════════════════════

package "RUM Layer" as RUMLayer <<RUM>> {
    class Application {
        identity: applicationIdentity
        name: string
        platform: Enum
    }

    class AppVersion {
        applicationIdentity: applicationIdentity
        version: string
    }

    class Module {
        applicationIdentity: applicationIdentity
        name: string
    }

    class ModuleVersion {
        moduleIdentity: moduleIdentity
        version: string
    }

    class View {
        applicationIdentity: applicationIdentity
        name: string
    }

    class UserAction {
        viewIdentity: viewIdentity
        name: string
        type: ActionType
    }

    class ApplicationDependency {
        application: ApplicationId
        service: ServiceId
        view: ViewId [0..1]
        toOperation: OperationId [0..1]
        type: DependencyType
    }

    Application "1" o-d-> "0..*" View
    Application "1" o-r-> "0..*" AppVersion
    Application "1" o-r-> "0..*" Module
    Application "1" -d-> "0..*" ApplicationDependency
    Module "1" o-d-> "0..*" ModuleVersion
    AppVersion "0..*" -- "0..*" ModuleVersion : includes
    View "1" o-d-> "0..*" UserAction
    ApplicationDependency "0..*" --> "0..1" View : view
}

' ══════════════════════════════════════
' Layer 3: Service Layer
' ══════════════════════════════════════

package "Service Layer" as ServiceLayer <<Svc>> {
    class Service {
        id: ServiceId <<PK>>
        env: string <<PK>>
        serviceDefinition: ServiceDefinitionId <<PK>>,<<FK>>
        serviceType: ServiceType
        clusterId: string <<FK>>
    }

    class Operation {
        id: OperationId <<PK>>
        serviceId: ServiceId <<FK>>
        kind: OperationKind
        operation: string
        url: string [0..1]
        method: string [0..1]
        topic: string [0..1]
        toServiceId: ServiceId [0..1]
        toOperationId: OperationId [0..1]
    }

    Service "1" o-r-> "0..*" Operation
    Operation "0..*" --> "0..1" Service : toServiceId
    Operation "0..*" --> "0..1" Operation : toOperationId
}

' ══════════════════════════════════════
' Layer 4: Business Transaction Layer
' ══════════════════════════════════════

package "Business Transaction Layer" as BusinessTransactionLayer <<BT>> {
    class BusinessTransaction {
        transactionId: string
        name: string
    }

    abstract class Step {
        stepId: string
        parentStep: stepId [0..1]
        callIndex: int [0..1]
    }

    class ServiceStep {
        service: ServiceId
        operation: OperationId [0..1]
        clientOperation: OperationId [0..1]
    }

    class FrontendStep {
        application: ApplicationId
        view: ViewId [0..1]
        userAction: UserActionId [0..1]
        incomingAppDep: ApplicationDependencyId [0..1]
    }

    BusinessTransaction "1" o-d-> "1..*" Step
    Step "0..1" -r-> "0..1" Step : parent
    Step <|-d- ServiceStep
    Step <|-d- FrontendStep
}

' ══════════════════════════════════════
' Layer 5: Process Layer
' ══════════════════════════════════════

package "Process Layer" as ProcessLayer <<Proc>> {
    class Cluster {
        id: string
        archetype: Enum
        k8sNamespace: string [0..1]
        k8sWorkloadType: Enum [0..1]
    }

    class Process {
        identity: processIdentity
        version: string
        role: Enum [0..1]
        pod: string [0..1]
        container: string [0..1]
        networkZone: Enum
    }

    class Endpoint {
        processId: ProcessId
        url: string
        topic: string
        method: string
    }

    class Peer {
        processId: ProcessId
        url: string
        topic: string
        method: string
    }

    class ProcessDependency {
        from: processIdentity
        to: processIdentity
        type: Enum
    }

    Cluster "0..*" o-d-> Process
    Process "1" o-l-> "0..*" Endpoint
    Process "1" o-r-> "0..*" Peer
    Process "1" -d-> "1" ProcessDependency
    ProcessDependency "0..*" -d-> "1" Process
}

' ══════════════════════════════════════
' Layer 6: Infrastructure Layer (bottom)
' ══════════════════════════════════════

package "Infrastructure Layer" as InfrastructureLayer <<Infra>> {
    class Infrastructure {
        host: string
        k8sCluster: string [0..1]
        dataCenter: string [0..1]
        availabilityZone: string [0..1]
    }
}

' ══════════════════════════════════════
' Cross-layer relationships
' ══════════════════════════════════════

' Definition → RUM (Service reaches up past RUM to Definition)
Service "1..0" -u-> "1" ServiceDefinition

' RUM → Service (ApplicationDependency)
ApplicationDependency "0..*" -d-> "1" Service : to
ApplicationDependency "0..*" -d-> "0..1" Operation : toOperation

' BT → Service (ServiceStep, up one level)
ServiceStep "0..*" -u-> "1" Service
ServiceStep "0..*" -u-> "0..1" Operation : operation
ServiceStep "0..*" ..> "0..1" Operation : clientOperation

' BT → RUM (FrontendStep, up past Service)
FrontendStep "0..*" -u-> "1" Application
FrontendStep "0..*" -u-> "0..1" View
FrontendStep "0..*" -u-> "0..1" UserAction
FrontendStep "0..*" ..> "0..1" ApplicationDependency : incomingAppDep

' Service ↔ Process
Service "0..*" -d-> "0..*" Cluster
Operation "0..*" -d-> "0..*" Endpoint

' Process → Infrastructure
Process "1" -d-> "0..1" Infrastructure

' ══════════════════════════════════════
' Vertical backbone (class-level hidden chain
' forces strict top-to-bottom layer stacking)
' ══════════════════════════════════════

ServiceDefinition -[hidden]d-> Application
Application -[hidden]d-> Service
Service -[hidden]d-> BusinessTransaction
BusinessTransaction -[hidden]d-> Cluster
Cluster -[hidden]d-> Infrastructure

@enduml

```

#### Layers

| Layer                      | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
|----------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Definition Layer           | An aggregation over Service Layer that adds Identity and links Services to Design Time Catalog. Layer adds management and administrative elements - grouping, relationship with design catalog etc. Holds shared configuration: name, type, ownership                                                                                                                                                                                                                                                                                                                                                                           |
| RUM Layer                  | Models client-side applications (web, mobile) and their internal structure: versioned applications and modules, named views, user action types, and deduplicated error groups. Application connects to backend via `ApplicationDependency` (separate from the Service→Service edge encoded by `Operation.toServiceId`/`Operation.toOperationId`). Topology discovery: traces provide Application→Service dependencies, events provide entity instances (View, UserAction, ErrorGroup). Client telemetry is sent as structured log records containing events (regular + errors with stacktrace); metrics are derived server-side. See [real-user-monitoring.md](../../analysis/real-user-monitoring.md) for full analysis. |
| Service Layer              | Models solution from pure logical point of view in terms of functions and relationships. On this level we see microservices, data bases, topics and external integrations and their communication without referring on physical location and resources. Service layer is a "lightweight dependency graph" that is unaware about clustering, locations, k8s, VM deployment etc. Only logical functions. Service layer is intended to capture and work with service RED metrics. This layer is enough for service level RCA                                                                                                       |
| Business Transaction Layer | Models business transactions as call sequence graphs over the Service and RUM Layers topology.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| Process Layer              | A bridge between pure-logical Service Layer and underlying infrastructure. Models processes that are physically running on hosts and their grouping into clusters. Introduces such concept as Cluster that group multiple processes (pods, DB replicas, kafka brokers), but is unaware about physical location. Adds ability to work with cluster-level RED matrics and process internal metrics (USE). Models real process-to-process communication and version tracking.                                                                                                                                                      |
| Infrastructure Layer       | Models physical entities such as hosts, k8s clusters, data centers. Adds ability to capture physical level metrics and detect co-relation between Services and Processes trough infrastructure (common k8s cluster, Availability Zone etc.                                                                                                                                                                                                                                                                                                                                                                                      |

#### Entities

##### Definition Layer Entities

| Entity            | Description                                                                                                                                                                                  | Key |
|-------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-----|
| ServiceDefinition | Env-independent logical entity. Defines what a service is: name, serviceType, but doesn't define where service is deployed. One ServiceDefinition produces N Services (one per environment). |     |
| ServiceGroup      | Aggregation unit for ServiceDefinitions and other ServiceGroups to create high-level abstracts as modules, applications etc.                                                                 |     |

**ServiceType enum** (on ServiceDefinition):

| Value     | Description                                                                      |
|-----------|----------------------------------------------------------------------------------|
| GENERAL   | Any service under our control — microservice, web app, gateway, cache, batch job |
| DATABASE  | Persistent data store — relational or NoSQL                                      |
| MESSAGING | Asynchronous messaging infrastructure — broker, queue, topic                     |
| EXTERNAL  | Third-party service outside of our operational control                           |

##### Service Layer Entities

| Entity   | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          | Primary Key                                                        |
|----------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------|
| Service  | Service itself. Logical architecture item that represents microservices, (logical) databases, topics etc.  There could be several Services running within one process (e.g. web applications in web server) and vice versa — one service on multiple processes such as sharded deployment. If one microservice is deployed twice- for prod and for dev- there will be TWO Services.                                                                                                                                                                                                                                                                                                                                                                                  | Compound key that is produced from `serviceDefinitionId` and `env` |
| Operation | A unit of work that a Service provides or consumes. Same role as `Resource` in Datadog and matches OTel span-kind taxonomy: a Service can act as `SERVER`, `CLIENT`, `PRODUCER`, or `CONSUMER` for a given Operation. Discovered from traces — when Service A calls Service B, A gets a `CLIENT` Operation and B gets a `SERVER` Operation for the same logical call; the A-side Operation references the B-side Operation via `toServiceId`/`toOperationId`. RED metrics are computed per Operation on both sides. USE metrics belong to Service, not to Operation. Operation also encodes the Service→Service edge (replaces the former `ServiceDependency` entity). Carries the addressing fields applicable to its `kind`: `url`+`method` for HTTP/gRPC, `topic` for messaging. | Artificial PK (`OperationId`)                                       |

**OperationKind enum** (on Operation):

| Value    | Description                                                                       |
|----------|-----------------------------------------------------------------------------------|
| SERVER   | Operation provided by the Service (incoming REST/gRPC, internal job entry)        |
| CLIENT   | Outgoing call the Service makes to another Service's `SERVER` Operation           |
| PRODUCER | Outgoing publish to a messaging topic/queue                                       |
| CONSUMER | Incoming message consumption from a messaging topic/queue                         |

**DependencyType enum** (on ApplicationDependency and ProcessDependency):

| Value    | Description                             |
|----------|-----------------------------------------|
| HTTP     | REST/HTTP call                          |
| GRPC     | gRPC call                               |
| DATABASE | Database query                          |
| PUBLISH  | Message publish to broker topic/queue   |
| CONSUME  | Message consume from broker topic/queue |


##### Process Layer Entities

| Entity            | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  | Key                                                                                                                                                                                               |
|-------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Process           | Physically running instance of an OS process. In k8s — a container within a pod. Has `version` property (supports canary/blue-green where multiple versions coexist in same cluster). Has optional `role` property (PRIMARY, STANDBY, PROXY, BROKER etc.). Has optional `pod` property — containers sharing the same `pod` value are co-located in the same k8s pod. Has optional `container` property — the k8s container name within the pod (e.g. "order-app", "envoy-proxy"). Both `pod` and `container` are null for non-k8s processes. |                                                                                                                                                                                                   |
| Cluster           | Group of processes that form one infrastructure unit. Heterogeneous — may contain processes with different roles (e.g. PostgreSQL cluster with PRIMARY, STANDBY, PROXY). `archetype` identifies the technology (K8S_WORKLOAD, POSTGRESQL, KAFKA etc.). Cluster `name` equals the K8S workload resource name for K8S_WORKLOAD (e.g. "checkout"), technology cluster name for others (e.g. "pg-cluster"). When `archetype` = K8S_WORKLOAD, two additional properties are mandatory: `k8sNamespace` (Kubernetes namespace), `k8sWorkloadType` (Deployment / StatefulSet / DaemonSet). These fields are null for non-K8S archetypes. | (`name`, `env`) — compound natural key. Cluster name (e.g. "pg-cluster-main", "checkout-deployment") within environment. Derived from k8s deployment name, DB cluster name, or manually assigned. |
| Endpoint          | API that a process provides as a server. Identified by URL, gRPC method, or Kafka Topic.                                                                                                                                                                                                                                                                                                                                                                                                                                                     | (`process`, `url`\|`topic`, `method`) — compound key within process. An Endpoint is unique by its address and method/topic.                                                                       |
| Peer              | Client call that a process performs when calling another process via REST, gRPC, Kafka etc. Is used for discovery purposes.                                                                                                                                                                                                                                                                                                                                                                                                                  | (`process`, `url`\|`topic`, `method`) — compound key within process. A Peer is unique by its target address and method/topic.                                                                     |
| ProcessDependency | Defines how process A calls process B. The Service-layer counterpart is encoded by the `CLIENT`/`SERVER` Operation pair on the corresponding Services (`Operation.toServiceId`/`Operation.toOperationId`).                                                                                                                                                                                                                                                                                                                                       | (`from`, `to`, `type`) — compound natural key. One dependency per type between a pair of processes.                                                                                               |

**ClusterArchetype enum** (on Cluster):

| Value            | Description                                              |
|------------------|----------------------------------------------------------|
| K8S_WORKLOAD     | Kubernetes Deployment/StatefulSet/DaemonSet              |
| POSTGRESQL       | PostgreSQL cluster (primary + standbys + optional proxy) |
| ORACLE           | Oracle RAC or Data Guard cluster                         |
| MONGODB          | MongoDB replica set or sharded cluster                   |
| CASSANDRA        | Apache Cassandra ring                                    |
| CLICKHOUSE       | ClickHouse cluster with shards and replicas              |
| REDIS            | Redis Sentinel or Redis Cluster                          |
| VALKEY           | Valkey cluster (Redis-compatible)                        |
| VICTORIA_METRICS | VictoriaMetrics cluster                                  |
| KAFKA            | Apache Kafka broker cluster                              |
| RABBITMQ         | RabbitMQ cluster                                         |
| VM_GROUP         | Group of VM/bare-metal processes (non-k8s)               |

**K8sWorkloadType enum** (on Cluster, when archetype = K8S_WORKLOAD):

| Value        | Description                                          |
|--------------|------------------------------------------------------|
| DEPLOYMENT   | Kubernetes Deployment (stateless, rolling updates)   |
| STATEFULSET  | Kubernetes StatefulSet (stable identity, ordered)    |
| DAEMONSET    | Kubernetes DaemonSet (one pod per node)              |

**ProcessRole enum** (on Process):

| Value   | Description                                                  |
|---------|--------------------------------------------------------------|
| REPLICA | Active read-write node (DB master, leader)                   |
| ARBITER | Quorum/voting node without data (MongoDB arbiter, ZooKeeper) |
| SCHEMA  | Main application container in a multi-container pod          |


##### Business Transaction Layer Entities

| Entity              | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            | Key                                                                                                                                                |
|---------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------|
| BusinessTransaction | Named transaction type representing a typical business operation (e.g. "Checkout", "Product Search"). Env-scoped — its topology is specific to the environment. Defined statistically from traces sharing the same `business-transaction-id` span attribute over a time window. Has own RED metrics (rate, errors, duration) computed from BTIs.                                                                                                                                                                                       | (`transactionId`) — value of `business-transaction-id` span attribute. Natural key from trace data.                                                |
| Step           | Abstract base class for a node in the BT call graph. Carries `parentStep` backward reference (mirrors OTel `parentSpanId`) and `callIndex` that defines sibling order: equal = parallel, different = sequential. `parentStep` can reference any subclass — mixed FrontendStep↔ServiceStep chains are allowed. Fan-out is modeled as multiple Steps sharing the same `parentStep`.                                                                                                                        | (`stepId`) — synthetic UUID. Required because the same Service+Operation pair can appear multiple times within one BT at different positions.  |
| ServiceStep    | Subclass of Step. Represents a backend service call within the BT DAG. References `Service` (mandatory), `operation` → `Operation` (optional, the `SERVER`/`CONSUMER` Operation on the called Service; null when the call is modeled coarse-grained without an Operation), and `clientOperation` → `Operation` (optional, the `CLIENT`/`PRODUCER` Operation on the parent's Service that initiated this call). `clientOperation` is null for entry ServiceStep or when parent is FrontendStep.                                   | Inherits `stepId` from Step.                                                                                                             |
| FrontendStep   | Subclass of Step. Represents a user interaction in a client-side application within the BT DAG. References `Application` (mandatory), `View` (optional), `UserAction` (optional), and `incomingAppDep` → `ApplicationDependency` (the catalog edge from Application to the next backend Service). `incomingAppDep` is null — set on the following ServiceStep, not on FrontendStep itself. FrontendStep after any Step has both `clientOperation` and `incomingAppDep` null (user navigation, not a system call). | Inherits `stepId` from Step.                                                                                                             |

**Business Transaction Instance (BTI)** — virtual entity, not stored. Composed on demand from traces sharing the same `business-transaction-instance-id` span attribute. A single execution of a BT by a specific user at a specific time. Source for BT RED metric computation and impact analysis (% of BTIs affected by a root cause).

##### RUM Layer Entities

| Entity                | Description                                                                                                                                                                                                                                                                                                                                                                                                                           | Key                                                                                                                                             | Discovery                                                                                                                                                                                 |
|-----------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Application           | Client-side application — web or mobile. Top-level RUM entity. Separate class from Service (different sub-entity structure). Connects to backend services via `ApplicationDependency` (separate from the Service→Service edge encoded by `Operation.toServiceId`/`Operation.toOperationId`).                                                                                                                                            | (`name`, `platform`) — compound natural key. Same application on different platforms (e.g. "Banking App" iOS vs Android) are separate entities. | **Explicit.** Defined in SDK initialization config.                                                                                                                                       |
| AppVersion            | A released version of an Application. Enables version-scoped analysis: error rates, crash-free rates, performance regression per version. All telemetry events carry `appVersion` as an attribute; this entity aggregates those into a catalog record.                                                                                                                                                                                | (`applicationIdentity`, `version`)                                                                                                              | **Semi-automatic.** Version string set in SDK config. Catalog entry auto-created on first telemetry with a new version value.                                                             |
| Module                | A logical sub-component of an Application (e.g., "Checkout Module", "Profile Module"). Independently deployable unit: micro-frontend, feature library, or native framework. Errors, performance metrics, and user actions are attributed to the owning module. No existing engine has a first-class module entity — pattern is separate RUM app per module or custom `module` tag.                                                    | (`applicationIdentity`, `name`)                                                                                                                 | **Explicit.** Requires manual definition — separate SDK instance per module or custom `module` attribute in instrumentation code.                                                         |
| ModuleVersion         | A released version of a Module. Allows detecting that a problem is isolated to a specific module version within a broader app release. Linked to AppVersion via a many-to-many `includes` relationship.                                                                                                                                                                                                                               | (`moduleIdentity`, `version`)                                                                                                                   | **Semi-automatic.** Version set per module in SDK config. Catalog entry auto-created on first observation. AppVersion↔ModuleVersion mapping requires build manifest or CI/CD integration. |
| View                  | A named page, screen, or route within an Application. Web: URL pattern or route name (`/users/:id`). Mobile: screen/activity name. Performance vitals are aggregated per View. SPA route changes create new View instances. Web and mobile views carry different metric sets (Web Vitals vs Mobile Vitals) that cannot be mixed.                                                                                                      | (`applicationIdentity`, `name`) — parameterized route or screen name, not raw URL.                                                              | **Automatic.** Web: Navigation Timing API + History API interception with URL parameterization. Mobile: Activity/Fragment/ViewController lifecycle.                                       |
| UserAction            | A named, repeatable type of user interaction within a View (e.g., "click on Submit Order"). Represents the action template, not individual occurrences. Individual occurrences are telemetry events with timing attributes. Enables per-action-type aggregation (p95 duration, error rate).                                                                                                                                           | (`viewIdentity`, `name`, `type`)                                                                                                                | **Automatic + manual.** Click/tap actions auto-detected via DOM event listeners; custom/business actions require manual `addAction()` API calls.                                          |
| ErrorGroup            | A deduplicated group of similar errors identified by stack trace fingerprint. Aggregates individual error occurrences across sessions. Tracks first/last seen, occurrence count, affected user count. Links to Application, optionally to the AppVersion where first seen. Error events are a subtype of RUM events carrying stacktrace structure (`error.stack` for JS, `error.threads` + `error.binary_images` for native crashes). | (`applicationIdentity`, `fingerprint`)                                                                                                          | **Fully automatic.** JS errors by stack trace fingerprinting, native crashes by symbolicated frame fingerprinting (requires symbol/dSYM upload).                                          |
| ApplicationDependency | Persisted edge connecting RUM Layer to Service Layer. Records that an Application (optionally a specific View) calls a backend Service (optionally a specific Operation on that Service). Separate from the Service→Service edge encoded by `Operation.toServiceId`/`Operation.toOperationId`. Two granularity levels: when `view` is null → app-level ("Banking App → Order Service"); when `view` is set → view-level ("/checkout → Order.CreateOrder").                                      | (`application`, `service`, `view`, `toOperation`) — compound. Unique dependency per application+view+service+operation combination.              | **Automatic.** Discovered by Trace Assembler from distributed traces (frontend spans carry `applicationId`, `viewName`; backend spans carry `serviceId`, `operationId`).                  |

**Platform enum** (on Application):

| Value   | Description                       |
|---------|-----------------------------------|
| WEB     | Browser-based web application     |
| IOS     | Native iOS mobile application     |
| ANDROID | Native Android mobile application |

**ActionType enum** (on UserAction):

| Value  | Description                                                   |
|--------|---------------------------------------------------------------|
| CLICK  | Click or tap on a UI element                                  |
| SCROLL | Scroll interaction                                            |
| SWIPE  | Swipe gesture (mobile)                                        |
| INPUT  | Text input or form field interaction                          |
| CUSTOM | Manually instrumented business action (via `addAction()` API) |


##### RUM-to-Service Layer Dependency

**3rd party reference.** DataDog and Dynatrace treat Application as a topology node but differ on persistence: DataDog supports optional `dependsOn` declarations in catalog YAML; Dynatrace has APPLICATION in Smartscape without explicit edges to SERVICE. Neither provides View→Operation traceability at catalog level. Our model goes further — persistent dependencies with optional View-level granularity.

**Design decision.** A dedicated **`ApplicationDependency`** entity connects the RUM and Service layers. It is separate from the Service→Service edge (which is encoded by `Operation.toServiceId`/`Operation.toOperationId`). ApplicationDependency is discovered by the Trace Assembler from distributed traces and persisted in the Catalog Store.

```plantuml
@startuml
title RUM Layer ↔ Service Layer — Persistent Dependency
top to bottom direction
hide empty methods

skinparam class {
    BackgroundColor<<RUM>> #E0CCFF
    BackgroundColor<<Svc>> #CCE5FF
    BackgroundColor<<Dep>> #E8E8E8
}

package "RUM Layer" as RUML {
    class Application <<RUM>> {
        name: string
        platform: Enum
    }

    class View <<RUM>> {
        applicationIdentity
        name: string
    }

    class UserAction <<RUM>> {
        viewIdentity
        name: string
        type: ActionType
    }

    Application "1" o-d- "0..*" View
    View "1" o-d- "0..*" UserAction
}

class ApplicationDependency <<Dep>> {
    application: ApplicationId
    service: ServiceId
    view: ViewId [0..1]
    toOperation: OperationId [0..1]
    type: DependencyType
}

package "Service Layer" as SVL {
    class Service <<Svc>> {
        id: ServiceId
        env: string
    }

    class Operation <<Svc>> {
        kind: OperationKind
        operation: string
        url: string [0..1]
        method: string [0..1]
        topic: string [0..1]
        toServiceId: ServiceId [0..1]
        toOperationId: OperationId [0..1]
    }

    Service "1" o-d- "0..*" Operation
    Operation "0..*" --> "0..1" Service : toServiceId
    Operation "0..*" --> "0..1" Operation : toOperationId
}

' === PERSISTED RUM → SERVICE DEPENDENCY ===
Application "1" -d-> "0..*" ApplicationDependency
ApplicationDependency "0..*" -d-> "1" Service : to
ApplicationDependency "0..*" --> "0..1" Operation : toOperation
ApplicationDependency "0..*" --> "0..1" View : view

note right of ApplicationDependency
  **Persisted catalog edge.**
  Discovered by Trace Assembler.

  When **view** is null:
    app-level: "Banking App → Order Service"
  When **view** is set:
    view-level: "/checkout → CreateOrder API"

  Separate from the Service→Service edge,
  which is encoded by Operation.toServiceId
  / Operation.toOperationId.
end note

@enduml
```

**Cardinality summary:**

| Relationship                        | Cardinality | Persisted | Discovery                                                 |
|-------------------------------------|-------------|-----------|-----------------------------------------------------------|
| Application → ApplicationDependency | 1 → 0..*    | Yes       | Trace Assembler                                           |
| ApplicationDependency → Service     | 0..* → 1    | Yes       | Trace Assembler                                           |
| ApplicationDependency → Operation    | 0..* → 0..1 | Yes       | Trace Assembler (from backend span)                       |
| ApplicationDependency → View        | 0..* → 0..1 | Yes       | Trace Assembler (from frontend span `viewName`)           |
| Service → Operation                  | 1 → 0..*    | Yes       | Trace Assembler (Operation per OTel SERVER/CLIENT/PRODUCER/CONSUMER span) |
| Operation → Service (toServiceId)    | 0..* → 0..1 | Yes       | Trace Assembler (CLIENT/PRODUCER Operation references its callee Service) |
| Operation → Operation (toOperationId)  | 0..* → 0..1 | Yes       | Trace Assembler (CLIENT/PRODUCER Operation references the SERVER/CONSUMER Operation it calls) |
| UserAction → backend                | —           | No        | Individual request tracing via `traceId` at analysis time |

##### Business Transaction Layer — RUM Integration

Step becomes an abstract base class with common fields. Two subclasses — `ServiceStep` (backend call) and `FrontendStep` (user interaction) — carry their own reference sets. New subclasses can be added later without touching existing ones.

```plantuml
@startuml
title Business Transaction Layer — RUM Integration (Step Inheritance)
top to bottom direction
hide empty methods

skinparam class {
    BackgroundColor<<RUM>> #E0CCFF
    BackgroundColor<<BT>> #FFE0CC
    BackgroundColor<<Svc>> #CCE5FF
    BackgroundColor<<Dep>> #E8E8E8
}

package "RUM Layer" as RUML {
    class Application <<RUM>>
    class View <<RUM>>
    class UserAction <<RUM>>
    Application "1" o-d- "0..*" View
    View "1" o-d- "0..*" UserAction
}

package "Business Transaction Layer" as BTL {
    class BusinessTransaction <<BT>> {
        transactionId: string
        name: string
    }

    abstract class Step <<BT>> {
        stepId: string
        parentStep: stepId [0..1]
        callIndex: int [0..1]
    }

    class ServiceStep <<BT>> {
        service: ServiceId
        operation: OperationId [0..1]
        clientOperation: OperationId [0..1]
    }

    class FrontendStep <<BT>> {
        application: ApplicationId
        view: ViewId [0..1]
        userAction: UserActionId [0..1]
        incomingAppDep: ApplicationDependencyId [0..1]
    }

    Step <|-- ServiceStep
    Step <|-- FrontendStep

    BusinessTransaction "1" o-d- "1..*" Step
    Step "0..1" -l-> "0..1" Step : parentStep
}

package "Service Layer" as SVL {
    class Service <<Svc>>
    class Operation <<Svc>>
    class ApplicationDependency <<Dep>>
    Service "1" o-d- "0..*" Operation
}

' === ServiceStep references ===
ServiceStep "0..*" --> "1" Service
ServiceStep "0..*" --> "0..1" Operation : operation
ServiceStep "0..*" ..> "0..1" Operation : clientOperation

' === FrontendStep references ===
FrontendStep "0..*" --> "1" Application
FrontendStep "0..*" --> "0..1" View
FrontendStep "0..*" --> "0..1" UserAction
FrontendStep "0..*" ..> "0..1" ApplicationDependency : incomingAppDep

note right of Step
  **Inheritance rules:**
  * parentStep can reference
    any Step subclass — mixed
    chains are allowed.
  * ServiceStep.service is mandatory (1).
  * FrontendStep.application is mandatory (1).

  **clientOperation / incomingAppDep:**
  * ServiceStep after ServiceStep → clientOperation
    (CLIENT/PRODUCER Operation on parent's Service)
  * ServiceStep after FrontendStep → incomingAppDep
  * FrontendStep after anything → both null
    (user navigation, not a system call)
end note

@enduml
```

**Key design properties:**
- Single connected DAG — no disconnected subtrees. Full user journey visible.
- Each view/action is a `FrontendStep` — explicit traceability from view to backend service.
- `ServiceStep` after `FrontendStep` uses `incomingAppDep` (→ ApplicationDependency). `ServiceStep` after `ServiceStep` uses `clientOperation` (→ the `CLIENT`/`PRODUCER` Operation on the parent's Service). `FrontendStep` after anything has neither (user navigation, not a system call).
- Extensible — new Step subclasses (e.g., `BatchStep`, `ScheduledStep`) can be added without modifying existing ones.
- Backend-only BTs (API-triggered, batch jobs) contain only `ServiceStep` nodes — no RUM entities involved.

**BTI-level correlation** (telemetry, not catalog): individual BTI traces carry `sessionId`, `viewName`, `actionName`, `business-transaction-instance-id` — allowing per-instance analysis of which specific session/view/action triggered each BTI.

##### "Purchase" BT — RUM Instance Diagram

Multi-step checkout scenario: user on Banking App /products clicks "Add to Cart" → Cart Service. Then navigates to /checkout, clicks "Confirm Purchase" → Payment → Order → Inventory.

```plantuml
@startuml
title "Purchase" BT — Step Instances (FrontendStep + ServiceStep)
left to right direction
hide empty methods

skinparam object {
    BackgroundColor<<BT>> #FFE0CC
    BackgroundColor<<FE>> #E0CCFF
    BackgroundColor<<SVC>> #CCE5FF
}

object "purchase : BusinessTransaction" as bt <<BT>> {
    transactionId = "purchase"
    name = "Purchase"
}

object "f1 : FrontendStep" as f1 <<FE>> {
    stepId = "f1"
    parentStep = null
    application = Banking App
    view = /products
    userAction = "Add to Cart"
}
note bottom of f1 : entry operation\n(frontend)

object "s1 : ServiceStep" as s1 <<SVC>> {
    stepId = "s1"
    parentStep = "f1"
    incomingAppDep = appDep_banking_cart
    service = Cart Service
    operation = Cart.AddItem (SERVER)
}

object "f2 : FrontendStep" as f2 <<FE>> {
    stepId = "f2"
    parentStep = "s1"
    application = Banking App
    view = /checkout
    userAction = "Confirm Purchase"
}

object "s2 : ServiceStep" as s2 <<SVC>> {
    stepId = "s2"
    parentStep = "f2"
    incomingAppDep = appDep_banking_payment
    service = Payment Service
    operation = Payment.ProcessPayment (SERVER)
}

object "s3 : ServiceStep" as s3 <<SVC>> {
    stepId = "s3"
    parentStep = "s2"
    clientOperation = Payment.OrderClient (CLIENT)
    service = Order Service
    operation = Order.CreateOrder (SERVER)
}

object "s4 : ServiceStep" as s4 <<SVC>> {
    stepId = "s4"
    parentStep = "s3"
    clientOperation = Order.InventoryClient (CLIENT)
    service = Inventory Service
    operation = Inventory.ReserveStock (SERVER)
}

bt *-- f1
bt *-- s1
bt *-- f2
bt *-- s2
bt *-- s3
bt *-- s4

s1 --> f1 : parentStep
f2 --> s1 : parentStep
s2 --> f2 : parentStep
s3 --> s2 : parentStep
s4 --> s3 : parentStep

@enduml
```

##### RUM Telemetry Processing Model

RUM telemetry flows differ fundamentally from backend APM telemetry. Key architectural decisions derived from [real-user-monitoring.md](../../analysis/real-user-monitoring.md) §7:

**Client sends 3 telemetry channels** (not 4 — events are not a separate channel):
- **Logs** — primary channel. Structured log records serve as the transport envelope for events. Each log record carries a typed event payload inside it.
- **Traces** — frontend spans (page load, XHR/fetch) with W3C `traceparent` headers for distributed tracing correlation with backend.
- **Session Replays** — DOM mutation streams (web, rrweb format) or screenshot sequences (mobile). Structurally different per platform.

**Two event subtypes inside logs:**
- **Regular Event** — view load, user action, session lifecycle, performance measurement. Standard attribute set: `type`, `timestamp`, `sessionId`, `viewId`, `actionType`, numeric metric attributes.
- **Error** — subtype with stacktrace structure: `error.message`, `error.stack` (JS) or `error.threads` + `error.binary_images` (native crash), `error.type`, `error.handling` (handled/unhandled).

**Backend processing chain:**
1. **Log Processor** — gateway. Parses log records, extracts events (regular + errors), routes to Event Processor. Plain logs (console, breadcrumbs) go directly to Log Store.
2. **Event Processor** — groups errors into ErrorGroups, assembles sessions, parameterizes view names, discovers catalog entities (View, UserAction, ErrorGroup).
3. **Metric Extractor** — downstream of Event Processor. Derives time-series metrics from event attributes. Maintains separate models: Web Vitals (LCP, INP, CLS) for web, Mobile Vitals (cold start, slow/frozen frames, ANR) for mobile — not comparable, cannot be mixed.
4. **Trace Assembler** — parallel track. Joins frontend + backend spans via shared `traceId`. Discovers `ApplicationDependency` edges (Application→Service, optionally with View and Operation granularity) and persists them in Catalog Store.
5. **Replay Assembler** — parallel track. Separate pipelines for web (DOM reconstruction) and mobile (screenshot compositing).

**Catalog discovery sources:**
- **From events** — View, UserAction, ErrorGroup entity instances (Event Processor).
- **From traces** — ApplicationDependency edges (Trace Assembler). Frontend spans carry `applicationId`, `viewName`; backend spans carry `serviceId`, `operationId`.
- **Explicit** — Application, Module defined in SDK config. AppVersion, ModuleVersion semi-automatic (explicit version string, auto-created catalog entry).

**Telemetry-level correlations** (not persisted, reconstructed from traces at analysis time):
- UserAction → Service — individual request tracing via `traceId`

##### Infrastructure Layer Entities

| Entity         | Description                                                                                                                                                                                                | Key                                                                                          |
|----------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------|
| Infrastructure | Physical or virtual infrastructure unit where a Process runs. Flat entity with properties: `host` (hostname/VM), `k8sCluster`, `dataCenter`, `availabilityZone`. Process has 0..1 Infrastructure.          | (`host`) — hostname or VM identifier. Natural key from OTel `host.name` resource attribute.  |

### Telemetry relationship with Layers

#### Service hierarchy

```plantuml
@startuml

class Traces

class Span

class ServerTelemetry

Traces o-d- Span
Traces o-d- ServerTelemetry

note bottom of ServerTelemetry : Process spans from traces; \n metric and log telemetry 

package Model{

class ServiceDefinition

class Service

class Cluster

class Process

class Infrastructure
}

class ExternalDefinitions

Service -u-> ServiceDefinition
Service -d-> Cluster
Cluster -d-> Process
Process -d-> Infrastructure

ServerTelemetry -l--> ServiceDefinition : ServiceIdentity, ProcessIdentity
ServerTelemetry -r--> Service : ServiceInstanceIdentity
ServerTelemetry -r--> Cluster : ProcessIdentity+InfrastructureIdentity
ServerTelemetry -r--> Process : ProcessIdentity
ServerTelemetry -r--> Infrastructure : InfrastructureIdentity
ExternalDefinitions -l-> Cluster

@enduml
```

| Identity          | Traces                                                                                                                        | Metrics | Logs |
|-------------------|-------------------------------------------------------------------------------------------------------------------------------|---------|------|
| ServiceDefinition | generic: <br> * service.name <br> * service.namespace (tenant) <br> If these parameters are absent- ProcessIdentity is used   |         |      |
| Service           | generic: <br> * deployment.environment.name <br> k8s: <br> * cluster group                                                    |         |      |
| Cluster           |                                                                                                                               |         |      |
| Process           | generic: <br> * version <br> * process.name <br> k8s: <br> * k8s.namespace <br> * k8s.workload.name <br> * k8s.container.name |         |      |
| Infrastructure    | generic: <br> * host.name <br>  k8s: <br> * cluster.name                                                                      |         |      |


