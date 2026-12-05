### Step input
* [story-builder.md](../docs/architecture/story-builder.md)
* [rca-design.md](../docs/root-cause-analysis/rca-design.md)
* [algorithms.md](../docs/analysis/rcaeval/algorithms.md)

### Step description
In this step we should onboard change that should be done in architecture. These changes are defined below, but not included to all other documents yet. We should update story-builder and RCA architecture to catch u with these changes. 

#### Changes

##### Change 1. Anomaly Detection approach. 
I have made a set of significant changes in architecture that should be taken into account:

```plantuml
@startuml

component "anomaly-processor" as AP
component "story-builder" as SB
database "key-metric-registry" as KMR
component RCA

AP-->KMR : read metric definitions
AP-->SB : anomaly event
SB--> RCA : process story
@enduml
```
`anomaly-processor` continuously tracks metrics state, detects anomaly and sends two messages-when anomaly is risen and when it normalizes. There are no extra messages between these two events. Message can contain the following data:
* timestamp when anomaly is detected
* current value
* predicted value
* predicted value upper and lower predicted interval limits.
* if needed-this message could also contain metric period (last N points)
It differs from our previous architecture we were continuously watching metric value. While metric storage itself is still available

##### Change 2. Data Model changes. 
ServerAPI used earlier was replaced with Operation class, which role is identical to one from DataDog. Operation is operation provided or consumed by Service, where Service can act as Server, Client, Consumer, Producer. Almost the same as in OpenTelemetry tracing.
```plantuml
package "Service Layer" as ServiceLayer <<Svc>> {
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

    ServiceInstance "1" o-r-> "0..*" Operation

}
```
Operations are detected from traces. When Service A calls service B it means that there will be a Server Operation on service A and Server Operation on Service B.
Metrics will be detected for every Operation, so - a record in `key-metrics-registry` will be created for every Operation. RED metrics will be calculated for every Operation (both on A service and B service sides) and Anomaly detection will also be set up.
Note that USE metrics belong to Service, not to Operation. 
Non-functional requirements were updated to handle this change.

##### Change 3. Operation can participate in Business Transactions
```plantuml
@startuml
class Step{
    OperationID: OperationID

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

BusinessOperation --> Operation

@enduml
```
Operation can participate in multiple business transactions, meanwhile it can participate in none. For example, Login API could be used in transactions A,B,C and could be used without Business Transaction (when the transaction is not known).
Operation itself doesn't know about BT, but RED metrics will be created for every Operation in every transaction and overall metric over Operation.   

##### Change 4. Test application model
Earlier we have used two applications as an example: 
1. OpenTelemetry AstroShop
2. `test_app` application from [requirements.md](../docs/requirements.md)

AstroShop should no longer be used. Instead, we should use sample RCA applications from RCAEval framework. See [rcaeval.md](../docs/analysis/rcaeval/rcaeval.md) paragraph `1.3 Пример: Online Boutique`. This sample should be used for the reason RCAEval contains test telemetry data that could be referred to. Earlier we have prepared [Quick Start](../README.md#quick-start) that describes how to install and use RCAEval

##### Change 5. We have chosen RCAEval as target RCA algorithms provider
Refer to [rcaeval.md](../docs/analysis/rcaeval/rcaeval.md). For Graph and Causal algorithms use this implementation as much as possible.

### Substeps

#### Substep 1. Refresh overall architecture
Update [rca-design.md](../docs/root-cause-analysis/rca-design.md) to catch up the changes. High Level architecture should be updated and validated. Contracts and responsibility split between story-builder, anomaly-detector and RCA module should be created, Even more - RCA module could be modularized to comply with RCAEval framework

#### Substep 2. Update story builder
[story-builder.md](../docs/architecture/story-builder.md) should be updated with new architecture. 

#### Substep 3. Update Graph RCA architecture
Changes should be made in [rca-design.md](../docs/root-cause-analysis/rca-design.md). This document should assume we obtain Story from story-builder. Sample stories should be prepared.  
Document [rca-case-study.md](../obsolete/rca-case-study.md) should be converted to Jupyter notebook where every RCA step should be demonstrated not only by schemas and explanations but by working code. 
Prior notebook will be created we should create sample HelloWorld notebook and setup instructions - how to install all the dependencies and make this notebook work. 

#### Substep 4. Update data model
See [data-model.md](../docs/observability-catalog/data-model/data-model.md) - this document should be updated to reflect changes declared in this plan item. Before update- provide changeset you plan to perform
