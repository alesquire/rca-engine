### Step Input


### Step description
The following functionality should be implemented as one Python module:
* Take metric definitions from key-metric-registry
* Download metrics from telemetry storage. Every metric to separate file
* Calculate probes for every metric. Every probe to separate file.
* Analyze every probe and detect anomalies. If anomaly is detected-create a dedicated AnomalyEvent file for each anomaly
Metrics downloading and anomaly probing should check if files are already downloaded and do nothing if file exists. If metric or probe should be re-downloaded- delete file first. 

#### Folder structure
Folders should be created if doesn't exist on first run. 

```
{PROJECT_ROOT}/
data/
	config.yaml
	key_metric_registry/
		metrics.csv
	timeseries/
		{service_name}.{resource_name}.{metric_type}.csv
	probes/
		{service_name}.{resource_name}.{metric_type}.csv
	anomaly_events/
		{service_name}.{resource_name}.{metric_type}.{timestamp}.yaml
```

* `config.yaml` - configuration file, should be placed manually, see description below
* `key_metric_registry/metrics.csv` - file with metric definitions, should be placed manually, see description below
* CSV and YAML files follows naming convention according to columns in `metrics.csv` file. But `:` symbol in strvice names should be replaced with `_`

#### Configuration (config.yaml)
Defines parameters of offline metrics processor

```yaml
sample_interval:                # defines interval of metrics that should be dumped from storage
    start_time: <timestamp> # start time in unix format 
    end_time: <timestamp> # end time in unix format
first_incident_time: <timestamp> # time of first incident in unix format. time before this timestamp is considered training interval, anomalies before this time are not detected
```
#### timeseries file
contains two columns:
* `timestamp` - unix timestamp
* value - metric value. Dot should be used in number values like `0.554`

#### probe file
contains the following columns:
* `timestamp` - unix timestamp
* `source`
* `upper`
* `lower`
* `prediction`
* `score`

#### Anomaly detection
For every metric - iterate between points starting from `first_incident_time` and emulate anomaly detection algorithm. Let's assume that Anomaly is risen when two points are outside interval and is closed after 6 points within interval. 
The follwoing YAML should be created:
```yaml
anomalyEvent:
  lifecycle: enum # OPEN|CLOSE
  timestamp: timestamp # unix timestamp when anomaly was detected or cleared
  entity:
    service_name: string 
    resource_name: string 
    metric_type: string 
  metric:
    value: float  # current metric value
    prediction: float 
    anomaly_score: float
    upper: float # upper bound of predicted interval
    lower: float # lower bound of predicted interval
  bt_id: string # optional, present if metric belong to business transaction
```
