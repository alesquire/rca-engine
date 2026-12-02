# Cross-Metric Correlation in RCA — The Problem and How to Solve It

> A tutorial on the hardest part of automated Root Cause Analysis: during an
> incident **almost every metric on almost every service moves at once**, and
> correlation alone cannot separate the *cause* from the *consequences*. Worked
> on two real incidents — the **test_app `view-subset` throttling cascade** and
> the **Online Boutique `cartservice` CPU saturation**. Formal spec:
> [rca-design.md → Edge-weight computation](rca-design.md#edge-weight-computation-the-actual-unsolved-problem).
> Planned fix: [step.1.23](../../plan/step.1.22.prepare-more-test-datasets.md).

<!-- TOC -->
* [Cross-Metric Correlation in RCA — The Problem and How to Solve It](#cross-metric-correlation-in-rca--the-problem-and-how-to-solve-it)
  * [1. Goal and scope](#1-goal-and-scope)
  * [2. The metric model](#2-the-metric-model)
  * [3. Correlation](#3-correlation)
  * [4. Incident A, the test_app throttling cascade](#4-incident-a-the-test_app-throttling-cascade)
  * [5. Why naive correlation fails](#5-why-naive-correlation-fails)
    * [5.1 Confounding — `rate` is a common cause](#51-confounding--rate-is-a-common-cause)
    * [5.2 Upstream amplification — the loudest symptom is a victim](#52-upstream-amplification--the-loudest-symptom-is-a-victim)
  * [6. Incident B, Online Boutique CPU saturation](#6-incident-b-online-boutique-cpu-saturation)
  * [7. The correlation map](#7-the-correlation-map)
  * [8. How it is solved today](#8-how-it-is-solved-today)
  * [9. How it should be solved](#9-how-it-should-be-solved)
    * [9.1 Remove the traffic effect first, then look](#91-remove-the-traffic-effect-first-then-look)
    * [9.2 Test the direction instead of guessing a lag](#92-test-the-direction-instead-of-guessing-a-lag)
    * [9.3 Rank by "how unusual", with no threshold to tune](#93-rank-by-how-unusual-with-no-threshold-to-tune)
    * [9.4 Prove it on many incidents, not two](#94-prove-it-on-many-incidents-not-two)
    * [The one idea behind all four](#the-one-idea-behind-all-four)
  * [10. Cheat sheet](#10-cheat-sheet)
  * [11. Capture and treatment improvements](#11-capture-and-treatment-improvements)
    * [11.1 Better signals to capture (not the ones we already have)](#111-better-signals-to-capture-not-the-ones-we-already-have)
    * [11.2 Better treatment of the signals (before scoring & correlating)](#112-better-treatment-of-the-signals-before-scoring--correlating)
    * [11.3 Where the leverage is](#113-where-the-leverage-is)
<!-- TOC -->

## 1. Goal and scope

Single-metric anomaly detection is an *input* to this system — some external
detector already told us "this metric on this entity is anomalous". The job of
RCA is the next, harder question:

> Given a set of anomalies that all fired within the same incident, **which one
> is the root cause and which ones are merely its downstream consequences?**

The only signal we have to answer this is how the underlying metric *time
series* behave relative to each other — i.e. **cross-metric correlation across
the topology**. This document explains why that signal is necessary but
treacherous, demonstrates the failure on a real incident, and lays out the
current heuristic solution and the principled one.

## 2. The metric model

Every entity emits a small, fixed set of metrics. Two tiers (full contract in
[rca-design.md → Graph Model](rca-design.md#graph-model)):

| Tier | Owner | Metrics | Question it answers |
|---|---|---|---|
| **RED** | Operation (endpoint) | `rate`, `error`, `latency-50/90` | What does the *caller* experience? |
| **USE** | Service (process/host) | `cpu`, `mem`, `availability`, `restarts` | What does the *machine* experience? |

For RCA these metrics play exactly **one of three causal roles**:

| Role | Metrics | Meaning in an incident | Eligible as root cause? |
|---|---|---|---|
| **Trigger** | `rate`, `workload` | An external load change. It *exposes* a latent weakness; it is not the weakness. | **No** — context/impact only |
| **Resource** | `cpu`, `mem`, `availability`, `restarts` | The machine running out of headroom. Can cause symptoms — but only on **its own** service. | Yes, if it *precedes* the symptom |
| **Symptom** | `error`, `latency` | What users feel. Propagates **callee → caller** across the call graph. | Yes — at the **origin** of the propagation |

Keeping these roles distinct is the whole game. The test_app incident is exactly
what happens when an algorithm forgets them.

## 3. Correlation

**Pearson correlation** $r$ between two aligned time series $A$ and $B$ over the
incident window:

$$r = \frac{\sum_i (A_i-\bar A)(B_i-\bar B)}{\sqrt{\sum_i (A_i-\bar A)^2}\;\sqrt{\sum_i (B_i-\bar B)^2}}$$

It measures one thing only: *do the two series deviate from their own means in
the same direction, at the same timestamps?* `r ≈ +1` → they rise and fall
together; `r ≈ 0` → unrelated shapes. RCA uses `correlation(A,B) = max |r|`
over the compatible metric pairs of the two entities (see
[rca-design.md → Edge-weight computation](rca-design.md#edge-weight-computation-the-actual-unsolved-problem)).

Three properties of $r$ that drive everything below:

1. **Symmetric.** $r(A,B)=r(B,A)$ — it gives no direction, so it cannot say
   whether CPU caused latency or latency caused CPU.
2. **Blind to a third variable.** If a hidden $C$ drives both $A$ and $B$, then
   $r(A,B)$ is high even though $A$ and $B$ are causally unrelated
   (*confounding* — Section 5).
3. **Amplifies in incidents.** Restricting the window to the incident (not
   baseline) is correct — but it also means *every* metric disturbed by the
   incident now correlates with *every* other one. Correlation becomes dense
   exactly when we need it to be selective.

## 4. Incident A, the test_app throttling cascade

Real captured data: [private capture](../../data/sample-data/README.md#pre-existing-datasets) at `sample-data/test_app/hash_id/c2s`;
end-to-end run: [rca-case-study-bt.ipynb](../../obsolete/rca-case-study-bt.ipynb).

**Topology.** Business transaction `view-subset` flows:
`test_app-ui → model-test → Jaeger API`. `Jaeger API` is a downstream telemetry
provider with **request throttling** configured (a hard rate ceiling).

**What physically happened, in order:**

```mermaid
sequenceDiagram
    participant U as users
    participant P as test_app-ui
    participant M as model-test
    participant C as Jaeger API (throttled provider)
    U->>P: traffic surge on view-subset (rate ↑)
    P->>M: proportionally more requests (rate ↑)
    M->>C: rate exceeds Jaeger API throttling threshold
    C-->>M: 429 / 5xx — error rate ↑ on Jaeger API.server.http POST
    M-->>P: model-test error ↑ (propagated upstream)
    P-->>U: test_app-ui error ↑ (propagated upstream)
    Note over M: CPU wiggles slightly under more load — harmless
```

The **root cause** is `Jaeger API` / `operation.Jaeger API.server.http POST`
(metric `error`, `metric.519da52e-…​.error`): the throttle threshold sits
*below* the new request rate, so it rejects calls. The rate surge is only the
**trigger**.

**What the anomaly detector emitted** (28 anomalies in the Story):

| Entity / operation | metric | ratio (value/baseline) | role | note |
|---|---|---|---|---|
| ~21 operations across `test_app-ui`, `model-test`, `userdata-test` | `rate` | ≈ 2× | trigger | the surge, fanned out across the whole BT |
| `model-test` (service) | `cpu` | 1.97× | resource | a harmless wiggle under extra load |
| `Jaeger API.server.http POST` | `error` | 1.53× | symptom | **the actual root cause** — small number |
| `model-test.server.POST …/characteristics/systems` | `error` | 3.40× | symptom | the **loudest** error — but a victim |

The first version of the algorithm returned:

> `1. model-test   π_perim≈0.20   metric=cpu (direct on Service)`  ❌

It blamed a near-flat CPU wiggle on the wrong service. Section 5 explains the
two independent reasons it was fooled.

## 5. Why naive correlation fails

### 5.1 Confounding — `rate` is a common cause

During the surge, `model-test` CPU and `model-test` error **both rise because
the traffic rose**, not because one causes the other. Their Pearson
correlation is ≈ 0.8 — high, and entirely **spurious**:

```mermaid
flowchart LR
    rate["rate ↑ (the surge)<br/>common cause / confounder"]
    cpu["model-test CPU ↑<br/>more requests = more work"]
    err["model-test error ↑<br/>Jaeger API throttles, errors propagate up"]
    rate -->|drives| cpu
    rate -->|drives| err
    cpu ---|"r ≈ 0.8 — spurious: neither causes the other"| err
```

This is the textbook *confounding* structure (the classic "ice-cream sales
correlate with drownings because both are driven by hot weather"). Any method
that scores a node by "how anomalous and how correlated with everything" will
reward the confounded CPU. Adjusting for the confounder — removing the part of
CPU and error explained by `rate` — collapses that 0.8 to near zero
([regression adjustment for confounding](https://pmc.ncbi.nlm.nih.gov/articles/PMC5384727/)).

### 5.2 Upstream amplification — the loudest symptom is a victim

Errors propagate **callee → caller**, and they *grow* on the way up: a callee
returning 1.5× errors makes the caller retry/timeout and report 3.4× errors.
So the **magnitude ranking is inverted** relative to causality:

```mermaid
flowchart RL
    C["Jaeger API.server.http POST<br/>error 1.53× — ORIGIN"] -->|errors propagate upstream, amplifying| M["model-test error 3.40×"]
    M -->|propagate upstream| P["test_app-ui error ↑"]
```

A method that picks "the biggest error" picks `model-test` (3.40×) — a victim
two hops from the cause. The true origin `Jaeger API` (1.53×) is the *smallest*
real symptom. **Correlation + magnitude alone always points the wrong way:** at
the loudest bystander, not the quiet origin.

> **The cross-metric correlation problem, precisely:** in the incident window,
> the trigger confounds resource and symptom metrics into dense spurious
> correlation, while real symptom magnitude grows away from the cause. Raw
> correlation therefore systematically blames a confounded resource or an
> amplified downstream victim.

## 6. Incident B, Online Boutique CPU saturation

To prove the fix is not just "always ignore CPU", contrast a second real
incident: [sample-data/sample-data-bt](../../data/sample-data/sample-data-bt) (BT
`purchase`). Here the injected fault is **genuine CPU saturation on
`cartservice`**: the process is starved, so its own operations slow down, then
error out.

The decisive difference is **timing and locality**:

| | test_app: `model-test` CPU | Online Boutique: `cartservice` CPU |
|---|---|---|
| Cause of the CPU move | the traffic surge (external) | a real resource fault on this service |
| Timing vs the symptom | rises **with** the latency/error (lag ≈ 0) | rises **before** its operations' latency (lag > 0) |
| Scope | correlates with errors on the *same* service only by confounding | mechanically drives latency of *its own* operations |
| Correct verdict | CPU is **not** the cause (`Jaeger API` error is) | CPU **is** the cause (`cartservice` / `cpu`) |

```mermaid
xychart-beta
    title "Confounded (test_app): CPU and error rise together — lag 0"
    x-axis "time →" [t1, t2, t3, t4, t5, t6]
    y-axis "z-score" 0 --> 6
    line "model-test cpu" [0, 1, 4, 4, 5, 5]
    line "model-test error" [0, 1, 4, 4, 5, 5]
```

```mermaid
xychart-beta
    title "Causal (Online Boutique): CPU LEADS latency by ~2 steps"
    x-axis "time →" [t1, t2, t3, t4, t5, t6]
    y-axis "z-score" 0 --> 6
    line "cartservice cpu" [0, 3, 5, 5, 5, 5]
    line "cartservice latency" [0, 0, 1, 3, 5, 5]
```

A correct algorithm must give **opposite verdicts on these two CPU anomalies**
using the *same code path* — discriminating by causal direction and locality,
not by a per-dataset switch.

## 7. The correlation map

Physics constrains which metric pairs may carry a causal edge. RCA encodes this
through **edge kinds** (formal table in
[rca-design.md → Edge semantics](rca-design.md#edge-semantics-on-the-metric-bearing-tier)):

| Edge kind | Endpoints | Allowed metric pair | Physical meaning |
|---|---|---|---|
| **containment** | Operation → its parent Service | **USE × RED**, same service only | A saturated machine slows its *own* operations (`cpu→latency`, `mem→latency`) |
| **call** | `caller.client.X → callee.server.X` | **RED × RED** | Network dependency: a slow/failing callee degrades the caller |

```mermaid
flowchart LR
    rate["rate / workload<br/>(trigger — causes none, correlates with all)"]
    cpu["cpu / mem (USE)"] -->|"containment, SAME service: saturation → slowness"| lat["latency (RED)"]
    lat <-->|"coupled, scope-dependent: intra-service usually error→latency; cross-service latency→error"| err["error (RED)"]
    calleeLat["callee latency (RED)"] -->|"call edge: callee → caller"| callerLat["caller latency (RED)"]
    calleeErr["callee error (RED)"] -->|"call edge: callee → caller"| callerErr["caller error (RED)"]
```

Four rules follow. **Rule 4 is the dominant one** — in practice it carries most
of the root-cause signal; the others mainly remove false candidates.

1. **Cross-service `USE → RED` is forbidden.** `model-test` CPU cannot directly
   cause `Jaeger API`/`test_app-ui` RED — only the call cascade can. (Precisely
   RCAEval's `BackgroundKnowledge`, [`pc.py`](../../dependencies/rcaeval/RCAEval/graph_construction/pc.py).)
2. **`cpu → latency` only if CPU leads.** Same-service USE→RED is physical only
   when CPU rises *first* (Online Boutique). Lag 0 = confounded (test_app).
3. **`error` and `latency` are a coupled pair; the direction depends on scope —
   do not assume a fixed one.**
   * *Within one service* a failing request usually **adds** delay (retry
     loops, exception/fallback paths, connection-pool exhaustion), so the
     dominant intra-service direction is **error → latency**.
   * *Across a `call` edge* a slow callee makes the caller time out, so the
     cross-service direction is **latency → error**.
   Orient this pair from the **edge kind**, never from a global "latency causes
   error" assumption.
4. **(Dominant) Symptoms propagate callee → caller — "errors flow up the call
   graph".** This is the single most reliable RCA signal. Anomalies arrive
   bundled per scrape bucket (several seconds up to a minute), so **timing
   cannot order events inside a bucket** — within a bucket the upstream
   propagation relationship is the *only* dependable ordering, and it dominates.
   The root cause is therefore the **most-downstream** failing operation: in
   test_app, `Jaeger API.server.http POST`. Stage 3 of the pipeline (Section 8) is
   built directly on this rule, and the within-bucket tie-break (Stage 4)
   exists precisely because timestamps are useless at this resolution.

## 8. How it is solved today

The current implementation is a four-stage **priority pipeline** layered on top
of correlation. Walked on Incident A, with the real effect of each stage:

| Stage | Mechanism | Effect on the test_app incident |
|---|---|---|
| **1. Trigger demotion** | every `rate`/`workload` anomaly score × `RATE_TRIGGER_KAPPA = 0.15`; `rate` excluded from containment correlation pairs | the 21 rate anomalies collapse below the floor → the surge stops dominating |
| **2. Resource credibility (lag-gated boost)** | the `λ_perim ≈ 3` containment boost is applied only if the service's USE *leads* its operation's symptom at a positive lag and is above the noise floor | `model-test` CPU leads error by **lag 0** (confounded) → **no boost** → CPU drops out |
| **3. Structural origin** | among entities with a real (non-trigger) symptom, follow `call` edges to the **most-downstream** failing node | `test_app-ui → model-test → Jaeger API`: origin = `Jaeger API` |
| **4. Within-minute tie-break** | anomalies arrive bundled per scrape minute, so timestamps cannot order them; the critical failure is anchored to the root cause's own symptom | critical failure = `Jaeger API.server.http POST` error, not the earlier-arriving upstream noise |

Result: the verdict flips from the wrong `model-test / cpu` to the correct
**`Jaeger API / Jaeger API.server.http POST (error)`**, while Incident B still
correctly yields **`cartservice / cpu`** (Stage 2 *keeps* the boost there,
because `cartservice` CPU genuinely leads).

**The honest limitation.** Stages 1–4 work, but every constant
(`RATE_TRIGGER_KAPPA = 0.15`, `λ_perim = 3`, the lag window, the `0.30`
correlation cut-off, the severity knee `1−e^{−ratio/3}`) was hand-tuned on
**two** datasets. They are heuristics, not derived quantities, and are expected
to need re-tuning on new data. The complete list is in
[rca-design.md → Model parameters](rca-design.md#model-parameters).

## 9. How it should be solved

Every magic number in Section 8 is a stand-in for a question we should be
*answering from the data* instead of *guessing with a constant*. Four ideas,
each explained plainly and then tied to the incident. The migration plan is
[step.1.23](../../plan/step.1.22.prepare-more-test-datasets.md).

### 9.1 Remove the traffic effect first, then look

Today we shrink every `rate` anomaly by a fixed 0.15. That number is a guess.

The honest version: before comparing any two metrics, **subtract the part of
each one that the traffic volume alone can explain**, and compare what is left
over ("the residual" — the unexpected part).

Walk it on test_app. `model-test` CPU rose — but *how much of that rise is just
"more requests, so more work"?* Fit the simple relationship "CPU as a function
of request rate" on the normal period, use it to predict the CPU we *should*
see for the incident's traffic, and subtract it. What remains is ≈ 0: the CPU
did exactly what the extra traffic predicts, nothing more. Do the same for the
errors and the spurious `cpu ↔ error` link **disappears on its own** — no
multiplier needed. Meanwhile `Jaeger API`'s errors do *not* flatten out, because
throttling makes them jump far beyond what linear "more traffic" predicts —
that left-over spike is the real signal. This standard technique is called
**adjusting for a confounder**
([explanation](https://pmc.ncbi.nlm.nih.gov/articles/PMC5384727/)).

### 9.2 Test the direction instead of guessing a lag

Today we decide "is CPU the cause?" by checking whether CPU moved a few samples
*before* latency, where "a few" is a tuned number. On data bundled per minute,
that ordering is barely measurable — hence the brittleness.

The honest version asks a **counterfactual**: *"if CPU had stayed at its normal
value, would latency still have risen?"* If latency would have risen anyway,
CPU is not the cause (test_app: latency rose because `Jaeger API` throttled, with
or without the CPU wiggle → CPU exonerated). If latency would *not* have risen,
CPU is the cause (Online Boutique: starve the CPU and the slowdown is
unavoidable → CPU convicted). This is a *tested* statement about cause, not a
guess from a lag constant. Off-the-shelf methods answer exactly this query by
fitting the known service structure and checking each link statistically —
e.g. **CIRCA** ([paper](https://arxiv.org/abs/2206.05871)); a time-lag–aware
variant is **PCMCI+** ([paper](https://arxiv.org/abs/2003.03685)). We do not
need to invent the maths — we wrap one of these.

### 9.3 Rank by "how unusual", with no threshold to tune

Today "how anomalous is this?" goes through a hand-shaped curve
(`1−e^{−ratio/3}`) plus several cut-offs. Every constant is arbitrary, and a
CPU that goes 1% → 3% looks huge as a *ratio* while being trivial in reality.

The honest version uses **rank statistics**: ask only *"where does the
incident value fall inside this metric's normal spread?"* — comparable across
metrics measured in completely different units, and needing no "how loud
counts" threshold at all. A 1%→3% CPU move barely leaves its normal band and
ranks low automatically; a real saturation leaves the band entirely. The
reference implementation is **BARO**'s robust scorer
([paper](https://arxiv.org/abs/2405.09330)).

### 9.4 Prove it on many incidents, not two

Every constant above was tuned on exactly two incidents (test_app, Online
Boutique). That is why we *expect* the next dataset to break it.

The honest version is to run every change against a large public library of
**real, labelled failures** and watch the accuracy across *all* of them — if a
change helps test_app but hurts ten other incidents, it is rejected. That library
is **RCAEval** (735 real failure cases;
[paper](https://arxiv.org/abs/2412.17015)). This is the first thing
[step.1.23](../../plan/step.1.22.prepare-more-test-datasets.md) builds, before
any algorithm change.

### The one idea behind all four

Stop asking *"which metrics moved together?"* and start asking *"if this one
metric had stayed normal, would the others still have moved?"* The first
question is **correlation** — and a confounder like a traffic surge fools it
every time. The second is **causation** — and it cannot be fooled by a
confounder, because it explicitly imagines the confounder away.

## 10. Cheat sheet

| Metric pair (during an incident) | Move together? | Causal or confounded? | RCA action |
|---|---|---|---|
| `error` ↔ `error` across a `call` edge | yes | causal (callee fails caller) | **primary signal** — origin = most-downstream failing op |
| `latency` ↔ `latency` across a `call` edge | yes | causal (callee slows caller) | walk callee → caller to the origin |
| `error` ↔ `latency`, **same** operation | yes | causal, but **direction depends on scope** | intra-service usually error→latency; latency→error is the cross-service timeout case — orient by edge kind, never assume |
| `cpu` ↔ `latency`, **same** service, CPU **leads** | yes | causal (saturation) — *Online Boutique* | keep the `λ_perim` boost |
| `cpu` ↔ `latency`/`error`, same time (lag 0) | yes | **confounded** by `rate` — *test_app* | reject as cause; demote |
| `cpu` ↔ RED across **different** services | often | confounded / non-physical | forbidden edge — never a direct cause |
| `rate` ↔ anything | almost always | trigger / confounder | demote now; subtract its effect (step 1.23) |

**One sentence to remember:** *correlation tells you which metrics are
disturbed; only causal reasoning tells you which disturbance came first — and in
an incident those are almost never the same entity.*

## 11. Capture and treatment improvements

Core thesis: **the largest RCA gains come from capturing better signals, not
from smarter algorithms on weak ones.** Every heuristic in Section 8 exists only
to *compensate for a signal we failed to capture*. Capture the right thing and
the heuristic — and its brittle constant — disappears. Below is the concrete
improvement programme; it should become the first substep of
[step.1.23](../../plan/step.1.22.prepare-more-test-datasets.md), ahead of any
algorithm change.

### 11.1 Better signals to capture (not the ones we already have)

| We capture today | The blind spot it creates | Capture instead / additionally | What it fixes |
|---|---|---|---|
| `rate` raw, then heuristically demote it | the surge confounds *every* other metric; we paper over it with `×0.15` | the **load-conditioned residual** of each RED metric: actual − value expected at this rate (expectation learned on healthy data) | the rate confounder vanishes *at the source*; `RATE_TRIGGER_KAPPA` is no longer needed (test_app: model-test CPU/error residual ≈ 0) |
| a single generic `error` | throttling/rate-limit (429) is mixed into one number and is **invisible**, although it is the actual test_app root cause | **error split by class**: `throttled/429`, `timeout`, `5xx`, `4xx`, `circuit-open`, `retry-count` | `Jaeger API` throttling becomes a *direct first-class signal*, not something inferred from a tiny error ratio |
| `cpu`/`mem` as % utilization | the ratio illusion — 1%→3% looks identical to 60%→99% | **saturation/pressure**: distance-to-limit, cgroup `cpu.stat` throttled-time, Linux **PSI** stall %, run-queue length, memory-vs-limit & working-set growth slope | the headroom logic and the `_USE_SIGNIFICANCE` cutoff become unnecessary; saturation *leads* latency, so it is a real causal anchor |
| `latency` inclusive (whole subtree) | cannot tell "**I** am slow" from "my **callee** is slow" | **span exclusive/self-time** vs downstream-time, from traces | callee→caller becomes a *measured* fact, not a correlation guess |
| no causal provenance at all | callee→caller is *inferred* by the structural-downstream heuristic | **error/latency provenance** from trace status propagation: which downstream span caused this span's failure | the origin is *read off the trace*; the structural-downstream override and the within-bucket ordering problem both disappear |
| bucketed levels only (per-minute) | onset order is destroyed inside the bucket | **change-point / onset timestamp at raw resolution** (detect before bucketing) + first derivative | restores the ordering the bucketing threw away — attacks the within-minute problem at its cause |
| `rate` only for load | cannot apply Little's law; "hit the concurrency limit" is unseen | **in-flight requests, queue/pool depth, concurrency-limit utilization** | queueing and limit-throttling become visible *as leading indicators*, before error/latency move |

### 11.2 Better treatment of the signals (before scoring & correlating)

| Treatment today | Problem | Improved treatment | Effect |
|---|---|---|---|
| baseline = flat historical mean | ignores load entirely | **load-conditioned baseline**: expected = f(rate, in-flight) fitted on healthy data; anomaly = deviation from the *load-adjusted* expectation | rate confounding removed by construction; no demote constant |
| `anomaly_score` via the ratio knee `1−e^{−ratio/3}` | ratio illusion; arbitrary curve | score by **how far into the unused headroom** a resource went, and by the **rank** of the value inside the metric's own healthy spread (nonparametric) | a 1%→3% CPU move is automatically trivial; no `/3`, no floor constants |
| one anomaly number per metric | conflates *"is it bad"* with *"is it the cause"* | keep **two separate signals**: **severity** (user impact) and **causal-leadership** (does it lead in time / is it the trace-provenance origin) | ranking by causality, not loudness — directly fixes the inverted-magnitude trap (the loud upstream victim no longer wins) |
| correlate raw aligned series | dense + confounded; everything correlates | correlate **residual** streams, and when traces exist prefer **provenance edges** over statistical edges entirely | structure replaces guesswork; correlation becomes a fallback, not the primary evidence |

### 11.3 Where the leverage is

The two highest-value items, because each converts the *hardest heuristic* into
a *captured fact*:

1. **Error-class split (incl. `throttled/429`)** — turns the test_app root cause
   from "a 1.53× error we must reason about" into an explicit "Jaeger API is
   rejecting calls" signal. Cheap (already in HTTP status / gRPC code).
2. **Trace provenance** — turns callee→caller from an inferred heuristic
   (Section 8, Stage 3) into a directly observed edge, and makes the
   within-bucket timing problem irrelevant (provenance does not need ordering).

Guiding principle for [step.1.23](../../plan/step.1.22.prepare-more-test-datasets.md):
prefer **saturation** signals (they *lead* failures) and **provenance** signals
(they *are* the causal edge) over symptom levels (they only *follow*). Better
inputs make the algorithm — and its lambdas — small.

Reference signal definitions: the **USE method** names *Saturation* an
explicit, first-class signal alongside Utilization
([Gregg, USE method](https://www.brendangregg.com/usemethod.html)); Linux
**PSI** quantifies resource stall directly
([kernel docs](https://docs.kernel.org/accounting/psi.html)); span self-time
and status propagation are standard OpenTelemetry tracing semantics
([OpenTelemetry trace spec](https://opentelemetry.io/docs/specs/otel/trace/api/)).
