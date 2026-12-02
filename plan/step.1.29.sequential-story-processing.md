### Step input
* [rca-case-study-bt.ipynb](../obsolete/rca-case-study-bt.ipynb)
* [step.1.20.sequential-story-processing.md](step.1.20.anomaly-score-and-correlation-window.md) — Substeps 1 & 2 outcomes; time-axis model; correlation window Candidate (C)
* [rca-design.md](../docs/root-cause-analysis/rca-design.md)

### Step Description
Emulate a sequential time axis over a stationary dataset. The dataset is fully loaded, but the algorithm may only observe data up to the current tick `t_now`. At each tick the algorithm:
1. Reads new metric values and anomaly scores for all metrics in the Story (`time <= t_now`).
2. Accepts new `AnomalyRaised` (lifecycle=open) events that arrived at this tick.
3. Runs the full RCA pipeline (Story Builder → Graph RCA → Verdict) on the visible slice.
4. Closes anomalies whose metric has returned to normal (metric value within baseline band); removes them from the Story if they close.

The goal is to measure how correlation quality and RCA verdict precision improve as `t_now` advances — and to find the **optimal wait time** (ticks elapsed since first anomaly arrival) at which the verdict first stabilises to the correct root cause.

The time step `dT` is derived from the metric CSV `time` column (typically 1 minute on current fixtures). All events and anomalies are aligned to this grid.

### Design

#### Time-axis model
Carried forward from [step.1.20 §Time-axis model](step.1.20.anomaly-score-and-correlation-window.md):

| Symbol           | Meaning                                                                 | Source                                        |
|------------------|-------------------------------------------------------------------------|-----------------------------------------------|
| `START_TIME`     | Boundary of the gray zone; RCA engine sees no data before this point.  | `config.first_incident_time`                  |
| `dT`             | Metric/anomaly cadence.                                                 | Derived from metric CSV `time` column         |
| `t_start(STORY)` | Timestamp of the first `AnomalyRaised` clustered into the Story.       | `min(a.timestamp for a in STORY.anomalies)`   |
| `t_now`          | Current tick — right edge of the correlation window.                   | Loop variable: `START_TIME + k * dT`          |
| `t_end(STORY)`   | Last anomaly arrival (informational; no longer the window upper bound). | `max(a.timestamp for a in STORY.anomalies)`   |

Correlation window: **Candidate (C)** `[t_start(STORY), t_now]` — established in step 1.20.

#### Sequential simulation loop
The dataset is fully loaded into `data`, `probes`, and `anomaly_events` at startup. The loop restricts visibility by filtering on `time <= t_now`:

```
for t_now in ticks_from(START_TIME, cfg.sample_interval.end_time, dT):
    visible_data    = data[data["time"] <= t_now]
    visible_probes  = probes[probes.index <= t_now]
    visible_anomalies = [a for a in anomaly_events if a.timestamp <= t_now]
    # rebuild Story, run RCA, record verdict
```

This is an emulation — no real streaming. The loop is deterministic and repeatable.

#### Anomaly lifecycle
- **Open**: metric crosses threshold → `AnomalyRaised` event is added to the Story.
- **Close**: metric returns to within the baseline band for `close_grace` consecutive ticks → anomaly is removed from the Story. If the Story becomes empty it is archived.
- `close_grace` is a tunable constant (default: 3 ticks). Prevents premature closure on transient dips.

#### Story lifetime cap
A Story that has been open for more than `MAX_STORY_DURATION` (default: 3600 s = 1 hour) is forcibly closed. No new metric retrieval occurs after closure; the last computed verdict is the final one.

#### Verdict stability metric
At each tick record:
- `n = len(WIN)` (samples in the correlation window)
- `top1_entity`, `top1_score` (PPR rank-1)
- `verdict_correct` (bool — top1 matches ground-truth injected entity)

The **stabilisation tick** is the first `t_now` at which `verdict_correct` remains `True` for `STABLE_RUN` consecutive ticks (default: 3). Report `stabilisation_tick - t_start` as the **time-to-correct-verdict**.

#### Adequacy panel (animated)
Extend the static adequacy panel from step 1.20 Substep 2:
- X-axis: ticks elapsed since `t_start`.
- Left Y-axis: `n` (samples in WIN).
- Right Y-axis: Fisher 95%-CI half-width for `|r| = 0.5`.
- Overlay: `verdict_correct` as background shading (green = correct, red = wrong).
- Mark the stabilisation tick with a vertical dashed line.

#### Multi-Story scope
Today the notebook operates on a single `STORY`. The sequential loop must keep one `WIN` per active Story (all sharing `t_now`). The `data`/`probes` DataFrames are shared; each Story's window is derived independently:

```
WIN[story_id] = data[(data["time"] >= story.t_start) & (data["time"] <= t_now)]
```

No algorithm change is needed — only the loop iterates over active Stories.

### Implementation Plan

1. **Tick iterator** — add `utils/tick_iterator.py`: `ticks(start, end, dt) -> Iterator[int]`. Derives `dt` from the metric CSV if not supplied.

2. **Anomaly close detector** — in `dto/anomaly_events.py` (or a new `utils/anomaly_close.py`): given `visible_probes` and an open anomaly, return `True` if the anomaly score has been below `CLOSE_THRESHOLD` (default: 0.1) for `close_grace` consecutive ticks.

3. **Sequential loop cell** — new notebook cell after current cell 31 (Verdict):
   - Initialise `tick_verdicts = []`.
   - For each `t_now` in the tick iterator, filter `visible_*`, rebuild `STORY` (or update in-place), run cells 25–31 as functions (extract them from cells into `utils/rca_pipeline.py` if needed), append `(t_now, n, top1, correct)` to `tick_verdicts`.
   - Print the stabilisation tick and time-to-correct-verdict.

4. **Animated adequacy panel** — extend the adequacy panel cell to iterate over `tick_verdicts` and render the animated plot described in the design.

5. **Story lifetime cap** — add `MAX_STORY_DURATION = 3600` constant; enforce in the loop.

6. **Verification gates** (both fixtures, headless):
   - `test_app/hash_id/c2s` (BT): stabilisation tick reported; final verdict matches `model-test` / CPU.
   - `service-and-operation` (non-BT): final verdict matches `cartservice` / CPU; `π_perim` within ±10% of 0.114.
   - Adequacy panel renders without error; Fisher CI narrows monotonically as `n` grows.

### Out of scope
- Real-time streaming (network I/O, Kafka, gRPC) — this step is simulation only.
- Multi-fault / multi-Story Story merging — Story Builder logic unchanged.
- Anomaly detection retraining — the baseline model is fixed at `START_TIME`.

### Progress
- [ ] Substep 3 — sequential simulation loop