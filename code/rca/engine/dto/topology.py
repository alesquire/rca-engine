"""Topology DTOs and YAML persistence — Services, Operations, Business Transactions, Steps.

Per entity-contracts.md, services and operations are first-class entities with stored
`entity_id`, `unique_name`, `personal_name`, plus type-specific fields (`archetype`
for service, `operation_kind` for operation). `entity_id` is opaque and MUST NOT be
parsed; service ↔ operation linkage is via stored fields and the indexes built in
`__post_init__`.

Business Transactions and Steps extend the same model:
* `BusinessTransaction` carries its own `entity_id`, `unique_name`, `personal_name`.
* `Step` is a first-class entity with `entity_id` (globally unique across BTs),
  `unique_name`, `personal_name`, plus a reference to the parent step's `entity_id`
  (None for root) and to the operation's `entity_id`.

Step entity_id convention (human-readable hash mode): `{bt_id}.{step_local}`
(e.g. `purchase.S1`). Globally unique, FS-safe, opaque to consumers.

`Topology.to_digraph()` returns a NetworkX directed graph whose node ids are
entity_ids with **containment edges** (Operation → parent Service) so sibling
Operations are reachable in `sim_topo` distance computations and Service nodes
accumulate PPR mass when their Operations look broken.

`Topology.to_digraph_with_bt()` adds the BT/Step scaffold on top:
* New BT nodes:        ``bt:{bt_entity_id}``
* New Step nodes:      ``bt:{bt_entity_id}:{step_entity_id}``
  These graph-node-id prefixes are an internal detail; callers detect them via
  the `kind` node attribute (`bt` / `step`), never by string parsing.
* New edges:
    BT → root step                       (BT contains its tree)
    parent step → child step             (span tree)
    step → operation                     (the span's operation)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import networkx as nx
import yaml

from dto.kmr import OperationKind


@dataclass(frozen=True)
class Operation:
    entity_id: str
    unique_name: str
    personal_name: str
    operation_kind: OperationKind


@dataclass(frozen=True)
class Service:
    entity_id: str
    unique_name: str
    personal_name: str
    archetype: str
    operations: List[Operation] = field(default_factory=list)


@dataclass(frozen=True)
class Call:
    from_id: str          # entity_id of caller (operation or service)
    to_id: str            # entity_id of callee (operation or service)
    type: str = "calls"


@dataclass(frozen=True)
class Step:
    entity_id: str                   # globally unique step entity_id (e.g., "purchase.S1")
    unique_name: str
    personal_name: str
    bt_id: str                       # entity_id of owning BT
    parent_id: Optional[str]         # entity_id of parent step; None for the BT root step
    operation_id: Optional[str] = None  # entity_id of the referenced Operation (mutually exclusive with service_id)
    service_id: Optional[str] = None    # entity_id of the referenced Service when the call target has no Operations (DB, redis, ...)
    frequency: float = 1.0

    def __post_init__(self):
        if (self.operation_id is None) == (self.service_id is None):
            raise ValueError(
                f"Step {self.entity_id}: exactly one of operation_id / service_id must be set "
                f"(got operation_id={self.operation_id!r}, service_id={self.service_id!r})"
            )

    @property
    def target_id(self) -> str:
        """Entity this step references — Operation entity_id or Service entity_id."""
        return self.operation_id if self.operation_id is not None else self.service_id  # type: ignore[return-value]

    @property
    def targets_service(self) -> bool:
        return self.service_id is not None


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
class Topology:
    """Services + Operations + Calls + (optional) Business Transactions.

    Datasets without BTs simply carry an empty `business_transactions` dict; the
    BT-related helpers degrade gracefully.
    """
    services: List[Service]
    calls: List[Call]
    business_transactions: Dict[str, BusinessTransaction] = field(default_factory=dict)

    def __post_init__(self):
        self._svc_by_id: Dict[str, Service] = {s.entity_id: s for s in self.services}
        self._op_by_id: Dict[str, Operation] = {}
        self._op_to_svc: Dict[str, str] = {}
        for s in self.services:
            for op in s.operations:
                self._op_by_id[op.entity_id] = op
                self._op_to_svc[op.entity_id] = s.entity_id

    # ----- entity_id-based lookups -----
    def service(self, entity_id: str) -> Optional[Service]:
        return self._svc_by_id.get(entity_id)

    def operation(self, entity_id: str) -> Optional[Operation]:
        return self._op_by_id.get(entity_id)

    def service_of(self, operation_entity_id: str) -> Optional[str]:
        """Service entity_id that owns the given operation, or None."""
        return self._op_to_svc.get(operation_entity_id)

    def operation_label(self, operation_entity_id: str) -> str:
        """Personal name of an operation (e.g. 'server.GetCart'); fallback to entity_id."""
        op = self._op_by_id.get(operation_entity_id)
        return op.personal_name if op else operation_entity_id

    def operations_of(self, service_entity_id: str) -> List[Operation]:
        s = self._svc_by_id.get(service_entity_id)
        return list(s.operations) if s else []

    @property
    def service_ids(self) -> List[str]:
        return [s.entity_id for s in self.services]

    @property
    def operation_ids(self) -> List[str]:
        return list(self._op_by_id.keys())

    @property
    def all_entity_ids(self) -> List[str]:
        return self.service_ids + self.operation_ids

    def name_of(self, entity_id: str) -> str:
        """Return personal_name for any entity type (Service, Operation, BT, Step). Never parses entity_id."""
        svc = self._svc_by_id.get(entity_id)
        if svc:
            return svc.personal_name or svc.unique_name or entity_id
        op = self._op_by_id.get(entity_id)
        if op:
            return op.personal_name or op.unique_name or entity_id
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
            svc = s.service_id if s.targets_service else self.service_of(s.operation_id)
            if svc and svc not in seen:
                seen.add(svc)
                out.append(svc)
        return out

    def is_resource_service(self, entity_id: str) -> bool:
        """True iff `entity_id` is a Service that exposes no Operations.

        Resource Services (e.g. archetype `pg`, `redis`, future `topic`) are the
        intended dst of op->service `call` edges and receive containment-equivalent
        treatment in Graph RCA (USE x RED pair compatibility + lambda_perim boost).
        """
        svc = self._svc_by_id.get(entity_id)
        return svc is not None and not svc.operations

    # ----- graph construction -----
    def containment_edges(self) -> List[Tuple[str, str]]:
        """Containment edges: operation entity_id → parent service entity_id."""
        return [(op_eid, svc_eid) for op_eid, svc_eid in self._op_to_svc.items()]

    def to_digraph(self, include_containment: bool = True) -> nx.DiGraph:
        g = nx.DiGraph()
        g.add_nodes_from(self.all_entity_ids)
        g.add_edges_from((c.from_id, c.to_id) for c in self.calls)
        if include_containment:
            g.add_edges_from(self.containment_edges())
        return g

    @staticmethod
    def bt_node_id(bt_entity_id: str) -> str:
        return f"bt:{bt_entity_id}"

    @staticmethod
    def step_node_id(bt_entity_id: str, step_entity_id: str) -> str:
        return f"bt:{bt_entity_id}:{step_entity_id}"

    def to_digraph_with_bt(self, include_containment: bool = True) -> nx.DiGraph:
        g = self.to_digraph(include_containment=include_containment)
        for bt_eid, bt in self.business_transactions.items():
            bt_n = self.bt_node_id(bt_eid)
            g.add_node(bt_n, kind="bt", bt_id=bt_eid)
            for sid, s in bt.steps.items():
                sn = self.step_node_id(bt_eid, sid)
                g.add_node(sn, kind="step", bt_id=bt_eid, step_id=sid,
                           frequency=s.frequency,
                           operation_id=s.operation_id, service_id=s.service_id,
                           target_id=s.target_id)
                if s.parent_id is None:
                    g.add_edge(bt_n, sn, kind="bt-root")
                else:
                    g.add_edge(self.step_node_id(bt_eid, s.parent_id), sn, kind="step-parent")
                target = s.target_id
                if target in g.nodes:
                    g.add_edge(sn, target,
                               kind="step-service" if s.targets_service else "step-operation")
        return g

    def bt_subgraph(self, bt_id: str, include_services: bool = True) -> nx.DiGraph:
        """Return a subgraph for one BT: BT node + its steps + referenced operations
        (+ their parent services when `include_services` is True)."""
        g = self.to_digraph_with_bt(include_containment=True)
        bt = self.business_transactions[bt_id]
        nodes: Set[str] = {self.bt_node_id(bt_id)}
        for sid, s in bt.steps.items():
            nodes.add(self.step_node_id(bt_id, sid))
            target = s.target_id
            if target in g.nodes:
                nodes.add(target)
                if include_services:
                    svc = s.service_id if s.targets_service else self.service_of(s.operation_id)
                    if svc and svc in g.nodes:
                        nodes.add(svc)
        return g.subgraph(nodes).copy()

    # ----- I/O -----
    @classmethod
    def load(cls, path: Path) -> "Topology":
        with open(path) as f:
            d = yaml.safe_load(f) or {}
        services: List[Service] = []
        for sspec in d.get("services") or []:
            ops: List[Operation] = []
            for ospec in sspec.get("operations") or []:
                ops.append(Operation(
                    entity_id=ospec["entity_id"],
                    unique_name=ospec.get("unique_name", ospec["entity_id"]),
                    personal_name=ospec.get("personal_name", ospec["entity_id"]),
                    operation_kind=OperationKind(ospec["operation_kind"]),
                ))
            services.append(Service(
                entity_id=sspec["entity_id"],
                unique_name=sspec.get("unique_name", sspec["entity_id"]),
                personal_name=sspec.get("personal_name", sspec["entity_id"]),
                archetype=sspec.get("archetype", "microservice"),
                operations=ops,
            ))
        calls: List[Call] = []
        for cspec in d.get("calls") or []:
            calls.append(Call(
                from_id=cspec["from"],
                to_id=cspec["to"],
                type=cspec.get("type", "calls"),
            ))
        bts: Dict[str, BusinessTransaction] = {}
        for spec in d.get("business_transactions") or []:
            bt_eid = spec["entity_id"]
            steps: Dict[str, Step] = {}
            for sspec in spec.get("steps") or []:
                sid = sspec["entity_id"]
                op_target = sspec.get("operation")
                svc_target = sspec.get("service")
                if op_target is None and svc_target is None:
                    raise KeyError(
                        f"step {sid!r} must declare either 'operation' or 'service' target"
                    )
                steps[sid] = Step(
                    entity_id=sid,
                    unique_name=sspec.get("unique_name", sid),
                    personal_name=sspec.get("personal_name", sid),
                    bt_id=bt_eid,
                    parent_id=sspec.get("parent"),
                    operation_id=op_target,
                    service_id=svc_target,
                    frequency=float(sspec.get("frequency", 1.0)),
                )
            # Support both root_step (single) and root_steps (multiple) for backwards compatibility
            root_step_spec = spec.get("root_steps") or spec.get("root_step")
            if isinstance(root_step_spec, list):
                root_step_ids_raw = root_step_spec
            else:
                root_step_ids_raw = [root_step_spec] if root_step_spec else []

            root_step_ids: List[str] = []
            for rid in root_step_ids_raw:
                if rid in steps:
                    root_step_ids.append(rid)
                else:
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
        return cls(services=services, calls=calls, business_transactions=bts)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w") as f:
            yaml.safe_dump(self._to_yaml_dict(), f, sort_keys=False)

    def _to_yaml_dict(self) -> dict:
        out: dict = {
            "services": [
                {
                    "entity_id": s.entity_id,
                    "archetype": s.archetype,
                    "unique_name": s.unique_name,
                    "personal_name": s.personal_name,
                    "operations": [
                        {
                            "entity_id": op.entity_id,
                            "operation_kind": op.operation_kind.value if isinstance(op.operation_kind, OperationKind) else op.operation_kind,
                            "unique_name": op.unique_name,
                            "personal_name": op.personal_name,
                        }
                        for op in s.operations
                    ],
                }
                for s in self.services
            ],
            "calls": [
                {"from": c.from_id, "to": c.to_id, "type": c.type}
                for c in self.calls
            ],
        }
        if self.business_transactions:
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
                            **({"operation": s.operation_id} if s.operation_id is not None else {}),
                            **({"service": s.service_id} if s.service_id is not None else {}),
                            "parent": s.parent_id,
                            "frequency": s.frequency,
                        }
                        for s in bt.steps.values()
                    ],
                }
                for bt in self.business_transactions.values()
            ]
        return out
