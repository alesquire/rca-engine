<!-- TOC -->
    * [Step Input](#step-input)
    * [Step description](#step-description)
    * [Substeps](#substeps)
      * [1. Model preparation](#1-model-preparation)
      * [2. Business Transactions](#2-business-transactions)
      * [3. Update test_app services to send correct telemetry identities](#3-update-test_app-services-to-send-correct-telemetry-identities)
      * [4. Key Metrics Definition](#4-key-metrics-definition)
      * [5. Compute RED metrics from Traces](#5-compute-red-metrics-from-traces)
      * [6. Grafana Dashboard](#6-grafana-dashboard)
<!-- TOC -->

### Step Input
* [requirements.md](../docs/requirements.md#scope-1-test_app-application)

### Step description
As a result we should have:
* YAML model of sample application (test_app)
* Sample application provides Key Metrics that are stored in Telemetry storage, we have PQL queries to continuously query these metrics
* Sample application is covered with traces that contains information about target business scenarios
* RED metrics are calculated from traces and are stored in Telemetry Storage. Set of metrics is aligned with set of Business TRansactions
* Grafana Dashboard is provided to demonstrate all Key Metrics
### Substeps

#### 1. Model preparation
Prepare a topology of sample application, split by archetypes. note that here we should consider the following
1. Microservice should include container information. So we are preparing to support cases where there are multiple containers in deplloyment. Not it means that we should store container name on System
2. For DB we should introduce logicalDB archetype and create three level DB hierarchy in model: technology, instance, logicalDB
3. For microservices let's add an information about their k8s services. Which Services belong to which microservice, which API is exposed trough which microservice
4. In sample application we call external Telemetry Storage, that is not an integration- this is a set of systems as well- we should discover these systems from traces diring systems status calculation
5. model should contain all levels - systems, components. containers, links and link definitions. Endpoints and Peers are optional.
Result :
* test_app topology model YAML, that could be visualized in test_app itself
* YAML should contain necessary metainformation

#### 2. Business Transactions
Prepare list of business transactions and topology of services that participate in these transactions. Goal is to determine- which APIs are called within every service and every transaction. So we should have a table with services ans their APIs and information- in which transaction does this API participate.
Every Business Transaction should be created in FineDog to have a unit_id that we'll later set to traces.
See the internal transaction analysis (wiki page 7731433200) that analyzes one of transations
Result:
* Table with transactions analysis
* Business transaction IDs created in Finedog

#### 3. Update test_app services to send correct telemetry identities
Currently there is no definite telemetry contract between test_app model, logs, traces and metrics. Business Transactions are not mentioned in traces at all.
To solve this problem we have introduced such concept as [Identity](../docs/contracts/entity-contracts.md#identity).
We should update all services we can influence to send correct (and identical) Identities according to the following table

| Archetype     | Identities                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| ------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Microservice  | - k8s runtime attributes (internal telemetry RFC, wiki page 7432640933)<br>- Instance Identity (internal telemetry RFC, wiki page 7432640933) (only env attribute) |
| Service on VM | - VM and Bare Metal (internal telemetry RFC, wiki page 7432640933)<br>- Instance Identity (internal telemetry RFC, wiki page 7432640933) (only env attribute)      |
| Load Balancer | TBD- now standard doesn't cover LB Identity. We could use test_app IDs                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| PostgreSQL    | TBD                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| ArangoDB      | TBD                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
Attach the business.service attribute to affected spans as described in the internal telemetry RFC (wiki page 7432640933, §3.8).
Result:
* we can query telemetry by Identities

#### 4. Key Metrics Definition
Define list of key metrics for every service, taking into account Business transaction-based API segmentation. We should prepare a table with services and for every service provide a list of metrics that we should capture. Typical metrics are described in https://github.com/alesquire/apm-research/blob/master/architecture/story-builder.md#32-metrics.
We should read metrics for every system, component and container where possible to correlate for example D response time with host CPU.
For every metric we should provide query to get this metric.
Result:
* Table of services and their Key Metrics with queries

#### 5. Compute RED metrics from Traces
In future-most of metrics should be calculated from traces. Currently such functionality exists in ObservabilityPlatform, may be we can reuse it. What should be done:
* read all traces that belong to our solution
* calculate RED (Rate, Error, Duration) metrics from spans. TBD- server or client. This will be global metrics, not BT- scoped
* split spans by Business Transactions and define ServerAPIs that participate in transactions
* Calculate RED metrics for every ServerAPI
* store these metrics back to ObservabilityPlatform
  Result:
* Working code of any kind that will process traces and write RED metrics

#### 6. Grafana Dashboard
Dashboard should show all metrics from all services. It should show:
* Business transaction metrics
* System metrics
* Component metrics
* Container metrics
  Result:
* We should show that when we invoke business transactions- how it influences all metrics on all levels