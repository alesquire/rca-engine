### Step input
* [rca-design.md](../docs/root-cause-analysis/rca-design.md)
* [selected-candidates.md](../docs/analysis/selected-candidates.md)

### Step description
I foresee the problem that one Service has multiple APIs exposed. Say 10 different APIs. Even 100% error increase on particular one API will give only 10% of total increase, and in real world scenario will be hidden behind the noise. It will negatively influence anomaly calculation and later on- Story composition and correlation coefficients calculation. 

See the following example

```plantuml
@startuml
title System Topology with Deploy Event (Directed Cyclic Graph)

skinparam componentStyle rectangle
skinparam component {
  BackgroundColor #DDDDFF
  BorderColor #333366
}

component "FE\nFrontend" as FE
component "GW\nGateway" as GW
component "CH\nCheckout" as CH
component "SIT\nSite" as SIT
component "PAY\nPayment" as PAY
component "INV\nInventory" as INV
component "DB\nDatabase" as DB
component "CA\n Shoppig Cart" as CA

cloud "Deploy_DB\n(09:45, v2.1)" as DEP #LightYellow
cloud "Error on Shopping cart\n(since 09:40)" as ERR #LightYellow


DEP --> DB : triggers\n(bad index)
FE --> GW : HTTP
GW --> CH : HTTP
GW --> SIT : HTTP
GW --> CA : HTTP
CH --> PAY : gRPC
CH --> INV : REST
PAY --> DB : SQL
INV --> DB : SQL
PAY --> CH : retry/callback\n(creates cycle)
ERR --> CA: returns errors

note bottom of DB
  Real root cause:
  DB has a bad index
  after a deploy at 09:45.
  Anomalies detected at 10:00
  (15 min propagation delay)
end note
@enduml
```
Gateway that publishes APIs from 3 upstream services: Site, Checkout and Shopping cart. Checkout and Shopping Cart experiences problems. These problems are independent with different root causes. But close in time. Call rate to these APIs is small (1% of total flow of gateway) while Site flow is 98%. So Cart and Checkout problems will be hidden within total flow through gateway. Even more-it will be hard to distinguish both problems.   
We need to understand how to detect these errors in gateway flow and how to distinguish that we have two problems and two root causes. 

So - good solution here is to perform API clustering to deal with those APIs separately. So every API should become a separate Entity with anomaly detection, correlation etc. performed. Explore candidates-how do they solve such problem-does they perform API clustering and how (automatic algorithms, tracing-based approach). Or there are other options?

### Substeps

Work in [algorithms](../docs/root-cause-analysis) folder. What we need to do is to:
1. Explore candidates how do they solve this problem and prepare new document `api clustering.md` where every reasonable candidate is described in moderate details. Link to source should be given. Evaluation table should be at the end og document
2. Update [rca-design.md](../docs/root-cause-analysis/rca-design.md) document to include clustering into our algorithms description
3. Update architecture [candidates_architecture.md](../docs/analysis/generic-rca-architecture.md) to onboard this algorithm
4. Update [Graph vs causal RCA worked example](../docs/external-documents/rca-graph-vs-causal-merged.md#worked-example-with-numbers) to explain algorithm in more details. Note that scenario itself is extended, so other three algorithms mentioned in document should be also updated.
