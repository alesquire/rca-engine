"""Unified PPR graph builder for Graph RCA.

`Story.incident_subgraph` mixes tiers depending on the Story's scope:

* **BT-scoped** Story — nodes are `bt:` / `bt:…:step` scaffolding plus the
  operation/service tier. The *metric-bearing* entity is the **Step**: its KMR
  `entity_id` equals the step's `step_id` (carried as a node attribute).
* **Non-BT** Story — nodes are operations/services; the metric-bearing entity is
  the **Operation** (or the Service for USE), whose KMR `entity_id` is the node
  id itself.

Personalized PageRank, the correlation lookup, and the verdict roll-up all key
strictly by KMR `entity_id`. `build_ppr_graph` re-expresses the incident
subgraph on that single "metric-key" space so the downstream pipeline is
identical for both scopes — the Story's own content is the only discriminator,
never a dataset switch.

`entity_id` is opaque (per entity-contracts.md): the metric key is read from
node *attributes* (`kind`, `step_id`, `operation_id`), never parsed out of an id.
"""
from __future__ import annotations

from typing import Optional

import networkx as nx


def _metric_key(node: str, attrs: dict) -> Optional[str]:
    """KMR entity_id for a graph node, or None if the node carries no metric.

    * step node  → its `step_id` attribute (the per-BT metric-bearing entity)
    * bt node    → None (pure aggregation root, no metric)
    * otherwise  → the node id itself (operation / service)
    """
    kind = attrs.get("kind")
    if kind == "bt":
        return None
    if kind == "step":
        return attrs.get("step_id")
    return node


def build_ppr_graph(incident_subgraph: nx.DiGraph, topology) -> nx.DiGraph:
    """Project `incident_subgraph` onto KMR-entity-id space.

    Returns a DiGraph whose node ids are KMR `entity_id`s and whose every edge
    carries a ``rel`` attribute in ``{"call", "containment"}``. Service nodes
    are tagged ``kind="service"``; metric-bearing nodes keep their original
    ``kind`` (``"step"`` for BT scope, absent for plain operation/service).
    """
    topo = topology
    containment_pairs = set(topo.containment_edges())  # (operation_id, service_id)

    # An operation that some step in this subgraph stands for is superseded by
    # that step (the step is the per-BT metric-bearing instance). Scope-agnostic:
    # a non-BT subgraph has no step nodes, so nothing is superseded and the
    # operation/service graph is reproduced unchanged.
    # Service-targeting steps (no operation_id) supersede nothing — they bear no
    # metric and are dropped from the PPR graph; the Service they reference stays
    # as the metric-bearing perimeter and is reached via the op->service call edge.
    superseded_ops = {
        a.get("operation_id")
        for _, a in incident_subgraph.nodes(data=True)
        if a.get("kind") == "step" and a.get("operation_id")
    }
    # When the base-topology edge handler hits an op that has been superseded by
    # a step, retarget the edge endpoint to the step that supersedes it. Without
    # this, op->service call edges (e.g. SELECT_dbB -> service.pg.dbB) are silently
    # dropped in BT-scoped subgraphs because their source op is no longer a node.
    op_to_step: dict[str, str] = {
        a.get("operation_id"): a.get("step_id")
        for _, a in incident_subgraph.nodes(data=True)
        if a.get("kind") == "step" and a.get("operation_id")
    }

    G = nx.DiGraph()

    # ---- nodes: metric-bearing tier + owning-service perimeter ----
    for n, attrs in incident_subgraph.nodes(data=True):
        mk = _metric_key(n, attrs)
        if mk is None:
            continue  # bt root — dropped
        kind = attrs.get("kind")
        if kind == "step" and attrs.get("service_id") and not attrs.get("operation_id"):
            continue  # service-targeting step — no metric on the step itself; the
                      # referenced Service is added independently via the topology
                      # call edge.
        if kind != "step" and mk in superseded_ops:
            continue  # operation represented by a step — dropped in favour of it
        if kind == "step":
            G.add_node(mk, kind="step", bt_id=attrs.get("bt_id"),
                       step_id=attrs.get("step_id"),
                       operation_id=attrs.get("operation_id"))
            svc = topo.service_of(attrs.get("operation_id"))
        elif topo.service(mk) is not None:
            G.add_node(mk, kind="service")
            svc = mk
        else:
            G.add_node(mk, kind="operation")
            svc = topo.service_of(mk)
        if svc is not None:
            if svc not in G:
                G.add_node(svc, kind="service")
            if svc != mk:
                G.add_edge(mk, svc, rel="containment")

    # ---- edges: call structure carried over from the incident subgraph ----
    for u, v, eattr in incident_subgraph.edges(data=True):
        ku = incident_subgraph.nodes[u].get("kind")
        kv = incident_subgraph.nodes[v].get("kind")
        if ku == "bt" or kv == "bt":
            continue  # bt-root edge — bt node dropped
        ek = eattr.get("kind")
        if ek == "step-operation":
            continue  # replaced by the synthesized step → service containment
        if ek == "step-service":
            continue  # service-targeting step is dropped; topology op->service
                      # call edge already wires the Service into the graph.
        if ek == "step-parent":
            su = incident_subgraph.nodes[u].get("step_id")
            sv = incident_subgraph.nodes[v].get("step_id")
            if su in G and sv in G:
                G.add_edge(su, sv, rel="call")
            continue
        # base-topology edge (no kind attr): operation/service tier.
        # Retarget superseded operation endpoints to their step (step is the
        # per-BT metric-bearing instance that took the op's place in PPR).
        # An op -> resource-Service call edge stays `rel="call"` here (so the
        # origins-detection in `_create_verdict` walks it as a call); the
        # containment-equivalent USE x RED pair + lambda_perim boost is
        # applied in the orchestrator via `Topology.is_resource_service(v)`.
        u_eff: str = u if u in G else op_to_step.get(u, "")
        v_eff: str = v if v in G else op_to_step.get(v, "")
        if u_eff not in G or v_eff not in G or u_eff == v_eff:
            continue
        rel = "containment" if (u, v) in containment_pairs else "call"
        # don't downgrade a containment edge already set during the node pass
        if not (G.has_edge(u_eff, v_eff) and G.edges[u_eff, v_eff].get("rel") == "containment"):
            G.add_edge(u_eff, v_eff, rel=rel)

    return G


class MetricKeyTopology:
    """Adapter for `Verdict.from_ppr` that resolves perimeter ownership and
    entity classification for service / operation / step nodes alike.

    For a non-BT node `service()` / `service_of()` / `operation()` delegate
    straight to the base topology. For a BT step id, `service_of` resolves
    through the step's operation — so step perimeters roll up to their Service
    instead of each step forming its own singleton perimeter. `Verdict.from_ppr`
    also walks `business_transactions` to classify step nodes (carrying
    `operation_id` per step) so they can be persisted with the contract's
    `(service_id, operation_id, step_id)` triple.
    """

    def __init__(self, topology):
        self._topo = topology
        self._step_to_op: dict[str, str] = {}
        for bt in topology.business_transactions.values():
            for sid, step in bt.steps.items():
                if step.operation_id is not None:
                    self._step_to_op[sid] = step.operation_id

    def service(self, entity_id: str):
        return self._topo.service(entity_id)

    def operation(self, entity_id: str):
        return self._topo.operation(entity_id)

    def service_of(self, entity_id: str):
        svc = self._topo.service_of(entity_id)
        if svc is not None:
            return svc
        op = self._step_to_op.get(entity_id)
        if op is not None:
            return self._topo.service_of(op)
        return None

    @property
    def business_transactions(self):
        return self._topo.business_transactions
