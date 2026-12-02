# Metrics List & Treatment Rules

> The fixed metric set captured per **Operation** (RED) and per **Service**
> (USE), what each one measures, and how its `anomaly_score` is derived. Also
> resolves three open design questions from
> [step.1.23](../../plan/step.1.23.prepare-metrics-list-and-rules.md): how to
> level CPU/RAM (rise vs headroom), how to express availability, and how RCA
> must treat RED metrics when a service is **down** (empty values). Consistent
> with [rca-design.md → Anomaly event payload](rca-design.md#anomaly-event-payload)
> and the metric roles in
> [cross-metric-correlation-problem.md](cross-metric-correlation-problem.md).

<!-- TOC -->
* [Metrics List & Treatment Rules](#metrics-list--treatment-rules)
  * [1. Scope](#1-scope)
  * [2. Metric model](#2-metric-model)
  * [3. World practice (synthesis)](#3-world-practice-synthesis)
  * [4. Scoring foundation](#4-scoring-foundation)
  * [5. RED metrics (Operation)](#5-red-metrics-operation)
  * [6. USE metrics (Service)](#6-use-metrics-service)
    * [6.1 `error-internal` — exact measurement](#61-error-internal--exact-measurement)
    * [6.2 Database Services — USE is the only signal](#62-database-services--use-is-the-only-signal)
  * [7. CPU/RAM: rise vs headroom — resolved](#7-cpuram-rise-vs-headroom--resolved)
  * [8. Empty values: a down service](#8-empty-values-a-down-service)
  * [9. Contract impact](#9-contract-impact)
<!-- TOC -->

## 1. Scope

Single-metric anomaly detection is an external input
([anomaly detection external](rca-design.md#input-assumptions)).
This document defines **what to capture** and **how a captured deviation
becomes the bounded `anomaly_score`** that Graph RCA consumes — it does not
design a detector. The metric set is deliberately small and fixed (RED+USE);
RCA quality comes from capturing the *right* signals, not more of them
([cross-metric-correlation-problem.md §11](cross-metric-correlation-problem.md#11-capture-and-treatment-improvements)).

## 2. Metric model

Two tiers, one owner each (full contract in
[rca-design.md → Graph Model](rca-design.md#anomaly-event-payload)):

| Tier | Owner entity | Metrics | Causal role |
|---|---|---|---|
| **RED** | Operation (endpoint) | `rate`, `error`, `latency-50/90/95` | `rate` = **trigger**; `error`, `latency` = **symptom** |
| **USE** | Service (process/host) | `cpu`, `mem`, `availability`, `error-internal` | **resource** (may cause a symptom on its *own* service only) |

Roles are defined in
[cross-metric-correlation-problem.md §2](cross-metric-correlation-problem.md#2-the-metric-model);
they gate eligibility as a root cause and are unchanged here.

## 3. World practice (synthesis)

| Source | What they do | Relevance |
|---|---|---|
| **Brendan Gregg — USE method** | Treats **Saturation** (queued, un-serviceable work) as a first-class signal *distinct from* Utilization; averaged utilization hides bursts (CPU caused latency while util "never exceeded 80%"). [usemethod.html](https://www.brendangregg.com/usemethod.html), [ACM Queue](https://queue.acm.org/detail.cfm?id=2413037) | Justifies §7: score CPU/RAM by saturation/headroom, not % rise |
| **Google SRE — golden signals** | Latency, **Traffic** (demand/context), Errors, **Saturation** ("how full", emphasising the most-constrained resource). [SRE book](https://sre.google/sre-book/monitoring-distributed-systems/) | Confirms `rate` is demand/context (trigger), saturation is the resource signal |
| **Grafana / Prometheus — RED** | Percentiles via `histogram_quantile()` (linear in-bucket interpolation; accuracy bounded by bucket width); errors as **% of total traffic**, not raw count. [RED method](https://grafana.com/blog/2018/08/02/the-red-method-how-to-instrument-your-services/), [histograms](https://prometheus.io/docs/practices/histograms/) | Fixes `error` and `latency` capture definitions in §5 |
| **Dynatrace Davis** | Auto-adaptive threshold (7-day 99th-pctl baseline ± IQR fluctuation) and seasonal baseline; a separate **service load-drop** detector treats a significant `rate` fall as its own problem; idle services excluded from RT/failure evaluation. [auto-adaptive](https://docs.dynatrace.com/docs/discover-dynatrace/platform/davis-ai/anomaly-detection/concepts/auto-adaptive-threshold), [service sensitivity](https://docs.dynatrace.com/docs/discover-dynatrace/platform/davis-ai/anomaly-detection/adjust-sensitivity-anomaly-detection/how-to-adjust/adjust-sensitivity-services) | Precedent for §8: a rate drop is a positive signal, not missing data |
| **Datadog Watchdog** | Anomaly monitors (basic / agile / robust seasonal). **No-data policy is query-type dependent**: count-type missing → evaluated as **0** (breaches `>0` rules); gauge/rate-type missing → holds last status unless no-data notification is set. [on_missing_data](https://docs.datadoghq.com/monitors/guide/on_missing_data/) | Direct precedent for the §8 empty-value rule |
| **Linux PSI** | `/proc/pressure/{cpu,memory,io}` and cgroup2 `*.pressure`: `some`/`full` = share of time tasks stalled on a resource — saturation measured directly. [kernel docs](https://docs.kernel.org/accounting/psi.html) | The concrete saturation signal recommended in §7 |
| **BARO** (robust scorer) | Score = `max |x − median| / IQR` over the anomalous window; median/IQR are **outlier-resistant, scale-equivalent, distribution-free** → metrics on different units become directly comparable with no tuned threshold. [arXiv 2405.09330](https://arxiv.org/abs/2405.09330) | Target for the cross-metric-comparable scoring path (§4) |
| **CIRCA** (residual test) | Scores a metric by the standardised residual of its value vs the value its causal **parents predict** (regression on fault-free data); excludes if < 3σ. [arXiv 2206.05871](https://arxiv.org/abs/2206.05871) | The load-conditioned-residual direction for `cpu`/`error` (§7, §9.1 of correlation doc) |
| **kube-state-metrics / cgroup / OTel** | Restarts as a per-container counter (`kube_pod_container_status_restarts_total`); kernel OOM-kill counter (`memory.events.local`); error-log severity standard (`SeverityNumber ≥ 17`). [KSM](https://github.com/kubernetes/kube-state-metrics/blob/main/docs/metrics/workload/pod-metrics.md), [cgroup v2](https://docs.kernel.org/admin-guide/cgroup-v2.html), [OTel logs](https://opentelemetry.io/docs/specs/otel/logs/data-model/) | Exact sources for the three `error-internal` sub-signals (§6.1) |
| **RCA-method gap** | RCAEval's 15 baselines, MicroRCA, CIRCA, BARO, Nezha take **RED + resource only** — none uses restart/OOM/availability as a first-class input. [RCAEval](https://arxiv.org/abs/2412.17015), [MicroRCA](https://inria.hal.science/hal-02441640/file/main.pdf) | `error-internal`/`availability` are this system's own design, not a borrowed formula (§6.1, §8) |
| **PostgreSQL DB monitoring** (Datadog DBM / Prometheus `postgres_exporter` / native `pg_stat_*`) | Monitor a DB instance **as a resource**: connection saturation (`numbackends` ÷ `max_connections`), cache-hit ratio (`blks_hit`/`blks_read`), deadlocks, temp-file spill, replication lag — all from native cumulative-statistics views. [Datadog](https://www.datadoghq.com/blog/postgresql-monitoring/), [postgres_exporter](https://github.com/prometheus-community/postgres_exporter), [PG stats](https://www.postgresql.org/docs/current/monitoring-stats.html) | Source for the DB-USE set (§6.2); connection saturation is the leading signal a DB with no RED needs |

## 4. Scoring foundation

**Implemented default (PoC, unchanged).** Every metric currently maps a
severity ratio to a bounded score
([rca-design.md → Anomaly event payload](rca-design.md#anomaly-event-payload)):

$$\text{anomaly\_score} = \max\!\left(0.05,\; 1 - e^{-\,\text{ratio}/3}\right),\qquad \text{ratio} = \frac{\text{value}}{\text{prediction}}$$

This ratio form is an engineering heuristic (no canonical RCA-paper source);
it degenerates when `prediction → 0` (a down service — §8) and is not
scale-comparable across metrics of different units.

**Recommended target (per metric, behaviour, not yet implemented).** Replace
the ratio with a **robust deviation**: how far the incident value falls
outside the metric's own healthy spread, measured in units of that spread
(median and inter-quartile range; the BARO scorer). Behaviour change: a 1 %→3 %
CPU move barely leaves its band and scores low automatically, while a genuine
saturation leaves the band entirely — **no per-metric tuned constant, and
scores are directly comparable across CPU %, memory bytes and latency ms**.
This is already the direction endorsed in
[cross-metric-correlation-problem.md §9.3](cross-metric-correlation-problem.md#93-rank-by-how-unusual-with-no-threshold-to-tune);
the method is selected empirically in [step 1.24](../../plan/step.1.24.simple-cases-based-tuning.md).

The per-metric rows below state **what each metric's deviation means** under
both the current ratio default and the recommended robust target.

## 5. RED metrics (Operation)

| Metric | What to capture | Anomaly detection → `anomaly_score` |
|---|---|---|
| `rate` | Requests/sec for the operation (successful + failed), per the operation's `metric_id`. | **Trigger** — scored like any metric but then scaled by `RATE_TRIGGER_KAPPA ≈ 0.15` so it never becomes a suspect ([rca-design Model parameters](rca-design.md#model-parameters)). A **drop** in `rate` is *not* demoted — it is a down-service symptom (§8). |
| `error` | **Error fraction** = failed requests / total requests over the bucket (not raw error count — per Grafana/SRE practice), split by class where available (`5xx`, `timeout`, `throttled/429`, `circuit-open`). | Symptom. Ratio default: `value/prediction` of the error fraction. Robust target: deviation of the fraction from its healthy IQR band. Class split makes throttling a first-class signal ([correlation doc §11.3](cross-metric-correlation-problem.md#113-where-the-leverage-is)). |
| `latency-50` | Median request duration (ms), from a histogram via `histogram_quantile`; accuracy bounded by bucket width ([Prometheus histograms](https://prometheus.io/docs/practices/histograms/)). | Symptom. Capture **inclusive** latency now; **span self-time** (exclusive) is the target capture to separate "I am slow" from "my callee is slow" ([correlation doc §11.1](cross-metric-correlation-problem.md#111-better-signals-to-capture-not-the-ones-we-already-have)). |
| `latency-90` | 90th-percentile request duration (ms), same source. | Symptom — primary user-impact percentile; same scoring as `latency-50`. |
| `latency-95` | 95th-percentile request duration (ms), same source. | Symptom — tail latency. New vs the current 50/90 contract — see §9. |

`error`/`latency` propagate **callee → caller**; the root cause is the
**most-downstream** failing operation, not the loudest upstream one
([correlation doc §7 rule 4](cross-metric-correlation-problem.md#7-the-correlation-map)).

## 6. USE metrics (Service)

| Metric | What to capture | Anomaly detection → `anomaly_score` |
|---|---|---|
| `cpu` | CPU **saturation**, not bare utilization: distance-to-limit `1 − used/limit`, plus cgroup `cpu.stat` throttled-time and Linux **PSI** `cpu` stall % where available. | Resource. Score on **headroom consumed** (§7), not % rise. Earns the containment boost only if it *leads* its operations' symptom at positive lag (rung 2, [correlation doc §8](cross-metric-correlation-problem.md#8-how-it-is-solved-today)). |
| `mem` | Memory **pressure**: working-set vs limit, growth slope, PSI `memory` stall %, OOM/`memory.events`. | Resource — same headroom-based scoring and lag gating as `cpu`. |
| `availability` | **Fraction of expected replicas healthy** = `ready_pods / expected_pods` (readiness, not liveness), per Service. Captured as a 0–1 ratio. | Resource. Deviation **below 1.0**; `anomaly_score` rises as the healthy fraction falls (`ratio = expected/observed` for the down direction). `availability → 0` is the down-service anchor (§8). |
| `error-internal` | A family of **three exactly-defined, traffic-independent** sub-signals — `restarts`, `oom_kills`, `log_errors`. Full measurement spec, sources and units in §6.1. | Resource. Each sub-signal scored against its healthy baseline (normally 0); the metric's score = the max across the three. Any `restarts`/`oom_kills` > 0 in a previously-quiet Service is high severity. |

### 6.1 `error-internal` — exact measurement

The phrase "internal error rate" is meaningless until each input is pinned to
a concrete counter, a source, a unit, and a de-duplication rule. Commercial
systems capture these as **separate named signals, independent of request
traffic** (Dynatrace splits *process availability/crash* from *request failure
rate*; Datadog exposes restarts/OOM as Kubernetes-state metrics and internal
errors via Error Tracking for Logs). Notably, **no surveyed academic RCA
method** (RCAEval's 15 baselines, MicroRCA, CIRCA, BARO, Nezha) uses any of
these as a first-class input — RCA input there is RED + resource only. So this
metric is an explicit design decision of this system, not a borrowed formula.

| Sub-signal | Exactly what is measured | Source (canonical) | Unit / baseline |
|---|---|---|---|
| `restarts` | Increase of the per-container restart **counter** over the bucket, summed across the Service's pods: `Σ increase(restarts_total[bucket])`. Counter, so `increase()` handles resets. | k8s [`kube_pod_container_status_restarts_total`](https://github.com/kubernetes/kube-state-metrics/blob/main/docs/metrics/workload/pod-metrics.md) (Datadog mirror `kubernetes_state.container.restarts`; Dynatrace event `PROCESS_UNAVAILABLE` / `PROCESS_GROUP_LOW_INSTANCE_COUNT`, [docs](https://docs.dynatrace.com/docs/platform/davis-ai/root-cause-analysis/concepts/events/event-types/availability-events)) | integer count/bucket; healthy = 0. KSM under-reports very fast crash-loops ([KSM #1568](https://github.com/kubernetes/kube-state-metrics/issues/1568)) → cross-check with `oom_kills`/`waiting_reason=CrashLoopBackOff`. |
| `oom_kills` | Increase of the kernel OOM-kill counter for the Service's own cgroup over the bucket. Use the **cgroup-local** field so an ancestor's OOM is not misattributed. Cross-checked against the container's last-terminated reason. | Kernel [`memory.events.local` → `oom_kill`](https://docs.kernel.org/admin-guide/cgroup-v2.html) (surfaced as `container_oom_events_total`; corroborated by `kube_pod_container_status_last_terminated_reason{reason="OOMKilled"}`, exit 137; Datadog `oom_kill.oom_process.count`) | integer count/bucket; healthy = 0. |
| `log_errors` | Rate of the Service's log records with **severity ≥ ERROR** that are **not attributable to an inbound request** — i.e. the record carries no `TraceId`/`SpanId` of a served request (background workers, schedulers, async consumers, pool/retry exhaustion, recovered panics). Records that *do* carry a request context are already counted by RED `error` and are **excluded here** to prevent double-counting. | Severity predicate = OpenTelemetry [`SeverityNumber ≥ 17`](https://opentelemetry.io/docs/specs/otel/logs/data-model/) (ERROR 17–20, FATAL 21–24) ≡ Syslog severity ≤ 3 ≡ Datadog status ∈ {ERROR, CRITICAL, ALERT, EMERGENCY}, with `error.kind`/`error.stack` present ([Datadog Error Tracking](https://docs.datadoghq.com/logs/error_tracking/backend/)). Pipeline: Loki `rate({svc} | …[bucket])` / Promtail metrics stage / OTel collector. | errors/sec; healthy baseline learned per Service (a noisy WARN-heavy service has baseline > 0 — scored as deviation, like `error`). |

Three precision points the original "buzzword" text omitted:

1. **`log_errors` is not "any error log".** It is severity ≥ ERROR **minus**
   anything correlated to a request span (which RED `error` already owns). The
   trace-context exclusion *is* the design — without it this metric just
   double-counts the symptom tier and corrupts correlation.
2. **"Error severity" is a standard, not a judgement.** OTel `SeverityNumber
   ≥ 17`; no per-team opinion about what an "error" is.
3. **`restarts`/`oom_kills` are integer counts vs a zero baseline**, so they do
   not use the ratio scorer (ratio is undefined at baseline 0). They use the
   robust-deviation path of §4 or a simple "> 0 in a quiet Service ⇒ high
   severity" rule; this is the down-service anchor in §8.

### 6.2 Database Services — USE is the only signal

A **resource Service** — an archetype whose entities have no Operations and emit
no traces (`pg`, `redis`, `oracle`, future `topic`) — writes **no RED**: the
latency / error / rate of DB work is captured on the *caller's* client Operation
([step.1.25 D2/D3](../../plan/step.1.25.database-samples.md)). Consequently the USE
set on the DB Service is the **only first-class signal the DB owns**, and it must
do two jobs the microservice USE set never does alone:

1. **anchor root cause by itself** — a DB-internal fault must be rankable on USE
   alone, since there is no DB-side RED to carry the symptom;
2. **lead the caller's RED** at positive lag so the op→service USE→RED
   correlation channel fires
   ([step.1.25 D5](../../plan/step.1.25.database-samples.md)).

This is why `cpu` + `availability` is too thin for a DB: neither leads the
dominant DB failure modes — connection-pool exhaustion and lock contention.
Industry monitors PostgreSQL as a resource via native `pg_stat_*` views (§3).
The **locked PoC `pg` USE set** ([step.1.25 D6](../../plan/step.1.25.database-samples.md)):

| Metric | What to capture | Anomaly detection → `anomaly_score` |
|---|---|---|
| `cpu` | host CPU saturation / headroom, exactly as §7. | Resource; leads caller latency. Earns the op→service boost when it *leads* (D5). |
| `availability` | up/down of the DB Service from the control plane (not the DB process), as §6/§8. 0–1. | Down-service anchor; `availability → 0` is the down state (§8). |
| `saturation` | **connection-pool saturation** $s = b/B$ (legend below), 0..1 fraction. | Resource. At $s \to 1$ new callers **block/refuse** → caller latency + error rise. The canonical DB saturation signal and the primary USE→RED lead. |

$$s = \frac{b}{B} \in [0,1]$$

— $b$ = `numbackends` (active backends), $B$ = `max_connections`.

KMR encoding for all three (per [step.1.25 D6](../../plan/step.1.25.database-samples.md)):
`entity_type = service`, `operation_kind = null`, `business_transaction_id = null`,
`step_id = null`, `metric_id = {service.entity_id}.{metric_type}`. `saturation`
reuses the existing `MetricType.SATURATION` member — **no new metric type**.

The wider industry set (cache-hit ratio, lock-wait, temp-file spill, deadlocks,
transaction-rollback rate) is documented in
[step.1.25 substep 4](../../plan/step.1.25.database-samples.md) but is **out of the
PoC pg datasets** (user 2026-05-29); revisit only if a later scenario (e.g.
lock-contention) requires a dedicated channel.

## 7. CPU/RAM: rise vs headroom — resolved

**Question (step input):** level CPU/RAM anomaly by **% rise** or **% of
headroom**.

**Resolution: headroom / saturation, not % rise.** A percentage-rise (ratio)
score makes a trivial 1 %→3 % move look identical to a critical 60 %→99 % move
— the same `3×` ratio — yet only the second exhausts the machine. Averaged
utilization additionally hides bursts: CPU can cause latency while average
utilization stays moderate ([Gregg, USE](https://www.brendangregg.com/usemethod.html)).
Therefore CPU/RAM severity is driven by **how far into the unused headroom the
resource went** and by **direct saturation signals** (cgroup throttled-time,
PSI stall %, run-queue / queue depth), which *lead* failures and make the
resource a credible causal anchor. Concretely, for a resource with observed
value $v$ and limit $L$:

$$\text{headroom\_used} = \frac{v}{L}\in[0,1],\qquad \text{severity grows sharply only as } \text{headroom\_used}\to 1$$

with PSI/throttled-time used directly when present (a non-zero stall % is
itself the saturation evidence — no limit needed). This removes the
`_USE_SIGNIFICANCE` ratio cut-off and aligns with
[correlation doc §11.1–§11.2](cross-metric-correlation-problem.md#111-better-signals-to-capture-not-the-ones-we-already-have).
The robust-deviation scorer of §4 makes this automatic: a near-flat
utilization wiggle stays inside its healthy band and scores ≈ 0 regardless of
its *ratio*.

## 8. Empty values: a down service

**Question (step input):** how to treat RED metrics when the microservice is
**down**.

**The actual situation — there is nothing to measure.** A down process does
not emit `rate = 0`, an `error` of `0/0`, or a `null` latency. It emits
**no samples at all**: for the down window the RED series simply *has no data
points*. Three cases must be kept distinct:

| Case | What the series contains | Can anomaly detection run? |
|---|---|---|
| **value = 0** | a real sample whose value is 0 (served, e.g. 0 errors) | yes — normal scoring |
| **value = null** | a sample exists but the figure is undefined (e.g. `error` = 0/0 while still serving) | yes — excluded from correlation, scored as undefined |
| **no sample** (down) | the bucket is empty; the series produced **nothing** | **no** — there is no value to apply a detector to |

The down case is the third. A detector cannot fire on an empty series, and the
collector cannot synthesise a value from a process that is not running. So the
down state can **never** be detected on the RED tier itself. It must be
*inferred* from signals that **keep emitting while the app is dead**.

**Rule — absence is detected, not measured; then a Service event is
synthesised.**

Two independent things still produce data points when the process is gone:

1. **Expected-vs-absent at the collection layer.** The Catalog/topology says
   this entity *should* be producing RED series (it is registered with
   `expected_replicas > 0`); the scrape returned **none** for the window. The
   *expectation* is essential — without the Catalog reference, "down" is
   indistinguishable from "decommissioned / never existed". Precedent:
   Prometheus [`absent_over_time()`](https://prometheus.io/docs/prometheus/latest/querying/functions/)
   (alert when a series is missing for a period), Datadog
   [no-data evaluation](https://docs.datadoghq.com/monitors/guide/on_missing_data/),
   Dynatrace [service load-drop vs the 7-day learned baseline](https://docs.dynatrace.com/docs/discover-dynatrace/platform/davis-ai/anomaly-detection/adjust-sensitivity-anomaly-detection/how-to-adjust/adjust-sensitivity-services).
2. **Control-plane signals that do not come from the dead process.**
   `availability = ready_pods / expected_pods`, `restarts`, `oom_kills`,
   pod-ready ([`kube_pod_status_ready`](https://github.com/kubernetes/kube-state-metrics/blob/main/docs/metrics/workload/pod-metrics.md))
   are emitted by kube-state-metrics / the kubelet / the cgroup — **not** by
   the application — so they still have points and *are* measurable when RED is
   absent.

Therefore the system does **not** impute any number into the RED series. It:

* marks the empty RED bucket as **`no-data`** (a state, not a value) and
  **excludes it from correlation** — a series with no points has no
  correlation anyway; and
* **synthesises a Service-level down anomaly** anchored on the still-emitting
  `availability` / `error-internal` signals. That synthesised event — not the
  absent RED — is what enters the Story and carries the entity's symptom for
  ranking.

```mermaid
flowchart TD
  A["RED series for the window"] --> B{"any samples?"}
  B -- yes --> N["score normally (§5)"]
  B -- "no samples" --> C{"in Catalog with<br/>expected_replicas &gt; 0?"}
  C -- no --> X["DECOMMISSIONED / unknown —<br/>not an incident, ignore"]
  C -- yes --> D{"control-plane says unhealthy?<br/>availability &lt; 1 OR restarts/oom OR<br/>pod not-ready"}
  D -- yes --> DN["DOWN: RED bucket = no-data (excluded);<br/>SYNTHESISE a Service down event on<br/>availability / error-internal — this is the symptom"]
  D -- no --> E["IDLE / low-load: healthy & quiet —<br/>suppress, do not raise (Dynatrace-style)"]
```

Specifics:

1. **There is no `rate → 0` signal to demote or boost.** `RATE_TRIGGER_KAPPA`
   only ever acts on a *present* rate sample (a surge); a down service has no
   rate sample at all, so κ is irrelevant here. The "load-drop" symptom is
   produced by the expected-vs-absent test, not by reading a zero.
2. **No `null`/`0` is written into RED.** The bucket is flagged `no-data`;
   Graph RCA skips it for correlation but the entity is **not** treated as
   symptom-free, because the synthesised Service event is its symptom.
3. **Down vs idle vs decommissioned.** RED absent **+** control-plane unhealthy
   (`availability < 1`, restart/OOM, pod not-ready) ⇒ **down** (synthesise).
   RED absent **+** control-plane fully healthy ⇒ **idle/low-load** ⇒ suppress
   (matches Dynatrace low-load exclusion). RED absent **+** not in the Catalog
   / `expected_replicas = 0` ⇒ **decommissioned** ⇒ ignore (not an incident).
   The Catalog expectation is what makes these three separable.
4. **Causal placement.** The synthesised down event behaves as a normal
   Service symptom: a down callee makes upstream callers error/timeout, so
   callee→caller propagation
   ([correlation doc §7](cross-metric-correlation-problem.md#7-the-correlation-map))
   puts the **down service at the most-downstream failing position** and it
   becomes the root cause via its `availability`/`error-internal` anomaly —
   never exonerated by its absent RED.

## 9. Contract impact

Per Architecture-as-Code, the following changes to
[rca-design.md → Anomaly event payload](rca-design.md#anomaly-event-payload)
follow from this document and are **proposed, pending review** (not yet
applied):

| Item | Current contract | This document |
|---|---|---|
| RED `latency` set | `latency-50`, `latency-90` | add `latency-95` (tail) |
| USE metric set | `cpu`, `mem` | add `availability`, `error-internal` (the latter a family of 3 sub-signals `restarts`/`oom_kills`/`log_errors`, §6.1 — decide whether the DTO carries one `error-internal` or three `metric_type`s) |
| DB (resource Service) USE set | n/a (no DB metrics) | `pg` Service carries `cpu` + `availability` + `saturation` (connection-pool fraction $s=b/B$); USE is the DB's **only** signal — no RED (§6.2) |
| `error` definition | generic value | error **fraction**, class-split where available |
| service down | implicitly numeric | RED bucket carries a **`no-data` state** (not `0`, not `null`); down is a **synthesised Service event** on `availability`/`error-internal`; needs Catalog `expected_replicas` to separate down / idle / decommissioned (§8) |
| CPU/RAM severity | ratio `value/prediction` | headroom/saturation-based (§7) |
| Scorer | `1−e^{−ratio/3}` | robust deviation target (§4), method chosen empirically in step 1.24 |

These edits to `rca-design.md`, `data-model-contract/`, and the anomaly-event
DTO should be made as a follow-up once this list is accepted.
