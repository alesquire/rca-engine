### Step input
* [rca-case-study-bt.ipynb](../obsolete/rca-case-study-bt.ipynb)
* [Private capture](../data/sample-data/README.md#pre-existing-datasets) at `sample-data/test_app/hash_id/c2s`.
* [rca-design.md](../docs/root-cause-analysis/rca-design.md)
* [rca-case-study.md](../obsolete/rca-case-study.md)

### Step Description
I have captured metrics from real test_app application and have performed our RCA algorithm and the result is incorrect.

Real situation is the following:
* Request rate on BT `view-subset` have increased. We see it on service `service.test_app-ui` on all operations that belong to this service and participate in this BT
* As a result-rate is increased proportionally on all operaions that are triggered by this BT
* This rate influences rate on Operation `operation.Jaeger API.server.http POST` that is a downstream telemetry provider. It is shown by metric 'metric.519da52e-ccb8-5363-b820-d4bf4359fd0d.rate'. This telemetry provider has throttling enabled and throttling threshold is below our request rate, so it starts to return errors. Thus-error rate on this operation starts to increase. Metric 'metric.519da52e-ccb8-5363-b820-d4bf4359fd0d.error'.
* This error is propagated upstream back to UI.
* There are some CPU fluctuations that are really neglectable and doesn't influence real error rate 

So we see that rate increase is a trigger, not the problem. Real problem is 'service.Jaeger API' service and it's operation `operation.Jaeger API.server.http POST`. But our RCA returns the following verdict
'1. model-test                      π_perim=0.084   π(Service)=0.047   metric=cpu (direct on Service)'
that is definitely incorrect. 

We should use this dataset to fine-tune algorithm to provide correct result:
* Don't consider rate increase as root cause. It could be trigger only
* Step UI visualization also suffers from this. Almost all BT is red, while most of the operations have no increase in error rate or throughput degradation. 
* We should refine cross-metric correlation in `A.1 Similarity function` as new metric types were introduced in [kmr.py](../code/notebooks/dto/kmr.py)
* Metrics and anomaly events arrive merged within a minute, so we are unable to detect real sequence of those events within a minute. They arrive simultaneously. 
* Check algorithm correctness and tune it to provide the correct answer that was described above.
  * Solve issue with CPU considered the root cause for test_app dataset. Meanwhile - for [sample-data-bt](../data/sample-data/sample-data-bt) CPU is ste root cause.

### Step outcomes

The test_app verdict was wrong (`model-test cpu`) because 21/28 anomalies were request-`rate` (a trigger) and a weak, traffic-confounded CPU won the ×`λ_perim` containment boost. Fixed with three composed, data-driven mechanisms (no dataset branching): (1) **rate down-weight** — `anomaly_score` scales `rate`/`workload` anomalies by `RATE_TRIGGER_KAPPA=0.15` and containment `correlation` excludes workload; (2) **lag-gated `λ_perim`** — the ×3 boost applies only when a Service's USE *leads* its Operation's latency/error at a positive lag (confounded same-time CPU↔error peaks at lag 0 → no boost); (3) **structural downstream constraint** — `Verdict` overrides the top-π perimeter with the most-downstream failing perimeter (error/latency propagate callee→caller). Verified end-to-end: test_app → root cause **`Jaeger API` / `Jaeger API.server.http POST` (error)**; regression `sample-data-bt` → still **`cartservice` / `cpu`**. A.1 similarity gained an `availability` family (availability+restarts) with calibrated `_M`, folding `logs_error` into `error`; within-minute simultaneity is handled by anchoring `Critical Failure`/`direct_metric` to the root cause's non-trigger symptom instead of `min(timestamp)`; BT visualisation no longer reddens the whole transaction (rate trigger excluded from failure colouring).

**Files affected:** [code/notebooks/rca-case-study-bt.ipynb](../obsolete/rca-case-study-bt.ipynb) (cell 0 tuning knobs; cell 14 A.1 families/`_M`; cell 25 rate/lag/containment edge weights; cell 31 structural downstream resolver), [code/notebooks/dto/verdict.py](../code/notebooks/dto/verdict.py) (`root_cause_override`, rate-aware `direct_metric`, within-minute `critical_failure`), [code/notebooks/utils/bt_visualization.py](../code/notebooks/utils/bt_visualization.py) (rate-trigger excluded from colouring), [root-cause-analysis/rca-design.md](../docs/root-cause-analysis/rca-design.md) (similarity families, edge-weight refinements, structural downstream constraint, within-minute handling, anomaly-score formula).

### Substeps

#### Substep 1. Solve the problem
Proof the solution on all datasets 
* [sample-data-bt](../data/sample-data/sample-data-bt)
* `sample-data/test_app/hash_id/c2s`
* `sample-data/test_app/hash_id/c1s`
* `sample-data/test_app/hash_id/c2`

#### Substep 2. Update design
Update [rca-design.md](../docs/root-cause-analysis/rca-design.md) to contain proper explanation how metric correlation and priority management should look like. This explanation should be supplied with diagram and samples (case-study). 
