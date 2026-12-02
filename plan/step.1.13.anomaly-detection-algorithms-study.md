<!-- TOC -->
    * [Step input](#step-input)
    * [Step Goal](#step-goal)
      * [Input timeseries characteristics](#input-timeseries-characteristics)
    * [Substeps](#substeps)
      * [List modern Anomaly Detection Algorithms](#list-modern-anomaly-detection-algorithms)
      * [Anomaly Detection Algorithms study](#anomaly-detection-algorithms-study)
      * [Choose target approach](#choose-target-approach-)
      * [Prepare sample timeseries](#prepare-sample-timeseries)
      * [Implement anomaly detection module](#implement-anomaly-detection-module)
      * [Fixes and TODOs](#fixes-and-todos)
      * [Define and describe code level API](#define-and-describe-code-level-api)
      * [Add Prophet model](#add-prophet-model)
      * [~~Add TBATS model~~ (disqualified)](#add-tbats-model-disqualified)
      * [Implement anomaly detection pipeline](#implement-anomaly-detection-pipeline)
<!-- TOC -->

### Step input
* [algorithms-survey-details.md](../docs/analysis/algorithms-survey-details.md) - read only chapters regarding Anomaly Detection
* [WatchDog automatic RCA Architecture.pdf](../docs/external-documents/WatchDog%20automatic%20RCA%20Architecture.pdf) - read paragraphs 2 and 3

### Step Goal
Need to prepare statistics based anomaly detection approach.
We should prepare algorithm that will work in two phases:
1. Training. Take timeseries as an input to learn baseline. As a result there will be a set of parameters prepared
2. Evaluation. Take one measurement (time,value) and compute deviation in % from predicted value in this time. Or it should return NAN if no qualified answer can be given (insufficient input data).

#### Input timeseries characteristics
As an input we obtain time series of one metric. This time series could be:
* Measurement nature is RED and USE metrics
* Measurements in series are time-sorted, i.e. time in series constantly increases
* Value relative (measured in %), or absolute. Timeseries will be supplied with this information explicitly
* With different step. Typical steps are 1 second, 10 seconds, 1 minute
* Sparse. Some steps (measurements) could be absent. Even 95% of steps could be absent-it will be a totally irregular timeseries 
* It can be smooth (where metric value varies weekly), and can have peaks and dips. 
* With different seasonality flavor:
  * Strong, moderate, no seasonality
  * There could be weekly (five workdays, two weekend days), daily, hourly seasonality. Usually multiple seasonality at a time
* Timeseries duration can vary from 14 days (maximum) to a single point in time. 
* Timeseries could contain outliers, but in general - data is not noisy, outlier amount is <1% of data

Results should be sent to a file [anomaly-detection.md](../docs/analysis/anomaly-detection/anomaly-detection.md)

### Substeps

#### List modern Anomaly Detection Algorithms
Prepare a list of four most widely spread Anomaly Detection algorithms that support seasonality. This list should contain Holt-Winters, SARIMA at least. 
List should be provided as a table with columns:
* Name
* Link to external source
* Short (thesis) algorithm description
* Complexity. Relative computational resources required for learning
* Main features support, such as multi-seasonality etc.

#### Anomaly Detection Algorithms study
A detailed description of each algorithm. You should give math of each algorithm, but explain it with example for a school level. 
Both baseline learning and evaluation algorithms should be explained. Refer to [WatchDog automatic RCA Architecture.pdf](../docs/external-documents/WatchDog%20automatic%20RCA%20Architecture.pdf) for explanation. Prepare pictures and schemes where needed. 

#### Choose target approach 
we should prepare an E2E algorithm that will:
* analyze data and detect seasonality
* choose proper anomaly detection algorithm for baseline learning regarding our input data set. Possible outcome that there is no seasonality and we could use simpler approach. 
* perform baseline learning or define that there is no baseline and learning is impractical
* store learnt parameters as a characteristic of timeseries
* take input data point {time,value} , calculate predicted value in the same time and compute deviation from input value

#### Prepare sample timeseries
Prepare at least ten different timeseries that will comply with [Input timeseries characteristics](#input-timeseries-characteristics).
Every series should be generated as CSV file with name that explain it's characteristic and contain time and value. first line of CSV file should contain value type - absolute or relative.

#### Implement anomaly detection module
Module should be implemented on Python and follow design we defined before. It should use OpenSource libraries as much as possible. 
It should be a CLI utility with the following methods:
* `train`. It will take time series CSV and target algorithm. return YAML that will contain learnt parameters and required metadata for further evaluation
* `train-all` It takes only ime series CSV, and produces model YAML for all supported algorithms
* `train-auto`. it will analyze input data and choose the best algorithm. input and output is the same as for `train` method
* `compare`. It should take time series CSV, list of baseline YAMLs {1..n} and return CSV with values: time, source value (from input CSV) and predicted value in this time for every model. column name should be equal to model name.
* `predict`. method is similar to previous one, but should continue time series with the next predicted values. It should take extra parameter on input-number of seconds of prediction
* `evaluate`. method should take YAML with baseline parameters, time and value of measurement, and should return object that will contain predicted value and deviation
* `train-all-and-compare` combines `train-all` and `compare` - takes timeseries, trains all models and produces result with all models
* `train-all-and-predict` the same, but does prediction on given number of seconds 

The module design is described in [Module Architecture and Contracts](../docs/analysis/anomaly-detection/anomaly-detection.md#module-architecture-and-contracts).

#### Fixes and TODOs
* (bug) Holt-winters works incorrectly `comparison.csv` - all values are 100,581341
* (feature) When YAMLs are auto-generated as part of methods like `train-all-and-compare` - these YAMLs should be stored to the same folder where output is performed. Name should be {time series name}-{algorithm name}.yaml
* (feature) Add time spent on training to YAML

#### Define and describe code level API
* Need to define API that could be used when training and evaluation is invoked from other Python code (instead of CSVs and YAMLs)
* Need to describe CSV and YAML as a contract, including naming convention

#### Add Prophet model
* describe in [anomaly-detection.md](../docs/analysis/anomaly-detection/anomaly-detection.md#algorithm-applicability-by-series-length)
* verify in tests

#### ~~Add TBATS model~~ (disqualified)
TBATS disqualified due to unacceptable training time (~12 min on 20k points at 1-min step). The `tbats` package also has a compatibility issue with scikit-learn >= 1.8. Prophet covers multi-seasonal + heteroscedastic cases instead. See [anomaly-detection.md § 5. TBATS](../docs/analysis/anomaly-detection/anomaly-detection.md#5-tbats).

#### Implement anomaly detection pipeline
A facade API that will be used for both training and evaluation


```plantuml

@startuml
title Anomaly detection

database "Model Store" as MS
component evaluation
component "Baseline Learning" as BL
component "baseline-processor" as BP
artifact model
artifact timeseries
artifact time

timeseries --> BP : train
time --> BP : evaluate
BP --> BL : learn-auto
BP --> MS: store model 
BP --> evaluation: evaluate
evaluation --> MS : get model
MS --> model

@enduml
```

Time series name is CSV file name. Baseline YAML should have the same name, so we'll use timeseries name as primary key. 

`api` provides the following methods:
* `train` takes timeseries CSV as input and calls `learn-auto` to compute baseline YAML and stores this YAML in `model store`, that is a folder on disk with timeseries name.
* `predict_value` takes timeseries name and time, looks in Model Store to get model and uses it to calculate predicted value.


