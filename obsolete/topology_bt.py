"""TopologyBT — Topology extended with Business Transactions and Steps.

Per entity-contracts.md §business_transaction / §transaction_step:
* `BusinessTransaction` has its own `entity_id`, `unique_name`, `personal_name`.
* `Step` is a first-class entity with `entity_id` (globally unique across BTs),
  `unique_name`, `personal_name`, plus a reference to the parent step's
  `entity_id` (None for root) and to the operation's `entity_id`.

Step entity_id convention used here (Human-readable hash mode): `{bt_id}.{step_local}`
(e.g., `purchase.S1`). Globally unique, FS-safe, opaque to consumers.

DiGraph layering (`to_digraph_with_bt()`):
* Service / Operation nodes from `Topology.to_digraph()` (call + containment edges).
* New BT nodes:        ``bt:{bt_entity_id}``
* New Step nodes:      ``bt:{bt_entity_id}:{step_entity_id}``
  These graph-node-id prefixes are an internal detail; callers detect them via the
  `kind` node attribute set below (`bt` / `step`), never by string parsing.
* New edges:
    BT → root step                       (BT contains its tree)
    parent step → child step             (span tree)
    step → operation                     (the span's operation)
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set

import networkx as nx
import yaml

from dto.topology import Topology, Service, Operation, Call
from dto.kmr import OperationKind


@dataclass(frozen=True)
class Step:
    entity_id: str                   # globally unique step entity_id (e.g., "purchase.S1")
    unique_name: str
    personal_name: str
    bt_id: str                       # entity_id of owning BT
    parent_id: Optional[str]         # entity_id of parent step; None for the BT root step
    operation_id: str                # entity_id of the referenced Operation
    frequency: float = 1.0


@dataclass
class BusinessTransaction:
    entity_id: str
    unique_name: str
    personal_name: str
    root_step_ids: List[str]         # entity_ids of root steps (multiple roots allowed)
    steps: Dict[str, Step]           # step_entity_id -> Step

    @property
    def root_step_id(self) -> str:
        """Return the first root step ID for backwards compatibility."""
        return self.root_step_ids[0]

    @property
    def root_step(self) -> Step:
        """Return the first root step for backwards compatibility."""
        return self.steps[self.root_step_id]

    def descendants(self, step_entity_id: str) -> List[Step]:
        out: List[Step] = []
        stack = [step_entity_id]
        while stack:
            sid = stack.pop()
            for s in self.steps.values():
                if s.parent_id == sid:
                    out.append(s)
                    stack.append(s.entity_id)
        return out


@dataclass
class TopologyBT:
    topology: Topology
    business_transactions: Dict[str, BusinessTransaction]   # bt_entity_id -> BT

    # ----- node-id helpers (graph-layer convention, not entity_ids) -----
    @staticmethod
    def bt_node_id(bt_entity_id: str) -> str:
        return f"bt:{bt_entity_id}"

    @staticmethod
    def step_node_id(bt_entity_id: str, step_entity_id: str) -> str:
        return f"bt:{bt_entity_id}:{step_entity_id}"

    # ----- I/O -----
    @classmethod
    def load(cls, path: Path) -> "TopologyBT":
        topology = Topology.load(path)
        with open(path) as f:
            d = yaml.safe_load(f) or {}
        bts: Dict[str, BusinessTransaction] = {}
        for spec in d.get("business_transactions") or []:
            bt_eid = spec["entity_id"]
            steps: Dict[str, Step] = {}
            for sspec in spec.get("steps") or []:
                sid = sspec["entity_id"]
                steps[sid] = Step(
                    entity_id=sid,
                    unique_name=sspec.get("unique_name", sid),
                    personal_name=sspec.get("personal_name", sid),
                    bt_id=bt_eid,
                    parent_id=sspec.get("parent"),
                    operation_id=sspec["operation"],
                    frequency=float(sspec.get("frequency", 1.0)),
                )
            # Support both root_step (single) and root_steps (multiple) for backwards compatibility
            root_step_spec = spec.get("root_steps") or spec.get("root_step")
            if isinstance(root_step_spec, list):
                root_step_ids_raw = root_step_spec
            else:
                root_step_ids_raw = [root_step_spec] if root_step_spec else []
            
            # Map root_step IDs to actual step keys (handle missing transaction_step. prefix)
            root_step_ids: List[str] = []
            for rid in root_step_ids_raw:
                if rid in steps:
                    root_step_ids.append(rid)
                else:
                    # Try with transaction_step. prefix
                    prefixed = f"transaction_step.{rid}"
                    if prefixed in steps:
                        root_step_ids.append(prefixed)
                    else:
                        raise KeyError(
                            f"root_step {rid!r} not found in steps. "
                            f"Available: {list(steps.keys())[:5]}..."
                        )
            
            bts[bt_eid] = BusinessTransaction(
                entity_id=bt_eid,
                unique_name=spec.get("unique_name", bt_eid),
                personal_name=spec.get("personal_name", bt_eid),
                root_step_ids=root_step_ids,
                steps=steps,
            )
        return cls(topology=topology, business_transactions=bts)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        out = self.topology._to_yaml_dict()
        out["business_transactions"] = [
            {
                "entity_id": bt.entity_id,
                "unique_name": bt.unique_name,
                "personal_name": bt.personal_name,
                "root_steps": bt.root_step_ids,
                "steps": [
                    {
                        "entity_id": s.entity_id,
                        "unique_name": s.unique_name,
                        "personal_name": s.personal_name,
                        "operation": s.operation_id,
                        "parent": s.parent_id,
                        "frequency": s.frequency,
                    }
                    for s in bt.steps.values()
                ],
            }
            for bt in self.business_transactions.values()
        ]
        with open(path, "w") as f:
            yaml.safe_dump(out, f, sort_keys=False)

    # ----- graph construction -----
    def to_digraph_with_bt(self, include_containment: bool = True) -> nx.DiGraph:
        g = self.topology.to_digraph(include_containment=include_containment)
        for bt_eid, bt in self.business_transactions.items():
            bt_n = self.bt_node_id(bt_eid)
            g.add_node(bt_n, kind="bt", bt_id=bt_eid)
            for sid, s in bt.steps.items():
                sn = self.step_node_id(bt_eid, sid)
                g.add_node(sn, kind="step", bt_id=bt_eid, step_id=sid,
                           frequency=s.frequency, operation_id=s.operation_id)
                if s.parent_id is None:
                    g.add_edge(bt_n, sn, kind="bt-root")
                else:
                    g.add_edge(self.step_node_id(bt_eid, s.parent_id), sn, kind="step-parent")
                if s.operation_id in g.nodes:
                    g.add_edge(sn, s.operation_id, kind="step-operation")
        return g

    def bt_subgraph(self, bt_id: str, include_services: bool = True) -> nx.DiGraph:
        """Return a subgraph for one BT: BT node + its steps + referenced operations
        (+ their parent services when `include_services` is True)."""
        g = self.to_digraph_with_bt(include_containment=True)
        bt = self.business_transactions[bt_id]
        nodes: Set[str] = {self.bt_node_id(bt_id)}
        for sid, s in bt.steps.items():
            nodes.add(self.step_node_id(bt_id, sid))
            if s.operation_id in g.nodes:
                nodes.add(s.operation_id)
                if include_services:
                    svc = self.topology.service_of(s.operation_id)
                    if svc and svc in g.nodes:
                        nodes.add(svc)
        return g.subgraph(nodes).copy()

    def name_of(self, entity_id: str) -> str:
        """Return personal_name for any entity type (Service, Operation, BT, Step). Never parses entity_id."""
        result = self.topology.name_of(entity_id)
        if result != entity_id:
            return result
        bt = self.business_transactions.get(entity_id)
        if bt:
            return bt.personal_name or bt.unique_name or entity_id
        for bt_obj in self.business_transactions.values():
            step = bt_obj.steps.get(entity_id)
            if step:
                return step.personal_name or step.unique_name or entity_id
        return entity_id

    def services_in_bt(self, bt_id: str) -> List[str]:
        bt = self.business_transactions[bt_id]
        out: List[str] = []
        seen: Set[str] = set()
        for s in bt.steps.values():
            svc = self.topology.service_of(s.operation_id)
            if svc and svc not in seen:
                seen.add(svc)
                out.append(svc)
        return out
