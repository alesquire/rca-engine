<!-- TOC -->
    * [Step input](#step-input)
    * [Step Description](#step-description)
    * [Problems to solve](#problems-to-solve)
      * [1. Down-service operations break the correlation path](#1-down-service-operations-break-the-correlation-path)
      * [2. Rate is not an RC and it is a noisy trigger](#2-rate-is-not-an-rc-and-it-is-a-noisy-trigger)
      * [3. Complex causal relationships](#3-complex-causal-relationships)
      * [4. Error-emitting caller outranks the down dependency](#4-error-emitting-caller-outranks-the-down-dependency)
      * [5. Database and Topic don't have operations](#5-database-and-topic-dont-have-operations)
    * [Substeps](#substeps)
      * [Substep 1. Design](#substep-1-design)
      * [Substep 2. Dataset preparation](#substep-2-dataset-preparation)
      * [Substep 3. Implementation](#substep-3-implementation)
<!-- TOC -->

### Step input
* [cross-metric-correlation-problem.md](../docs/root-cause-analysis/cross-metric-correlation-problem.md)
* [problems-and-solutions.md](../obsolete/problems-and-solutions.md)
* [rca-case-study-basic.md](../docs/root-cause-analysis/rca-case-study-basic.md)

### Step Description
We have discovered that our RCA algorithm fails to detect RC in some specific cases due to unu-uniform metric behavior correlation.

First, not all the metrics could be RC. Moreover - we should split metrics onto several groups rather than talking about RC only by introducing an `rc_role`:

| rc_role  | metric_type                                                 | Meaning in an incident                                                                                                                                                                                          | Can me a Root Cause?                       |
|----------|-------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------|
| trigger  | `rate`                                                      | An external load change. It can ifluence other metric, but it is to the problem itself. System should process the rate. If it can't- we should find why and where is the problem. Rate is not a problem itself. | **No** — context/impact only               |
| resource | `cpu`, `mem`, `availability`, `restarts`, `internal_errors` | The machine running out of headroom. Can cause symptoms — but only on **its own** service. Also it can influence other RED metrics on operations of this service and this influence pattern is known            | Yes, if it *precedes* the symptom          |
| symptom  | `error`, `latency`                                          | The only metrics that affect user experience. Appliction is either slow, or failing. Thet's the only symptom user can observe. Propagates **callee → caller** across the call graph.                            | Yes — at the **origin** of the propagation |

When doing an RCA, we should treat metrics in terms of these three categories and return them in the Verdict.

During our investigation, we should use [regression-test.py](../code/rca/engine/execution/regression-test.py) with the following samples:
* [basic-errors](../data/sample-data/basic-errors)
* [basic-latency](../data/sample-data/basic-latency)
* [basic-outage](../data/sample-data/basic-outage)
* [database-dbB-down](../data/sample-data/database-dbB-down)
* [database-insert-errors](../data/sample-data/database-insert-errors)
* [database-overload](../data/sample-data/database-overload)
* `sample-data/test_app/arango_is_down_new`
* `sample-data/test_app/jaeger-api_overload_2_new`
* `sample-data/test_app/pg_overload_new`

Note that dataset `sample-data/test_app/userdata_is_down_new` is considered incorrect and should be skipped.

### Problems to solve
Here go other found algorithmic problems to be solved

#### 1. Down-service operations break the correlation path
See [problems-and-solutions.md](../obsolete/problems-and-solutions.md#p1-down-service-operations-break-the-correlation-path)

If service is not available, the only metric we observe is `availability`. Other metrics are silent. All Operation RED metrics are silent. We can't evaluate an error propagation chain. 

#### 2. Rate is not an RC and it is a noisy trigger
When the rate increases, we can detect it as an anomaly. Moreover, this increase will definitely be on all `rate` metrics of almost **all** Operations. While rate is not a symptom - it is a trigger. It should be treated separately.
This problem is also referred in:
* [step.1.28.heuristics-algorithm-removal.md](step.1.28.heuristics-algorithm-removal.md#substep-1-workload-confounder-adjustment-removes-rate_trigger_kappa)
* [cross-metric-correlation-problem.md](../docs/root-cause-analysis/cross-metric-correlation-problem.md#4-incident-a-the-test_app-throttling-cascade)

#### 3. Complex causal relationships
We should state how metrics could influence one another and consider it in our algorithm. This relationship is partially considered during story construction, but it is ignored in a PPR part. For example:
* `cpu` almost doesn't influence `error`
* `cpu` influences latency, but only when consumption is high
* `rate` can influence `cpu`, `latency`, `mem`. Influence on `error` is not clear. Reverse influence (some other metric) on `rate` is possible but rare
* `rate` is usually propagated downstream 
* `error` could influence `latency` in both directions (increase, decrease) as error is usally returned by another code branch
* `latency` seldom influences `error`. only when latency is too big and it leads to timeout errors
* `mem` doesn't influence almost nothing untill crossing a threshold. When `mem` consumption is critical-it could affect both `latency` and `error`
* `availability` is a trigger, when availability =0, no other metrics will be available. when availability is below 0 and 1 (say 0.5), it could influence almost all metrics it nerms of their increase, but `error` is unually unaffected
We should continue this causality matrix and should introduce these rules as a first class citizen to our algorithms. We should be able to add more rules during solution evolution. 
This concept is also referred in [step.1.28.heuristics-algorithm-removal.md](step.1.28.heuristics-algorithm-removal.md#substep-2-causal-edge-orientation-collapses-lambda_perim--use_lead_--structural-override)

#### 4. Error-emitting caller outranks the down dependency
See [problems-and-solutions.md](../obsolete/problems-and-solutions.md#p2-error-emitting-caller-outranks-the-down-dependency)

#### 5. Database and Topic don't have operations
Only `microservice` archetypes have operations. `database` and `topic` archetypes don't have operations. Thus, they don't have RED metrics either. But they have USE metrics and Operation can directly call DB service. In this case DB USE metric can influence Operatoin RED metric directly trough the service perimeter (that is restricted for microservices).  

### Substeps

#### Substep 1. Design
Refer to document [algorithm-short.md](../docs/root-cause-analysis/algorithm-short.md). We should take it's section **Processing Stories with a Graph Algorithm** and prepare a new document `causal-algorighm-extensions.md` where provide the same chapter but with added new design statements. These design statements should be supplied with diagrams where needed. Design should cover all scenarios mentioned in [Problems to solve](#problems-to-solve) section. If it is likely to implement new design sequentially-whaprepare a table with the plan-steps to implement, expected result and testing approach.  

#### Substep 2. Dataset preparation
We should define a set of additional datasets that will make an emphasis on mentioned problems and prepare these datasets. Note that we'll continue to use test_app datasets as well. We should run these new datasets on current RCA engine to find that the problem exists

#### Substep 3. Implementation
Implementation should be done to both:
* [rca-notebook.ipynb](../code/rca/notebooks/rca-notebook.ipynb) - here we should provide an explanation to every design statement we make and visualize exact decision made
* [rca_orchestrator.py](../code/rca/engine/orchestrator/rca_orchestrator.py) - algorithms implementation should be here. Extract specific code to different class if needed to keep more consistent code.

