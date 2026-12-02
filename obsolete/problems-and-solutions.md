<!-- TOC -->
* [Problems and Solutions](#problems-and-solutions)
  * [Status register](#status-register)
  * [P1. Down-service operations break the correlation path](#p1-down-service-operations-break-the-correlation-path)
    * [Symptom](#symptom)
    * [Diagnosis](#diagnosis)
    * [Root principle](#root-principle)
    * [Proposed solution — "down-service operation inheritance"](#proposed-solution--down-service-operation-inheritance)
    * [Trade-offs](#trade-offs)
    * [Alternatives considered (not preferred)](#alternatives-considered-not-preferred)
    * [Verification (when implemented)](#verification-when-implemented)
  * [P2. Error-emitting caller outranks the down dependency](#p2-error-emitting-caller-outranks-the-down-dependency)
    * [Symptom](#symptom-1)
    * [Diagnosis](#diagnosis-1)
    * [Candidate directions (no fix designed yet)](#candidate-directions-no-fix-designed-yet)
    * [Status](#status)
  * [P3. Short window makes lag-correlation return a false zero](#p3-short-window-makes-lag-correlation-return-a-false-zero)
    * [Symptom](#symptom-2)
    * [Diagnosis](#diagnosis-2)
    * [Impact](#impact)
    * [Proposed direction (no fix designed yet)](#proposed-direction-no-fix-designed-yet)
    * [Status](#status-1)
  * [P4. Overload root with only `rate` anomalies sinks to the score floor](#p4-overload-root-with-only-rate-anomalies-sinks-to-the-score-floor)
    * [Symptom](#symptom-3)
    * [Diagnosis](#diagnosis-3)
    * [Open question (no fix designed yet)](#open-question-no-fix-designed-yet)
    * [Status](#status-2)
  * [P5. Ground-truth operation_id granularity mismatch across captures](#p5-ground-truth-operation_id-granularity-mismatch-across-captures)
    * [Symptom](#symptom-4)
    * [Diagnosis](#diagnosis-4)
    * [Options (needs user decision)](#options-needs-user-decision)
    * [Status](#status-3)
  * [P6. Multi-story primary selection buries the root](#p6-multi-story-primary-selection-buries-the-root)
    * [Symptom](#symptom-5)
    * [Diagnosis](#diagnosis-5)
    * [Proposed direction (no fix designed yet)](#proposed-direction-no-fix-designed-yet-1)
    * [Status](#status-4)
  * [P7. Unobservable or missing root signal in the capture](#p7-unobservable-or-missing-root-signal-in-the-capture)
    * [Symptom](#symptom-6)
    * [Diagnosis](#diagnosis-6)
    * [Options (needs user decision)](#options-needs-user-decision-1)
    * [Status](#status-5)
* [Management summary (2026-05-29)](#management-summary-2026-05-29)
    * [Outcome](#outcome)
    * [Headline findings](#headline-findings)
    * [Proposal — what should be done](#proposal--what-should-be-done)
<!-- TOC -->

# Problems and Solutions

Living register of RCA-pipeline problems discovered during dataset tuning (step 1.25 substep 3 onward) and their proposed/applied solutions. Each problem keeps its diagnosis, the proposed fix, the trade-offs, and its current status so the fix can be implemented and verified later.

Problems are surfaced by the regression suite ([code/notebooks/execution/regression-test.py](../code/notebooks/execution/regression-test.py)). Reproduce any entry by running that suite and reading the per-dataset check matrix.

## Status register

| ID | Title | Surfaced by | Status |
|----|-------|-------------|--------|
| P1 | Down-service operations break the correlation path | `basic-outage` (`ac_at_1`, `metric_match`) | Proposed |
| P2 | Error-emitting caller outranks the down dependency | `puzzle/arango_is_down_new` c1s/c2s, `pg_overload_new` c1s/c2s (`ac_at_1`) | Proposed |
| P3 | Short window makes lag-correlation return a false zero | `puzzle/celestia_overload_1_new/c1s` (`anomalous_pairs_correlated`) | Proposed |
| P4 | Overload root with only `rate` anomalies sinks to the score floor | `puzzle/celestia_overload_1_new/c2s`, `celestia_overload_2_new/c2s` (`ac_at_1`, `ac_at_3`) | Proposed |
| P5 | Ground-truth operation_id granularity mismatch across captures | `puzzle/celestia_overload_1_new/c2s`, `celestia_overload_2_new/c2s` (`ac_at_1`, `ac_at_3`) | Needs decision |
| P6 | Multi-story primary selection buries the root | `puzzle/pg_overload_new/c1s` (`ac_at_3`) | Proposed |
| P7 | Unobservable or missing root signal in the capture | `puzzle/userdata_is_down_new` c1s (`ac_at_1`, `ac_at_3`), c2s (no verdict) | Needs decision |

Status values: `Proposed` (analysed, fix designed, not implemented) · `In progress` · `Solved` (implemented + verified by the regression suite) · `Deferred` · `Needs decision` (a user/data choice must be made before a fix can be designed).

## P1. Down-service operations break the correlation path

**Surfaced by:** `basic-outage` — fails `ac_at_1` (correct cause at rank 3) and `metric_match`.

### Symptom

When service **B** is down, the verdict ranks an upstream caller operation (`A.client1`) as the root cause instead of service **B**. The ground truth is `service B` / `availability`.

### Diagnosis

When a service is down it emits no spans, so its operations have **no telemetry** in the correlation window — only the service-level `availability` metric carries the signal. The callers of those operations record the failure (their `error` rises to 100 %).

Observed PPR state for `basic-outage` (story-001, BT1):

| edge | kind | weight | reason |
|------|------|--------|--------|
| `A.server1 → A.client1` | call | **1.000** | both `error` stuck-anomalous → `co_anomalous`, corr = 1 |
| `A.client1 → B.server1` | call | **0.000** | `B.server1` silent — no RED to correlate ← broken link |
| `B.server1 → B` | containment | **0.000** | `B.server1` silent — no RED to correlate with `B.availability` ← broken link |
| `B.client1 → B` | containment | 0.000 | same |

Resulting `visits_distribution`: `A.client1 = 0.467`, `A.server1 = 0.252`, `B = 0.243`, B's operation steps = 0.013 (floor).

B receives only its **teleport** mass (`0.310`, from the `availability` anomaly score `0.964`). It gets **no transition inflow**, because the path that should conduct A's mass into B — `A.client1 → B.server1 → B` — is severed at both hops, both for the same reason: `B.server1` has no telemetry. Meanwhile the live `A.server1 → A.client1` transition funnels A.server1's teleport mass into A.client1, so A.client1 wins.

This is not a teleport/score problem (B's availability score is already high). It is a **transition-connectivity** problem: a down service is a hole in the graph that mass cannot flow through.

```plantuml
@startuml
title basic-outage — mass cannot reach B (current behaviour)
left to right direction
skinparam shadowing false
skinparam rectangle {
  BackgroundColor<<live>> #B3D9FF
  BackgroundColor<<dead>> #EEEEEE
  BackgroundColor<<svc>> #FFE0B3
}
rectangle "A.server1\nerror=1.0\nvisits 0.252" as AS <<live>>
rectangle "A.client1\nerror=1.0\nvisits 0.467" as AC <<live>>
rectangle "B.server1\n(silent)\nvisits 0.013" as BS <<dead>>
rectangle "B (service)\navailability=0\nvisits 0.243" as B <<svc>>

AS -[#green]-> AC : call w=1.0
AC -[#red,dashed]-> BS : call w=0 (broken)
BS -[#red,dashed]-> B : containment w=0 (broken)
@enduml
```

### Root principle

When a service is down, the failure signal lives only on the service node (`availability`), while the operations that should conduct caller-mass into that service are silent. The caller's `error` and the callee-service's `availability` drop are causally linked, but no edge connects them because the dead operation sits between and carries no signal.

### Proposed solution — "down-service operation inheritance"

Systematic rule (no per-dataset patching): **an operation whose telemetry is absent during a window in which its owning service has an `availability` anomaly is itself unavailable, and inherits an `error`-family anomaly from that service.**

In the Graph-RCA preparation step (before edge weighting):

1. Identify *down services* = services with an `availability` anomaly in the story.
2. For each operation/step of a down service that is **silent** (all-NaN in the correlation window), register an inherited anomaly on that node:
   - anomaly-indicator series = the service's `availability` anomaly indicator (consumed by the `co_anomalous` Jaccard fallback, see [rca-case-study-basic.md §3.2.5](../docs/root-cause-analysis/rca-case-study-basic.md));
   - node `anomaly_score` = the service's availability score (instead of the floor);
   - add `error` to that node's anomalous-metric-type set.

This reuses the existing `co_anomalous` + containment machinery and repairs both broken hops at once:

- `A.client1.error × B.server1.error(inherited)` → `co_anomalous` → call-edge weight restored;
- `B.server1.error(inherited) × B.availability` → containment RED×USE `co_anomalous` → mass flows operation → service;
- `B.server1` enters the `failing` set, so structural-root detection finds B as the deepest origin.

Mass then routes `A.server1 → A.client1 → B.server1 → B`, concentrating on B's perimeter; B ranks #1.

**Why `error`-family (not `availability`) for the inherited operation signal:** call-edge pair compatibility is RED×RED; modelling the dead operation as *erroring* (every call into it fails) keeps that intact and reads semantically true. The operation → service containment hop is RED×USE, which already supports the boost path.

### Trade-offs

- Synthesizes anomaly state that was not *detected*. Bounded by a strict gate: only silent operations, only under a service that has an actual `availability` anomaly. A partially-degraded service (still emitting) is untouched.
- The inherited score equals the service's availability score, so the dead operation never *outranks* its service — desirable (we want the service flagged, not its phantom operation).

### Alternatives considered (not preferred)

- **Edge redirect:** when a call edge's callee operation is silent, redirect it to the callee *service* with `co_anomalous(caller.RED, service.availability)`. Surgical and synthesis-free, but mutates graph topology conditionally and complicates structural-root chain navigation.
- **Teleport boost for down services:** scale up availability teleport mass so the down service outranks the cascade by teleport alone. Crude tuning knob that does not generalize across cascade depths.

### Verification (when implemented)

`basic-outage` should pass `ac_at_1` (B at rank 1) and `metric_match` (`B.availability`) without regressing the other six datasets in [datasets.yaml](../code/notebooks/execution/datasets.yaml).

## P2. Error-emitting caller outranks the down dependency

**Surfaced by:** `puzzle/arango_is_down_new/c1s` — fails `ac_at_1` (correct cause at rank 2). The puzzle datasets are **real captured production data**, not synthetic samples.

### Symptom

`service.arango-test` is the down backend (ground truth). The verdict ranks the **caller that emits errors** (`service.model-test`) at rank 1 and the actual unavailable dependency (`service.arango-test` / `availability`) at rank 2.

Reported verdict (story-002), ranked by `score`:

| rank | candidate | metric | score | perimeter_score |
|------|-----------|--------|-------|-----------------|
| 1 | `service.model-test` op=client | step `error` | 0.413 | 0.613 |
| 2 | `service.arango-test` | `availability` | 0.268 | 0.268 |
| 3 | `service.model-test` op=server | step `error` | 0.186 | 0.613 |

### Diagnosis

Unlike [P1](#p1-down-service-operations-break-the-correlation-path), mass **does** reach the down service here (arango scores 0.268, not the floor) — it simply loses by a margin to the symptom emitter. Two compounding causes:

1. `arango-test`'s only signal is a single `service.availability` anomaly on a sparsely-connected leaf, so PPR accumulates little transition mass on it.
2. `model-test` fires **multiple** step-level `error` anomalies across business transactions; PPR concentrates mass on it (0.413) and its `perimeter_score` (0.613) is far higher than arango's (0.268).

Net effect is the same family as P1 — *the error-emitting caller is blamed instead of the failed downstream* — but the failure is a **ranking-margin** problem (close second), not a severed-path problem (zero inflow). The pattern recurs across the other `*_is_down` puzzle cases (`userdata`, `celestia`).

**Generalizes to overloaded backends — `pg_overload_new` c1s/c2s:** the failed dependency is the PostgreSQL instance `service.userdata-test-puzzle-1.ix-m5.pg-test.tcsbank.ru` (cpu saturation + availability), and the calling application service `service.userdata-test` outranks it on `availability`/`error`. In c2s the pg DB reaches rank 3 (behind `userdata-test` availability + symptoms), failing `ac_at_1` but passing `ac_at_3` — the same caller-outranks-dependency mechanism, with an overloaded DB rather than a hard-down service. (c1s additionally trips [P6](#p6-multi-story-primary-selection-buries-the-root).)

**Stronger instance — `arango_is_down_new/c2s` (story-001):** the same down service drops to **rank 3**, behind two `service.model-test` step-`error` candidates (scores 0.36, 0.258), with arango's `availability` score at only 0.147. This case also fails `metric_match`: the wrong top candidate carries a step-`error` metric instead of `metric.service.arango-test.availability`. The metric mismatch is a downstream consequence of the same mis-ranking, not an independent defect — fixing the ranking fixes both checks. The depth of the drop (rank 3 vs rank 2 in c1s) scales with how many error steps the caller emits, which a topological depth bias (direction A) handles more robustly than a fixed availability re-weight (direction B).

### Candidate directions (no fix designed yet)

- **A — Topological tie-break / depth bias (preferred):** when an error-emitting caller and an `availability` anomaly on its *downstream dependency* both rank near the top, prefer the deeper unavailable node. Reusable and topological; encodes "follow the call path to the deepest failure." Risk: could misfire when the deep node is a genuine victim rather than the origin.
- **B — Re-weight the availability signal:** treat a `service.availability` anomaly as a near-certain root signal (the dependency is *down*) and let it carry more PPR/perimeter weight than a propagated `error` symptom. More principled per-signal but a tuning knob rather than a structural rule.

User preference: **A** — more topological and reusable. P1's "down-service operation inheritance" fix may also lift this case (it routes caller mass into the down service); confirm whether P1 and P2 are better solved by one shared mechanism before designing either.

### Status

Observed and recorded; fix deferred pending the dataset-by-dataset pass over the `puzzle/` corpus.

## P3. Short window makes lag-correlation return a false zero

**Surfaced by:** `puzzle/celestia_overload_1_new/c1s` — fails `anomalous_pairs_correlated` (2 both-anomalous pairs with zero correlation). Note `ac_at_1` **passes** here (`service.celestia` correctly at rank 1); this is an edge-coverage defect, not a ranking defect.

This is the first concrete pipeline defect caused by the short post-anomaly window, which on real captured data is a fixed constraint (~3–4 post-anomaly points), not a dataset flaw to be widened.

### Symptom

A RED×USE pair whose **both** endpoints fired anomalies records `correlation: 0.0`, `outcome: computed` — e.g. operation `…model-test:puzzle:SERVER.error` × service `metric.service.model-test.cpu`. The regression check `anomalous_pairs_correlated` treats a both-anomalous pair with zero correlation as a real coverage gap, and fails.

### Diagnosis

The pair is evaluated on a containment edge by `containment_corr_boost_with_trace` ([rca_orchestrator.py:716](../code/notebooks/orchestrator/rca_orchestrator.py)), which calls `_lag_corr` ([rca_orchestrator.py:671](../code/notebooks/orchestrator/rca_orchestrator.py)). The chain that produces the false zero:

| step | code | effect on short window (n=8, `n_min`=10) |
|------|------|------------------------------------------|
| 1 | `_lag_corr` loops lags with `if n - lag < n_min: break` | at lag 0, `8 < 10` → breaks immediately; loop body never executes |
| 2 | `_lag_corr` returns the initialized `best_r = 0.0` | a sentinel, indistinguishable from a genuinely computed zero |
| 3 | caller checks `if pd.isna(raw)` — `0.0` is finite | `pearson_blocked = False`, `outcome = "computed"` |
| 4 | `co_anomalous` Jaccard fallback runs only when `pearson_blocked` | fallback **skipped**, so the co-anomalous edge gets weight 0 |

Root principle: `_lag_corr` conflates *"evaluated and found ≈0"* with *"could not evaluate any lag"*. Under the short-window regime every lag is rejected, so it always returns the *could-not-evaluate* case disguised as a real zero — which suppresses the very fallback (`co_anomalous`) that exists for windows where Pearson is inapplicable.

### Impact

No accuracy regression in this dataset (celestia still ranks #1 via other edges), but the edge that should connect the symptom (`error`) to its saturation root (`cpu`) carries zero weight. On a dataset where that edge is load-bearing for routing PPR mass, the same gap would change the verdict.

### Proposed direction (no fix designed yet)

`_lag_corr` should signal *"no lag evaluable"* distinctly from *"correlation ≈ 0"* — e.g. return `NaN`/`None` when no lag clears the sample/variance guards. The caller already routes a non-finite result into `pearson_blocked = True`, so both-anomalous pairs would then correctly fall back to `co_anomalous`. This guard must be revisited together with the broader `n_min` rethink for short windows.

### Status

Observed and recorded; fix deferred.

## P4. Overload root with only `rate` anomalies sinks to the score floor

**Surfaced by:** `puzzle/celestia_overload_1_new/c2s` — full miss (`ac_at_1`, `ac_at_3`). Ground truth is `service.celestia` / `operation.celestia.server`, an overloaded backend.

### Symptom

`service.celestia` (the overloaded root) lands at the **score floor**: `perimeter_score 0.0616`, `service_score 0.002`. The verdict's top-3 are all `service.model-test` candidates with **`rate`** (throughput) metrics and tiny, near-flat scores (0.106 / 0.0708 / 0.0694). celestia is absent from the top-3.

### Diagnosis

In this capture celestia's anomalies are **`rate`-type** (a throughput spike — the natural signature of overload). The same service in the sibling capture `c1s` carries **`error`** anomalies and ranks **#1** for the identical incident. So the difference is the *metric type* of the root signal, not the topology:

- `rate`/workload anomalies appear to carry little PPR mass, so the root never concentrates score;
- a diffuse field of downstream `rate` symptoms on the caller (`model-test`) wins by default, producing a low-confidence, near-uniform verdict.

This is distinct from [P2](#p2-error-emitting-caller-outranks-the-down-dependency) (there the root *does* reach rank 2–3; here it sinks to the floor) and from [P3](#p3-short-window-makes-lag-correlation-return-a-false-zero) (an edge-coverage bug, not ranking).

**Confirmed by `celestia_overload_2_new/c2s`:** same pattern — celestia carries `rate` anomalies and lands at `perimeter_score 0.102` / `service_score 0.0146`, while a `model-test` `error` candidate wins (perimeter 0.509). The winner's metric type varies between captures (`rate` in `_1`, `error` in `_2`), but the root's failure to surface is identical.

### Open question (no fix designed yet)

Should `rate`-type (workload) anomalies be root-eligible signal in overload scenarios, or are they deliberately discounted as workload? If discounted, overload RCA needs a different anchor signal (saturation/latency) to surface the root — otherwise a pure throughput spike on the true root will always lose to its propagated rate symptoms. Decide the intended treatment of `rate` before designing a fix.

### Status

Observed and recorded; fix deferred pending the `rate`-eligibility decision.

## P5. Ground-truth operation_id granularity mismatch across captures

**Surfaced by:** `puzzle/celestia_overload_1_new/c2s` — contributes to its `ac_at_1` / `ac_at_3` miss, independently of [P4](#p4-overload-root-with-only-rate-anomalies-sinks-to-the-score-floor).

### Symptom

The config ground truth names `operation_id: operation.celestia.server`, but that node **does not exist** in the c2s topology. c2s captures operations at per-HTTP-verb granularity:

| capture | celestia operations present | ground truth `operation_id` | matches? |
|---------|-----------------------------|-----------------------------|----------|
| c1s | `operation.celestia.server`, `operation.celestia.client` | `operation.celestia.server` | yes |
| c2s | `operation.celestia.server.http POST`, `operation.celestia.client.HTTP POST` | `operation.celestia.server` | no |

`accuracy()` ([rca_orchestrator.py:1052](../code/notebooks/orchestrator/rca_orchestrator.py)) requires `candidate.operation_id == spec.operation_id` exactly, so c2s can never satisfy the operation match — even if [P4](#p4-overload-root-with-only-rate-anomalies-sinks-to-the-score-floor) were fixed and celestia ranked #1.

### Diagnosis

The two captures of the same incident were labelled with the same config `operation_id` while their topologies use different operation granularity (aggregate vs per-verb). The affected set is any c2s-style capture whose ground truth pins a specific `operation_id`; confirmed in `celestia_overload_2_new/c2s` (same `operation.celestia.server.http POST` vs ground-truth `operation.celestia.server`).

### Options (needs user decision)

- **A — Fix the data:** set the c2s config ground truth to the per-verb id (`operation.celestia.server.http POST`). Surgical, keeps `accuracy()` strict.
- **B — Relax the matcher:** match `operation_id` at service + operation-prefix granularity (so `operation.celestia.server` matches `operation.celestia.server.http POST`). One change covers all captures, but loosens accuracy semantics.

### Status

Needs decision (data fix vs matcher change) before a fix is designed.

## P6. Multi-story primary selection buries the root

**Surfaced by:** `puzzle/pg_overload_new/c1s` — fails `ac_at_3`. Ground truth is the PostgreSQL instance `service.userdata-test-puzzle-1.ix-m5.pg-test.tcsbank.ru`.

### Symptom

The incident produces **two stories**. `accuracy()` is evaluated only on the single primary story (`orch.story`), and the pipeline selected the one that buries the root:

| story | seed signal | ground-truth pg DB rank | would pass `ac_at_3`? |
|-------|-------------|-------------------------|-----------------------|
| story-001 | pg DB `cpu` (the root signal) | rank 3 (`score 0.165`) | yes |
| story-002 (**selected**) | `userdata-test` `latency-90` | absent from top-3 | no |

Because story-002 is the scored primary, the dataset misses `ac_at_3` even though story-001 — seeded by the actual root's saturation signal — ranks the pg DB in the top-3.

### Diagnosis

When an incident fans out into multiple stories, the root may be correctly ranked in one story but not in the one chosen as primary. Accuracy (and the operator-facing verdict) hinge on a story-selection step that is not root-aware: here it favoured the story seeded by a downstream `latency` symptom over the story seeded by the root's `cpu` saturation. Distinct from [P2](#p2-error-emitting-caller-outranks-the-down-dependency)/[P4](#p4-overload-root-with-only-rate-anomalies-sinks-to-the-score-floor), which are *within-story* ranking faults; P6 is a *cross-story* selection fault.

### Proposed direction (no fix designed yet)

Either (a) make primary-story selection prefer the story whose seed/top candidate carries a root-grade signal (saturation/availability) over symptom-seeded stories, or (b) merge per-incident stories before ranking so a single verdict spans all of them. No fix designed; needs the within-story ranking work (P2/P4) settled first, since a better intra-story score also feeds selection.

### Status

Observed and recorded; fix deferred.

## P7. Unobservable or missing root signal in the capture

**Surfaced by:** `puzzle/userdata_is_down_new` — c1s fails `ac_at_1`/`ac_at_3`; c2s produces no verdict at all.

### Symptom

| capture | anomaly input | ground truth `service.arango-test` | result |
|---------|---------------|------------------------------------|--------|
| c1s | 1 anomaly event, on `operation.puzzle-ui.client` only | fires **no** anomaly; absent from the story | verdict ranks unrelated `celestia`/`puzzle-ui` at ~0.15; miss |
| c2s | **no `anomaly_events/` folder** | — | 0 stories, no verdict |

### Diagnosis

In both captures the labelled root (`service.arango-test`) has **no observable signal**. c1s contains a single, unrelated anomaly; c2s contains no anomaly input despite `external_anomalies: true` in its config. RCA cannot rank an entity that emits nothing — this is a data-completeness / labelling problem, not an algorithm fault. (Contrast `arango_is_down_new`, where `arango-test.availability` *does* fire and the entity is rankable — see [P2](#p2-error-emitting-caller-outranks-the-down-dependency).)

### Options (needs user decision)

- Verify the capture: is the arango signal genuinely absent (no metric scraped), or was it dropped during dataset export?
- If the root is truly unobservable in this incident, either re-label the ground truth to an observable proximate cause, or exclude the dataset from the accuracy denominator (it cannot be solved by RCA).
- For c2s specifically: supply the missing `anomaly_events/`, or set `external_anomalies: false` so anomalies are computed internally from probes.

### Status

Needs decision (data verification/relabelling) before any pipeline action.

# Management summary (2026-05-29)

Ran the existing regression suite ([regression-test.py](../code/notebooks/execution/regression-test.py)) over the 9 newly captured **real production** datasets under `data/sample-data/puzzle` (historical path). These are not synthetic samples: they reflect the true operating constraints, chiefly a **short post-anomaly window (~3–4 points)** — fast judgement is required, so widening the window is not an option.

### Outcome

Top-1 accuracy is currently **1/9**; the correct root cause is reached in the top-3 in roughly half the cases. The failures group into three buckets:

| Bucket | Problems | Datasets | Owner |
|--------|----------|----------|-------|
| Ranking logic (pipeline) | P2, P4, P6 | arango ×2, pg ×2, celestia-overload ×2 | Engineering |
| Correlation under short windows (pipeline) | P3 | celestia-overload ×1 (latent in all) | Engineering |
| Data / ground-truth quality | P5, P7 | celestia c2s ×2, userdata ×2 | Data owner |

### Headline findings

1. **The pipeline systematically blames the symptom emitter, not the failed dependency (P2, P4).** When a backend is down or overloaded, its caller emits the loud `error`/`latency` signals and outranks the quiet root (an `availability` drop, or a `rate`/`cpu` saturation that sinks to the score floor). This is the single biggest accuracy driver and recurs across arango, pg, and celestia.
2. **Short real-world windows break a correlation fallback (P3).** With fewer than `n_min` samples the lag-correlation routine returns a false zero instead of deferring to the co-anomalous fallback, silently dropping causal edges. First concrete defect caused by the short-window reality.
3. **A third of the failures are data quality, not algorithm (P5, P7).** Ground-truth operation IDs that do not exist in the capture, a root that emits no signal, and a dataset with no anomaly input at all. These cannot be fixed in code and currently depress the measured score.

### Proposal — what should be done

1. **Decide the data questions first (P5, P7), this week.** They are cheap, they unblock honest measurement, and ~3 of 9 datasets are currently unscorable or mislabelled. Either relabel/repair the captures or exclude them from the accuracy denominator.
2. **Make root-grade signals win over symptoms (P2, P4) — the main engineering investment.** Pursue the topological depth-bias direction (prefer the deeper failed dependency over its error-emitting caller) and decide how `availability`/saturation signals are weighted relative to propagated `error`/`rate`. Validate on arango + pg + celestia together, since one mechanism should lift all of them.
3. **Fix the short-window correlation fallback (P3) and re-examine `n_min`.** Small, well-scoped change: distinguish "no lag evaluable" from "correlation ≈ 0" so the co-anomalous fallback engages; revisit the `n_min` threshold for the 3–4-point regime.
4. **Address cross-story selection (P6) after P2/P4.** Better within-story ranking also feeds primary-story selection, so sequence it last among the ranking items.

Suggested order: **data decisions (P5, P7) → ranking (P2/P4) → short-window correlation (P3) → story selection (P6)**. No code changes have been made; every entry above is observed and recorded only.
