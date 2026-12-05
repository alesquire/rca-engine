### Step input
* [requirements.md](../docs/requirements.md)
* [data-model.md](../docs/observability-catalog/data-model/data-model.md) - manually provided recommenced data structure
* [business transactions.md](../docs/analysis/business-transactions.md) - business transactions description
* [third-party-tools-analysis](../docs/observability-catalog/third-party-tools-analysis) - folder with previous research on topology stores 
* [api clustering.md](../docs/analysis/api-clustering.md)
* [real-user-monitoring.md](../docs/analysis/real-user-monitoring.md)

### Step description
On this step we should elaborate logical entity model that will fit the requirements. There are two major drivers in model preparation:
* It should be optimal for the RCA algorithms. So it shouldn't be over-complicated to have optimal query performance
* It should cover all structural requirements, especially:
  * Business Transactions 
  * DataBase and Message Broker internal structure
  * API clustering
  * RUM domain (web and mobile application)
There is a scratch-level provided data structure in [data-model.md](../docs/observability-catalog/data-model/data-model.md). This is recommended structure that should be taken as basis and extended.
Dynatrace, DataDog and Coroot data models should be taken as a references with moderate importance. 

Most relationship data will be obtained from traces (especially business transactions that will be 99% trace-originated), to data model should be optimal for trace data storage, but not limited to this.

Open questions to solve:
* Is it worth to have distinct entities for Service, Database and Queue (like DataDog does), or it is a subtypes of Service?

### Substeps 

#### Substep 1
* Provide conceptual high level model
* Elaborate correct keys (identity) for every entity
* Elaborate correct Enums (types) of every entity such as database, microservice etc.

#### Substep 2
* Model specific scenarios such as (all levels - Service, Process, Resource should be covered):
  * Microservice communication with DB
  * Microservices communicate trough load balancer
  * Microservices communicate trough Kafka Topics
  * Microservice that contain multiple containers in one pod. Two business containers that perform regular operations and one sidecar that perform supplementary operation
  * Mobile Application communicate with k8s backend trough balancer
Result should be placed to dedicated file [data-model-specific-scenarios.md](../docs/observability-catalog/data-model/data-model-specific-scenarios.md)

#### Substep 3
* Prepare the data model contract. The current RCA schema is documented in [Entity contracts](../docs/contracts/entity-contracts.md).

#### Substep 4
* Model OpenTelemetry AstroShop architecture https://opentelemetry.io/docs/demo/architecture/
* Let's assume we have three different Business Transactions in our AstroShop. These BTs will share several services (Frontend, Frontend Proxy), some services will be specific for BT:
    * Observe catalog
    * Add item to shopping cart
    * Purchase
Result should be placed to dedicated file `astro-shop-data-model.md`

### Rules
* All diagrams should be PlantUML Class Diagrams
* Every entity (class, package) should have a description in a table
* All relationships should have cardinality specified

### Out of scope
Physical data model and proper DB choice. It will be done later