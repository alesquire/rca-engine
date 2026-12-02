
# Awesome work! Let's improve this document. Return the same document but in improved format with answers on my questions.

1. There are math methods like random walk / PageRank. Add brief explanation of those methods with examples.
2. there are scores in Causal approach. How do these scores appear?
3. How events are considered in methods? Like deploy that I did 15 min ago that (could) influence DB letency

Below is a revised and expanded version of the previous explanation that:

- Adds an intuitive view of **random walk / PageRank** with examples.
- Explains where **scores in causal RCA** come from.
- Shows **how events (like a deploy)** can be incorporated in both approaches.

***

## Big picture refresher

Both approaches use a graph of your system, but they do different math on top:

- **Graph-based RCA**: “Given where anomalies appear on the dependency graph, which node is most important in explaining them?”
Uses **random walk / PageRank–style** propagation on anomaly scores.[^1][^2][^3][^4][^5][^6][^7]
- **Causal RCA**: “If I virtually fix node X in a causal model, by how much does the symptom improve?”
Uses **causal graphs + counterfactuals + attribution (e.g. Shapley values)**.[^8][^9][^10][^11][^12][^13][^14][^15]

We’ll keep the same toy incident and then answer your 3 questions explicitly.

***

## Toy incident (same setup)

Microservice system:

- FE – Frontend
- CH – Checkout
- PAY – Payment
- DB – Database

Topology:

- FE → CH → PAY → DB

Incident:

- Alert: FE error rate from 1% → 8%.
- At the same time, latency anomalies appear:

| Service | Metric (example) | Normal | Incident | Simple “anomaly score” |
| :-- | :-- | :-- | :-- | :-- |
| FE | Error rate (%) | 1 | 8 | 4.0 |
| CH | 95th latency (ms) | 50 | 120 | 3.5 |
| PAY | 95th latency (ms) | 40 | 150 | 5.0 |
| DB | Latency (ms) | 20 | 80 | 4.5 |

Assume the **real root cause is slow DB** (a bad index after a deploy).

***

## Graph-based RCA with random walk / PageRank

### Intuition: what is a random walk?

A **random walk on a graph** is: pick a starting node, then repeatedly move to a random neighbor according to edge probabilities.[^16][^17][^18][^19][^20]

- If you run this forever, the **fraction of time spent at each node** converges to a stable distribution (the *stationary distribution*).
- That distribution is what **PageRank** calls the “importance score” of each node.[^17][^18][^19][^20]

Simple 3-node example (A ↔ B ↔ C, ring):

- At each step you move to a random neighbor with equal probability.
- After many steps, you spend about 1/3 of the time on A, 1/3 on B, 1/3 on C.
- So A, B, C get equal PageRank ≈ 1/3.

PageRank adds a **“teleport” probability α** to jump to a random node (e.g., 10%) so walks don’t get stuck in dead-ends or small subgraphs.[^18][^20][^17]

Mathematically, in one iteration:

$$
\text{rank}_{new}(v) = \frac{1-\alpha}{N} + \alpha \sum_{u \rightarrow v} \frac{\text{rank}(u)}{\text{outdeg}(u)}
$$

(You don’t have to do this by hand—libraries and RCA frameworks implement it.)

### How random walk / PageRank is used in RCA

For RCA, people adapt this idea in two main ways (MicroRCA, SparseRCA, PyRCA-RW, RUN, etc.).[^15][^21][^22][^1]

1. **Bias the walk toward the symptom**:
    - Start or “teleport” more often at nodes where alarms fired (e.g., FE, CH).
    - This is called **personalized PageRank**: you bias the random walk towards specific nodes.[^21][^22]
2. **Weight nodes/edges by anomaly or correlation**:
    - Node weight = anomaly score (z-score, p-value, etc.).
    - Edge weight = strength of dependency or correlation between services.[^3][^4][^1]

Result: nodes that are both **highly anomalous** and **highly connected in the right places** accumulate more probability mass → higher rank → are more likely to be root causes.

### Very simple numeric example on our graph

Dependency graph:

- FE → CH → PAY → DB

Local anomaly scores (from metrics):

- FE: 4.0
- CH: 3.5
- PAY: 5.0
- DB: 4.5

To keep the math simple and intuitive, imagine a crude one-step “diffusion”:

- Each node keeps its own anomaly score (base).
- It also sends 50% of its score *upstream* to its caller.

Upstream edges (reverse of topology):

- DB → PAY → CH → FE

Compute:

- DB sends 0.5 × 4.5 = 2.25 to PAY
- PAY sends 0.5 × 5.0 = 2.5 to CH
- CH sends 0.5 × 3.5 = 1.75 to FE

Final scores:

- FE: 4.0 + 1.75 = **5.75**
- CH: 3.5 + 2.5 = **6.0**
- PAY: 5.0 + 2.25 = **7.25**
- DB: 4.5 + 0   = **4.5**

So this toy ranking would say PAY > CH > FE > DB as the most likely culprit.

Real systems:

- Use **proper PageRank / personalized PageRank** iterations instead of 1-step diffusion.
- Use **stochastic matrices + damping factor** and often converge numerically.[^19][^20][^16][^17][^18]
- Incorporate **anomaly intensity, edge weights, fault types, etc.** (e.g., MicroRCA, SparseRCA, MicroHECL, PyRCA-RW).[^2][^4][^5][^1][^3][^15][^21]

But the core idea remains: **random walk = anomaly “heat” diffusing around the graph; PageRank score = steady-state importance of nodes given that diffusion.**

***

## Causal RCA and where scores come from

### Refresher: causal graph \& equations

Causal RCA uses a **causal graph** between metrics and fits a structural equation model (SCM / GCM).[^10][^11][^13][^14]

For our example, a simple causal graph is:

- DB_latency → PAY_latency → CH_latency → FE_error_rate

From historical data, you fit equations like:

- PAY_lat = 5 + 1.0 × DB_lat
- CH_lat  = 10 + 0.5 × PAY_lat
- FE_err  = -1 + 0.1 × CH_lat

Normal:

- DB_lat = 20 → PAY = 25 → CH = 22.5 → FE_err ≈ 1.25%

Incident:

- DB_lat = 80 → PAY = 85 → CH = 52.5 → FE_err ≈ 4.25%


### How causal RCA defines scores (intuitive view)

Libraries like **DoWhy-GCM** define root-cause scores in terms of **counterfactual impact** and **causal attribution**:[^9][^23][^11][^12][^13][^14][^8][^10]

1. **Counterfactual effect of fixing a node**
    - “If node X had behaved normally, would we still see this anomaly at FE?”[^8][^9]
    - Concretely: intervene on node X (set it to baseline) and recompute downstream metrics via the equations.
    - Score(X) ≈ drop in FE anomaly when fixing X.

In our toy:
    - Fix DB_lat := 20 (normal), propagate:
        - PAY_lat_cf = 5 + 1×20 = 25
        - CH_lat_cf  = 10 + 0.5×25 = 22.5
        - FE_err_cf  = -1 + 0.1×22.5 = 1.25%
    - Effect(DB) = FE_err_obs − FE_err_cf ≈ 4.25 − 1.25 = **3.0** percentage points.
    - That 3.0 becomes a simple **causal score** for DB.
2. **Shapley-style attribution (multi-node, fair splitting)**
    - DoWhy uses **Shapley value estimators** to assign credit fairly when several nodes together cause an anomaly.[^23][^9][^8]
    - Idea: simulate scenarios where different subsets of nodes are fixed, compute how much the anomaly changes, and share the “credit” among nodes in a mathematically fair way.
    - Output: score(X) = Shapley value of node X for explaining the anomaly at FE.
3. **Distribution-change attribution**
    - For “the distribution changed between two time ranges,” DoWhy scores each node by how much its **data-generating mechanism** changed and how much that explains the change of the target variable.[^11][^9][^8]

So in practice, causal RCA scores come from **how much a node’s hypothetical fix (alone or in combinations) reduces the anomaly**, computed via the fitted causal model.

***

## How events (like a deploy) are considered

Your question: *“How are events like a deploy 15 minutes ago that might influence DB latency used in these methods?”*

### In graph-based RCA

Operational systems often treat **events as extra context** tied to time windows and services.

Examples (SkyWalking, Coroot, Datadog, Dynatrace):

- **SkyWalking**: has **event-to-metric associations**: deployments or alerts are recorded as “events” on a service and visually overlaid on metric graphs.[^24][^25][^26][^27][^28][^29]
    - If a metric spike overlaps with a deployment event area, the UI highlights that possible link.[^25][^26][^24]
- **Coroot** and others overlay deploys and SLO burn-rate graphs to show which code changes preceded an error budget spike.[^30][^31][^32][^33]
- Commercial tools (Datadog Watchdog, Dynatrace Davis) similarly correlate anomalies with code changes, infra events, and config changes.[^34][^35][^36][^37]

How to incorporate this conceptually into graph-based RCA:

1. **As extra nodes in the graph**
    - Add a node “Deploy_DB_at_09:45” with an edge to DB.
    - Mark it as an “exogenous event” with timestamp and type “deploy”.
    - During scoring, treat events as candidates: if anomalies in DB/FE start right after this node’s time window, boost its score.
2. **As filters / features on anomalies**
    - When computing anomaly scores, look specifically at changes *since* the deploy event.
    - For nodes whose anomalies start right after the deploy, increase their anomaly weights or their prior probability of being root causes.
3. **As a hint layer on top of rankings**
    - Run your usual PageRank-based RCA to rank root-cause services.
    - Then intersect top-N ranked services with services that had events (deploys, config changes) just before incident.
    - This is how many practical tools surface “likely culprits” to engineers.

So your 09:45 DB deploy would typically be stored in the observability backend, **linked to DB**, and time-aligned with the anomaly window; the PageRank–style RCA still ranks services, but the UI and heuristics highlight “DB had a deploy 15 minutes before these anomalies started”.

### In causal RCA

In a causal model, an event like a deploy is naturally represented as an **exogenous cause node**:

- `Deploy_DB` → `DB_latency` → `PAY_latency` → `CH_latency` → `FE_error_rate`

Where:

- `Deploy_DB` might encode “no deploy” vs “new version v2”, or a numeric flag “time since last deploy”.
- You fit causal mechanisms including this variable:
    - DB_lat = f(Deploy_DB, other_factors, noise)

Now you can:

1. **Ask a counterfactual “what if I hadn’t deployed?”**
    - Intervene `Deploy_DB := old_version` (or 0 = “no recent deploy”), recompute DB_lat_cf and downstream metrics.
    - Effect(Deploy_DB) = FE_err_obs − FE_err_cf.
    - If this is large, the model attributes high causal score to the deploy event.
2. **Score the deploy using Shapley values**
    - Treat `Deploy_DB` as another “player” in Shapley attribution for the outlier at FE.[^9][^23][^11][^8]
    - If many root-cause paths run through this event, its Shapley score will be high.
3. **Combine with time-aware causal discovery**
    - Methods like RUN (Neural Granger) use **lagged time series** and can learn directed edges that capture that DB_latency started to change right after the deploy.[^22]
    - You can explicitly give the deploy event as a time series indicator (0 before deploy, 1 after) so it can be discovered as a parent of DB_latency.

So in causal RCA, events are not just UI annotations; they become **actual variables** in the model whose hypothetical absence/presence you can simulate.

***

## Updated PlantUML diagrams

Below is an updated series of diagrams, now including:

- The random walk / PageRank intuition.
- Causal scoring and Shapley-like attribution.
- Events (deploy) as part of the model.

You can paste each block into a PlantUML renderer.

***

### 1. Service topology (unchanged)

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

### 2. Graph-based RCA – anomaly scoring (unchanged)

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

### 3. Graph-based RCA – random walk / PageRank idea

```plantuml
@startuml
title Step 3 - Graph-based RCA: Random Walk / PageRank Intuition

skinparam defaultTextAlignment center

actor "Random Walker" as RW
participant "FE" as FE
participant "CH" as CH
participant "PAY" as PAY
participant "DB" as DB

== Initialize ==
note over FE,DB
Start the walker at FE\n(symptom node) with prob. 1.0
end note

RW -> FE: start

== Random steps ==
loop Many steps
  alt at FE
    RW -> CH: follow edge FE -> CH
  else at CH
    RW -> PAY: follow edge CH -> PAY
  else at PAY
    RW -> DB: follow edge PAY -> DB
  else at DB
    RW -> FE: teleport back to FE\n(or random node)
  end
end

== Stationary distribution ==
note over FE,DB
After many steps, count how\noften walker visits each node:\n\n- FE: p_FE\n- CH: p_CH\n- PAY: p_PAY\n- DB: p_DB\n\nThese probabilities are the\nPageRank-style scores used\nas RCA importance scores.
end note

@enduml
```

(This is conceptual; actual implementation is matrix-based, but the random walker picture captures the idea.)[^20][^16][^17][^18][^19]

***

### 4. Graph-based RCA – simple propagation \& ranking (toy math)

```plantuml
@startuml
title Step 4 - Graph-based RCA: One-Step Propagation and Ranking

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


***

### 5. Causal RCA – causal graph between metrics (unchanged)

```plantuml
@startuml
title Step 5 - Causal RCA: Causal Graph of Metrics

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

### 6. Causal RCA – structural equations and incident (unchanged)

```plantuml
@startuml
title Step 6 - Causal RCA: Structural Equations and Incident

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

### 7. Causal RCA – counterfactual “fix DB” and score

```plantuml
@startuml
title Step 7 - Causal RCA: Counterfactual and Causal Score

actor "SRE" as SRE
participant "Causal Engine" as CE

SRE -> CE: Root cause query:\n"Why is FE_err high?"

CE -> CE: Compute counterfactual\nby fixing DB_lat := 20 ms

note right
Recompute via equations:
PAY_lat_cf = 5 + 1*20 = 25 ms
CH_lat_cf  = 10 + 0.5*25 = 22.5 ms
FE_err_cf  = -1 + 0.1*22.5 = 1.25%

Causal score(DB) =
FE_err_obs - FE_err_cf =
4.25% - 1.25% = 3.0 pp
end note

CE -> SRE: Report: DB has\nhighest causal score\n(3.0 pp improvement if fixed)

@enduml
```

(In real DoWhy-GCM, similar ideas are implemented via outlier attribution and Shapley estimators on causal mechanisms.)[^23][^11][^8][^9]

***

### 8. Adding a deploy event to both approaches

```plantuml
@startuml
title Step 8 - Events: DB Deploy and Its Effect

skinparam rectangle {
  BackgroundColor #EEFFEE
  BorderColor #336633
}

rectangle "Deploy_DB\n(09:45, v2)" as DEP
rectangle "DB_latency\n(ms)" as DBL
rectangle "PAY_latency\n(ms)" as PAYL
rectangle "CH_latency\n(ms)" as CHL
rectangle "FE_error_rate\n(%)" as FEE

DEP --> DBL : causes\n(config/code change)
DBL --> PAYL
PAYL --> CHL
CHL --> FEE

note left
Graph-based RCA:
- DEP stored as event\non DB.
- UI overlays deploy\non metric graphs.
- Heuristics boost DB\nif anomalies start\nright after DEP.
end note

note right
Causal RCA:
- Treat DEP as exogenous\nvariable in SCM.
- Ask "What if\nno deploy?" by\nintervening DEP := old.
- Score(DEP) from how\nmuch FE_err would drop.
end note

@enduml
```
