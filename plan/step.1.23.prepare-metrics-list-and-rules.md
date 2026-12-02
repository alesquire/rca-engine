### Step input
* [cross-metric-correlation-problem.md](../docs/root-cause-analysis/cross-metric-correlation-problem.md)
* [rca-design.md](../docs/root-cause-analysis/rca-design.md)

### Step Description
We need to design a list of metrics that should be captured for our Services and Operations-RED and USE assumed for microservice entity type.
But this list shouldn't be an obvious boilerplate list of %cpu usage. We should gather world experience on these metrics collection and treatment.

RED metrics list looks obvious:
* rate
* error %
* duration (latency in 50,90,95 percentiles)

USE metrics look more questionable. I assume the  following metrics to be captured:
* CPU. Question-how to level it by anomaly_score. By % raise or by % of headroom
* RAM. the same question
* Availability. Here I assume % of available nodes (pods) from expected ones
* Errors internal. % of log errors, number of restarts may be something else

Important specific question is - how to deal with RED metrics when microservice is down. How should we treat it in our RCA algorithm.

What I expect:
* analyze world experience regarding the question. Dynatrace. DataDog, grafanaLabs, other opensource engines and algorithms
* prepare document [metrics-list.md](../docs/root-cause-analysis/metrics-list.md) and fill the table with the following columns:
  * metric
  * what to capture
  * anomaly detection. should describe how to calculate anomaly_score
* Propose solution on how to deal with empty values
