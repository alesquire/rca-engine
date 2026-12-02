### Step input
* [architecture.md](../docs/architecture/architecture.md)
* Input source - Demo Application. https://opentelemetry.io/docs/demo/architecture/. In our documents we will call it DemoApp.
* [data-model.md](../docs/observability-catalog/data-model/data-model.md)
* [entity-contracts.md](../docs/contracts/entity-contracts.md)

### Overview
In our architecture we have Catalog module that stores topology of our application. We have decided to take OpenTelemetry AstroShop as input source. We will model it in our Catalog, we will emulate its events in telemetry, and we will analyze incidents in RCA module. On this substep we need to model DemoApp in terms of our data model. Let's follow the rules during this step:
* We will model DemoApp data model as YAML files. Every level should have its own dedicated YAML file:
  * service.yaml
  * process.yaml
  * resource.yaml
  * bt.yaml
  * rum.yaml
* YAML files should be placed to folder `obsolete/application/topology` (historical path)
* In YAML files every object should be a dedicated YAML structure, separated from another YAML structures by ---
* During data model preparation we should require to improve data model design. Especially with primary keys. In such case- data-model.md should be updated.

### Substeps

#### Substep 1. Prepare DemoApp detailed topology design
DemoApp architecture doesn't contain details about Process and Resource layer. Only a Service layer is provided. Need to create a table. THis table should describe topology. Rows should be services, columns should be designed with aim to model all the rest - clusters, resources, processes etc. We should specify- where all services work. Let's assume:
* all kafka clusters contains 3 broker nodes
* postgreSQL is in master-standby configuration
* ValKey has 3 nodes
* all microservices work in k8s
* DBs and Kafka work on VM

Table should be placed to `demoapp.md` document in chapter `Topology`. to We should complete the table before proceeding with the next substep. 

#### Substep 2. Define Business Transactions and requires ServerAPIs
Prepare five business transactions that are relevant to DemoApp business domain. For every transaction prepare:
* a list of services that participates in this transaction
* a list of ServerAPIs that are invoked on every service
Store this data in tabular form in `demoapp.md` document in `Business transactions` chapter.

#### Substep 3. Prepare service layer
Create YAML file and all objects in this file. Only entities that belong to Service layer should be prepared. Take care about correct primary keys. If there are questions about keys-ask these questions.  

#### Substep 4. Prepare process layer

#### Substep 5. Prepare Resources layer

#### Substep 6. Prepare RUM layer

#### Substep 7. Prepare business transactions layer