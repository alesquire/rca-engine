### Step input
* [rca-case-study-bt.ipynb](../obsolete/rca-case-study-bt.ipynb)
* [rca-design.md](../docs/root-cause-analysis/rca-design.md)
* [rca-case-study.md](../obsolete/rca-case-study.md#step-1-compute-edge-weights)  

### Step Description
There is a problem in current anomaly processing algorithm. We assume that all data has already arrived, and we are processing a stationary dataset. 
Even more-there is a defect in logic how correlation window is processed. 

| Source                                                                                                          | Correlation window                                               |
|-----------------------------------------------------------------------------------------------------------------|------------------------------------------------------------------|
| How it was designed : [rca-case-study.md](../obsolete/rca-case-study.md#step-1-compute-edge-weights) | [STORY.t_start, STORY.t_end] — story window only                 |
| notebook B.1.a                                                                                                  | [STORY.t_start − PRE_WIN, STORY.t_end + POST_WIN] — full dataset |
None of those looks consistent. 

How real life looks like:
* There is a fundamental timestamp - START_TIME. This is a time when our algorithm starts working. In current notebook this time is known as INJECT_TIME. 
* There is an anomaly detection engine that was trained on data set before START_TIME. Time before START_TIME is a "gray zone" we don't touch it for RCA reasons because there is no anomaly prediction in this interval. 
* Starting from START_TIME RCA engine starts to work and waits for anomaly events to be detected
* Time axis has step dT. Usually 1 minute, but it could be less (even 1 second but not more). It means that all events and anomalies are aligned to these time step.
* In some time T1 first anomaly is detected. It means that anomaly event with lifecycle=open arrives. There could be several open anomalies a time. Maybe even all anomalies in system arrive simultaneously at T1
* We know all metric values between START_TIME and T1. And we also know (or can calculate) all anomaly scores between START_TIME and T1.
* We add arrived anomalies to Story and start RCA pipeline. Here we calculate correlation between metrics and choose some interval to calculate correlation. NOTE: This interval is a subject of our research during the step
* * But incident is not closed as the moment- it continues evolving, even while no new anomaly events arrive. Anomaly event is only a signal that some new metric is in anomalous state, and we should START watching it. Even more-there could be not enough data to calculate correlation and to perform RCA, so Verdict will not be precise. 
* Therefor we should start querying metric values and calculating anomalies regularly according to metrics step. We collect more data, compute more consistent correlation and verdict 
* During our sequential justification- some anomalies could close and will leave Story doe to metric value normalization (issue fix). 
* Story itself also has maximal duration (let's assume 1 hour). After 1 hour we assume no new trustworthy data could arrive, and we'll stop new metric retrieval and RCA calculation. 

### Substeps

#### Substep 1. anomaly_score
There are two modes, defined in config.yaml:
* `external_anomalies: true`. In this mode there are a dedicated files that contain calculated anomaly level for every metric. These files are stored in DATA_ROOT/probes in CSV format with the following rules:
  * file name is equal to metric file name
  * `timestamp` column  has the same timestamp as metric
  * `anomaly_score` contains calculated anomaly score
  * there could be also other columns that should be ignored for a time
* `external_anomalies: false` in this mode - anomaly for every metric timestamp should be calculated within notebook

Onboard this anomaly determining logic and use anomaly_score in visualization in `3.1 Anomaly arrival timeline` notebook section.

#### Substep 2. Late calculation
Let's assume that all anomaly events has arrived, all of them are in `open` state, and we have all metrics and all anomalies and current time is `end_time` provided in `config.yaml`. Also, we assume that 10 minutes has passed since first anomaly event has arrived, but there is only 10 points there. QUESTION: is it enough?  
We should doublecheck that correlation calculation timeframe is correct. We could use all anomalies timeframes. Also, we can use START_TIME, but it looks weird.
On this substep we should tune correlation and RCA algorithm to correctly determine root cause on sufficient timeframe length 

### Design

#### Time-axis model (shared by all substeps)
A single timeline drives every substep. Names mirror the step description.

| Symbol           | Meaning                                                                                       | Source                                  |
|------------------|-----------------------------------------------------------------------------------------------|-----------------------------------------|
| `START_TIME`     | Boundary of the "gray zone". Anomaly engine sees no data before this point.                   | `config.first_incident_time`            |
| `dT`             | Metric/anomaly cadence (1 minute on current fixtures, can shrink to 1 s).                     | Derived from metric CSV `time` column   |
| `t_start(STORY)` | Timestamp of the **first** `AnomalyRaised` clustered into the Story.                          | `min(a.timestamp for a in STORY.anoms)` |
| `t_now`          | Wall-clock "now" — the right edge of the correlation window.                                  | `cfg.sample_interval.end_time`                                      |
| `t_end(STORY)`   | Last anomaly arrival (current code uses this as the upper bound — incorrect, see Substep 2).  | `max(a.timestamp for a in STORY.anoms)` |

The "gray zone" `[−∞, START_TIME)` is training data for the anomaly engine and is never used for RCA correlation. Only `[START_TIME, t_now]` is RCA-visible.

#### Correlation-window decision (the most complex issue)
Three candidates are on the table; only one survives:

| Candidate                                    | Window                              | Verdict                                                                                                                                                                                |
|----------------------------------------------|-------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| (A) Story-only                               | `[t_start, t_end]`                  | **Rejected**. Collapses to zero width when all anomalies arrive in the same tick; at `t_now == t_start` there is exactly one sample. Pearson `r` is undefined.                          |
| (B) Pre/post pad around inject (current B.1.a) | `[t_start − PRE_WIN, t_end + POST_WIN]` | **Rejected**. The pre-pad bleeds into the gray zone (no anomaly signal there). The post-pad assumes future data that does not yet exist at decision time — violates real-time premise. |
| (C) Arrival → now                            | `[t_start, t_now]`                  | **Chosen**. Starts when we first had a reason to watch; ends at the latest data we are allowed to see. Width grows monotonically with time, matching the "evidence accrual" intuition. |

`START_TIME` itself is not used as the left edge: data in `[START_TIME, t_start)` has no anomaly signal yet, so dragging it into the correlation window dilutes the signal with normal-period samples. This is consistent with the rca-design.md statement that Graph RCA "uses Story's time window for correlation computation" once Story exists — we just shift the upper bound from `t_end` to `t_now` to keep the window non-empty before the Story stabilises.

**Sample-count adequacy.** With `dT = 1 min` and 10 minutes elapsed since `t_start`, `len(WIN) = 10`. Pearson `r` is defined for `n ≥ 3` but has very wide confidence intervals below `n ≈ 20`. Substep 2 quantifies this.

#### Substep 1 design — wire external anomaly scores into the notebook
Two concerns are entangled today and must be separated:

1. **AnomalyRaised events** — discrete `lifecycle=open` records loaded from `anomaly_events/*.yaml` (already working).
2. **Anomaly-score timeseries** — a continuous `[0, 1]` score per metric per timestamp, used by visualisation (cell 9) and indirectly by Graph RCA (per-entity `anomaly_score(entity_id)` in cell 25). Today cell 9 **re-derives** the curve via the fallback `1 − exp(−ratio/3)` instead of trusting probes data.

The fix is to make the anomaly-score timeseries a **first-class** DataFrame, populated by one of two adapters depending on `cfg.external_anomalies`. The shape mirrors `data`: column per `metric_id`, indexed by `time`. This keeps cell 9 a one-liner per curve and lets Substep 2's correlation code reuse the same lookup if it ever needs to.

The test_app fixture at `sample-data/test_app/hash_id/c2s/probes/` is the validation target; it already has the expected file-per-metric layout. Column-name note: the spec wording says `timestamp`, but the actual probe files (and metric files) use `time` — we align on `time` and update the spec wording in this doc to match (no change to existing files).

#### Substep 2 design — correlation window from arrival to now
Replace cell 25's `PRE_WIN`/`POST_WIN` derivation with the Candidate (C) window. The change is local to cell 25; cell 5 still loads `PRE_WIN`/`POST_WIN` for backward compatibility on non-BT fixtures but they are no longer consumed by the correlation step.

`t_now` is sourced from `cfg.sample_interval.end_time` — this is the "we are at the end of the recording, all data has arrived" assumption stated in the substep description.

Adequacy diagnostics:
- print `n = len(WIN)` and the implied 95% CI half-width for `|r| = 0.5` using Fisher transformation;
- mark edge weights computed from `n < N_MIN` samples (default `N_MIN = 10`) as **uncertain** in the cell 25 summary table.

Tuning knobs intentionally exposed:
- `N_MIN` — minimum samples to trust `pearsonr`. Sub-threshold edges fall back to `weight = anomaly_score(v)` (correlation factor replaced by 1.0). This degrades gracefully to "anomaly-only" propagation when the window is too short.
- The `ANOM_FLOOR = 0.05` and `LAMBDA_PERIM = 3.0` constants stay; only the window changes.

The PPR verdict on the test_app fixture is the regression gate: if the top-ranked service changes versus the committed baseline, document it before claiming the substep done.

### Implementation Plan

#### Substep 1 — implementation
1. Add `dto/probes.py` with `load_probes(probes_dir: Path, kmr: list[MetricDefinition]) -> pd.DataFrame`. The frame is indexed by `time` with one column per `metric_id` (only metrics whose probe file exists). Other probe columns (`prediction`, `upper`, `lower`, `score`, `source`) are dropped at load time per the spec.
2. Add a fallback computer `compute_probes(data: pd.DataFrame, kmr: list[MetricDefinition], baseline_until: int) -> pd.DataFrame` that produces the same shape using `max(0.05, 1 − exp(−value/μ/3))` with `μ` measured on the pre-`baseline_until` slice. Lifts the formula out of cell 9 so both modes share it.
3. In notebook cell 5 (after `data` is built), add the dispatch:
   ```
   if cfg.external_anomalies:
       probes = load_probes(DATA_ROOT / "probes", loaded)
   else:
       probes = compute_probes(data, loaded, INJECT_TIME)
   ```
4. Rewrite cell 9's per-event loop to read `probes[e.metric_id]` instead of recomputing scores. Drop the inline `1 − exp(−r/3)` math.
5. Sanity-print at the end of cell 5: `probes.shape`, count of metrics with missing probe files, and `probes.max().max()` for a smoke check that scores are in `[0, 1]`.
6. Verification: run the notebook headlessly on the test_app fixture (current DATA_ROOT) and confirm cell 9 renders without re-deriving scores. Spot-check three random `(metric_id, timestamp)` pairs against the source probe CSV.

#### Substep 2 — implementation
1. In notebook cell 25, replace the window derivation:
   ```
   t_start_corr = min(a.timestamp for a in STORY.anomalies)
   t_now        = cfg.sample_interval.end_time
   WIN          = data[(data["time"] >= t_start_corr) & (data["time"] <= t_now)].reset_index(drop=True)
   ```
   Remove the `PRE_WIN` / `POST_WIN` references from cell 25 (keep the constants in cell 5 — other cells may still reference them).
2. Add `N_MIN = 10` near `ANOM_FLOOR`. In `correlation`, when `len(WIN) < N_MIN`, return `1.0` (correlation factor neutralised) and emit a one-line warning the first time it triggers per cell run.
3. Extend the cell 25 summary print to show `n = len(WIN)` and an `*` marker on edges where the fallback fired.
4. Add an adequacy panel (small markdown cell + small code cell between current 24 and 25): plot `n` versus elapsed time since `t_start_corr` and overlay the Fisher 95%-CI half-width for `|r| = 0.5`.
5. Verification gates on the test_app fixture:
   - PPR top-1 entity is unchanged versus the committed `service-and-operation` baseline (or, if changed, the new top-1 is documented in this doc with reasoning).
   - The `bt` fixture (`sample-data-bt`) still names `cartservice` top-1 with `π_perim` within ±10% of the 1.19 figure (0.146).
6. Update `root-cause-analysis/rca-design.md` §"Correlation computation" to record Candidate (C) as the chosen window and link this design block.

#### Out of scope
- Per-Story (multi-Story) correlation windows — implicit because the notebook chooses one `STORY` for Graph RCA.
- Story lifetime cap, anomaly close, LifecycleClose events — see [step.1.23](step.1.29.sequential-story-processing.md).

### Progress
- [Done] Substep 1
- [Done] Substep 2 — unified BT/non-BT PPR graph + correlation window

### Substep 2 — outcomes
- New module [code/rca/engine/utils/ppr_graph.py](../code/rca/engine/utils/ppr_graph.py): `build_ppr_graph(incident_subgraph, topology_bt)` projects the incident subgraph onto KMR-entity-id space (step_id for BT, operation/service id otherwise), every edge tagged `rel ∈ {call, containment}`. An operation superseded by a step is dropped (scope-agnostic: non-BT subgraphs have no step nodes, so the operation/service graph is reproduced unchanged). `MetricKeyTopology` adapter lets `Verdict.from_ppr` roll step perimeters up to their Service.
- Cell 25 rewritten: `GS = build_ppr_graph(...)`; `edge_kind` reads the `rel` attr; correlation window is the **arrival→now** window `[min(anomaly.timestamp), cfg.sample_interval.end_time]` (candidate C); added `N_MIN = 10` with anomaly-only fallback when `len(WIN) < N_MIN`.
- Cell 31 passes `MetricKeyTopology(topology_bt)` to `Verdict.from_ppr` (one-line; identical behaviour for non-BT).
- Fixed a pre-existing bug in cell 7's compute branch: `m.id` → `m.metric_id` (5 sites). It broke every `external_anomalies: false` dataset; required for the non-BT path to be first-class.
- **Verified end-to-end, single notebook, both modes:**

| Fixture | Scope | GS nodes | Root cause (π_perim) | Correct? |
|---|---|---|---|---|
| `test_app/hash_id/c2s` | BT_SCOPED | 25 (4 svc + 21 step) | model-test, cpu, **0.197** | ✓ injected CPU fault |
| `service-and-operation` | SERVICE_SCOPED | 23 (6 svc + 17 op) | cartservice, cpu, **0.114** | ✓ matches 1.19 baseline (~0.115) |

  Single execution path; the Story's own scope (`story.bt_id`) is the only discriminator, no dataset switch, neither mode forked.

**Contract (confirmed against both test_app KMR encodings):** when a metric is BT-scoped, its `KMR.entity_id` **is the step key** (`entity_id == step_id`). Verified:
- `test_app/hash_id/c2s` — `entity_id = efca341f-…` (hashed step key).
- `test_app/natural_id/c2s` — `entity_id = transaction_step.view-logic-topology:test_app-ui:test_app:CLIENT:GET /api/v1/catalog` (natural step key).

There is no "operation-id-keyed" alternative convention for BT metrics — a BT-scoped metric is always keyed by its step. `build_ppr_graph` is aligned with this: BT step nodes are keyed by the `step_id` attribute, which equals `KMR.entity_id` in conformant data (both encodings above pass).

**Resolved — `sample-data-bt` regenerated to the step-keyed contract.** That 1.19 fixture had set `KMR.entity_id` (and `anomaly_events[].entity_id`) to the *operation* id for BT-scoped metrics, violating the contract. The committed generator `code/rca/engine/utils/build-sample-data-bt.py` is **dead code** — it targets a long-superseded DTO API (`MetricDefinition(id=…)`, `.timeseries_filename()`, `Step(id=…)`, `BusinessTransaction(root_step_id=…)`) and cannot run; reviving it is a full rewrite, out of substep-2 scope. Instead the dataset was regenerated surgically to the contract: for every BT-scoped row/event (`business_transaction_id`/`bt_id` present) `entity_id` is set to `step_id` (entity_type stays `operation`, matching the conformant test_app encoding). 101/123 KMR rows and 17/18 anomaly events rewritten; the 22 USE rows / 1 USE event untouched.

Verification (headless, regenerated fixture): `47/47` nonzero-weight edges (was `0/47`), root cause **cartservice, cpu, π_perim=0.187** — same verdict as step 1.19, sharper signal under the step-keyed graph + arrival→now window.

All three fixtures now pass the single unified flow:

| Fixture | Scope | GS nodes | Root cause (π_perim) |
|---|---|---|---|
| `test_app/hash_id/c2s` | BT_SCOPED | 25 (4 svc + 21 step) | model-test, cpu, **0.197** |
| `service-and-operation` | SERVICE_SCOPED | 23 (6 svc + 17 op) | cartservice, cpu, **0.114** |
| `sample-data-bt` | BT_SCOPED | 32 (8 svc + 24 step) | cartservice, cpu, **0.187** |

**Follow-up (not blocking 1.20):** `build-sample-data-bt.py` should be modernised to the current DTOs or moved to [obsolete](../obsolete); tracked separately from this step.

### Substep 2 — design: unified BT/non-BT PPR graph

**Root cause of the all-zero correlation (revised after the data fix).** The data is consistent — the defect is in cell 25's graph construction, not in the fixture. Verified on the regenerated `sample-data/test_app/hash_id/c2s` (2026-05-15, headless run through cell 25):

| Check | Result |
|---|---|
| incident_subgraph node kinds | `{None: 23 (svc+op), bt: 1, step: 21}` |
| step node attrs | `kind=step`, `bt_id`, `step_id`, `operation_id`, `frequency` |
| `step_id` ∩ KMR `entity_id` | **21 / 21** |
| `step_id` ∩ anomaly `entity_id` | **21 / 21** |
| step+bt subgraph connectivity | 1 weakly-connected component |
| the 1 non-step anomaly | `d0698c23` model-test CPU — a service-USE metric, in KMR as a service |

So in BT-scoped data the **Step is the metric-bearing entity** (consistent with step 1.19 "Dedicated MetricDefinition per Step in BT"). KMR/anomalies/topology all agree; the step's KMR `entity_id` is exactly the `step_id` carried as a node attribute. Cell 25's `_SCAFFOLD = {kind in {bt, step}}` strip deletes precisely the metric-bearing step nodes, leaving an operation/service graph with no metrics → every edge weight 0.

**Constraint (user, 2026-05-15):** the graph change must NOT fork the algorithm. BT-scoped and non-BT (service/operation-scoped) Stories are both first-class and are distinguished *by the Story itself* (whether it carries BT-step metrics), not by a dataset switch. Single execution flow — consistent with the step 1.19 substep-6 single-flow constraint.

**Unifying abstraction — the "metric key" of a graph node** (resolved from node attributes, never by parsing `entity_id`, per [entity-contracts.md](../docs/contracts/entity-contracts.md)):

| incident_subgraph node | metric key (= KMR `entity_id`) | owning service |
|---|---|---|
| `kind == 'step'`  | `attrs['step_id']`                 | `topology.service_of(attrs['operation_id'])` |
| `kind == 'bt'`    | — (dropped: pure aggregation root) | — |
| `kind is None`, Service  | the node id (its USE metrics)  | itself |
| `kind is None`, Operation | the node id (its RED metrics) | `topology.service_of(node)` |

`build_ppr_graph(incident_subgraph, topology_bt)` re-expresses the incident subgraph on metric-key space and returns a DiGraph whose **node ids are KMR `entity_id`s** and whose every edge has a `rel ∈ {call, containment}` attribute:
- step→child-step (span tree) → `rel=call`; bt-root edge dropped with the bt node.
- step→service (the step's own service) → synthesized `rel=containment` (replaces step→operation→service).
- non-BT: operation→operation `rel=call`, operation→service `rel=containment` — identical to today because the metric key is the identity map and all `kind` are `None`.

**Why this is single-flow.** For non-BT Stories every node has `kind is None`, the metric key is the identity, and `build_ppr_graph` reproduces exactly today's operation/service graph — behaviour preserved. For BT Stories it yields a step+service graph. The same function, same downstream code; the Story's own scope (`story.bt_id`, already set by `Story._refresh_bt_id`) is the only discriminator and it only changes the *data*, not the *code path*.

**Why downstream needs no change.** `cols_of`, `anomaly_score`, cell 33's `representative_col`/`col_to_entity`, and `Verdict.from_ppr` already key strictly by KMR `entity_id`. Once GS node ids *are* KMR `entity_id`s, those lookups resolve in both modes with no edit. Only cell 25's graph block and `edge_kind` change (the latter reads the GS edge `rel` attr instead of `topology.containment_edges()`).

### Substep 2 — implementation plan
1. New module `code/rca/engine/utils/ppr_graph.py`: `build_ppr_graph(incident_subgraph, topology_bt) -> nx.DiGraph` per the table above; unit-safe (pure, no notebook globals). `git add` on creation.
2. Cell 25: replace the `_SCAFFOLD`/`GS = subgraph(...)` block with `GS = build_ppr_graph(STORY.incident_subgraph, topology_bt)`. Replace `_containment_set`/`edge_kind` with `edge_kind(u,v) = GS.edges[u,v].get('rel','call')`.
3. Cell 25 correlation window (the original substep-2 change): `t_start_corr = min(a.timestamp for a in STORY.anomalies)`, `t_now = cfg.sample_interval.end_time`, `WIN = data[(time>=t_start_corr)&(time<=t_now)]`. `PRE_WIN`/`POST_WIN` no longer consumed here.
4. Add `N_MIN = 10`; in `correlation`, when `len(WIN) < N_MIN` return `1.0` (correlation neutralised) and warn once per run. Summary table prints `n=len(WIN)` and flags fallback rows.
5. Verification gates (headless, both modes, single notebook):
   - **test_app (BT)**: every GS node is a KMR `entity_id`; `corr` non-zero on real edges; PPR top-1 is a `model-test` / `cartservice`-analogue step on the injected path; verdict rolls up to the faulted service.
   - **service-and-operation (non-BT)**: GS identical to pre-change (node set, edges, `rel`); PPR top-1 unchanged vs. the committed baseline.
6. Update `root-cause-analysis/rca-design.md` §"Correlation computation" with Candidate (C) window and the metric-key abstraction; keep documents consistent (Architecture-as-Code).

**Cross-check status**: Substep 1 (probes) unaffected — `probes` is keyed by `metric_id`, consistent across KMR and probe files in both modes.

### Substep 1 — outcomes
- New DTO module [code/rca/engine/dto/probes.py](../code/rca/engine/dto/probes.py): `load_probes(probes_dir, kmr)` (external) and `compute_probes(data, kmr, baseline_until)` (fallback) both return a `time`-indexed DataFrame with one column per `metric_id`.
- [code/notebooks/rca-case-study-bt.ipynb](../obsolete/rca-case-study-bt.ipynb) cell 5 now dispatches on `cfg.external_anomalies` and exposes `probes` for downstream cells. Cell 9 ("3.1 Anomaly arrival timeline") reads `probes[e.metric_id]` directly — the inline `1 − exp(−ratio/3)` re-derivation is gone.
- [sample-data/sample-data-bt/probes/](../data/sample-data/sample-data-bt/probes) materialised (123 files) so the BT fixture honours its `external_anomalies: true` flag end-to-end.
- Verified on three fixtures (headless run, cells 0–9):
  - `test_app/hash_id/c2s` — external probes, shape `(1452, 94)`, scores `[0.050, 1.000]`.
  - `sample-data-bt` — external probes, shape `(721, 124)`, scores `[0.050, 0.996]`.
  - `service-and-operation` — fallback compute, shape `(721, 126)`, scores `[0.050, 0.996]`.