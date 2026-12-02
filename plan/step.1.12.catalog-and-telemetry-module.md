### Step input
* [architecture.md](../docs/architecture/architecture.md)
* [data-model.md](../docs/observability-catalog/data-model/data-model.md)

### Step description
On this step we should refine architecture to introduce the following concepts:
* All input to our entire RCA module is done trough OpenTelemetry input interface. We accept logs, metrics, traces
* Every telemetry record contain Identity-primary key that identifies Service and Resource
* After telemetry is received-it is stored to telemetry storage and is treated as Primary telemetry. Primary here means that it is raw unprocessed- exactly one that was received from source. 
* After telemetry is captured and stored there are two flows to process it: catalog discovery and secondary telemetry processing
* Catalog Discovery:
  * reads telemetry
  * discovers Entities: Services, Resources, Processes and their relationship
  * discovers Business Transactions and their relationship to Services
  * performs API clustering to discover ServerAPIs (Endpoints) from traces and business transactions as it is described in [api-clustering.md](../docs/analysis/api-clustering.md)
  * stores all them to observability catalog described in [data-model.md](../docs/observability-catalog/data-model/data-model.md)
  * Service/Resource type is detected: microservice, database, topic etc. This information will be used later to define Key Metrics
* Secondary Telemetry is a telemetry that is derived out of Primary Telemetry during analysis and stored back to Telemetry Storage:
  * set of Key Metrics is defined for Service/Resouce type. These metrics ideology follow RED and USE metrics patterns. Metrics definitions are done preliminary, but on this step incoming metrics are marked as Key ones
  * RED metrics are produced from traces upon ServerAPIs (clustered APIs discovered earlier during Catalog Discovery). If there is no ServerAPI for service - RED metrics are produced for service itself
  * Events are produced from metrics such as deployment, pod restart etc.
  * Key metrics are classified on Static and Dynamic threshold ones.
    * Static threshold means that metric has static known boundaries (for example 0-100%) and threshold is known initially
    * Dynamic means there is no expected value, even more-value is seasonal (such as rate and duration) / So anomaly could be detected only from comparison to metric-specific expected value. 
  * Baseline Learning is performed for every Key Metric in background. If new Entity arrives-such Entity key metrics should automatically start baseline learning
* Both Primary and Secondary metrics are used to detect anomalies, anomaly is stored as an event:
  * Upon static threshold configured 
  * Compare to learnt baseline

### Key challenges
* API segmentation algorithm
* Key Metrics definition - define per-entity type what should be RED and USe metrics
* RED metrics detection from Services (including Business-transaction ones)
* Automatic baseline learning setup