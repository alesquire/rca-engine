<!-- TOC -->
    * [DataModel](#datamodel)
    * [General observations](#general-observations)
      * [Hash function](#hash-function)
      * [Identity](#identity)
    * [Naming contracts](#naming-contracts)
    * [Entity types](#entity-types)
      * [service](#service)
        * [Specific attributes](#specific-attributes)
        * [Identities and naming conventions](#identities-and-naming-conventions)
      * [operation](#operation)
        * [Specific attributes](#specific-attributes-1)
        * [Identity](#identity-1)
      * [business_transaction](#business_transaction)
      * [transaction_step](#transaction_step)
        * [Specific attributes](#specific-attributes-2)
    * [Topology](#topology)
    * [key-metric-registry and MetricDefinition](#key-metric-registry-and-metricdefinition)
      * [metric_type](#metric_type)
    * [Anomaly Event](#anomaly-event)
    * [Metrics storage](#metrics-storage)
      * [Written RED metric names](#written-red-metric-names)
    * [Dataset configuration (config.yaml)](#dataset-configuration-configyaml)
    * [Story](#story)
    * [Verdict](#verdict)
    * [Troubleshooting](#troubleshooting)
      * [troubleshooting.correlation_window](#troubleshootingcorrelation_window)
      * [troubleshooting.add_anomaly](#troubleshootingadd_anomaly)
      * [troubleshooting.edge_weights](#troubleshootingedge_weights)
      * [troubleshooting.uncorrelated_edges](#troubleshootinguncorrelated_edges)
      * [troubleshooting.ppr](#troubleshootingppr)
      * [troubleshooting.perimeters](#troubleshootingperimeters)
    * [Anomaly_score gradations](#anomaly_score-gradations)
<!-- TOC -->

### DataModel

```plantuml
@startuml
class Entity  {
  entity_id : string
  entity_type: string
  unique_name : string
  personal_name: string
  identity: object
}

class Service  {
    archetype : string
    identity: ServiceIdentity
}

class Operation{
    operation_kind: string
    operation_name: string
}

class Step

class BusinessTransaction

Entity <|-- Service
Entity <|-- Operation
Entity <|-- Step
Entity <|-- BusinessTransaction

@enduml
```


```plantuml

@startuml
title Graph Model — Entity Relationship

skinparam class {
BackgroundColor<<service>> #FFE0B3
BackgroundColor<<operation>> #B3D9FF
BackgroundColor<<bt>> #FFF4E1
BackgroundColor<<step>> #FFE1E1
BorderColor #333
}

class Service <<service>> {
entity_id : string
unique_name : string
--
USE: cpu, mem, ...
}

class Operation <<operation>> {
entity_id : {svc}.{kind}.{op}
kind ∈ {SERVER, CLIENT, ...}
--
RED (overall): rate, error, latency-50, latency-90
RED (per-BT): same metrics, scoped by bt_id
}

class BusinessTransaction <<bt>> {
bt_id : string
root_step_id : string
}

class Step <<step>> {
step_id : string
bt_id : string
parent_id : string?
frequency ∈ [0, 1]
}

Service "1" *-- "0..*" Operation : containment
Operation "1" --> "0..*" Operation : call
Operation "1" --> "0..*" Service : call
BusinessTransaction "1" *-- "1" Step : bt-root
Step "1" *-- "0..*" Step : step-parent
Step "1" --> "1" Operation : step-operation
Step "1" --> "1" Service : step-service
@enduml
```

### General observations

| Attribute     | Description                                                                                                                                                                                                         | Format convention  |
|---------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|--------------------|
| entity_id     | Globally unique identifier, evaluated as Hash (unique_name). It is guaranteed that hash re-evaluation from the same ID will be identical. entity_id can't be parsed, it should be considered as meaningless string. | `[A-Za-z0-9._-]+$` |
| entity_type   | Enum that defines particular type- service, operatoin, business_transatoin etc.                                                                                                                                     | Java class name    | 
| unique_name   | Human-readable globally unique string that identifies entity. Is composed from several tokens, depending on entity type. first token {entity_type}. Tokens are delimited by dot `.`                                 |                    |
| local_name    | String that identifies entity within entity_type. Is equal to {unique_name} but whithin leading {entity_type}                                                                                                       |                    |
| personal_name | Human readable short name of current entity. No uniqueness requirements applied.                                                                                                                                    |                    |
| identity      | Data structure that contains telemetry attributes that are used to identify this entity. Attribute set if particular object-dependent.                                                                              |                    |

#### Hash function
Hash function evaluates entity_id from unique_name. In any case - it is prohibited to try to extract some data from entity_id. 
There are two general hash functions:
1. `natural_id`. Human-readable.  entity_id = unique_name. In this case there is no restriction on entity_id duration and on charset. So this entity_id can't be used as file name. 
2. `hash_id`. True-hash. entity_id = TBD hash (unique_name)  

#### Identity
Identity is a set of attributes that are used to identify this entity in:
* external systems (origin systems where entity eas created and that discovered from) 
* telemetry storage (traces, metrics, logs)
If an entity is not connected to any external system - entity could have no identity. 

As entity could be originated from various external systems (origins)-attribute set is not fixed and is case-specific. 
Identity has mandatory attribute `identity_type` that defines set of attributes that is ment mandatory for this entity type.


### Naming contracts
Table contains entity naming example. see more specific definition for every entity

| entity_type          | archetype    | unique_name                                                                                       | personal_name                                         |
|----------------------|--------------|---------------------------------------------------------------------------------------------------|-------------------------------------------------------|
| service              | microservice | {entity_type}.{archetype}.{namespace}.{deployment}                                                | {deployment}                                          |
| operation            | NA           | {entity_type}.{service.local_name}.{operation_kind}.[operation_name].[operation_details]          | {operation_kind}.[operation_name].[operation_details] |
| business_transaction | NA           | {entity_type}.{unique_business_transaction_name}                                                  | {unique_business_transaction_name}                    |
| transaction_step     | NA           | {entity_type}.{bisusiness_transaction.local_name}.[parent_step_local_name].{step_target.local_name} <br> where `step_target` is either an Operation or a Service (the latter when the call target has no Operations, e.g. a DB) | S{sequence}                                           |

Table conventions:
- `{mandatory item}` — mandatory item
- `[optional item]` — optional item. Is skipped, if current data idem is absent

### Entity types
#### service
```yaml
entity:
 -  entity_id: HASH (unique_name)
    entity_type: service
    unique_name: service.test_app.model
    local_name: test_app.model
    personal_name: test_app.model
    archetype: microservice
    identity:
        identity_type: k8s
        k8s_namespace_name: test_app
        k8s_deployment_name: model
        k8s_container_name: model
        env: prod
```
##### Specific attributes

| Attribute | Description                                       | Example                        |
|-----------|---------------------------------------------------|--------------------------------|
| archetype | Type of service that describes service technology | microservice, pg, redis, topic |

##### Identities and naming conventions

| archetype    | identity_type | description                                                                              | mandatory attributes                        | unique_name                                                          | personal_name         |
|--------------|---------------|------------------------------------------------------------------------------------------|---------------------------------------------|----------------------------------------------------------------------|-----------------------|
| microservice | k8s           | default identity used when there is only k8s attributes to identify servuce              | k8s.namespace.name <br> k8s.deployment.name | {entity_type}.{archetype}.{k8s.namespace.name}.{k8s.deployment.name} | {k8s.deployment.name} |
| microservice | dp            | identity is used when serivce id provided by devplatform                                 | dp.tenant <br> dp.app <br> dp.service       | {entity_type}.{archetype}.{dp.tenant}.{dp.app}.{dp.service}          | {dp.service}          |
| microservice | otel          | identity is used when service origin is unknown, but it suplies OpenTelemetry appributes | service.namespace <br> service.name         | {entity_type}.{archetype}.{service.namespace}.{service.name}         | {service.name}        |
| pg           | dp            | postgresql database hosted in development platform                                       |                                             | {entity_type}.{archetype}.{dp.tenant}.{db.name}                      | {db.name}             |
| pg           | synthetic     | postgresql database in synthetic/test datasets (no platform-of-origin attributes)        | db.name                                     | {entity_type}.{archetype}.{db.name}                                  | {db.name}             |


#### operation
```yaml
 -  entity_id: HASH (unique_name)
    unique_name: operation.test_app.model.server.getMetrics
    local_name: test_app.model.server.getMetrics
    personal_name: server.getMetrics
    entity_type: operation
    level: operation
    identity:
        identity_type: otel
        operation_kind: server
        operation_name: getMetrics
        operation_details: ...
```
##### Specific attributes

| Attribute                  | Description                                                                                                                                                                | Example                       |
|----------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-------------------------------|
| level                      | Shows operation aggregation level. <br> * `service` meant that there is only operation_kind and no `operation_name`. <br> * `operation` means that `operation_name` exists | microservice, database, topic |

##### Identity

| Attribute                  | Description                                                      | Example   |
|----------------------------|------------------------------------------------------------------|-----------|
| identity_type              | Only `otel` itentity type is supported as of now                 | otel      |
| identity.operation_kind    | Spen kind                                                        | server    |
| identity.operstaion_name   | Name of operatin from span                                       | getStatus |
| identity.operation_details | optional attribute that could be used to add extra discriminator |           |

#### business_transaction
```yaml
 -  entity_id: HASH (unique_name)
    unique_name: business_transaction.view-substep
    local_name: view-substep
    personal_name: view-substep
    entity_type: business_transaction
```

#### transaction_step

```yaml
 -  entity_id: HASH (entity_id)
    unique_name: transaction_step.view-substep.test_app.model.server.getMetrics
    local_name: view-substep.test_app.model.server.getMetrics
    personal_name: S12
    entity_type: transaction_step
```

A `transaction_step` targets either an Operation (typical case) or a Service (only when the call target has no Operations — DB, redis, future `topic`, ...). The two variants differ only in the trailing segment of `unique_name`:

| Step target | unique_name suffix | Children | Per-BT metrics on the step |
|---|---|---|---|
| Operation | `{operation.local_name}` | may have child steps | yes — RED metrics keyed by `step_id` (per [[bt-metric-keyed-by-step]]) |
| Service (resource Service only) | `{service.local_name}` | always a leaf | no — USE on the Service stays at Service scope, never duplicated per BT step |

##### Specific attributes

| Attribute     | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                            | Example |
|---------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|---------|
| personal_name | Counter within trasaction. Step number should reflect steps execution sequence. Every step number should be unique, but some numbers could be skipped if rare steps are filtered out of transaction structure. <br> NOTE: Step personal names are not static and could be re-generated after BT structure update. This name should be used only for visualization reason to simplify human understanding. In all machine-related cases - `unique_name` sgould be used. | S12     |



### Topology
Topology is the master model storage. Entities should be referred by entity_id from topology store.  

```yaml
services:
  - entity_id: 123123
    archetype: microservice
    unique_name: test_app.frontend
    personal_name: frontend
    operations:
    - entity_id: qwerqwerqwer
      operation_type: client
      personal_name: PlaceOrder
    - entity_id: sdgfsdfg
      operation_type: server
      personal_name: AddItem
  - entity_id: 234234
    archetype: microservice
    unique_name: test_app.checkoutservice
    personal_name: checkoutservice
  - entity_id: db-dbA-id
    archetype: pg
    unique_name: service.pg.dbA
    personal_name: dbA
    # resource Service: has no `operations`. Reached via op->service call edges.
calls:
  - from: qwerqwerqwer
    to: sdgfsdfg
    type: calls
  - from: qwerqwerqwer            # operation entity_id
    to: db-dbA-id                  # Service entity_id (allowed when callee has no operations)
    type: calls
business_transactions:
  - entity_id: 23434
    unique_name: get-products
    personal_name: get-products
    root_step: 
    - 2222
    steps:
    - entity_id: 2222
      unique_name: transaction_name.frontend.client.ListProducts
      personal_name: client.ListProducts
      parent: null
      frequency: 1.0
    - entity_id: 2223
      # step that targets a Service (DB) instead of an Operation
      unique_name: transaction_name.frontend.client.ListProducts.pg.dbA
      personal_name: S2
      parent: 2222
      frequency: 1.0
```

Edge & step targeting rules:
- `calls.to` may be an Operation entity_id OR a Service entity_id. A Service entity_id is allowed only when that Service has no Operations (resource Services: `pg`, `redis`, future `topic`, ...).
- A `transaction_step` targets either an Operation or a Service (same constraint as above). When it targets a Service, the step is always a leaf (it has no child steps).

| Attribute             | Description                                                                                                |
|-----------------------|------------------------------------------------------------------------------------------------------------|
| services              | collection of entities of service entity_type. refer to [service](#service)                                |
| operations            | collection of operations that belong to this service. refer to [operation](#operation)                     |
| calls                 | collection of call rfom to between operations or operation to service                                      |
| calls.from            | source operation or service entit_id                                                                       |
| calls.to              | destination operation or service entity_id                                                                 |
| type                  | type of dependency. Reserved for future                                                                    |
| business_transactions | collection of business transactions. refer to [business_transaction](#business_transaction)                |
| root_steps            | collection of step entity_id. these steps should not have parent                                           |
| steps                 | collection of business transaction steps. refer to [transaction_step](#transaction_step)                   |
| steps.parent_step     | entity_id of parent step                                                                                   |
| frequency             | value in 0..1 range that shows how often this step appears in business transaction instances of current BT |


### key-metric-registry and MetricDefinition
KMR stores Metrics Definitions in denormalized format to simplify debug. Some attributes are supplementary- i.e. they are not required to identity metric, and are stored for debug purposes only. 

| Attribute               | Supplementary | Description                                                                                                                                                                                     |
|-------------------------|---------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| metric_id               | no            | Globaly unique ID of MetricDefinition. Is evalueted from `metric_unique_name` via the same hash function as `entity_id`                                                                         |
| metric_unique_name      | no            | Format {entity_id}.[business_transaction_id].[step_id].{metric_type}                                                                                                                            |
| entity_id               | no            | entity_id of entity this metric belongs to. Metric belongs to Service or Operation. It can't belong to Step or BT. Step and BT are dedicated columns                                            |
| entity_type             | no            | entity_type of entity current MetricDefinitoin belongs to                                                                                                                                       |
| operation_kind          | yes           | is used only if metric belongs to Operation. operation_kind of this operation                                                                                                                   |
| metric_type             | no            | type of current metric. see [metric_type](#metric_type)                                                                                                                                         |
| business_transaction_id | no            | is used only if metric belongs to BT. entity_id of BT this metric belongs to                                                                                                                    |
| step_id                 | no            | is used only if metric belongs to BT. entity_id of transaction_step this metric belongs to                                                                                                      |
| query                   | no            | query to read metric timeseries                                                                                                                                                                 |
| anomaly_id              | no            | id of anomaly definition in external storage                                                                                                                                                    |
| file_name               | no            | file name that contains current mertic's timeseries. file name doesn't depend on any metric definition parameters and could be arbirtary file name complient with all file systems (NTFS, Ext4) |

#### metric_type
The following metric types are used by RCA algorithms. The table below provides only list of types and references to documentation how these metrics should be processed and how anomaly should be detected
Column description: 
* `value if no requests` - defines which value should be provided by metric if there were no requests during measurement interval. `null`
* `provided when service is down` defines- should value exist in metric values if service is down.

| metric_type  | value type                                                                                                                                                                         | value if no requests | provided when service is down | link to documentation |
|--------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|----------------------|-------------------------------|-----------------------|
| rate         | Requests per second value - mean value within measurement interval (30/60 seconds in most time). Floating point number.                                                            | 0                    | no                            |                       |
| error        | Floating point value in [0...1] range that shows how frequently request returned error of any type (5xx and 4xx errors are together in this metric).                               | 0                    | no                            |                       |
| latency-50   | 50% percentile of duration of all requests within measurement interval (30/60 seconds in most time).                                                                               | null                 | no                            |                       |
| latency-90   | 90% percentile of duration of all requests within measurement interval (30/60 seconds in most time).                                                                               | null                 | no                            |                       |
| latency-95   | 95% percentile of duration of all requests within measurement interval (30/60 seconds in most time).                                                                               | null                 | no                            |                       |
| cpu          | Floating point value in [0...1] range that defines how CPU was used relative to CPU limit                                                                                          | N/A                  | no                            |                       |
| mem          | Floating point value in [0...1] range that defines how RAM was used relative to RAM limit. RSS memory should be masured for pod/container                                          | N/A                  | no                            |                       |
| availability | Floating point value in [0...1] range that defines part of cluster nodew were available from entire cluster (pods from ReplicaSet etc). 1 - all available. 0 - no one is available | N/A                  | yes                           |                       |


### Anomaly Event
Anomaly event is stored as YAML file with arbitrary name.
When Anomaly event arrives-it's name doesn't give any meaningful information. It should only be a valid file name

```yaml
id: cartservice.client.redis.latency-50.1692569385
timestamp: 1692569385
lifecycle: open
time_offset: 46
entity_id: cartservice.client.redis
entity_type: operation
metric_type: latency-50
metric_id: cartservice.client.redis.latency-50
value: 0.00247
prediction: 0.000971
upper: 0
lower: 0
threshold: 0.00243
ratio: 2.55
anomaly_score: 0.572
bt_id: null
step_id: null
```
Some attributes are supplementary- i.e. they are not required to identity metric, and are stored for debug purposes only.

| Attribute   | Supplementary | Description                                                                                   |
|-------------|---------------|-----------------------------------------------------------------------------------------------|
| id          | no            | Id of the current anomaly. Format: {metric_id}.{timestamp}                                    |
| timestamp   | no            | UNIX timestamp when anomaly was detected                                                      |
| lifecycle   | no            | open/close                                                                                    |
| time_offset | no            | time interval in seconds between first_incident_time (from config.yaml) and anomaly timestamp |
| entity_id   | yes           | entity_id this metric and anomaly belongs to. used for debug only                             |
| entity_type | yes           | entity_type of entity this anomaly belong to                                                  |
| metric_type | yes           | metric type. see [metric_type](#metric_type)                                                  |
| metric_id   | no            | id of metric this anomaly belong to. Mertic should be located in KMR by this ID               |
| value       | no            | metric value in time of anomaly                                                               |
| prediction  | no            | predicted value of metric in time of anomaly                                                  |
| upper       | no            | upper bound of expected interval                                                              |
| lower       | no            | lower bound of exkected interval                                                              |
| bt_id       | yes           | entity_id of BT is metric belongs to BT                                                       |
| step_id     | yes           | entity_id of step if this metric belong to BT                                                 |



### Metrics storage
Metrics in metric storage should be identified by their identities, used in Observability Catalog:

| Identity                      | Description                                                                                                                                   | Mandatory                                                                                         |
|-------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------|
| service identity              | Globally identifies service within entire solution. Service identity itself is mandatory, but set of attributes depends on particular metric. | Always                                                                                            |
| infrastructure identity       | Extends service identity to identify particular infrastructure metric belong to (pod, container, process)                                     | If metric belong to infrastructure (aggregated service metrics doesn't nkow about infrastructure) |
| operation identity            | Identifies operation within service. could be non-unique between other services.                                                              | If metric belongs to operation                                                                    |
| business transaction identity | Contains attributes that uniqiely identifies step within business transactoin.                                                                | If metric belong to business transaction                                                          |


```yaml
metric:
    timestamp: 1692569385
    name: 											# operation_server(client)_requests, operation_consumer(producer)_messages
    value: 0.1
    percentile: 0.95
    status_code: error
    # --- service identity
    k8s_namespace_name: online-boutique
    k8s_deployment_name: cartservice
    k8s_container_name: cartservice
    env: prod
    service_version: 43234							# there is no version in catalog. version is read from traces and written to metric
    # --- infrastructure identity
    k8s_cluster_name: generic
    k8s_pod_name: cartservice-1234567890-1234567890
    # --- operation identity
    operation_kind: server
    operation_name: getMetrics
    # --- business transaction identity
    business_service: view-subset
    business_service_step: hash (path)
```
	
| Attribute             | Description                                                                                                             | Mandatory                                         | Example                              |
|-----------------------|-------------------------------------------------------------------------------------------------------------------------|---------------------------------------------------|--------------------------------------|
| timestamp             | Time when metric was captured. If metric was captured during interval (minute)- end of interval.                        | Yes                                               |                                      |
| __name__              | See [Metric names](#written-red-metric-names)                                                                                       | Yes                                               |                                      |
| value                 | Metric value. Integer or floating point number, depending on metric                                                     | Yas                                               |                                      |
| percentile            | Attribute is applicable for metrics that are measuted wit different percentile. Default values are `0.5`, `0.9`, `0.95` | If metric has percentiles                         | 0.9                                  |
| status_code           | Attribute is used if metric is assumed to return error (operation metrics)                                              | Mandatory for error. If not sen- condidered as OK | ERROR, OK                            |
| tenant                | Platform tenant                                                                                                         | If known                                          | online-shops                         |
| app                   | Application name                                                                                                        | If known                                          | online-boutique                      |
| container             | Container within applicatoin                                                                                            | If known                                          | cartservice                          |
| service               | Service within application                                                                                              | If known                                          | cartservice                          |
| k8s_namespace_name    | Name of k8s namespace                                                                                                   | If hosted in k8s                                  | online-boutique                      |
| k8s_deployment_name   | Name of k8s deployment                                                                                                  | If hosted in k8s                                  | cartservice                          |
| k8s_container_name    | Name of container within k8s pod                                                                                        | If hosted in k8s                                  | cartservice                          |
| k8s_cluster_name      | Name of k8s cluster                                                                                                     | If infrastructure is known                        | generic                              |
| k8s_pod_name          | Name of k8s pod                                                                                                         | If infrastructure is known                        | cartservice-1234567890-1234567890    |
| operation_kind        | Operation kind name, equal to span kind name                                                                            | If metric belongs to operation                    | server                               |
| operation_name        | Operatoin name form span. Unique within service                                                                         | If metric belongs to operation                    | POST /api/v1/topology                |
| business_service      | Uniqie ID of business transaction                                                                                       | If belong to BT                                   | `view-subset` or `544534`            |
| business_service_step | Unique ID of step within business transaction                                                                           | If belong to BT                                   | 2bea9cc4-c088-502f-a16a-82121a789281 |

#### Written RED metric names
The following *raw* metrics are written to Telemetry Storage during traces processing. 
RED metrics are not stored to telemetry storage directly. Raw metrics are stored instead. RED metrics are calculated out of these metrics

| Raw metric name                | Desription                                                                                                                  |
|--------------------------------|-----------------------------------------------------------------------------------------------------------------------------|
| service_calls_total            | Total number of calls on given timeframe. Incremented value                                                                 |
| service_calls_duration_seconds | Sum of duration spent since previous metric timestamp. Successful and error calls are distinguished by status_code atribute |

### Dataset configuration (config.yaml)
General configuration of dataset. This configuration is used to prepare dataset
```yaml
sample_interval:                
    start_time: 1779090111 
    end_time: 1779091311 
first_incident_time: 1779090711 
external_anomalies: false
description: |
  how incident starts
  which services and operations were impacted sequentially
rca:
    service_id: service.userdata-test-test_app-1.ix-m5.pg-test.tcsbank.ru
    operation_id: 
    metric_id:
```

| Parameter           | Description                                                                                                                                                                                                                                            | Example                                          |
|---------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------|
| first_incident_time | Time in UNIX format after which we expect incidents (anomalies). Metrics before this time is not analyzed to detect anomaly and is considered as correct metrics state. It is not expected that first real incident will be exactly at this timestamp. | 1779090711                                       |
| start_time          | Time in UNIX format when timeseries in dataset should start. Minilal requirement- 10 minutes before `first_incident_time`                                                                                                                              | 1779090111                                       |
| end_time            | Time in UNIX format when timeseries in dataset should end. In this timestamp we assume that incident is NOT yet resolved. Expected duration - 10 minutes after `first_incident_time`                                                                   | 1779091311                                       |
| external_anomalies  | Boolean flag. `true` means that dataset already provided within dstaset. `false` means that anomaly_score and anomaly events will be calculated diring RCA step                                                                                        | true                                             |
| description         | Human readable description of current dataset that describes incident behavior                                                                                                                                                                         | PG `userdata` is down                            |
| rca                 | Data structure that describes real root cause of incident that within current dataset                                                                                                                                                                  |                                                  |
| service_id          | entity_id of service that should be considered as Root Cause                                                                                                                                                                                           | service.model-test                               |
| operation_id        | entity_id of operation that should be considered as Root Cause. Applicable when RC is on operation. If RC is directly in Service - this value is not provided                                                                                          | operation.model-test.server.GET /api/v1/catalog  |
| metric_id           | metric_id (from KMR) that should be considered as root cause                                                                                                                                                                                           | metric.efca341f-58ec-5ee7-b4de-922454602d97.rate |

### Story

```yaml
id: story-001
seed_id: cartservice.client.redis.latency-50.1692569385
t_start: 1692569385
t_end: 1692569731
bt_id: view-substep
anomalies:
  - id: cartservice.client.redis.latency-50.1692569385
    # ... see Anomaly Event section
incident_subgraph:
  nodes:
    - operation.test_app.cartservice.client.getCart
    - service.microservice.test_app.cartservice
    - operation.test_app.redis.server.GET
  edges:
    - [operation.test_app.cartservice.client.getCart, operation.test_app.redis.server.GET]
verdict: null            # set by Graph RCA after PPR converges; see Verdict section
troubleshooting: {}      # populated by the pipeline; see Troubleshooting section
```

| Attribute               | Description                                                                                                                                             | Mandatory |
|-------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------|-----------|
| id                      | Unique Story identifier within dataset. Format `Story-`{sequence number}                                                                                | yes       |
| seed_id                 | `id` of the first Anomaly Event that created this Story (element of `anomalies`)                                                                        | yes       |
| anomalies               | All Anomaly Events within the Story, sorted by anomaly timestamp. See [Anomaly Event](#anomaly-event)                                                   | yes       |
| t_start                 | UNIX timestamp of the earliest anomaly in the Story                                                                                                     | yes       |
| t_end                   | UNIX timestamp of the latest anomaly in the Story                                                                                                       | yes       |
| bt_id                   | `entity_id` of the Business Transaction this story belongs to. Story colub belong to one or none BT. `null` Story doesn't belong to BT                  | no        |
| incident_subgraph       | Structure. Directed topology subgraph scoped to this incident. Usually contain either entire BT or entities with anomalies with their direct neighbours | yes       |
| incident_subgraph.nodes | Sorted list of `entity_id` values                                                                                                                       | yes       |
| incident_subgraph.edges | Sorted list of `[from_entity_id, to_entity_id]` directed dependency pairs                                                                               | yes       |
| verdict                 | Structure that contains the contract-surface RCA result. See [Verdict](#verdict)                                                                        | no        |
| troubleshooting         | Per-Story diagnostic traces produced by the pipeline (clustering routing, per-edge weights, PPR runtime state, perimeter roll-up). See [Troubleshooting](#troubleshooting) | no        |

### Verdict
Contract-surface RCA result attached to a Story. The Verdict carries **only the ranked root-cause candidates** — `root_cause`. All other intermediate artefacts (per-service perimeter roll-up, PPR runtime state, per-edge weight composition, story-clustering routing) live under `Story.troubleshooting` (see [Troubleshooting](#troubleshooting)), not on the Verdict.

`root_cause` is a **list of up to three candidates**, sorted by `score` descending (the top candidate is the algorithm's primary suspect; the next two are surfaced for review). Each candidate has the same schema below.

```yaml
root_cause:
  - service_id: service.microservice.test_app.cartservice
    operation_id: operation.test_app.cartservice.client.getCart
    step_id: transaction_step.view-substep.test_app.cartservice.client.getCart
    metric_id: metric.efca341f-58ec-5ee7-b4de-922454602d97.latency-50
    metric_type: latency-50
    rc_role: symptom
    score: 0.238
    perimeter_score: 0.626
    anomaly_timestamp: 1692569385
    anomaly_event_id: cartservice.client.getCart.latency-50.1692569385
  - service_id: service.microservice.test_app.checkoutservice
    operation_id: operation.test_app.checkoutservice.server.PlaceOrder
    step_id:
    metric_id: metric.aa11bb22-33cc-44dd-55ee-66ff77889900.error
    metric_type: error
    rc_role: symptom
    score: 0.129
    perimeter_score: 0.211
  - service_id: service.microservice.test_app.frontend
    operation_id:
    step_id:
    metric_id:
    metric_type:
    rc_role:
    score: 0.073
    perimeter_score: 0.163
```
`root_cause[*]` attributes

| Attribute         | Description                                                                                                                                                                                                | Mandatory |
|-------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-----------|
| service_id        | `entity_id` of service that is suspected to be a Root Cause                                                                                                                                                | yes       |
| operation_id      | `entity_id` of operation that is suspected to be a Root Cause. Provided if Root Cause in an operation                                                                                                      | no        |
| step_id           | `entity_id` of transaction_step if story belongs to BT and Root Cause is in an operation                                                                                                                   | no        |
| metric_id         | `metric_id` of metric that is suspected to be a Root Cause                                                                                                                                                 | no        |
| metric_type       | `metric_type` of metric that is suspected to be a Root Cause                                                                                                                                               | no        |
| rc_role           | Causal role of the decisive metric (`trigger` / `resource` / `symptom`). Derived from `metric_type` per [causal-algorithm-extensions.md §2](../root-cause-analysis/causal-algorithm-extensions.md#2-rc_role--the-causal-role-of-every-metric). Empty when no direct anomaly on the candidate. | no        |
| score             | calculated value of PI after PPR algorithm for this particular entity                                                                                                                                      | yes       |
| perimeter_score   | calculated value of PI_perimeter after PPR algorithm for this particular SERVICE                                                                                                                           | yes       |
| anomaly_timestamp | Timestamp in unix format when anomaly on this metric was detected                                                                                                                                          | no        |
| anomaly_event_id  | Id of anomaly event that is meant as a root cause                                                                                                                                                          | no        |


### Troubleshooting

Per-Story diagnostic block produced as a by-product of the RCA pipeline. It is **not** part of the Verdict's contract surface — consumers that only need "where did the incident originate?" can read `verdict.root_cause` and ignore `troubleshooting` entirely. The block exists so visualisers, debug tools and tuning loops can inspect every intermediate state the algorithm went through.

```yaml
troubleshooting:
  correlation_window:  { ... }   # bounds + sample count of the correlation slice
  add_anomaly:         [ ... ]   # one row per AnomalyEvent processed by StoryBuilder
  edge_weights:        [ ... ]   # one row per directed edge in the PPR graph
  uncorrelated_edges:  [ ... ]   # one row per edge whose correlation could not be computed
  ppr:                 { ... }   # PPR runtime state (single object)
  perimeters:          [ ... ]   # one row per Service perimeter, sorted by perimeter_score desc
```

| Attribute             | Description                                                                                                                  |
|-----------------------|------------------------------------------------------------------------------------------------------------------------------|
| `correlation_window`  | The time slice on which `correlation` was evaluated — bounds, duration, sample count, whether the sample count cleared the `n_min` threshold. See [correlation_window](#troubleshootingcorrelation_window). |
| `add_anomaly`         | Story-clustering routing trace. One row per AnomalyEvent processed by StoryBuilder, recording which existing Story it scored highest against and whether it attached or seeded a new Story. See [add_anomaly](#troubleshootingadd_anomaly). |
| `edge_weights`        | Per-edge breakdown of how each PPR-graph edge's weight was composed: every metric-pair correlation candidate, every contributing dst anomaly, and the final `value = correlation × dst_anomaly_score × λ_factor`. See [edge_weights](#troubleshootingedge_weights). |
| `uncorrelated_edges`  | One row per edge whose `correlation` could not be computed, with the failure reason. Convenience view derived from `edge_weights[]`. See [uncorrelated_edges](#troubleshootinguncorrelated_edges). |
| `ppr`                 | Full PPR runtime state — teleport vector, transition matrix, stationary distribution, and convergence stats. See [ppr](#troubleshootingppr). |
| `perimeters`          | Per-Service drill-down: aggregate PPR mass per perimeter and the ranked list of member entities, sorted by `perimeter_score` descending. See [perimeters](#troubleshootingperimeters). |

#### troubleshooting.correlation_window

```yaml
correlation_window:
  start: 1700000900               # unix-seconds; first anomaly arrival in the Story
  end:   1700001800               # unix-seconds; config.sample_interval.end_time
  duration_seconds: 900
  samples: 31                     # rows of the metric DataFrame inside the window
  n_min:   10                     # RCAConstants.n_min threshold
  sufficient: true                # samples >= n_min
```

| Attribute          | Description                                                                                                              |
|--------------------|--------------------------------------------------------------------------------------------------------------------------|
| `start`            | UNIX timestamp of the window's left edge (= `min(a.timestamp for a in Story.anomalies)`)                                 |
| `end`              | UNIX timestamp of the window's right edge (= `config.sample_interval.end_time` in offline mode)                          |
| `duration_seconds` | `end - start`                                                                                                            |
| `samples`          | Number of metric-table rows that fell inside `[start, end]`                                                              |
| `n_min`            | The `RCAConstants.n_min` threshold below which the correlation factor is considered untrustworthy                        |
| `sufficient`       | `true` when `samples >= n_min`. When `false`, the orchestrator neutralises `correlation` to `1.0` for every edge, and every entry in `uncorrelated_edges` carries `reason: window_too_short`. |

#### troubleshooting.add_anomaly

```yaml
add_anomaly:
  - event_id: cartservice.server.getCart.latency-50.1692569385
    closest_event_id: null          # null for a seed
    bt_id: business_transaction.purchase
    sim_total: 0.0
    sim_time: 0.0
    sim_topo: 0.0
    sim_bt: 0.0
    sim_metric: 0.0
    decision: seed                  # "seed" or "attach"
```

| Attribute          | Description                                                                                                              |
|--------------------|--------------------------------------------------------------------------------------------------------------------------|
| `event_id`         | `id` of the AnomalyEvent processed by StoryBuilder                                                                       |
| `closest_event_id` | `id` of the existing AnomalyEvent that scored the highest blended similarity with the incoming event. `null` for a seed |
| `bt_id`            | `entity_id` of the Business Transaction the event landed in, or `null`                                                   |
| `sim_total`        | Aggregated weighted similarity (`w_time·sim_time + w_topo·sim_topo + w_bt·sim_bt + w_metric·sim_metric`)                |
| `sim_time`         | Temporal-decay similarity component for the closest pair                                                                 |
| `sim_topo`         | Topological-proximity similarity component                                                                               |
| `sim_bt`           | Business-transaction similarity component                                                                                |
| `sim_metric`       | Metric-family similarity component                                                                                       |
| `decision`         | `attach` if the event joined an existing Story, `seed` if it started a new one                                          |

#### troubleshooting.edge_weights

```yaml
edge_weights:
  - src_entity_id: transaction_step.bt1.…A.client.client1
    dst_entity_id: transaction_step.bt1.…B.server.server1
    kind: call                      # "call" or "containment"
    metric_pair_candidates:
      - src_metric_id: …A.client.client1.error
        dst_metric_id: …B.server.server1.error
        correlation: 1.000          # |Pearson r|; null if skipped
        chosen: true                # this pair produced the link's correlation
        outcome: co_anomalous
        src_flat: true
        dst_flat: true
        src_anomalous: true
        dst_anomalous: true
        lag: 0                      # USE-leads-RED edges only (containment + op->resource-Service call): samples USE leads RED
    dst_anomaly_candidates:
      - metric_id: …B.server.server1.error
        anomaly_score: 0.880
        chosen: true                # max anomaly_score on dst -> drives dst_anomaly_score
    weight:
      value: 0.880
      correlation: 1.000
      dst_anomaly_score: 0.880
      lambda_factor: 1.00
```

| Attribute                  | Description                                                                                                                            |
|----------------------------|----------------------------------------------------------------------------------------------------------------------------------------|
| `src_entity_id`            | source entity of the directed edge (entity_id; for BT scope this is the step_id)                                                       |
| `dst_entity_id`            | destination entity of the directed edge                                                                                                |
| `kind`                     | `call` for a service-call edge, `containment` for an operation/step → owning-Service edge. A `call` edge whose `dst` is a resource Service (no Operations) is still `kind: call` but is treated as containment-equivalent for pair compatibility and `lambda_factor` (see `weight` row below). |
| `metric_pair_candidates[]` | Every compatible `(src_metric_id, dst_metric_id)` pair evaluated for this edge. The one whose `\|r\|` becomes `correlation` has `chosen: true`. |
| `dst_anomaly_candidates[]` | Every anomaly on `dst` that contributed to `dst_anomaly_score`. The one with the max value (after `rate_trigger_kappa` down-scaling) has `chosen: true`. Empty list ⇒ the `anomaly_score_floor` is used. |
| `weight`                   | Final composition of the edge weight. `value = correlation × dst_anomaly_score × lambda_factor`. `lambda_factor` is `λ_perim` (default 3.0) on USE-leads-RED edges — both **containment** edges (Operation/Step → owning Service) and **`call` edges whose dst is a resource Service** (a Service with no Operations: `pg`, `redis`, future `topic`, ...). On these call edges the pair-compatibility filter is widened to include `src.RED × dst.USE` (same as containment), and the same USE-leads-RED lag check (`use_lead_max_lag`, `use_lead_min_samples`, `use_lead_min_corr`) is applied. `lambda_factor = 1.0` on all other edges. |

`metric_pair_candidates[*].outcome` legend (= the per-pair classification produced by `correlation`). Three outcomes partition the (varying/flat) × (anomalous/not-anomalous) space — see [rca-case-study-basic.md §3.2.4](../root-cause-analysis/rca-case-study-basic.md#324-eligibility-rules-which-pairs-enter-the-pool) for the principle.

| Value                  | Meaning                                                                                                                                                                                                                                                  |
|------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `computed`             | Both sides varying (`std > 0` on both columns); Pearson `r` returned a finite value. `\|r\| = \|pearson(src, dst)\|`                                                                                                                                          |
| `co_anomalous`         | Pearson blocked (any side flat or NaN) AND both columns fired an anomaly on their endpoint. `\|r\|` is the **Jaccard overlap** of the two sides' per-sample anomaly indicators (`probe_score[t] ≥ anomaly_score_floor`) within the correlation window. Returns 1.0 when the anomaly windows match exactly, 0.0 when they're disjoint despite both ends firing. Generalises the former `stuck_flat_fallback` to cover flat × varying and missing × varying. |
| `skipped_no_anomaly`   | Pearson blocked AND at least one endpoint never fired an anomaly. Includes the former `skipped_one_flat` / `skipped_both_baseline` / `skipped_nan` cases. Pair dropped (`\|r\| = 0`).                                                                       |

#### troubleshooting.uncorrelated_edges

```yaml
uncorrelated_edges:
  - src_entity_id: transaction_step.bt1.…B.server.server1
    dst_entity_id: service.microservice.basic.B
    kind: containment
    reason: all_pairs_skipped
    explanation: "3 candidate pair(s), none reached a usable correlation: 3× skipped_no_anomaly"
```

One row per edge whose `correlation` could not be computed — i.e. whose entry in [`edge_weights`](#troubleshootingedge_weights) has `weight.correlation == 0`. The list is a derived view of `edge_weights[]` and exists purely to surface "which edges failed to correlate, and why" without forcing consumers to walk every candidate pair.

| Attribute       | Description                                                                                                  |
|-----------------|--------------------------------------------------------------------------------------------------------------|
| `src_entity_id` | source entity of the directed edge (same value as in `edge_weights[*].src_entity_id`)                        |
| `dst_entity_id` | destination entity of the directed edge                                                                      |
| `kind`          | `call` or `containment` (same value as in `edge_weights[*].kind`)                                            |
| `reason`        | Short reason code; see legend below                                                                          |
| `explanation`   | Human-readable detail. For `all_pairs_skipped`, lists the per-outcome breakdown (e.g. `3× skipped_no_anomaly`) |

`uncorrelated_edges[*].reason` legend:

| Value                 | Meaning                                                                                                                |
|-----------------------|------------------------------------------------------------------------------------------------------------------------|
| `window_too_short`    | `correlation_window.samples < correlation_window.n_min`. Story-wide condition — every edge inherits it; `correlation` is neutralised to `1.0` and edge weights fall back to anomaly-propagation only |
| `no_candidate_pairs`  | The edge-kind compatibility filter (`call` ⇒ RED×RED, `containment` ⇒ RED×USE, with `rate` excluded) produced an empty pair set. Typically because `dst` has no metrics of the required tier (e.g. a Service node with no USE timeseries in this Story) |
| `all_pairs_skipped`   | The compatibility filter passed at least one pair, but no pair yielded a non-zero correlation — every pair's `outcome` was `skipped_no_anomaly` (Pearson blocked AND at least one endpoint never fired), or `co_anomalous` whose Jaccard overlap was 0 (both ends fired but on disjoint sample sets). The `explanation` field carries the per-outcome breakdown |

#### troubleshooting.ppr

```yaml
ppr:
  restart_probability: 0.15
  weighted_anomaly_scores:          # teleport vector r (∑ weighted_value = 1)
    - entity_id: …
      weighted_value: 0.315         # absolute_value / Σ absolute_value
      absolute_value: 0.880         # raw per-entity anomaly_score
  transition_matrix:                # row-stochastic P, non-zero entries only
    - from_entity_id: …
      to_entity_id: …
      weight: 1.00
  visits_distribution:              # stationary distribution π (∑ value = 1)
    - entity_id: …
      value: 0.331
  iterations: 27
  converged: true
  final_delta: 8.91e-07             # ‖Δπ‖₁ on the final step
```

| Attribute                  | Description                                                                                                                        |
|----------------------------|------------------------------------------------------------------------------------------------------------------------------------|
| `restart_probability`      | ρ in the PPR update — per-step probability of teleporting via the restart vector instead of following an outgoing edge             |
| `weighted_anomaly_scores`  | Per-entity teleport weights (the `r` vector). `absolute_value` is the raw per-entity anomaly_score; `weighted_value` is the normalised share that sums to 1 |
| `transition_matrix`        | Non-zero entries of the row-stochastic transition matrix `P`. Dangling rows (no outgoing edges) are absent; their mass is redistributed via `weighted_anomaly_scores` |
| `visits_distribution`      | Per-entity stationary mass `π` after convergence (sums to 1). Each candidate's `score` in the Verdict is its entry here            |
| `iterations`               | Number of update iterations actually executed                                                                                      |
| `converged`                | `true` if `‖Δπ‖₁ < convergence_threshold` was reached within `max_iterations`                                                       |
| `final_delta`              | `‖Δπ‖₁` of the iteration that broke the loop (either by convergence or by hitting the cap)                                         |

#### troubleshooting.perimeters

```yaml
perimeters:
  - service_id: service.microservice.basic.B
    perimeter_score: 0.626          # Σ visits_distribution across this service's members
    service_score: 0.007            # visits_distribution value on the bare Service node
    direct_metric: error            # metric_type of strongest direct anomaly on the Service; null if propagated
    members:
      - entity_id: transaction_step.bt1.…B.server.server1
        score: 0.331                # this entity's visits_distribution value
        direct_metric: error        # strongest direct anomaly on this member; null if propagated
```

| Attribute             | Description                                                                                                                       |
|-----------------------|-----------------------------------------------------------------------------------------------------------------------------------|
| `service_id`          | `entity_id` of the Service that owns this perimeter                                                                               |
| `perimeter_score`     | Sum of `visits_distribution` over all members of the perimeter (the Service node plus its operations / steps in the PPR graph)    |
| `service_score`       | `visits_distribution` value on the bare Service entity alone (non-zero only when the Service has its own USE anomaly or receives propagated mass via containment edges) |
| `direct_metric`       | `metric_type` of the strongest direct anomaly on the Service node; `null` when all mass on the Service arrived via propagation    |
| `members`             | Ranked list (by `score` desc) of entity_ids that aggregate into this perimeter. Each entry carries the member's own `score` and `direct_metric`. The Service node itself is also a member |

### Anomaly_score gradations

| range     | Color    |   |
|-----------|----------|---|
| <0.1      | no color |   |
| 0.1 - 0.5 | yellow   |   |
| 0.5 - 0.8 | orange   |   |
| > 0.8     | red      |   |
