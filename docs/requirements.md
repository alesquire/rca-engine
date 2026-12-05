<!-- TOC -->
* [RCA PoC — Requirements & Task Definition](#rca-poc--requirements--task-definition)
  * [1. Project Goal](#1-project-goal)
    * [Scope Definition](#scope-definition)
  * [2. What This PoC Proves](#2-what-this-poc-proves)
  * [3. Detailed requirements](#3-detailed-requirements)
    * [Target scenarios samples](#target-scenarios-samples)
    * [Non-functional requirements](#non-functional-requirements)
    * [Functional requirements](#functional-requirements)
      * [1. Topology](#1-topology)
      * [2. Telemetry](#2-telemetry)
      * [3. Root Cause Analysis](#3-root-cause-analysis)
      * [4. Work with business transactions](#4-work-with-business-transactions)
      * [5. Real User Monitoring](#5-real-user-monitoring)
    * [Key Architectural Constraints](#key-architectural-constraints)
  * [4. Definition of done](#4-definition-of-done)
    * [Feature proof approach](#feature-proof-approach)
    * [Is given as input](#is-given-as-input)
    * [In project scope (we build / configure these)](#in-project-scope-we-build--configure-these)
    * [Out of scope](#out-of-scope)
  * [5. Functional Scopes](#5-functional-scopes)
    * [Scope 1. `test_app` application](#scope-1-test_app-application)
      * [Topology (model) scope](#topology-model-scope)
      * [Business Transactions](#business-transactions)
      * [Fault Scenarios](#fault-scenarios)
<!-- TOC -->

# RCA PoC — Requirements & Task Definition

## 1. Project Goal

To build an end-to-end realtime Root Cause Analysis (RCA) system with capabilities inspired by Datadog Watchdog and Dynatrace Davis AI, and other modern Opensource RCA engine. Proof of Concept in case of success should become a foundation of the RCA system used for Huge Walmart-size enterprise. 

### Scope Definition
In future - the result of PoC should be embedded to the existing Observability system as a module, so the following functional landscape should be considered

| Functional module                      | State in current Observability system                   | Expectation from PoC                                                                                                                                                                                                 |
|----------------------------------------|---------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Telemetry capturing                    | Exists. Telemetry is captured via Open Telemetry        | Not a target. All architecture decisions are made. OpenTelemetry should be used. We can use sample telemetry generator,                                                                                              |
| Telemetry storage                      | Exists. Data is stored in Victoria Metrics & Clickhouse | Not a target. Telemetry storage is assumed as existing.                                                                                                                                                              |
| Service Topology detection and storage | Exists, but could require improvements                  | One of targets. We should design proper topology storage that will fit RCA needs, or if we take existing Opensource RCA tool- it could be required to align topology storage with this library                       |
| Anomaly detection                      | Doesn't exist                                           | One of targets. If opensource tool offers better functional/non-functional fit- existing implementation could be replaced                                                                                            |
| Root Cause Detection                   | Doesn't exist                                           | The primary goal. To implement and test RCA module. It should be implemented initially on artificial data, but later- will be tested on real data                                                                    |
| Working with business transactions     | Doesn't exist                                           | One of targets. From business perspective - insidents influence on our customers that interface with our applications in terms of business transactions. RCA should firstly be done in terms of business transaction | 
| UI                                     | Exists. Could require improvement                       | Not a target. In PoC it will be enough to have CPI with YAML input/output                                                                                                                                            |
| Incident Management System             | Exists.                                                 | Not a target.                                                                                                                                                                                                        |

Implementation will include three functional scopes:
1. Scope 1. Simple application that has ~10 services and 3 business transactions 
2. Scope 2. Moderate application that will have ~50 services and 10 transactions
3. Scope 3. Enterprise-grade application with >100k services

Despite such sequential approach-all design decisions even for Level 1 should be made to cover Level 3 scale. 

## 2. What This PoC Proves

| Question the PoC answers                                                                                                                       | Deliverable                                                                                                           |
|------------------------------------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------|
| Research modern industry to understand how solves RCA question, find architectural patterns and ready to use Opensource libraries              | Documents. Detailed analysis of proprietary and opensource RCA/Observability tools with their algorithms              |
| Design architecture that will cover functional and non-functional requirements and will use Opensource tools as much as possible               | Documents. High level design that describes chosen algorithms and proposed 3rd party to use                           |
| Implement PoC according this architecture and test it on sample scenarios to understand how functional and non-functional requirements are met | Source code. CLI output pinpointing the faulty component with a ranked score, while target fault scenarios are passed |

## 3. Detailed requirements

### Target scenarios samples
| Symptoms                                                    | Scenario details and Root Cause                                                                                                                                                                       | How is detected                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
|-------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| User can't login                                            | DB that is used by Identity Management microservice is down, Identity Management microservice can't read users data                                                                                   | Identity management REST API error rate metric shows 100% of errors on /login API. DB monitoring shows that DB is down                                                                                                                                                                                                                                                                                                                                             |
| Offer checkout error rate increased to 50%                  | Incorrect load balancer configuration was uploaded by patch installed 15 min ago. This configuration sends 50% of traffic to incorrect destination                                                    | REST API on balancer shows 50% error rate for 15 minutes. There was a deployment event on balancer 15 minutes ago. One of balancer downstream shows normal traffic amount, while another backend traffic shows anomaly- zero traffic                                                                                                                                                                                                                               |
| Mobile application can't load taxes information             | There is a bug in tax calculator microservice. A lot of errors in Tax Calculator logs.                                                                                                                | Mobile application reports errors in tax calculation transaction. Error logs in tax calculator microservice. Logs shows NullPointerException and stacktrace                                                                                                                                                                                                                                                                                                        |
| Product catalog browsing is extremely slow during last hour | Catalog DB works slowly as there is an data migration session at the same time. This session consumes 90% of DB CPU                                                                                   | Catalog service response time on /products API is in anomaly. It is 10 times bigger that in usual time (Friday, 4PM). DB monitoring also shows that typical response time of queries from Catalog service is increased. HW monitoring shows that there is a CPU consumption spike started 1 hour ago. Also we see that there is an unusual SQL query flow from Migration microservice and it has started 1 hour ago                                                |
| Order checkout is not performed                             | Messages are sent to Kafka topic, but are not consumed due to network issue- consume can't connect to Kafka                                                                                           | Number of successfully completed business transactions "order checkout" has decreased to 10%. No specific errors on Order-manager microservice. Se see that is sends messages to Kafka. Consumption lag on topic OrdersAntifraudVerification. We see that 30 min ago this lag started to grow. Microservice Antifraud number of consumed messages is in anomaly. It decreased to zero. We see errors in host logs- destination unreachable- possible network error |
| Replicas fault causes DB outage                             | There is a DB that contains three replicas. Two replicas are hosted in one availability zone, one replica - in another. First AZ is down, two replicas (majority are down, so entire DB becomes stale | DB is modeled as cluster- there are dependencies between nodes. Metric shows that DB is switched to readonly mode, in the same time- two nodes are down. These events could be correlated                                                                                                                                                                                                                                                                          |
| User can't purchase product from Web/Mobile application     | There is a problem with one of backend microservices - "sales", that returns http 500 error only on request with particular product. User clicks on Purchase button  and observes error               | Traces shows E2E request path from user device to particular microservice that shown error rate ncrease in particular Business transactin                                                                                                                                                                                                                                                                                                                          | 
### Non-functional requirements
* Telemetry and topology should be captured and processed in realtime. Delay between event that occurs in real world and reaction on this event should be <1 min E2E 
* System should be ready to work with rare events. In most cases there will be no statistical information about how outage in Entity A influenced entity B. But we have a lot of statistics in regular conditions
* System could involve LLM into analysis, but it should be done only as an exception. regular data analysis should be performed via deterministic algorithms

Target volumetrics: 

| Parameter                                                     | Value                    |
|---------------------------------------------------------------|--------------------------|
| Number of k8s deployments                                     | 100k                     |
| Average number of pods per deployment                         | 3                        |
| Average number of containers per pod                          | 1.1                      |
| Version updates per day on production                         | 10k                      |
| Pod restarts per second                                       | 0.5                      |
| New microservices per day                                     | 100                      |
| Number of database clusters                                   | 80k                      |
| Number of logical databases                                   | 100k                     |
| Number of Kafka brokers                                       | 100                      |
| Number of Kafka topics                                        | 50k                      |
| Number of k8s clusters                                        | 10                       |
| Number of namespaces per cluster                              | 3k                       |
| Number of load balancer clusters                              | 20                       |
| Total number of virtual hosts on all balancers                | 500                      |
| Terminated entities (process, service) retention time         | 14 days                  |
| Number of tracked mobile applications                         | 10                       |
| Number of tracked mobile application versions                 | 100                      |
| Number of Web applications                                    | 100                      |
| Average number of modules in one application                  | 50                       |
| Average number of views in one Web/Mobile application         | 100                      |
| Target number of simultaneous Web sessions                    | 100k                     |
| Target number of simultaneous Mobile Application sessions     | 100k                     |
| Average number of actions in Web/Mobile application per user  | 1 in 10 sec              |
| Average number of metrics per Process                         | 30                       |
| Metric capturing frequency (measurements per metric per time) | 1 per minute             |
| Average number of anomalies per entire system                 | 1 per minute             |
| Peak number of anomaly events                                 | 10 per sec during 15 min |
| Target number of incidents processed in parallel              | 15                       |
| Average number of business resources per service              | 30                       |
| Target number of Business Transactions                        | 100                      |
| Average number of Services within one BT                      | 20                       |
| Average number of operations within one BT                    | 50                       |


### Functional requirements

#### 1. Topology
* System should be able to work with the following entities that send the telemetry:
  * k8s objects (pods, deployments)
  * services that a running on VMs/docker containers
  * data bases
  * message brokers
  * virtual machines/bare metal hosts
  * load balancers
* System should work with topology model that stores entities and their relationships
* Entities should have primary keys (identity). Natural identity (produced from entity parameters) is preferred over synthetic one (GUID)
* Several type of entity relationships should be supported:
  * Calls. One Service calls another Service/resource
  * Hosts. Service works on resource
* It is anticipated that system can automatically build this topology from telemetry, but it is acceptable if system will work with topology populated externally
* Topology model should be capable to model k8s Workload (pods) that contain multiple containers
* Topology model should be able to track detailed DB architecture:
  * On physical layer typical DB contains several replicas, some of them could be active, other in standby, or they can be equivalent. DB cluster could contain an additional units for quorum management, sharding, load balancing
  * On logical layer typical DB contains multiple logical databases (schemas, collections etc.). Particular service works with a logical DBs that are hosted in a physical DB cluster
* The following target databases should be supported by topology:
  * PostgreSQL
  * Oracle
  * Redis
  * Valkey
  * Clickhouse
  * MongoDB
  * Cassandra
  * VictoriaMetrics
* Topology model should track Message Broker architecture:
  * On physical layer there are clusters that contain replicas, zookeeper nodes for quorum management, schema registries, other supplementary units
  * On logical level there are topics, queues. Service communicate via topics/queues, that are hosted within clusters.
  * Model should also take into account that on logical layer there could be sublevel entities such as partitions and consumer groups
* Topology model should support the following message broker types:
  * Kafka
  * RabbitMQ
* Topology model should support service communication trough load balancer
  * Load balancer configuration with multiple virtual hosts should be supported
* Topology model should describe infrastructure domain, including the following hierarchy:
  * regions 
  * availability zones
  * data centers
  * server rooms
  * k8s clusters
  * hosts (vm, bare metal)
* Topology model should support service grouping into higher level topologies
* Topology model should be able to track entity ownership by teams  

#### 2. Telemetry
* System should be able to work with at least the following telemetry types:
  * traces
  * metrics
  * logs
  * events
* Entire telemetry is time-series organized and has timestamp, payload and supplementary attributes that depend on telemetry type and scenario
* It is anticipated that telemetry is captured by Open Telemetry protocol and telemetry follows Semantic Convention rules
* System should explicitly work with events (crashes, errors, maintenance/deployment actions). Event could be one of root causes of incident. 
* Some metrics are seasonal with strong seasonality, others could be mostly-uniform. Algorithms should be ready to detect anomalies in seasonal metrics.
* It should be possible to auto-detect confidence interval for metric values, and also to specify it manually
* Events in most cases are random and sparse.

#### 3. Root Cause Analysis
* The following RCA detection approaches should be used:
  * Causality using connectivity graph (service and resource topology)
  * Temporal dependency. Cause should happen before consequence
  * Statistics. How entities influenced one another in the past
* At least the following cases should be taken into account as possible root cause:
  * anomaly of metric on dependent entity
  * event on dependent entity
* Algorithms should take into account that entities may produce mutual affections one on another, so they are modeled by Directed Cyclic Graph rather than by Acyclic one
* System should perform Impact Analysis and detect level of affect from incident:
  * number of affected users
  * number and types of affected business transactions
  * number of user sessions within RUM domain

#### 4. Work with business transactions
* BT is defined by business-transaction-id attribute in trace spans
* System should capture and store BT topology using traces. BT is a group of similar traces (having the same business-transaction-id) over period of time (usually 24 hours)
* BT instance is defined by business-transaction-instance-id attribute. All traces that has identical value if this attribute in spans belong to one BTI
* System should detect sub-topology of services involved to BT. Service that was involved at least in x% (usually >1) of BTI of particular BT
* BT has its own RED metrics
* System should calculate metrics in terms of BT. For example number of calls to particular shared API in terms of BT
* System should perform RCA in terms of BT and BTI. If anomaly in BT RED metrics is detected- RCA process should be triggered 
* System should be able to calculate impact analysis to detect % of BTI are affected by particular root cause

#### 5. Real User Monitoring
* System should be able to track user activity from the following channels:
  * Mobile Devices (Android, iOS)
  * Web Applications
* System should track that applications are composed of modules and correlate where possible telemetry and Root Cases with particular module
* System should track applications and module versions
* System should be able to detect that problem is related only for particular application version
* System should be able to track user sessions as a long term sequence of calls
* User Sessions could be correlated with Business Transaction:
  * Business Transaction could be started from particular action on UI within a session
  * Session could involve several business transactions (login, browse catalog, purchase)
* System should be able to track views within application. Session could involve particular view 

### Key Architectural Constraints

- **No labeled training data.** All Tier 1 algorithms must work unsupervised or with only the known topology graph.
- **Cold-start capable.** Anomaly detection must produce useful output within 30 minutes of data collection (at 1-minute metric resolution).
- **Pluggable algorithms.** The RCA engine must accept a standard input (topology graph + anomaly scores + metric time series) and run any algorithm that conforms to that interface. Adding a new algorithm should not require changing the generator or anomaly detector.
- **Reproducible fault injection.** Each fault scenario is a named configuration. Running the same scenario twice produces comparable (not identical, since generators are stochastic) telemetry and RCA results.
- **Future-proofable.** The topology data model and metric interface must be designed so that replacing the telemetry generator with real Kafka streams + VictoriaMetrics is a configuration change, not a rewrite.

## 4. Definition of done

### Feature proof approach
For every functional scope the following approach is used:
* There is a working application that:
  * Is modeled in observability catalog. Topology model pre-exists.
  * Application provides sufficient telemetry - logs, metrics, traces
* There is a workload generator that emulates user activity according to level scope (number of business transactions)
* There is a fault scenarios executor. According to level definition-incident occur with different services and resources
* RCA system continuously consumes telemetry, detects incidents and automatically determines Root Cause. Result of incident detection and root cause detection is published to CLI console. 

### Is given as input
* Sample application that supplies telemetry
* Topology model
* Telemetry storage

### In project scope (we build / configure these)
* Workload generator
* Fault scenarios executor
* RCA module

### Out of scope
* Web UI or dashboards (CLI only for this phase)
* Continuous learning / feedback loop
* Agents for telemetry capturing

## 5. Functional Scopes

### Scope 1. `test_app` application

```plantuml


@startuml
title Sample application architecture

skinparam componentStyle rectangle
skinparam component {
BackgroundColor #DDDDFF
BorderColor #333366
}

actor "User" as user 
component "BorderLoadBalancer" as BLB
component "Model" as model
component "Userdata" as userdata
database "Userdata DB" as UDB
component "Model Load Balancer" as MLB
database "Model DB" as MDB
cloud "Telemetry Storage" as telemetry



user --> BLB
BLB --> model
BLB -->userdata
userdata --> UDB
model --> MLB
model --> telemetry
MLB --> MDB

@enduml
```

#### Topology (model) scope
* 1 frontend microservice
* 3 backend microservices
* 2 data bases
* load balancer
* call to external integration - Telemetry storage

#### Business Transactions
| Transaction     | Details                                                                                                                                                                   |
|-----------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Search topology | Search by different parameters - tenant, URL, system name etc. Should return topologies from 1 to 1000 systems                                                            |
| Create subset   | Create and modify in a loop                                                                                                                                               | 
| Get status      | Calculates current model health status by querying Telemetry metrics and computing their status. Calculation time depends on model size and Telemetry storage performance |

#### Fault Scenarios
1. Outage
   1. Microservice is down 
   2. DB is down 
   3. Load balancer is down 
   4. Telemetry module is not available 
2. Performance (causes latency issues)
  * DB is overloaded by different transaction
  * Microservice is overloaded by this transaction
  * Microservice is overloaded by other transaction
  * VM is overloaded by background process that affects DB
  * Telemetry module is degraded and responds with increased latency
* Errors introduced by deployment
  * Damaged DB table structure
  * NPE on one of microservice API
  * Wrong balancer configuration
  * Incorrect metric definition were uploaded that caused HTTP 500  when attempting to get systems status


