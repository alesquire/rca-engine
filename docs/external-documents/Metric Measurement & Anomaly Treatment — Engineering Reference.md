# Metric Measurement & Anomaly Treatment — Engineering Reference
> **Frame:** For each metric already in your system, this document answers two questions precisely: (1) *what exactly should you measure*, and (2) *how should the anomaly detector treat it*. No introductions — straight to the engineering decisions and why they matter for RCA signal quality.

***
## 1. CPU
### What to measure
**Do not use raw utilisation % as your primary signal.** Two fundamentally different phenomena both read as "CPU high":

| What happened | `cpu_usage %` | `run_queue / load_avg` | Container `throttle_%` |
|---|---|---|---|
| CPU-bound computation | High | Proportional | Low (if no limit) |
| I/O wait (disk/NFS stall) | **Low** | **High** | Low |
| CFS limit hit (k8s) | Moderate | Low | **High** |

Raw utilisation conflates all three. An I/O-stalled JVM can look perfectly healthy at 15% CPU while every thread is blocked. A container capped by a k8s CPU limit shows throttling at `cfs_throttled_periods / cfs_periods > 20%` even when the node has idle capacity.[^1][^2][^3]

**Recommended measurement set:**

| Metric | Source | Meaning for RCA |
|--------|--------|----------------|
| `container_cpu_usage_seconds_total` (rate) | cAdvisor | Actual compute time — denominates throttle calculation |
| `container_cpu_cfs_throttled_periods_total / container_cpu_cfs_periods_total` | cAdvisor | Throttle ratio — the CFS saturation signal[^4] |
| `node_load1 / cpu_count` | node_exporter | Run-queue depth per core — detects I/O pressure invisible to utilisation[^1] |

For non-containerised processes: `process_cpu_seconds_total` plus `/proc/[pid]/status` `VmRSS` and `voluntary_ctxt_switches` rate (lock contention surrogate).
### Anomaly treatment
The system's current `ratio = value/baseline` formula is correct in shape but requires **different baselines per signal**:

- **Throttle ratio**: Baseline must be computed against requests-normalised history, not wall-clock history. A service with higher throughput *legitimately* hits CPU limits more often. Anomaly = throttle rising **without** a corresponding rate increase.
- **Load average / core**: Baseline against time-of-day. Load is strongly diurnal. A flat rolling mean produces false positives during nightly batch jobs.
- **CPU leads latency test (USELEADMAXLAG)**: Valid only when `cpu_usage` is the signal, not throttle. Throttle directly **causes** scheduling jitter at the OS level — the lag is sub-second and may appear as lag-0 in 15s scrape buckets. **Throttle → latency is a same-scrape-interval cause**, not a confound. The current heuristic wrongly demotes it. A separate edge class for container-throttle → latency is needed.

***
## 2. Memory
### What to measure
This is the highest-complexity USE metric. There are five distinct memory layers and they fail in different ways:

| Layer | cAdvisor metric | Fails as | Anomaly pattern |
|-------|----------------|----------|-----------------|
| **Working set** | `container_memory_working_set_bytes` | OOM killer trigger; this is what k8s uses against the limit[^5][^6] | Monotonic rise → OOM imminent |
| **RSS** | `container_memory_rss` | Actual RAM pressure on the node (excludes page cache)[^5] | Creep without GC relief → leak |
| **JVM old gen** | `jvm_memory_used_bytes{area="heap",id="G1 Old Gen"}` | GC-driven latency spikes | Post-fullGC floor rising → leak[^7] |
| **GC pause duration** | `jvm_gc_pause_seconds_max` or `process.runtime.jvm.gc.duration` | Direct latency injection (STW) | Pause > SLO threshold at any rate |
| **Off-heap / direct buffer** | `jvm_buffer_pool_used_bytes{pool="direct"}` | Invisible to heap metrics; typical in Netty[^7] | Unbounded growth |

**RAM is a real causal influencer, but only through specific paths.** Working-set pressure → node memory eviction → page cache thrash → I/O wait → latency. Old-gen growth → longer GC STW → latency spikes directly observable as request latency correlated with `gc.duration`. Direct-buffer exhaustion causes `OutOfMemoryError: Direct buffer memory` → error rate spike.

None of these show up correctly if you measure only `container_memory_usage_bytes` (which includes evictable page cache and regularly misleads).[^5]
### Anomaly treatment
- **Working set**: Absolute threshold at 80% of `spec.resources.limits.memory`. *Not* ratio-based. The danger is absolute proximity to limit, not relative deviation from baseline.
- **JVM old gen**: Detect the *post-GC floor* (local minimum after each full-GC event), not the peak. Anomaly = post-GC floor rising monotonically across 3+ GC cycles. Raw heap usage oscillates normally and a ratio anomaly on the peak fires constantly.[^7]
- **GC pause duration**: P99 of pause duration (not mean). A short mean pause with rare 500ms pauses causes latency spikes that correlate with p99 latency — this is the GC→latency causal chain. Baseline should be trained on normal GC frequency, not just pause duration.[^8][^9]
- **Memory → latency lag**: Typically 0–2 scrape intervals (GC is near-immediate cause). The USELEADMAXLAG of 5 samples is appropriate here. Unlike CPU-confounded cases, memory-induced latency is structurally distinct: it manifests as periodic spikes (GC cadence), not a monotonic ramp. Your anomaly detector should classify *periodic burst* separately from *sustained elevation*.

***
## 3. Error Rate
### What to measure
`error_rate = errors / total_requests` is underspecified. The critical engineering decision is the error **taxonomy**:

| Error class | HTTP | gRPC | Should count? | Rationale |
|---|---|---|---|---|
| Server fault | 5xx | `INTERNAL`, `UNAVAILABLE`, `DEADLINE_EXCEEDED` | **Yes** | Server owns the fix |
| Client fault | 4xx (excl. 429) | `INVALID_ARGUMENT`, `NOT_FOUND`, `UNAUTHENTICATED` | **No** | Client is misbehaving; server is working correctly[^10][^11] |
| Rate limiting | 429 | `RESOURCE_EXHAUSTED` | **Separate metric** | The *resource-exhausted* signal (throttle applied) vs. server bug |
| Timeout (caller-side) | — | `DEADLINE_EXCEEDED` | **Yes, on the caller** | Caller sees it as an error regardless of cause |
| Cancellation | — | `CANCELLED` | **No** | Client cancelled; not a server health signal[^12] |

**The 4xx/5xx split is not optional for RCA.** A surge in 4xx without 5xx is a client-behaviour change (new client bug, auth token rotation, bad deployment on the caller side). Routing it into the same `error_rate` time series as 5xx causes:
- False positives in anomaly detection when clients misbehave
- Confounding: the `error_rate` anomaly on the callee looks like a server fault but is a client fault — PPR propagates it upstream to the callee's callee incorrectly

**Measure two separate series:** `error_rate_5xx` (server errors) and `error_rate_client` (4xx). Feed only `error_rate_5xx` into the RCA metric stream. Track `error_rate_client` as a diagnostic but exclude from anomaly scoring in RCA.

For gRPC, the OTel semantic convention maps status codes to HTTP-equivalent buckets. The Envoy/Linkerd implementations explicitly map `NOT_FOUND` etc. as non-errors. Adopt the same classification in your anomaly-processor.[^13][^14]
### Anomaly treatment
- **Baseline type**: Error rate is *not normally distributed*. In healthy state it is near-zero with Poisson noise. A z-score baseline performs poorly: it produces near-zero σ, making even single-digit error counts look like 10σ events. Use a **beta-distributed baseline** (error rate ∈ ) or use the `ratio = value/baseline` form with a floor — which your system already does with ANOMFLOOR=0.05. However, the floor makes it impossible to detect a step-change from 0.1% to 0.3% (ratio=3, fine) vs. 0% to 0.1% (ratio=∞, clipped). Consider adding an **absolute minimum threshold** (e.g., minimum 0.5% absolute change to count as anomaly regardless of ratio).[^15]
- **Windowing**: Error rate responds to traffic rate. A single bad request at 1 RPS gives 100% error rate. Use a minimum request count gate (e.g., `N_MIN=50` requests in the window before the anomaly fires). Your `NMIN=10` may be too low for low-traffic endpoints.
- **4xx as separate signal in Story similarity**: When `simmetric` is computed, 4xx-driven errors and 5xx-driven errors should map to *different metric families* (client-fault vs. server-fault). Currently, they are both `error` family (simmetric=1.0), which would incorrectly merge a client-auth incident with a server-crash incident into the same Story.

***
## 4. Latency
### What to measure
**Do not baseline a single percentile.** Latency distributions are commonly bimodal (cache-hit vs. cache-miss path, fast vs. slow DB query path). A single-percentile anomaly detector sees the *weighted average* of two distinct populations and produces unstable baselines.

| Percentile | Detects | Appropriate anomaly check |
|---|---|---|
| **p50** | Median path degradation | Yes — sustained p50 rise = most users affected |
| **p90** | Rising tail — variability increase | Yes — p90 rise without p50 rise = GC spikes or slow DB outliers |
| **p99** | Rare worst case | Yes — most useful for SLO; but high noise in low-traffic services[^16][^17] |
| Mean | Nothing useful | No — averages are broken by outliers[^18]; exclude from RCA scoring |

**The p90/p50 spread is a signal in itself.** `spread = p90 - p50` rising without absolute latency rise indicates **variance increase** (intermittent slow path), while `p50` rising indicates **median path degradation**. These have different causes: spread increase → GC, lock contention, or intermittent downstream; median rise → systematic downstream slowness or CPU saturation.

For RCA edge-weight computation: use p90 (not p50) as the primary correlation series. p90 is more sensitive to downstream degradation than p50 and less noisy than p99. This improves the `moveTogether(A, B)` signal quality on call edges.[^17]
### Anomaly treatment
- **Bimodal handling**: If the latency histogram shows two modes (detectable from p50 and p90 diverging at baseline), fit two separate baselines (one per mode) and fire anomaly only when *both* modes shift, or when the ratio of requests in the slow mode increases. A single mean/σ baseline fires false positives on normal bimodal distribution.
- **Latency vs. error temporal ordering**: Within one scrape bucket, it's common for latency to rise *and* errors to appear simultaneously (timeout → error). The question is which came first. At sub-scrape resolution, spans from traces resolve this: a span `duration` spike that precedes the HTTP status=500 flag indicates latency-caused-error (true timeout), while an immediate error without duration spike indicates a fast rejection (throttle or auth). Use trace span data to classify the latency→error relationship when scrape-interval resolution is insufficient.[^19]

***
## 5. Request Rate
### What to measure
Rate is already correctly classified as a trigger in your system (`RATETRIGGERKAPPA=0.15`). The engineering question is *what exactly to measure* and *how to make the rate useful rather than just suppressed*.

**Do not measure raw request count.** Measure rate-of-change of rate: `d(rate)/dt`. A sustained high rate is normal (peak hour). An anomalous rate is a *step change* — rate rising faster than the normal traffic ramp.

**Rate normalisation for other metrics**: The principled fix for the test_app incident (rate confounding CPU/error) is not to suppress rate with κ=0.15 but to *subtract its effect* from RED/USE before correlating:[^20]

```
residual_cpu(t) = cpu(t) - β₁ * rate(t)
residual_error(t) = error(t) - β₂ * rate(t)
```

Correlate `residual_cpu` with `residual_error`. The spurious 0.8 Pearson r collapses to ~0 after this regression. This is the step 1.23 fix noted in your design doc but not yet implemented. Until implemented, κ=0.15 is the safe workaround.[^20]

**Recommended: measure per-BT rate separately.** A rate surge on checkout doesn't confound cart; per-BT rates deconfound the confounder itself.

***
## 6. Saturation / Queue-Depth Metrics
### Why these are missing from most implementations
The USE framework defines saturation as "how much more work the resource could do" — the queue depth, not the utilisation. A database connection pool at 95% utilisation with a wait queue of 50 pending requests is a very different (and more dangerous) state than the same utilisation with no wait queue.[^21][^22]
### What to measure
| Resource | Saturation metric | Source |
|---|---|---|
| DB connection pool | `db.client.connections.wait_time` (OTel semconv), `db.client.connections.pending_requests` | OTel DB pool instrumentation[^23][^24] |
| Thread pool | `executor_queue_size`, `executor_active_threads / executor_max_threads` | Micrometer / OTel[^25] |
| gRPC server queue | `grpc_server_pending_rpcs` | grpc-prometheus |
| Event loop lag | `nodejs_eventloop_lag_seconds` or async-profiler stall samples | Runtime-specific |
### Anomaly treatment
Connection pool saturation is a **leading indicator** — it rises before latency and errors. Its anomaly should be treated as a *precursor signal* with a different Story-attachment rule: a pool saturation anomaly on service B should have elevated `simtopo` with latency anomalies on service A that calls B, even if they are separated by 1–3 scrape intervals (the lag between pool exhaustion and latency propagation).

Saturation metrics should be classified as a new metric family distinct from USE (`cpu`, `mem`): call it `queue` or `pressure`. Metric family compatibility in `simmetric` should give `queue ↔ latency = 0.8` (near-causal: pool exhaustion causes latency almost deterministically) and `queue ↔ error = 0.7`.

***
## 7. Metric Interaction Summary for RCA
The table below shows, for each pair, whether correlation is physically valid and what the lag structure looks like at a typical 15s scrape interval:

| Source metric | Target metric | Edge | Valid? | Expected lag (scrape intervals) | Anomaly score role |
|---|---|---|---|---|---|
| `cpu_throttle_%` | `latency_p90` (same svc) | Containment | **Yes** | **0** (sub-scrape cause) | Containment boost applies — but lag-test must use 0-lag threshold, not positive lag[^20] |
| `cpu_usage %` | `latency_p90` (same svc) | Containment | **Conditional** | +1 to +3 (process starvation builds up) | Boost only if positive lag confirmed[^20] |
| `memory_old_gen floor` | `latency_p90` (same svc) | Containment | **Yes, periodic** | 0 (GC pause is synchronous) | Standard boost; bimodal pattern check needed |
| `conn_pool_wait` | `latency_p90` (same svc) | Containment | **Yes** | 0 to +2 | New metric family `queue`; needs its own boost rule |
| `error_5xx` (callee) | `error_5xx` (caller) | Call | **Yes** | 0 to +1 | Standard call-edge weight |
| `latency_p90` (callee) | `latency_p90` (caller) | Call | **Yes** | 0 to +2 | Standard call-edge weight |
| `error_4xx` (any) | anything | Any | **No** | — | Client-fault; exclude from RCA propagation |
| `rate` | `cpu_usage` (same svc) | Containment | **Confounded** | 0 | Confounder; regress out, do not correlate |
| `rate` | `error_5xx` (same svc) | Containment | **Confounded** | 0 | Same[^20] |
| `cpu_usage` (svc A) | `latency_p90` (svc B) | Cross-service | **Forbidden** | — | Cross-service USE→RED; excluded[^20][^19] |

***
## 8. Consistency Traps in the Current Design
These are known non-obvious failure modes given what is described in your design docs:

1. **Container throttle masquerades as confounded CPU.** Your lag-gate correctly demotes CPU that moves with rate at lag-0. But throttle also moves at lag-0 with its own latency — and for a different reason (CFS scheduler). The lag-gate will *incorrectly demote throttle* as confounded. Throttle needs a separate code path: if `cfs_throttle_%` rises without a proportional rate change, it is a genuine cause regardless of lag.

2. **Error rate 4xx conflation.** If your anomaly-processor doesn't split 4xx/5xx, a client-auth regression generates a `simmetric=1.0` Story merge with a concurrent 5xx server incident. The merged Story then runs PPR on a combined subgraph that includes the auth service and the failing server — poisoning the ranking. Split at ingestion, not at RCA time.

3. **Memory anomaly score on raw heap.** The ratio formula `1 - exp(-(heap/baseline_heap)^3)` applied to a JVM heap time series fires constantly during normal GC oscillation. Correct approach: apply the formula to the *post-GC floor delta*, not the instantaneous value.

4. **p50 vs p90 in `moveTogether`.** Your design uses `latency-50` and `latency-90` as separate metrics but does not specify which is used in `moveTogether`. Using p50 on a call edge misses the case where only tail latency is degraded (intermittent slow DB query) — the p50 stays flat, the call-edge weight is near-zero, and the DB is missed entirely. **Use p90 for `moveTogether` on call edges.**

5. **Rate confounding in `simmetric`.** The `rate ↔ latency` family compatibility is 0.4 in your table — low but not zero. During a traffic surge, a `rate` anomaly on service A and a `latency` anomaly on service B (same BT, adjacent services) will get `sim = 0.4 × 0.4 × (time_sim) × (topo_sim)` — potentially above the 0.5 threshold and incorrectly merged. The `rate` family should have compatibility 0 with `latency/error` for Story *merge* purposes (rate is a trigger, not a co-symptom).

---

## References

1. [What is the true meaning of system average load and CPU ...](https://www.daniloaz.com/en/what-is-the-true-meaning-of-system-average-load-and-cpu-utilization-in-linux) - The CPU average load value is a very important metric to understand the behavior of a Linux system, ...

2. [Kubernetes CPU Throttling: What it is, and Best Practices](https://www.groundcover.com/blog/kubernetes-cpu-throttling) - In Kubernetes, CPU throttling is the implementation of restrictions on how many CPU resources a cont...

3. [Kubernetes CPU Throttling Is Lying to You: Why Container Limits ...](https://zop.dev/resources/blogs/cpu-throttling-is-lying-to-you-why-your-container-limits-bleed-latency/) - The dashboard says CPU throttling is at 0.5%. The p99 latency on that container says 30% of requests...

4. [what's meaning the container_cpu_cfs_throttled_seconds_total ...](https://stackoverflow.com/questions/53277194/whats-meaning-the-container-cpu-cfs-throttled-seconds-total-metrics) - container_cpu_cfs_throttled_seconds_total is the sum of all throttle durations, ie durations that th...

5. [KQ](https://kubernetesquestions.com/questions/65428558) - Web site created using create-react-app

6. [What is the difference between “container_memory_working_set_bytes” and “container_memory_rss” metric on the container](https://stackoverflow.com/questions/65428558/what-is-the-difference-between-container-memory-working-set-bytes-and-contain) - I need to monitor my container memory usage running on kubernetes cluster. After read some articles ...

7. [Understanding JVM Metrics via Spring Boot Actuator](https://knowledge.broadcom.com/external/article/423993/understanding-jvm-metrics-via-spring-boo.html)

8. [How to Troubleshoot High GC Pressure and p99 Latency Spikes ...](https://oneuptime.com/blog/post/2026-02-06-troubleshoot-gc-pressure-java-agent/view) - Reduce GC pressure and p99 latency spikes caused by excessive span object allocation from the OpenTe...

9. [Root-cause analysis of 'Suspension' impacts - Dynatrace](https://www.dynatrace.com/news/blog/root-cause-analysis-suspension-impacts/) - If you detect an outlier process, simply click it to investigate its GC behavior. On each Process pa...

10. [In-Band vs. Out-Of-Band Error Codes In gRPC](https://lmika.org/2023/05/04/is-the-notfound.html) - Is the NOT_FOUND response codes in gRPC an actual error, or could one use it to indicate a resource ...

11. [When should an API throw a 4xx status code (error) and when a 5xx?](https://stackoverflow.com/questions/24043019/when-should-an-api-throw-a-4xx-status-code-error-and-when-a-5xx) - This is a theoretical question. I believe I know the answer but I've received contradicting answers,...

12. [Error handling | gRPC](https://grpc.io/docs/guides/error/) - How gRPC deals with errors, and gRPC error codes.

13. [Outlier Detection: use gRPC status code for detecting failures by ZhouyihaiDing · Pull Request #7942 · envoyproxy/envoy](https://github.com/envoyproxy/envoy/pull/7942) - Description: Added support to the outlier detector for the grpc-status response header by mapping it...

14. [Classify some gRPC status codes as non-errors · Issue #3729 · linkerd/linkerd2](https://github.com/linkerd/linkerd2/issues/3729) - Feature Request What problem are you trying to solve? Linkerd classifies all gRPC status codes as er...

15. [CLAUDE.md](https://ppl-ai-file-upload.s3.amazonaws.com/web/direct-files/collection_0ef47e02-d4dc-4b51-bb3e-606a4172e372/3ece08be-831a-47fe-8080-9555b2a82c07/CLAUDE.md?AWSAccessKeyId=ASIA2F3EMEYEX2MIV6GC&Signature=9p7UFI5G9TY8FcCwjRA49oAHVSQ%3D&x-amz-security-token=IQoJb3JpZ2luX2VjEMP%2F%2F%2F%2F%2F%2F%2F%2F%2F%2FwEaCXVzLWVhc3QtMSJIMEYCIQDl%2FQXlnMquYHbJ5iTJFDnWKxBppQUy63NjNrmOwYYO9QIhALoAAl9F9hzRNG%2FeuLKFGp4%2Bm7PSNbGA5LO19fnjcbyvKvwECIv%2F%2F%2F%2F%2F%2F%2F%2F%2F%2FwEQARoMNjk5NzUzMzA5NzA1IgzpGygG9twogQQ5sscq0ATJAjbk%2BqVWdzyVUljApFDC%2BiowF4LOVyTMTUlz8Y2IQfJMxFRTEJWxSj8HS%2ByU0hd9%2FlnI0up8lQ%2BIyGd6BuMDJkeUwGIGfJtboD8SaNMpwui4tl1KwTWC%2F2ht6x7t0IbLNpPaSEvdqg9RjZSbCCAh75fY4G1VaGUCYF%2FFpYmzLT485aVbQ9p5KPTzzrrd5eQMSuQuwoE2jWVo7vOvRwyMoObQpq%2BmUcEsBIPI3upnqGZYJHvAhzDw5wT7Kfx1WRk0qQYppFf%2FFuUZ5%2FKZoyrJ4MQnWa3eEP8vMTiQo0GnD%2BAjMXWfW9%2BVgC3VdQ4mJGwQ1CqSRZGGAEjnja2KSBxBDDVgQYmzqUVmXtV1J3UTYKbUd6rqVirRHbaZ6uYtuNVncsWGqPV07q%2F335Yp2TGgchtYl%2F3C99k9e0yNkrpcUPtDkhd%2FobDWgqyhe8K8eihyEr9M5RpWCdSB8XQBDrEAAzyaZxoxBiKPyWApKORdow88u2emj6vFbRnvX4TdrzlzzsC0iQMEwYX4ivfTtEmkha8xaWcSygHo62PcwF0J2bapaaASGUkLASZPkmHzeH8epsR%2FQlKsnQfG9FYUvjoZESjOzlWferz5q3x%2Fo2eexhREeO3YRK7pEySMRxDuKxBOdhHJsZQcCf%2BADrGHF8YeFKusf4QKQyQkZ2cJdTEiyMFXlUZrpiASGQIMYYELZmvsAkEAAzNTsNNBq4BObDGAZiBKnBXpnuzHxIPAQbC%2F5IIFXTV%2FQ3Gbsx66P51n%2FQ7QJhR4HNMZm7lz37tm7%2BG8MJ%2BHodAGOpcBXLeCHL1eofJw3EDxNWxgdNhaFEjE96qTaIvhus7cFR3hkG0wrcznpTEdwmJNEhz2zAKEa%2FgQn8mjuSy6B9B6mIAUIXEoWtLDuRgVc%2B%2BAWpi1V7J1qiUuAoKLXqX%2BgiMqRfFgXCgBMso5aGAbqVV1zKqWnRoFw2kF1SDryGV5Vko93b8%2Fm6XnNav%2BKxVdZPw%2BMB17W8cM1A%3D%3D&Expires=1778930034)

16. [P50 vs P95 vs P99 Latency: What These Percentiles Actually Mean ...](https://www.reddit.com/r/sre/comments/1nhlltm/p50_vs_p95_vs_p99_latency_what_these_percentiles/) - P50 vs P95 vs P99 Latency: What These Percentiles Actually Mean (And How to ... It's why a lot of SR...

17. [Choosing the Right Metric: A Guide to Percentiles and Averages](https://blog.sentry.io/choosing-the-right-metric-a-guide-to-percentiles-perf-monitoring/) - p50 (Median): This is the value below which 50% of the data ... Detecting anomalies: When it's vital...

18. [p50, p90, p99 Metrics: Why Averages Lie & Percentiles Rule](https://thebinarybanter.substack.com/p/p50-p90-p99-metrics-why-averages) - But your p99 could still be 5 seconds, meaning 1% of users are suffering." Working With Percentiles:...

19. [rca-design.md](https://ppl-ai-file-upload.s3.amazonaws.com/web/direct-files/collection_0ef47e02-d4dc-4b51-bb3e-606a4172e372/bdb238e5-9cee-453e-af03-99ea58bb4d9e/rca-design.md?AWSAccessKeyId=ASIA2F3EMEYEX2MIV6GC&Signature=ZJR1Ud0g04yVMutjt8V5vyMGLhI%3D&x-amz-security-token=IQoJb3JpZ2luX2VjEMP%2F%2F%2F%2F%2F%2F%2F%2F%2F%2FwEaCXVzLWVhc3QtMSJIMEYCIQDl%2FQXlnMquYHbJ5iTJFDnWKxBppQUy63NjNrmOwYYO9QIhALoAAl9F9hzRNG%2FeuLKFGp4%2Bm7PSNbGA5LO19fnjcbyvKvwECIv%2F%2F%2F%2F%2F%2F%2F%2F%2F%2FwEQARoMNjk5NzUzMzA5NzA1IgzpGygG9twogQQ5sscq0ATJAjbk%2BqVWdzyVUljApFDC%2BiowF4LOVyTMTUlz8Y2IQfJMxFRTEJWxSj8HS%2ByU0hd9%2FlnI0up8lQ%2BIyGd6BuMDJkeUwGIGfJtboD8SaNMpwui4tl1KwTWC%2F2ht6x7t0IbLNpPaSEvdqg9RjZSbCCAh75fY4G1VaGUCYF%2FFpYmzLT485aVbQ9p5KPTzzrrd5eQMSuQuwoE2jWVo7vOvRwyMoObQpq%2BmUcEsBIPI3upnqGZYJHvAhzDw5wT7Kfx1WRk0qQYppFf%2FFuUZ5%2FKZoyrJ4MQnWa3eEP8vMTiQo0GnD%2BAjMXWfW9%2BVgC3VdQ4mJGwQ1CqSRZGGAEjnja2KSBxBDDVgQYmzqUVmXtV1J3UTYKbUd6rqVirRHbaZ6uYtuNVncsWGqPV07q%2F335Yp2TGgchtYl%2F3C99k9e0yNkrpcUPtDkhd%2FobDWgqyhe8K8eihyEr9M5RpWCdSB8XQBDrEAAzyaZxoxBiKPyWApKORdow88u2emj6vFbRnvX4TdrzlzzsC0iQMEwYX4ivfTtEmkha8xaWcSygHo62PcwF0J2bapaaASGUkLASZPkmHzeH8epsR%2FQlKsnQfG9FYUvjoZESjOzlWferz5q3x%2Fo2eexhREeO3YRK7pEySMRxDuKxBOdhHJsZQcCf%2BADrGHF8YeFKusf4QKQyQkZ2cJdTEiyMFXlUZrpiASGQIMYYELZmvsAkEAAzNTsNNBq4BObDGAZiBKnBXpnuzHxIPAQbC%2F5IIFXTV%2FQ3Gbsx66P51n%2FQ7QJhR4HNMZm7lz37tm7%2BG8MJ%2BHodAGOpcBXLeCHL1eofJw3EDxNWxgdNhaFEjE96qTaIvhus7cFR3hkG0wrcznpTEdwmJNEhz2zAKEa%2FgQn8mjuSy6B9B6mIAUIXEoWtLDuRgVc%2B%2BAWpi1V7J1qiUuAoKLXqX%2BgiMqRfFgXCgBMso5aGAbqVV1zKqWnRoFw2kF1SDryGV5Vko93b8%2Fm6XnNav%2BKxVdZPw%2BMB17W8cM1A%3D%3D&Expires=1778930034) - !-- TOC -- RCA Algorithms Story Graph Causal Purpose Input Assumptions High-Level Architecture Modul...

20. [cross-metric-correlation-problem.md](https://ppl-ai-file-upload.s3.amazonaws.com/web/direct-files/collection_0ef47e02-d4dc-4b51-bb3e-606a4172e372/5a309bf8-3f04-47b4-b73a-e3b5827b9127/cross-metric-correlation-problem.md?AWSAccessKeyId=ASIA2F3EMEYEX2MIV6GC&Signature=yGE57W%2Bv2CeUN%2FZNToDqyF0crzs%3D&x-amz-security-token=IQoJb3JpZ2luX2VjEMP%2F%2F%2F%2F%2F%2F%2F%2F%2F%2FwEaCXVzLWVhc3QtMSJIMEYCIQDl%2FQXlnMquYHbJ5iTJFDnWKxBppQUy63NjNrmOwYYO9QIhALoAAl9F9hzRNG%2FeuLKFGp4%2Bm7PSNbGA5LO19fnjcbyvKvwECIv%2F%2F%2F%2F%2F%2F%2F%2F%2F%2FwEQARoMNjk5NzUzMzA5NzA1IgzpGygG9twogQQ5sscq0ATJAjbk%2BqVWdzyVUljApFDC%2BiowF4LOVyTMTUlz8Y2IQfJMxFRTEJWxSj8HS%2ByU0hd9%2FlnI0up8lQ%2BIyGd6BuMDJkeUwGIGfJtboD8SaNMpwui4tl1KwTWC%2F2ht6x7t0IbLNpPaSEvdqg9RjZSbCCAh75fY4G1VaGUCYF%2FFpYmzLT485aVbQ9p5KPTzzrrd5eQMSuQuwoE2jWVo7vOvRwyMoObQpq%2BmUcEsBIPI3upnqGZYJHvAhzDw5wT7Kfx1WRk0qQYppFf%2FFuUZ5%2FKZoyrJ4MQnWa3eEP8vMTiQo0GnD%2BAjMXWfW9%2BVgC3VdQ4mJGwQ1CqSRZGGAEjnja2KSBxBDDVgQYmzqUVmXtV1J3UTYKbUd6rqVirRHbaZ6uYtuNVncsWGqPV07q%2F335Yp2TGgchtYl%2F3C99k9e0yNkrpcUPtDkhd%2FobDWgqyhe8K8eihyEr9M5RpWCdSB8XQBDrEAAzyaZxoxBiKPyWApKORdow88u2emj6vFbRnvX4TdrzlzzsC0iQMEwYX4ivfTtEmkha8xaWcSygHo62PcwF0J2bapaaASGUkLASZPkmHzeH8epsR%2FQlKsnQfG9FYUvjoZESjOzlWferz5q3x%2Fo2eexhREeO3YRK7pEySMRxDuKxBOdhHJsZQcCf%2BADrGHF8YeFKusf4QKQyQkZ2cJdTEiyMFXlUZrpiASGQIMYYELZmvsAkEAAzNTsNNBq4BObDGAZiBKnBXpnuzHxIPAQbC%2F5IIFXTV%2FQ3Gbsx66P51n%2FQ7QJhR4HNMZm7lz37tm7%2BG8MJ%2BHodAGOpcBXLeCHL1eofJw3EDxNWxgdNhaFEjE96qTaIvhus7cFR3hkG0wrcznpTEdwmJNEhz2zAKEa%2FgQn8mjuSy6B9B6mIAUIXEoWtLDuRgVc%2B%2BAWpi1V7J1qiUuAoKLXqX%2BgiMqRfFgXCgBMso5aGAbqVV1zKqWnRoFw2kF1SDryGV5Vko93b8%2Fm6XnNav%2BKxVdZPw%2BMB17W8cM1A%3D%3D&Expires=1778930034) - A tutorial on the hardest part of automated Root Cause Analysis during an incident almost every metr...

21. [How do observability tools measure database connection ...](https://blog.milvus.io/ai-quick-reference/how-do-observability-tools-measure-database-connection-pooling) - Observability tools measure database connection pooling by tracking metrics, logs, and traces that r...

22. [Connection Pooling Patterns: Optimizing Database ... - Medium](https://medium.com/@artemkhrenov/connection-pooling-patterns-optimizing-database-connections-for-scalable-applications-159e78281389) - Database Design Patterns & Best Practices Article Series

23. [How to Monitor Go Connection Pools with OpenTelemetry Metrics](https://oneuptime.com/blog/post/2026-02-06-monitor-go-connection-pools-opentelemetry-metrics/view) - Implement comprehensive monitoring of database connection pools using OpenTelemetry metrics to track...

24. [How to Debug Connection Pool Exhaustion by Correlating ...](https://oneuptime.com/blog/post/2026-02-06-debug-connection-pool-exhaustion-metrics-spans/view) - Diagnose connection pool exhaustion by correlating OpenTelemetry pool usage metrics with slow databa...

25. [Enterprise Manager Middleware Plug-in Metric Reference Manual](https://docs.oracle.com/cd/E73210_01/EMASM/GUID-D182A310-FDFB-42B7-9386-93A4C73A5007.htm) - JBoss Application Server is the market-leading, open source Java 2 Enterprise Edition (J2EE) applica...

