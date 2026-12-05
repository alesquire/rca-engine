### Step input
* [rca-case-study-service-only.ipynb](../obsolete/rca-case-study-service-only.ipynb)
* [rca-design.md](../docs/root-cause-analysis/rca-design.md)
* [business-transactions.md](../docs/analysis/business-transactions.md) - this design is obsolete. get only the main idea
* [kmr.py](../code/rca/engine/dto/kmr.py) - structure of key-metrics-registry that contains information about metric belonginess to transaction and step

### Step Description
Business transactions are the First class passenger in our RCA algorithm. There are Services and Operations, they communicate in terms of Business Transactions and Steps. 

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

    }

    ServiceInstance "1" o-r-> "0..*" Operation
    
    Step --> Operation
    Step -->Step :parent
    BusinessTransaction o--> Step

}
```
In general, it means that Service A calls Service B in context of Step within Business Transaction. 
Consider Business transaction as Trace and Step and span within trace. Span has its parent, and it refers to operation that participates in span. In current model there will be a sequence of client and server operations that same as there is a sequence of client and server spans.
* There is business transaction instance (BTI) and business transaction (BT). 
  * BTI is similar to one particular trace. one customer session that purchases something in our application
  * BT is an aggregation of multiple BTIs - an average purchasing process.
* There is a BT topology stored in topology store. A graph of steps and steps relationship to Operations. 
* BTI is not stored in topology store, it is referred in traces only.
* Business Transaction structure is composed as an aggregation of multiple traces. These traces are similar but not identical, so Step has frequency parameter that shows how frequently this step appear in BTIs of this BT. 100% means that every BTI will contain such step. 
* BI and Step has IDs. Step ID shows path of its parent steps IDs, and its personal ID. Refer to  [entity-contracts.md](../docs/contracts/entity-contracts.md)
* When Operation is called within Business Transaction- business_transaction_id and step_id is added to MetricDefinition and to metric value itself in Topology Store. So
* One operation could be called multiple times within one BT in different Steps, and it will have different MetricDefinitions
* RED metrics mostly belong to BT. I.e. for Operation there will be multiple MetricDefinitions in KMR, while Operation will be the same
  * One Operation per all BTs and Steps
  * Dedicated MetricDefinition per Step in BT
* USE metrics belong to Service and thus are not BT - scoped

RCA amd Topology Storage should consider this structure: Services, Operations, BTs and Steps.

### Substeps

During this step we should prepare a dedicated notebook - rca-case-study-bt.ipynb. A copy of [rca-case-study-service-and-operation.ipynb](../obsolete/rca-case-study-service-and-operation.ipynb).
And dedicated data should be prepared in folder [sample-data](../data/sample-data) `samlpe-data-bt` based on [service-and-operation](../data/sample-data/service-and-operation)
Note that we are working on notebook sequentially. I.e. if we update cell-we shouldn't update all subsecuent cells immediately. Stabilize one cell, when it is stable-proceed with the next substep. Every substep works with a set of cells. 

SRE scenario is the following:
* we experience performance degradation of BT, that is measured on frontend
* we start investigation to explore-what is the root cause

Notebook should contain all explanation of how we work with BTs.

#### Substep 1. Prepare sample scenarios.
Let's take Online Boutique architecture as starting point we should prepare two BTs:
* get-products. user lists products that is available in catalog
* purchase. user puts product to shopping cart and purchases

The same set of Services as currently should remain. Set of Operations should be extended if needed. Note that every BT should contain at least one service that is called more than one time via different transactions.

Only `Purchase` BT should suffer from anomaly. `get-products` should not be influenced by our anomaly as `cartservice` shouldn't participate in `get-products` 

Prepare diagrams that visualize these BTs.

As a result we should update diagrams and description in the beginning of our notebook.

BT design (scope, modeling rules, diagrams, step trees, anomaly critical path) is documented in [root-cause-analysis/business-transaction-case-study.md](../obsolete/business-transaction-case-study.md). The notebook intro should link to this file instead of duplicating the diagrams.

#### Substep 2. Prepare sample telemetry 
Take existing metric CSVs as a starting point and prepare inherited telemetry of our imaginary BTs.
As a result we should prepare CSVs and update notebook to:
* load metrics
* calculate and store anomalies
* visualize anomalies

#### Substep 3. Prepare topology
This step will require to re-architecture topology store as we should add two more levels- BT and Step and correctly model it. And we should correctly work with in tin TopologyStore methods

As a result we should prepare updated `tolopogy.yaml` , update topology-related cells

#### Substep 4. Actualize Story Builder

#### Substep 5. Actualize RCA

#### Substep 6. Merge per-BT and non-BT logic
After we introduced BT-scoped RCA we've lost non-BT features we had earlier. 
BT-scoped RCA answers the question like "purchase function is out of order, what's the reason". While there is another scenario like "I see increased latency on frontend, what could be the reason". In latter case there is no BT scope-we know only services and operations connectivity and metrics.
So we should distinguish two cases in Story:
* Story is BT scoped, we know which transaction is affected in Story. See data example [sample-data-bt](../data/sample-data/sample-data-bt) 
* Story is not BT scoped. There is no BT context in Story. See data example [service-and-operation](../data/sample-data/service-and-operation)
We assume that Story handles one or none BT. 

Design and implement logic that will handle both of the cases. 

#### Substep 7. Entity_id refactoring.
See more details in [entity-contracts.md](../docs/contracts/entity-contracts.md)
The following rules should be followed:
* Entity_id parsing is prohibited. 
  * Entity_id should be used as is and no secondary information could be extracted. Entity should be always located in storages by entity_id. 
  * entity_type could be used to understand where to locate particular entity 
* The following responsibility split should be used between storages:
  * KMR declares metrics that are related to entity. In general-metric should belong to any entity: Service , Operation etc. 
  * KMR declares also a MetricDefinition. Metric Definition is not an entity, but it should be cached and accessed by metric_id.

