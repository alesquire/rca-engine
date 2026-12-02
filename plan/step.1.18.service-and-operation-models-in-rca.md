### Step input
* [Service-only case-study notebook](../obsolete/rca-case-study-service-only.ipynb)
* [rca-design.md](../docs/root-cause-analysis/rca-design.md)
* [rcaeval](../dependencies/rcaeval) - folder with RCAEval framework

### Step details
Current RCA design and its implementation in notebook assumes that topology is flat (i.e. there are only Services that call one another), all metrics belong to service itself. Both RED (latency and traffic) and USE (CPU) ones. 
Later in we have defined more complex data model. 

```plantuml
package "Service Layer" as ServiceLayer <<Svc>> {
    
    class BusinessTransaction
    
    class Step
    
    class ServiceInstance {
        id: ServiceId <<PK>>
        env: string <<PK>>
        version: string<<PK>>
        serviceType: ServiceType
        clusterId: string <<FK>>
    }

    class Operation {
        id: OperationID
        serviceId: ServiceId
        kind: string
        operation: string
        url: string
        method: string
        topic: string
        toServiceId: ServiceID
        toResouceId: OperationID
    }
    
    class Process{
    }

    ServiceInstance "1" o-r-> "0..*" Operation
    ServiceInstance "1" -d-> "0..*" Process
    
    Step --> Operation
    Step -->Step :parent
    BusinessTransaction o--> Step

}
```

There are Services that contains Operations and communicate between one another via Operations. I.e. the communication looks like (it reflects trace sequence of CLIENT and SERVER spans).

```plantuml

class "Service\nA" as SrvX
class "Service\nB" as SrvY
class "Operation\nclient" as OpX 
class "Operation\nserver" as OpY 

SrvX-r->OpX
OpX -r-> OpY : calls
OpY-r->SrvY
```

Operations participate in BusinessTransaction as Steps.
In this architecture I assume that RED metrics belong to Operations, while USE metrics should belong to Service itself. In more advanced future model I assume there will be also infrastructure (Resource) layers - Service will refer to Processes (docker containers) working on Hosts, and these items will also have USE metrics. 

We should rework RCA architecture to enable working with more complex topology graph and more complex metrics belonginess. 

#### Entity_id

All objects that we are working ith are entities. Every entity is characterized by:
* entity_type (currently service,operation)
* entity_id. ID is unique amongst all entities within type. There is no fixed entity_id format as of now. But this format depends on entity_type and can contain several items divided vy dot (`.`)

| Entity type | Entity type format                               |
|-------------|--------------------------------------------------|
| service     | {service_name} - one value                       |
| operation   | {service_name}.{operation_kind}.{operation_name} |
| anomaly     | {metric_id}.{timestamp}                          |


#### Key-metrics-registry
Metrics that solution works with is described in key-metric-registry formerly referred as KMR. 
KMR describes all metrics that should be processed by solution and is stored in [key-metrics-registry.csv](../data/sample-data/service-and-operation/key-metric-registry/key-metric-registry.csv) file.
It has the following structure

| field                   | description                                                                                                    | example                        |
|-------------------------|----------------------------------------------------------------------------------------------------------------|--------------------------------|
| id                      | {entity_type}.{entity_id}.{metric_type}                                                                        | cartservice.getCart.latency-90 |
| entity_id               | ID of entity that metric is related to- Service or Operation                                                   | cartservice.getCart            |
| entity_type             | Type of entity. Currently one of : service, operation                                                          | service                        |
| metric_type             | Type of metric. One of: rate, latency-90, latency-50,errors, cpu, log-errors                                   | latency-90                     |
| business_transaction_id | ID of business transaction, if this metric is related to BT. (USE merics never velong to BT)                   | view-subset                    |
| step_id                 | ID of step of business transaction. colud be equal to operation name, but could differ                         | getCart                        |
| query                   | PromQL query to get metrics value. Should be empty if metric values are generated or got from external service | {service='cartservice'}        |
| anomaly_id              | ID from external anomaly detection service. should be empty by default. will be set later                      |                                |


### Substeps

#### Substep 1. Research RCAEval
Research RCA Eval for more advanced samples where such topology split between Service, Operations and Resource split exist. 

#### Substep 2. RED and USE Metrics split. 
In this step we assume that every service will have exactly 2 operations - client and service ones. And there should be RED metrics for both. USE metrics should belong to Service itself.
Sample data and Graph should be modified to support such model.  

#### Substep 3. Per-service operations
Every service has either server or client  metrics. But earlier we've decided to have both client and server ones as traces get both. We should generate pair ov metrics out  of one metric per connection.

#### Substep 4. Correct relationship treatment in RCA
When we do the correlation between metrics during our RCA we should somehow assume that service and operation is almost one entity, as Operation is a logical interface of service. So relation Service → operation is within one perimeter, while Operation → Operation is a communication between two services. Analyze algorithms and propose if there should be some improvement for correct RCA discovery to handle such relationships.    

