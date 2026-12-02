
# if I have several anomalies detected-how should I automatically decide - which one is the starting point?

>Starting point: The ant begins at a service where you see the problem (e.g., Frontend error spike).

When multiple anomalies are detected (e.g., FE errors up, DB latency spike, PAY CPU high), automatically pick the **symptom starting point** for RCA using these simple, practical rules from real systems like Datadog Watchdog, Dynatrace Davis, MicroRCA, and RCAEval benchmarks. The goal: prioritize **user‑visible/impactful** anomalies over internal ones.[^1][^2][^3][^4]

## Automatic Selection Rules (prioritized)

Run these in order; pick the top one that qualifies:

1. **Highest business impact** (SLO/SLI violation):
    - Pick the anomaly on a **user‑facing SLI** (Service Level Indicator) like end‑to‑end error rate, latency p95, or throughput drop.
    - Why? Users notice FE errors first, even if DB is broken underneath.[^2][^3]
    - Score: Severity = (current ‑ target) / error budget % (e.g., error_rate 5% vs. 1% target = high severity).[^3]
2. **Most upstream (entry point)**:
    - Among high‑impact ones, pick the **earliest in topology** (e.g., FE > CH > PAY).
    - Why? Symptoms propagate downstream; start at the "front door".[^4][^2]
    - Auto: Trace topology to find lowest‑layer anomaly.
3. **Highest anomaly score** (if ties):
    - Use z‑score or deviation from baseline (e.g., DB z=5.2 beats PAY z=3.1).[^5][^3][^4]
    - Why? Biggest outlier is often the symptom.
4. **Most correlated to others**:
    - Pick the anomaly most "move‑together" with other anomalies (high avg correlation).[^6][^1]

**Fallback**: If no clear winner, run **parallel RCA** from top 2–3 and merge rankings (e.g., weighted average).[^2]

## Example

Anomalies (z‑scores):

- FE_error_rate: z=4.5 (SLO breach, upstream)
- DB_latency: z=5.2 (high score, but downstream)
- PAY_CPU: z=3.1

**Pick: FE_error_rate** (user impact + upstream). Ant/teleport starts there; RCA will trace to DB/PAY.[^3][^2]

## In Code/PoC (pseudocode)

```python
def pick_symptom(anomalies, topology, slis):
    # 1. Filter SLO/SLI breaches
    slo_breaches = [a for a in anomalies if a.is_slo_violation]
    if slo_breaches:
        return max(slo_breaches, key=lambda a: a.severity + a.upstream_score(topology))
    
    # 2. Highest upstream + score
    return max(anomalies, key=lambda a: a.upstream_rank(topology) * a.zscore)
```

Datadog/Dynatrace auto‑group into "problems" and pick lead symptom this way. For your PoC: Alertmanager + topology graph → auto‑select.[^7][^2]
