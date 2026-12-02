# Watchdog Story Correlation Algorithms

## 1. Overview

Datadog Watchdog is a built-in AI engine that continuously analyzes telemetry (metrics, traces, logs) to detect anomalies without manual configuration. Detected anomalies are grouped into **Stories** — narrative containers that represent coherent incidents. Each Story is then enriched with automated Root Cause Analysis (RCA) and Impact Analysis.

Pipeline: **Anomaly Detection → Story Construction → RCA Enrichment → Impact Analysis**

## 2. Anomaly Detection Layer

Watchdog uses three ML algorithms for metric anomaly detection ([source](https://www.datadoghq.com/blog/introducing-anomaly-detection-datadog/), [source](https://www.datadoghq.com/blog/early-anomaly-detection-datadog-aiops/)):

| Algorithm | Method | Seasonality | Adaptation Speed | Best For |
|-----------|--------|-------------|------------------|----------|
| **Basic** | Rolling quantile computation | No | Fast | Metrics without seasonal patterns |
| **Agile** | Robust SARIMA (Seasonal Autoregressive Integrated Moving Average) | Yes | Fast | Seasonal metrics with possible level shifts |
| **Robust** | Seasonal-trend decomposition (STL) | Yes | Slow | Stable seasonal metrics with level baseline |

**How bounds work**: Each algorithm computes expected value range (gray band). The `bounds` parameter (1-4) controls band width, where 2-3 captures most normal points. An anomaly is fired when observed value exits the band.

**Additional anomaly types** detected by Watchdog:
- **Log anomalies**: New text patterns, volume changes in existing patterns, error outliers ([source](https://www.datadoghq.com/about/latest-news/press-releases/datadog-expands-its-watchdog-ai-engine-with-root-cause-analysis-and-log-anomaly-detection/))
- **Faulty deployments**: Automatic comparison of pre/post-deployment metrics per code version ([source](https://www.datadoghq.com/blog/watchdog-faulty-kubernetes-deployment/))
- **Infrastructure anomalies**: Kubernetes scheduling latency, pod failures, StatefulSet health ([source](https://www.datadoghq.com/blog/watchdog-enhanced-visibility/))

## 3. Story Construction Algorithm

### 3.1 Story Definition

A Story is a container for a coherent incident. From official documentation ([source](https://www.datadoghq.com/blog/watchdog/), [source](https://www.datadoghq.com/blog/datadog-watchdog-automated-root-cause-analysis/)):

**Story = { Timeframe, Summary, Anomalies, Events, DependencyMap, RCA, Impact }**

Where:
- **Timeframe** — incident time window `[t_start, t_end]`
- **Summary** — plain-language description: which resource, where, how long
- **Anomalies** — grouped anomaly events (metric/log/trace)
- **Events** — correlated change events (deploys, infra changes)
- **DependencyMap** — subgraph of service map showing affected topology
- **RCA** — root cause + critical failure (added by RCA enrichment)
- **Impact** — affected users/views (added by Impact Analysis)

### 3.2 Grouping Criteria

Watchdog groups anomalies into Stories based on ([source](https://www.datadoghq.com/blog/watchdog-enhanced-visibility/), [source](https://www.datadoghq.com/blog/watchdog/)):

1. **Temporal proximity** — anomalies occurring within a similar time window
2. **Topological proximity** — anomalies affecting the same service or correlated services in the dependency map (derived from traces)
3. **Causal relationship** — anomaly in service A that propagates to downstream service B → same story

Datadog states: "Watchdog automatically groups related APM anomalies across services into unified stories" and replaces "multiple separate stories with a single rich one" to reduce noise.

The grouping uses **ML algorithms trained on Datadog's past incidents** ([source](https://www.datadoghq.com/blog/watchdog-enhanced-visibility/)).

### 3.3 Reconstructed Grouping Algorithm

Datadog does not publish the exact algorithm. Based on official descriptions and attached survey documents, the algorithm can be reconstructed as:

**Step 1: Anomaly similarity computation**

For each pair of anomalies `(Ai, Aj)` compute similarity across dimensions:
- `sim_time(Ai, Aj)` — temporal proximity (exponential decay: `exp(-|Δt| / τ)`, where `τ` ≈ 10 min)
- `sim_topo(Ai, Aj)` — topological proximity in service map (`1 / (1 + shortest_path_distance)`)
- `sim_tags(Ai, Aj)` — tag overlap (environment, region, cluster, business transaction)
- `sim_metric(Ai, Aj)` — metric type compatibility (latency↔latency = high, latency↔error = medium)

Combined: `sim(Ai, Aj) = w₁·sim_time + w₂·sim_topo + w₃·sim_tags + w₄·sim_metric`

Suggested weights from survey: `w₁=0.4, w₂=0.3, w₃=0.2, w₄=0.1`

**Step 2: Anomaly graph construction**

Build undirected graph where:
- Nodes = individual anomaly events
- Edges = pairs where `sim(Ai, Aj) ≥ θ` (threshold, suggested `θ=0.5`)

**Step 3: Connected components = Stories**

Each connected component in the anomaly graph becomes a Story. This ensures transitivity: if A is related to B, and B to C, all three form one Story.

**Step 4: Online (streaming) variant**

For real-time operation:
- New anomaly arrives → compute similarity to all anomalies in active Stories
- If `max(sim) ≥ θ` → attach to best-matching Story, update `t_end`
- If matches multiple Stories → merge them
- If no match → create new Story with this anomaly as seed

**Step 5: Event attachment**

Change events (deploys, config changes, infra failures) are attached to a Story if:
- Event timestamp falls within `[t_start - Δ_pre, t_end + Δ_post]` (pre-margin ~10 min, post-margin ~5 min)
- Event entity overlaps with any anomalous entity in the Story

### 3.4 Story Lifecycle

- **Active**: `t_end` keeps extending as new anomalies are attached (within sliding window, ~60 min)
- **Closed**: No new anomalies attached within activity window → Story finalizes
- **Enriched**: RCA and Impact Analysis results attached to the Story

## 4. RCA Enrichment

### 4.1 RCA Structure

Each Story is enriched with three RCA components ([source](https://www.datadoghq.com/blog/datadog-watchdog-automated-root-cause-analysis/), [source](https://docs.datadoghq.com/watchdog/rca/)):

| Component | Definition | Example |
|-----------|-----------|---------|
| **Root Cause** | State change that initiated the causal chain | Faulty code deployment on DB service |
| **Critical Failure** | First observable sign of failure in the causal chain | DB latency spike (p95: 50ms → 800ms) |
| **Impact** | Downstream consequences visible to users | FE error rate increase, affected user count |

### 4.2 Root Cause Types

Watchdog detects the following root cause categories:

1. **Code deployments** — faulty releases introducing errors/latency. Detected by comparing pre/post-deployment metrics per version
2. **Traffic anomalies** — load spikes propagating through service dependencies
3. **Infrastructure failures** — unreachable hosts (e.g., AWS EC2), network issues
4. **Resource exhaustion** — disk full, memory pressure, CPU saturation

### 4.3 RCA Algorithm

Watchdog RCA works by ([source](https://www.datadoghq.com/blog/datadog-watchdog-automated-root-cause-analysis/)):

1. **Topology mapping** — builds/uses service dependency map derived from distributed traces
2. **Normal behavior model** — understands "how components typically interact" (baseline)
3. **Anomaly-to-cause traversal** — when anomalies are detected, traverses the dependency map upstream to find the originating change/failure
4. **Evidence collection** — gathers supporting context: relevant metrics, traces, logs, deployment events

The RCA output includes a **dependency map** highlighting the root cause and showing propagation path through services.

### 4.4 Watchdog Explains (Tag Decomposition)

Complementary to Story-level RCA, **Watchdog Explains** operates on individual metric anomalies ([source](https://www.datadoghq.com/blog/ai-powered-metrics-monitoring/)):

- Compares timeseries across tag groups against the aggregate metric
- Identifies which tag values (e.g., `region:us-east`, `host:db-01`) contribute most to the anomaly
- Uses seasonality-aware comparison (compares Monday 9am with previous Mondays at 9am)

This provides metric-level root cause decomposition within a Story.

## 5. Impact Analysis

Watchdog Impact Analysis automatically links APM anomalies to end-user experience ([source](https://www.datadoghq.com/blog/watchdog-impact-analysis/)):

1. Detects APM anomaly (Story)
2. Cross-references with RUM (Real User Monitoring) data
3. Analyzes latency and error metrics from RUM SDKs
4. Identifies: affected views (pages), affected user count, user details
5. Generates dependency map showing propagation from backend anomaly to frontend impact

## 6. Metric Correlations

Separately from Stories, Watchdog provides a **Metric Correlations** feature ([source](https://www.datadoghq.com/blog/metric-correlations/)):

- When an abnormal metric change is detected, searches for irregularities in other metrics over the same time period
- Scans across: system metrics, dashboard graphs, integration metrics, APM data, custom metrics
- Surfaces candidate causes by finding correlated metric changes

This can feed into Story enrichment by providing additional evidence of correlated system-wide changes.

## 7. Key Observations for Our RCA System

### What is confirmed from official sources:
- Anomaly detection uses SARIMA/STL-based algorithms
- Stories group temporal and topologically related anomalies
- RCA identifies root cause, critical failure, and impact as three components
- Service dependency map (from traces) is central to both grouping and RCA
- ML trained on historical incidents is used for grouping
- Faulty deployment detection uses pre/post metric comparison per code version

### What is NOT published (reconstructed from survey):
- Exact similarity function and weights for anomaly grouping
- Whether connected components or hierarchical clustering is used
- Exact temporal windows for event attachment
- Mathematical formulation of the traversal/causal algorithm
- How Graph RCA and Causal RCA interact within a Story

### Implications for our design:
1. Story construction is a **clustering problem** over anomaly events in a multi-dimensional space (time, topology, tags, metric type)
2. The RCA within a Story is **topology-aware traversal** — follows the service map upstream from symptoms to root cause
3. The three-component RCA output (root cause → critical failure → impact) provides a clear narrative structure
4. Event correlation (deploys, infra changes) provides **the strongest causal signal** and should be prioritized
