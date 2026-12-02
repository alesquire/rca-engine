<!-- TOC -->
    * [Step input](#step-input)
    * [Step description](#step-description)
    * [Specific scenarios](#specific-scenarios)
      * [Load balancing](#load-balancing)
      * [Communication trough Kafka topic](#communication-trough-kafka-topic)
      * [Communication with database](#communication-with-database)
      * [Web and Mobile applications](#web-and-mobile-applications)
    * [Rules](#rules)
    * [Substeps](#substeps)
      * [1. Dynatrace](#1-dynatrace)
      * [2. datadog](#2-datadog)
      * [3. Coroot](#3-coroot)
      * [4. recommendations](#4-recommendations)
<!-- TOC -->

### Step input
* [candidates architecture.md](../docs/analysis/generic-rca-architecture.md)

### Step description
On this step we should make research of candidates to investigate their data structure. Main goal of a step is to understand how this topology is used for RCA reasons. The following aspects should be covered:
* Logical data structure. ow topology domain is modeled and how this :
  * Which objects exist: services, resources, endpoints, applications, infrastructure etc. Entities should be split onto domains- APM, RUM, Infrastructure, other if such division is used in candidate 
  * Wht is used as a primary key for these entities and how it is obtained
  * How dependencies are modeled, which dependency types exist. For example one service calls another, service runs in infrastructure. 
* Physical data structure. Here you should:
  * prepare DB ER model to show how logical entities are stored physically
  * give some details on DB engine used. Even if this engine is proprietary.
* Description of how this data is used as topology store for RCA reasons. It should be used directly, or RCA analysis has its own dedicated storage, populated from central storage 

### Specific scenarios
Research results should cover the following cases description to define how these cases are modeled by framework. Cases should be stored in dedicated chapter "Specific cases" and every case should have a dedicated subchapter. For every substep you should:
* Prepare logical architecture
* Prepare diagram and description that describe-how ALL elements mentioned in architecture should be modeled by discovered candidate - which entities should be used, which important entity parameters, how dependencies will be modeled.  

#### Load balancing
In this case we have client communicating with server via load balancers. There is a sequence of balancers. First go haproxy that acts as a L4 balancer that routes TCP traffic to upstreams - nginx L7 load balancers that route HTTP traffic to upstream servers. Microservice A calls microservices B and C trough this sequence of balancers. Details:
* Both load balancers are clustered (deployed on several hosts)
* L7 balancer has several servers (vhosts) configuration, so orders.myco.com is routed to microservice B and users.myco.com is router to microservice C

#### Communication trough Kafka topic
We assume the following architecture - two microservices (A and B) communicate via Kafka topic (T). At the same time:
* Kafka topic is provided by Kafka broker that has several replicas working on several hosts
* Kafka broker has a lot of topics at a time
* Microservice A acts as producer and microservice B acts as consumer
* Microservices A and B work in k8s having several pods
* There are several partitions within the topic, every microservice B pod works with dedicated partitions 

#### Communication with database
There is a PostgreSQL database cluster running on three hosts. There are one active replica and two standby replicas at a time. There are several logical DBs in this cluster. Microservice A works with database db-a, microservice B works with db-b.

#### Web and Mobile applications
There are two client applications: Web and Mobile that communicate with different backends. They belong to RUM domain. There are pages and views on these applications, so there will be some telemetry (events, traces, metrics, logs) that are important for RCA and has a dedicated storage. You should detect which logical entities are used to model such applications, how they correlate and how they are stored. 

### Rules
* You should be short and precise. Document should be compact. 
* During this step you should prepare logical and physical DB models as separate PlantUML diagrams. Entities should be described in a table format in short details. Table should contain at least the following columns:
  * entity name
  * entity description
  * primary key and key creation rules
* Supply entities with links to documentation
* Prepare a dedicated diagram that shows k8s related entities
* Try to make minimal guess, I expect trustworthy assessment
* In this step we are not interested in 

### Substeps
Perform sub-steps sequentially. The next step should be taken after previous is completed and approved by me. Every step should produce a dedicated markdown file, stored in 
[observability catalog](../docs/observability-catalog) folder. Document name should be equal to subset name.

#### 1. Dynatrace
Research only Dynatrace.
Here are additional articles I researched earlier - these are dialog-based conversation with other LLM. These articles could be imprecise. Use them as one of possible source, but prefer official documentation.
* [dynatrace.pdf](../docs/external-documents/dynatrace/dynatrace.pdf)
* [dynatrace-2.pdf](../docs/external-documents/dynatrace/dynatrace-2.pdf)
Pay extra attention to Process Group entity
SDv2 should be preferred to SDv1

#### 2. datadog
Research only DataDog
Here are additional articles I researched earlier - these are dialog-based conversation with other LLM. These articles could be imprecise. Use them as one of possible source, but prefer official documentation
* [datadog.pdf](../docs/external-documents/datadog/datadog.pdf)
* use as structural reference [dynatrace.md](../docs/observability-catalog/third-party-tools-analysis/dynatrace.md)

#### 3. Coroot
Research only Coroot

#### 4. recommendations
Summarize takeaways from researches done and propose the data structure for our PoC 

