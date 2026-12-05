# Algorithm Extensions

Single source of truth for all causal-RCA algorithm extensions, the problems they address, and current implementation status. Supersedes [problems-and-solutions.md](../../obsolete/problems-and-solutions.md), [cross-metric-correlation-problem.md](cross-metric-correlation-problem.md), [causal-algorithm-extensions.md](causal-algorithm-extensions.md), [plan/step.1.28.heuristics-algorithm-removal.md](../../plan/step.1.28.heuristics-algorithm-removal.md).

Base algorithm: [algorithm-short.md §3 "Processing Stories with a Graph Algorithm"](algorithm-short.md). Document rules: [CLAUDE.md](../../AGENTS.md).

<!-- TOC -->
* [Algorithm Extensions](#algorithm-extensions)
  * [1. Status summary](#1-status-summary)
  * [2. Processing Stories with a Graph Algorithm (extended)](#2-processing-stories-with-a-graph-algorithm-extended)
  * [3. Changes](#3-changes)
    * [3.1 rc_role classification + Verdict field](#31-rc_role-classification--verdict-field)
    * [3.2 Down-service operation inheritance](#32-down-service-operation-inheritance)
    * [3.3 Rate as trigger: R1 + workload residualization](#33-rate-as-trigger-r1--workload-residualization)
    * [3.4 Causality matrix registry](#34-causality-matrix-registry)
      * [Seed rules](#seed-rules)
      * [Pipeline placement](#pipeline-placement)
    * [3.5 Resource Service archetypes](#35-resource-service-archetypes)
    * [3.6 Depth-bias tiebreak](#36-depth-bias-tiebreak)
    * [3.7 Workload-saturation inference](#37-workload-saturation-inference)
    * [3.8 Ground-truth operation_id granularity](#38-ground-truth-operation_id-granularity)
    * [3.9 Short-window lag-correlation NaN](#39-short-window-lag-correlation-nan)
    * [3.10 Root-aware multi-story selection](#310-root-aware-multi-story-selection)
    * [3.11 BARO nonparametric robust scorer](#311-baro-nonparametric-robust-scorer)
    * [3.12 Auto-calibrate Story-clustering knobs](#312-auto-calibrate-story-clustering-knobs)
    * [3.13 Avg@5 cross-dataset generalisation gate](#313-avg5-cross-dataset-generalisation-gate)
  * [4. Dataset coverage and regression baseline](#4-dataset-coverage-and-regression-baseline)
    * [4.1 Coverage](#41-coverage)
    * [4.2 Current state](#42-current-state)
  * [5. Open items](#5-open-items)
<!-- TOC -->

## 1. Status summary

Statuses: **Done** — code shipped, notebook section in place, regression verified. **Partial** — implementation present but not complete. **Not started** — design recorded, no code. **Disqualified** — data/scope problem, not pursued.

| # | Change | Problem solved (surfacing dataset) | Status | Implementation site |
|---|---|---|---|---|
| 1 | [rc_role classification + Verdict field](#31-rc_role-classification--verdict-field) | (foundational) | **Done** | `dto/kmr.py`, `dto/verdict.py` |
| 2 | [Down-service operation inheritance](#32-down-service-operation-inheritance) | down microservice's operations go silent; call edge into them and containment edge out of them both collapse to 0 (`basic-outage`) | **Done** | `RCAOrchestrator._inherit_down_service_telemetry` |
| 3 | [Rate as trigger: R1 + workload residualization](#33-rate-as-trigger-r1--workload-residualization) | rate confounds resource × symptom correlations; rate ranks as RC despite being workload (`database-rate`, `database-overflow`, test_app throttling cascade) | **Done** | `_build_workload_residuals` + R1 in `anomaly_score` and `_dst_anomaly_candidates`; retires `rate_trigger_kappa` |
| 4 | [Causality matrix registry](#34-causality-matrix-registry) | causal knowledge scattered across `_pair_compatible`, `λ_perim`, `rate_trigger_kappa`, `_lag_corr` | **Done** plumbing (`λ_perim` still applied in `_edge_weight` until tuning) | `code/rca/engine/orchestrator/causality_registry.py` |
| 5 | [Resource Service archetypes](#35-resource-service-archetypes) | `pg`/`redis`/`topic` services have no Operations; `caller_op.RED × svc.USE` needs explicit handling (`database-*`) | **Done** | registry rows with `dst_archetype_class = resource_service` |
| 6 | [Depth-bias tiebreak](#36-depth-bias-tiebreak) | loud error-emitting caller outranks the failed dependency (`arango c1s/c2s`, `pg c2s`) | **Done** seed `τ = 0.85` | `_apply_depth_bias` |
| 7 | [Workload-saturation inference](#37-workload-saturation-inference) | overload root whose only signal is a rate spike is removed by R1 and sinks to the score floor (`Jaeger API c2s`) | **Done** | `_infer_workload_saturation` |
| 8 | [Ground-truth operation_id granularity](#38-ground-truth-operation_id-granularity) | config `operation_id` doesn't exist in the capture's topology (`Jaeger API c2s`) | **Partial** — per-dataset config fix shipped; general matcher relaxation not implemented | `sample-data/.../config.yaml` |
| 9 | [Short-window lag-correlation NaN](#39-short-window-lag-correlation-nan) | `_lag_corr` returns `0.0` sentinel instead of `NaN` when no lag clears `n_min`; `co_anomalous` fallback skipped (`arango c1s/c2s`) | **Not started** | -- |
| 10 | [Root-aware multi-story selection](#310-root-aware-multi-story-selection) | the Story whose seed is the root signal may not be picked as primary (`pg c1s`) | **Not started** | -- |
| 11 | [BARO nonparametric robust scorer](#311-baro-nonparametric-robust-scorer) | severity knee `1−exp(−ratio/3)`, `ANOM_FLOOR`, `_USE_SIGNIFICANCE`, `Z_THRESH` are hand-tuned | **Not started** | -- |
| 12 | [Auto-calibrate Story-clustering knobs](#312-auto-calibrate-story-clustering-knobs) | `THETA`, `TAU`, `W_*`, `N_MIN` hand-set on two datasets | **Not started** | -- |
| 13 | [Avg@5 cross-dataset generalisation gate](#313-avg5-cross-dataset-generalisation-gate) | changes accepted per-dataset, not corpus-wide | **Partial** — regression suite exists; Avg@5 gate not enforced as accept/reject | `code/rca/engine/execution/regression-test.py` |

## 2. Processing Stories with a Graph Algorithm (extended)

End-to-end algorithm with every change in §3 integrated. Base: [algorithm-short.md §3](algorithm-short.md). Steps marked **new** are added by this document; their rationale is inlined as `Reason:` sub-points so the reader does not need to jump.

1. **Essence — Falling Ball.** Imagine an ant walking the Story's metric-bearing PPR subgraph, biased toward the most-broken neighbours and the most-correlated links. After many steps the most-visited nodes are the most likely root causes. The walker is **Personalized PageRank** with an anomaly-weighted teleport vector. Only services and operations included in the Story are used.

2. **Determine entity anomaly levels (the teleport vector).**
   1. For each entity in the Story, take the max `anomaly_score` across the anomaly events that target it.
   2. **new** Exclude every anomaly whose metric carries `rc_role = trigger`. *Reason:* rate is an external workload signal — when the user sends more requests, every operation sees its rate spike; that is context, not a fault. The seed trigger set is `{rate}`.
   3. Floor the per-entity max at `anomaly_score_floor = 0.05`. *Reason:* a non-zero floor keeps every node minimally rankable so PPR has a valid probability distribution across the whole graph.
   4. Collect the per-entity maxima into `weighted_anomaly_scores`, then normalise so the vector sums to 1. *This is the PPR teleport vector — the probability of restarting on each entity.*
   5. **new** Record each entity's decisive `rc_role` (the role of its top-scoring non-trigger anomaly). It propagates to every Verdict candidate and is the field the depth-bias step in stage 9 consults.

3. **new — Pre-correlation: residualize against workload.** *Reason:* without this, every metric on a service moves with the rate spike and pairwise Pearson reports spurious near-1 correlations driven by the common cause. Residualization removes the rate-explained portion at the source.
   1. For every non-rate column, fit a linear model `ŷ = α + βx` on the **pre-incident healthy window** (samples before the Story's first anomaly), where `x` is the column's workload driver.
   2. On the **incident window**, replace the column with its residual `y − (α̂ + β̂x)`. Whatever rises beyond what the rate alone predicts survives in the residual; rate-driven movement collapses.
   3. Driver `x` selection:
      1. per-operation RED column (`error`, `latency-*`) of operation `O` → `O`'s own `rate`.
      2. per-microservice USE column (`cpu`) of service `S` → `Σ rate` over all Operations of `S`.
      3. per-resource-Service USE column (Service has no Operations) → `Σ rate` over all caller Operations that target the Service.
   4. `rate` columns themselves are not residualized — they are the driver, and stage 2 already excludes them from candidate selection.
   5. The downstream correlation in stage 6 reads from this residualized window. The raw window is kept only for the `std == 0` flat-detection check.

4. **new — Down-service operation inheritance.** *Reason:* when a microservice's `availability` fires and its operations stop emitting telemetry, the call edge `caller_op → silent_op` and the containment edge `silent_op → service` both collapse to weight 0; PPR mass cannot reach the down service even though the service node carries the loud `availability` anomaly. Synthesising an `error` indicator on each silent operation, derived from the service's availability indicator, re-correlates both edges through the `co_anomalous` Jaccard fallback.
   1. Identify down microservices: services with an `availability` anomaly in the Story whose `archetype = microservice`.
   2. For every Operation of a down microservice whose telemetry is fully NaN within the correlation window:
      1. Substitute the operation's `error` column with `1 − availability` of its parent service (availability = 0 ⇒ error = 1).
      2. Substitute the operation's `error` probe series with the service's availability probe series, so the `co_anomalous` Jaccard sees a real indicator.
      3. Add `error` to the operation's anomalous-metric-type set so the eligibility filter admits the pair.
      4. Synthesise an `AnomalyEvent` on the operation with `anomaly_score = service.availability score`. The inherited score is capped at the service's score — the phantom operation never outranks its own service.
   3. Resource Services (no Operations) skip this step — they emit `availability` directly even when down, and the caller's call edge correlates with the service's USE through the registry rules in stage 6.

5. **new — Workload-saturation inference.** *Reason:* the trigger exclusion in stage 2 strips every `rate` anomaly from teleport. When the only visible signal of an overload root is a throughput spike (e.g. a downstream service hitting its throttle ceiling), the root sinks to the floor and the verdict picks the loud caller instead. At the deepest service in the call chain — one whose Operations make no further cross-service calls — the rate spike *is* the saturation evidence; promote it to a resource-role anomaly.
   1. A leaf service is a microservice whose Operations make no cross-service call outward, OR a resource Service (no Operations at all).
   2. For each leaf service with at least one `rate` anomaly above floor, take the max `rate` anomaly score across:
      1. its Operations (microservice case), or
      2. the inbound caller Operations that target it via call edges (resource Service case).
   3. Synthesise a service-level `AnomalyEvent` with `metric_type = saturation`, `entity_type = service`, `anomaly_score =` that max-rate score. `saturation` has `rc_role = resource`, so it enters teleport mass under stage 2.
   4. The original `rate` anomalies remain excluded by stage 2. Only the derived `saturation` anomaly enters the teleport vector. *Reason:* the rate signal is still workload context for everyone upstream; only the leaf service interprets it as saturation.
   5. Re-runs of the pipeline strip prior synthesised rows before adding fresh ones (idempotency).

6. **Compute correlation per link (edge weights).**
   1. Define `correlation_window`: from the earliest anomaly timestamp in the Story to `config.sample_interval.end_time`. *Reason:* pre-incident samples manufacture false correlations against still-stable services and dilute the step-function shape real faults take.
   2. For every directed edge `(src → dst)` in the PPR graph:
      1. Tag the edge: `edge_kind ∈ {call, containment, same_entity}` and `scope ∈ {same_service, cross_service}`.
      2. **new** Tag `dst_archetype_class ∈ {microservice, resource_service}` from the dst node's archetype. *Reason:* a call edge whose dst Service has no Operations is structurally a cross-service USE × RED relationship — the same shape as a containment edge — and the registry's archetype-aware lookup picks the matching containment row.
      3. For every candidate column pair `(c_s, c_d)` taken from the src and dst columns:
         1. **new** Look up the causality registry by key `(metric_type_src, metric_type_dst, edge_kind, scope, dst_archetype_class)`. The lookup returns one rule `{eligible, γ ∈ [0, 1], direction, condition_name}`.
         2. If the rule is `eligible = false`, the pair contributes 0. Pairs containing `rate` are rejected unconditionally — the registry has no admit row for them.
         3. If the rule is `eligible = true`, compute `pair_correlation(c_s, c_d)` via the three-way classifier:
            1. **`computed`** — both columns vary (`std > 0`) AND Pearson on the residuals returned a finite value → `pair_correlation = |r|`.
            2. **`co_anomalous`** — Pearson blocked (any side flat or NaN) AND both endpoints have an active anomaly → `pair_correlation = Jaccard overlap` of the per-sample anomaly indicators (`probe_score ≥ floor`) within the window. *Reason:* when shape correlation is undefined the question we still need to answer is "did anomalous behaviour coincide in time?" — Jaccard answers it directly.
            3. **`skipped_no_anomaly`** — Pearson blocked AND at least one endpoint never fired an anomaly → drop the pair.
         4. The pair's contribution to the link is `γ · pair_correlation`.
         5. **new** Honour the rule's `direction`. A `dst → src` rule contributes only on the matching edge orientation; the reverse orientation sees 0 from that rule. *Reason:* the depth-bias tiebreak in stage 9 reads the direction to decide which candidate is "upstream" along the causal chain.
      4. The link's `correlation(src, dst) = max contribution` across all admitted pairs. *Anomalies on the same node never pair with each other; they merely contribute candidate columns. The link picks the strongest pair; weaker pairs do not dilute it.*
   3. **new** Folded into the registry above (these were separate switches before): the inlined `_pair_compatible` table, the `λ_perim` boost on containment edges, the widened-pair branch on resource-Service call edges, the `rate_trigger_kappa` demotion, the "USE leads RED" guard.

7. **Compute the weight matrix.**
   1. `weight(src → dst) = dst_anomaly_score(dst) · correlation(src, dst)`. *Reason:* the dst's overall anomalousness scales the link, so PPR concentrates mass on the most broken neighbours reached along the strongest links.
   2. Row-normalise the weights into the `transition_matrix P` — each row sums to 1 (or is left at 0 if the node has no outgoing weight; its mass is redistributed by the teleport vector inside PPR).

8. **Run Personalized PageRank.**
   1. `restart_probability ρ = 0.15` — per-step probability of teleporting via `weighted_anomaly_scores` instead of following an outgoing edge.
   2. Iterate `π_{t+1} = (1 − ρ) P^⊤ π_t + (1 − ρ) m_d · weighted_anomaly_scores + ρ · weighted_anomaly_scores`, where `m_d` is the dangling mass.
   3. Stop when `‖Δπ‖₁ < 1e-6`, or after `max_iterations = 60`.
   4. Output: `visits_distribution π` — per-entity stationary mass (sums to 1).

9. **Build the Verdict.**
   1. Aggregate `visits_distribution` into per-service `perimeter_score`: the service node's mass plus the masses of every Operation/Step that belongs to it.
   2. Sort entities by `π` descending; take the top-K (seed K = 5).
   3. **new** Apply the depth-bias tiebreak on the **selected primary Story** only. *Reason:* errors and latency propagate callee → caller and grow on the way up — magnitude alone inverts causality. The loud caller outranks the quiet deeper resource that is the actual fault origin. Per-Story application would change every Story's top-1 candidate and disrupt the Story-selection pass; applying only on the winner keeps that pass stable.
      
      For every ordered pair `(shallow, deep)` in the top-K:
      1. `shallow` is upstream of `deep` on the **topology call graph** (operation → operation or operation → resource Service). *Reason:* the PPR graph's incident subgraph sometimes omits the resource-Service call edge for BT-scoped Stories; the topology graph is the authoritative source for "upstream of".
      2. `shallow.rc_role ∈ {symptom, resource}`. *Reason:* `resource` covers the caller's own propagated `availability` drop, which is itself a downstream effect of the deeper resource's saturation.
      3. `deep.rc_role = resource`.
      4. `perimeter_score(shallow) − perimeter_score(deep) ≤ τ_depth_bias · perimeter_score(shallow)` (seed `τ = 0.85`). *Reason:* τ enforces "tiebreak when close", not unconditional override — a large gap means the resource signal is much weaker than the symptom evidence and the resource is likely a side-effect rather than the cause.
      
      Swap their ranks. Re-sort top-K and iterate to fixpoint.
   4. **new** Emit each Verdict candidate with its decisive metric's `rc_role`.

10. **Diagnostics.**
    1. Per-edge correlation breakdown — for every edge in the PPR graph: the candidate pairs considered, each pair's `pair_correlation` and outcome (`computed`/`co_anomalous`/`skipped_no_anomaly`), the chosen pair, and the final edge weight composition.
    2. **new** Rule-firing audit — per Story, the count of times each registry rule was queried during stage 6. *Reason:* a rule with zero fires across the corpus names a missing dataset; the audit drives test-data gap-filling and the per-rule γ tuning sweep.

## 3. Changes

### 3.1 rc_role classification + Verdict field

**Status: Done.** Foundation referenced by every later change.

1. Every `MetricType` carries one `rc_role ∈ {trigger, resource, symptom}`.

   | `rc_role` | metric types | meaning in an incident |
   |---|---|---|
   | **trigger** | `rate` | external workload change |
   | **resource** | `cpu`, `availability`, `restarts`, `internal_errors`, `saturation` | machine headroom on a single service |
   | **symptom** | `error`, `latency` | what users feel; propagates callee → caller |

2. **R1** (used by [§3.3](#33-rate-as-trigger-r1--workload-residualization)). A `trigger` metric never enters teleport mass and never appears as a Verdict candidate.
3. **R2** (used by [§3.5](#35-resource-service-archetypes), [§3.6](#36-depth-bias-tiebreak)). A `resource` metric is RC only on its own service.
   1. Microservice: reached via the containment edge from its Operations.
   2. Resource Service ([§3.5](#35-resource-service-archetypes)): reached as the direct call target of an upstream Operation.
   3. Never RC when reached via a call chain through a *microservice* callee.
4. **R3.** A `symptom` metric is RC only at the most-downstream failing node on the call chain.
5. Every Verdict candidate is emitted with the `rc_role` of its decisive metric.
6. Storage: `rc_role` is a property of `MetricType`. No per-sample storage.

### 3.2 Down-service operation inheritance

**Status: Done.**

1. **Problem.** A microservice with `availability` anomaly emits no operation RED telemetry. The call edge `caller_op → silent_op` and the containment edge `silent_op → service` both collapse to weight 0. PPR mass cannot reach the down service. Surfacing dataset: `basic-outage`.
2. **Rule.** A silent operation of an `availability`-anomalous microservice inherits an `error` indicator from the service.
   1. Trigger condition: service `availability` anomaly fired AND operation telemetry is fully NaN in the correlation window.
   2. Inherited indicator: the service's `availability` anomaly indicator.
   3. Inherited node score: equal to the service's availability score. Never higher.
   4. Operation's anomalous-metric-type set: adds `error`.
3. **Effect on edges.**
   1. `caller.error × callee_op.error_inherited` → `co_anomalous` → call edge restored.
   2. `callee_op.error_inherited × service.availability` → `co_anomalous` → containment edge restored.
4. **Scope.** `archetype = microservice` only. Resource Services ([§3.5](#35-resource-service-archetypes)) emit `availability` directly even when down — no inheritance needed.
5. **Why `error`, not `availability`, on the operation.** Call-edge pair compatibility is RED × RED; modelling the dead op as erroring preserves that.

### 3.3 Rate as trigger: R1 + workload residualization

**Status: Done.**

1. **Problem.** During a workload surge, `rate` rises on every operation; non-rate metrics (`cpu`, `error`, `latency`) move with it. Pearson correlation between them is spuriously high — *confounding*. Surfacing datasets: `database-rate`, `database-overflow`; test_app throttling cascade.
2. **Two independent levers.**
   1. **R1.** `rc_role = trigger` ⇒ no teleport mass, no candidate side, no correlation partner.
   2. **Residualization.** Subtract the rate-explained part of every other column before correlation.
3. **Why both.**
   1. R1 alone leaves the rate-driven `cpu × error` correlation intact; loud caller still outranks the quiet dependency.
   2. Residualization alone still lets a `rate` spike rank as RC.
4. **Residualization mechanism.** Fit `ŷ = α + βx` on the **pre-incident** healthy window per column; on the incident window replace `y` with `y − (α̂ + β̂x)`.
5. **Driver selection.**

   | residualized column | driver `x` |
   |---|---|
   | per-operation RED of operation X | X's own `rate` |
   | microservice USE (`cpu`) | Σ `rate` over the microservice's Operations |
   | resource Service USE ([§3.5](#35-resource-service-archetypes)) | Σ `rate` over inbound caller Operations |

6. Driver signal is derivable from the existing dataset; no new catalog metric.
7. **Effect** (test_app walked).

```mermaid
xychart-beta
    title "Before residualization: rate confounds cpu and error"
    x-axis "sample" 1 --> 12
    y-axis "z-score" 0 --> 6
    bar "correlation_window (samples 5–12)" [0, 0, 0, 0, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3]
    line "model-test.rate" [0, 1, 3, 4, 5, 5, 5, 5, 5, 5, 5, 5]
    line "model-test.cpu" [0, 1, 3, 4, 5, 5, 5, 5, 5, 5, 5, 5]
    line "model-test.error" [0, 1, 3, 4, 5, 5, 5, 5, 5, 5, 5, 5]
```

```mermaid
xychart-beta
    title "After residualization: confounded pair flattens; true signal survives"
    x-axis "sample" 1 --> 12
    y-axis "residual (z)" 0 --> 5
    bar "correlation_window (samples 5–12)" [0, 0, 0, 0, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3]
    line "model-test.cpu_residual" [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
    line "model-test.error_residual" [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
    line "Jaeger API.error_residual (throttling)" [0, 0, 0, 0, 2, 3, 3, 4, 4, 4, 4, 4]
```

8. **Retires.** `rate_trigger_kappa = 0.15`.
9. **Open knobs** (linked to [§3.11](#311-baro-nonparametric-robust-scorer)/[§3.12](#312-auto-calibrate-story-clustering-knobs)): model class, baseline-window rule, NaN segment handling, rate-to-metric lag.

### 3.4 Causality matrix registry

**Status: Done plumbing. `λ_perim` still applied in `_edge_weight` until [§3.11](#311-baro-nonparametric-robust-scorer)/[§3.12](#312-auto-calibrate-story-clustering-knobs) verify γ values alone preserve accuracy.**

1. **Problem.** Causal rules ("`cpu → latency` only when CPU leads", "callee→caller for symptom", "RED × RED on call, RED × USE on containment", "rate excluded") were scattered across `_pair_compatible`, the `λ_perim` boost guard, `rate_trigger_kappa`, and `_lag_corr`. No single source of truth; hard to extend.
2. **Statement.** Every candidate metric pair on every edge is looked up in a registry. Admitted → contributes `γ · pair_correlation` if condition holds. Rejected → contributes 0. The edge's `correlation = max contribution` over admitted pairs.
3. **Rule schema.**
   1. Key: `(src_metric_type, dst_metric_type, edge_kind, scope, dst_archetype_class)`.
   2. Value: `{eligible: bool, γ ∈ [0, 1], direction: src_to_dst | dst_to_src | bidirectional, condition_name: Optional[str]}`.
4. **Key dimensions.**
   1. `edge_kind ∈ {containment, call, same_entity}`.
   2. `scope ∈ {same_service, cross_service}`. `containment` and `same_entity` are always `same_service`; `call` is always `cross_service`.
   3. `dst_archetype_class ∈ {microservice, resource_service, any}` — distinguishes call-edge targets per [§3.5](#35-resource-service-archetypes).
5. **Default.** Any pair not listed defaults to `eligible = false`.

#### Seed rules

γ values are seed points. Tuned by the plan in [§3.12](#312-auto-calibrate-story-clustering-knobs).

Containment edges (USE × RED, same service):

| src | dst | γ | direction | condition |
|---|---|---|---|---|
| `cpu` | `latency` | 0.9 | src→dst | `cpu` leads dst by ≥ 1 sample AND `cpu` ratio ≥ τ_cpu_high |
| `cpu` | `error` | — | — | rejected |
| `availability` (0 < a < 1) | `latency` | 0.6 | src→dst | partial availability |
| `availability` (0 < a < 1) | `error` | 0.2 | src→dst | retries hide most errors |
| `availability` (= 0) | any RED | — | — | dst silent — [§3.2](#32-down-service-operation-inheritance) handles |
| `saturation` (synthetic, [§3.7](#37-workload-saturation-inference)) | `latency` | 0.9 | src→dst | use_leads_red |
| `saturation` | `error` | 0.6 | src→dst | overload errors |

Call edges to microservice callee (RED × RED, cross-service):

| src | dst | γ | direction | condition |
|---|---|---|---|---|
| `error` | `error` | 1.0 | dst → src | symptom propagates upstream |
| `latency` | `latency` | 1.0 | dst → src | symptom propagates upstream |
| `latency` | `error` | 0.6 | dst → src | slow callee → caller timeout |
| `error` | `latency` | — | — | rejected |

Call edges to resource Service callee (RED × USE, [§3.5](#35-resource-service-archetypes)) — same γ as the matching containment row.

Trigger pairs: `rate` is rejected on either side (encoded as absence of any rule containing `rate`).

#### Pipeline placement

```mermaid
flowchart LR
    pre["Pre-correlation<br/>(§3.3 residualization)"]
    eval["correlation(link)<br/>iterate (c_s, c_d)"]
    reg[("Causality registry<br/>γ, direction, condition")]
    orient["Apply direction<br/>(§3.6 uses it)"]
    ppr["PPR"]
    verdict["Verdict + rc_role"]
    pre --> eval
    eval -->|lookup| reg
    reg -->|γ, direction, condition| eval
    eval --> orient
    orient --> ppr
    ppr --> verdict
```

### 3.5 Resource Service archetypes

**Status: Done.**

1. **Problem.** A Service with `archetype ∈ {pg, redis, topic, …}` has no Operations and no RED metrics. A call edge from a caller Operation to such a Service crosses tiers — `RED × USE`. Surfacing datasets: `database-dbB-down`, `database-overload`, `database-insert-errors`.
2. **Statement.** Such a call edge is treated as containment-equivalent: admits `src.RED × dst.USE` pairs, reuses the containment registry rows, orientation `dst → src`.
3. **R2 amendment.** A `resource` metric is RC either (a) on a microservice reached via containment from its Operations, or (b) on a resource Service reached as the direct call target of an upstream Operation.
4. **Mechanism.**
   1. Tag each call edge with `dst_archetype_class ∈ {microservice, resource_service}` ([§3.4](#34-causality-matrix-registry) key dimension).
   2. On `resource_service` edges, admit `src.RED × dst.USE` via the containment registry rows.
   3. Orientation `dst → src` — resource USE leads caller symptom.
   4. The dst Service is the perimeter root. No intermediate Operation.
5. **Interactions.**
   1. [§3.2](#32-down-service-operation-inheritance) does not fire on resource Services. They emit `availability` even when down; no silent operation to inherit on.
   2. [§3.3](#33-rate-as-trigger-r1--workload-residualization) residualization uses Σ inbound caller rates as the USE driver.
   3. [§3.6](#36-depth-bias-tiebreak) works unchanged — DB candidate is `resource`, caller is `symptom`, swap fires.

### 3.6 Depth-bias tiebreak

**Status: Done. Seed `τ_depth_bias = 0.85`.**

1. **Problem.** Errors and latency propagate callee → caller and grow upstream. Magnitude alone inverts causality — a loud upstream caller (many step-level errors) outranks the quiet downstream dependency that is the actual fault origin. Surfacing datasets: `test_app/arango_is_down_new/c1s,c2s`; `test_app/pg_overload_new/c2s`.
2. **Statement.** A post-PPR Verdict pass swaps a shallow candidate with a deeper `resource` candidate when they sit on a topology call chain and their score gap is within `τ_depth_bias · perimeter(shallow)`.
3. **Mechanism.**
   1. Take the top-K from PPR (seed K = 5).
   2. For every ordered pair `(shallow, deep)` in top-K:
      1. `shallow` is upstream of `deep` on the topology call graph (operation → operation, operation → resource Service).
      2. `shallow.rc_role ∈ {symptom, resource}` — `resource` covers the caller's own propagated `availability` drop.
      3. `deep.rc_role = resource`.
      4. `perimeter_score(shallow) − perimeter_score(deep) ≤ τ_depth_bias · perimeter_score(shallow)`.
      5. → swap.
   3. Re-sort top-K.
4. **Reachability.** Topology call graph, not the PPR `incident_subgraph` (which sometimes omits the resource-Service call edge). Service-only candidates expand to all operations of their microservice.
5. **Application point.** D-bias fires only on the **selected primary Story** (in `calculate()` second pass), not per-Story — per-Story application would change every Story's top-1 candidate and disrupt Story selection.
6. **Why a finite τ.** A large gap means the resource signal is much weaker than the symptom evidence — likely a side-effect, not the cause. τ is tiebreak, not override.

### 3.7 Workload-saturation inference

**Status: Done.**

1. **Problem.** R1 ([§3.3](#33-rate-as-trigger-r1--workload-residualization)) excludes every `rate` anomaly from teleport mass. An overload root whose only visible signal is a throughput spike at the deepest service in the call chain sinks to the score floor and is absent from top-3. Surfacing dataset: `test_app/jaeger-api_overload_2_new/c2s`.
2. **Statement.** When `rate` fires anomalously on a *leaf service* — a microservice whose Operations make no cross-service calls outward — synthesise a service-level `saturation` anomaly with `rc_role = resource`, with score equal to the strongest rate anomaly score across the service's Operations.
3. **Why sound.** A service that does not call any further service is the bottom of the workload chain — the rate it processes IS the demand it must handle directly. If that demand is anomalously high, the service is the saturation point. A non-leaf service's rate would just be load propagating further downstream; the deeper service should saturate first.
4. **Mechanism.**
   1. Compute the set of services with cross-service callees from `topology.calls`.
   2. For each service NOT in that set: pick the max-rate anomaly score across its Operations (above floor).
   3. Synthesise an `AnomalyEvent` at the service level: `metric_type = saturation`, `entity_type = service`, `anomaly_score = max rate score`.
5. **Effect.** The synthetic `saturation` enters teleport mass under R2. The original `rate` anomalies remain excluded by R1.
6. **Idempotency.** Re-runs strip prior synthesised rows before adding fresh ones.
7. **Combined with [§3.6](#36-depth-bias-tiebreak).** The synthesised saturation on the resource service becomes the deep `resource` candidate; the loud caller is the shallow `symptom`; depth-bias swap completes the lift.

### 3.8 Ground-truth operation_id granularity

**Status: Partial.**

1. **Problem.** A capture's topology uses per-verb operation granularity (`operation.Jaeger API.server.http POST`), but the dataset's config ground truth was authored at an earlier per-operation level (`operation.Jaeger API.server`). `accuracy()` requires `operation_id` exact match. Surfacing dataset: `test_app/jaeger-api_overload_2_new/c2s`.
2. **Shipped (per-dataset config fix).** `Jaeger API c2s` config updated: `operation_id: null` (saturation is at the service level, not a specific operation). Test passes.
3. **General fix (not implemented).** Relax `accuracy()` to allow service + operation-prefix match — one change covers all captures with this granularity issue.

### 3.9 Short-window lag-correlation NaN

**Status: Not started.**

1. **Problem.** Real-data correlation windows can be as short as 6–7 samples (real production data ships with limited post-anomaly observations). `_lag_corr` initialises `best_r = 0.0` and loops lags with `if n - lag < n_min: break` — on short windows the loop body never executes and `0.0` is returned as a sentinel. The caller checks `if pd.isna(raw)` — `0.0` is finite, so `pearson_blocked = False` and the `co_anomalous` Jaccard fallback is skipped. Surfacing datasets: `test_app/arango_is_down_new/c1s,c2s` (`correlation_window_sufficient`).
2. **Fix (proposed).** `_lag_corr` returns `NaN` when no lag clears the sample/variance guards. The caller's existing `pd.isna(raw)` branch then routes the pair into the `co_anomalous` fallback for both-anomalous pairs.

### 3.10 Root-aware multi-story selection

**Status: Not started.**

1. **Problem.** When an incident fans out into multiple Stories (e.g. one per BT), the Story whose seed signal is the actual root may rank the correct entity in top-3, but the Story selected as primary (by raw top-1 perimeter_score) buries it. Surfacing dataset: `test_app/pg_overload_new/c1s`.
2. **Fix (proposed).** Story-selection should prefer the Story whose top-1 candidate carries `rc_role = resource` over symptom-seeded Stories — or merge per-incident Stories before ranking.

### 3.11 BARO nonparametric robust scorer

**Status: Not started.**

1. **Problem.** Anomaly severity is computed by the hand-shaped curve `1−exp(−ratio/3)` with cut-offs `ANOM_FLOOR`, `_USE_SIGNIFICANCE`, `Z_THRESH`. Every constant is arbitrary, and a `cpu` move from 1% to 3% looks identical to 60% → 99% under the ratio.
2. **Fix (proposed).** Use BARO's RobustScorer — scale-equivariant, threshold-free, robust to failure-time misspecification. Reference: [BARO FSE'24](https://arxiv.org/abs/2405.09330).

### 3.12 Auto-calibrate Story-clustering knobs

**Status: Not started.**

1. **Problem.** Story-clustering knobs (`THETA`, `TAU`, `W_TIME`, `W_TOPO`, `W_BT`, `W_METRIC`, `N_MIN`) are hand-set, calibrated on two datasets.
2. **Fix (proposed).** Derive each from baseline-window length, scrape interval, or labelled incident history. Document the derivation rule per knob.
3. **γ and τ_depth_bias tuning plan** (registry from [§3.4](#34-causality-matrix-registry) + tiebreak threshold from [§3.6](#36-depth-bias-tiebreak)).

| stage | what is measured | what is changed | outcome |
|---|---|---|---|
| **T0** Baseline | regression with all γ/τ at seed | nothing | per-dataset Avg@1/Avg@3/MRR reference |
| **T1** Rule firing audit | per-rule firing count across the corpus | nothing | rules with zero firing → dataset gap recorded |
| **T2** Per-rule sensitivity sweep | γ ∈ {0.0, 0.25, 0.5, 0.75, 1.0} per rule, others at seed | one γ at a time | rule × γ → score delta |
| **T3** Joint refinement | top-N rules by │delta│ from T2 (N ≈ 4–6); 3-level joint grid | top-N γ jointly + τ | tuned γ vector + τ |
| **T4** Commit | replace seeds with T3 values that pass acceptance | registry rows + `RCAConstants.depth_bias_tau` | new baseline; T0 re-recorded |

**Acceptance rule.** Adopt a change iff corpus Avg@3 strictly improves AND no individual case loses its current `ac_at_1` AND no case loses more than one `ac_at_3` rank.

### 3.13 Avg@5 cross-dataset generalisation gate

**Status: Partial — regression suite exists; Avg@5-across-families gate not enforced as automated accept/reject.**

1. **Problem.** Without an enforced acceptance criterion, changes can be adopted on a single dataset's pass and silently regress others.
2. **Fix (proposed).** A change is adopted only if it holds-or-raises Avg@5 across **all** benchmark families. Wire this into CI or the regression-test harness.

## 4. Dataset coverage and regression baseline

Suite: [code/rca/engine/execution/regression-test.py](../../code/rca/engine/execution/regression-test.py). Corpus: [code/rca/engine/execution/datasets.yaml](../../code/rca/engine/execution/datasets.yaml).

### 4.1 Coverage

| dataset | exercises | role |
|---|---|---|
| `basic-errors` | call-edge `error → error` (microservice) | guard |
| `basic-latency` | call-edge `latency → latency` (microservice) | guard |
| `basic-outage` | [§3.2](#32-down-service-operation-inheritance) | demonstrator |
| `database-insert-errors` | call-edge `error → error` with DB-client op | guard |
| `database-dbB-down` | [§3.5](#35-resource-service-archetypes) resource-Service `availability = 0` | guard |
| `database-overload` | [§3.5](#35-resource-service-archetypes) resource-Service `cpu` saturation | guard |
| `database-rate` | [§3.3](#33-rate-as-trigger-r1--workload-residualization) rate confounder | demonstrator |
| `database-overflow` | [§3.3](#33-rate-as-trigger-r1--workload-residualization) slow saturation + queue overflow errors | demonstrator |
| `database-error-and-latency-relation` | same-entity `error → latency` (fail-fast); downstream rate → 0 | guard |
| `sample-data-bt` | base BT pipeline | guard |
| `test_app/arango_is_down_new/c1s` | [§3.6](#36-depth-bias-tiebreak); [§3.9](#39-short-window-lag-correlation-nan) short window | demonstrator |
| `test_app/arango_is_down_new/c2s` | [§3.6](#36-depth-bias-tiebreak); [§3.9](#39-short-window-lag-correlation-nan) short window | demonstrator |
| `test_app/jaeger-api_overload_2_new/c2s` | [§3.7](#37-workload-saturation-inference); [§3.8](#38-ground-truth-operation_id-granularity) granularity | demonstrator |
| `test_app/pg_overload_new/c1s` | [§3.10](#310-root-aware-multi-story-selection) multi-story | demonstrator |
| `test_app/pg_overload_new/c2s` | [§3.6](#36-depth-bias-tiebreak) | demonstrator |

### 4.2 Current state

| dataset | ac_at_1 | ac_at_3 | metric_match | correlation_window_sufficient | open item |
|---|---|---|---|---|---|
| `basic-errors` | ok | ok | ok | ok | — |
| `basic-latency` | ok | ok | ok | ok | — |
| `basic-outage` | ok | ok | ok | ok | — |
| `database-insert-errors` | ok | ok | ok | ok | — |
| `database-dbB-down` | ok | ok | ok | ok | — |
| `database-overload` | ok | ok | ok | ok | — |
| `database-rate` | ok | ok | ok | ok | — |
| `database-overflow` | ok | ok | ok | ok | — |
| `database-error-and-latency-relation` | ok | ok | ok | ok | — |
| `sample-data-bt` | ok | ok | ok | ok | — |
| `test_app/arango_is_down_new/c1s` | ok | ok | ok | **FAIL** | [§3.9](#39-short-window-lag-correlation-nan) |
| `test_app/arango_is_down_new/c2s` | ok | ok | ok | **FAIL** | [§3.9](#39-short-window-lag-correlation-nan) |
| `test_app/jaeger-api_overload_2_new/c2s` | ok | ok | ok | ok | — |
| `test_app/pg_overload_new/c1s` | **FAIL** | **FAIL** | ok | ok | [§3.10](#310-root-aware-multi-story-selection) |
| `test_app/pg_overload_new/c2s` | ok | ok | ok | ok | — |

11 of 15 datasets fully ok; 4 checks failing across 3 datasets, all mapped to [§3.9](#39-short-window-lag-correlation-nan) (2 cases) and [§3.10](#310-root-aware-multi-story-selection) (1 case × 2 checks).

## 5. Open items

1. **`λ_perim` retirement.** [§3.4](#34-causality-matrix-registry) registry shipped, but `λ_perim` still applies inside `_edge_weight` on containment edges. [§3.12](#312-auto-calibrate-story-clustering-knobs) tuning must verify γ values alone preserve accuracy before deletion.
2. **`γ ∈ [0, 1]` ceiling.** The registry attenuates only. If [§3.12](#312-auto-calibrate-story-clustering-knobs) sensitivity shows a case needs `cpu → latency` amplified beyond what [§3.3](#33-rate-as-trigger-r1--workload-residualization) + condition gates deliver, the schema widens to `γ ∈ [0, K_max]` — at that point, not now.
3. **[§3.4](#34-causality-matrix-registry) conditions** (`use_leads_red`, `availability_partial`, `callee_timeout`). Currently named but not evaluated by the registry; the existing lag-aware machinery in `containment_corr_boost_with_trace` keeps doing the leadership check. Unify with [§3.4](#34-causality-matrix-registry) in a later pass.
4. **[§3.8](#38-ground-truth-operation_id-granularity) matcher relaxation.** A general `operation_id` prefix matcher would close the granularity gap uniformly; current fix is per-dataset config.
5. **Notebook synchronisation.** Each shipped change has a section in [rca-notebook.ipynb](../../code/rca/notebooks/rca-notebook.ipynb) (B.0 [§3.2](#32-down-service-operation-inheritance), B.0a [§3.3](#33-rate-as-trigger-r1--workload-residualization), B.0b [§3.6](#36-depth-bias-tiebreak), B.0c [§3.7](#37-workload-saturation-inference), B.0d [§3.4](#34-causality-matrix-registry)). Add a section alongside any future shipped change.
