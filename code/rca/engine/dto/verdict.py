"""Verdict DTO — Graph RCA output attached to a Story.

After Graph RCA runs Personalized PageRank on `Story.incident_subgraph` (the
metric-bearing slice), the per-entity stationary distribution is rolled up by
service perimeter and stored as a `Verdict` on the Story. Downstream consumers
(rendering, alerts, post-mortem reports) read the verdict from the Story rather
than recomputing or reaching for the raw PPR arrays.

The verdict surfaces three named components matching the design contract in
[rca-design.md → RCA output structure per Story](../../../root-cause-analysis/rca-design.md#rca-output-structure-per-story):

* **root_cause** — list of top-3 candidate entities (services / operations /
  steps) most likely to have initiated the incident, ranked by `score` (each
  entity's own value in the PPR `visits_distribution`). Each candidate already
  carries `anomaly_timestamp` and `anomaly_event_id`, so the "first observable
  symptom" is derivable from this list. Fields per candidate follow
  [entity-contracts.md#verdict](../../../contracts/entity-contracts.md#verdict).
* **perimeters** — full per-service ranking (drill-down, sorted by
  `perimeter_score` descending).

Raw per-entity PPR mass lives at `Story.troubleshooting.ppr.visits_distribution`
and is not duplicated on the verdict.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple, TYPE_CHECKING

if TYPE_CHECKING:
    from .anomaly import AnomalyEvent


@dataclass(frozen=True)
class PerimeterRanking:
    """One row of the Graph RCA verdict — a Service and its Operations as a perimeter."""
    service_id: str
    perimeter_score: float                                # Σ visits_distribution over the perimeter
    service_score: float                                  # visits_distribution on the Service node alone
    direct_metric: Optional[str]                          # metric_type of strongest direct anomaly on the Service, None if propagated
    members: List[Tuple[str, float, Optional[str]]]       # [(entity_id, score, direct_metric_type)] sorted by score desc

    @property
    def is_direct(self) -> bool:
        return self.direct_metric is not None


@dataclass(frozen=True)
class RootCauseCandidate:
    """One row of the ranked root-cause list — fields match
    [entity-contracts.md#verdict](../../../contracts/entity-contracts.md#verdict).

    A candidate is anchored to whichever PPR-graph node carries it: a service,
    an operation, or a BT step. Optional fields are filled when applicable
    (`operation_id` when the node is an operation/step, `step_id` only when the
    node is a step). `score` is the entity's own π; `perimeter_score` is π_perim
    for the parent service (same value across all candidates that share a
    service)."""
    service_id: str
    operation_id: Optional[str]         # entity_id of the operation, if candidate sits on an operation/step
    step_id: Optional[str]              # entity_id of the transaction_step, only for BT-scoped step nodes
    metric_id: Optional[str]            # KMR metric_id of the candidate's strongest non-rate direct anomaly
    metric_type: Optional[str]          # metric_type of that anomaly; None when no direct anomaly on the node
    rc_role: Optional[str]              # RcRole of the decisive metric (trigger | resource | symptom); None when no direct anomaly
    score: float                        # π for this entity (PPR mass on the node)
    perimeter_score: float              # π_perim for this entity's parent service
    anomaly_timestamp: Optional[int]    # UNIX timestamp of the anchor anomaly; None when no direct anomaly
    anomaly_event_id: Optional[str]     # AnomalyEvent.id of the anchor anomaly; None when no direct anomaly


_TOP_K_CANDIDATES = 3


def build_perimeter_rankings(
    anomalies: Sequence["AnomalyEvent"],
    nodes: Sequence[str],
    visits_distribution: Sequence[float],
    topology=None,
) -> List[PerimeterRanking]:
    """Group entity-level PPR mass by parent Service and produce one
    `PerimeterRanking` per perimeter, sorted by `perimeter_score` desc.

    Lives outside `Verdict` because the rankings are a Story-level
    troubleshooting trace (persisted at `Story.troubleshooting.perimeters`),
    not part of the Verdict's contract surface. `Verdict.from_ppr` calls this
    helper to look up each candidate's `perimeter_score`.
    """
    from .kmr import MetricType
    _RATE_FAMILY = {MetricType.RATE.value}

    def direct_metric(entity_id: str) -> Optional[str]:
        matches = [a for a in anomalies if a.entity_id == entity_id]
        if not matches:
            return None
        return max(
            matches,
            key=lambda a: (a.metric_type not in _RATE_FAMILY, a.anomaly_score),
        ).metric_type

    def parent_service(entity_id: str) -> str:
        if topology is not None:
            if topology.service(entity_id) is not None:
                return entity_id
            svc_id = topology.service_of(entity_id)
            if svc_id is not None:
                return svc_id
        return entity_id

    visits_by_node: Dict[str, float] = {entity: float(score)
                                        for entity, score in zip(nodes, visits_distribution, strict=True)}
    perimeter_score_of: Dict[str, float] = {}
    perimeter_members: Dict[str, List[Tuple[str, float, Optional[str]]]] = {}
    for entity, score in visits_by_node.items():
        svc = parent_service(entity)
        perimeter_score_of[svc] = perimeter_score_of.get(svc, 0.0) + score
        perimeter_members.setdefault(svc, []).append((entity, score, direct_metric(entity)))

    rankings: List[PerimeterRanking] = []
    for svc, perimeter_score in sorted(perimeter_score_of.items(), key=lambda kv: -kv[1]):
        members = sorted(perimeter_members[svc], key=lambda t: -t[1])
        service_score = next((s for e, s, _ in members if e == svc), 0.0)
        rankings.append(PerimeterRanking(
            service_id=svc,
            perimeter_score=perimeter_score,
            service_score=service_score,
            direct_metric=direct_metric(svc),
            members=members,
        ))
    return rankings


@dataclass
class Verdict:
    """Graph RCA verdict — the contract-surface output: a list of top-K
    root-cause candidates. Per-service ranking (`perimeters`) and raw PPR mass
    (`visits_distribution`) are troubleshooting traces persisted on
    `Story.troubleshooting`, not duplicated here."""
    root_cause: List[RootCauseCandidate]                  # top-3 entities by score, sorted desc

    @property
    def top_candidate(self) -> Optional[RootCauseCandidate]:
        return self.root_cause[0] if self.root_cause else None

    @classmethod
    def from_ppr(
        cls,
        anomalies: Sequence["AnomalyEvent"],
        nodes: Sequence[str],
        visits_distribution: Sequence[float],
        topology=None,
        perimeter_rankings: Optional[List[PerimeterRanking]] = None,
    ) -> "Verdict":
        """Roll the per-entity PPR mass up to perimeters and build the three
        verdict components (root_cause, critical_failure, impact) from
        `anomalies` + the PPR result.

        `topology` — a `Topology` instance used to resolve service/operation
        ownership without parsing entity_id. When omitted each entity forms its
        own perimeter.

        `perimeter_rankings` — optional pre-computed perimeter rankings from
        `build_perimeter_rankings()`. If omitted, rankings are computed internally.
        
        Note: root_cause_override parameter has been removed. The root_cause list
        is always sorted by score (visits_distribution) descending. Structural
        downstream constraints should be handled separately via perimeter_rankings
        or troubleshooting traces.
        """
        # `rate` is a *trigger*, not a fault (see RATE_TRIGGER_KAPPA): it must
        # never represent an entity's verdict metric while a real error/latency
        # fault exists on the same entity.
        from .kmr import MetricType
        _RATE_FAMILY = {MetricType.RATE.value}

        def parent_service(entity_id: str) -> str:
            if topology is not None:
                if topology.service(entity_id) is not None:
                    return entity_id
                svc_id = topology.service_of(entity_id)
                if svc_id is not None:
                    return svc_id
            return entity_id

        visits_by_node: Dict[str, float] = {entity: float(score)
                                            for entity, score in zip(nodes, visits_distribution, strict=True)}

        # Perimeter roll-up is needed only to look up each candidate's
        # `perimeter_score`. Reuse the caller's rankings when supplied so the
        # orchestrator can persist the same list under Story.troubleshooting.
        if perimeter_rankings is None:
            perimeter_rankings = build_perimeter_rankings(anomalies, nodes, visits_distribution, topology)
        perimeter_score_of: Dict[str, float] = {p.service_id: p.perimeter_score
                                                for p in perimeter_rankings}

        # ---- top-K root-cause candidates ----
        # Each candidate is an entity (service/operation/step) ranked by its own
        # π. The structural-downstream override, if supplied, pins the highest-π
        # entity from the override service's perimeter to position #1.
        def _best_anomaly(node_id: str):
            matches = [a for a in anomalies
                       if (a.step_id or a.entity_id) == node_id]
            if not matches:
                return None
            return max(
                matches,
                key=lambda a: (a.metric_type not in _RATE_FAMILY, a.anomaly_score),
            )

        def _classify(node_id: str):
            """(service_id, operation_id, step_id) for `node_id`, never parsing the id."""
            if topology is not None:
                if topology.service(node_id) is not None:
                    return (node_id, None, None)
                if topology.operation(node_id) is not None:
                    svc = topology.service_of(node_id)
                    return (svc or node_id, node_id, None)
                for bt in topology.business_transactions.values():
                    step = bt.steps.get(node_id)
                    if step is not None:
                        if step.targets_service:
                            # service-targeting step (e.g. DB call): perimeter is the Service itself
                            return (step.service_id, None, node_id)
                        svc = topology.service_of(step.operation_id)
                        return (svc or step.operation_id, step.operation_id, node_id)
            # No topology — fall back to anomaly-derived ownership.
            a = _best_anomaly(node_id)
            if a is None:
                return (node_id, None, None)
            return (a.entity_id, a.entity_id if a.entity_id != node_id else None,
                    a.step_id)

        def _build_candidate(node_id: str) -> RootCauseCandidate:
            svc_id, op_id, step_id = _classify(node_id)
            a = _best_anomaly(node_id)
            rc_role: Optional[str] = None
            if a is not None:
                from .kmr import rc_role_of
                rc_role = rc_role_of(a.metric_type).value
            return RootCauseCandidate(
                service_id=svc_id,
                operation_id=op_id,
                step_id=step_id,
                metric_id=a.metric_id if a else None,
                metric_type=a.metric_type if a else None,
                rc_role=rc_role,
                score=visits_by_node[node_id],
                perimeter_score=perimeter_score_of.get(svc_id, 0.0),
                anomaly_timestamp=a.timestamp if a else None,
                anomaly_event_id=a.id if a else None,
            )

        # Candidates are always sorted by score (visits_distribution) descending.
        ordered_nodes = sorted(visits_by_node.keys(), key=lambda n: -visits_by_node[n])
        candidates = [_build_candidate(n) for n in ordered_nodes[:_TOP_K_CANDIDATES]]

        return cls(root_cause=candidates)


# ---- YAML round-trip helpers (used by dto.story.save_stories / load_stories) ----

def _round(x: float, sig: int = 6) -> float:
    return float(f"{x:.{sig}g}") if x else 0.0


def verdict_to_payload(v: Optional[Verdict]) -> Optional[dict]:
    if v is None:
        return None
    return {
        "root_cause": [
            {
                "service_id":        c.service_id,
                "operation_id":      c.operation_id,
                "step_id":           c.step_id,
                "metric_id":         c.metric_id,
                "metric_type":       c.metric_type,
                "rc_role":           c.rc_role,
                "score":             _round(c.score),
                "perimeter_score":   _round(c.perimeter_score),
                "anomaly_timestamp": c.anomaly_timestamp,
                "anomaly_event_id":  c.anomaly_event_id,
            }
            for c in v.root_cause
        ],
    }


def verdict_from_payload(d: Optional[dict]) -> Optional[Verdict]:
    if d is None:
        return None
    rc = d["root_cause"]
    return Verdict(
        root_cause=[
            RootCauseCandidate(
                service_id=c["service_id"],
                operation_id=c.get("operation_id"),
                step_id=c.get("step_id"),
                metric_id=c.get("metric_id"),
                metric_type=c.get("metric_type"),
                rc_role=c.get("rc_role"),
                score=float(c["score"]),
                perimeter_score=float(c["perimeter_score"]),
                anomaly_timestamp=(int(c["anomaly_timestamp"])
                                   if c.get("anomaly_timestamp") is not None else None),
                anomaly_event_id=c.get("anomaly_event_id"),
            )
            for c in rc
        ],
    )


# ---- PerimeterRanking round-trip (used from dto.story for troubleshooting) ----

def perimeter_to_payload(p: PerimeterRanking) -> dict:
    return {
        "service_id":      p.service_id,
        "perimeter_score": _round(p.perimeter_score),
        "service_score":   _round(p.service_score),
        "direct_metric":   p.direct_metric,
        "members": [
            {"entity_id": entity, "score": _round(score), "direct_metric": direct_metric}
            for entity, score, direct_metric in p.members
        ],
    }


def perimeter_from_payload(d: dict) -> PerimeterRanking:
    return PerimeterRanking(
        service_id=d["service_id"],
        perimeter_score=float(d["perimeter_score"]),
        service_score=float(d["service_score"]),
        direct_metric=d.get("direct_metric"),
        members=[
            (m["entity_id"], float(m["score"]), m.get("direct_metric"))
            for m in d["members"]
        ],
    )
