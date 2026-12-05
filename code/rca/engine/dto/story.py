"""Story DTO and YAML persistence helpers.

A Story is the incident container produced by Story Builder: a list of related
AnomalyEvents (clustered by similarity), the incident time window, the seed
event id, and the induced subgraph over the anomalous entities + their 1-hop
neighbours from the global topology. After Graph RCA finishes, a `Verdict`
(see [verdict.py](verdict.py)) is attached so the Story carries both the
incident scope and the ranked suspect perimeters in a single object.
"""
from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, List, Optional, Set
from enum import Enum

import networkx as nx
import yaml

from .anomaly import AnomalyEvent
from .verdict import (
    PerimeterRanking,
    Verdict,
    perimeter_from_payload,
    perimeter_to_payload,
    verdict_from_payload,
    verdict_to_payload,
)


@dataclass
class AddAnomalyTrace:
    """One row of the StoryBuilder troubleshooting log — how a single event was routed.

    Populated inside `StoryBuilder.add_anomaly` for every event it processes. The
    `closest_event_id` is the existing anomaly that scored the highest blended
    similarity with the incoming event; `decision` records whether the event
    attached to an existing Story or seeded a new one.
    """
    event_id: str                       # processed AnomalyEvent.id
    closest_event_id: Optional[str]     # AnomalyEvent.id of the closest existing event (None for a seed)
    bt_id: Optional[str]                # bt_id of the Story the event landed in
    sim_total: float                    # aggregated weighted similarity
    sim_time: float                     # similarity components for the closest pair
    sim_topo: float
    sim_bt: float
    sim_metric: float
    decision: str                       # "attach" | "seed"


@dataclass
class MetricPairCandidate:
    """One candidate metric pair evaluated for a PPR edge's `correlation`.

    For every compatible (src_metric_id, dst_metric_id) pair the algorithm
    looks at, one of these is recorded. The pair that produced the link's
    max |r| has `chosen = True`.
    """
    src_metric_id: str                  # full KMR metric_id on src
    dst_metric_id: str                  # full KMR metric_id on dst
    correlation: Optional[float]        # absolute Pearson r; None if skipped
    chosen: bool                        # this pair produced the link's `correlation`
    outcome: str                        # see Outcome legend below
    src_flat: bool                      # std == 0 on src side inside the correlation window
    dst_flat: bool                      # std == 0 on dst side
    src_anomalous: bool                 # this metric_type fired an anomaly on src
    dst_anomalous: bool                 # same on dst
    lag: int = 0                        # containment only: samples USE leads RED

    # Outcome legend:
    #   "computed"              - both varying, Pearson r returned a finite value
    #   "stuck_flat_fallback"   - both flat AND both anomalous => forced |r| = 1.0
    #   "skipped_one_flat"      - one side flat, other varying => no alignment
    #   "skipped_both_baseline" - both flat but at least one not anomalous
    #   "skipped_nan"           - Pearson returned NaN (rare; degenerate input)


@dataclass
class DstAnomalyCandidate:
    """One anomaly contributing to `dst_anomaly_score` for an edge.

    The max across these (after `rate_trigger_kappa` down-scaling for rate)
    becomes the edge's `dst_anomaly_score`. When `dst` has no anomalies the
    list is empty and the algorithm uses `anomaly_score_floor` instead.
    """
    metric_id: str
    anomaly_score: float                # contribution value (already scaled by rate_trigger_kappa for rate)
    chosen: bool                        # this candidate produced the max -> drives `dst_anomaly_score`


@dataclass
class EdgeWeightValue:
    """Composition of an edge's final weight: value = correlation * dst_anomaly_score * lambda_factor."""
    value: float
    correlation: float
    dst_anomaly_score: float
    lambda_factor: float


@dataclass
class EdgeWeightTrace:
    """How one PPR-graph edge was scored. Populated for every edge."""
    src_entity_id: str
    dst_entity_id: str
    kind: str                                                               # "call" | "containment"
    metric_pair_candidates: List[MetricPairCandidate] = field(default_factory=list)
    dst_anomaly_candidates: List[DstAnomalyCandidate] = field(default_factory=list)
    weight: Optional[EdgeWeightValue] = None


@dataclass
class WeightedAnomalyScore:
    """One element of the PPR restart vector `r` (= `weighted_anomaly_scores`).

    Two values per entity:
    * ``absolute_value`` — the entity's raw anomaly_score (max across its
      anomalies in the Story, after `rate_trigger_kappa` down-scaling, floored
      at `anomaly_score_floor`). Same units as anomaly_score itself.
    * ``weighted_value`` — `absolute_value / Σ absolute_value` across entities,
      so the whole vector sums to 1. **This is `r_i`** — what the PPR update
      and the teleport sampler actually use.
    """
    entity_id: str
    weighted_value: float
    absolute_value: float


@dataclass
class TransitionMatrixEntry:
    """One non-zero entry of the transition matrix `P` (row-stochastic).
    weight = w(from -> to) / sum of outgoing weights from `from`."""
    from_entity_id: str
    to_entity_id: str
    weight: float


@dataclass
class EntityVisits:
    """One entry of `visits_distribution` `π` after the PPR walk converges."""
    entity_id: str
    value: float


@dataclass
class PPRTrace:
    """Full runtime state of the Personalized PageRank step.
    Names match the rca-case-study-basic.md narrative: `r` (weighted_anomaly_scores),
    `P` (transition_matrix), `pi` (visits_distribution), `rho` (restart_probability).
    """
    restart_probability: float                                                          # rho
    weighted_anomaly_scores: List[WeightedAnomalyScore] = field(default_factory=list)   # r (normalised, sums to 1)
    transition_matrix: List[TransitionMatrixEntry]      = field(default_factory=list)   # P (non-zero entries)
    visits_distribution: List[EntityVisits]             = field(default_factory=list)   # pi (final)
    iterations: int = 0                     # number of update iterations actually executed
    converged: bool = False                 # True if ||Δπ||₁ < convergence_threshold within max_iterations
    final_delta: float = 0.0                # ||Δπ||₁ of the last iteration (the value that broke / hit the cap)


@dataclass
class CorrelationWindowTrace:
    """The time slice that fed `correlation` for this Story.

    The window is bounded by `start = min(a.timestamp for a in Story.anomalies)`
    and `end = config.sample_interval.end_time`. `samples` is the number of
    metric rows that fell into the window; when `samples < n_min` the
    orchestrator neutralises the correlation factor (returns `1.0`), and
    `sufficient` records that decision so downstream consumers can flag the
    Story as correlation-degraded."""
    start: int                          # unix-seconds
    end: int                            # unix-seconds
    duration_seconds: int
    samples: int                        # rows of the metric DataFrame inside the window
    n_min: int                          # the RCAConstants threshold
    sufficient: bool                    # samples >= n_min


@dataclass
class UncorrelatedEdge:
    """One PPR-graph edge whose `correlation` could not be computed.

    Recorded alongside `edge_weights` as a convenience view: every entry here
    has a counterpart in `edge_weights` whose `weight.correlation` is 0 (or
    whose `weight` is null) — this list just spells out *why* each such edge
    was un-correlatable, so debugging doesn't require trawling the full
    per-pair candidate trace."""
    src_entity_id: str
    dst_entity_id: str
    kind: str                           # "call" | "containment"
    reason: str                         # short code; see legend below
    explanation: str                    # human-readable detail

    # Reason legend:
    #   "window_too_short"   - correlation window has fewer than n_min samples
    #                          (story-wide condition; every edge inherits it)
    #   "no_candidate_pairs" - no (src_metric, dst_metric) pair survived the
    #                          edge-kind compatibility filter (e.g. dst has no
    #                          USE metric on a containment edge)
    #   "all_pairs_skipped"  - candidates existed but every one was skipped
    #                          ("skipped_one_flat", "skipped_both_baseline",
    #                           "skipped_nan"); none reached `computed` /
    #                           `stuck_flat_fallback`


@dataclass
class StoryTroubleshooting:
    """Per-Story trace of:
    * `correlation_window` — the time slice that fed correlation;
    * `add_anomaly`        — StoryBuilder clustering routing;
    * `edge_weights`       — per-edge weight composition;
    * `uncorrelated_edges` — edges whose correlation could not be computed;
    * `ppr`                — Personalized PageRank runtime state;
    * `perimeters`         — per-service roll-up of `visits_distribution`."""
    correlation_window: Optional[CorrelationWindowTrace] = None
    add_anomaly: List[AddAnomalyTrace] = field(default_factory=list)
    edge_weights: List[EdgeWeightTrace] = field(default_factory=list)
    uncorrelated_edges: List[UncorrelatedEdge] = field(default_factory=list)
    ppr: Optional[PPRTrace] = None
    perimeters: List[PerimeterRanking] = field(default_factory=list)



@dataclass
class Story:
    id: str
    seed_id: str                 # AnomalyEvent.id of the first event that created the Story
    anomalies: List[AnomalyEvent]
    t_start: int
    t_end: int
    incident_subgraph: nx.DiGraph = field(default_factory=nx.DiGraph)
    bt_id: Optional[str] = None  # set when all BT-scoped anomalies in Story share a single bt_id
    verdict: Optional[Verdict] = None  # set by Graph RCA after PPR converges
    troubleshooting: StoryTroubleshooting = field(default_factory=StoryTroubleshooting)

    @property
    def anomalous_entities(self) -> Set[str]:
        return {a.entity_id for a in self.anomalies}

    def _refresh_bt_id(self) -> None:
        bts = {a.bt_id for a in self.anomalies if a.bt_id}
        self.bt_id = next(iter(bts)) if len(bts) == 1 else None

    def add_anomaly(self, ev: AnomalyEvent) -> None:
        self.anomalies.append(ev)
        self.t_start = min(self.t_start, ev.timestamp)
        self.t_end = max(self.t_end, ev.timestamp)
        self._refresh_bt_id()

    def attach_verdict(self, v: Verdict) -> None:
        self.verdict = v

    @classmethod
    def seed(cls, ev: AnomalyEvent, idx: int) -> "Story":
        st = cls(
            id=f"story-{idx:03d}",
            seed_id=ev.id,
            anomalies=[ev],
            t_start=ev.timestamp,
            t_end=ev.timestamp,
        )
        st._refresh_bt_id()
        return st


def _enum_to_str(d):
    """Convert Enum values to strings for YAML serialization."""
    if isinstance(d, dict):
        return {k: _enum_to_str(v) for k, v in d.items()}
    elif isinstance(d, list):
        return [_enum_to_str(item) for item in d]
    elif isinstance(d, Enum):
        return d.value
    return d


def _to_payload(st: Story) -> dict:
    return {
        "id":       st.id,
        "seed_id":  st.seed_id,
        "bt_id":    st.bt_id,
        "t_start":  st.t_start,
        "t_end":    st.t_end,
        "anomalies": [_enum_to_str(dataclasses.asdict(e)) for e in st.anomalies],
        "incident_subgraph": {
            "nodes": sorted(st.incident_subgraph.nodes()),
            "edges": sorted([list(e) for e in st.incident_subgraph.edges()]),
        },
        "verdict": verdict_to_payload(st.verdict),
        "troubleshooting": {
            "correlation_window":  (dataclasses.asdict(st.troubleshooting.correlation_window)
                                    if st.troubleshooting.correlation_window is not None else None),
            "add_anomaly":         [dataclasses.asdict(t) for t in st.troubleshooting.add_anomaly],
            "edge_weights":        [dataclasses.asdict(e) for e in st.troubleshooting.edge_weights],
            "uncorrelated_edges":  [dataclasses.asdict(e) for e in st.troubleshooting.uncorrelated_edges],
            "ppr":                 (dataclasses.asdict(st.troubleshooting.ppr)
                                    if st.troubleshooting.ppr is not None else None),
            "perimeters":          [perimeter_to_payload(p) for p in st.troubleshooting.perimeters],
        },
    }


def _from_payload(d: dict) -> Story:
    sg = nx.DiGraph()
    sg.add_nodes_from(d["incident_subgraph"]["nodes"])
    sg.add_edges_from(d["incident_subgraph"]["edges"])
    ts = d.get("troubleshooting") or {}
    def _edge_from(d: dict) -> "EdgeWeightTrace":
        pairs = [MetricPairCandidate(**p) for p in d.get("metric_pair_candidates") or []]
        anoms = [DstAnomalyCandidate(**a) for a in d.get("dst_anomaly_candidates") or []]
        w = EdgeWeightValue(**d["weight"]) if d.get("weight") else None
        return EdgeWeightTrace(
            src_entity_id=d["src_entity_id"], dst_entity_id=d["dst_entity_id"],
            kind=d["kind"],
            metric_pair_candidates=pairs, dst_anomaly_candidates=anoms, weight=w,
        )
    def _ppr_from(d: dict) -> "PPRTrace":
        return PPRTrace(
            restart_probability=d["restart_probability"],
            weighted_anomaly_scores=[WeightedAnomalyScore(**x) for x in d.get("weighted_anomaly_scores") or []],
            transition_matrix=[TransitionMatrixEntry(**x) for x in d.get("transition_matrix") or []],
            visits_distribution=[EntityVisits(**x) for x in d.get("visits_distribution") or []],
            iterations=int(d.get("iterations", 0)),
            converged=bool(d.get("converged", False)),
            final_delta=float(d.get("final_delta", 0.0)),
        )
    cw = ts.get("correlation_window")
    troubleshooting = StoryTroubleshooting(
        correlation_window=(CorrelationWindowTrace(**cw) if cw else None),
        add_anomaly=[AddAnomalyTrace(**t) for t in ts.get("add_anomaly") or []],
        edge_weights=[_edge_from(e) for e in ts.get("edge_weights") or []],
        uncorrelated_edges=[UncorrelatedEdge(**e) for e in ts.get("uncorrelated_edges") or []],
        ppr=_ppr_from(ts["ppr"]) if ts.get("ppr") else None,
        perimeters=[perimeter_from_payload(p) for p in ts.get("perimeters") or []],
    )
    return Story(
        id=d["id"],
        seed_id=d["seed_id"],
        anomalies=[AnomalyEvent(**a) for a in d["anomalies"]],
        t_start=d["t_start"],
        t_end=d["t_end"],
        incident_subgraph=sg,
        bt_id=d.get("bt_id"),
        verdict=verdict_from_payload(d.get("verdict")),
        troubleshooting=troubleshooting,
    )


def _round_floats(obj: Any, sig: int = 3) -> Any:
    """Walk a serialisable payload and round every float to `sig` significant
    digits. Integers, strings, bools and ±inf/NaN pass through untouched.
    Used to shrink long mantissas in persisted YAML (e.g. 0.12854157610374561
    -> 0.129; 8.913612698988049e-07 -> 8.91e-07)."""
    if isinstance(obj, dict):
        return {k: _round_floats(v, sig) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_round_floats(v, sig) for v in obj]
    if isinstance(obj, float):
        if obj == 0.0 or not math.isfinite(obj):
            return obj
        return float(f"{obj:.{sig}g}")
    return obj


def save_stories(stories: List[Story], dir_path: Path) -> None:
    dir_path.mkdir(parents=True, exist_ok=True)
    for f in dir_path.glob("*.yaml"):
        f.unlink()
    for st in stories:
        with open(dir_path / f"{st.id}.yaml", "w") as fh:
            yaml.safe_dump(_round_floats(_to_payload(st)), fh, sort_keys=False)


def load_stories(dir_path: Path) -> List[Story]:
    out: List[Story] = []
    for fp in sorted(dir_path.glob("*.yaml")):
        with open(fp) as fh:
            out.append(_from_payload(yaml.safe_load(fh)))
    return out
