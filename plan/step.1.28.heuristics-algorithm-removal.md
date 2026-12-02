<!-- TOC -->
    * [Step input](#step-input)
    * [Step Description](#step-description)
      * [Why the coefficients are a symptom, not the disease](#why-the-coefficients-are-a-symptom-not-the-disease)
      * [Each knob → its principled replacement](#each-knob--its-principled-replacement)
      * [Strategic alignment](#strategic-alignment)
      * [Subject-matter related anomaly detection](#subject-matter-related-anomaly-detection)
    * [Substeps](#substeps)
      * [Substep 1. Workload confounder adjustment (removes `RATE_TRIGGER_KAPPA`)](#substep-1-workload-confounder-adjustment-removes-rate_trigger_kappa)
      * [Substep 2. Causal edge orientation (collapses `LAMBDA_PERIM` + `USE_LEAD_*` + structural override)](#substep-2-causal-edge-orientation-collapses-lambda_perim--use_lead_--structural-override)
      * [Substep 3. Nonparametric robust scoring (removes the severity knee + floors)](#substep-3-nonparametric-robust-scoring-removes-the-severity-knee--floors)
      * [Substep 4. Auto-calibrate the survivors](#substep-4-auto-calibrate-the-survivors)
      * [Substep 5. Cross-dataset generalization gate + design update](#substep-5-cross-dataset-generalization-gate--design-update)
    * [Open decisions (resolve before starting)](#open-decisions-resolve-before-starting)
<!-- TOC -->

### Step input
* [rca-design.md](../docs/root-cause-analysis/rca-design.md) — current Graph RCA, the `Edge-weight computation` chapter, the `Model parameters` table and `Maturity & improvement axes`
* [rca-case-study-bt.ipynb](../obsolete/rca-case-study-bt.ipynb) — prototype implementation carrying the heuristic coefficients
* [step.1.21.rca-sharpening-on-real-dataset.md](step.1.21.rca-sharpening-on-real-dataset.md) — introduced the coefficients while fixing the test_app verdict
* [rcaeval.md](../docs/analysis/rcaeval/rcaeval.md) — chosen Graph & Causal provider (wrap, do not reimplement)
* [cross-metric-correlation-problem.md](../docs/root-cause-analysis/cross-metric-correlation-problem.md)

### Step Description

The test_app fix ([step 1.21](step.1.21.rca-sharpening-on-real-dataset.md)) made the verdict correct, but it did so with a stack of hand-tuned coefficients (`RATE_TRIGGER_KAPPA`, `LAMBDA_PERIM`, `USE_LEAD_MAX_LAG`, `USE_LEAD_MIN_SAMPLES`, `USE_LEAD_MIN_CORR`, the `1−exp(−ratio/3)` knee, `ANOM_FLOOR`, `N_MIN`, `RHO`, `_USE_SIGNIFICANCE`, the Story-similarity `W_*`/`TAU`/`THETA`, the `_M` matrix). These were calibrated on only two datasets (`sample-data-bt`, `test_app/hash_id/c2s`) and are expected to break on the next dataset.

**Goal of this step: remove the brittleness — not by re-tuning, but by replacing the heuristic core with parameter-free / causal methods that the RCA literature already uses, and by building a benchmark harness so no change is ever again validated anecdotally.**

#### Why the coefficients are a symptom, not the disease

`max|Pearson|` + multiplicative priors is a heuristic where state-of-the-art RCA uses nonparametric statistics or causal inference. Each knob is a hand-encoded proxy for something a principled method derives from data structure. The RCAEval benchmark's central finding is the warning that frames this whole step: **no RCA method is universally robust, and synthetic-data performance does not transfer to real systems** ([RCAEval, arXiv 2412.17015](https://arxiv.org/abs/2412.17015)).

#### Each knob → its principled replacement

| Knob(s) | What it hand-encodes | Principled replacement | Proof |
|---|---|---|---|
| `RATE_TRIGGER_KAPPA` | "rate is an exogenous confounder" | Workload **confounder adjustment** — residualize RED on request-rate before scoring; rate becomes an exogenous regressor, not a flat ×0.15 | regression adjustment for confounding ([overview](https://pmc.ncbi.nlm.nih.gov/articles/PMC5384727/)) |
| `LAMBDA_PERIM`, `USE_LEAD_MAX_LAG`, `USE_LEAD_MIN_SAMPLES`, `USE_LEAD_MIN_CORR`, `_lag_corr`, structural-downstream override | "USE→RED intra-service only; symptoms propagate callee→caller; USE leads RED with a lag" | **Causal edge orientation** — encode as background knowledge in a Causal Bayesian Network (CIRCA) or discover with lagged causal discovery (**PCMCI+**, handles contemporaneous + lagged + nonlinear, outperforms Granger/Pearson at scale) | [CIRCA KDD'22](https://arxiv.org/abs/2206.05871), [PCMCI+ Runge 2020](https://arxiv.org/abs/2003.03685) |
| `1−exp(−ratio/3)` knee, `ANOM_FLOOR`, `_USE_SIGNIFICANCE`, `Z_THRESH` | "how big counts as anomalous" | **Nonparametric robust scoring** — BARO `RobustScorer` (scale-equivariant, rotation-invariant, threshold-free, robust to failure-time misspecification) | [BARO FSE'24](https://arxiv.org/abs/2405.09330) |
| `THETA`, `TAU`, `W_TIME/W_TOPO/W_BT/W_METRIC`, `N_MIN`, `_M` | Story-clustering + min-samples + semantic priors | Auto-calibrate from the baseline window / labelled incident history (the irreducible few — keep, but data-derived not hand-set) | RCAEval robustness analysis ([2412.17015](https://arxiv.org/abs/2412.17015)) |

#### Strategic alignment

[rca-design.md](../docs/root-cause-analysis/rca-design.md) already commits to **wrapping RCAEval, not reimplementing**. The bespoke notebook math is prototype scaffolding; the production path is RCAEval-wrapped causal methods (**CIRCA** Avg@5 0.46, **RCD** 0.54, **BARO**) running *under* our Story + BT scoping layer — the scoping is the real differentiator, since every RCAEval method assumes scope is given. This step should converge the prototype onto that architecture.

#### Subject-matter related anomaly detection
It is a good idea to calculate anomalies taking into account nature of every parameter.
For example for CPU - to calculate CPU saturation and measure CPU errors in terms of saturation. So there could be the following
opposite scenarios:
- CPU utilization increased from 1% to 3%. Significant relative increase, but absolutely neglectable in real life
- CPU utilization has risen from 60% to 99%. Increase <50%, but absolutely dramatic


### Substeps

#### Substep 1. Workload confounder adjustment (removes `RATE_TRIGGER_KAPPA`)
Replace the flat rate down-weight with residualization: regress each RED series on the request-rate of its own operation/BT and run correlation/scoring on the residuals. Rate becomes an exogenous regressor. Validate via Substep 1 that test_app still resolves to `Jaeger API` and `sample-data-bt` to `cartservice/cpu`.

#### Substep 2. Causal edge orientation (collapses `LAMBDA_PERIM` + `USE_LEAD_*` + structural override)
Replace `_lag_corr` + the lag-gate + the structural-downstream override with a causal layer: a Causal Bayesian Network using architecture background knowledge (intra-service USE→RED only, no cross-service USE→RED, call edges callee→caller) à la CIRCA, or PCMCI+ lagged discovery on the Story slice. The "who is the origin" decision becomes a property of the causal graph, not three separate heuristics.

#### Substep 3. Nonparametric robust scoring (removes the severity knee + floors)
Replace `1−exp(−ratio/3)`, `ANOM_FLOOR`, `_USE_SIGNIFICANCE` with a BARO-style `RobustScorer` (nonparametric hypothesis test, scale/rotation invariant). Re-validate the visualisation significance behaviour falls out of the same statistic instead of a separate `0.1` cutoff.

#### Substep 4. Auto-calibrate the survivors
For the knobs that cannot be eliminated (`N_MIN`, `THETA`, `TAU`, similarity weights), derive them from the baseline window length / scrape interval / labelled history rather than hand-setting. Document each remaining parameter with its derivation rule in [rca-design.md](../docs/root-cause-analysis/rca-design.md).

#### Substep 5. Cross-dataset generalization gate + design update
A change is adopted only if Substep 1 shows it holds or raises Avg@5 across **all** benchmark families (not just test_app). Update [rca-design.md](../docs/root-cause-analysis/rca-design.md) — the `Edge-weight computation` chapter and `Model parameters` / `Maturity & improvement axes` — to describe the parameter-free causal core as the design, with the heuristic version retained only as the documented PoC predecessor.

### Open decisions (resolve before starting)
* Direction: commit to **wrap RCAEval causal methods (CIRCA/RCD/BARO) under Story+BT scoping**, or keep the bespoke PPR and only de-tune it via Substeps 1–5?
* Scope of Substep 3: full causal-discovery (PCMCI+) vs. fixed CBN with architecture background knowledge (CIRCA-style, cheaper, deterministic).
