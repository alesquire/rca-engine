### Step input
* [rca-design.md](../docs/root-cause-analysis/rca-design.md)
These files are given to provide context. They don't contain the proper solution 
* [api-clustering.md](../docs/analysis/api-clustering.md)
* [business-transactions.md](../docs/analysis/business-transactions.md)

### Step Description
We need to refine approaches - how metrics are calculated out of all the telemetry and how they are used in RCA algorithms. 
I have discovered the following complex logic while studying DataDog and OpenTelemetry. 
```plantuml
@startuml

component Client
component Server

Client -r-> Server

@enduml
```
* Imagine we have Client that calls Server. Client writes client span, server writes Server span, but both these spand describe the same metric. But in some particular case there could be a communication problem, and client and server spans will differ (in terms of latency or errors for example). This behavior is not covered in our design. We should simehow calculate RED metrics, detect anomalies , build story, perform RCA calculation etc, but it is unclear how to do it with two sets of metrics - from client and from server. 
* In some cases one of two spans (server or client one) is absent, so we should support such situation as well
* In DataDog there are such concepts as Resource and Endpoint. It is unclear, how these entities are discovered and how they are stored in DataDog model. Which objects are created in catalog, which data remains in Telemetry database. Similar question for Dynatrace, if it has such concept as Resource. 
* Even more - if we are working with business transactions, one API (Resource) could participate in multiple transactions

Do research on DataDog and Dynatrace to figure out more details how do they discover metrics from traces and propose updates in our RCA architecture. 

Put the results of research to [advanced-metrics-discovery.md](../docs/analysis/advanced-metrics-discovery.md) first, and after I'll approve changes-update all our RCA architecture.