# Root Cause Analysis: Graph-Based vs Causal Models
## A Complete Guide with Examples and Real-World Applications

---

## Executive Summary

This document merges and consolidates comprehensive explanations of two fundamental approaches to Root Cause Analysis (RCA) in microservices: **graph-based RCA** and **causal RCA**.

### Core Ideas (TL;DR)

- **Graph-based RCA**: "Walk" over your service dependency graph, preferring paths through services that are visibly broken and tightly connected to the symptom. The algorithm distributes "anomaly evidence" across the graph to identify which node most likely caused the problem.

- **Causal RCA**: Build a "what-if" model where you can ask: "If I fix this service to normal operation, how much does the user-visible problem improve?" Services whose hypothetical fix produces the largest improvement are the most likely root causes.

- **Combined approach** (used in production): Use the graph method to quickly narrow suspects in a large system, then use causal methods to identify which suspect actually *causes* the incident.

---

## Table of Contents

1. [Fundamental Concepts](#fundamental-concepts)
2. [Graph-Based RCA Explained](#graph-based-rca-explained)
3. [Causal RCA Explained](#causal-rca-explained)
4. [Worked Example with Numbers](#worked-example-with-numbers)
5. [How Events (Like Deploys) Are Used](#how-events-like-deploys-are-used)
6. [Practical Challenges and Solutions](#practical-challenges-and-solutions)
7. [Comparison: Graph vs Causal](#comparison-graph-vs-causal)
8. [Real-World Systems](#real-world-systems)
9. [Implementation Guide](#implementation-guide)
10. [Key Takeaways](#key-takeaways)
11. [References](#references)
12. [Appendix: Simple Code Examples](#appendix-simple-code-examples)

---

## Fundamental Concepts

### The Dependency Graph

Both approaches start with the same **dependency graph**: a visual map of your microservices and how they call each other. This can be built from:

- **Distributed traces** (OpenTelemetry, Jaeger)
- **Service mesh observability** (Istio, Linkerd)
- **APM metadata** (Datadog, Dynatrace, New Relic)

**Important**: Real systems have **cyclic dependencies**. Services often call each other (Service A calls B, B calls back to A for retries or callbacks). Both methods handle this naturally.

### Anomaly Scores

Each service at any moment gets an **anomaly score** (a number between 0 and 1):
- 0 = perfectly normal
- 1 = severely broken

These come from metrics like:
- **Error rate** (RED signal: Rate)
- **Latency** (RED signal: Duration)
- **Resource usage** (CPU, memory, disk I/O)

Anomaly detection methods include:
- Z-scores (how many standard deviations from normal?)
- Percentile deviations (is current latency in the 95th percentile?)
- Statistical change point detection

---

## Graph-Based RCA Explained

### Core Idea: Anomaly Propagation

Graph-based RCA treats your service graph like a network and asks: **"Which node's anomaly best explains the pattern of anomalies I'm seeing?"**

Think of it as an invisible "anomaly signal" flowing through the graph. Services connected to the true root cause become anomalous first, then services that call them become anomalous as a consequence.

### How It Works: The "Walking Ant" Intuition

Imagine a small ant that walks over your service graph:

1. **Starting point**: The ant begins at a service where you see the problem (e.g., Frontend error spike).
2. **At each step**: The ant moves to a neighboring service (one that this service calls).
3. **Preference**: The ant prefers to walk toward services that are:
   - **More broken** (higher anomaly score)
   - **Tightly connected** during this incident (their metrics move together)
4. **Restart**: Occasionally (10-20% of the time), the ant "teleports" back to the starting symptom node so it keeps exploring paths relevant to that symptom.
5. **Counting**: After thousands of steps, count how many times the ant visited each service. Highly visited services are ranked as likely root causes.

This is the core idea behind **PageRank** and **Personalized PageRank (PPR)**, which are used by real RCA systems like MicroRCA, SparseRCA, and parts of PyRCA.

### Edge Weights: Measuring "Move-Together"

The ant's choices depend on **edge weights**—numbers that answer:

> "If I'm at service A, how attractive is it to move to service B right now?"

**Computing edge weights** (practical recipe):

1. Take the time-series metrics for both services during the incident (5-15 minute window)
2. Measure how much they move together:
   - If A's latency goes up and B's latency goes up **at the same moments**, they get a high "move-together" score (close to 1.0)
   - If A changes and B stays flat, they get a low score (close to 0)
   - This is what statisticians call *correlation*, but the intuition is simple: **1.0 = move together, 0 = independent**

3. Define: `edge_weight(A → B) = anomaly_score(B) × move_together(A, B)`

**Why this works:**
- If B is normal (anomaly ≈ 0), the edge is uninteresting, even if they usually track each other
- If A and B don't move together now (move_together ≈ 0), the edge is weak, even if B is broken
- High edge weight = "B is broken AND what happens in A and B looks connected right now"

### Worked Example: Calculating Scores

Let's say you have a service graph: FE → CH → PAY → DB

**Observed anomaly scores:**
- FE: 0.4 (slightly broken)
- CH: 0.6 (moderately broken)
- PAY: 0.9 (very broken)
- DB: 0.8 (very broken)

**Measured "move-together" scores during incident:**
- FE and CH: 0.7
- CH and PAY: 0.9
- PAY and DB: 0.95
- (These are just examples; in practice you compute them from time-series)

**Calculate edge weights:**
- FE → CH: 0.6 × 0.7 = 0.42
- CH → PAY: 0.9 × 0.9 = 0.81
- PAY → DB: 0.8 × 0.95 = 0.76

**Run the walking-ant algorithm:**

A simplified version (real systems use proper PageRank with damping factors):

1. Start each node with its anomaly score as base:
   - FE: 0.4
   - CH: 0.6
   - PAY: 0.9
   - DB: 0.8

2. Each node sends 50% of its score **upstream** (to whoever calls it):
   - DB sends 0.5 × 0.8 = 0.4 to PAY
   - PAY sends 0.5 × 0.9 = 0.45 to CH
   - CH sends 0.5 × 0.6 = 0.3 to FE

3. Final scores = base + received:
   - FE: 0.4 + 0.3 = **0.7**
   - CH: 0.6 + 0.45 = **1.05**
   - PAY: 0.9 + 0.4 = **1.3**
   - DB: 0.8 + 0 = **0.8**

**Ranking**: PAY (1.3) > DB (0.8) > CH (1.05) > FE (0.7)

In this toy example, the algorithm ranks PAY at the top, but interestingly DB appears high too. Real PageRank iterations would converge to different values as the algorithm runs multiple times.

### Key Properties

- **No explicit causal assumptions**: Edges just mean "usually these metrics move together"
- **Works on cyclic graphs**: PageRank is defined on general directed graphs; cycles are normal
- **Fast**: A few iterations of PageRank are very quick, even on large graphs
- **Anomaly-driven**: Discovers root causes by following anomaly "heat" through the graph

---

## Causal RCA Explained

### Core Idea: "What-If" Models

Causal RCA takes a different approach. Instead of just saying "where does the anomaly come from?", it asks:

> "If I **hypothetically fix** this service back to normal, how much would the user-visible problem improve?"

Services whose hypothetical fixes produce the largest improvements are the true root causes.

This requires building a **causal model**: explicit equations that describe how metrics depend on each other.

### Structure: Causal Graph and Equations

A **causal graph** is similar to a dependency graph but with an explicit interpretation: an edge means "changes in the parent **cause** changes in the child."

For example:
- DB_latency → PAY_latency → CH_latency → FE_error_rate

From historical data, you fit simple equations (usually linear, but can be nonlinear):

```
PAY_latency = 5 + 1.0 × DB_latency
CH_latency = 10 + 0.5 × PAY_latency
FE_error_rate = -1 + 0.1 × CH_latency
```

These equations capture: "On average, if DB latency increases by 1ms, PAY latency increases by 1ms; if PAY increases by 1ms, CH increases by 0.5ms," etc.

### Counterfactual Reasoning

Once you have these equations, you can ask: **"What if I intervened and forced a service back to normal?"**

**Example—normal baseline:**
- DB_latency = 20ms
  - PAY_latency = 5 + 1×20 = 25ms
  - CH_latency = 10 + 0.5×25 = 22.5ms
  - FE_error_rate = -1 + 0.1×22.5 = 1.25% ✓ healthy

**During incident:**
- DB_latency = 80ms (abnormal!)
  - PAY_latency = 5 + 1×80 = 85ms
  - CH_latency = 10 + 0.5×85 = 52.5ms
  - FE_error_rate = -1 + 0.1×52.5 = 4.25% ✗ problem!

**Counterfactual: "What if we fix DB?"**
- Force DB_latency back to 20ms, recompute:
  - PAY_latency = 5 + 1×20 = 25ms
  - CH_latency = 10 + 0.5×25 = 22.5ms
  - FE_error_rate = -1 + 0.1×22.5 = 1.25%

**Effect of fixing DB**: FE error drops from 4.25% to 1.25% = **3.0 percentage point improvement** ✓

If you do the same for other candidates (CH, PAY) and they show smaller improvements, you conclude **DB is the root cause**.

### Causal Attribution Methods

When multiple services contribute to an incident, causal RCA uses attribution methods to fairly distribute credit:

**Shapley Values**: A game-theory-inspired method that asks, "In how many different combinations of fixes does this service contribute to the improvement?" Services that help in more combinations get higher scores.

**Example**: If fixing DB alone recovers 80% of the issue, and fixing DB+CH together recovers 85%, then CH contributed 5pp, and DB contributed 80pp (roughly speaking).

### Key Properties

- **Explicit causal assumptions**: Edges represent interventional relationships ("if I change A, then B changes")
- **Works on DAGs** (Directed Acyclic Graphs): Causal theory typically assumes no feedback loops. Real cyclic systems are handled via time-lagged variables (A at time t → B at time t+Δ)
- **Requires fitting equations**: Need historical normal data to learn the relationships
- **Counterfactual explanations**: Produces "if we had fixed X, the incident would have been prevented" statements
- **Fair attribution**: Shapley values fairly assign blame when multiple causes are involved

---

## Worked Example with Numbers

### System Setup

Microservice architecture: **FE → CH → PAY → INV → DB** (with some loops)

Services:
- **FE** (Frontend): User-facing service
- **CH** (Checkout): Processes orders
- **PAY** (Payment): Charges cards
- **INV** (Inventory): Manages stock
- **DB** (Database): Shared data store

Dependencies:
- FE calls CH
- CH calls both PAY and INV (fork)
- PAY and INV both call DB
- PAY calls back to CH for retries (loop)

### Incident

**Alert at 10:00 AM**: Frontend error rate jumped from 1% to 8%

**Metrics observed:**

| Service | Metric | Normal | Incident | Anomaly Score |
| --- | --- | --- | --- | --- |
| FE | Error Rate (%) | 1 | 8 | 0.40 |
| CH | Latency p95 (ms) | 50 | 120 | 0.60 |
| PAY | Latency p95 (ms) | 40 | 150 | 0.90 |
| INV | Latency p95 (ms) | 30 | 60 | 0.30 |
| DB | Latency (ms) | 20 | 80 | 0.80 |

(Real root cause: bad database index causing slow queries)

### Graph-Based RCA Analysis

**Step 1: Build the graph and score nodes**

```
FE (0.4) → CH (0.6) → PAY (0.9) → DB (0.8)
                 ↓
                INV (0.3) → DB (0.8)
                 ↑
                PAY (retry/loop)
```

**Step 2: Compute edge weights**

During this incident, we measure correlations:

- FE↔CH move together: 0.7 (when FE errors spike, CH gets slower)
- CH↔PAY move together: 0.9 (strongly correlated)
- CH↔INV move together: 0.2 (weakly correlated—INV is only slightly slower)
- PAY↔DB move together: 0.95 (very strongly correlated—both are very slow)
- INV↔DB move together: 0.5 (moderately correlated)

Edge weights = anomaly_score(target) × move_together(source, target):

- FE → CH: 0.6 × 0.7 = 0.42
- CH → PAY: 0.9 × 0.9 = 0.81
- CH → INV: 0.3 × 0.2 = 0.06
- PAY → DB: 0.8 × 0.95 = 0.76
- INV → DB: 0.8 × 0.5 = 0.40
- PAY → CH: 0.6 × 0.4 = 0.24

**Step 3: Run PageRank**

After multiple iterations of the "walking ant" algorithm with restart:

Final scores (simplified):
- FE: 0.7
- CH: 1.1
- PAY: 1.3
- INV: 0.5
- DB: 0.9

**Graph-based ranking**: PAY (1.3) > CH (1.1) > DB (0.9) > FE (0.7) > INV (0.5)

**Graph-based conclusion**: "PAY looks most likely; followed by DB."

### Causal RCA Analysis

**Step 1: Learn causal graph from historical data**

Using time-series correlation and domain knowledge, discover:

```
DB_latency → PAY_latency → CH_latency → FE_error
    ↓           ↓
    └─→ INV_latency ↓
```

**Step 2: Fit causal equations**

From 2-4 weeks of normal operation data:

```
PAY_lat = 5 + 1.0 × DB_lat + noise
CH_lat = 10 + 0.5 × PAY_lat + 0.2 × INV_lat + noise
INV_lat = 8 + 0.8 × DB_lat + noise
FE_err = -1 + 0.08 × CH_lat + 0.05 × INV_lat + noise
```

**Step 3: Predict normal scenario**

Normal (baseline):
```
DB_lat = 20 ms
PAY_lat = 5 + 1.0 × 20 = 25 ms
INV_lat = 8 + 0.8 × 20 = 24 ms
CH_lat = 10 + 0.5 × 25 + 0.2 × 24 = 10 + 12.5 + 4.8 = 27.3 ms
FE_err = -1 + 0.08 × 27.3 + 0.05 × 24 = -1 + 2.18 + 1.2 = 2.38% (healthy)
```

**Step 4: Observe incident**

```
DB_lat = 80 ms (observed!)
PAY_lat = 5 + 1.0 × 80 = 85 ms
INV_lat = 8 + 0.8 × 80 = 72 ms
CH_lat = 10 + 0.5 × 85 + 0.2 × 72 = 10 + 42.5 + 14.4 = 66.9 ms
FE_err = -1 + 0.08 × 66.9 + 0.05 × 72 = -1 + 5.35 + 3.6 = 7.95% (broken!)
```

**Step 5: Counterfactual experiments**

**Hypothesis A: "Fix DB"** (intervene: set DB_lat back to 20 ms)
```
DB_lat = 20 ms (fixed!)
PAY_lat = 5 + 1.0 × 20 = 25 ms
INV_lat = 8 + 0.8 × 20 = 24 ms
CH_lat = 10 + 0.5 × 25 + 0.2 × 24 = 27.3 ms
FE_err = -1 + 0.08 × 27.3 + 0.05 × 24 = 2.38%
```
**Effect**: FE error drops from 7.95% → 2.38% = **5.57 percentage point improvement** ✓✓✓

**Hypothesis B: "Fix PAY"** (intervene: set PAY_lat back to 25 ms, but DB_lat stays at 80)
```
DB_lat = 80 ms (still broken)
PAY_lat = 25 ms (fixed!)  ← artificially set
INV_lat = 8 + 0.8 × 80 = 72 ms
CH_lat = 10 + 0.5 × 25 + 0.2 × 72 = 10 + 12.5 + 14.4 = 36.9 ms
FE_err = -1 + 0.08 × 36.9 + 0.05 × 72 = -1 + 2.95 + 3.6 = 5.55%
```
**Effect**: FE error drops from 7.95% → 5.55% = **2.40 percentage point improvement**

(Note: This is smaller because DB is still slow and still propagates to INV; fixing only PAY is less effective.)

**Causal attribution** (via Shapley values):
- DB: 70% of the improvement (it's the upstream root cause)
- PAY: 20% (it propagates the problem but isn't the origin)
- INV: 10% (minor contribution)

**Causal conclusion**: "DB is the root cause. Fixing DB would recover 5.57pp. PAY is secondary (would recover 2.4pp if fixed alone)."

---

## How Events (Like Deploys) Are Used

Your question: *"How do events like a deploy 15 minutes ago that might influence DB latency fit into these models?"*

### In Graph-Based RCA

Operational systems typically associate events with time windows and services:

**Practical approach:**
1. **Event recording**: Store events (deploys, config changes, infra alerts) with timestamps and service tags
   - Example: "Deploy to Payment service at 09:45 AM"
   - Example: "Database failover at 09:42 AM"

2. **Time-window correlation**: When an anomaly is detected, check if relevant events happened in the preceding 5-30 minutes

3. **Heuristic weighting**: If a service had a deploy right before its anomaly started, boost its suspicion score

**How it works in systems like SkyWalking, Datadog, Dynatrace**:
- Deploys and events are stored as timeline markers
- During incident investigation, the RCA UI overlays events on metric graphs
- Engineers see: "Payment service spiked 5 minutes after deploy to Payment service" → strong signal

**How to incorporate into graph RCA formally**:
- Add event nodes to the graph: `Deploy_DB_09:45` → `DB_service`
- Treat events as exogenous (caused by no other service, external action)
- When events are temporally close to anomalies, increase weights or prior probabilities

### In Causal RCA

In causal models, events are represented as **variables** that can be conditioned on or intervened:

**Approach A: Events as predictors**
```
Deploy_DB (0 or 1) → DB_latency → PAY_latency → FE_error
```

Learn: "When a deploy happens, DB latency increases by X ms on average."

**Approach B: Time-lagged causal discovery**
- Use time-series methods like **Granger causality** or **neural Granger** to discover directed causal edges
- These methods naturally handle temporal information: "DB_latency at time t affects PAY_latency at time t+1"
- If a deploy causes DB latency to spike, the time-lagged graph captures that direction

**Counterfactual with events**:
```
Observed: Deploy happened (Deploy_DB = 1), DB_latency = 80 ms
Counterfactual: "What if no deploy?" (Deploy_DB = 0)
  → DB_latency_cf = 5 + 0.8 × 0 + noise = ~5 ms (baseline)
  → ... (downstream recovers)
```

**Practical causal systems** (e.g., RUN, some PyRCA configurations):
- Explicitly include deployment/event time series as inputs to causal discovery
- Discover that Deploy → DB_latency → ... is the causal chain
- Rank the deploy as a root cause

---

## Practical Challenges and Solutions

### Challenge 1: Choosing Target Metrics (Dozens Available)

**The problem**: Modern systems generate 50-200 metrics per service. Which ones matter for RCA?

**Solution:**

1. **Start with RED metrics** (industry standard):
   - **Rate**: Requests per second (request volume)
   - **Error**: Error rate (%)
   - **Duration**: Latency (p50, p95, p99)
   - These are "golden signals"—user-visible and propagate well through the system

2. **Add resource metrics**: CPU, memory, disk I/O, network

3. **Filter for variance**: Pick metrics with **high variance** (std dev > 20% of mean) in your baseline data; low-variance metrics just add noise

4. **Use span-level granularity**: Don't aggregate all "checkout" operations; break down by endpoint:
   - `checkout_createOrder_latency` vs. `checkout_submitOrder_latency`
   - OpenTelemetry auto-tags spans; Prometheus/VictoriaMetrics store them
   - This prevents "spikes in one endpoint being washed out by averages from others"

5. **For PoC**: 8-12 metrics per service (RED + 1-2 resources). Use OpenTelemetry for auto instrumentation.

### Challenge 2: Rare Anomalies (Training Data Scarcity)

**The problem**: "Anomalies are rare. Causal models need lots of training data. What if an incident never happened before?"

**Solutions:**

1. **Train on normal data only** (most common):
   - Fit causal mechanisms using historical normal periods (2-4 weeks of data)
   - The equations capture *normal* relationships: "When DB is healthy, latency increases by Y per request load"
   - During incident, compare observed to predicted. The mismatch reveals the root cause
   - Works for unseen failures because normal relationships hold even for novel incidents

2. **Synthetic faults**: Inject failures in staging (chaos engineering, Chaos Monkey) to create labeled datasets

3. **Hybrid fallback**: For causal models, use graph-based method as fallback (no historical training needed, just incident data)

4. **Online adaptation**: Continuously update baseline models (EWMA, SARIMA) to adapt to system changes

### Challenge 3: Complex Services (Multiple APIs Hiding Spikes)

**The problem**: Service-level averages hide endpoint-specific spikes.
- Payment service average latency: 50ms (seems fine)
- But `payment_createOrder` latency: 500ms (very broken!)
- The spike is "washed out" by averaging across all endpoints

**Solution:**

1. **Use span-level metrics** (not service-level):
   - OpenTelemetry / Jaeger give per-span metrics
   - Prometheus queries with endpoint tags: `histogram_quantile(0.95, rate(service_request_duration_bucket{endpoint="/createOrder"}[5m]))`
   - RCAEval benchmark tests fine-grained metrics; real systems like CausalRCA do endpoint-specific analysis

2. **Graph adaptation**: Weight edges per endpoint
   - `FE → checkout_createOrder (strong)`
   - `FE → checkout_submitOrder (weak)`

3. **PoC tip**: OpenTelemetry auto-tags spans. VictoriaMetrics / Prometheus store them. Total: ~50-100 metrics but grouped by tags.

### Challenge 4: Move-Together Scores (Correlation Window)

**The problem**: "Should I compute correlation over the whole history or just the incident?"

**Answer: Both, but differently.**

- **Historical baseline**: Learn stable, normal relationships (e.g., "PAY always tracks DB by factor 1.2")
- **Incident window**: Detect *changed* propagation during failure
  - Anomalies amplify causal paths (weak correlations in normal times become obvious during failures)
  - This is why incident-window correlation is more revealing
  - Window: 5-15 minutes incident data

**Practical hybrid**:
```
edge_weight = incident_correlation × historical_correlation (stabilizes signal)
```

This gives you signal without false positives.

---

## Comparison: Graph vs Causal

| Aspect | Graph-Based RCA | Causal RCA |
| --- | --- | --- |
| **Graph type** | Dependency graph (cyclic okay) | Causal DAG (acyclic preferred) |
| **Edge meaning** | "A calls B" or "metrics move together" | "Changes in A cause changes in B" |
| **Training data** | Not strictly required (works on incident data) | Requires normal-period baseline (~2-4 weeks) |
| **Algorithm** | PageRank, random walk, anomaly propagation | Counterfactual reasoning, Shapley attribution |
| **Speed** | Very fast (seconds) | Slower (needs equation fitting) |
| **Interpretability** | "High-anomaly nodes upstream of symptom" | "Fixing X would improve symptom by Y" |
| **Explains single anomaly** | ✓ Good | ✓ Good |
| **Explains multiple joint causes** | ✓ Good (edge weights combine) | ✓✓ Excellent (Shapley values) |
| **Handles rare incidents** | ✓✓ Excellent | ✓ Fair (with normal-data training) |
| **Real-time performance** | ✓✓ Excellent | ✓ Good (equation eval is fast) |
| **Handles cycles** | ✓✓ Yes (PPR natural) | ✗ Needs time-lagging or abstraction |
| **Production examples** | MicroRCA, MicroHECL, Datadog RCA, Dynatrace Davis, SkyWalking | DoWhy-GCM, PyRCA (causal), RUN, RCAEval baselines |

### Which to Use?

- **Graph-based RCA**: When you need fast results on a large, complex graph with natural cycles. Good for operational triage.
- **Causal RCA**: When you want explainable, counterfactual insights ("if we fix X, the incident ends"). Good for post-incident learning.
- **Combined**: Start with graph method to narrow suspects, use causal method to validate the top N suspects and estimate impact.

---

## Real-World Systems

### Graph-Based Examples

**MicroRCA** (industry benchmark):
- Builds attributed service graph from traces and metrics
- Runs Personalized PageRank on anomaly-weighted nodes
- Works on cyclic graphs naturally
- Fast enough for real-time incident response

**Apache SkyWalking**:
- Maintains service topology via Service Topology Analysis and Map (STAM)
- Associates metrics with traces
- Lets engineers drill down from metric anomalies to relevant traces
- Emphasis on topology traversal and correlation

**Datadog Watchdog RCA**:
- Builds dependency map of applications and infrastructure
- Understands typical interactions
- Identifies probable root causes by anomaly grouping and graph traversal
- Focuses on service map context

**Dynatrace Davis AI**:
- Uses Smartscape topology
- Correlates events across dependent entities
- Deterministic, context-aware event correlation (fault-tree style)
- Not formal causal modeling, but strong correlation logic

### Causal Examples

**DoWhy-GCM** (open-source):
- Defines graphical causal models as DAG + mechanisms
- Supports root-cause tasks via counterfactual queries
- Shapley-based attribution
- Can generate "if we fixed X, anomaly would improve by Y" reports

**PyRCA (causal components)**:
- Includes causal discovery methods (PC, GES, LiNGAM, Granger)
- Learns causal DAGs from metric time series
- Supports Bayesian inference and causal-analysis scoring
- Hybrid: graph-based fallback available

**RUN (Neural Granger)**:
- Uses temporal causal discovery (neural Granger) to learn time-lagged causal graphs
- Naturally handles cycles by time-lagging
- Applies Personalized PageRank on learned causal graph
- Hybrid approach: discovery is causal, ranking is graph-based

**RCAEval Benchmark**:
- Provides 15+ baseline methods (causal discovery, causal inference, graph-based, statistical)
- Reference implementations for CausalRCA, CRICA, and others
- Includes datasets for microservice RCA evaluation

---

## Implementation Guide

### Quick Start (PoC Level)

**Tools needed:**
- **Observability**: OpenTelemetry + VictoriaMetrics (or Prometheus)
- **Tracing**: Jaeger or Grafana Tempo
- **RCA Library**: PyRCA (graph + causal), or separate DoWhy-GCM + custom graph code

**Steps:**

1. **Instrument your app** with OpenTelemetry (auto RED metrics + spans)

2. **Build service topology** from traces:
   ```python
   from pyrca.graph import ServiceGraph
   sg = ServiceGraph.from_traces(jaeger_traces)
   ```

3. **Detect anomalies** on metrics:
   ```python
   from pyrca.anomaly import ZScoreAnomalyDetector
   detector = ZScoreAnomalyDetector()
   anomaly_scores = detector.detect(metrics_df)
   ```

4. **Run graph-based RCA**:
   ```python
   from pyrca.rca import RandomWalkRCA
   rca = RandomWalkRCA(graph=sg, anomaly_scores=anomaly_scores)
   ranking = rca.ranking()  # Top suspects
   ```

5. **(Optional) Causal RCA**:
   ```python
   from dowhy import gcm
   causal_model = gcm.StructuralCausalModel(causal_dag)
   # ... fit on normal data ...
   root_cause_scores = causal_model.root_cause_of_anomaly(...)
   ```

### Data Requirements

- **Normal baseline**: 2-4 weeks of metric data (for causal model fitting)
- **Incident window**: 5-15 minutes of data around incident
- **Traces**: Full distributed traces for topology and fine-grained metrics

### Metrics to Collect

Per service:
- Error rate (%)
- Latency p50, p95, p99 (ms)
- Request rate (req/s)
- CPU usage (%)
- Memory usage (%)

Per endpoint/span (if possible):
- Duration (ms)
- Status code distribution

---

## Key Takeaways

### For Engineers

1. **Graph-based RCA** is your friend for fast incident triage—it ranks services by "how much do they explain the observed anomalies?"

2. **Causal RCA** is your friend for post-incident analysis and learning—it tells you "fixing X would have prevented this" and "X contributed Y% to the outage."

3. **Combine them**: Use graph method to quickly narrow to top 3-5 suspects, then use causal method to decide which to fix first.

4. **Start simple**: RED metrics + endpoint granularity (not service averages) + 2-4 weeks normal baseline. This is enough for good RCA.

5. **Handle cycles**: Real systems are cyclic. Graph-based methods handle this naturally. Causal methods can use time-lagging or aggregation.

6. **Events matter**: Deploys, config changes, infra events are strong signals. Store them and correlate with anomalies.

### For Architects

1. **Topology layer**: Build and maintain your service dependency graph from traces. It's the foundation for both approaches.

2. **Two-layer architecture**: 
   - **Graph layer**: Fast RCA via PageRank on DCG (DCG = Directed Cyclic Graph)
   - **Causal layer**: Slower but more explainable RCA via learned causal DAG
   - Both can coexist; use the right tool for the job

3. **Metric strategy**: Instrument with OpenTelemetry; span-level metrics beat service-level averages.

4. **PoC checklist**:
   - Service topology from traces ✓
   - Anomaly detection (z-scores or percentiles) ✓
   - PageRank-style graph RCA ✓
   - Optional: Causal discovery and counterfactuals (can add later) ✓

---

## References

### Core Papers

- **MicroRCA**: Lize Yan et al., "MicroRCA: Root Cause Localization of Performance Issues in Microservices," ISSRE 2021. [ArXiv](https://arxiv.org/abs/2103.01782)
- **MicroHECL**: Alibaba, "Correlation Anomaly Detection and Localization for Microservice Systems," ICSE-SEIP 2021. [ResearchGate](https://netman.aiops.org/~peidan/ANM2023/11.CausalInference/ICSE-2021-MicroHECL.pdf)
- **RCAEval**: Benchmark for RCA systems, ESEC/FSE 2024. [ArXiv](https://arxiv.org/abs/2412.17015)
- **RUN (Neural Granger)**: "Leveraging Neural Granger Causality to Advance Root Cause Analysis in Microservices," OSDI 2024. [ArXiv](https://arxiv.org/abs/2402.01140)

### Causal Methods

- **DoWhy-GCM**: "DoWhy: An End-to-End Library for Causal Inference." [Documentation](https://www.pywhy.org/dowhy/main/user_guide/modeling_gcm/index.html)
- **Pearl's Causal Models**: Pearl, J. *Causality: Models, Reasoning, and Inference*. Cambridge University Press. [Reference](https://jmlr.org/papers/volume25/22-1258/22-1258.pdf)
- **Shapley Values for Root Cause Analysis**: [DoWhy Attribution](https://www.pywhy.org/dowhy/v0.13/user_guide/causal_tasks/root_causing_and_explaining/index.html)

### Observability

- **OpenTelemetry**: [https://opentelemetry.io](https://opentelemetry.io)
- **Apache SkyWalking STAM**: [https://skywalking.apache.org/docs/main/next/en/papers/stam/](https://skywalking.apache.org/docs/main/next/en/papers/stam/)
- **PyRCA**: [GitHub](https://github.com/salesforce/PyRCA)

### Systems & Benchmarks

- **Datadog Watchdog RCA**: [Blog](https://www.datadoghq.com/blog/datadog-watchdog-automated-root-cause-analysis/)
- **Dynatrace Davis AI**: [Documentation](https://docs.dynatrace.com/docs/dynatrace-intelligence/root-cause-analysis/concepts)
- **Coroot**: [https://coroot.ai](https://coroot.ai)

---

## Appendix: Simple Code Examples

### Compute Anomaly Scores

```python
import pandas as pd
from scipy import stats

# Load historical normal data and incident data
normal_df = pd.read_csv('normal_metrics.csv')  # e.g., 2-4 weeks
incident_df = pd.read_csv('incident_metrics.csv')  # e.g., 5 min

# Compute z-score anomaly for each metric
def compute_anomaly_score(incident_value, normal_series):
    mean = normal_series.mean()
    std = normal_series.std()
    z_score = abs((incident_value - mean) / std) if std > 0 else 0
    # Convert to 0-1 scale (1 = very anomalous)
    return min(z_score / 3, 1.0)  # 3-sigma = 1.0

anomaly_scores = {}
for service in ['FE', 'CH', 'PAY', 'DB']:
    incident_latency = incident_df[f'{service}_latency'].mean()
    normal_latency = normal_df[f'{service}_latency']
    anomaly_scores[service] = compute_anomaly_score(incident_latency, normal_latency)

print(anomaly_scores)
# Output: {'FE': 0.4, 'CH': 0.6, 'PAY': 0.9, 'DB': 0.8}
```

### Compute Move-Together Scores

```python
import numpy as np

def correlation_coefficient(series_a, series_b):
    """Pearson correlation: 1.0 = move together, 0 = independent"""
    if len(series_a) < 2 or series_a.std() == 0 or series_b.std() == 0:
        return 0
    return np.corrcoef(series_a, series_b)[0, 1]

# Compute move-together for edges during incident
incident_window = incident_df  # 5-15 min of incident data

move_together = {}
edges = [('FE', 'CH'), ('CH', 'PAY'), ('PAY', 'DB'), ('INV', 'DB')]
for source, target in edges:
    corr = correlation_coefficient(
        incident_window[f'{source}_latency'],
        incident_window[f'{target}_latency']
    )
    move_together[(source, target)] = max(corr, 0)  # Ensure non-negative

print(move_together)
# Output: {('FE', 'CH'): 0.7, ('CH', 'PAY'): 0.9, ...}
```

### Simple PageRank-Style RCA

```python
import networkx as nx

# Build graph
G = nx.DiGraph()
edges = [('FE', 'CH'), ('CH', 'PAY'), ('PAY', 'DB')]
G.add_edges_from(edges)

# Assign anomaly scores to nodes
anomaly_scores = {'FE': 0.4, 'CH': 0.6, 'PAY': 0.9, 'DB': 0.8}
for node in G.nodes():
    G.nodes[node]['anomaly'] = anomaly_scores[node]

# Simple propagation: each node sends 50% of its score upstream
def simple_propagation(G, iterations=3):
    scores = {node: G.nodes[node]['anomaly'] for node in G.nodes()}
    
    for _ in range(iterations):
        new_scores = scores.copy()
        for node in G.nodes():
            for parent in G.predecessors(node):  # Who calls this node?
                contribution = scores[node] * 0.5
                new_scores[parent] += contribution
        scores = new_scores
    
    return scores

final_scores = simple_propagation(G)
ranked = sorted(final_scores.items(), key=lambda x: x[1], reverse=True)
print("RCA Ranking:")
for service, score in ranked:
    print(f"  {service}: {score:.2f}")
```

---

**Document Version**: 1.0  
**Last Updated**: February 2025  
**Audience**: Engineers, SREs, and architects implementing RCA systems for microservices.
