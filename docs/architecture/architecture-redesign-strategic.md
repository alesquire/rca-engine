# Architecture Redesign — Strategic (Level 2)

Deliverable of [step.1.30.architecture-refresh.md](../../plan/step.1.30.architecture-refresh.md), Level 2: the deep rethink that lifts RCA reliability beyond what tuning can reach. Level 1 critical updates and the gap register live in [architecture-redesign-local.md](architecture-redesign-local.md). Base design: [rca-design.md](../root-cause-analysis/rca-design.md); current algorithm state: [algorithm-extensions.md](../root-cause-analysis/algorithm-extensions.md).

<!-- TOC -->
* [Architecture Redesign — Strategic (Level 2)](#architecture-redesign--strategic-level-2)
  * [1. Target properties](#1-target-properties)
  * [2. Applicability constraint: rare incidents](#2-applicability-constraint-rare-incidents)
  * [3. Code-derived behavior models (research)](#3-code-derived-behavior-models-research)
    * [3.1 A — Resilience-contract extraction](#31-a--resilience-contract-extraction)
    * [3.2 B — Analytical queueing models](#32-b--analytical-queueing-models)
    * [3.3 C — Digital twin / in-silico fault injection](#33-c--digital-twin--in-silico-fault-injection)
    * [3.4 D — LLM-assisted extraction](#34-d--llm-assisted-extraction)
  * [4. Frontier directions (research)](#4-frontier-directions-research)
    * [4.1 F1 — Observability time-series foundation models](#41-f1--observability-time-series-foundation-models)
    * [4.2 F2 — Topological Hawkes processes on anomaly events](#42-f2--topological-hawkes-processes-on-anomaly-events)
    * [4.3 F3 — Recurring-failure localization](#43-f3--recurring-failure-localization)
    * [4.4 F4 — Incident memory and retrieval](#44-f4--incident-memory-and-retrieval)
    * [4.5 F5 — Agentic LLM RCA](#45-f5--agentic-llm-rca)
    * [4.6 F6 — Simulation-based inference](#46-f6--simulation-based-inference)
    * [4.7 F7 — Active diagnosis](#47-f7--active-diagnosis)
    * [4.8 F8 — Trace critical-path analysis](#48-f8--trace-critical-path-analysis)
    * [4.9 Composition map](#49-composition-map)
  * [5. Design changes](#5-design-changes)
    * [5.1 D1 — State-timeline evidence model](#51-d1--state-timeline-evidence-model)
    * [5.2 D2 — Mechanism-based causal edge model](#52-d2--mechanism-based-causal-edge-model)
    * [5.3 D3 — Sequential root-cause posterior](#53-d3--sequential-root-cause-posterior)
    * [5.4 D4 — Learned parameters](#54-d4--learned-parameters)
  * [6. Component architecture (target)](#6-component-architecture-target)
  * [7. Migration path](#7-migration-path)
  * [8. What survives unchanged](#8-what-survives-unchanged)
  * [9. Open decisions](#9-open-decisions)
<!-- TOC -->

## 1. Target properties

1. Level 2 replaces the arithmetic core (severity curve → correlation → PPR → rank surgery) with an **evidence-accumulating causal engine**; scoping, topology, and role semantics stay.

| Property | Today (post-Level 1) | Level 2 target |
|---|---|---|
| Evidence unit | Anomaly interval snapshot | Metric state timeline (D1) |
| Edge strength | `γ · max\|Pearson\|` on residuals | Mechanism-based conditional model + hypothesis test (D2) |
| Verdict | PPR rank + depth-bias swaps | Posterior over candidates with confidence (D3) |
| Parameters | Hand-set seeds, swept per rule | Calibrated from baselines + learned from labelled corpus (D4) |
| Update mode | Incremental recompute (C3) | Native sequential inference (D3) |
| Institutional memory | None — every incident analysed from scratch | Incident memory + recurring-failure fast path (F3/F4) |

## 2. Applicability constraint: rare incidents

1. Incidents per business transaction occur a few times a year — there is no incident statistic to learn cause→effect strengths from.
2. This does **not** block causal-model fitting per se: CIRCA-style conditional models are fitted on *healthy* history (abundant), and incidents enter only at inference time ([requirements.md §NFR](../../requirements.md#non-functional-requirements) states the same framing: rare events, rich normal statistics).
3. The real limitation is sharper: a model fitted on the healthy operating envelope has **never observed the fault regime** — healthy telemetry contains no DB at 100% CPU, no timeout cliff, no retry storm — so fitted mechanisms extrapolate exactly where RCA needs them.
   1. Evidence: data-driven causal RCA is fragile on real systems ([How Far Are We? — arXiv 2408.13729](https://arxiv.org/abs/2408.13729)); the field is shifting toward injecting system knowledge instead of discovering everything from data.
4. Consequence: fault-regime mechanism must come from a source other than incident statistics — the **source code and configuration** ([§3](#3-code-derived-behavior-models-research)), **simulation** ([§3.3](#33-c--digital-twin--in-silico-fault-injection), [§4.6](#46-f6--simulation-based-inference)), or **data that is dense even when incidents are rare** ([§4.1](#41-f1--observability-time-series-foundation-models), [§4.2](#42-f2--topological-hawkes-processes-on-anomaly-events)).
5. Data-density inventory — what each learning signal actually offers at target volumetrics ([requirements.md](../../requirements.md#non-functional-requirements)):

| Signal | Volume | Enough to learn from? |
|---|---|---|
| Healthy metric samples | 30 metrics × 300k processes × 1/min | yes — baselines, conditional models, embeddings |
| Anomaly events | ~1/min average, 10/s peaks | yes — event-cascade statistics accumulate fast even though incidents are rare |
| Labelled incidents | a few per BT per year | no for training; correctly sized for **held-out validation** |
| Source code + config | most services | yes — mechanism without observation |
| Simulator runs | unlimited | yes — with real-capture calibration ([§3.3](#33-c--digital-twin--in-silico-fault-injection).3) |

## 3. Code-derived behavior models (research)

Four families, ordered by increasing ambition; each feeds a specific slot in the existing architecture.

### 3.1 A — Resilience-contract extraction

1. Static analysis of the service code extracts per-call-site behavior contracts: RPC targets, timeout/retry/circuit-breaker/bulkhead configuration, thread and connection pool sizes, exception-to-response mapping.
2. Contract example: "A→B has timeout 2 s and 3 retries ⇒ B latency > 2 s converts to A errors after ~6 s, with ×3 request amplification on B".
3. Feasibility precedent: [Filibuster (SoCC'21)](https://christophermeiklejohn.com/publications/filibuster-socc-2021.pdf) statically analyzes each RPC framework to enumerate throwable exceptions per call site plus service-specific failure responses on industrial microservice code ([method overview](https://christophermeiklejohn.com/filibuster/2021/10/06/filibuster-2.html)).
4. Landing slot: contracts become causality-registry rows with **derived** strengths and conditions, replacing the hand-set seed γ of [algorithm-extensions.md §3.4](../root-cause-analysis/algorithm-extensions.md#34-causality-matrix-registry).
5. Risk: lowest of the four — no simulator, no learning; deterministic and reviewable output.

### 3.2 B — Analytical queueing models

1. A layered-queueing-network (LQN) model per service is built from call structure and parameterized (service demands) from **normal** telemetry — no incident data needed.
2. Established line of work: static analysis → LQN ([Springer 2022](https://link.springer.com/chapter/10.1007/978-3-031-20984-0_5)); architecture-based prediction with the [Palladio Component Model](https://dl.acm.org/doi/10.1145/1216993.1217006); CIPM-style pipelines keep the model continuously calibrated from monitoring ([PCM retrospective](https://medium.com/jss-editors-selection/the-palladio-component-model-for-model-driven-performance-prediction-a2b086a34d03)).
3. Payoff: queueing math **predicts** the latency knee at 95% utilization from mechanism, even though telemetry never visited that region — the exact extrapolation hole of [§2](#2-applicability-constraint-rare-incidents).3.
4. Landing slot: RCA by model inversion — for each candidate root cause, forward-simulate "what symptoms would X's failure produce under the observed workload"; the verdict is the best-matching hypothesis. This is the hypothesis-testing engine variant of [D3](#53-d3--sequential-root-cause-posterior).

### 3.3 C — Digital twin / in-silico fault injection

1. A + B compose into a discrete-event simulator of the mesh; injecting the fault catalog ([requirements.md §Fault Scenarios](../../requirements.md#fault-scenarios)) generates unlimited **labeled** incidents — the training corpus [D4](#54-d4--learned-parameters) lacks.
2. Precedent from domains with scarce fault data: digital twins used to train Bayesian networks for fault diagnostics ([Sensors 2022](https://pmc.ncbi.nlm.nih.gov/articles/PMC8874643/); [framing](https://arxiv.org/html/2411.01360v1)).
3. Known trap and mitigation: synthetic performance does not transfer blindly (RCAEval's central finding — [arXiv 2412.17015](https://arxiv.org/abs/2412.17015)); therefore calibrate the twin against real captures (test_app), train only on synthetic, and reserve **all** real incidents as the held-out test set.

### 3.4 D — LLM-assisted extraction

1. Where deterministic static analysis stops (dynamic dispatch, config indirection, exception-handling semantics), an LLM reads the code **offline** and emits the same structured behavior contracts as [§3.1](#31-a--resilience-contract-extraction).
2. Runtime stays deterministic — consistent with the NFR "LLM only as exception" ([requirements.md §NFR](../../requirements.md#non-functional-requirements)) — and the extraction tooling pre-stages Phase 4 agentic RCA ([plan.md §Phase 4](../../plan/plan.md)).
3. External validation of the direction: COCA performs generative RCA for distributed systems **with code knowledge** as a first-class input ([COCA, ICSE'25](https://www.researchgate.net/publication/390354242_COCA_Generative_Root_Cause_Analysis_for_Distributed_Systems_with_Code_Knowledge)).

## 4. Frontier directions (research)

1. Beyond the well-documented causal line, eight frontier families apply; the common pattern across them is **neuro-symbolic composition** — learned components inside structural scaffolding ([NeSy-Edge 2026](https://arxiv.org/pdf/2603.21145); survey of the field: [arXiv 2408.00803](https://arxiv.org/html/2408.00803v1)).
2. Summary — ordered by the data they need (the binding constraint per [§2](#2-applicability-constraint-rare-incidents).5):

| # | Family | One-line idea | Needs | Maturity |
|---|---|---|---|---|
| F1 | Observability foundation models | zero-shot forecasting/scoring + metric embeddings, no per-metric tuning | pretrained weights (open) | shipping (2025) |
| F2 | Topological Hawkes processes | learn causal excitation between anomaly-event types on the topology | anomaly events (dense) | active research |
| F3 | Recurring-failure localization | match a new failure to learned historical failure classes in <1 s | labelled failures (twin + accumulated verdicts) | reproducible (FSE'22) |
| F4 | Incident memory + retrieval | every closed Story becomes a searchable case enriching future verdicts | own verdict history | industrial practice |
| F5 | Agentic LLM RCA | tool-using agents reason over deterministic evidence artifacts | evidence tools + LLM | benchmark race (2025–26) |
| F6 | Simulation-based inference | neural posterior trained on twin runs inverts the simulator | digital twin ([§3.3](#33-c--digital-twin--in-silico-fault-injection)) | maturing methodology |
| F7 | Active diagnosis | pick the next most informative probe by information gain | posterior (D3) + probe executors | classic theory, unused in APM |
| F8 | Trace critical-path analysis | healthy-vs-incident critical-path diff pinpoints where BT time is lost | traces (already assumed) | deployed at scale (Uber) |

### 4.1 F1 — Observability time-series foundation models

1. Toto is an open-weights time-series foundation model trained on observability telemetry; zero-shot forecasting enables anomaly scoring **with no per-series tuning**, benchmarked on BOOM (350M observations, 2 807 production series) ([Datadog 2025](https://www.datadoghq.com/blog/ai/toto-boom-unleashed/); [arXiv 2505.14766](https://arxiv.org/html/2505.14766v1)).
2. Landing slots, in order of leverage:
   1. Probe quality — forecast-residual severity replaces per-metric baseline fitting in the anomaly engine (upstream, but our probes inherit the quality).
   2. Cold start — zero-shot scoring covers new services with no history, closing the cold-start fallback of [D2](#52-d2--mechanism-based-causal-edge-model).6.
   3. Series **embeddings** — a learned metric-similarity space replaces the hand-set `_M` family-compatibility matrix in Story clustering ([rca-design.md §Anomaly similarity](../root-cause-analysis/rca-design.md#anomaly-similarity-function)).
3. Fit to volumetrics: designed for billions of ephemeral series — matches the 100k-deployment target ([requirements.md](../../requirements.md#non-functional-requirements)).

### 4.2 F2 — Topological Hawkes processes on anomaly events

1. A Hawkes process models events that **excite** other events; the topological variant constrains which event type can excite which by the network topology — learning a causal structure over *event sequences*, not metric series ([THP](https://www.researchgate.net/publication/360864465_THPs_Topological_Hawkes_Processes_for_Learning_Causal_Structure_on_Event_Sequences); transformer variants [IEEE 2025](https://ieeexplore.ieee.org/document/11048528/); root-cause-alarm application in telecom: [HPCI, arXiv 2105.03092](https://arxiv.org/abs/2105.03092)).
2. Why this fits us uniquely well:
   1. Our native input **is** an anomaly-event stream on a topology — exactly the THP data model; G1's open/close intervals make it richer (durations, not just points).
   2. Anomaly events are **dense** (~1/min average, [§2](#2-applicability-constraint-rare-incidents).5) — the excitation statistics accumulate in weeks, sidestepping the rare-incident constraint entirely.
   3. Point-process intensity updates per event — incremental by construction, aligned with `recalculate()`.
3. Landing slot: a learned event-level propagation model that either (a) supplies edge evidence to [D3](#53-d3--sequential-root-cause-posterior) alongside D2's metric-level tests, or (b) replaces metric correlation as the primary edge-strength source, demoting Pearson to a diagnostic.
4. Telecom precedent solves our exact shape of problem: influence maximization on the learned alarm-excitation graph identifies the root-cause alarm in a live stream ([HPCI](https://arxiv.org/abs/2105.03092)).

### 4.3 F3 — Recurring-failure localization

1. Most production failures **recur**; DejaVu trains a GNN on historical failures over the dependency graph and localizes a new failure to component + failure class in under a second, interpretable both globally and locally ([DejaVu, FSE'22](https://arxiv.org/abs/2207.09021); [code + datasets](https://github.com/NetManAIOps/DejaVu); successor [DeepHunt, TOSEM'24](https://nkcs.iops.ai/wp-content/uploads/2024/12/TOSEM24DeepHunt.pdf)).
2. Landing slot: a **fast path** in front of the from-scratch engine — "have we seen this before?"; on a match, the verdict arrives with the historical fix context; on a miss, the full pipeline runs.
3. Label supply resolves via [§3.3](#33-c--digital-twin--in-silico-fault-injection): twin-generated failures bootstrap the classes; operator-confirmed verdicts ([F4](#44-f4--incident-memory-and-retrieval)) grow them over time.

### 4.4 F4 — Incident memory and retrieval

1. Industrial state of practice: mine causal knowledge from past incident investigations and retrieve it for new incidents — Salesforce ([arXiv 2204.11598](https://arxiv.org/pdf/2204.11598)), Microsoft RCACopilot (76.6% root-cause-category accuracy over 40k incidents, [paper](https://yinfangchen.github.io/assets/pdf/rcacopilot_paper.pdf)), retrieval-equipped RCA agents ([Microsoft Research](https://www.microsoft.com/en-us/research/publication/exploring-llm-based-agents-for-root-cause-analysis/)).
2. Landing slot: an **incident-memory store** behind the verdict publisher — each closed Story persists `{evidence vector, verdict, operator confirmation, remediation}`; at publication, the k nearest past cases attach to the new verdict as context.
3. This is the correct answer to "few incidents": each rare incident is squeezed for maximal reuse instead of being forgotten after resolution.
4. Deterministic core untouched — memory enriches the verdict, never decides it.

### 4.5 F5 — Agentic LLM RCA

1. The 2025–26 frontier is tool-using LLM agents over telemetry: LATS-RCA (language-agent tree search, 91.3% on open benchmarks — [arXiv 2605.03505](https://arxiv.org/html/2605.03505)), TopoEvo (topology-aware self-evolving agents — [arXiv 2605.15611](https://arxiv.org/pdf/2605.15611)), KRCA at hyper-scale ([arXiv 2607.01788](https://arxiv.org/html/2607.01788v1)), RL-refined localization (ThinkFL — [arXiv 2504.18776](https://arxiv.org/pdf/2504.18776)); benchmarks now exist to keep them honest (OpenRCA @ ICLR'25, Cloud-OpsBench — [arXiv 2603.00468](https://arxiv.org/pdf/2603.00468); curated index: [awesome-LLM-AIOps](https://github.com/Jun-jie-Huang/awesome-LLM-AIOps)).
2. The consistent architectural lesson across these systems: the agent is only as good as its **deterministic evidence tools** — dependency queries, metric explorers, trace analyzers.
3. Landing slot: our pipeline becomes the agent's tool layer — `Story.troubleshooting`, per-edge weight traces, verdict history, and the registry audit are ready-made agent tools; the agent handles the long tail the deterministic engine flags as low-confidence ([D3](#53-d3--sequential-root-cause-posterior).2 gap signal).
4. This is Phase 4 ([plan.md](../../plan/plan.md)) arriving on schedule, not a Level 2 dependency; COCA additionally shows the agent consuming **code knowledge** ([§3.4](#34-d--llm-assisted-extraction).3) — the two research lines converge.

### 4.6 F6 — Simulation-based inference

1. SBI trains a neural network on simulator runs to output the posterior over parameters given observations, for models whose likelihood is intractable — the standard methodology where mechanistic simulators exist ([Cranmer et al., PNAS](https://arxiv.org/abs/1911.01429)).
2. Applied-diagnosis precedent: Bayesian equipment condition monitoring via SBI ([arXiv 2604.20735](https://arxiv.org/pdf/2604.20735)); structural damage detection ([Engineering with Computers 2026](https://link.springer.com/article/10.1007/s00366-026-02332-2)).
3. Landing slot: the mathematically principled inversion of the digital twin — train an amortized posterior `P(root cause | Story evidence)` on twin runs; at incident time inference is a single forward pass (milliseconds, fits the <1 min NFR).
4. This upgrades the twin from a data generator ([§3.3](#33-c--digital-twin--in-silico-fault-injection)) to the **likelihood itself**, and gives [D3](#53-d3--sequential-root-cause-posterior) v2 a third engine option beside graphical inference and queueing inversion.
5. Determinism note: the network is frozen at deploy — same input, same posterior — satisfying the deterministic-algorithms NFR.

### 4.7 F7 — Active diagnosis

1. Classic result: when passive evidence is ambiguous, selecting the next probe by expected information gain localizes faults with 60–75% fewer checks than preplanned probing ([Rish et al.](https://users.ece.cmu.edu/~spertet/papers/rish2004_active_probing.pdf); entropy-approximation selection: [arXiv 1207.1418](https://arxiv.org/pdf/1207.1418)).
2. Landing slot: when the [D3](#53-d3--sequential-root-cause-posterior) posterior gap between rank 1 and rank 2 is below threshold, emit a **"next best check"** recommendation — a synthetic transaction, a targeted DB query, a log fetch — ranked by information gain over the posterior.
3. This grounds the Phase 4 "hypothesis-based try-and-check loop" ([plan.md §Phase 4](../../plan/plan.md)) in deterministic math; the LLM agent ([§4.5](#45-f5--agentic-llm-rca)) becomes the executor of information-gain-chosen probes rather than a free-form guesser.

### 4.8 F8 — Trace critical-path analysis

1. CRISP computes the critical path (the longest chain of dependent spans) across large trace volumes and diffs it top-down per endpoint; deployed across ~40k endpoints at Uber ([Uber blog](https://www.uber.com/en-SE/blog/crisp-critical-path-analysis-for-microservice-architectures/); [USENIX ATC'22](https://www.usenix.org/sites/default/files/conference/protected-files/atc22_slides_zhang-zhizhou.pdf)).
2. Landing slot: for latency Stories, the healthy-vs-incident **critical-path diff of the affected BT** pinpoints the exact operation where the time is lost — a mechanism-level confirmation that metric correlation cannot give.
3. Cheapest frontier row: deterministic, uses traces the system already assumes ([requirements.md §Telemetry](../../requirements.md#2-telemetry)), and strengthens the BT-scoping differentiator ([rca-design.md §BT Scoping](../root-cause-analysis/rca-design.md#bt-scoping-graph-slice)).

### 4.9 Composition map

| Frontier | Lands in ([§6](#6-component-architecture-target)) | Replaces / augments | Prerequisite |
|---|---|---|---|
| F1 embeddings | story-builder similarity | replaces `_M` matrix | open weights only |
| F1 zero-shot scoring | probes (upstream) / cold-start | replaces per-metric baselines | open weights only |
| F2 Hawkes | edge-evidence-engine | augments (or replaces) metric correlation | G1 lifecycle events accumulating |
| F3 recurring match | fast path before posterior-engine | augments — shortcut, never override | labelled classes (twin, F4) |
| F4 incident memory | store behind verdict-publisher | augments verdicts with precedent | verdict store (exists) |
| F5 agents | above verdict-publisher (Phase 4) | handles low-confidence long tail | evidence tools (exist as `troubleshooting`) |
| F6 SBI | posterior-engine (D3 v2 option) | replaces hand-built inference | digital twin ([§3.3](#33-c--digital-twin--in-silico-fault-injection)) |
| F7 active diagnosis | verdict-publisher extension | adds "next best check" output | D3 posterior |
| F8 critical path | edge-evidence-engine (latency Stories) | augments with trace mechanism | trace access |

## 5. Design changes

### 5.1 D1 — State-timeline evidence model

1. Every metric carries a per-tick state ∈ {`normal`, `anomalous(z)`, `silent`, `recovered`}; the timeline generalizes C1's interval ([architecture-redesign-local.md §2.1](architecture-redesign-local.md#21-c1--anomaly-interval-lifecycle)).
2. A Story is the union of overlapping abnormal timelines plus attached change events — an evidence log, not a snapshot.
3. All downstream layers consume timelines: correlation reads aligned state+value series; the posterior (D3) reads state transitions as evidence arrival.
4. `silent` is a first-class state, turning down-service inheritance ([algorithm-extensions.md §3.2](../root-cause-analysis/algorithm-extensions.md#32-down-service-operation-inheritance)) into a state-transition rule instead of column surgery.
5. The timeline stream is also exactly the event-sequence input [F2](#42-f2--topological-hawkes-processes-on-anomaly-events) trains on.

### 5.2 D2 — Mechanism-based causal edge model

1. Hybrid sourcing per [§2](#2-applicability-constraint-rare-incidents)/[§3](#3-code-derived-behavior-models-research): **structure and fault-regime mechanism from code** ([§3.1](#31-a--resilience-contract-extraction)/[§3.2](#32-b--analytical-queueing-models)), **parameters from healthy telemetry**.
2. For registry-admitted pairs a conditional model of dst→src influence is fitted on healthy history; during an incident the edge evidence is the abnormality of the src residual given dst — regression-based hypothesis testing as in CIRCA ([KDD'22](https://arxiv.org/abs/2206.05871)); outside the healthy envelope the code-derived contract supplies the expected behavior.
3. The causality registry ([algorithm-extensions.md §3.4](../root-cause-analysis/algorithm-extensions.md#34-causality-matrix-registry)) survives as the **structural prior**: eligibility, direction, condition names; hand-set γ strengths are replaced by code-derived contracts and fitted coefficients.
4. Edge output changes type: from a scalar weight to `{influence probability, lag estimate, confidence}` — the input unit of D3.
5. Independent evidence sources feed the same edge unit: metric-level tests (this section), event-level excitation ([F2](#42-f2--topological-hawkes-processes-on-anomaly-events)), trace critical-path deltas ([F8](#48-f8--trace-critical-path-analysis)).
6. Lagged causal discovery (PCMCI+ — [Runge 2020](https://arxiv.org/abs/2003.03685)) runs offline as an enrichment pass proposing edges neither topology nor code analysis knows; Pearson-on-residuals remains only as the cold-start fallback ([F1](#41-f1--observability-time-series-foundation-models).2 shrinks that fallback further).

### 5.3 D3 — Sequential root-cause posterior

1. Per Story the engine maintains a posterior distribution over root-cause candidates (entities + attached change events), updated each time evidence arrives: a state transition (D1), an edge test result (D2/F2/F8), or a change event.
2. The verdict is the posterior top-K with explicit confidence: the mass gap between rank 1 and rank 2 replaces the implicit "trust the swap" of today's depth-bias — and, when small, triggers [F7](#47-f7--active-diagnosis) probe recommendations and [F5](#45-f5--agentic-llm-rca) escalation.
3. Publication rule: publish when the posterior mode is stable for `STABLE_RUN` updates ([architecture-redesign-local.md §2.3](architecture-redesign-local.md#23-c3--re-entrant-incremental-pipeline).7), making time-to-verdict a measured property rather than a batch artifact.
4. Today's post-hoc rank surgery becomes model structure:
   1. Depth-bias swap ([algorithm-extensions.md §3.6](../root-cause-analysis/algorithm-extensions.md#36-depth-bias-tiebreak)) → prior favoring downstream `resource` candidates on the failing chain.
   2. Structural-origin override ([rca-design.md §RCA output structure](../root-cause-analysis/rca-design.md#rca-output-structure-per-story)) → likelihood term from call-edge direction.
   3. Rate/trigger demotion (R1) → zero prior for `trigger`-role candidates, semantics unchanged.
5. Staged adoption: v1 keeps PPR as the propagation model and treats its warm-started visit distribution as the candidate prior; v2 replaces the walk with one of three engines — direct graphical inference on D2 edge probabilities, queueing-model inversion ([§3.2](#32-b--analytical-queueing-models).4), or amortized SBI over the twin ([§4.6](#46-f6--simulation-based-inference)).
6. Re-entrancy, lifecycle handling, and calibrated confidence are properties of the representation, not bolted-on features — this is the architectural payoff.

### 5.4 D4 — Learned parameters

1. Two tiers, by data availability:
   1. **Label-free calibration** — window-derived rules for `N_MIN`, `close_grace`, clustering threshold `THETA` (from scrape interval and baseline-window length; design in [algorithm-extensions.md §3.12](../root-cause-analysis/algorithm-extensions.md#312-auto-calibrate-story-clustering-knobs)).
   2. **Supervised tuning** — labelled incidents; features = per-candidate evidence vector (rc_role, chain depth, lead lag, edge influence, severity rank), target = ground-truth root cause; model = pairwise ranker with monotonicity constraints on evidence features.
2. Corpus for the supervised tier: synthetic incidents generated by the digital twin ([§3.3](#33-c--digital-twin--in-silico-fault-injection)), calibrated against real captures; real incidents stay a held-out test set; the same corpus trains [F3](#43-f3--recurring-failure-localization) failure classes.
3. The learned model outputs either tuned registry strengths (conservative) or a direct candidate re-scoring function (aggressive) — [Open decision 3](#9-open-decisions).
4. Guard rails: leave-one-dataset-family-out cross-validation plus the Avg@5 gate ([algorithm-extensions.md §3.13](../root-cause-analysis/algorithm-extensions.md#313-avg5-cross-dataset-generalisation-gate)); a model that only wins in-family is rejected.
5. Inference stays deterministic — parameters frozen at deploy, no online learning ([requirements.md §NFR](../../requirements.md#non-functional-requirements)).

## 6. Component architecture (target)

```plantuml
@startuml
title RCA Module — Level 2 target

skinparam component {
  BackgroundColor<<internal>> #B3D9FF
  BackgroundColor<<store>> #FFE0B3
  BackgroundColor<<external>> #E8E8E8
}

queue "rca-event-bus" as BUS
component "story-builder\n(event-driven; F1 embeddings)" <<internal>> as SB
database "story-state-store\n(D1 timelines, open Stories)" <<store>> as SSS
database "calibration-store\n(code contracts, fitted models,\nlearned parameters)" <<store>> as CAL
component "edge-evidence-engine\n(D2 tests, F2 excitation,\nF8 critical-path)" <<internal>> as EEE
component "recurring-failure matcher\n(F3 fast path)" <<internal>> as RFM
component "posterior-engine\n(D3 sequential inference)" <<internal>> as PE
component "verdict-publisher\n(stability rule, F7 next-best-check)" <<internal>> as VP
database "incident-memory\n(F4 cases + confirmations)" <<store>> as IM
component "offline model factory\n(code analysis, queueing models,\ndigital twin, SBI training,\nD4 learning, PCMCI+)" <<external>> as OL
database "rca-verdict-store" <<store>> as VS

BUS --> SB : AnomalyRaised / Normalized / ChangeEvent
SB --> SSS : timeline deltas
SSS --> RFM : evidence vector
RFM --> PE : matched class prior (or miss)
SSS --> EEE : incident windows
CAL --> EEE : contracts + fitted models
EEE --> PE : edge evidence
SSS --> PE : state transitions
PE --> VP : posterior updates
VP --> VS : Verdict (versioned)
IM --> VP : k nearest past cases
VP --> IM : closed Story + confirmation
OL --> CAL : refreshed contracts / models / parameters
@enduml
```

## 7. Migration path

| Order | Item | Depends on | Retires |
|---|---|---|---|
| 1–4 | Level 1 C2 → C1 → C3 → C4 | [architecture-redesign-local.md §4](architecture-redesign-local.md#4-execution-order) | knee, `TAU`, batch-only mode, hand-set seeds |
| 5 | A — resilience-contract extraction ([§3.1](#31-a--resilience-contract-extraction)) | C4 registry stabilized | hand-set registry γ (first slice) |
| 6 | D2 mechanism-based edge model | step 5 + C4 corpus | `γ · max\|Pearson\|` arithmetic |
| 7 | D3 sequential posterior (v1: PPR prior) | D2, C3 | depth-bias swap and structural override as post-hoc steps |
| 8 | B/C — queueing models + digital twin ([§3.2](#32-b--analytical-queueing-models)/[§3.3](#33-c--digital-twin--in-silico-fault-injection)) | step 5 contracts | corpus scarcity for D4 |
| 9 | D4 learned parameters | step 8 corpus | remaining hand-set constants |
| 10 | D3 v2 (graphical inference / queueing inversion / SBI) | D2 maturity, D4 | PPR as the verdict engine |

1. Frontier lane — independent adoptions, each gated by the Avg@5 rule, ordered by prerequisite readiness:

| Wave | Frontier rows | Why this wave |
|---|---|---|
| Near (parallel to Level 1) | F8 critical path; F4 incident memory | deterministic, no training, inputs already exist |
| Mid (after G1 events accumulate) | F1 embeddings + zero-shot; F2 Hawkes | need event history / open weights only |
| Late (after twin) | F3 recurring matcher; F6 SBI; F7 active diagnosis; F5 agents (Phase 4) | need labelled classes, twin, or posterior |

2. D1 is not a separate build item — it emerges from C1 + C3 state and is formalized when D3 starts.

## 8. What survives unchanged

1. Story/BT scoping as the differentiator over open-source RCA ([rca-design.md §Key Takeaway](../root-cause-analysis/rca-design.md#key-takeaway-updated)).
2. The graph model: tiers, perimeters, edge kinds, BT slices ([rca-design.md §Graph Model](../root-cause-analysis/rca-design.md#graph-model)).
3. `rc_role` semantics and rules R1–R3 ([algorithm-extensions.md §3.1](../root-cause-analysis/algorithm-extensions.md#31-rc_role-classification--verdict-field)).
4. The causality registry as structural prior ([§3.4](../root-cause-analysis/algorithm-extensions.md#34-causality-matrix-registry)).
5. The regression harness and dataset corpus as the acceptance instrument ([§4](../root-cause-analysis/algorithm-extensions.md#4-dataset-coverage-and-regression-baseline)).

## 9. Open decisions

1. **D3 v2 engine**: graphical inference on D2 edges vs queueing-model inversion ([§3.2](#32-b--analytical-queueing-models).4) vs amortized SBI ([§4.6](#46-f6--simulation-based-inference)) — SBI is strongest but gated on the twin.
2. **Edge-evidence primary source**: metric-level conditional tests (D2) vs event-level Hawkes excitation ([§4.2](#42-f2--topological-hawkes-processes-on-anomaly-events)) — F2 needs no fault-regime extrapolation and is incremental; D2 covers non-event-producing couplings; likely both, weighted.
3. **D4 ambition**: learn registry strengths only (conservative, interpretable) vs a direct candidate re-scoring function (aggressive) — the twin ([§3.3](#33-c--digital-twin--in-silico-fault-injection)) removes the corpus blocker for the aggressive variant.
4. **Corpus growth source**: digital twin vs more test_app production captures vs fault-injection on the Scope-1 sample application ([requirements.md §5](../../requirements.md#5-functional-scopes)) — twin proposed as primary, real captures as calibration/test.
5. **Family A scope**: which frameworks/languages the static contract extractor must cover first.
6. **Incident-memory scope** ([§4.4](#44-f4--incident-memory-and-retrieval)): per-deployment store only vs shared cross-environment knowledge base (privacy/tenancy implications).
7. **F1 adoption boundary**: embeddings only (Story similarity, low risk) vs also replacing the anomaly engine's baselines (upstream ownership question).
