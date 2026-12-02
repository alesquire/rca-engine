# I have extra questions:

1. there will be a lot of metrics-dozens of them. How to choose the target ones. In you example you corelate latency and errors (FE_error_rate = function of (CH_latency, traffic, noise)). Such a bold assumption that you suppose error rate is a function of latency. Why do we consider so?
2. In causal RCA you assume that there is a relevant history of errors and anomalies that we can use to study causal corelation. In reality-anomalies end errors are rare. We barely find one example per pair of services. There is a lack of training data. We should be ready for incidents that occur once.
3. In real world of microservice architeture - services are more complex. They have different REST APIs like "create order" and "submit order". They produce different calls to DB. Averaging metrics on these calls will give almost zero information as spikes on one API could be "normalized" within regular traffic on other API.
4. You say for graph  model "Compute “move‑together” scores for each arrow during the incident." Shouldn't we compute corelation before the incident?

Great questions — these get to the heart of making RCA practical in real microservices. I'll answer each directly, using simple language and drawing from real systems/papers. The short version: all are solvable with standard engineering choices.

## 1. Choosing target metrics (with dozens available)

**Why FE_error_rate depends on CH_latency?** It's not a "bold assumption" — it's **domain knowledge** from microservices basics: frontend errors happen because backend calls time out or fail. If CH_latency spikes from 20ms to 100ms, more timeouts → higher FE errors. Same for PAY→DB latency propagating upstream.[^1][^2][^3][^4]

**How to choose from dozens of metrics?**

- **RED metrics first** (industry standard): Rate (requests/sec), Errors (%), Duration (latency p50/p95/p99). These are the "golden signals" — user‑visible and propagate well.[^2][^3][^4][^1]
    - Example: For FE, use error_rate. For CH/PAY/INV/DB, use latency_p95.
- **Resource metrics**: CPU, memory, disk I/O, network (add if needed).
- **Filter rule**: Start with 5–10 per service (RED + resources). Pick ones with **high variance** (std dev > 20% of mean) in history — low‑variance metrics add noise.[^5][^4][^2]
- **User‑visible targets**: Always prioritize end‑to‑end (e.g., FE_error_rate) as the "symptom" metric. Downstream RCA explains it.[^3][^4][^1]

In practice (e.g., RCAEval benchmark): Use traces to get **span‑level** RED (per endpoint), not service averages. Prometheus/Grafana setups export ~8–12 key metrics per service automatically.[^4][^6][^1]

**PoC tip**: Instrument with OpenTelemetry (auto RED), add cAdvisor for resources. Total: ~10 metrics/service.

## 2. Rare anomalies (few examples, "once‑in‑a‑lifetime" incidents)

**Problem**: Anomalies are rare; causal models need "normal" history to learn relations, but failures happen once.

**Solutions** (all used in real systems):

- **Train on NORMAL data only** (most common):
    - Fit causal mechanisms (the "functions") using **historical normal periods** (plenty of data).[^7][^8][^9][^10][^11][^5]
    - During incident: Compare observed (bad) data to "what normal would predict". The biggest mismatch points to root cause.[^12][^13][^7]
    - Works for unseen failures because relations (e.g., PAY_lat = f(DB_lat)) hold in normal times too.[^8][^5][^7]
- **Synthetic data**: Inject faults in staging (e.g., Chaos Monkey) to create "labeled" normal vs. faulty datasets.[^5][^7][^4]
- **Transfer learning**: Pre‑train on similar services/systems.[^7]
- **Online adaptation**: Update models continuously from baselines (EWMA/SARIMA for normals).[^14][^15][^7]
- **Hybrid fallback**: For causal, use graph method (no history needed, just incident window).[^16][^17][^18]

**Reality check**: Papers like CausalRCA/RCD/CRICA fit on normal data and score deviations during incidents — handles "once" cases fine. DoWhy‑GCM explicitly supports this.[^19][^20][^9][^10][^12][^7]

**PoC tip**: Collect 2–4 weeks normal data per metric pair. That's enough for simple regressions/noise models.

## 3. Complex services (multiple APIs/endpoints, averaging hides spikes)

**Problem**: Service‑level avg hides "create_order" latency spike while "get_status" is fine.

**Solution**: Go **fine‑grained** with **span/endpoint metrics** (standard now).

- **Use traces**: OpenTelemetry/Jaeger gives per‑span metrics (per endpoint, DB query, etc.). Aggregate at span level, not service.[^21][^22][^3][^4]
    - Example: PAY_createOrder_latency vs. PAY_getStatus_latency.
- **Endpoint slicing**: Prometheus queries like `histogram_quantile(0.95, rate(pay_service_request_duration_bucket{endpoint="/createOrder"}[5m]))`.[^3][^4]
- **Fine‑grained RCA**: RCAEval benchmark does service + indicator (e.g., specific metric/endpoint).[^6][^4]
    - CausalRCA does "fine‑grained" to specific metrics/endpoints.[^20][^19]
- **Graph adaptation**: Weights per span/endpoint edge (e.g., CH→PAY_createOrder).[^4][^3]

**PoC tip**: OpenTelemetry auto‑tags spans by endpoint/operation. VictoriaMetrics/Prom stores them. ~50–100 "metrics" total, but grouped by tags.

## 4. "Move‑together" (correlation): incident window or historical?

**Both, but incident window for anomaly propagation.**

- **Historical (normal baseline)**: Learn stable relations (e.g., PAY always tracks DB by factor 1.2).[^15][^2][^14][^5]
- **Incident window**: Detect **changed propagation** during failure (key insight: anomaly makes correlations spike or drop).[^23][^2][^16][^14]
    - MicroRCA: Computes edge anomaly scores in incident window.[^14][^15]
    - SparseRCA: ExL anomaly per span in incident traces.[^16]
    - FC‑ADL: Compares FC graphs normal vs. abnormal (centroid graphs).[^2]

**Why incident window?** During normal, correlations are weak (noise). Failure amplifies causal paths (DB spike → PAY spike → CH → FE).[^23][^2][^16][^14]

**Hybrid**: together(A,B) = incident_correlation * historical_correlation (stabilizes).[^2][^5]

**PoC tip**: Use 5–15min incident window (vs. 1–2h normal baseline). Pandas.corr() on time series.

These choices make the system robust — start simple (RED + spans), iterate with traces. For PoC, this fits your Storedog app perfectly.[^24]
