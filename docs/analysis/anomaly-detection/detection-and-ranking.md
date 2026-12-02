# Detection and Ranking in Real Cases

<!-- TOC -->
* [Detection and Ranking in Real Cases](#detection-and-ranking-in-real-cases)
  * [Context](#context)
  * [1. Key Metric Behavioral Catalog](#1-key-metric-behavioral-catalog)
    * [Metric Shapes](#metric-shapes)
    * [Findings from AIOps Research](#findings-from-aiops-research)
      * [Conclusions — updates to detection approach](#conclusions--updates-to-detection-approach)
    * [Detection Strategy](#detection-strategy)
  * [How Datadog and Dynatrace Solve It](#how-datadog-and-dynatrace-solve-it)
    * [Datadog Watchdog](#datadog-watchdog)
    * [Dynatrace Davis AI](#dynatrace-davis-ai)
    * [Comparison: Them vs Us](#comparison-them-vs-us)
  * [2. Anomaly Score Normalization](#2-anomaly-score-normalization)
    * [Approach Selection](#approach-selection)
    * [Normalization Functions](#normalization-functions)
    * [Direction Rules](#direction-rules)
    * [No-Baseline Fallback](#no-baseline-fallback)
    * [Debouncing — Temporal Confirmation](#debouncing--temporal-confirmation)
<!-- TOC -->

## Context

[anomaly-detection.md](anomaly-detection.md) designed anomaly detection on synthetic series. This document applies it to real service metrics — how they actually behave and what detection mode each needs.

Sources: [architecture.md §4.3](../../architecture/architecture.md), [story-builder.md §3.2](../../architecture/story-builder.md).

## 1. Key Metric Behavioral Catalog

| Metric | Range | Dir | Noise | Threshold | Baseline | Core problem |
|---|---|---|---|---|---|---|
| request_rate | [0,∞) | BOTH | Med | Dynamic | Yes | Dip=upstream fail, Peak=retry storm |
| error_rate | [0,1] | UP | Low | Static | No | Near-zero baseline → z-score useless |
| p95_latency | [0,∞) | UP | High | Dyn+Static | Yes | Single GC spikes vs sustained incident |
| cpu_util | [0,1] | UP | Med | Static+Dyn | Possible | Brief spikes benign, sustained >85% real |
| memory_util | [0,1] | UP | V.low | Static | No | Leak trend invisible to threshold |
| saturation | [0,1] | UP | Low | Static | No | 0→100% in seconds, death spiral |
| consumer_lag | [0,∞) | UP | Med | Dynamic | Yes | Batch spike (normal) vs monotonic growth (incident) |
| log_error_count | [0,∞) | UP | Low | Static | No | Same as error_rate |
| availability | [0,1] | DOWN | V.low | Static | No | Event, not time-series |

### Metric Shapes

Each metric below shows normal behavior and incident signature. Metric shape determines which detection algorithm applies.

**request_rate** — strong daily seasonality. Dip = upstream outage. Peak = retry storm. Both anomalies, same incident.

```mermaid
xychart-beta
    title "request_rate — seasonality + incident (dip then peak)"
    x-axis "Hour" [10,11,12,13,14,15,16,17,18]
    y-axis "req/s" 0 --> 2500
    line "actual" [1000,1050,950,1000,200,2200,1100,900,700]
    line "baseline" [1000,1050,950,1000,1050,1100,1000,900,700]
```

**error_rate** — near-zero, step-function jump. z-score from 0.003→0.005 is meaningless. Only static threshold works.

```mermaid
xychart-beta
    title "error_rate — step function at T=5"
    x-axis "Min" [0,1,2,3,4,5,6,7,8,9,10,11,12,13,14]
    y-axis "ratio" 0 --> 0.6
    line "actual" [0.003,0.002,0.004,0.002,0.003,0.45,0.48,0.50,0.47,0.49,0.50,0.48,0.005,0.003,0.002]
    line "threshold" [0.05,0.05,0.05,0.05,0.05,0.05,0.05,0.05,0.05,0.05,0.05,0.05,0.05,0.05,0.05]
```

**p95_latency** — seasonal + noisy. GC spike at 11:00 (single point, benign). Incident at 14:00 (sustained 3h). Both produce high z-score — only duration distinguishes them.

```mermaid
xychart-beta
    title "p95_latency — GC spike vs real incident"
    x-axis "Hour" [8,9,10,11,12,13,14,15,16,17,18,19,20]
    y-axis "ms" 0 --> 2500
    line "actual" [80,150,200,450,210,190,1800,2100,1900,250,180,120,90]
    line "baseline" [80,140,190,200,210,200,210,200,190,170,140,110,90]
```

**memory_util** — flat or sawtooth. Leak: monotonic climb →95% → OOM kill → restart → repeat. Static threshold fires at ~110h, but trend is visible from ~20h. Needs **slope detection**, not threshold.

```mermaid
xychart-beta
    title "memory_util — leak sawtooth (OOM + restart)"
    x-axis "Hours" [0,20,40,60,80,100,110,115,118,120,121,140,160,180,200,220,235,240,241]
    y-axis "%" 0 --> 100
    line "actual" [30,40,50,60,70,82,88,92,95,30,31,41,51,61,71,81,91,95,30]
    line "threshold" [90,90,90,90,90,90,90,90,90,90,90,90,90,90,90,90,90,90,90]
```

**saturation** — binary: works or death spiral. 0→100% in 8 seconds during connection leak. Detection window must be <10s.

```mermaid
xychart-beta
    title "saturation — pool exhaustion in seconds"
    x-axis "Sec" [0,2,4,6,8,10,12,14,16,18,20]
    y-axis "%" 0 --> 100
    line "saturation" [20,22,35,55,80,100,100,100,100,100,100]
```

**consumer_lag** — batch spikes (normal, returns to zero) vs monotonic growth (incident, never decreases). Identical values at a point in time — only **trend** distinguishes them.

```mermaid
xychart-beta
    title "consumer_lag — batch spikes vs monotonic growth"
    x-axis "Min" [0,5,10,15,20,25,30,35,40,45,50,55,60]
    y-axis "msgs" 0 --> 60000
    line "normal" [100,8000,500,200,9000,400,150,7500,300,200,8500,600,100]
    line "incident" [100,5000,9800,14500,19500,24000,29000,34000,39000,44000,49000,54000,59000]
```

**cpu_util, log_error_count, availability** — shapes follow the same patterns as error_rate (near-zero burst) or cpu (threshold + noise). Omitted — see summary table.

### Findings from AIOps Research

Research on microservice anomaly detection benchmarks — [AIOps Challenge 2020](https://github.com/NetManAIOps/AIOps-Challenge-2020-Data) (26 services, 72 faults), [AnoMod](https://arxiv.org/abs/2601.22881) (41 services, 24 scenarios), [RCAEval](https://arxiv.org/html/2412.17015v5), [MicroServo](https://arxiv.org/html/2407.14532v1) — produced concrete findings that affect our detection design.

**1. CPU/memory faults are easy; network faults are hard.**
CPU stress: TimesNet F1=0.95. Pod failures: F1=0.98. Network delay: best RCA (BARO) achieved only AC@1=0.47; packet loss: CausalRCA AC@1=0.03, MicroCause=0.00 ([RCAEval](https://arxiv.org/html/2412.17015v5)). Network faults produce subtle, distributed latency changes without clear single-metric spikes — our p95_latency detection must handle this.

**2. No single data modality catches all fault types.**
"Network and stress faults are not reflected in logs; pod faults are not apparent in metrics" ([MicroServo](https://arxiv.org/html/2407.14532v1)). For our system: metrics alone miss pod/instance failures (need availability events), and logs alone miss stress faults (need USE metrics). Confirms our multi-metric approach.

**3. Metric-based RCA ≈ trace-based RCA.**
BARO (metrics only): Avg@5=0.80. TraceRCA (traces only): Avg@5=0.77 ([RCAEval](https://arxiv.org/html/2412.17015v5)). Metrics are nearly as good as traces for root cause localization. Multi-source slightly better (0.81). This validates our metric-first approach from [rca-design.md](../../root-cause-analysis/rca-design.md).

**4. BARO's RobustScorer uses median+IQR instead of mean+stddev.**
Key insight: median and IQR are resistant to outliers, making scoring robust to imprecise anomaly detection timing ([BARO, FSE'24](https://dl.acm.org/doi/10.1145/3660805)). Our current z-score approach uses mean+stddev from [anomaly-detection.md](anomaly-detection.md). **Implication:** for anomaly ranking (not detection), we should consider IQR-based scoring as a more robust alternative.

**5. EVT (Extreme Value Theory) for automatic threshold selection.**
One approach fits a Generalized Pareto Distribution (GPD) to the tail of anomaly scores to derive thresholds automatically ([patent](https://patents.google.com/patent/US20230368054A1/en), [SIGKDD'17](https://dl.acm.org/doi/10.1145/3097983.3098144)). POT (Peak Over Threshold) formula: `z_q = t + (σ/ξ) × ((q·n/Nt)^(-ξ) − 1)` where q = target false-positive rate. **Implication:** for our static-threshold metrics (error_rate, saturation, log_error_count), EVT can replace hand-picked thresholds with statistically derived ones — but requires ≥50 exceedance points, so only works after sufficient history.

**6. AIOps 2020 metric layers map to our catalog.**
Data structure ([RCA survey, Table 2](https://arxiv.org/html/2408.00803v1)):

| AIOps layer | Their metrics | Our mapping |
|---|---|---|
| App | QPS, RT, tp99, log_error_count | request_rate, p95_latency, log_error_count |
| Container | cpu_usage, memory_util, disk_io_util, network_in/out | cpu_util, memory_util, saturation |
| Database | connection_count, queue_length, slow_query_count | saturation, p95_latency |
| Kafka | consumer_lag, message_backlog | consumer_lag |

Validates our metric catalog completeness. Gap: they don't track error_rate as a ratio or availability — both of which we need.

#### Conclusions — updates to detection approach

| Finding | Impact | Action |
|---|---|---|
| Network faults hard to detect | p95_latency distributed changes across services | Story builder correlation is essential — single-metric detection insufficient |
| No single modality catches all faults | Instance failure invisible to metrics | availability event detection is mandatory, not optional |
| Median+IQR more robust than mean+stddev | z-score can be skewed by outliers | **Consider IQR-based scoring** for anomaly ranking (substep 1.14.4) |
| EVT auto-selects thresholds | Hand-picked thresholds (>5%, >85%) are arbitrary | **Consider EVT/POT** for static-threshold metrics after sufficient history |
| Metric-based RCA ≈ trace-based | Metrics are sufficient for initial detection | Confirms our metric-first pipeline; traces add marginal improvement |

**New algorithm candidate: IQR-based robust scoring.** For anomaly normalization (substep 1.14.4), instead of converting z-score to [0,1] via sigmoid, consider: `score = (value − median) / IQR`. This is what BARO (best-performing RCA, FSE'24 Best Artifact Award) uses. Advantages: no assumption of normality, resistant to outliers and imprecise detection timing.

**New algorithm candidate: EVT/POT for static thresholds.** For metrics where we currently use hand-picked thresholds (error_rate >5%, cpu >85%), EVT can derive thresholds from data with a controlled false-positive rate q. Formula: fit GPD to exceedances above a high quantile, compute `z_q` for desired q. Requires ≥50 exceedance points — applicable only after baseline history accumulates. Not applicable to near-zero metrics (error_rate in normal state has no exceedances to fit).

### Detection Strategy

Three detection classes emerge from metric behavior:

```plantuml
@startuml
skinparam rectangleBorderColor #555
skinparam rectangleBackgroundColor #FAFAFA

rectangle "Detection Classes" {
  rectangle "Class 1: Seasonal\n(Dynamic baseline)" as C1 #E8F5E9 {
    card "request_rate" as RR
    card "p95_latency" as LAT
    card "cpu_util" as CPU
    card "consumer_lag" as CL
  }

  rectangle "Class 2: Near-Zero/Binary\n(Static threshold)" as C2 #FFF3E0 {
    card "error_rate" as ER
    card "saturation" as SAT
    card "log_error_count" as LEC
    card "availability" as AVL
  }

  rectangle "Class 3: Drift\n(Trend/slope detection)" as C3 #E3F2FD {
    card "memory_util" as MEM
    card "consumer_lag " as CL2
  }
}

note bottom of C1: SARIMA / Holt-Winters / Prophet\nfrom anomaly-detection.md
note bottom of C2: Bypass baseline pipeline.\nThreshold comparison only.
note bottom of C3: New detection mode.\nNot covered by anomaly-detection.md.
@enduml
```

| Metric | Mode | Static threshold | Dynamic | Trend |
|---|---|---|---|---|
| request_rate | DYNAMIC | — | z>3 both dirs | — |
| error_rate | STATIC | >5% | — | — |
| p95_latency | STATIC+DYNAMIC | >SLO (2000ms) | z>3 up | — |
| cpu_util | STATIC+DYNAMIC | >85% sustained | z>3 up | — |
| memory_util | STATIC+TREND | >90% | — | slope>0.5%/h over 1h |
| saturation | STATIC | >80% | — | — |
| consumer_lag | DYNAMIC+TREND | — | z>3 up | d(lag)/dt>0 over 5min |
| log_error_count | STATIC | >50/min | — | — |
| availability | STATIC (event) | <1.0 / <quorum | — | — |

Decision logic:

```plantuml
@startuml
start
:Key Metric;
if (Baseline learnable?\n(seasonal, not near-zero)) then (yes)
  if (Hard bound meaningful?\n(SLO, capacity limit)) then (yes)
    :STATIC + DYNAMIC;
    stop
  else (no)
    :DYNAMIC;
    stop
  endif
else (no)
  if (Known bad threshold?) then (yes)
    :STATIC;
    stop
  else (no)
    if (Monotonic drift?) then (yes)
      :TREND;
      stop
    else (no)
      :STATIC (event-based);
      stop
    endif
  endif
endif
@enduml
```

## How Datadog and Dynatrace Solve It

Both products solve the same problem: detect anomalies in service metrics and produce a severity signal for incident correlation.

### Datadog Watchdog

Sources: [Anomaly Monitor docs](https://docs.datadoghq.com/monitors/types/anomaly/), [Algorithm docs](https://docs.datadoghq.com/dashboards/functions/algorithms/), [Watchdog blog](https://www.datadoghq.com/blog/watchdog/)

**Algorithms.** Three options:
- **Agile** — robust SARIMA. Adapts quickly to level shifts. Best for metrics that can change baseline (deploys, scaling events)
- **Robust** — seasonal-trend decomposition (STL). Stable predictions, not influenced by long-lasting anomalies. Best for metrics with well-established weekly/daily patterns
- **Basic** — rolling quantile. No seasonality awareness. Fallback for non-seasonal metrics

Maps to our approach: Agile ≈ our SARIMA, Robust ≈ our STL+ESD, Basic ≈ our Holt-Winters fallback.

**Scoring.** Datadog does NOT produce a [0,1] anomaly score. Instead:
- Predicted value ± `bounds` defines a "normal band." `bounds` parameter (1–4) controls band width — conceptually similar to sigma but not explicitly documented as standard deviations
- A point is binary: **inside band** (normal) or **outside band** (anomalous)
- Alerting uses **fraction of anomalous points in a window**: "90% of points in the last 15 minutes must be outside bounds to trigger"

**Debouncing.** Percentage-of-points-in-window approach:
- Trigger: configurable fraction (e.g., 0.9) of points in alert_window (15min–2weeks) must be anomalous
- Recovery: fraction of points must be non-anomalous for recovery_window
- Direction: `above`, `below`, or `both`

**Key difference from our approach:** Datadog uses binary (in/out of band) + percentage-in-window. We use continuous score [0,1] + duration-based debouncing. Their approach avoids the normalization problem entirely — no need to map deviation to a score. But it loses severity information: a point 1% outside the band and 500% outside score the same (both "anomalous").

### Dynatrace Davis AI

Sources: [Anomaly detection docs](https://docs.dynatrace.com/docs/discover-dynatrace/platform/davis-ai/anomaly-detection), [Sensitivity config](https://docs.dynatrace.com/docs/discover-dynatrace/platform/davis-ai/anomaly-detection/adjust-sensitivity-anomaly-detection/how-to-adjust/adjust-sensitivity-services), [Baselining docs](https://docs.dynatrace.com/docs/platform/davis-ai/anomaly-detection/concepts/automated-multidimensional-baselining)

**Baseline.** Multidimensional — separate baselines per context: per service method, per geolocation, per browser. Reference period: 7 days. Learns predicted value for each 1-minute slot.

**Threshold — dual condition (AND).** Anomaly fires only when BOTH are true:
- **Absolute threshold**: value exceeds baseline + fixed amount (e.g., +100ms for response time)
- **Relative threshold**: value exceeds baseline × factor (e.g., +50% above baseline)

Example: baseline p95 = 200ms, absolute = 100ms, relative = 50%.
- Actual 280ms: absolute exceeded (280 > 200+100=300? No). Not anomaly.
- Actual 350ms: absolute exceeded (350 > 300 ✓), relative exceeded (350 > 200×1.5=300 ✓). Anomaly.

This AND-logic prevents false alerts on:
- Large absolute deviation when baseline is already high (relative filter catches this)
- Large relative deviation when baseline is tiny (absolute filter catches this — same problem as our error_rate z-score issue)

**Per-metric-type detection:**

| Metric type | Detection method | Default thresholds |
|---|---|---|
| Response time | Baseline + absolute + relative | 100ms absolute, 50% relative |
| Error rate | Baseline OR fixed threshold | 5% fixed |
| Load (throughput) drop | Baseline | — |
| Load spike | Baseline | — |

**Debouncing — sliding window.** Default: **3 out of 5** one-minute samples must violate threshold. Event stays open until metric stays within threshold for the same window. Not duration-based — count-based within a fixed window.

**Key difference from our approach:** Dynatrace uses AND(absolute, relative) dual threshold for response time — elegant solution to the "how much deviation is significant" problem. We use sigmoid on z-score, which is mathematically similar (z-score is relative, and tanh activation at z₀=2 acts as an absolute floor). But their approach is more interpretable: "100ms AND 50% above baseline" is clearer than "tanh((z-2)/3)."

### Comparison: Them vs Us

| Aspect | Datadog | Dynatrace | Our approach |
|---|---|---|---|
| **Scoring** | Binary (in/out of band) | Binary (threshold violated or not) | Continuous [0,1] |
| **Why they can use binary** | Story correlation uses time overlap, not score magnitude | Davis AI uses topology + event correlation | We need score magnitude for Story similarity function |
| **Static metrics** | Same algorithm, just wider bounds | Fixed threshold (error_rate >5%) | Separate static formula |
| **Debouncing** | % of points in window | 3-of-5 sliding window | Duration-based state machine |
| **Direction** | above/below/both per monitor | Implicit per metric type | w_d weight per metric |
| **Baseline algorithm** | SARIMA (Agile), STL (Robust) | Proprietary multidimensional | SARIMA, Holt-Winters, Prophet, STL |
| **Near-zero metrics** | Basic (rolling quantile) | Fixed threshold only | Static threshold only |

**Key takeaway:** Both Datadog and Dynatrace use **binary** anomaly detection (threshold crossed or not). Neither produces a continuous severity score. We need continuous [0,1] because our Story Builder similarity function multiplies `anomaly_score(B) × correlation(A,B,T)` — binary 0/1 would lose ranking granularity.

**Adopted from Dynatrace:** The AND(absolute, relative) pattern is valuable. We can apply it to p95_latency and cpu_util where both static and dynamic thresholds exist — take `max(score_static, score_dynamic)` only when both are above a minimum activation level. This prevents:
- High z-score on a tiny absolute deviation (baseline 5ms, actual 15ms → z=5 but 10ms increase is irrelevant)
- High absolute deviation when baseline is high (baseline 2000ms, actual 2100ms → 100ms above but only 5% increase)

**Adopted from Datadog:** The percentage-of-points-in-window approach is simpler than our state machine. Consider as alternative: instead of SUSPECTED→CONFIRMED transition, count anomalous points in a rolling window (e.g., 3 of 5 one-minute samples). This is Dynatrace's exact approach and avoids the state machine complexity.

## 2. Anomaly Score Normalization

**Goal:** map raw detection output → `anomaly_score ∈ [0, 1]` consumed by Story Builder ([story-builder.md §2](../../architecture/story-builder.md)). Anomaly event fires when `anomaly_score ≥ 0.2` ([step 2.3](../../../plan/step.2.3.anomaly-detection-and-normalization.md)).

**Input** from [anomaly-detection.md](anomaly-detection.md) inference:
- Dynamic metrics: `{predicted: X̂_t, deviation_pct, z_score}` or `{NaN, NaN, reason}` when no baseline
- Static metrics: `{value, threshold}`
- Trend metrics: `{slope, slope_duration}`

### Approach Selection

| Approach | How                                     | Pros                 | Cons | Verdict |
|---|-----------------------------------------|----------------------|---|---|
| **Sigmoid on z-score** | `tanh((\| z\|−z₀)/k)` | Simple, smooth, saturates | Assumes normality; sensitive to outliers in residual_std | **Selected** for dynamic metrics |
| **IQR-based** ([BARO](https://dl.acm.org/doi/10.1145/3660805)) | `(value−median)/IQR`                    | Robust to outliers   | Needs rolling history window; cold-start | Upgrade path for Phase 3 |
| **EVT/POT** | Fit GPD, derive threshold for FP rate q | Automatic thresholds | Needs ≥50 exceedances; fails on near-zero | Deferred to Phase 3 for static threshold tuning |

### Normalization Functions

**A. Dynamic baseline metrics** (request_rate, p95_latency, cpu_util, consumer_lag)

$$score_{dynamic} = \tanh\!\Bigl(\frac{w_d \cdot |z| - z_0}{k}\Bigr)^+$$

- `z` = `(X_t − X̂_t) / residual_std` from inference
- `z₀ = 2.0` — activation threshold (below → score=0)
- `k = 3.0` — scaling factor
- `w_d` — direction weight (see Direction Rules)
- `(…)⁺ = max(0, …)`

| z_score | w_d | score | |
|---|---|---|---|
| 1.5 | 1.0 | 0.0 | Normal |
| 3.0 | 1.0 | 0.32 | Mild anomaly (above 0.2 threshold) |
| 5.0 | 1.0 | 0.46 | Clear anomaly |
| 8.0 | 1.0 | 0.89 | Severe |
| 15+ | 1.0 | ≈1.0 | Saturated — z=15 ≈ z=50 |
| 5.0 | 0.5 | 0.16 | Wrong direction → below threshold |

**B. Static threshold metrics** (error_rate, saturation, log_error_count, availability)

$$score_{static} = \min\!\Bigl(1,\;\frac{value - threshold}{severity\_range}\Bigr)^+$$

| Metric | threshold | severity_range | score=0.2 | score=1.0 |
|---|---|---|---|---|
| error_rate | 0.05 | 0.45 | 14% | 50% |
| saturation | 0.80 | 0.20 | 84% | 100% |
| log_error_count | 50/min | 950/min | 240/min | 1000/min |
| availability (process) | <1.0 | — | any drop → 1.0 | — |
| availability (cluster) | <quorum | `1−quorum` | below quorum | 0.0 |

**C. Trend metrics** (memory_util, consumer_lag)

$$score_{trend} = \min\!\Bigl(1,\;\frac{|slope|}{danger\_rate}\Bigr)^+$$

| Metric | danger_rate | score=0.2 | score=1.0 |
|---|---|---|---|
| memory_util | 2.0 %/h | 0.4 %/h | 2.0 %/h |
| consumer_lag | 1000 msgs/min | 200 msgs/min | 1000 msgs/min |

Combined: `total_score = max(score_primary, score_trend)` where score_primary is static or dynamic. Ensures memory leak at 60% (below 90% threshold) still scores >0 via trend.

### Direction Rules

Direction weight `w_d` for dynamic baseline metrics:

| Metric | Peak (z>0) | Dip (z<0) | Why |
|---|---|---|---|
| request_rate | 1.0 | 1.0 | Both: peak=retry storm, dip=upstream failure |
| p95_latency | 1.0 | 0.0 | Decrease is good. Prevents false alert during circuit breaker fast-fail |
| cpu_util | 1.0 | 0.0 | Low CPU is normal |
| consumer_lag | 1.0 | 0.0 | Decrease = catching up |

### No-Baseline Fallback

| Condition | Has static threshold? | Action |
|---|---|---|
| NO_BASELINE + static exists | Yes (p95_latency, cpu_util) | Use static score only |
| NO_BASELINE + no static | No (request_rate, consumer_lag) | Metric muted until baseline learned. Log warning |
| OUT_OF_WINDOW | Any | Same as NO_BASELINE — baseline stale |
| New entity (no history) | Any | Grace period ~3 days (3 seasonal cycles). Only static + trend active |

Baseline readiness per entity per metric:

```plantuml
@startuml
[*] --> LEARNING : entity created
LEARNING --> READY : baseline trained
LEARNING --> FAILED : NO_BASELINE
FAILED --> LEARNING : next training cycle
READY --> STALE : forecast horizon exceeded
STALE --> LEARNING : retrain triggered
@enduml
```

### Debouncing — Temporal Confirmation

Adopted from Dynatrace: **N-of-M sliding window** instead of duration-based state machine. Simpler, same effect. An anomaly fires when N out of M consecutive 1-minute evaluations have `score ≥ 0.2`. Recovers when score stays below 0.2 for M consecutive evaluations.

```plantuml
@startuml
[*] --> NORMAL
NORMAL --> ANOMALY : N of M samples\nhave score >= 0.2
ANOMALY -[#red]-> ANOMALY : emit AnomalyEvent\nwith current score
ANOMALY --> NORMAL : M consecutive\nsamples score < 0.2
@enduml
```

Per-metric parameters:

| Metric | Eval interval | N of M (trigger) | M (recover) | Why |
|---|---|---|---|---|
| request_rate | 1 min | 2 of 3 | 5 | Retry storms ramp over minutes |
| error_rate | 1 min | 1 of 1 | 3 | Step-function; no debounce needed |
| p95_latency | 1 min | 3 of 5 | 5 | Noisiest; Dynatrace default, filters GC spikes |
| cpu_util | 1 min | 3 of 5 | 5 | Brief GC spikes common |
| memory_util | 5 min | 3 of 5 | 6 | Trend on hours scale |
| saturation | 10 sec | 2 of 3 | 6 | Death spiral in seconds |
| consumer_lag | 1 min | 4 of 5 | 10 | Batch spikes last 1-3 min; need stronger confirmation |
| log_error_count | 1 min | 1 of 1 | 3 | Same as error_rate |
| availability | immediate | 1 of 1 | 1 | Any drop is an event |
