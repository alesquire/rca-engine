
# I'm not a math expert (but have an engineering degree) and I am looking for real-world case illustrated by calculation examples. Please explain these difference in a simplier way. Please figure out an example of anomaly detected in an solution, and how these both methods are used to find a root cause. Supply the explanation with PlantUML diagram that demonstrate how these calculation are done. Provide a series of diagrams that explain every step.

You can think of both methods as “using the same wiring diagram but doing different math on top of it”:

- **Graph-based RCA** says: “where are the biggest anomalies on the graph, flowing backward from the symptom?”
- **Causal RCA** says: “if I virtually fix node X in my causal model, how much would the symptom improve?”[^1][^2][^3]

Below I’ll walk through one concrete incident, show numbers, then give PlantUML diagrams for each step.

***

## High‑level idea

- Modern graph-based systems (MicroRCA, MicroHECL, PyRCA-RW, etc.) build a service dependency graph and rank nodes using correlation and graph algorithms like random walk / personalized PageRank on anomalous nodes.[^4][^5][^6][^7][^8][^9][^1]
- Causal RCA toolkits (DoWhy-GCM, causal modes in PyRCA, RUN) build a **causal graph** and explicit equations for how each metric depends on its parents, then answer “what-if” questions (counterfactuals) to attribute the root cause.[^2][^3][^10][^11][^12][^13]

So in practice: same topology, but different way of turning data + graph into “who is guilty?”.

***

## Our toy microservice incident

Imagine a small online shop:

- **FE** – Frontend service (user-facing HTTP)
- **CH** – Checkout service
- **PAY** – Payment service
- **DB** – Database

Call graph (runtime dependency graph):

- FE → CH → PAY → DB

At 10:00:

- Alert: **Frontend error rate jumps from 1% to 8%** (SLO breach).
- You also see latency and resource anomalies:

| Service | Metric (example) | Normal | Incident | Simple “anomaly score” |
| :-- | :-- | :-- | :-- | :-- |
| FE | Error rate (%) | 1 | 8 | 4.0 |
| CH | 95th latency (ms) | 50 | 120 | 3.5 |
| PAY | 95th latency (ms) | 40 | 150 | 5.0 |
| DB | Latency (ms) | 20 | 80 | 4.5 |

(“Anomaly score” can be something like a z-score; details don’t matter for intuition.)

We’ll assume the real root cause is a slow **DB**; everything else is a consequence.

***

## Graph‑based RCA on this incident

Graph-based RCA roughly does three things:

1. Build the **dependency graph** from traces / service mesh.
2. Compute **anomaly scores** per node from time series.
3. **Propagate and rank** anomalies over the graph (e.g., random walk / PageRank) to pick the most likely root cause.[^5][^6][^9][^1][^4]

### Step 1 – Topology graph

We have a directed graph where an edge means “A calls B”:

- FE → CH
- CH → PAY
- PAY → DB

(Real systems often have cycles; PageRank-like algorithms still work fine on cyclic graphs. )[^1][^5]

### Step 2 – Local anomaly scores

From metrics you compute an anomaly score per service:

- score(FE) = 4.0
- score(CH) = 3.5
- score(PAY) = 5.0
- score(DB) = 4.5

Think of “5.0” as “very abnormal”.

### Step 3 – Propagation / ranking (simplified numeric example)

A typical graph-based RCA uses something like **personalized PageRank** or random walk with restart, biased toward the **symptom node(s)** (here FE).[^3][^14][^1]

To keep the math friendly, we’ll use a very simplified scheme:

- Start with each node’s **base score = its anomaly score**.
- Propagate **0.5× of a node’s score upstream** to its parent (who calls it).
- Final score = base score + received propagated score.

Edges reversed for propagation (child → parent):

- DB → PAY → CH → FE

**Iteration 1:**

- DB has 4.5 → sends 0.5×4.5 = 2.25 to PAY
- PAY has 5.0 → sends 0.5×5.0 = 2.5 to CH
- CH has 3.5 → sends 0.5×3.5 = 1.75 to FE
- FE has 4.0 → has no upstream parent in this chain

Now compute **final scores**:

- FE: base 4.0 + 1.75 (from CH) = **5.75**
- CH: base 3.5 + 2.5 (from PAY) = **6.0**
- PAY: base 5.0 + 2.25 (from DB) = **7.25**
- DB: base 4.5 + 0 = **4.5**

Here, the algorithm would pick **PAY** as the top candidate, followed by CH and FE; DB looks suspicious but slightly less than PAY in this toy scoring.

In a more realistic implementation:

- Propagation uses stochastic matrices and damping (PageRank), can include edge weights (call volume, latency), and may run multiple iterations until convergence.[^14][^1]
- Some methods integrate correlation between time series along edges (MicroHECL) rather than this simple “0.5×” rule.[^6][^7][^5]

**Key intuition:** Graph-based RCA says “the node whose anomaly best explains the pattern of anomalies along the graph gets the highest rank,” but it does **not** simulate explicit what‑if fixes.

***

## Causal RCA on this incident

Causal RCA starts from a (similar-looking) graph, but interprets edges as **“A changes B”**, not just “A is connected to B”.[^11][^12][^2]

Then it fits simple models (equations) and asks **counterfactual questions**:

> “If I force `node X` back to normal and let the system respond according to the model, how much would the FE error improve?”

This is what libraries like DoWhy-GCM and PyRCA’s causal models support (causal DAG + node‑wise mechanisms + counterfactual queries).[^9][^10][^12][^2][^3][^11]

### Step 1 – Causal graph between metrics

Instead of services only, we draw causal links between **metrics**:

- DB_latency → PAY_latency
- PAY_latency → CH_latency
- CH_latency → FE_error_rate

So the causal graph is:

DB_latency → PAY_latency → CH_latency → FE_error_rate

(Still a DAG. Time-lagged Granger-style methods like RUN can learn such directed edges from metrics. )[^13][^3]

### Step 2 – Fit simple equations (toy linear model)

Assume from historical data we estimated:

- $\text{PAY\_lat} = 5 + 1.0 \times \text{DB\_lat}$  (ms)
- $\text{CH\_lat} = 10 + 0.5 \times \text{PAY\_lat}$  (ms)
- $\text{FE\_err} = -1 + 0.1 \times \text{CH\_lat}$  (%)

Normal baseline:

- DB_lat = 20 ms
    - PAY_lat = 5 + 1×20 = **25 ms**
    - CH_lat = 10 + 0.5×25 = **22.5 ms**
    - FE_err = -1 + 0.1×22.5 = **1.25%** (healthy)

Incident observation (DB slowed):

- DB_lat = 80 ms
    - PAY_lat = 5 + 1×80 = **85 ms**
    - CH_lat = 10 + 0.5×85 = **52.5 ms**
    - FE_err = -1 + 0.1×52.5 = **4.25%**

So the model says: FE error went from 1.25% → 4.25% because DB latency increased.

### Step 3 – Counterfactual “what‑if I fix X?”

Now ask: *What if we fix DB but nothing else changes upstream?*
In DoWhy-GCM style, this is an **intervention**: set DB_lat back to 20 ms, recompute downstream via the equations.[^10][^12][^2][^11]

- Intervene: DB_lat := 20 ms
    - PAY_lat_cf = 5 + 1×20 = **25 ms**
    - CH_lat_cf = 10 + 0.5×25 = **22.5 ms**
    - FE_err_cf = -1 + 0.1×22.5 = **1.25%**

**Effect of fixing DB**:

- FE error drops from 4.25% to 1.25% → **3.0 percentage points improvement**.

You could similarly (wrongly) intervene on CH_latency directly (ignoring the fact it’s caused by PAY/DB) to see its potential effect, but a properly constrained causal model keeps equations consistent.

In practice, causal RCA will:

- Compute such counterfactual effects for many candidate nodes.
- Attribute the anomaly to nodes whose “virtual fix” explains the largest share of improvement (often via Shapley-like attribution over combinations).[^12][^2][^10][^11]

**Key intuition:** Causal RCA doesn’t just say “DB is anomalous and upstream”; it says “if we fixed DB in our causal model, FE error would almost fully recover, so DB is the prime root cause”.

***

## Why the results can differ

Using our toy numbers:

- Graph-based RCA (simple propagation) ranked **PAY** slightly above DB, because PAY’s own anomaly looked stronger and it sits right under CH/FE.
- Causal RCA, via what‑if analysis, points at **DB**: only fixing DB restores FE error to baseline.

This matches how, for example:

- MicroRCA / MicroHECL and PageRank-style methods focus on topology + anomalies.[^7][^8][^4][^5][^6][^1]
- DoWhy-GCM and causal modes of PyRCA emphasize counterfactual impact and causal mechanisms.[^2][^3][^9][^10][^11][^12]

***

## PlantUML diagrams

Below are PlantUML snippets you can paste into any PlantUML renderer. Each diagram shows one step.

### 1. System topology (dependency graph)

```plantuml
@startuml
title Step 1 - Service Dependency Graph

skinparam rectangle {
  BackgroundColor #DDDDFF
  BorderColor #333366
  FontSize 14
}

rectangle "Frontend (FE)" as FE
rectangle "Checkout (CH)" as CH
rectangle "Payment (PAY)" as PAY
rectangle "Database (DB)" as DB

FE --> CH : HTTP calls
CH --> PAY : RPC calls
PAY --> DB : SQL queries

@enduml
```


***

### 2. Graph‑based RCA – anomaly scoring

```plantuml
@startuml
title Step 2 - Graph-based RCA: Anomaly Scores

start
:Collect metrics time series\n(error rate, latency, CPU, etc.);
:Detect anomalies per service\n(e.g. z-scores);

note right
Example anomaly scores:
- FE: 4.0
- CH: 3.5
- PAY: 5.0
- DB: 4.5
end note

:Store scores on nodes of the\nservice dependency graph;

stop
@enduml
```


***

### 3. Graph‑based RCA – propagation \& ranking (toy example)

```plantuml
@startuml
title Step 3 - Graph-based RCA: Propagation and Ranking

skinparam defaultTextAlignment center

participant "FE" as FE
participant "CH" as CH
participant "PAY" as PAY
participant "DB" as DB
participant "RCA Engine" as Engine

== Initialization ==
Engine -> FE: base_score = 4.0
Engine -> CH: base_score = 3.5
Engine -> PAY: base_score = 5.0
Engine -> DB: base_score = 4.5

== One propagation step (upstream) ==
note over DB
DB sends 0.5 * 4.5 = 2.25\nupstream to PAY
end note
DB -> Engine: contribute 2.25 to PAY

note over PAY
PAY sends 0.5 * 5.0 = 2.5\nupstream to CH
end note
PAY -> Engine: contribute 2.5 to CH

note over CH
CH sends 0.5 * 3.5 = 1.75\nupstream to FE
end note
CH -> Engine: contribute 1.75 to FE

== Final scores ==
Engine -> FE: final = 4.0 + 1.75 = 5.75
Engine -> CH: final = 3.5 + 2.5 = 6.0
Engine -> PAY: final = 5.0 + 2.25 = 7.25
Engine -> DB: final = 4.5 + 0   = 4.5

note over Engine
Rank by final score:
1) PAY (7.25)
2) CH  (6.0)
3) FE  (5.75)
4) DB  (4.5)
end note

@enduml
```

This is a **toy** version of what PageRank-style RCA engines do; in reality the math is more sophisticated but follows the same intuition.

***

### 4. Causal RCA – causal graph between metrics

```plantuml
@startuml
title Step 4 - Causal RCA: Causal Graph of Metrics

skinparam rectangle {
  BackgroundColor #FFEEEE
  BorderColor #663333
}

rectangle "DB_latency\n(ms)" as DBL
rectangle "PAY_latency\n(ms)" as PAYL
rectangle "CH_latency\n(ms)" as CHL
rectangle "FE_error_rate\n(%)" as FEE

DBL --> PAYL : causes
PAYL --> CHL : causes
CHL --> FEE  : causes

note bottom
Edges mean "changes in the parent\ncause changes in the child"
end note

@enduml
```


***

### 5. Causal RCA – structural equations and incident

```plantuml
@startuml
title Step 5 - Causal RCA: Structural Equations and Incident

start
:Define causal equations\n(from historical data);

note right
PAY_lat = 5 + 1.0 * DB_lat
CH_lat  = 10 + 0.5 * PAY_lat
FE_err  = -1 + 0.1 * CH_lat
end note

:Observe incident metrics\n(DB_lat = 80 ms);

:Compute downstream values;
note right
PAY_lat = 5 + 1*80 = 85 ms
CH_lat  = 10 + 0.5*85 = 52.5 ms
FE_err  = -1 + 0.1*52.5 = 4.25%
end note

stop
@enduml
```


***

### 6. Causal RCA – counterfactual “fix DB” and attribution

```plantuml
@startuml
title Step 6 - Causal RCA: Counterfactual Intervention on DB

actor "SRE" as SRE
participant "Causal Engine" as CE

SRE -> CE: Query:\n"What if DB latency\nwas normal (20 ms)?"

CE -> CE: Intervene:\nDB_lat := 20 ms

note right
Recompute via equations:
PAY_lat_cf = 5 + 1*20 = 25 ms
CH_lat_cf  = 10 + 0.5*25 = 22.5 ms
FE_err_cf  = -1 + 0.1*22.5 = 1.25%
end note

CE -> SRE: Effect on FE error:\n4.25% -> 1.25%\n(3.0 pp improvement)

note over CE
Largest improvement comes\nfrom fixing DB_latency,\nso DB is the root cause.
end note

@enduml
```

