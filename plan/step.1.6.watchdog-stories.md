### Step input
* [requirements.md](../docs/requirements.md)

### Step description
On this step we should continue working on RCA algorithms. 
Earlier we have defined two major RCA algorithms - Graph and Causal and described them in document [Graph vs causal RCA summary](../docs/external-documents/rca-graph-vs-causal-merged.md#executive-summary). During additional investigation of DataDog/Watchdog I have found that it performs temporal events correlation into Stories as described in [https://www.datadoghq.com/blog/watchdog/](https://www.datadoghq.com/blog/watchdog/)

And thus, RCA algorithm looks like:
1. **Anomaly Detection**: Watchdog continuously detects metric/log anomalies using ML baselines
2. **Event Grouping**: Related anomalies (in same service or correlated hosts) are grouped into "stories"
3. **Impact Analysis**: For each story, Watchdog examines:
    - **Service Map** (derived from traces) to identify upstream dependencies
    - **Deployment events** (who deployed what, when)
    - **Infrastructure changes** (host failures, disk full, resource exhaustion)
4. **Correlation**: Uses observability data (traces, logs, metrics) + change data (deployments, config changes) to suggest root cause

There was a survey that gave the following results (that could be imprecise, and require verification)
* [datadog-story.md](../docs/external-documents/datadog/datadog-story.md)
* [story-algorithm-appendix.md](../docs/architecture/story-algorithm-appendix.md)

### Substeps

Work in [algorithms](../docs/root-cause-analysis) folder. What we need to do is to:

1. Explore Watchdog story correlation algorithms. First priority should be given to official Watchdog documentation and related data from Internet. Second priority - to my attached documents. Store it to `watchdog stories corelation.md`
2. Propose a combined RCA algorithm that will involve Graph, Causal and Stories approach. [Graph vs causal RCA summary](../docs/external-documents/rca-graph-vs-causal-merged.md#executive-summary) should be taken as input. Create new document `rca-algorithms.md` and add summary explanation on how these three algorithms should cooperate
3. Update architecture [candidates architecture.md](../docs/analysis/generic-rca-architecture.md) to show - how new algorithm should be embedded into `RCA algorithms` component
4. Update detailed document [Graph vs causal RCA summary](../docs/external-documents/rca-graph-vs-causal-merged.md#executive-summary) to onboard changes
