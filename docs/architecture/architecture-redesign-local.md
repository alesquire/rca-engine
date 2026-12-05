# Architecture Redesign — Local (Level 1)

Deliverable of [step.1.30.architecture-refresh.md](../../plan/step.1.30.architecture-refresh.md), Level 1: critical updates implementable without deep architecture change. The Level 2 rethink lives in [architecture-redesign-strategic.md](architecture-redesign-strategic.md). Base design: [rca-design.md](../root-cause-analysis/rca-design.md); current algorithm state: [algorithm-extensions.md](../root-cause-analysis/algorithm-extensions.md).

<!-- TOC -->
* [Architecture Redesign — Local (Level 1)](#architecture-redesign--local-level-1)
  * [1. Gap register](#1-gap-register)
  * [2. Critical updates](#2-critical-updates)
    * [2.1 C1 — Anomaly interval lifecycle](#21-c1--anomaly-interval-lifecycle)
    * [2.2 C2 — Rank-based robust severity](#22-c2--rank-based-robust-severity)
    * [2.3 C3 — Re-entrant incremental pipeline](#23-c3--re-entrant-incremental-pipeline)
    * [2.4 C4 — Knob retirement completion](#24-c4--knob-retirement-completion)
  * [3. G1 implementation plan](#3-g1-implementation-plan)
    * [3.1 Steps](#31-steps)
    * [3.2 Operating constraints](#32-operating-constraints)
    * [3.3 Current-state deltas](#33-current-state-deltas)
    * [3.4 Interval assembly](#34-interval-assembly)
    * [3.5 Lifecycle semantics](#35-lifecycle-semantics)
    * [3.6 recalculate() processing](#36-recalculate-processing)
    * [3.7 Verification gates](#37-verification-gates)
  * [4. Execution order](#4-execution-order)
<!-- TOC -->

## 1. Gap register

1. The pipeline is verdict-correct on the regression corpus (11/15 datasets fully ok — [algorithm-extensions.md §4.2](../root-cause-analysis/algorithm-extensions.md#42-current-state)) but batch-only, point-event based, and hand-tuned.
2. Gaps traced to their current implementation site:

| # | Gap | Where it lives today | Consequence |
|---|---|---|---|
| G1 | Anomaly lifecycle ignored: only `AnomalyRaised` timestamps are consumed; metric states between events and `AnomalyNormalized` are unused | `lifecycle` field exists in the contract ([entity-contracts.md#anomaly-event](../contracts/entity-contracts.md#anomaly-event)) but [`detect_anomalies()`](../../code/rca/engine/orchestrator/rca_orchestrator.py) drops every CLOSE event; probe series used only in the `co_anomalous` Jaccard fallback | Story never shrinks; teleport mass frozen at detection-time severity; recovered entities keep ranking as suspects |
| G2 | Severity normalization brittle across metrics | `1−exp(−ratio/3)` + `ANOM_FLOOR` + `_USE_SIGNIFICANCE` ([rca-design.md §Model parameters](../root-cause-analysis/rca-design.md#model-parameters)) | `ratio` is not comparable across metric families; CPU 1%→3% scores like 60%→99% ([algorithm-extensions.md §3.11](../root-cause-analysis/algorithm-extensions.md#311-baro-nonparametric-robust-scorer)) |
| G3 | Not re-entrant: only total recalculation from scratch | `calculate()` runs load → detect → stories → graph → PPR → verdict as one pass with no persistent state | New samples/events require full recomputation; no realtime operation path (<1 min E2E NFR — [requirements.md §NFR](../requirements.md#non-functional-requirements)) |
| G4 | Magic numbers: skipped [step.1.28](../../plan/step.1.28.heuristics-algorithm-removal.md) / [step.1.29](../../plan/step.1.29.sequential-story-processing.md) left ~15 hand-tuned knobs | Parameter table in [rca-design.md §Model parameters](../root-cause-analysis/rca-design.md#model-parameters); seed γ/τ in [algorithm-extensions.md §3.4/§3.6](../root-cause-analysis/algorithm-extensions.md#34-causality-matrix-registry) | Verdicts hold only where the knobs were tuned; edge-weight arithmetic (`γ · max\|Pearson\|`) is a heuristic proxy for causality |

3. G1–G3 and the knob-retirement half of G4 are resolved at this level; replacing the scoring arithmetic itself is Level 2 ([architecture-redesign-strategic.md](architecture-redesign-strategic.md)).

## 2. Critical updates

### 2.1 C1 — Anomaly interval lifecycle

1. The `AnomalyRaised`/`AnomalyNormalized` pair collapses into one first-class object `AnomalyInterval {metric_id, entity, t_open, t_close?, probe_series}`.
2. `Story.anomalies` becomes a list of intervals; an interval is **open** until its `AnomalyNormalized` arrives or the close detector fires (metric back inside baseline band for `close_grace` ticks — carried from [step.1.29 §Anomaly lifecycle](../../plan/step.1.29.sequential-story-processing.md)).
3. Teleport mass reads the probe series, not the raised-time snapshot: per-entity score at tick `t` = max probe score at `t` across the entity's open intervals.
   1. Reason: this is the "metric state between timestamps" — severity that grows, plateaus, or recovers moves the ranking accordingly.
4. Closed intervals stay in the Story as context with zero teleport mass; they still count for the `co_anomalous` overlap within their `[t_open, t_close)` span.
5. `sim_time` in Story clustering is replaced by interval overlap: $\text{sim}_{time}(I_i, I_j) = \dfrac{|I_i \cap I_j|}{|I_i \cup I_j|}$ with open intervals extending to `t_now`.
   1. Retires `TAU` (600 s decay scale).
6. Story lifecycle:

```plantuml
@startuml
title Anomaly interval and Story lifecycle
state AnomalyInterval {
  [*] --> Open : AnomalyRaised
  Open --> Closed : AnomalyNormalized /\nclose detector
}
state Story {
  [*] --> Active : first interval opens
  Active --> Cooling : all intervals closed
  Cooling --> Active : new interval attaches
  Cooling --> ClosedStory : t_inactive elapsed
  Active --> ClosedStory : MAX_STORY_DURATION
}
@enduml
```

7. Verdict is recomputed on every lifecycle transition: interval open, interval close, Story merge, ChangeEvent attach (mechanism in [C3](#23-c3--re-entrant-incremental-pipeline)).
8. Implementation plan: [§3](#3-g1-implementation-plan).

### 2.2 C2 — Rank-based robust severity

1. The severity curve `1−exp(−ratio/3)` and its cut-offs are replaced by the BARO RobustScorer ([BARO FSE'24](https://arxiv.org/abs/2405.09330); adopted design [algorithm-extensions.md §3.11](../root-cause-analysis/algorithm-extensions.md#311-baro-nonparametric-robust-scorer)).
2. Per metric, on the pre-incident window, fit the median and MAD; per incident sample the robust z is $z_t = \dfrac{x_t - \mathrm{median}(x)}{1.4826 \cdot \mathrm{MAD}(x)}$.
3. The knee's failure modes and the robust scorer's outcome, on identical inputs:

| Case | Healthy behavior | Incident value | Knee `1−exp(−ratio/3)` | Robust z |
|---|---|---|---|---|
| Cross-family inversion | cpu median 35%, spread ±1.5%; error-rate median 0.5%, spread ±0.3% | cpu → 95%; error → 2% | cpu ratio 2.7 → **0.60**; error ratio 4.0 → **0.74** — the trivial error blip outranks the real saturation | cpu z = 40 ≫ error z = 5 — ordering fixed with zero knobs |
| Noisy-metric false positive | rate swings 600–1400 rps (spread ≈ 300) | 1500 rps | ratio 1.5 → **0.39** — real teleport mass for normal jitter | z = 1.7 — indistinguishable from noise |
| Quiet-metric false negative (slow leak) | mem rock-stable 402 ± 2 MB | 480 MB | ratio 1.19 → **0.33** — barely above the 0.28 a perfectly normal metric scores | z = 39 — caught |
| Contaminated baseline (window edge includes incident onset) | latency window `80, 81, 79, 82, 80, 400, 420` ms | 400 ms | mean/std scoring: mean 175, std 152 → move ≈ 1.5σ — muted | median 80, MAD-σ̂ ≈ 1.5 → z ≈ 213 — median/MAD tolerate ≤ 50% contamination |

4. Root of the knee's failures: `ratio = value / baseline_mean` scales with the baseline's magnitude, not with the metric's own variability — near-zero baselines (error rates) explode it, bounded metrics (cpu) cap it, and no single knee constant fixes both families.
5. Cross-metric comparability: teleport mass uses the within-Story **rank** of each entity's max $|z_t|$ — ranks are unitless (BARO itself ranks candidates the same way).
6. Boundary — statistical surprise is not operational significance: on a stable metric, cpu 1%→3% yields a large z yet means nothing operationally; bounded metrics are therefore additionally scored on headroom per [Metric Measurement & Anomaly Treatment — Engineering Reference](<../external-documents/Metric Measurement & Anomaly Treatment — Engineering Reference.md>) (60%→99% consumes 97% of remaining headroom, 1%→3% consumes 2%).
7. Retired knobs: anomaly-score knee, `ANOM_FLOOR` (kept only as PPR teleport smoothing, documented as such), `_USE_SIGNIFICANCE`, `Z_THRESH` fallback.
8. Probe series ([C1](#21-c1--anomaly-interval-lifecycle).3) carry the robust z, so lifecycle and severity share one scale.

### 2.3 C3 — Re-entrant incremental pipeline

1. The orchestrator persists `PipelineState {t_now, open_stories, residual_coefficients, correlation_cache, last_visits_distribution}` between invocations.
2. Every input is a delta against that state; recompute scope depends on the trigger:

| Trigger | State update | Recompute scope |
|---|---|---|
| New metric samples (tick) | Extend correlation windows of open Stories | Correlations of edges inside open Stories only; PPR warm-started from `last_visits_distribution` |
| `AnomalyRaised` | Attach/create Story ([story-builder.md](story-builder.md) clustering is already event-driven) | Edges incident to the new entity; teleport vector; PPR |
| `AnomalyNormalized` / close detector | Close interval; possibly cool Story | Teleport vector; PPR (correlations unchanged) |
| `ChangeEvent` | Attach to Story | Event-node edges only |
| Story merge | Union subgraphs | Edges crossing the former boundary; full PPR of merged Story |

3. Residual models ([algorithm-extensions.md §3.3](../root-cause-analysis/algorithm-extensions.md#33-rate-as-trigger-r1--workload-residualization)) are fitted on the pre-incident window only, so their coefficients are computed once per Story and cached — incremental ticks never refit them.
4. Per-tick cost is bounded by `O(edges of open Stories × window length)`; full-graph work never recurs after Story creation.
5. Correctness gate: for every regression dataset, replaying tick-by-tick through the incremental path must end in the same final Verdict as the batch path ([regression-test.py](../../code/rca/engine/execution/regression-test.py) extended with an equivalence check).
6. The sequential emulation designed in [step.1.29](../../plan/step.1.29.sequential-story-processing.md) is thereby promoted from an experiment to the production execution model; the batch path remains as the cold-start/backfill mode.
7. Verdict publication uses the stability rule from step 1.29: publish when top-1 is unchanged for `STABLE_RUN` consecutive recomputations; republish on change with a supersedes link.

### 2.4 C4 — Knob retirement completion

1. Level 1 completes the already-designed but unimplemented retirement items; this document does not duplicate them:
   1. Short-window lag-correlation NaN — [algorithm-extensions.md §3.9](../root-cause-analysis/algorithm-extensions.md#39-short-window-lag-correlation-nan).
   2. Root-aware multi-story selection — [§3.10](../root-cause-analysis/algorithm-extensions.md#310-root-aware-multi-story-selection).
   3. Auto-calibration of Story-clustering knobs + γ/τ tuning sweep T0–T4 — [§3.12](../root-cause-analysis/algorithm-extensions.md#312-auto-calibrate-story-clustering-knobs).
   4. Avg@5 cross-family acceptance gate wired into the harness — [§3.13](../root-cause-analysis/algorithm-extensions.md#313-avg5-cross-dataset-generalisation-gate).
   5. `λ_perim` retirement after γ verification — [§5 Open items](../root-cause-analysis/algorithm-extensions.md#5-open-items).
2. C4 is a prerequisite for Level 2: the T0–T4 sweep produces the per-candidate feature/outcome corpus that [D4](architecture-redesign-strategic.md#54-d4--learned-parameters) trains on.

## 3. G1 implementation plan

Implements [C1](#21-c1--anomaly-interval-lifecycle) plus the catch-up entry point of [C3](#23-c3--re-entrant-incremental-pipeline) required to consume lifecycle in operation. Starts ahead of C2: teleport keeps the current probe-score scale, so the BARO scorer later replaces the probe values without touching the interfaces introduced here.

### 3.1 Steps

| # | Step | Gate |
|---|---|---|
| 1 | **New dataset `basic-lifecycle`** — a `basic-*`-family scenario whose fault recovers mid-capture; `anomaly_events/` contains paired OPEN and CLOSE events; `config.yaml` carries a `lifecycle` block (recovery time, close time, expected final Story status `COOLING`); registered in [datasets.yaml](../../code/rca/engine/execution/datasets.yaml) as the lifecycle demonstrator | dataset loads; OPEN/CLOSE pairs validate |
| 2 | **Interval assembly + `Story.status`** — pair events into `AnomalyInterval`, add Story states; teleport still reads raised-time scores (pure model change) | full regression green |
| 3 | **CLOSE routing + frozen correlation window + teleport-from-probes** — stop dropping CLOSE events; window ends at `last t_close + close_grace`; teleport reads probe at `t_now` over open intervals | regression green + `basic-lifecycle` lifecycle checks pass |
| 4 | **`OrchestratorState` + `recalculate(t_now)`** — persisted checkpoint, delta ingestion, dirty-Story recompute, verdict history | equivalence + idempotency gates ([§3.7](#37-verification-gates)) |
| 5 | *(optional)* **Interval-overlap `sim_time`** — retires `TAU`; independent of C2 | Avg@5 gate |

1. Every step ships with its notebook section and the [entity-contracts.md](../contracts/entity-contracts.md) update, per project discipline ([algorithm-extensions.md §5.5](../root-cause-analysis/algorithm-extensions.md#5-open-items)).
2. `basic-lifecycle` timeline ([generator](../../code/rca/engine/utils/gen-basic-datasets.py); fault = `basic-latency` spike on `B.server1` + upstream callers, recovering at 22:30):

```mermaid
xychart-beta
    title "B.server1 latency-50: OPEN 15:00, CLOSE 23:30"
    x-axis "minute of capture" 0 --> 30
    y-axis "latency-50 (ms)" 0 --> 180
    bar "anomaly interval (OPEN..CLOSE)" [0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,175,175,175,175,175,175,175,175,175,0,0,0,0,0,0,0]
    line "latency-50" [8,7,8,8,7,8,8,8,7,8,8,7,8,8,8,158,157,158,157,158,158,157,158,8,8,7,8,8,8,7,8]
```

3. Interval and Story states over the same capture:

```mermaid
gantt
    title basic-lifecycle: interval and Story lifecycle
    dateFormat mm:ss
    axisFormat %M:%S
    section Metric
    latency fault (B.server1 + callers) :crit, 15:00, 22:30
    section Interval
    OPEN..CLOSE (6 anomalies)           :active, 15:00, 23:30
    section Story
    ACTIVE                              :15:00, 23:30
    COOLING until capture end           :23:30, 30:00
```

4. The CLOSE timestamp (23:30) trails recovery (22:30) by `CLOSE_CONFIRM = 2` samples — the external engine confirms normality before closing; the interval band in the plot shows this lag.
5. Baseline sanity (verified): today's pipeline drops the 6 CLOSE events and still resolves `B` / `B.server1` at rank 1 — the dataset regresses nothing before substep 2 lands.

### 3.2 Operating constraints

1. Metrics and probes are produced and updated externally; the Orchestrator only reads them ([rca-design.md §Input Assumptions](../root-cause-analysis/rca-design.md#input-assumptions)).
2. Primary mode is `config.external_anomalies: true`: the external engine supplies both `open` and `close` events; the internal detector already emits alternating OPEN/CLOSE per metric ([`_detect_anomaly_events`](../../code/rca/engine/orchestrator/rca_orchestrator.py)) and remains the fallback — one pairing design covers both modes.
3. Two entry points on `RCAOrchestrator`:
   1. `calculate()` — from scratch; existing public contract preserved; becomes the cold-start/backfill path.
   2. `recalculate(t_now)` — catches up all metric, probe, and event changes since the previous invocation, using a persisted checkpoint.

### 3.3 Current-state deltas

| Site | Today | Target |
|---|---|---|
| `detect_anomalies()` | drops `lifecycle=close` events ([rca_orchestrator.py](../../code/rca/engine/orchestrator/rca_orchestrator.py) `detect_anomalies`) | keeps both; CLOSE routed to interval matching, never to clustering |
| Story evidence | flat `List[AnomalyEvent]` | `AnomalyInterval {metric_id, entity, t_open, t_close?, source events}` |
| Story | no lifecycle | `status ∈ {ACTIVE, COOLING, CLOSED}` (state diagram in [C1](#21-c1--anomaly-interval-lifecycle).6) |
| Correlation window | `[first anomaly, config.sample_interval.end_time]` | `[first t_open, min(t_now, last t_close + close_grace)]` |
| Teleport score | `anomaly_score` frozen at raised time | probe value at `t_now` over open intervals; `0` for closed intervals |
| Entry points | `calculate()` only, full StoryBuilder replay | `calculate()` cold start + `recalculate(t_now)` delta path (no `reset()`) |
| Cross-run state | none | `OrchestratorState {t_checkpoint, processed_event_ids, stories with intervals, verdict history}` persisted under the dataset (`state/`) |

### 3.4 Interval assembly

1. Events pair per `metric_id`: an OPEN starts an interval; the next CLOSE on the same `metric_id` sets its `t_close`; a missing CLOSE leaves the interval open (`t_close = None`).
2. A CLOSE with no open interval on its metric is logged to diagnostics and dropped (its OPEN predates the analysis window).
3. Repeated OPEN/CLOSE cycles on one metric produce separate intervals; flap suppression stays in the supplying engine (internal mode: `open_point_count` / `close_point_count`).
4. `AnomalyEvent` stays the unchanged wire contract; `AnomalyInterval` is a derived DTO; `Story` gains `status` and `intervals` — [entity-contracts.md](../contracts/entity-contracts.md) is updated in the same change.

### 3.5 Lifecycle semantics

1. Closing an interval sets its teleport contribution to 0; the interval remains Story context, and `co_anomalous` overlap counts it only inside `[t_open, t_close)`.
2. Story transitions: ACTIVE → COOLING when the last interval closes; COOLING → ACTIVE when a new anomaly attaches; COOLING → CLOSED after `t_inactive`; ACTIVE → CLOSED at `max_story_duration`.
3. Events never attach to a CLOSED Story — a new Story is created; CLOSED Stories keep their final verdict.
4. The correlation window stops growing once the Story leaves ACTIVE, so post-recovery samples cannot dilute the incident correlation.
5. Teleport at `t_now`: per entity, max probe score at `t_now` across its open intervals, floored as today; the severity formula itself is untouched until [C2](#22-c2--rank-based-robust-severity).
6. Synthesised anomalies (down-service inheritance, workload saturation — [algorithm-extensions.md §3.2/§3.7](../root-cause-analysis/algorithm-extensions.md#32-down-service-operation-inheritance)) are stripped and re-derived on every run — the existing idempotency rule carries over unchanged.

### 3.6 recalculate() processing

1. Delta definition: rows with `time > t_checkpoint` in timeseries/probes; anomaly events not in `processed_event_ids` (id-dedupe covers late arrivals within a lateness horizon; the watermark trails `t_checkpoint` by that horizon).
2. PoC reads re-load the files and filter by the checkpoint; the target replaces the file read with an incremental storage query — a configuration change per the future-proofing constraint ([requirements.md §Key Architectural Constraints](../requirements.md#key-architectural-constraints)).
3. Per-input actions:

| Input in delta | Action | Dirty scope |
|---|---|---|
| New metric/probe samples | extend cached frames | every ACTIVE Story (window grows) |
| OPEN event | `StoryBuilder.add_anomaly` — existing online path, no `reset()` | target Story (or new Story) |
| CLOSE event | match to open interval; close it; ACTIVE → COOLING if last | target Story |
| No new input | no-op; verdicts unchanged | none |

4. For every dirty Story: rebuild graph → PPR → verdict; append the verdict to the Story's verdict history with `computed_at = t_now`.
5. Story selection reruns over ACTIVE + COOLING Stories (CLOSED excluded); depth-bias applies to the winner exactly as in `calculate()`.
6. The run ends by advancing `t_checkpoint = t_now` and persisting `OrchestratorState`; a `t_now` earlier than the checkpoint is rejected.

```plantuml
@startuml
title recalculate(t_now) — catch-up flow
start
:load OrchestratorState (t_checkpoint);
:read metric/probe/event deltas (t_checkpoint, t_now];
:apply OPEN events -> intervals + Story routing;
:apply CLOSE events -> close intervals;
:advance Story statuses (COOLING, CLOSED);
if (dirty Stories?) then (yes)
  :graph -> PPR -> verdict per dirty Story;
  :rerun Story selection + depth-bias;
else (no)
  :keep previous verdicts;
endif
:t_checkpoint = t_now; persist state;
stop
@enduml
```

### 3.7 Verification gates

1. **Equivalence**: on every regression dataset, one `calculate()` and a `recalculate` replay (whole range as 1 batch, and per-tick batches) end in the same final verdict — [regression-test.py](../../code/rca/engine/execution/regression-test.py) extended.
2. **Idempotency**: a second `recalculate` with no new input changes nothing (state hash and verdict identical).
3. **Lifecycle**: on `basic-lifecycle`, Stories reach COOLING/CLOSED, the correlation window freezes at `last t_close + close_grace`, and the post-recovery verdict equals the frozen-window verdict.
4. **No regression**: all corpus datasets keep `ac_at_1`/`ac_at_3` ([algorithm-extensions.md §4.2](../root-cause-analysis/algorithm-extensions.md#42-current-state)).

## 4. Execution order

| Order | Item | Depends on | Retires |
|---|---|---|---|
| 1 | C2 rank-based severity | — | severity knee, `ANOM_FLOOR` (as tuned knob), `_USE_SIGNIFICANCE` |
| 2 | C1 interval lifecycle ([§3](#3-g1-implementation-plan) may start first — teleport scale is C2-independent) | C2 (shared probe scale) | `TAU`; point-event Story model |
| 3 | C3 re-entrant pipeline | C1 | batch-only execution; unblocks realtime NFR |
| 4 | C4 knob retirement + tuning sweep | C3 (equivalence gate) | `λ_perim`, hand-set `THETA`/`W_*`, per-rule seed γ |

1. The full trajectory including Level 2 rows is in [architecture-redesign-strategic.md §7](architecture-redesign-strategic.md#7-migration-path).
2. Each row is accepted only through the Avg@5 cross-family gate on the regression corpus ([algorithm-extensions.md §3.13](../root-cause-analysis/algorithm-extensions.md#313-avg5-cross-dataset-generalisation-gate)).
