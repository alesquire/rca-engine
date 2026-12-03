# Project Digest — Realtime RCA System

Single entry point tying together goal, architecture, data model, algorithm stack, and current state. Deeper docs are linked, not restated. See [table-of-contents.md](table-of-contents.md) for the folder-level index. Open the [RCA Engine presentation](article/index.html) for the architecture and worked case study.

## 1. Goal and central constraint

1. Build a realtime Root Cause Analysis (RCA) system that reduces MTTR by automatically locating and explaining incidents, inspired by Datadog Watchdog and Dynatrace Davis AI [README.md](README.md).
2. Approach: build a Digital Twin of the observed system (topology + relationships), continuously track RED/USE signals, learn normal vs. failed behavior patterns, detect anomalies, then run RCA using topology + temporal + statistical evidence [README.md](README.md).
3. Central design constraint: **rare-incident data scarcity** — most entity-pair failure correlations have no historical precedent; algorithms must lean on topology and short observation windows, not learned failure statistics.
   1. Reason: this single constraint drives Tier-1 algorithm selection (unsupervised, topology-first) [analysis/candidates.md](docs/analysis/candidates.md), the "algorithms first, LLM as exception" boundary [analysis/llm-role.md](docs/analysis/llm-role.md), and the entire step-1.30 strategic redesign [architecture/architecture-redesign-strategic.md §2](docs/architecture/architecture-redesign-strategic.md#2-applicability-constraint-rare-incidents). It is stated explicitly only in the strategic redesign doc and in [requirements.md §Key Architectural Constraints](requirements.md#key-architectural-constraints), but implicitly shapes nearly every other document.
4. Other binding constraints [requirements.md §Key Architectural Constraints](requirements.md#key-architectural-constraints): cold-start useful output within 30 min; pluggable algorithm interface (topology + anomaly scores + timeseries in, verdict out); reproducible (not identical) fault-scenario telemetry; topology/metric interfaces future-proof against swapping the generator for real Kafka/VictoriaMetrics streams.

## 2. Core vocabulary

| Term | Definition | Source |
|---|---|---|
| Entity | Any modeled element — microservice, database, host | [glossary.md](glossary.md) |
| Service / Resource | Entity subtypes: logical software vs. physical/hostable item | [glossary.md](glossary.md) |
| Business Transaction (BT) | Statistical pattern of entities typically called to fulfill a business request | [glossary.md](glossary.md) |
| Business Transaction Instance (BTI) | One concrete execution of a BT | [glossary.md](glossary.md) |
| Incident | Multiple anomalies within ~10–60 min | [glossary.md](glossary.md) |
| Story | Online-clustered group of correlated anomaly/change events forming one incident candidate | [architecture/story-builder.md §1](docs/architecture/story-builder.md#1-story-data-format) |

Observation: **Story** is a first-class, heavily-used concept but is not yet in [glossary.md](glossary.md) — candidate addition, not applied here.

## 3. Target architecture

```plantuml
@startuml
skinparam componentStyle rectangle
package "Catalog" as CAT
package "Telemetry" as TEL
package "RCA" as RCA
package "Incident Management" as INC

TEL --> CAT : discovers topology
TEL --> RCA : metrics, traces, logs, events
CAT --> RCA : topology graph
RCA --> INC : stories, verdicts
@enduml
```
Caption: telemetry-driven flow across four modules.

4 modules: Catalog, Telemetry, RCA, Incident Management [architecture/architecture.md](docs/architecture/architecture.md). Full component diagram and tool-to-OSS mapping live there — this is the compressed entry point.

## 4. Generic pipeline → target modules

[analysis/generic-rca-architecture.md](docs/analysis/generic-rca-architecture.md) synthesizes a 10-block reference pipeline from 7 candidate vendors. This maps each block onto §3's modules — the link is otherwise only implicit in prose cross-references.

| Generic block | Owning module |
|---|---|
| Telemetry Collection, Storage | Telemetry |
| Topology Discovery, Storage | Catalog |
| Baseline Learning, Anomaly Detection | Telemetry |
| Story Construction, RCA, Scoring | RCA |
| Output | Incident Management |

## 5. Data model — 6 layers

Layers: Definition, RUM, Service, Business Transaction, Process, Infrastructure [observability-catalog/data-model/data-model.md](docs/observability-catalog/data-model/data-model.md). Entity identity/wire format is a separate, complementary layer [contracts/entity-contracts.md](docs/contracts/entity-contracts.md).

1. Vocabulary drift open item: `data-model.md` states `Operation` replaces the former `ServiceDependency` entity, but `data-model-specific-scenarios.md` and `model-qa.md` still show the old `ServerAPI`/`ServiceDependency` vocabulary in diagrams — not yet updated.

## 6. Algorithm stack

Three-layer pipeline: Story construction → Graph RCA (Personalized PageRank) → Causal RCA (SCM + Shapley, RCAEval-provided) [root-cause-analysis/rca-design.md](docs/root-cause-analysis/rca-design.md).

| Layer | Purpose | Canonical doc | Status |
|---|---|---|---|
| Story construction | Cluster correlated anomaly/change events into one incident candidate | [architecture/story-builder.md §3](docs/architecture/story-builder.md#3-story-preparation-algorithm) | Current (`sim_bt`-based) |
| Graph RCA | Rank candidate root causes by topology proximity | [root-cause-analysis/rca-design.md](docs/root-cause-analysis/rca-design.md) | Shipped |
| Causal RCA | Refine ranking using causal-discovery extensions D1–D13 | [root-cause-analysis/algorithm-extensions.md](docs/root-cause-analysis/algorithm-extensions.md) | Live, 11/15 regression datasets passing |

1. `root-cause-analysis/algorithm-short.md` is the original informal write-up, still the doc most cross-references point to as "the base algorithm," but is functionally superseded by `algorithm-extensions.md §2` — never marked obsolete.

## 7. Anomaly detection

4 shortlisted algorithms — SARIMA, Holt-Winters, Prophet, STL+ESD — selected by a seasonality decision tree; TBATS disqualified [analysis/anomaly-detection/anomaly-detection.md](docs/analysis/anomaly-detection/anomaly-detection.md). Per-algorithm math tutorials exist as linked appendices, not restated here.

## 8. Business Transactions

BT/BTI defined once [analysis/business-transactions.md](docs/analysis/business-transactions.md); BT has its own RED metrics; an anomaly in BT RED metrics triggers RCA scoped to that BT [requirements.md §4](requirements.md#4-work-with-business-transactions). Every other document (architecture, story-builder, RCA design) correctly treats BT as upstream and cites this source — no duplication here, the good pattern.

## 9. Current state

| Phase | Status | Note |
|---|---|---|
| Phase 1. Design | In Progress | Steps 1.1–1.25 Done (candidate research → architecture → algorithms → BT → regression harness, sequential) |
| — Step 1.30 Architecture refresh | In Progress | Two-level redesign: local critical fixes C1–C4 [architecture/architecture-redesign-local.md](docs/architecture/architecture-redesign-local.md), strategic rethink D1–D4 [architecture/architecture-redesign-strategic.md](docs/architecture/architecture-redesign-strategic.md) |
| Phase 2. PoC | Suspended | 2.1–2.2 Done (sample app, load/fault generator); 2.3–2.4 Suspended |
| Phase 3. Production readiness | Not started | |
| Phase 4. Agentic RCA | Not started | |

1. Steps 1.23, 1.26, 1.27 are Suspended but their intent was answered by later work anyway: 1.23 by [root-cause-analysis/metrics-list.md](docs/root-cause-analysis/metrics-list.md), 1.26 by D1–D5 in `algorithm-extensions.md`.
2. Steps 1.28, 1.29 are Skipped — [plan/plan.md](plan/plan.md) records them as "not implemented, weren't designed well," which is what triggered step 1.30.

## 10. Duplication and architectural drift found in this review

Real duplication in this project is decision drift (a newer doc supersedes an older one but the older one is never archived or updated), not padding.

1. **Story algorithm, 3 versions**: `architecture/story-algorithm-appendix.md` uses an earlier `sim_tags`-based similarity function with no BT concept — a stale draft of what `story-builder.md §3` now implements as `sim_bt`. Never marked obsolete.
2. **Causal extensions, direct duplicate**: `root-cause-analysis/causal-algorithm-extensions.md` is explicitly superseded by `algorithm-extensions.md` (stated in the latter's own header) but still sits unarchived in the same folder, with a stale τ=0.6 vs. the tuned τ=0.85.
3. **Cross-metric correlation, superseded but load-bearing**: `root-cause-analysis/cross-metric-correlation-problem.md` is marked superseded, yet `metrics-list.md`, `rca-case-study-basic.md`, and `rca-design.md` still deep-link into its section anchors for narrative content `algorithm-extensions.md` intentionally omits.
4. **Catalog vocabulary drift**: see §5.1.
5. **Two pending architecture decisions parked in `analysis/`, not merged**: endpoint-splitting (`ServerAPI` → `ServiceEndpoint`/`ServicePeer`/`InferredService`) in [analysis/advanced-metrics-discovery.md](docs/analysis/advanced-metrics-discovery.md); edge-type-aware correlation improvements in [analysis/rcaeval/non-uniform-edge-handling.md](docs/analysis/rcaeval/non-uniform-edge-handling.md). Both are decisions, not surveys, but live in the analysis folder rather than in `architecture/` or `observability-catalog/`.
6. **Near-total content duplicate**: `analysis/rcaeval/algorithms.md` restates `analysis/rcaeval/rcaeval.md` in a different language/format (Russian, diagram-first).
7. **README pointing into obsolete/**: `root-cause-analysis/README.md` links 2 files that physically live under `obsolete/`.

Reason for reporting rather than fixing: user requested duplication mapping only, not remediation — remediation is a separate follow-up decision.

## 11. Where to go deeper

| Topic | Canonical doc |
|---|---|
| Full requirements | [requirements.md](requirements.md) |
| Candidate/vendor survey | [analysis/candidates.md](docs/analysis/candidates.md) |
| Algorithm math reference | [analysis/algorithms-survey-details.md](docs/analysis/algorithms-survey-details.md) |
| Target architecture, full diagram | [architecture/architecture.md](docs/architecture/architecture.md) |
| RCA module internals | [architecture/rca-module-architecture.md](docs/architecture/rca-module-architecture.md) |
| Story Builder full spec | [architecture/story-builder.md](docs/architecture/story-builder.md) |
| RCA algorithm design | [root-cause-analysis/rca-design.md](docs/root-cause-analysis/rca-design.md) |
| Live extension status | [root-cause-analysis/algorithm-extensions.md](docs/root-cause-analysis/algorithm-extensions.md) |
| Data model | [observability-catalog/data-model/data-model.md](docs/observability-catalog/data-model/data-model.md) |
| Entity wire contracts | [contracts/entity-contracts.md](docs/contracts/entity-contracts.md) |
| Plan and step history | [plan/plan.md](plan/plan.md) |
