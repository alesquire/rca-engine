# How RCAEval handles non-uniform edges (Service↔Operation vs Operation↔Operation)

## Context

The Service+Operation model introduced in [step 1.18](../../../plan/step.1.18.service-and-operation-models-in-rca.md) substep 4 distinguishes two edge kinds in the topology graph:

- **Containment** `Operation → parent Service` — within one perimeter (same OS, same process). USE on Service drives RED on its Operations directly.
- **Call** `caller.client.X → callee.server.X` — cross-service network call. RED on caller depends on RED on callee through network + remote processing.

A naive RCA (uniform edge handling) treats both edge kinds identically — same correlation formula, same propagation weight in PPR/random walk. This produces nonsensical edges in the discovered graph (e.g. `cartservice.cpu → checkoutservice.latency-90`) and dilutes the rank of the actual root-cause Service across its Operations.

This note surveys how the algorithms shipped in RCAEval treat (or fail to treat) edge non-uniformity, and identifies what's missing for our model.

## Findings per algorithm family

### PC family with BackgroundKnowledge
Source: [`RCAEval/graph_construction/pc.py:6-9`](../../../dependencies/rcaeval/RCAEval/graph_construction/pc.py#L6-L9)

```python
background_knowledge = BackgroundKnowledge()
background_knowledge.add_forbidden_by_pattern(".*mem$", ".*lat50$")
background_knowledge.add_forbidden_by_pattern(".*cpu$", ".*lat50$")
background_knowledge.add_forbidden_by_pattern(".*", "frontend.*")
```

**RCAEval does encode the user's intuition explicitly** via `causallearn`'s `BackgroundKnowledge`:

- Forbid edges `*_mem → *_lat50` and `*_cpu → *_lat50` — a USE metric on any service is forbidden from causing a `lat50` RED on any service. This is the same as "CPU on A will not influence latency on B".
- Forbid edges `* → frontend.*` — frontend is the entry point; nothing causes its metrics.

Caveats:
1. **Too coarse on the cross-service axis** — the regex `.*cpu$ → .*lat50$` forbids ALL cpu↔lat50 edges, including the legitimate same-service pair (`cartservice.cpu → cartservice.server.GetCart.lat50`). The user's intent ("only forbid CROSS-service") is stronger than what regex alone can express.
2. **Naming-convention dependent** — patterns assume `<svc>_<metric>` columns. Our convention is `<svc>.<kind>.<op>.<metric>` so the regex would need rewriting.
3. **Off by default** — `pc_default(data, with_bg=False)` is the default call site; only callers that pass `with_bg=True` get the constraint. None of the headline e2e methods (`pc_pagerank`, `circa`, `granger_pagerank`, `cloudranger`) currently set it.

### PCMCI / MicroCause — temporal lag as a proxy
Source: [`RCAEval/e2e/microcause.py`](../../../dependencies/rcaeval/RCAEval/e2e/microcause.py) (uses `tigramite.PCMCI`).

PCMCI (Peter & Clark + Momentary Conditional Independence) tests `Xⱼ(t-τ) ⊥ Xᵢ(t) | conditioning set` for lags τ ∈ [0, tau_max]. With `tau_max=10` (default), the algorithm naturally distinguishes:
- **Same-service couplings** — small lag (CPU saturation → latency on same node = sub-second).
- **Cross-service couplings** — larger lag (network round-trip + remote processing).

This is an **implicit** treatment of edge non-uniformity — the algorithm doesn't know about Services or Operations, but the temporal signature differs and PCMCI captures it.

Limitations:
1. Doesn't enforce hard constraints — a noisy correlation across services can still produce a spurious edge.
2. No semantic edge weighting — once an edge is in the discovered graph, the random walk treats it uniformly.
3. Currently blocked in our environment (tigramite API drift; see [rcaeval.md §3.7](rcaeval.md#37-microcause)).

### TraceRCA / MicroRank — operation-level call graph from traces
Sources: [`tracerca.py`](../../../dependencies/rcaeval/RCAEval/e2e/tracerca.py), [`microrank.py`](../../../dependencies/rcaeval/RCAEval/e2e/microrank.py).

These methods derive an Operation-level **call graph** directly from the raw `traces.csv` (parent-span chains), then rank Operations by:
- TraceRCA: anomaly density (count of spans deviating > σ from baseline mean).
- MicroRank: PageRank on `operation_operation` and `operation_trace` matrices.

Key trait: operations are entities of the form `<service>_<operation>`. The graph edges are pure **call** edges — there's no Service node and no containment, so the Service↔Operation distinction simply doesn't arise in their model. They effectively answer "which Operation is the root cause" without aggregating to Service.

Match to our model: partial. Their Operation-level graph is structurally similar to our **call edges**, but they have no notion of a Service perimeter or of USE metrics on Services.

### CloudRanger — second-order random walk on PC graph
Source: [`RCAEval/e2e/cloudranger.py:154-191`](../../../dependencies/rcaeval/RCAEval/e2e/cloudranger.py#L154-L191).

Pipeline: PC discovers DAG (no BackgroundKnowledge by default) → Pearson correlation of all node pairs → second-order random walk (uses (previous, current) state, not just current) seeded at the SLI node (`sli` argument, e.g. frontend).

Treats all edges uniformly. **Frontend is the only special node** — it's the random-walk starting point. No Service↔Operation distinction.

### TORAI — service-level clustering, then per-cluster sub-ranking
Source: [`RCAEval/e2e/torai.py:67-330`](../../../dependencies/rcaeval/RCAEval/e2e/torai.py#L67-L330).

The closest algorithm to our needs.

Two-stage structure (line numbers from `torai.py`):
1. **Cluster Services** (line 267-270): `services_of_this_cluster = [service_list[i] for i in service_indices_of_this_cluster[0]]` groups Services with similar anomaly signatures.
2. **Per-cluster sub-ranking** (line 295-329): for each cluster, restricts metrics/logs/traces to `columns.str.startswith(tuple(services_of_this_cluster))` and runs a sub-ranker (BARO + RCD ensemble) on that filtered slice. The Services within a cluster are then ordered by their sub-rank scores.

This is **exactly the "perimeter" idea** the user is asking about — one Service is treated as one logical unit, and a top-level rank is by cluster-of-Services rather than by individual metrics. TORAI does NOT yet have an explicit Operation tier (it operates on `<svc>_<metric>` columns), but the two-stage hierarchical ranking maps cleanly onto our Service↔Operation containment.

### Other algorithms

| Method | Edge non-uniformity treatment |
|---|---|
| `pc_pagerank`, `fci_pagerank`, `ges_pagerank`, `lingam_pagerank`, `granger_pagerank` | Uniform edges; no BG knowledge in default path |
| `causalrca` | NN learns adjacency end-to-end from data; no semantic awareness |
| `baro` / `mmbaro` / `nsigma` | No graph at all — independent per-metric z-scoring; the question doesn't arise |
| `circa` | PC + residual hypothesis test; uniform edges |
| `microrank`, `tracerca` | Operation-level call graph from traces; no Service tier |
| `cloudranger` | PC + 2nd-order random walk; uniform edges |
| `torai` | **Two-stage hierarchical: cluster Services first, sub-rank within cluster** |
| `easyrca`, `rcd`, `mmrcd` | Hierarchical PC discovery; no explicit Service↔Operation edge typing |

## What's missing for our model

1. **Edge-type-aware metric pair filtering** — RCAEval encodes "no cross-service `cpu/mem → lat50`" via regex BackgroundKnowledge. The constraint is correct in spirit but too coarse: it forbids the legitimate same-service pair too. None of the e2e methods turn it on by default.

2. **Containment-edge-aware weighting** — no algorithm explicitly boosts the strength of `Operation → parent Service` over `caller_op → callee_op`. The user's "Service+Op = one entity" assumption isn't reflected anywhere in RCAEval's edge weights.

3. **Service-perimeter aggregation in ranking** — only TORAI groups Services together for ranking. None aggregate `Service + its Operations` (one perimeter) into a single ranked unit.

4. **Cross-service vs intra-service correlation** — every algorithm computes `correlation` over the same metric pair set regardless of whether the pair lives on the same service or different services. Our naive port to the new model carries this limitation.

## Recommended improvements for our pipeline

Mapped against the four findings above:

### A. Edge-type-aware metric pair filtering (parallel to RCAEval BackgroundKnowledge, but precise)

Restrict `correlation` differently per edge kind:

| Edge kind | Pair set used in `max |Pearson r|` |
|---|---|
| Containment `Op → parent Service` | USE × RED (e.g. `cartservice.cpu` ↔ `cartservice.server.GetCart.latency-90`) |
| Call `caller.client.X → callee.server.X` | RED × RED (e.g. `frontend.client.GetCart.latency-90` ↔ `cartservice.server.GetCart.latency-90`); **never** USE×anything across services |

This is the precise version of RCAEval's regex constraint — it forbids cross-service `cpu↔latency` edges (the user's intuition) while keeping legitimate same-service cpu↔latency couplings.

Cost: ~5 lines in `correlation` to take an `edge_kind` argument and filter the metric-pair candidates.

### B. Containment-edge weight boost

Multiply containment edge weights by `λ_perim ≈ 3.0`. This compresses the gap between a Service and its anomalous Operations in the PPR steady state — the perimeter accumulates mass on the Service, which is the natural "one-entity" representation.

Cost: 1 line in §B.1 edge-weight loop.

### C. Perimeter-aggregated ranking (TORAI-style two-stage)

After PPR computes node-level scores, present results at two levels:
1. **Top suspect perimeters** — Services sorted by `π_perim = π(Service) + Σ π(Op) for Op in Service`.
2. **Drill-down within each perimeter** — show the Service's most-anomalous metric and the contributing Operations.

This is a copy of TORAI's `service_ranks_rcd` structure mapped to our hierarchy. Cosmetic in code (rewrites the verdict cell) but materially clearer for an operator.

### D. Temporal-lag treatment (longer-term)

Adopt PCMCI / Granger-style lagged correlations for **call edges only**. Same-service couplings are sub-second; cross-service couplings have measurable lag (network round-trip). Currently we use `pandas.Series.corr()` which is lag-zero Pearson — fine for containment, lossy for calls.

Cost: replace `correlation` for call edges with a small lag sweep (e.g. τ ∈ {0, 1s, 2s, 5s}, take max). Higher cost but matches PCMCI's implicit treatment.

## Recommendation

**A + B + C** as a coherent first pass:
- A makes the discovered graph respect the same physical constraint RCAEval encodes (no cross-service `cpu→latency`), but precisely.
- B reflects the "Service+Op = one entity" assumption in PPR mass flow.
- C presents the result hierarchically — matches operator mental model and lifts the "Service ranks high through propagation" concern (now reads as "perimeter X is the top suspect; the symptom is Op Y within it").

D is a later upgrade if cross-service edges remain noisy after A.

## References

- RCAEval BackgroundKnowledge — [`pc.py:6-9`](../../../dependencies/rcaeval/RCAEval/graph_construction/pc.py#L6-L9)
- TORAI two-stage hierarchical ranking — [`torai.py:265-329`](../../../dependencies/rcaeval/RCAEval/e2e/torai.py#L265)
- TraceRCA operation-level granularity — [`tracerca.py:31-50`](../../../dependencies/rcaeval/RCAEval/e2e/tracerca.py#L31)
- MicroRank operation-operation graph — [`microrank.py:44-90`](../../../dependencies/rcaeval/RCAEval/e2e/microrank.py#L44)
- PCMCI temporal-lag causality — [`microcause.py:2178-2280`](../../../dependencies/rcaeval/RCAEval/e2e/microcause.py#L2178)
- Step 1.18 substep 4 description — [step.1.18.service-and-operation-models-in-rca.md](../../../plan/step.1.18.service-and-operation-models-in-rca.md)
