# Log-Based Root Cause Analysis: Algorithms & Architecture

<!-- TOC -->
* [Log-Based Root Cause Analysis: Algorithms & Architecture](#log-based-root-cause-analysis-algorithms--architecture)
  * [1. Problem Domain](#1-problem-domain)
  * [2. End-to-End Architecture](#2-end-to-end-architecture)
  * [3. Stage 1 — Collection & Enrichment](#3-stage-1--collection--enrichment)
    * [Role in RCA](#role-in-rca)
    * [How It Works](#how-it-works)
    * [Industry Implementation](#industry-implementation)
  * [4. Stage 2 — Parsing & Normalization](#4-stage-2--parsing--normalization)
    * [Role in RCA](#role-in-rca-1)
    * [Algorithms & Techniques](#algorithms--techniques)
      * [4.1 Grok Parsing](#41-grok-parsing)
      * [4.2 JSON / Key-Value Flattening](#42-json--key-value-flattening)
      * [4.3 Category Processors](#43-category-processors)
  * [5. Stage 3 — Log Template Mining](#5-stage-3--log-template-mining)
    * [Role in RCA](#role-in-rca-2)
    * [5.1 Drain Algorithm](#51-drain-algorithm)
    * [5.2 Spell Algorithm](#52-spell-algorithm)
    * [5.3 LenMa (Length Matters)](#53-lenma-length-matters)
    * [5.4 LogMine](#54-logmine)
    * [Comparison Matrix](#comparison-matrix)
  * [6. Stage 4 — Anomaly Detection on Log Patterns](#6-stage-4--anomaly-detection-on-log-patterns)
    * [Role in RCA](#role-in-rca-3)
    * [6.1 Frequency-Based Anomaly Detection](#61-frequency-based-anomaly-detection)
    * [6.2 New Pattern Detection](#62-new-pattern-detection)
    * [6.3 Semantic Anomaly Detection](#63-semantic-anomaly-detection)
    * [6.4 Log Sequence Anomaly Detection (DeepLog / LogAnomaly)](#64-log-sequence-anomaly-detection-deeplog--loganomaly)
  * [7. Stage 5 — Correlation Engine](#7-stage-5--correlation-engine)
    * [Role in RCA](#role-in-rca-4)
    * [7.1 Temporal Co-occurrence](#71-temporal-co-occurrence)
    * [7.2 Tag-Based Correlation (Datadog Approach)](#72-tag-based-correlation-datadog-approach)
    * [7.3 Cross-Signal Correlation](#73-cross-signal-correlation)
  * [8. Stage 6 — Causal Reasoning](#8-stage-6--causal-reasoning)
    * [Role in RCA](#role-in-rca-5)
    * [8.1 Topology-Based Fault Tree Analysis (Dynatrace Davis)](#81-topology-based-fault-tree-analysis-dynatrace-davis)
    * [8.2 Granger Causality on Log Pattern Time Series](#82-granger-causality-on-log-pattern-time-series)
    * [8.3 Bayesian Network Inference](#83-bayesian-network-inference)
    * [8.4 Graph Neural Networks for RCA (Emerging)](#84-graph-neural-networks-for-rca-emerging)
  * [9. Putting It All Together: RCA Decision Flow](#9-putting-it-all-together-rca-decision-flow)
  * [10. Algorithm Selection Guide](#10-algorithm-selection-guide)
  * [11. Limitations & Open Challenges](#11-limitations--open-challenges)
  * [References](#references)
<!-- TOC -->

## 1. Problem Domain

An incident in a distributed system produces a **cascade of symptoms** across dozens
of services. Logs are the richest — and noisiest — telemetry signal available.
The RCA pipeline must answer a single question:

> **Which log evidence points to the originating fault, not its downstream symptoms?**

This requires a layered architecture where each stage progressively reduces noise
and adds semantic meaning, ultimately feeding a causal reasoning engine.

---

## 2. End-to-End Architecture

```plantuml
 @startuml
title Log Analytics Pipeline - High Level

start

:Raw Logs (TB/day);

:1. COLLECTION & ENRICHMENT;
note right
Agent-side: tail, filter,
enrich with entity metadata
end note

:2. PARSING & NORMALIZATION;
note right
Extract structure from unstructured text
(Grok, regex, JSON flattening)
end note

:3. TEMPLATE MINING;
note right
Cluster millions of lines into thousands of patterns
(Drain, Spell, LenMa, LogMine)
end note

:4. ANOMALY DETECTION;
note right
Detect deviations in pattern frequency,
new patterns, semantic anomalies
end note

:5. CORRELATION ENGINE;
note right
Link log anomalies to metrics,
traces, changes, topology
end note

:6. CAUSAL REASONING;
note right
Distinguish root cause from symptoms
using dependency graphs,
temporal ordering, fault-tree analysis
end note

:RCA Verdict
(ranked root causes with supporting evidence);

stop

@enduml

```

Each stage is described below with its core algorithms.

---

## 3. Stage 1 — Collection & Enrichment

### Role in RCA

Raw logs are useless without **context**. A line like `"connection refused"` means
nothing until you know *which host*, *which service*, *which deployment version*
produced it. Enrichment attaches this context at the edge.

### How It Works

| Step | Description |
|------|-------------|
| **Tail-based collection** | Agent reads log files via `inotify`/`ReadDirectoryChanges`, streams new lines |
| **Source tagging** | Attach host, container, pod, service, environment, version labels |
| **Timestamp normalization** | Parse and convert all timestamps to UTC epoch with nanosecond precision |
| **Multiline aggregation** | Reassemble stack traces and multiline messages (regex-based boundary detection) |
| **Sampling / filtering** | Drop debug-level noise at the edge to reduce volume before transmission |

### Industry Implementation

- **Datadog Agent**: Local pipelines with configurable processors; auto-detection of
  log source (Docker, systemd, file) and automatic tag injection.
- **Dynatrace OneAgent**: Deep process-level instrumentation; logs are automatically
  bound to Smartscape entities (host > process group > service).

---

## 4. Stage 2 — Parsing & Normalization

### Role in RCA

Convert heterogeneous text into **structured key-value fields** so downstream
algorithms can operate on typed data rather than raw strings.

### Algorithms & Techniques

#### 4.1 Grok Parsing

**What it is**: Named regex patterns composed hierarchically.

```
# Pattern definition
TIMESTAMP  %{YEAR}-%{MONTHNUM}-%{MONTHDAY} %{TIME}
LOGLEVEL   (DEBUG|INFO|WARN|ERROR|FATAL)

# Rule
%{TIMESTAMP:timestamp} %{LOGLEVEL:level} \[%{DATA:service}\] %{GREEDYDATA:message}
```

**Role in RCA**: Extracts `level`, `service`, `error_type`, `status_code`,
`duration_ms` etc. — the fields that anomaly detection operates on.

**Complexity**: O(n) per line where n = line length; the bottleneck is regex
backtracking on pathological patterns.

#### 4.2 JSON / Key-Value Flattening

Structured logs (JSON lines) are flattened into a normalized schema:

```json
{"req": {"method": "POST", "path": "/api/v2/users"}, "res": {"status": 503}}
```
becomes:
```
req.method = POST
req.path   = /api/v2/users
res.status = 503
```

#### 4.3 Category Processors

Rule-based classifiers that tag parsed logs with semantic categories:

```
IF res.status >= 500          -> category = "server_error"
IF message CONTAINS "timeout" -> category = "timeout"
IF message CONTAINS "OOM"     -> category = "memory_exhaustion"
```

**Role in RCA**: Creates a finite vocabulary of failure modes that causal reasoning
can operate on.

---

## 5. Stage 3 — Log Template Mining

### Role in RCA

This is the **most critical algorithmic stage** for log-based RCA. It solves the
fundamental problem: millions of unique log lines are actually instances of a small
number of **templates** (patterns). Template mining reduces the search space by
3-4 orders of magnitude.

### 5.1 Drain Algorithm

**Paper**: He et al., "Drain: An Online Log Parsing Approach with Fixed Depth Tree" (ICWS 2017)

**How it works**:

```
Input:  "Connection to db-master-01 timed out after 30s"
        "Connection to db-replica-03 timed out after 45s"

Output: Template = "Connection to <*> timed out after <*>"
        Events   = [("db-master-01", "30s"), ("db-replica-03", "45s")]
```

**Algorithm**:

1. **Preprocess**: Tokenize by whitespace; apply domain regex to mask obvious
   variables (IPs, hex strings, UUIDs, numbers).

2. **Fixed-depth tree routing**:
   ```
   Level 1: Route by log length (number of tokens)
   Level 2: Route by first token value
   Level 3: Route by second token value (configurable depth)
   Leaf:    List of existing template candidates
   ```

3. **Leaf matching**: At the leaf, compute similarity between the incoming log
   and each candidate template:
   ```
   similarity = (number of matching constant tokens) / (total tokens)
   ```
   If similarity > threshold (typically 0.5), merge the log into that template
   (replacing mismatched tokens with `<*>`). Otherwise, create a new template.

**Properties**:
- **Online**: Processes one log line at a time, no batch requirement
- **Time complexity**: O(1) amortized per log line (fixed-depth tree lookup)
- **Space complexity**: O(T) where T = number of unique templates (typically 10^2 - 10^4)
- **Accuracy**: ~95%+ on standard benchmarks (LogHub dataset)

**Why it matters for RCA**: Once logs are reduced to templates, you can track
**template frequency over time** as a time series and apply standard anomaly
detection.

### 5.2 Spell Algorithm

**Paper**: Du & Li, "Spell: Streaming Parsing of System Event Logs" (ICDM 2016)

**How it works**: Uses **Longest Common Subsequence (LCS)** between incoming log
lines and existing templates.

```
Existing template: "User * logged in from *"
New log line:      "User alice logged in from 10.0.0.1"
LCS:               "User logged in from"  (matches)
```

**Algorithm**:
1. For each new log line, compute LCS with all existing templates
2. If `len(LCS) / len(new_line) > threshold`, merge into that template
3. Otherwise, create a new template from the log line

**Properties**:
- **Time complexity**: O(T * n^2) per line where T = templates, n = line length
  (LCS is O(n^2) via dynamic programming)
- **More accurate** than Drain on logs with high positional variance
- **Slower** than Drain — not ideal for very high-throughput streams

### 5.3 LenMa (Length Matters)

**Paper**: Shima, "Length Matters: Clustering System Log Messages" (2016)

**Key insight**: Rather than comparing token values, compare the **length vector**
of tokens. Variable tokens (IPs, IDs) have inconsistent lengths; constant tokens
(keywords) have consistent lengths.

```
"Error in module auth: timeout after 30s"    -> lengths: [5, 2, 6, 4, 7, 5, 3]
"Error in module auth: timeout after 120s"   -> lengths: [5, 2, 6, 4, 7, 5, 4]
                                                                          ^^^
                                                          (only variable differs)
```

**Properties**:
- Very fast (integer comparison only)
- Less accurate on short logs where length is ambiguous
- Good as a **first-pass filter** before more expensive matching

### 5.4 LogMine

**Paper**: Hamooni et al., "LogMine: Fast Pattern Recognition for Log Analytics" (CIKM 2016)

**How it works**: Hierarchical clustering with a custom distance function that
considers token type (word vs. number vs. special), position, and frequency.

**Properties**:
- Batch-oriented (processes chunks of logs)
- Produces a **hierarchy** of templates at different granularities
- Useful for exploratory analysis; less suited for real-time streaming

### Comparison Matrix

| Algorithm | Mode    | Speed     | Accuracy | Best For |
|-----------|---------|-----------|----------|----------|
| Drain     | Online  | Very fast | High     | Real-time streaming at scale |
| Spell     | Online  | Moderate  | Very high| Logs with high structural variance |
| LenMa    | Online  | Fast      | Moderate | First-pass filtering |
| LogMine   | Batch   | Moderate  | High     | Offline exploratory analysis |

---

## 6. Stage 4 — Anomaly Detection on Log Patterns

### Role in RCA

Once logs are reduced to template time series, anomaly detection identifies
**which patterns deviate from normal behavior** during an incident window.

### 6.1 Frequency-Based Anomaly Detection

**Approach**: For each template, maintain a baseline of expected event count per
time window (e.g., 1-minute buckets).

```
Template: "Connection to <*> refused"

Normal baseline:  ~5 events/min  (stddev = 2)
Incident window:  4,500 events/min

Z-score = (4500 - 5) / 2 = 2247.5   --> ANOMALY
```

**Algorithms used**:
- **Z-score / modified Z-score** (simple, fast)
- **ARIMA / Holt-Winters** for templates with seasonal patterns (e.g., daily traffic cycles)
- **Robust PCA** for detecting anomalies across many template series simultaneously

**Datadog implementation**: Watchdog uses **agile/robust anomaly detection** that
combines ARIMA forecasting with MAD (Median Absolute Deviation) bounds.

**Dynatrace implementation**: Davis uses **adaptive baselining** — per-entity,
per-template baselines that account for time-of-day, day-of-week, and deployment
changes.

### 6.2 New Pattern Detection

**What it is**: A template that has **never been observed** during normal operations
appears during an incident.

```
Normal templates (learned over 30 days):
  T1: "Request processed in <*>ms"
  T2: "Cache miss for key <*>"
  T3: "Connection established to <*>"

Incident: NEW template appears -->
  T_new: "FATAL: out of memory, cannot allocate <*> bytes"
```

**Algorithm**:
1. Maintain a **template registry** with first-seen timestamps
2. Any template first seen within the incident window is flagged
3. Weight by severity: new ERROR/FATAL templates rank higher than new INFO templates

**Why it matters**: New patterns are extremely strong RCA signals. A never-before-seen
error template appearing 30 seconds before a latency spike is likely causal.

### 6.3 Semantic Anomaly Detection

**Approach**: Beyond frequency, analyze the **content** of variable fields within
a template.

```
Template: "Query completed in <*>ms"

Normal: variable values = [12, 15, 8, 20, 11, ...]
Incident: variable values = [12, 15, 3400, 5200, 8100, ...]
```

**Algorithm**: Apply standard numerical anomaly detection (IQR, Z-score, percentile)
to the extracted variable values within each template.

### 6.4 Log Sequence Anomaly Detection (DeepLog / LogAnomaly)

**Paper**: Du et al., "DeepLog: Anomaly Detection and Diagnosis from System Logs" (CCS 2017)

**Approach**: Model the **sequence of log templates** as a time series and use an
LSTM to predict the next expected template. If the actual next template has low
probability under the model, it is anomalous.

```
Normal sequence:   T1 -> T3 -> T2 -> T1 -> T3 -> T2   (periodic pattern)
Anomalous sequence: T1 -> T3 -> T7 -> T_new -> T2      (unexpected T7, T_new)
```

**Architecture**:
```
Input:  Window of k previous template IDs  [T1, T3, T2]
Model:  LSTM (hidden_size=64, num_layers=2)
Output: Probability distribution over all templates P(T_next | T_{t-k}...T_t)

Anomaly: P(T_actual) < threshold
```

**Properties**:
- Captures **ordering dependencies** that frequency-based methods miss
- Requires training data from normal operation
- Computationally expensive; typically applied to critical services only
- Used selectively in both Datadog and Dynatrace for high-value service paths

---

## 7. Stage 5 — Correlation Engine

### Role in RCA

Anomaly detection produces a set of **candidate anomalies** across multiple
services and telemetry types. The correlation engine groups them into
**incident clusters**.

### 7.1 Temporal Co-occurrence

**Algorithm**: Group anomalies whose onset times fall within a configurable
window (e.g., +/- 5 minutes).

```
t=0:00  Anomaly: error rate spike on service-A
t=0:12  Anomaly: new log pattern "OOM" on host-7
t=0:15  Anomaly: latency spike on service-B
t=0:18  Anomaly: log pattern "connection refused" spike on service-C
t=3:00  Anomaly: disk usage alert on host-12  (outside window — separate incident)
```

Result: First four anomalies grouped as one incident.

**Refinement**: Weight anomalies by **lead time** — the earliest anomaly is more
likely to be the root cause.

### 7.2 Tag-Based Correlation (Datadog Approach)

**Algorithm**: Compute similarity between anomalies based on shared tags.

```
Anomaly A: {service:payment, host:web-03, env:prod, version:2.4.1}
Anomaly B: {service:payment, host:web-03, env:prod, version:2.4.1}
Anomaly C: {service:auth,    host:db-01,  env:prod, version:1.8.0}

Jaccard(A, B) = 4/4 = 1.0   --> strongly correlated
Jaccard(A, C) = 1/7 = 0.14  --> weakly correlated
```

Combined with temporal co-occurrence, this produces **incident stories** — groups
of related anomalies with shared context.

### 7.3 Cross-Signal Correlation

Link log anomalies with:

| Signal | Correlation Method |
|--------|--------------------|
| **Metrics** | Same entity + temporal overlap (log error spike + CPU spike on same host) |
| **Traces** | Trace ID embedded in logs links specific errors to request paths |
| **Deployments** | Change events within the incident window (deploy of version X → new error pattern) |
| **Alerts** | Alert firing time vs. log anomaly onset |

---

## 8. Stage 6 — Causal Reasoning

### Role in RCA

This is the final and most important stage: **determining which correlated anomaly
is the root cause vs. a downstream symptom.**

### 8.1 Topology-Based Fault Tree Analysis (Dynatrace Davis)

**How it works**:

1. **Build dependency graph**: From auto-discovered topology
   ```
   [Browser] -> [Frontend] -> [API Gateway] -> [Payment Service] -> [PostgreSQL]
                                             -> [Auth Service]    -> [Redis]
   ```

2. **Map anomalies to graph nodes**:
   ```
   Frontend:        latency anomaly (detected at t=0:15)
   API Gateway:     error rate anomaly (detected at t=0:12)
   Payment Service: new "connection refused" log pattern (detected at t=0:08)
   PostgreSQL:      "max connections exceeded" log pattern (detected at t=0:02)
   ```

3. **Traverse graph upstream**: Starting from the most visible symptom (frontend
   latency), walk the dependency graph toward the deepest upstream anomaly.

4. **Root cause verdict**:
   ```
   PostgreSQL "max connections exceeded" (t=0:02)
     -> caused Payment Service "connection refused" (t=0:08)
       -> caused API Gateway errors (t=0:12)
         -> caused Frontend latency (t=0:15)
   ```

**Algorithm (simplified)**:

```
function findRootCause(graph, anomalies):
    candidates = anomalies sorted by (depth_in_graph DESC, onset_time ASC)

    for candidate in candidates:
        if all downstream anomalies are reachable from candidate:
            if candidate.onset_time <= min(downstream.onset_times):
                return candidate as root_cause

    return candidate with earliest onset_time  # fallback
```

**Properties**:
- **Deterministic**: Given the same topology and anomalies, always produces the
  same result (no probabilistic uncertainty)
- **Requires accurate topology**: Garbage topology → garbage RCA
- **Handles multi-root**: Can identify multiple independent root causes in the
  same incident

### 8.2 Granger Causality on Log Pattern Time Series

**What it is**: Statistical test for whether one time series **predictively causes**
another.

```
H0: Past values of template_A frequency do NOT help predict template_B frequency
H1: Past values of template_A frequency DO help predict template_B frequency

If we reject H0 (p < 0.05): template_A Granger-causes template_B
```

**Algorithm**:
1. Convert each anomalous log template to a frequency time series (1-min buckets)
2. For each pair (A, B), fit two autoregressive models:
   - Restricted:  `B(t) = a1*B(t-1) + a2*B(t-2) + ... + noise`
   - Unrestricted: `B(t) = a1*B(t-1) + ... + b1*A(t-1) + b2*A(t-2) + ... + noise`
3. F-test comparing residuals: if unrestricted is significantly better, A → B

**Properties**:
- Discovers causal direction without topology (useful when topology is incomplete)
- Requires sufficient time-series history (at least 30-50 data points)
- Cannot distinguish true causation from common-cause confounding

### 8.3 Bayesian Network Inference

**Approach**: Model the joint probability distribution of anomalies across services
as a Bayesian network, then infer the most likely root cause given observed evidence.

```
P(root_cause | observed_anomalies) ∝ P(observed_anomalies | root_cause) * P(root_cause)

Prior P(root_cause):
  - Weighted by historical incident frequency per service
  - Boosted if a deployment occurred recently

Likelihood P(anomalies | root_cause):
  - Based on topology (downstream services should show symptoms)
  - Based on temporal ordering (cause precedes effect)
```

**Used by**: Dynatrace (as a complement to deterministic fault-tree analysis for
cases where topology is ambiguous).

### 8.4 Graph Neural Networks for RCA (Emerging)

**Approach**: Encode the service dependency graph and per-node anomaly features
into a GNN, trained on historical incidents with known root causes.

```
Node features:  [log_anomaly_score, metric_anomaly_score, error_rate, latency_p99]
Edge features:  [call_rate, error_rate, latency_contribution]
Label:          binary (is_root_cause / is_not_root_cause)

Model: GraphSAGE / GAT with node-level classification head
```

**Properties**:
- Learns complex causal patterns from historical data
- Requires labeled incident data (expensive to obtain)
- Active research area; beginning to appear in production systems

---

## 9. Putting It All Together: RCA Decision Flow

```plantuml
@startuml
title Log-centric RCA pipeline (per incident)

start

:INCIDENT DETECTED
(alert fires or user reports);

:[1] Collect logs
from incident time window
(t - 10min to t + 5min)
across all services in the
affected dependency subgraph;

:[2] Parse & mine templates (Drain);
note right
Result: Template frequency
time series per service
end note

:[3] Detect anomalies;
note right
- Frequency spikes/drops (Z-score, ARIMA)
- New templates (registry lookup)
- Sequence anomalies (LSTM, if available)
end note

:[4] Filter & rank anomaly candidates;
note right
- Discard anomalies outside the causal window
- Weight by: severity, novelty,
  lead-time before impact
end note

:[5] Correlate with non-log signals;
note right
- Match to metric anomalies on same entity
- Match to deployment/change events
- Match to trace error spans
end note

:[6] Apply causal reasoning;
note right
- Topology traversal (find deepest upstream anomaly)
- Temporal ordering (cause must precede effect)
- Granger causality (if topology is incomplete)
end note

:[7] Produce RCA verdict;
note right
- Ranked list of probable root causes
- Supporting log evidence
  (specific template + sample lines)
- Causal chain narrative
  (A caused B caused C)
end note

stop

@enduml

```

---

## 10. Algorithm Selection Guide

| Scenario | Recommended Approach | Rationale |
|----------|---------------------|-----------|
| High-volume streaming (>100K events/sec) | Drain + Z-score | Speed is critical; Drain is O(1) per line |
| Structurally diverse logs | Spell + frequency analysis | LCS handles positional variance better |
| Strong topology knowledge | Fault-tree traversal (Davis-style) | Deterministic, explainable |
| Weak/missing topology | Granger causality + temporal ordering | Discovers causal structure from data |
| Historical incident corpus available | GNN or Bayesian inference | Learns from past incidents |
| Need for explainability | Topology traversal + template evidence | Produces human-readable causal chains |
| Critical service paths | DeepLog (LSTM sequence model) | Catches ordering anomalies that frequency misses |

---

## 11. Limitations & Open Challenges

1. **Log quality dependency**: Template mining accuracy degrades on poorly formatted
   or extremely dynamic log messages (e.g., logs with embedded JSON blobs).

2. **Topology completeness**: Causal reasoning is only as good as the dependency
   graph. Async communication (queues, event buses) is often missing.

3. **Multi-root cause incidents**: When two independent failures coincide,
   separating them requires careful analysis that most algorithms handle poorly.

4. **Concept drift**: Log templates evolve as code changes. Template registries
   need continuous retraining or incremental updates.

5. **Cross-organization logs**: Logs from third-party services or cloud providers
   may not be parseable or correlatable with internal telemetry.

6. **Latent causes**: Some root causes (e.g., gradual memory leak) manifest in
   logs long after the originating event, breaking temporal causality assumptions.

---

## References

- He, P. et al. (2017). *Drain: An Online Log Parsing Approach with Fixed Depth Tree*. ICWS.
- Du, M. & Li, F. (2016). *Spell: Streaming Parsing of System Event Logs*. ICDM.
- Shima, K. (2016). *Length Matters: Clustering System Log Messages using Length of Words*. AINA.
- Hamooni, H. et al. (2016). *LogMine: Fast Pattern Recognition for Log Analytics*. CIKM.
- Du, M. et al. (2017). *DeepLog: Anomaly Detection and Diagnosis from System Logs*. CCS.
- Meng, W. et al. (2019). *A Survey on Log Parsing Approaches*. IEEE Access.
- Soldani, J. & Brogi, A. (2022). *Anomaly Detection and Failure Root Cause Analysis in (Micro)Service-Based Cloud Applications: A Survey*. ACM Computing Surveys.
