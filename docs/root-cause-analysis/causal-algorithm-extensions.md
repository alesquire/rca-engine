# Causal Algorithm Extensions

Extends [algorithm-short.md §3 "Processing Stories with a Graph Algorithm"](algorithm-short.md). Adds causal-role typing of metrics and causality-aware edge weighting so the algorithm survives a down-service silence gap, treats `rate` as a trigger rather than a cause, honours metric→metric influence rules during PPR, and prefers the deeper unavailable dependency over the loud caller.

Inputs: [algorithm-short.md](algorithm-short.md), [cross-metric-correlation-problem.md](cross-metric-correlation-problem.md), [problems-and-solutions.md](../../obsolete/problems-and-solutions.md), [rca-case-study-basic.md](rca-case-study-basic.md). Step: [plan/step.1.26.complex-causal-relationships.md](../../plan/step.1.26.complex-causal-relationships.md).

<!-- TOC -->
* [Causal Algorithm Extensions](#causal-algorithm-extensions)
  * [0. Writing style](#0-writing-style)
  * [1. Scope and design statements](#1-scope-and-design-statements)
  * [2. `rc_role` — the causal role of every metric](#2-rc_role--the-causal-role-of-every-metric)
  * [3. Processing Stories with a Graph Algorithm (extended)](#3-processing-stories-with-a-graph-algorithm-extended)
  * [4. Design statements](#4-design-statements)
    * [4.1 D1 — Down-service operation inheritance](#41-d1--down-service-operation-inheritance)
    * [4.2 D2 — Rate as trigger: residualization and ineligibility](#42-d2--rate-as-trigger-residualization-and-ineligibility)
    * [4.3 D3 — Causality matrix as first-class](#43-d3--causality-matrix-as-first-class)
      * [Seed rules](#seed-rules)
      * [Pipeline placement](#pipeline-placement)
      * [What D3 retires](#what-d3-retires)
      * [Open knobs](#open-knobs)
      * [Fine-tuning plan for γ](#fine-tuning-plan-for-γ)
    * [4.4 D4 — Depth bias for deep resource over shallow symptom](#44-d4--depth-bias-for-deep-resource-over-shallow-symptom)
    * [4.5 D5 — Resource Service archetypes (call edges treated as containment)](#45-d5--resource-service-archetypes-call-edges-treated-as-containment)
  * [5. Implementation sequencing plan](#5-implementation-sequencing-plan)
  * [6. Open issues and cross-links](#6-open-issues-and-cross-links)
  * [7. Dataset coverage and current-engine baseline](#7-dataset-coverage-and-current-engine-baseline)
      * [Acceptance criteria for Substep 3](#acceptance-criteria-for-substep-3)
<!-- TOC -->

## 0. Writing style

Reference: [algorithm-short.md](algorithm-short.md). This document follows the same form.

1. **One thesis per item.** Each numbered item is one assertion. One sentence. No paragraph.
2. **Numbered hierarchy carries structure.** Sub-points add detail or examples. Prose blocks are not used.
3. **No transitions.** No "Therefore", "Moreover", "In addition", "It is worth noting". The number is the link.
4. **No motivation prose.** State the rule. If the reason is needed, it is a one-line sub-point: `Reason: …`.
5. **No hedging.** Avoid "possibly", "in some cases", "we may", "it could be argued". State the rule; list exceptions as sub-points.
6. **Say it once.** No restatement, no summary at the end of a section.
7. **Show, don't narrate.** A table, a formula, or a diagram replaces prose whenever it can.
8. **Inline references only.** `[file.md §N]` or `[label](path)`. No footnotes, no parenthetical citations.
9. **One example, not three.** Examples appear only when the rule is otherwise ambiguous.
10. **Section length budget.** A section fits on one screen.
11. **Diagram captions ≤ 8 words.**
12. **Definition before use.** A term introduced in §K is used in §K+1 onward; never the other way.
13. **Minimal math.** A formula appears only when the algorithm will compute *exactly that* formula. No illustrative or schematic math.
    1. Forbidden: "score = f(x, y) ..." as a sketch.
    2. Allowed: the residual formula that the code actually evaluates.
14. **Diagrams over prose for correlation logic.** Any claim about how two metrics move together is shown as a plot (Mermaid `xychart-beta`) or a diagram, not described in words.
    1. Plot the two series. Annotate lag, lead, residual, overlap on the picture itself.
    2. A correlation rule without a plot is incomplete.

## 1. Scope and design statements

Five design statements layer on top of the existing graph algorithm. Each addresses one problem listed in step.1.26.

| label | covers step.1.26 problem | one-line statement |
|---|---|---|
| **D1** | 1. Down-service operations break the correlation path | A silent operation under an `availability`-anomalous service inherits an `error` indicator from the service. |
| **D2** | 2. Rate is not an RC and it is a noisy trigger | `rate` is ineligible as a candidate and removed as a confounder by residualizing other metrics against it. |
| **D3** | 3. Complex causal relationships | The metric→metric influence rules become a first-class registry consulted on every edge pair. |
| **D4** | 4. Error-emitting caller outranks the down dependency | A topological tiebreak ranks a deeper resource candidate above a shallower symptom candidate. |
| **D5** | 5. Database and Topic don't have operations | A call edge whose dst Service has no Operations (`pg`, `redis`, `topic`, …) is treated as containment-equivalent — `src.RED × dst.USE` pairs are admitted on it. |

A foundational concept — `rc_role` — underpins all five. It is defined in §2 and referenced throughout.

## 2. `rc_role` — the causal role of every metric

1. Every metric type carries one `rc_role` ∈ {`trigger`, `resource`, `symptom`}.

   | `rc_role` | metric types | meaning in an incident | RC-eligible? |
   |---|---|---|---|
   | **trigger** | `rate` | external workload change | **No** |
   | **resource** | `cpu`, `availability`, `restarts`, `internal_errors` | machine headroom on a single service | yes, when it precedes the symptom |
   | **symptom** | `error`, `latency` | what users feel; propagates callee → caller | yes, at the origin |

2. **R1.** A `trigger` metric never enters teleport mass and never appears as a Verdict candidate.
3. **R2.** A `resource` metric is RC only on its own service.
   1. Microservice: reached via the containment edge from its Operations.
   2. Resource Service (D5): reached as the direct call target of an upstream Operation.
   3. Never RC when reached via a call chain through a *microservice* callee.
4. **R3.** A `symptom` metric is RC only at the most-downstream failing node on the call chain.
5. Every Verdict candidate is emitted with the `rc_role` of its decisive metric.
6. Equal `perimeter_score` with different `rc_role` is broken by D4 (§4.4): deeper `resource` beats shallower `symptom`.
7. Storage: `rc_role` is a property of `MetricType`. No per-sample storage.

```plantuml
@startuml
title rc_role placement in the metric and verdict model
skinparam classAttributeIconSize 0

enum RcRole {
  trigger
  resource
  symptom
}

class MetricType {
  + name : string
  + tier : RED | USE
  + rc_role : RcRole
}

class Metric {
  + metric_id : string
  + entity_id : string
  + metric_type : MetricType
}

class VerdictCandidate {
  + entity_id : string
  + decisive_metric : Metric
  + rc_role : RcRole
  + perimeter_score : float
}

class Verdict {
  + candidates : List<VerdictCandidate>
}

MetricType "1" --> "1" RcRole
Metric "*" --> "1" MetricType
VerdictCandidate "1" --> "1" Metric : decisive
VerdictCandidate "1" --> "1" RcRole : derived from decisive metric
Verdict "1" --> "*" VerdictCandidate
@enduml
```

`rc_role` is a property of the *metric type*. No extra per-sample storage.

## 3. Processing Stories with a Graph Algorithm (extended)

Base: [algorithm-short.md §3](algorithm-short.md). Steps marked **new** are added by this document; the rest preserve the base algorithm.

1. **Essence — Falling Ball.** Find the most problematic entities and the most problematic links among the Story's services and operations.
2. **Determine entity anomaly levels.**
   1. For each entity, take the max `anomaly_score` across its anomalies.
   2. **new** Exclude anomalies with `rc_role = trigger` from the max (D2 / R1). Seed trigger set: `{rate}`.
   3. Floor at `anomaly_score_floor` (default 0.05).
   4. Collect into `weighted_anomaly_scores` (per-entity, normalised to sum 1). This is the PPR teleport vector.
   5. **new** Carry each entity's decisive `rc_role` (§2) through to the Verdict.
3. **new — Pre-correlation: residualize against workload (D2, §4.2).**
   1. Fit a model `metric = f(rate)` on the healthy pre-incident window per column.
   2. On the incident window, replace each column by its residual `y − f̂(x)`.
   3. Driver `x` selection:
      1. per-operation RED → that operation's own `rate`.
      2. per-microservice USE → Σ rate over its own Operations.
      3. **new** per-resource-Service USE (D5) → Σ rate over inbound caller Operations.
   4. All downstream correlation in step 5 runs over residuals, not raw signals.
4. **new — Down-service operation inheritance (D1, §4.1).**
   1. Identify down services: services with an `availability` anomaly.
   2. For each silent operation of a down microservice (telemetry fully NaN in the correlation window):
      1. Inherit the service's `availability` anomaly indicator as the operation's `error` indicator.
      2. Set the operation's node score = service availability score. Never higher.
      3. Add `error` to the operation's anomalous-metric-type set.
   3. Scope: `archetype = microservice` only. Resource Services (D5) are out of scope.
5. **Compute correlation per link.**
   1. Define `correlation_window`: from the first anomaly's timestamp to `config.sample_interval.end_time`.
   2. For each directed edge `(src → dst)`:
      1. Tag the edge: `edge_kind ∈ {call, containment, same_entity}`.
      2. **new** Tag `dst_archetype_class ∈ {microservice, resource_service}` on `call` edges (D5).
      3. For every candidate column pair `(c_s, c_d)`:
         1. **new** Look up the causality registry with key `(metric_type_src, metric_type_dst, edge_kind, scope, dst_archetype_class)` (D3, §4.3).
         2. If the rule is `eligible = false`: contribution = 0.
         3. If eligible and the rule's `condition` holds: contribution = `γ · pair_correlation(c_s, c_d)`.
         4. `pair_correlation` is produced by the three-way classifier:
            1. `computed`: both sides varying → Pearson on residuals.
            2. `co_anomalous`: Pearson blocked, both ends fired → Jaccard overlap of anomaly indicators.
            3. `skipped_no_anomaly`: Pearson blocked, at least one end never fired → drop pair.
         5. **new** Honour rule `direction`: a one-directional rule contributes only on the matching edge orientation; the reverse direction sees 0 from this rule.
      4. `correlation(src, dst) = max contribution` over admitted pairs (link-level aggregate).
   3. **new** Retired by step 5.2.3: `_pair_compatible` table, `λ_perim` boost (containment), widened-pair branch on resource-Service call edges, `rate_trigger_kappa` demotion, "USE leads RED" guard.
6. **Compute the weight matrix.**
   1. `weight(src → dst) = dst_anomaly_score(dst) · correlation(src, dst)`.
   2. Row-normalise the weights → `transition_matrix P`.
7. **Run Personalized PageRank.**
   1. `restart_probability = 0.15`.
   2. Iterate the PPR update with `weighted_anomaly_scores` as the teleport vector and dangling redistribution.
   3. Stop when the L1 change in `visits_distribution` falls below `1e-6`, or after `max_iterations = 60`.
   4. Output: `visits_distribution` (per-entity, sums to 1).
8. **Build the Verdict.**
   1. Aggregate `visits_distribution` into `perimeter_score` per service.
   2. Take the top-K candidates (seed K = 5).
   3. **new** Depth-bias tiebreak (D4, §4.4): for every `(shallow, deep)` pair where
      1. `shallow` is upstream of `deep` on a `call` chain, AND
      2. `shallow.rc_role = symptom` AND `deep.rc_role = resource`, AND
      3. `perimeter_score(shallow) − perimeter_score(deep) ≤ τ_depth_bias · perimeter_score(shallow)`,
      
      swap their ranks. Re-sort top-K.
   4. **new** Emit each Verdict candidate with its `rc_role`.
9. **Diagnostics.**
   1. Per-edge `correlation` trace (existing).
   2. **new** Rule-firing audit: per Story, every (registry rule, edge instance) hit with its contribution. Feeds T1 (§4.3 tuning plan).

## 4. Design statements

### 4.1 D1 — Down-service operation inheritance

1. **Problem.** A microservice with `availability` anomaly emits no operation telemetry. All its operation RED columns are NaN in the correlation window.
2. **Consequence.** Two edges collapse to weight 0:
   1. Call edge `caller → silent_op`.
   2. Containment edge `silent_op → service`.
3. **Result.** PPR mass that should reach the down service does not arrive.
4. **Rule.** A silent operation of an `availability`-anomalous microservice inherits an `error` indicator from the service.
   1. Trigger condition: service `availability` anomaly fired AND operation telemetry is fully NaN in the window.
   2. Inherited indicator: the service's `availability` anomaly indicator.
   3. Inherited node score: equal to the service's availability score. Never higher.
   4. Operation's anomalous-metric-type set: adds `error`.
5. **Effect on edges.**
   1. `caller.error × callee_op.error_inherited` → `co_anomalous` → call edge restored.
   2. `callee_op.error_inherited × service.availability` → `co_anomalous` → containment edge restored.
6. **Scope.** `archetype = microservice` only. D1 does not fire on resource Services (D5).
7. **Why `error`, not `availability`, on the operation.** Call-edge pair compatibility is RED × RED. Modelling the dead op as erroring keeps that intact.
8. **Source.** [P1 of problems-and-solutions.md](../../obsolete/problems-and-solutions.md#p1-down-service-operations-break-the-correlation-path).

```mermaid
xychart-beta
    title "D1 — inherited leads caller.error by 1 sample; Jaccard inside window = 7/8"
    x-axis "sample" 1 --> 12
    y-axis "anomaly indicator" 0 --> 1
    bar "correlation_window (samples 5–12)" [0, 0, 0, 0, 0.2, 0.2, 0.2, 0.2, 0.2, 0.2, 0.2, 0.2]
    line "callee_op.error_inherited (from B.availability)" [0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 1, 1]
    line "caller.error" [0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 1]
```

Reading: the inherited indicator rises at sample 5 (B's `availability` drops). The caller's `error` lags by one sample. Inside the correlation window the union is 8 samples and the intersection is 7 → Jaccard = 7/8. The `co_anomalous` classifier accepts the pair on the broken call edge.

```plantuml
@startuml
title D1 — mass routing before vs after inheritance
skinparam shadowing false
skinparam defaultTextAlignment center

package "BEFORE" {
  rectangle "A.client1\nerror = 1" as ACb #B3D9FF
  rectangle "B.server1\n(silent)" as BSb #EEEEEE
  rectangle "B service\navailability = 0" as Bb #FFE0B3
  ACb -[#red,dashed]-> BSb : call w = 0
  BSb -[#red,dashed]-> Bb : containment w = 0
}

package "AFTER" {
  rectangle "A.client1\nerror = 1" as ACa #B3D9FF
  rectangle "B.server1\nerror inherited" as BSa #B3D9FF
  rectangle "B service\navailability = 0\nrank #1" as Ba #FFE0B3
  ACa -[#green]-> BSa : call w = co_anomalous
  BSa -[#green]-> Ba : containment w = co_anomalous
}
@enduml
```

### 4.2 D2 — Rate as trigger: residualization and ineligibility

1. **Two independent levers.**
   1. **R1.** `rc_role = trigger` ⇒ no teleport mass, no candidate side, no correlation partner.
   2. **Residualization.** Subtract the rate-explained part of every other column before correlation.
2. **Together they retire `rate_trigger_kappa = 0.15`.**
3. **Why both.**
   1. R1 alone leaves rate-driven correlation between `cpu` and `error` intact — the test_app confounder ([CMCP §5.1](cross-metric-correlation-problem.md#51-confounding--rate-is-a-common-cause)) persists, loud caller still outranks the quiet dependency.
   2. Residualization alone still lets a `rate` spike rank as RC.
4. **Residualization step.** Fit `metric = f(rate)` on healthy window; on the incident window, replace each column with its residual `actual − predicted`. Step.1.27 fixes the model class (linear seed).
5. **Driver selection.**

   | residualized column | driver `x` |
   |---|---|
   | per-operation RED of operation $X$ | $X$'s own `rate` |
   | microservice USE (`cpu`) | Σ rate over the microservice's Operations |
   | resource Service USE (D5) | Σ rate over inbound caller Operations |

6. The driver signal is derivable from the existing dataset. No new catalog metric.
7. **Walked on test_app** ([CMCP §4](cross-metric-correlation-problem.md#4-incident-a-the-test_app-throttling-cascade)).
   1. Raw `model-test.cpu × model-test.error` correlation ≈ 0.8 — spurious, driven by the rate surge.
   2. Residuals against `model-test`'s aggregated rate ≈ 0. Confounder gone.
   3. `Jaeger API.error` residual stays large — throttling pushes errors past what rate explains.

```mermaid
xychart-beta
    title "D2 — before residualization: rate confounds cpu and error (Pearson ≈ 0.8)"
    x-axis "sample" 1 --> 12
    y-axis "z-score" 0 --> 6
    bar "correlation_window (samples 5–12)" [0, 0, 0, 0, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3]
    line "model-test.rate" [0, 1, 3, 4, 5, 5, 5, 5, 5, 5, 5, 5]
    line "model-test.cpu" [0, 1, 3, 4, 5, 5, 5, 5, 5, 5, 5, 5]
    line "model-test.error" [0, 1, 3, 4, 5, 5, 5, 5, 5, 5, 5, 5]
```

```mermaid
xychart-beta
    title "D2 — after residualization: confounded pair flattens; true signal survives"
    x-axis "sample" 1 --> 12
    y-axis "residual (z)" 0 --> 5
    bar "correlation_window (samples 5–12)" [0, 0, 0, 0, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3]
    line "model-test.cpu_residual" [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
    line "model-test.error_residual" [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
    line "Jaeger API.error_residual (real signal — throttling)" [0, 0, 0, 0, 2, 3, 3, 4, 4, 4, 4, 4]
```

Reading: before, all three columns track `rate` — Pearson(cpu, error) ≈ 0.8 is spurious. After, `model-test.cpu` and `model-test.error` residuals collapse to ≈ 0 because each did exactly what rate predicted. `Jaeger API.error` residual remains large — throttling pushed errors past the rate model.

8. **Open knobs** (step.1.27 substep 1): model class, baseline-window rule, NaN segment handling, rate-to-metric lag.

### 4.3 D3 — Causality matrix as first-class

1. **Statement.** Every candidate metric pair on every edge is looked up in a **causality registry**. Admitted → contributes `γ · pair_correlation` if `condition` holds. Rejected → contributes 0. The edge's `correlation = max(γ · |r|)` over admitted pairs.
2. **Why.** Causal knowledge today lives in four scattered places: pair-compatibility table, `λ_perim` boost guard, `rate_trigger_kappa` demotion, `_lag_corr` check. D3 collapses all four into one extensible table.
3. **Rule schema.**
   1. Key: `(src_metric_type, dst_metric_type, edge_kind, scope, dst_archetype_class)`.
   2. Value: `{eligible, γ ∈ [0, 1], direction, condition}`.
4. **Key dimensions.**
   1. `edge_kind ∈ {containment, call, same_entity}`.
   2. `scope ∈ {same_service, cross_service}`. `containment` and `same_entity` are always `same_service`; `call` is always `cross_service`.
   3. `dst_archetype_class ∈ {microservice, resource_service, any}` — distinguishes call-edge targets per D5.
5. **Pair contribution.** `γ · pair_correlation` when admitted and condition holds. Otherwise 0.
6. **`pair_correlation` is produced by the three-way classifier** — see §3 step 5.2.3.4.
7. **Default.** Any pair not listed defaults to `eligible = false`.

#### Seed rules

γ values are seed points. They are tuned by the T0–T4 plan below.

Containment edges — service USE × operation RED of the same service:

| src | dst | γ | direction | condition |
|---|---|---|---|---|
| `cpu` | `latency` | 0.9 | src→dst | `cpu` leads dst by ≥ 1 sample AND `cpu` ratio ≥ τ_cpu_high (saturation) |
| `cpu` | `error` | — | — | rejected — `cpu` does not directly cause `error` |
| `availability` (0 < a < 1) | `latency` | 0.6 | src→dst | partial availability |
| `availability` (0 < a < 1) | `error` | 0.2 | src→dst | retries hide most of the error |
| `availability` (= 0) | any RED | — | — | dst silent — handled by D1, not by correlation |

Call edges to a **microservice** callee (`dst_archetype_class = microservice`) — caller operation RED × callee operation RED, cross-service:

| src | dst | γ | direction | condition |
|---|---|---|---|---|
| `error` | `error` | 1.0 | dst → src (callee → caller) | symptom propagates upstream |
| `latency` | `latency` | 1.0 | dst → src | symptom propagates upstream |
| `latency` | `error` | 0.6 | dst → src | slow callee → caller timeout |
| `error` | `latency` | — | — | rejected — caller's `error` does not cause callee's `latency` |

Call edges to a **resource Service** callee (`dst_archetype_class = resource_service`, D5) — caller operation RED × resource Service USE, cross-service. The rule rows are the **same as containment** above, with `src` = caller operation RED and `dst` = resource Service USE:

| src (op RED) | dst (svc USE) | γ | direction | condition |
|---|---|---|---|---|
| `error` / `latency` | `cpu` | 0.9 | dst → src | `cpu` leads src by ≥ 1 sample AND `cpu` ratio ≥ τ_cpu_high |
| `error` / `latency` | `availability` (0 < a < 1) | 0.6 | dst → src | partial availability |
| `error` / `latency` | `availability` (= 0) | 1.0 | dst → src | DB hard down; resource Service still emits `availability` (no inheritance needed) |

Same-entity pairs — cross-metric reasoning inside one node:

| src | dst | γ | direction | condition |
|---|---|---|---|---|
| `error` | `latency` | 0.7 | src→dst | intra-service: error path adds delay (retries, exception/fallback) |
| `latency` | `error` | 0.3 | src→dst | `latency` saturates at timeout |

Trigger pairs:

| src | dst | γ | direction | condition |
|---|---|---|---|---|
| `rate` | any | — | — | rejected — `rate` is removed as a candidate by R1 and as a correlation partner by D2 residualization upstream |
| any | `rate` | — | — | rejected — same |

#### Pipeline placement

```mermaid
flowchart LR
    pre["Pre-correlation<br/>(D2 residualization)"]
    eval["correlation(link)<br/>iterate (c_s, c_d)"]
    reg[("Causality registry<br/>γ, direction, condition")]
    orient["Apply direction<br/>(D4 uses it)"]
    ppr["PPR"]
    verdict["Verdict<br/>+ rc_role per candidate"]

    pre --> eval
    eval -->|lookup| reg
    reg -->|γ, direction, condition| eval
    eval --> orient
    orient --> ppr
    ppr --> verdict
```

#### What D3 retires

1. `λ_perim = 3.0` — superseded by per-rule γ. The boost role is absorbed by D2 residualization + `condition` gates.
2. `_pair_compatible` table — superseded by registry lookup.
3. "USE leads RED" guard in `containment_corr_boost_with_trace` — moves into `direction` + `condition`.
4. `rate_trigger_kappa = 0.15` — candidate side: R1; correlation side: `rate` reject rows + D2 residualization.
5. All four align with step.1.27 substeps 1–2; D3 is the surface those substeps delete code on top of.

#### Open knobs

1. `τ_cpu_high` — saturation threshold, named constant in this design.
2. Step.1.27 substep 3 replaces them with BARO rank statistics ([CMCP §9.3](cross-metric-correlation-problem.md#93-rank-by-how-unusual-with-no-threshold-to-tune)).
3. D3 only requires that the `condition` is a function of the pair's data.

#### Fine-tuning plan for γ

1. Seed γ values are starting points, not the design.
2. Run after D1 + D2 land; both change `pair_correlation` distribution and rule firing pattern.
3. Corpus: labeled datasets in [datasets.yaml](../../code/rca/engine/execution/datasets.yaml) (basic-*, database-*, test_app/*). No secondary corpus.
4. Objective: maximise corpus Avg@3, subject to no `Avg@1` regression on currently-passing cases.
5. Stages:

| stage | what is measured | what is changed | outcome |
|---|---|---|---|
| **T0** Baseline | regression suite with all γ at seed, after D1+D2 land | nothing | per-dataset Avg@1/Avg@3/MRR reference |
| **T1** Rule firing audit | for every rule: how many edges across how many datasets actually hit it | nothing | rules with zero firing flagged; dataset gap recorded for Substep 2 |
| **T2** Per-rule sensitivity sweep | each firing rule: γ ∈ {0.0, 0.25, 0.5, 0.75, 1.0}, others at seed; per-dataset and corpus deltas | one γ at a time | rule × γ → score delta table |
| **T3** Joint refinement on high-impact rules | top-N rules by │delta│ from T2 (N ≈ 4–6); 3-level joint grid | the top-N γ jointly | tuned γ vector |
| **T4** Commit | replace seed γ in the registry with T3 values that pass the acceptance rule | the registry rows | new baseline; T0 re-recorded |

**Acceptance rule.** Adopt a γ change iff corpus Avg@3 strictly improves AND no individual case loses its current `ac_at_1` AND no case loses more than one `ac_at_3` rank.

**Rule-firing audit feeds Substep 2.** A rule with zero corpus firing names a missing dataset.

### 4.4 D4 — Depth bias for deep resource over shallow symptom

1. **Statement.** A post-PPR Verdict pass swaps a shallow `symptom` candidate with a deeper `resource` candidate when they sit on a `call` chain and their score gap is within τ.
2. **Why.** Errors and latency propagate callee → caller and grow upstream ([CMCP §5.2](cross-metric-correlation-problem.md#52-upstream-amplification--the-loudest-symptom-is-a-victim)). Magnitude alone inverts causality.
3. **Mechanism.**
   1. Take the top-K from PPR (seed K = 5).
   2. For every ordered pair `(shallow, deep)` in top-K:
      1. `shallow` is upstream of `deep` on a `call` chain in the Story's subgraph.
      2. `shallow.rc_role = symptom` AND `deep.rc_role = resource`.
      3. `perimeter_score(shallow) − perimeter_score(deep) ≤ τ_depth_bias · perimeter_score(shallow)`.
      4. → swap.
   3. Re-sort top-K.
4. **Seed `τ_depth_bias = 0.6`.** Sized so arango_is_down_new c1s (gap 0.345 / 0.613 ≈ 0.56) passes. Tuned by T0–T4.
5. **Why a finite gap, not unconditional swap.** A large gap means the resource signal is much weaker than the symptom evidence — likely a side-effect, not the cause. τ is tiebreak, not override.
6. **Scope.**
   1. Only along actual `call` chains in the Story's subgraph.
   2. Only (symptom upstream, resource downstream). Two symptoms or two resources untouched.
7. **Interaction with D1.** D1 produces the deep resource candidate. D4 ranks it above the symptom when both surface.
   1. D1 fixes the zero-inflow case (P1, basic-outage).
   2. D4 fixes the close-second case (P2, arango_is_down_new).
8. **Source.** Direction A from [P2 of problems-and-solutions.md](../../obsolete/problems-and-solutions.md#p2-error-emitting-caller-outranks-the-down-dependency).

```plantuml
@startuml
title D4 — depth bias on arango_is_down_new (story-002)
skinparam shadowing false

rectangle "model-test (caller op)\nstep error × many\nrc_role = symptom\nperimeter 0.613" as M
rectangle "arango-test (callee, down)\navailability = 0\nrc_role = resource\nperimeter 0.268" as A

M -[#blue]-> A : call

note bottom of M
  Before D4: rank 1 = model-test (loud symptom)
             rank 2 = arango-test (true root)
  After D4 with seed τ = 0.6:
             gap = 0.345 ≤ τ · 0.613 = 0.368 → swap applied
             rank 1 = arango-test (true root)
end note
@enduml
```

### 4.5 D5 — Resource Service archetypes (call edges treated as containment)

1. **Statement.** A Service with `archetype ∈ {pg, redis, topic, …}` has no Operations. A call edge whose `dst` is such a Service is treated as containment-equivalent: admits `src.RED × dst.USE` pairs, reuses the containment registry rows, orientation `dst → src`.
2. **Why.** R2 alone would forbid `caller_op.RED × db.USE` though the architectural pattern *is* a direct service-to-service dependency.
3. **R2 amendment.** A `resource` metric is RC either (a) on a microservice reached via containment, or (b) on a resource Service reached as the direct call target.
4. **Mechanism.**
   1. Tag each call edge with `dst_archetype_class ∈ {microservice, resource_service}`.
   2. On `dst_archetype_class = resource_service` edges, admit `src.RED × dst.USE` via the containment registry rows (§4.3).
   3. Orientation `dst → src` — resource USE leads caller symptom.
   4. Same condition gates as containment edges of the resource Service (`cpu` leads + saturation, `availability` levels).
   5. The dst Service is the perimeter root. No intermediate Operation.
5. **Existing partial implementation.** Current code applies `λ_perim` on resource-Service call edges with widened RED × USE compatibility ([contracts/entity-contracts.md troubleshooting.edge_weights](../contracts/entity-contracts.md#troubleshootingedge_weights)). D5 makes that informal branch first-class registry rows so the rule survives `λ_perim` retirement.
6. **Interactions.**
   1. **D1**: does not fire on resource Services. They emit `availability` even when down (per [metric_type table](../contracts/entity-contracts.md#metric_type)); no silent operation needs inheritance.
   2. **D2**: USE residualization driver = Σ rate over inbound caller Operations.
   3. **D3**: reuses containment γ values via `dst_archetype_class = resource_service`. No new constants.
   4. **D4**: works unchanged — DB candidate is `resource`, caller is `symptom`, swap fires.
7. **Decisive Verdict metric** for a resource-Service RC: the dst Service's USE metric, `rc_role = resource`.
8. **Scope.** Only when the call edge `dst` has no Operations. A call to a microservice with Operations follows the standard `call`-edge rules (RED × RED).

```mermaid
xychart-beta
    title "D5 — DB cpu leads caller latency by 1 sample; correlation valid on call edge"
    x-axis "sample" 1 --> 12
    y-axis "z-score" 0 --> 6
    bar "correlation_window (samples 5–12)" [0, 0, 0, 0, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3]
    line "db_service.cpu (USE)" [0, 1, 2, 3, 5, 5, 5, 5, 5, 5, 5, 5]
    line "caller_op.latency (RED)" [0, 1, 1, 1, 2, 4, 5, 5, 5, 5, 5, 5]
```

Reading: the DB's `cpu` rises first (sample 5); the caller's `latency` follows by one sample. Under D5 this `RED × USE` pair fires on the `call` edge as if it were a containment edge — the registry rule `(latency, cpu, call, cross_service, resource_service)` matches the containment row in §4.3, with `direction = dst → src`.

```plantuml
@startuml
title D5 — call edge to resource Service is containment-equivalent
skinparam shadowing false

rectangle "caller_op (Operation)\narchetype = microservice\nRED: error ↑, latency ↑\nrc_role = symptom" as O #B3D9FF
rectangle "db_service (Service)\narchetype = pg\nUSE: cpu ↑, availability ↓\nrc_role = resource" as D #FFE0B3

O -[#blue,thickness=2]-> D : call edge\n(dst has no Operations)

note bottom of D
  Registry rule:
    (RED, USE, call, cross_service, resource_service)
    γ same as the matching containment row in §4.3.

  D4 swap (when applicable):
    caller_op is shallow symptom, db_service is deep resource,
    gap ≤ τ_depth_bias · perimeter(caller_op) → swap.
end note
@enduml
```

## 5. Implementation sequencing plan

| # | Action | Algorithm change | Expected dataset outcome | Test |
|---|---|---|---|---|
| 1 | `rc_role` classification + Verdict field | Tag every metric type with `rc_role` at the data-contract layer; surface `rc_role` on every ranked Verdict candidate | Verdict YAML carries `rc_role` per candidate; no ranking change | regression-test.py: existing accuracy unchanged; verdict YAML schema check passes |
| 2 | D2 — residualization + R1 | Residualize per-op RED against per-op `rate`; residualize service USE against Σ per-op `rate`; before `correlation`. R1: `rate` anomalies excluded from teleport vector | Confounded `cpu × error` correlation on `model-test` collapses; `jaeger-api_overload_2_new/c2s` root lifts above floor; basic-* unchanged | regression-test.py: `ac_at_3` lifts on overload datasets; no regression on basic-* / database-* |
| 3 | D1 — down-service operation inheritance | Inject synthetic `error` indicator + service availability score on silent operations of services with `availability` anomaly, before edge weighting | basic-outage: B at rank 1, decisive metric = `availability` | regression-test.py: basic-outage `ac_at_1` + `metric_match` pass; no regression elsewhere |
| 4 | D3 + D5 — causality registry plumbing | Replace inlined `_pair_compatible` table and `λ_perim` boost guard with registry lookup; rules seeded per §4.3 including resource-Service call-edge rows (`dst_archetype_class = resource_service`, D5); γ at seeds | Same outcomes as #1–#3; resource-Service call edges (database-*) continue to surface the DB as the root; rule firing audit dump emitted | regression-test.py: no regression on database-* (DB still at #1); new `rule_firing_audit.csv` shows per-rule coverage — feeds T1 |
| 5 | D4 — depth-bias tiebreak | Post-PPR Verdict pass with `(shallow_symptom, deep_resource, call-chain, gap ≤ τ_depth_bias)` swap. Seed τ = 0.6 | arango_is_down_new c1s/c2s, pg_overload_new c1s/c2s — at least `ac_at_3` on all four; `ac_at_1` on the cases within τ | regression-test.py: `ac_at_1` / `ac_at_3` deltas on the four test_app cases; basic-* / database-* unchanged |
| 6 | T0–T4 γ and τ tuning | Replace seed γ and seed τ with T3 values that pass the acceptance rule | Corpus-wide `Avg@3` strictly improves; no per-case `ac_at_1` regression | T2 sensitivity table + T3 joint-grid output + acceptance-rule check, archived under `tmp-tuning/step.1.26/` |

**Ordering.**

1. `rc_role` first — data-contract change, zero algorithmic effect. Required by every later step.
2. D2 second — changes the `pair_correlation` distribution every later correlation reads.
3. D1 third — fixes zero-inflow topology. D4 cannot rank candidates PPR never produced.
4. D3 + D5 fourth — plumbing. Seeded rules reproduce the residualized current behaviour. `λ_perim` retires here.
5. D4 fifth — rank surgery on top-K.
6. T0–T4 last — measures the final algorithm shape.

D5 has no dedicated step. It is a registry-row set riding on the D3 plumbing change.

## 6. Open issues and cross-links

1. **Step.1.27 interaction.** D2 retires `rate_trigger_kappa`. D3 + D5 retire `λ_perim`, `_pair_compatible`, and the widened-pair branch on resource-Service call edges. `τ_cpu_high` carries into step.1.27 substep 3 for BARO replacement.
2. **D5 vs. existing code.** [contracts/entity-contracts.md troubleshooting.edge_weights](../contracts/entity-contracts.md#troubleshootingedge_weights) already documents resource-Service call edges receiving `λ_perim` with widened RED × USE compatibility. D5 promotes that informal branch to registry rows so the database-* and topic-* samples remain solvable without a hidden code path.
3. **T1 audit feeds Substep 2.** A rule with zero corpus firing names a missing dataset.
4. **`γ ∈ [0, 1]` ceiling.** Attenuates only. If T2 sensitivity shows a real case (e.g. Online Boutique cartservice) needs cpu→latency amplified beyond D2 + condition can deliver, schema widens to `γ ∈ [0, K_max]` — in step.1.27, not here.
5. **Code placement.** `code/rca/engine/orchestrator/causality_registry.py` (new). Residualization integrates into the existing pre-correlation path in `rca_orchestrator.py`. Decided in Substep 3.
6. **`rc_role` storage.** On `MetricType`, derived once at metric ingestion, surfaced on each `VerdictCandidate`. No per-sample storage.

## 7. Dataset coverage and current-engine baseline

Suite: [code/rca/engine/execution/regression-test.py](../../code/rca/engine/execution/regression-test.py). Corpus: [code/rca/engine/execution/datasets.yaml](../../code/rca/engine/execution/datasets.yaml). Baseline captured 2026-05-31 on the unmodified engine (no D1–D5 implementation yet).

1. **Roles.**
   1. **demonstrator** — current engine fails the dataset's accuracy check; the failure is the evidence that the D-statement targets a real problem.
   2. **guard** — current engine passes; the dataset must continue to pass after D1–D5 land.

2. **Coverage.**

   | dataset | covers | role |
   |---|---|---|
   | `basic-errors` | call-edge `error → error` (microservice) | guard |
   | `basic-latency` | call-edge `latency → latency` (microservice) | guard |
   | `basic-outage` | **D1** down-service inheritance | demonstrator |
   | `database-insert-errors` | call-edge `error → error` with DB-client op | guard |
   | `database-dbB-down` | **D5** resource-Service availability = 0 | guard |
   | `database-overload` | **D5** resource-Service cpu saturation | guard |
   | `database-rate` | **D2** rate confounder (dbA saturates, dbB loaded) | demonstrator |
   | `database-overflow` | **D2** slow saturation + queue overflow errors | demonstrator |
   | `database-error-and-latency-relation` | same-entity `error → latency` (fail-fast); downstream rate → 0 | guard |
   | `sample-data-bt` | base BT pipeline | guard |
   | `test_app/arango_is_down_new/c1s` | **D4** loud caller outranks down dependency (real capture) | demonstrator |
   | `test_app/arango_is_down_new/c2s` | **D4** + multi-step depth bias | demonstrator |
   | `test_app/jaeger-api_overload_2_new/c2s` | **D2** rate confounder on real overload | demonstrator |
   | `test_app/pg_overload_new/c1s` | **D4** + multi-story root selection ([P6](../../obsolete/problems-and-solutions.md#p6-multi-story-primary-selection-buries-the-root)) | demonstrator |
   | `test_app/pg_overload_new/c2s` | **D4** depth bias on overloaded DB | demonstrator |

3. **Baseline — unmodified engine.**

   | dataset | ac_at_1 | ac_at_3 | metric_match | top mis-ranked candidate (when FAIL) |
   |---|---|---|---|---|
   | `basic-errors` | ok | ok | ok | — |
   | `basic-latency` | ok | ok | ok | — |
   | `basic-outage` | **FAIL** | ok | **FAIL** | `A.client.client1` / `error` (correct `B` / `availability` at rank 3) |
   | `database-insert-errors` | ok | ok | ok | — |
   | `database-dbB-down` | ok | ok | ok | — |
   | `database-overload` | ok | ok | ok | — |
   | `database-rate` | **FAIL** | ok | **FAIL** | `dbB.cpu` (correct `dbA.cpu` at rank 2) |
   | `database-overflow` | **FAIL** | ok | **FAIL** | `dbB.cpu` (correct `dbA.cpu` at rank 2) |
   | `database-error-and-latency-relation` | ok | ok | ok | — |
   | `sample-data-bt` | ok | ok | ok | — |
   | `test_app/arango_is_down_new/c1s` | **FAIL** | ok | ok | `model-test` caller error (correct `arango-test`/`availability` at rank 2) |
   | `test_app/arango_is_down_new/c2s` | **FAIL** | ok | **FAIL** | `model-test` step error (correct `arango-test`/`availability` at rank 3) |
   | `test_app/jaeger-api_overload_2_new/c2s` | **FAIL** | **FAIL** | ok | `Jaeger API` absent from top-3 (workload root sinks to floor) |
   | `test_app/pg_overload_new/c1s` | **FAIL** | **FAIL** | ok | pg DB absent from primary story (P6 multi-story selection) |
   | `test_app/pg_overload_new/c2s` | **FAIL** | ok | ok | caller microservice outranks pg DB (correct at rank 3) |

4. **Headline.** 8 of 15 fail `ac_at_1`. One D1, two D2 synthetic, five real test_app captures (three D4, one D2 workload, one P6 multi-story).
5. **Why `database-rate` / `database-overflow` fail.** Both DBs fire `cpu` anomalies — dbA at 0.95 (saturated), dbB at 0.60 (loaded). The 5× rate surge inflates every `latency × cpu` correlation on every path. Without D2 residualization, the algorithm cannot separate saturation from load and picks `dbB.cpu`.
6. **Why `database-error-and-latency-relation` passes.** `A.client.SELECT_dbA.error = 1.0`; its call-successor (the dbA Service) has no anomaly. The most-downstream failing node is `SELECT_dbA`. The structural-root rule selects it correctly.
7. **D4 evidence.** `arango_is_down_new/c1s`, `arango_is_down_new/c2s`, `pg_overload_new/c2s` all fail with the loud-caller-vs-quiet-dependency pattern D4 targets. Two of them (`arango c1s`, `pg c2s`) keep the correct RC in top-3 — D4 + threshold τ_depth_bias is the right tool.
8. **P6 (out of scope for step.1.26).** `pg_overload_new/c1s` and `jaeger-api_overload_2_new/c2s` fail because the ground-truth RC is absent from the verdict's primary story (P6 — multi-story selection). Not addressed by D1–D5; tracked in [problems-and-solutions.md §P6](../../obsolete/problems-and-solutions.md#p6-multi-story-primary-selection-buries-the-root).
9. **Short-window note.** `arango_is_down_new/c1s` and `c2s` also trip `correlation_window_sufficient` (samples 6 / 7 < `n_min` = 10). Real-data constraint; tracked as [P3](../../obsolete/problems-and-solutions.md#p3-short-window-makes-lag-correlation-return-a-false-zero); orthogonal to D1–D5.

#### Acceptance criteria for Substep 3

10. **D1.** `basic-outage` lifts to `ac_at_1` + `metric_match` = ok. No regression elsewhere.
11. **D2.** `database-rate`, `database-overflow`, and `test_app/jaeger-api_overload_2_new/c2s` lift to `ac_at_1` = ok. No regression elsewhere.
12. **D3.** Plumbing only — no behavioural change at seed γ. Acceptance: all 15 datasets remain at their current pass/fail state immediately after the plumbing change.
13. **D4.** `test_app/arango_is_down_new/c1s`, `test_app/arango_is_down_new/c2s`, `test_app/pg_overload_new/c2s` lift to `ac_at_1` = ok at seed `τ_depth_bias = 0.6`. No regression elsewhere.
14. **D5.** `database-*` guards continue to pass after `λ_perim` retires.
15. **Out of scope for step.1.26.** `test_app/pg_overload_new/c1s` and `test_app/jaeger-api_overload_2_new/c2s` `ac_at_3` failures remain — they require P6 (multi-story) and possibly P4 (workload-only root) which are outside D1–D5.
