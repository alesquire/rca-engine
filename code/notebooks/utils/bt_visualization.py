"""BT lane visualisation for the case-study notebook.

Renders a focus Business Transaction as a service-lane / step-tree diagram:

* Each Service in the BT becomes a horizontal lane (anomalous services tinted red).
* Each Step in the BT span tree becomes a node placed in its parent service's lane,
  with horizontal position equal to its BFS depth from the BT root step.
* Leaf services (services with no operations of their own, e.g. redis) appear as
  standalone circles in their lane, downstream of the steps that call into them.
* The BT itself appears as a labelled card to the left of the root step, anchored
  in the lane of the root step's parent service.

All inputs are derived from the loaded `TopologyBT` and the realtime
`anomaly_events` stream by `BTViewModel.derive(...)` — no service names, step ids,
or lane orderings are hardcoded here. The module works for any topology whose
operations follow the `<service>.<kind>.<operation>` naming convention used by the
`build-sample-data-bt.py` generator.
"""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Iterable, List, Set, Tuple

import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import networkx as nx
from matplotlib.patches import FancyArrowPatch

from dto.anomaly import AnomalyEvent
from dto.topology import Topology, BusinessTransaction

# `rate`/`workload` is a *trigger*, not a fault (see RATE_TRIGGER_KAPPA in the
# notebook). A workload surge fans rate anomalies across every step of the BT;
# colouring by them paints the whole transaction red and hides the real
# failure. Visualisation marks an entity only when it carries a genuine fault
# (error / latency / availability / USE), never the rate trigger alone.
_TRIGGER_METRICS = {"rate", "workload"}

# A USE anomaly whose score sits at the detector's noise floor is not a real
# fault — the anomaly processor clamps negligible/garbage fluctuations to
# ~ANOM_FLOOR (0.05). Colouring a service lane from such noise paints
# non-failing services red (test_app: userdata-test cpu ratio -22.5 / 1.1,
# score ≈ 0.05). Require USE anomalies to clear the same ">0.1 has-anomaly"
# cutoff used by the edge-weight summary. RED symptoms (error/latency) are
# NOT score-thresholded — error legitimately propagates across services.
_USE_SIGNIFICANCE = 0.1


def _is_failure(a: AnomalyEvent) -> bool:
    return a.metric_type not in _TRIGGER_METRICS


def _is_significant_use(a: AnomalyEvent) -> bool:
    return _is_failure(a) and a.anomaly_score > _USE_SIGNIFICANCE


@dataclass
class BTViewModel:
    """Data-derived inputs for the BT lane visualisation."""

    bt_id: str
    bt: BusinessTransaction
    topology: Topology                # held for entity_id lookups (service_of, operation_label, calls)
    anom_steps: Set[str]              # step entity_ids with a RED failure in this BT (drives step rectangles)
    anom_services: Set[str]           # services with a significant USE anomaly (drives lane colour).
                                      # NOT inferred from owning a failing operation — USE and RED are
                                      # distinct tiers: a lane is red iff the *service* has a USE fault;
                                      # an operation rectangle is red iff *it* has a RED fault.
    leaf_services: Set[str]           # topology services owning no operations (e.g. redis)
    bt_anchor_service: str            # parent service of the root step's operation; drives BT card placement
    lanes: List[str]                  # vertical lane order: services participating in the BT,
                                      # leaf services interleaved right after their first caller

    @classmethod
    def derive(
        cls,
        topology: Topology,
        bt_id: str,
        anomaly_events: Iterable[AnomalyEvent],
    ) -> "BTViewModel":
        if bt_id not in topology.business_transactions:
            raise KeyError(
                f"bt_id={bt_id!r} not in topology.yaml: "
                f"{sorted(topology.business_transactions)}"
            )
        bt = topology.business_transactions[bt_id]
        events = list(anomaly_events)

        leaf_services = {svc.entity_id for svc in topology.services if not svc.operations}

        anom_steps = {
            a.step_id for a in events
            if a.bt_id == bt_id and a.step_id and _is_failure(a)
        }
        # Lane colour is driven ONLY by a significant USE anomaly on the
        # service itself — never by owning a failing operation (that is the
        # operation rectangle's job). USE and RED are distinct tiers.
        services_in_bt = set(topology.services_in_bt(bt_id))
        anom_services = {
            a.entity_id for a in events
            if a.bt_id is None and a.entity_id in services_in_bt
            and _is_significant_use(a)
        }

        # Use the first root step to determine the BT anchor service
        root_step = bt.steps[bt.root_step_ids[0]]
        bt_anchor_service = (root_step.service_id if root_step.targets_service
                             else topology.service_of(root_step.operation_id))

        # Lane order: services in step iteration order, with leaf services placed
        # right after their first caller in this BT. Leaf detection is via call edges
        # in the topology, not via entity_id parsing.
        op_to_leaf: dict[str, str] = {}
        for c in topology.calls:
            if c.to_id in leaf_services:
                op_to_leaf.setdefault(c.from_id, c.to_id)
        leaf_to_caller: dict[str, str] = {}
        for s in bt.steps.values():
            if s.operation_id is None:
                continue
            leaf = op_to_leaf.get(s.operation_id)
            if leaf:
                leaf_to_caller.setdefault(leaf, topology.service_of(s.operation_id))

        lanes: List[str] = []
        for svc in topology.services_in_bt(bt_id):
            if svc not in lanes:
                lanes.append(svc)
            for leaf, caller in leaf_to_caller.items():
                if caller == svc and leaf not in lanes:
                    lanes.append(leaf)

        return cls(
            bt_id=bt_id,
            bt=bt,
            topology=topology,
            anom_steps=anom_steps,
            anom_services=anom_services,
            leaf_services=leaf_services,
            bt_anchor_service=bt_anchor_service,
            lanes=lanes,
        )

    def leaf_callers(self, leaf_svc: str) -> List[str]:
        """Step entity_ids whose operation calls into the given leaf service."""
        callers_ops = {c.from_id for c in self.topology.calls if c.to_id == leaf_svc}
        return [sid for sid, s in self.bt.steps.items()
                if s.operation_id is not None and s.operation_id in callers_ops]


# ---- layout constants (visual tuning) ----
NODE_H = 0.45
NODE_GAP = 0.12
LANE_PAD = 0.50
LANE_SEP = 0.20


def render_bt_lanes(vm: BTViewModel) -> Tuple[plt.Figure, plt.Axes]:
    """Render the BT lane diagram described by `vm`. Returns (fig, ax)."""
    bt = vm.bt
    bt_id = vm.bt_id
    anom_steps = vm.anom_steps
    anom_services = vm.anom_services
    leaf_in_bt = [svc for svc in vm.lanes
                  if svc in vm.leaf_services and vm.leaf_callers(svc)]

    # Stable sort key derived from BT step insertion order — never parses entity_id.
    step_order = {sid: i for i, sid in enumerate(bt.steps.keys())}
    def step_sort_key(sid: str) -> int:
        return step_order.get(sid, 0)

    # Step depth via BFS from all BT root steps (drives x-coordinate).
    depth: dict[str, int] = {}
    q = deque(bt.root_step_ids)
    for rid in bt.root_step_ids:
        depth[rid] = 0
    while q:
        sid = q.popleft()
        for cid, s in bt.steps.items():
            if s.parent_id == sid and cid not in depth:
                depth[cid] = depth[sid] + 1
                q.append(cid)

    # Index steps per (lane, depth) to size lanes by max sibling count.
    by_lane_depth: dict[Tuple[str, int], list[str]] = defaultdict(list)
    for sid, s in bt.steps.items():
        svc = s.service_id if s.targets_service else vm.topology.service_of(s.operation_id)
        by_lane_depth[(svc, depth[sid])].append(sid)
    max_siblings: dict[str, int] = defaultdict(int)
    for (svc, _d), sids in by_lane_depth.items():
        if len(sids) > max_siblings[svc]:
            max_siblings[svc] = len(sids)

    def lane_height(svc: str) -> float:
        n = max(max_siblings.get(svc, 0), 1)
        return n * NODE_H + (n - 1) * NODE_GAP + LANE_PAD

    # Stack lanes vertically (top lane first; subsequent lanes go negative).
    lane_y: dict[str, float] = {}
    y_cursor = 0.0
    for svc in vm.lanes:
        h = lane_height(svc)
        lane_y[svc] = y_cursor - h / 2
        y_cursor -= h + LANE_SEP

    # Position step nodes within their lane (x = depth, y = lane center + sibling offset).
    pos: dict[Tuple[str, str], Tuple[float, float]] = {}
    for (svc, d), sids in by_lane_depth.items():
        n = len(sids)
        for j, sid in enumerate(sorted(sids, key=step_sort_key)):
            off = (j - (n - 1) / 2.0) * (NODE_H + NODE_GAP)
            pos[("step", sid)] = (d, lane_y[svc] + off)

    # BT root card: far left, anchor service's lane.
    pos[("bt", bt_id)] = (-1.4, lane_y[vm.bt_anchor_service])

    # Leaf service circles, placed downstream of their callers.
    for leaf in leaf_in_bt:
        callers = vm.leaf_callers(leaf)
        leaf_x = (max(depth[sid] for sid in callers) + 1) if callers else 0
        pos[("svc", leaf)] = (leaf_x, lane_y[leaf])

    # ---- canvas ----
    all_xs = [p[0] for p in pos.values()]
    x_min, x_max = min(all_xs) - 0.7, max(all_xs) + 0.7
    total_h = -y_cursor
    fig_h = max(8, total_h * 0.7)
    fig, ax = plt.subplots(figsize=(18, fig_h), facecolor="white")
    ax.set_facecolor("white")

    # ---- service lane rectangles ----
    for svc in vm.lanes:
        h = lane_height(svc)
        y = lane_y[svc]
        on_path = svc in anom_services
        fc = "#ffe1e1" if on_path else "#f3f3f3"
        ec = "#c1121f" if on_path else "#999"
        ax.add_patch(mpatches.FancyBboxPatch(
            (x_min, y - h / 2), x_max - x_min, h,
            boxstyle="round,pad=0.04",
            facecolor=fc, edgecolor=ec, linewidth=1.4, zorder=0,
        ))
        svc_label = vm.topology.name_of(svc)
        ax.text(x_min - 0.15, y, svc_label, ha="right", va="center",
                fontsize=11, fontweight="bold", color="black")

    # Helper to get edge point of a rectangle node (for arrow endpoints)
    def node_edge_point(node_key, from_pos=None):
        """Get the edge point of a node rectangle for arrow connection."""
        x, y = pos[node_key]
        if node_key[0] == "step" or node_key[0] == "op":
            # Rectangular node - find intersection with edge
            w, h = 0.42, NODE_H / 2
            if from_pos is None:
                return (x - w, y)  # default: left edge
            dx, dy = x - from_pos[0], y - from_pos[1]
            if abs(dx) < 0.001:
                return (x, y + h if dy > 0 else y - h)
            slope = dy / dx
            # Check intersection with vertical edges
            y_at_x_right = y + slope * w
            if abs(y_at_x_right - y) <= h:
                return (x + w, y_at_x_right) if dx > 0 else (x - w, y - slope * w)
            # Check intersection with horizontal edges
            x_at_y = x + h / slope if abs(slope) > 0.001 else x
            return (x_at_y, y + h) if dy > 0 else (x_at_y, y - h)
        elif node_key[0] == "bt":
            return (x + 0.45, y)  # right edge of BT card
        elif node_key[0] == "svc":
            # Circle node
            return (x - 0.26, y) if from_pos and from_pos[0] < x else (x + 0.26, y)
        return (x, y)

    def _arrow(p_from, p_to, color="#263238", lw=1.5, rad=0.08, style="-|>"):
        a = FancyArrowPatch(
            p_from, p_to,
            arrowstyle=style, mutation_scale=15,
            connectionstyle=f"arc3,rad={rad}",
            color=color, lw=lw, zorder=5,
        )
        ax.add_patch(a)

    # BT to root step(s).
    for rid in bt.root_step_ids:
        p_from = (pos[("bt", bt_id)][0] + 0.45, pos[("bt", bt_id)][1])  # right edge of BT card
        p_to = node_edge_point(("step", rid), p_from)
        _arrow(p_from, p_to, color="#0077b6", lw=2.0, rad=0.0)

    # Span-tree edges (parent step to child step).
    for sid, s in bt.steps.items():
        if s.parent_id is None:
            continue
        p_from = node_edge_point(("step", s.parent_id))
        p_to = node_edge_point(("step", sid), p_from)
        _arrow(p_from, p_to, color="#424242", lw=1.5, rad=0.05)

    # Step-to-leaf-service edges.
    for leaf in leaf_in_bt:
        for sid in vm.leaf_callers(leaf):
            p_from = node_edge_point(("step", sid))
            p_to = node_edge_point(("svc", leaf), p_from)
            _arrow(p_from, p_to, color="#424242", lw=1.5, rad=0.05)

    # ---- step nodes ----
    for sid, s in bt.steps.items():
        x, y = pos[("step", sid)]
        is_root = s.parent_id is None
        is_anom = sid in anom_steps
        fc = "#ffe1e1" if is_anom else ("#e1f5ff" if is_root else "white")
        ec = "#c1121f" if is_anom else ("#0077b6" if is_root else "#555")
        op_label = (vm.topology.name_of(s.service_id) if s.targets_service
                    else vm.topology.operation_label(s.operation_id))
        step_label = s.personal_name
        ax.add_patch(mpatches.FancyBboxPatch(
            (x - 0.42, y - NODE_H / 2), 0.84, NODE_H,
            boxstyle="round,pad=0.025", facecolor=fc, edgecolor=ec,
            linewidth=1.4 if (is_anom or is_root) else 1.0, zorder=6,
        ))
        ax.text(x, y + NODE_H * 0.18, step_label, ha="center", va="center",
                fontsize=8, fontweight="bold", color="black", zorder=7)
        ax.text(x, y - NODE_H * 0.20, op_label, ha="center", va="center",
                fontsize=6.5, color="black", zorder=7)

    # ---- BT card ----
    bx, by = pos[("bt", bt_id)]
    ax.add_patch(mpatches.FancyBboxPatch(
        (bx - 0.45, by - 0.28), 0.9, 0.56,
        boxstyle="round,pad=0.04", facecolor="#fff4e1", edgecolor="#e07b00",
        linewidth=2.0, zorder=6,
    ))
    ax.text(bx, by + 0.10, "BT", ha="center", va="center",
            fontsize=9, fontweight="bold", color="black", zorder=7)
    ax.text(bx, by - 0.10, bt.personal_name, ha="center", va="center",
            fontsize=8, color="black", zorder=7)

    # ---- leaf service circles ----
    for leaf in leaf_in_bt:
        rx, ry = pos[("svc", leaf)]
        ax.add_patch(mpatches.Circle(
            (rx, ry), 0.26, facecolor="#e6e6e6", edgecolor="#444",
            linewidth=1.4, zorder=6,
        ))
        leaf_label = vm.topology.name_of(leaf)
        ax.text(rx, ry, leaf_label, ha="center", va="center",
                fontsize=8, fontweight="bold", color="black", zorder=7)

    # ---- frame ----
    ax.set_xlim(x_min - 1.7, x_max + 0.5)
    ax.set_ylim(y_cursor - 0.3, lane_height(vm.lanes[0]) / 2 + 0.5)
    ax.set_axis_off()

    anom_summary = ", ".join(sorted(vm.topology.name_of(s) for s in anom_services)) if anom_services else "none"
    ax.set_title(
        f"BT `{bt.personal_name}` - Service lanes x Step tree "
        f"(entities: BT - Service - Operation - Step). "
        f"Services with USE anomaly: {anom_summary}.",
        color="black", fontsize=11,
    )

    legend_handles = [
        mpatches.Patch(facecolor="#ffe1e1", edgecolor="#c1121f",
                       label="Service lane: USE anomaly  |  Step: RED failure (rate trigger excluded)"),
        mpatches.Patch(facecolor="#e1f5ff", edgecolor="#0077b6",
                       label="BT root step"),
        mpatches.Patch(facecolor="#fff4e1", edgecolor="#e07b00",
                       label="BusinessTransaction node"),
        mpatches.Patch(facecolor="white", edgecolor="#555",
                       label="Step (healthy)"),
    ]
    if leaf_in_bt:
        legend_handles.append(
            mpatches.Patch(facecolor="#e6e6e6", edgecolor="#444",
                           label="Service node (no operations)")
        )
    ax.legend(handles=legend_handles, loc="lower right", fontsize=8,
              facecolor="white", edgecolor="black", labelcolor="black")

    fig.tight_layout()
    return fig, ax


# ---- overall (transactionless) topology renderer ----

OP_NODE_W = 0.84
OP_NODE_H = 0.40
OP_GAP_X = 0.20
OVR_LANE_PAD = 0.35
OVR_LANE_SEP = 0.25


def render_overall_topology(
    topology: Topology,
    anomaly_events: Iterable[AnomalyEvent],
) -> Tuple[plt.Figure, plt.Axes]:
    """Render the service+operation topology.

    Colouring:
    * A **service lane** is red iff a significant USE anomaly targets the
      service itself (noise-floor USE is ignored).
    * An **operation card** is red iff a RED failure targets that operation —
      either directly (`bt_id is None`) OR via *any* BT step that runs this
      operation (a BT-step anomaly's `step_id` resolves to its operation
      through the BT span tree).

    The rate trigger is excluded from both (see `_is_failure`).

    Layout: one horizontal lane per service that owns operations, operations
    placed left-to-right inside the lane sorted by name; leaf services (no
    operations) appear as standalone circles in their own row.
    """
    events = list(anomaly_events)
    op_ids = set(topology.operation_ids)
    service_ids = set(topology.service_ids)
    non_bt = [a for a in events if a.bt_id is None and _is_failure(a)]
    # service lanes: only from a *significant* USE anomaly (noise-floor USE
    # must not redden a non-failing service); operations: any real RED fault.
    anom_services = {a.entity_id for a in non_bt
                     if a.entity_id in service_ids and _is_significant_use(a)}
    anom_ops = {a.entity_id for a in non_bt if a.entity_id in op_ids}

    # Fold BT-step failures into the operation set: a step's anomaly is a fault
    # of the operation that step runs. step_id -> operation_id via the BT span
    # tree (entity_id is opaque — resolved through topology, never parsed).
    step_to_op = {
        sid: step.operation_id
        for bt in topology.business_transactions.values()
        for sid, step in bt.steps.items()
        if step.operation_id is not None
    }
    for a in events:
        if a.bt_id is not None and a.step_id and _is_failure(a):
            op = step_to_op.get(a.step_id)
            if op in op_ids:
                anom_ops.add(op)

    leaf_services = [svc.entity_id for svc in topology.services if not svc.operations]
    services_with_ops = [svc.entity_id for svc in topology.services if svc.operations]

    # Service-level call graph: resolve each call endpoint to its owning service via
    # topology.service_of (operation->service) or identity (service endpoint).
    def endpoint_service(entity_id: str) -> str:
        return topology.service_of(entity_id) or entity_id

    svc_graph = nx.DiGraph()
    svc_graph.add_nodes_from(service_ids)
    for c in topology.calls:
        s_src = endpoint_service(c.from_id)
        s_dst = endpoint_service(c.to_id)
        if s_src != s_dst:
            svc_graph.add_edge(s_src, s_dst)
    svc_depth: dict[str, int] = {}
    sources = [n for n in svc_graph.nodes if svc_graph.in_degree(n) == 0]
    for s in sources:
        for n, d in nx.single_source_shortest_path_length(svc_graph, s).items():
            svc_depth[n] = min(svc_depth.get(n, d), d)
    for svc_eid in service_ids:
        svc_depth.setdefault(svc_eid, 0)

    services_sorted = sorted(service_ids, key=lambda s: (svc_depth[s], s))

    ops_per_service: dict[str, List[str]] = {
        svc_eid: sorted(op.entity_id for op in topology.operations_of(svc_eid))
        for svc_eid in service_ids
    }

    def lane_height(svc: str) -> float:
        return OP_NODE_H + OVR_LANE_PAD

    lane_y: dict[str, float] = {}
    y_cursor = 0.0
    for svc in services_sorted:
        h = lane_height(svc)
        lane_y[svc] = y_cursor - h / 2
        y_cursor -= h + OVR_LANE_SEP

    pos: dict[Tuple[str, str], Tuple[float, float]] = {}
    for svc in services_sorted:
        ops = ops_per_service[svc]
        y = lane_y[svc]
        n = len(ops)
        total_w = n * OP_NODE_W + max(n - 1, 0) * OP_GAP_X
        x_start = -total_w / 2 + OP_NODE_W / 2
        for i, op_id in enumerate(ops):
            pos[("op", op_id)] = (x_start + i * (OP_NODE_W + OP_GAP_X), y)
        if not ops:
            pos[("svc", svc)] = (0.0, y)

    all_xs = [p[0] for p in pos.values()] or [0]
    x_min = min(all_xs) - 0.7
    x_max = max(all_xs) + 0.7
    total_h = -y_cursor
    fig_h = max(6, total_h * 0.8)
    fig_w = max(14, (x_max - x_min) * 0.55)
    fig, ax = plt.subplots(figsize=(fig_w, fig_h), facecolor="white")
    ax.set_facecolor("white")

    for svc in services_sorted:
        if svc in leaf_services:
            continue
        h = lane_height(svc)
        y = lane_y[svc]
        on_path = svc in anom_services
        fc = "#ffe1e1" if on_path else "#f3f3f3"
        ec = "#c1121f" if on_path else "#999"
        ax.add_patch(mpatches.FancyBboxPatch(
            (x_min, y - h / 2), x_max - x_min, h,
            boxstyle="round,pad=0.04",
            facecolor=fc, edgecolor=ec, linewidth=1.4, zorder=0,
        ))
        svc_label = topology.name_of(svc)
        ax.text(x_min - 0.15, y, svc_label, ha="right", va="center",
                fontsize=11, fontweight="bold", color="black")

    # Helper to get edge point for operation nodes
    def op_edge_point(op_id, from_pos=None):
        """Get the edge point of an operation node for arrow connection."""
        x, y = pos[("op", op_id)]
        w, h = OP_NODE_W / 2, OP_NODE_H / 2
        if from_pos is None:
            return (x - w, y)
        dx, dy = x - from_pos[0], y - from_pos[1]
        if abs(dx) < 0.001:
            return (x, y + h if dy > 0 else y - h)
        slope = dy / dx
        y_at_x_right = y + slope * w
        if abs(y_at_x_right - y) <= h:
            return (x + w, y_at_x_right) if dx > 0 else (x - w, y - slope * w)
        x_at_y = x + h / slope if abs(slope) > 0.001 else x
        return (x_at_y, y + h) if dy > 0 else (x_at_y, y - h)

    def _arrow(p_from, p_to, color="#424242", lw=1.5, rad=0.15):
        a = FancyArrowPatch(
            p_from, p_to,
            arrowstyle="-|>", mutation_scale=15,
            connectionstyle=f"arc3,rad={rad}",
            color=color, lw=lw, zorder=5,
        )
        ax.add_patch(a)

    def node_pos(entity_id: str):
        return pos.get(("op", entity_id)) or pos.get(("svc", entity_id))

    for c in topology.calls:
        p_from = op_edge_point(c.from_id) if ("op", c.from_id) in pos else node_pos(c.from_id)
        p_to = op_edge_point(c.to_id) if ("op", c.to_id) in pos else node_pos(c.to_id)
        if p_from and p_to:
            _arrow(p_from, p_to)

    for svc in services_sorted:
        if svc in leaf_services:
            continue
        for op_id in ops_per_service[svc]:
            x, y = pos[("op", op_id)]
            is_anom = op_id in anom_ops
            fc = "#ffe1e1" if is_anom else "white"
            ec = "#c1121f" if is_anom else "#555"
            op_label = topology.operation_label(op_id)
            ax.add_patch(mpatches.FancyBboxPatch(
                (x - OP_NODE_W / 2, y - OP_NODE_H / 2), OP_NODE_W, OP_NODE_H,
                boxstyle="round,pad=0.025", facecolor=fc, edgecolor=ec,
                linewidth=1.4 if is_anom else 1.0, zorder=6,
            ))
            ax.text(x, y, op_label, ha="center", va="center",
                    fontsize=6.5, color="black", zorder=7)

    for svc in leaf_services:
        rx, ry = pos[("svc", svc)]
        is_anom = svc in anom_services
        fc = "#ffe1e1" if is_anom else "#e6e6e6"
        ec = "#c1121f" if is_anom else "#444"
        ax.add_patch(mpatches.Circle(
            (rx, ry), 0.26, facecolor=fc, edgecolor=ec,
            linewidth=1.4 if is_anom else 1.0, zorder=6,
        ))
        svc_label = topology.name_of(svc)
        ax.text(rx, ry, svc_label, ha="center", va="center",
                fontsize=8, fontweight="bold", color="black", zorder=7)

    ax.set_xlim(x_min - 1.7, x_max + 0.5)
    top_lane_h = lane_height(services_sorted[0]) if services_sorted else 1.0
    ax.set_ylim(y_cursor - 0.3, top_lane_h / 2 + 0.5)
    ax.set_axis_off()

    anom_svc_ids = anom_services.copy()
    for oid in anom_ops:
        svc_id = topology.service_of(oid)
        if svc_id:
            anom_svc_ids.add(svc_id)
    anom_all = sorted(topology.name_of(s) for s in anom_svc_ids)
    anom_summary = ", ".join(anom_all) if anom_all else "none"
    ax.set_title(
        f"Overall topology — services & operations. "
        f"Lane=service USE anomaly; operation=RED failure (direct or via any "
        f"BT step running it; rate trigger excluded). Affected: {anom_summary}.",
        color="black", fontsize=11,
    )

    legend_handles = [
        mpatches.Patch(facecolor="#ffe1e1", edgecolor="#c1121f",
                       label="Service lane: USE anomaly  |  Operation: RED failure (incl. via BT steps)"),
        mpatches.Patch(facecolor="white", edgecolor="#555",
                       label="Operation (healthy)"),
    ]
    if leaf_services:
        legend_handles.append(
            mpatches.Patch(facecolor="#e6e6e6", edgecolor="#444",
                           label="Service node (no operations)")
        )
    ax.legend(handles=legend_handles, loc="lower right", fontsize=8,
              facecolor="white", edgecolor="black", labelcolor="black")

    fig.tight_layout()
    return fig, ax
