### Step Input


### Step description
Anomaly processor should perform two operations:
1. Create anomalies
2. Enrich detected anomalies

```plantuml
@startuml

actor user
database "key-metric-registry" as KMR
queue "anomaly-kafka" as AK
component "anomaly-processor" as AP
component "anomaly-analyzer" as AA
component "story-builder" as SB
component TelemetryStorage


user -r-> AP : synchronizeMetrics
AP--> KMR : read metrics definitions
AP-u-> AA: create anomalies
AP-u-> AK : subscribe on anomalies

AK--> AP: send anomaly
AA --> AK : send event

AP-r-> SB : send AnomalyEvent

AP--> TelemetryStorage : write metric score

@enduml
```
#### Create Anomalies (second priority)
Metric definitions are stored in Key Metric Registry. Metric Definitions are stored in PostgreSQL table. Every row is a metric definition. 
Table has the following structure:

| Column          | Type   | Description                                                                                       |
|-----------------|--------|---------------------------------------------------------------------------------------------------|
| metricID        | string | Primary key. Unique identifies metric itself                                                      |
| metricName      | string |                                                                                                   |
| metricAttributes | string | list of comma separated attributes that should be used to store metric to TelemetryStorage                    |
| type            | string | One of (rate, duratoin, errors, uTelemetryStorage, saturation)                                                |
| query           | string | Exact PQL query to be used to both create anomaly configuration and to read metric values         |
| anomalyID       | string | ID of anomaly in Anomaly Analyzer. Is created after anomaly configuration is succeddfully created |                  

Anomaly Processor should take metric definitions from this table, create anomalies in Anomaly Analyzer , and store in table anomalyID.

#### Enrich Anomalies (first priority)
Anomaly Processor listens for anomaly notifications sent by Anomaly analyzer and performs the following:
* Consumes mesTelemetryStorage with anomaly from Kafka topic (anomaly creation, normalization). This mesTelemetryStorage contains:
  * anomalyID
  * current metric value
  * upper and lower interval bounds
  * predicted value
  * score
* reads 10 minutes ot metric values from TelemetryStorage
* calculates anomalyScore
* stores anomalyScore metric to TelemetryStorage with the following parameters:

| Parameter        | Value descriptin                      |
|------------------|---------------------------------------|
| \_\_name\_\_     | {Metric name}_anomaly                 |
| value            | calculated anomaly score              |
| metricAttributes | all attributes from metric definition |
| lifecycle             | one of : ANOMALY_RAISED, ANOMALY_NORMALIZED               |

* sends anomalyEvent to StoryBuilder with the following contract:
```yaml
AnomalyEvent:
  id: string # unique event id
  lifecycle: enum # ANOMALY_RAISED | ANOMALY_NORMALIZED
  timestamp: timestamp # when anomaly was detected (RAISED) or cleared (NORMALIZED)
  entity:
    entity_id: string # Service, Resource, or BT identifier
    entity_type: enum # SERVICE | RESOURCE
  metric:
    metric_name: enum # request_rate | error_rate | p95_latency | utilization | saturation | log_error_count | availability
    current_value: float # observed value at detection
    predicted_value: float # baseline value from anomaly-processor
    predicted_lower: float # lower bound of predicted interval
    predicted_upper: float # upper bound of predicted interval
  bt_id: string # optional, present if metric is BT-scoped
  operation_id: string # optional, specific operation within BT (e.g. "payment-charge")
```