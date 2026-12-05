"""Generate step-1.25 database fault datasets.

Topology = basic-correct shape extended with two PostgreSQL databases (`dbA`,
`dbB`) and client-DB operations on microservices `A` and `B`. One topology +
one KMR is reused across three datasets, each carrying a different fault:

* `database-insert-errors` (substep 1) — `B.client.INSERT1_dbB` errors 100%
  in BT1 only; immediate-error latency; DBs stay healthy.
* `database-dbB-down` (substep 2) — `dbB.availability=0`; all dbB-touching
  ops error 100% with fail-fast latency; cascades upstream in both BTs.
* `database-overload` (substep 2) — `dbA.cpu=0.95`; SELECT_dbA latency 10x;
  parent A.server1/A.server2 latency inherits the elevation; no errors.

Locked design — see `plan/step.1.25.database-samples.md` "Design decisions".

Run: python code/rca/engine/utils/gen-database-datasets.py [dataset-name]
     (no arg → emits all three)
"""
from __future__ import annotations

import math
import random
import sys
from pathlib import Path
from typing import List, Optional, Tuple

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dto.topology import Topology, Service, Operation, Call, BusinessTransaction, Step
from dto.kmr import MetricDefinition, EntityType, OperationKind, MetricType, save_kmr
from dto.anomaly import AnomalyEvent, Lifecycle, save_anomaly_events

SAMPLE_DATA: Path = PROJECT_ROOT / "data" / "sample-data"
NAMESPACE: str = "basic"
SEED: int = 12525

# --- time grid: 30 min, one sample per 30 s, incident at the 15-min mark ---
START: int = 1700000000
INTERVAL: int = 30
N: int = 61
INCIDENT_IDX: int = 30
TIMES: List[int] = [START + i * INTERVAL for i in range(N)]
INCIDENT_TIME: int = TIMES[INCIDENT_IDX]

# --- baseline workload (mean-reverting OU; CVs aligned with basic-correct) ---
OU_THETA: float = 0.25
RATE_MU: dict[str, float] = {"bt1": 40.0, "bt2": 25.0}
RATE_CV: float = 0.08
LAT_BASELINE: float = 0.003           # generic op latency baseline (s)
LAT_DB_CLIENT: float = 0.0015         # client-DB op latency baseline (s)
LAT_CV: float = 0.08
P90_RATIO: float = 1.6
P90_CV: float = 0.06

DB_CPU_MU: float = 0.30               # 0..1 fraction (per D6)
DB_CPU_CV: float = 0.10

FLOOR: float = 0.05
FAULT_SCORE: float = 0.88
AVAIL_SCORE: float = 0.9

ERR_FAULT: float = 1.0                # 100% per D7 (immediate error)
LAT_FAIL_FAST: float = 0.0005         # collapsed latency on fail-fast path (database-dbB-down)
DB_OVERLOAD_CPU: float = 0.95         # cpu fraction on dbA during overload
LAT_OVERLOAD_MULT: float = 10.0       # latency multiplier on dbA-path ops during overload

# --- topology spec ---
SERVICES: Tuple[str, ...] = ("A", "B")
DBS: Tuple[str, ...] = ("dbA", "dbB")

# Operation set per microservice. Each entry: (kind, name).
OPS_BY_SVC: dict[str, List[Tuple[OperationKind, str]]] = {
    "A": [
        (OperationKind.SERVER, "server1"),
        (OperationKind.SERVER, "server2"),
        (OperationKind.CLIENT, "client1"),
        (OperationKind.CLIENT, "client2"),
        (OperationKind.CLIENT, "SELECT_dbA"),
    ],
    "B": [
        (OperationKind.SERVER, "server1"),
        (OperationKind.SERVER, "server2"),
        (OperationKind.CLIENT, "client1"),
        (OperationKind.CLIENT, "client2"),
        (OperationKind.CLIENT, "SELECT_dbB"),
        (OperationKind.CLIENT, "INSERT1_dbB"),
        (OperationKind.CLIENT, "INSERT2_dbB"),
    ],
}

# DB target for each DB-client op (used both for topology calls and step trees).
DB_TARGET_BY_OP: dict[Tuple[str, OperationKind, str], str] = {
    ("A", OperationKind.CLIENT, "SELECT_dbA"): "dbA",
    ("B", OperationKind.CLIENT, "SELECT_dbB"): "dbB",
    ("B", OperationKind.CLIENT, "INSERT1_dbB"): "dbB",
    ("B", OperationKind.CLIENT, "INSERT2_dbB"): "dbB",
}

# Topology call edges (caller op → callee op | DB-client op → DB Service).
CALLS_OP_OP: List[Tuple[str, OperationKind, str, str, OperationKind, str]] = [
    # microservice chain (kept from basic-correct)
    ("A", OperationKind.CLIENT, "client1", "B", OperationKind.SERVER, "server1"),
    ("A", OperationKind.CLIENT, "client2", "B", OperationKind.SERVER, "server2"),
    # server → its sibling clients (BT1)
    ("A", OperationKind.SERVER, "server1", "A", OperationKind.CLIENT, "SELECT_dbA"),
    ("A", OperationKind.SERVER, "server1", "A", OperationKind.CLIENT, "client1"),
    ("B", OperationKind.SERVER, "server1", "B", OperationKind.CLIENT, "SELECT_dbB"),
    ("B", OperationKind.SERVER, "server1", "B", OperationKind.CLIENT, "INSERT1_dbB"),
    ("B", OperationKind.SERVER, "server1", "B", OperationKind.CLIENT, "client1"),
    # server → its sibling clients (BT2)
    ("A", OperationKind.SERVER, "server2", "A", OperationKind.CLIENT, "SELECT_dbA"),
    ("A", OperationKind.SERVER, "server2", "A", OperationKind.CLIENT, "client2"),
    ("B", OperationKind.SERVER, "server2", "B", OperationKind.CLIENT, "SELECT_dbB"),
    ("B", OperationKind.SERVER, "server2", "B", OperationKind.CLIENT, "INSERT2_dbB"),
    ("B", OperationKind.SERVER, "server2", "B", OperationKind.CLIENT, "client2"),
]

# BT call trees: (svc, kind, op_name, [children]). A DB-client op gets an
# implicit service-targeting leaf step appended at tree-build time.
BTSpec = Tuple[str, OperationKind, str, list]

BT_TREES: dict[str, BTSpec] = {
    "bt1": ("A", OperationKind.SERVER, "server1", [
        ("A", OperationKind.CLIENT, "SELECT_dbA", []),
        ("A", OperationKind.CLIENT, "client1", [
            ("B", OperationKind.SERVER, "server1", [
                ("B", OperationKind.CLIENT, "SELECT_dbB", []),
                ("B", OperationKind.CLIENT, "INSERT1_dbB", []),
                ("B", OperationKind.CLIENT, "client1", []),
            ]),
        ]),
    ]),
    "bt2": ("A", OperationKind.SERVER, "server2", [
        ("A", OperationKind.CLIENT, "SELECT_dbA", []),
        ("A", OperationKind.CLIENT, "client2", [
            ("B", OperationKind.SERVER, "server2", [
                ("B", OperationKind.CLIENT, "SELECT_dbB", []),
                ("B", OperationKind.CLIENT, "INSERT2_dbB", []),
                ("B", OperationKind.CLIENT, "client2", []),
            ]),
        ]),
    ]),
}


# --- entity_id helpers ---
def svc_microservice_eid(svc: str) -> str:
    return f"service.microservice.{NAMESPACE}.{svc}"


def svc_pg_eid(db: str) -> str:
    return f"service.pg.{db}"


def op_eid(svc: str, kind: OperationKind, name: str) -> str:
    return f"operation.microservice.{NAMESPACE}.{svc}.{kind.value}.{name}"


def bt_eid(bt: str) -> str:
    return f"business_transaction.{bt}"


def step_eid_op(bt: str, svc: str, kind: OperationKind, name: str) -> str:
    return f"transaction_step.{bt}." + op_eid(svc, kind, name)[len("operation."):]


def step_eid_svc(bt: str, parent_step_eid: str, db: str) -> str:
    parent_local: str = parent_step_eid[len(f"transaction_step.{bt}."):]
    return f"transaction_step.{bt}.{parent_local}.pg.{db}"


def db_for_op(svc: str, kind: OperationKind, name: str) -> Optional[str]:
    return DB_TARGET_BY_OP.get((svc, kind, name))


# --- topology builder ---
def build_topology() -> Topology:
    services: List[Service] = []
    for svc in SERVICES:
        ops: List[Operation] = [
            Operation(
                entity_id=op_eid(svc, k, n),
                unique_name=op_eid(svc, k, n),
                personal_name=f"{k.value}.{n}",
                operation_kind=k,
            )
            for k, n in OPS_BY_SVC[svc]
        ]
        services.append(Service(
            entity_id=svc_microservice_eid(svc),
            unique_name=svc_microservice_eid(svc),
            personal_name=svc,
            archetype="microservice",
            operations=ops,
        ))
    for db in DBS:
        services.append(Service(
            entity_id=svc_pg_eid(db),
            unique_name=svc_pg_eid(db),
            personal_name=db,
            archetype="pg",                  # D1: pg + synthetic identity
            operations=[],                   # resource Service — no operations
        ))

    calls: List[Call] = []
    for ssvc, sk, sn, tsvc, tk, tn in CALLS_OP_OP:
        calls.append(Call(from_id=op_eid(ssvc, sk, sn), to_id=op_eid(tsvc, tk, tn)))
    for (ssvc, sk, sn), db in DB_TARGET_BY_OP.items():
        calls.append(Call(from_id=op_eid(ssvc, sk, sn), to_id=svc_pg_eid(db)))

    bts: dict[str, BusinessTransaction] = {}
    for bt, tree in BT_TREES.items():
        beid: str = bt_eid(bt)
        steps: dict[str, Step] = {}
        counter: List[int] = [0]
        roots: List[str] = []

        def add_step(node: BTSpec, parent_id: Optional[str]) -> str:
            ssvc, sk, sn, kids = node
            seid: str = step_eid_op(bt, ssvc, sk, sn)
            counter[0] += 1
            steps[seid] = Step(
                entity_id=seid,
                unique_name=seid,
                personal_name=f"S{counter[0]}",
                bt_id=beid,
                parent_id=parent_id,
                operation_id=op_eid(ssvc, sk, sn),
            )
            db: Optional[str] = db_for_op(ssvc, sk, sn)
            if db is not None:
                db_seid: str = step_eid_svc(bt, seid, db)
                counter[0] += 1
                steps[db_seid] = Step(
                    entity_id=db_seid,
                    unique_name=db_seid,
                    personal_name=f"S{counter[0]}",
                    bt_id=beid,
                    parent_id=seid,
                    service_id=svc_pg_eid(db),
                )
            for kid in kids:
                add_step(kid, seid)
            return seid

        roots.append(add_step(tree, None))
        bts[beid] = BusinessTransaction(
            entity_id=beid, unique_name=beid, personal_name=bt,
            root_step_ids=roots, steps=steps,
        )
    return Topology(services=services, calls=calls, business_transactions=bts)


# --- metric definitions ---
RED: Tuple[MetricType, ...] = (
    MetricType.RATE, MetricType.ERROR, MetricType.LATENCY_50, MetricType.LATENCY_90,
)


def build_metrics(topology: Topology) -> List[dict]:
    """One record per metric: KMR fields + tags used by the fault model."""
    metrics: List[dict] = []
    # microservice availability (per basic-correct convention).
    for svc in SERVICES:
        eid: str = svc_microservice_eid(svc)
        metrics.append(dict(
            metric_id=f"{eid}.{MetricType.AVAILABILITY.value}", entity_id=eid,
            entity_type=EntityType.SERVICE, operation_kind=None,
            metric_type=MetricType.AVAILABILITY, bt_id=None, step_id=None,
            file_name=f"{svc}.availability.csv",
            kind="svc_avail", svc=svc, bt=None, op_kind=None, op_name=None, db=None,
        ))
    # DB USE metrics: cpu (0..1 fraction) + availability (0/1). Per D6.
    for db in DBS:
        eid = svc_pg_eid(db)
        metrics.append(dict(
            metric_id=f"{eid}.{MetricType.CPU.value}", entity_id=eid,
            entity_type=EntityType.SERVICE, operation_kind=None,
            metric_type=MetricType.CPU, bt_id=None, step_id=None,
            file_name=f"db.{db}.cpu.csv",
            kind="db_cpu", svc=None, bt=None, op_kind=None, op_name=None, db=db,
        ))
        metrics.append(dict(
            metric_id=f"{eid}.{MetricType.AVAILABILITY.value}", entity_id=eid,
            entity_type=EntityType.SERVICE, operation_kind=None,
            metric_type=MetricType.AVAILABILITY, bt_id=None, step_id=None,
            file_name=f"db.{db}.availability.csv",
            kind="db_avail", svc=None, bt=None, op_kind=None, op_name=None, db=db,
        ))
    # Per-BT-step RED for op-targeting steps only (D4: no per-BT metrics on DB steps).
    for beid, bt in topology.business_transactions.items():
        bt_short: str = bt.personal_name
        for sid, step in bt.steps.items():
            if step.targets_service:
                continue
            oeid: str = step.operation_id  # type: ignore[assignment]
            op = topology.operation(oeid)
            svc_full = topology.service_of(oeid)
            svc_short = topology.name_of(svc_full)
            op_kind = op.operation_kind
            op_name = op.personal_name.split(".", 1)[-1]
            for mt in RED:
                fname = f"{bt_short}.{step.personal_name}.{svc_short}.{op_kind.value}.{op_name}.{mt.value}.csv"
                metrics.append(dict(
                    metric_id=f"{oeid}.{beid}.{sid}.{mt.value}", entity_id=oeid,
                    entity_type=EntityType.OPERATION,
                    operation_kind=op_kind,
                    metric_type=mt, bt_id=beid, step_id=sid,
                    file_name=fname,
                    kind="bt_red", svc=svc_short, bt=bt_short,
                    op_kind=op_kind, op_name=op_name,
                    db=DB_TARGET_BY_OP.get((svc_short, op_kind, op_name)),
                ))
    return metrics


# --- baseline synthesis (OU process) ---
def ou(rng: random.Random, mu: float, std: float, n: int,
       floor: Optional[float] = None) -> List[float]:
    sigma: float = std * math.sqrt(2 * OU_THETA - OU_THETA * OU_THETA)
    x: float = mu
    out: List[float] = []
    for _ in range(n):
        x += OU_THETA * (mu - x) + rng.gauss(0.0, sigma)
        if floor is not None and x < floor:
            x = floor
        out.append(x)
    return out


def baseline_series(m: dict, rng: random.Random) -> List:
    mt = m["metric_type"]
    if mt is MetricType.AVAILABILITY:
        return [1] * N
    if mt is MetricType.CPU:
        return [round(v, 4) for v in ou(rng, DB_CPU_MU, DB_CPU_MU * DB_CPU_CV, N, floor=0.0)]
    bt = m["bt"]
    if mt is MetricType.RATE:
        return [round(v, 3) for v in ou(rng, RATE_MU[bt], RATE_MU[bt] * RATE_CV, N)]
    if mt is MetricType.ERROR:
        return [0.0] * N
    # latency: lower baseline for DB-client ops, generic baseline otherwise
    lat_mu: float = LAT_DB_CLIENT if m["db"] is not None else LAT_BASELINE
    series: List[float] = ou(rng, lat_mu, lat_mu * LAT_CV, N)
    if mt is MetricType.LATENCY_50:
        return [round(v, 6) for v in series]
    ratio: List[float] = ou(rng, P90_RATIO, P90_RATIO * P90_CV, N, floor=1.05)
    return [round(series[i] * ratio[i], 6) for i in range(N)]


# ============================================================================
# Per-dataset fault models. Each returns (value, probe, onset_idx | None) for
# one metric. All baselines are produced upstream by `baseline_series`.
# ============================================================================

# --- database-insert-errors (D7) ---
# Failing chain in BT1: A.server1 -> A.client1 -> B.server1 -> B.client.INSERT1_dbB.
# Only ERROR rises (immediate-error -> no latency change). DBs stay healthy.
INSERT_ERRORS_STEPS: set[str] = {
    step_eid_op("bt1", "A", OperationKind.SERVER, "server1"),
    step_eid_op("bt1", "A", OperationKind.CLIENT, "client1"),
    step_eid_op("bt1", "B", OperationKind.SERVER, "server1"),
    step_eid_op("bt1", "B", OperationKind.CLIENT, "INSERT1_dbB"),
}


def fault_insert_errors(m: dict, base: List) -> Tuple[List, List, Optional[int]]:
    val: List = list(base)
    prb: List = [FLOOR] * N
    if m["kind"] != "bt_red":
        return val, prb, None
    if m["metric_type"] is not MetricType.ERROR:
        return val, prb, None
    if m["step_id"] not in INSERT_ERRORS_STEPS:
        return val, prb, None
    for i in range(INCIDENT_IDX, N):
        val[i], prb[i] = ERR_FAULT, FAULT_SCORE
    return val, prb, INCIDENT_IDX


# --- database-dbB-down ---
# dbB.availability drops to 0; every op touching dbB errors 100% with collapsed
# (fail-fast) latency, cascading upstream through both BTs.
# Failing path BT1: A.server1 -> A.client1 -> B.server1 -> {SELECT_dbB, INSERT1_dbB}
# Failing path BT2: A.server2 -> A.client2 -> B.server2 -> {SELECT_dbB, INSERT2_dbB}
# Unaffected: B.client1, B.client2 (siblings, skipped after B.server* error),
# A.client.SELECT_dbA (uses dbA), dbA.* metrics.
DBB_DOWN_STEPS: set[str] = {
    # BT1
    step_eid_op("bt1", "A", OperationKind.SERVER, "server1"),
    step_eid_op("bt1", "A", OperationKind.CLIENT, "client1"),
    step_eid_op("bt1", "B", OperationKind.SERVER, "server1"),
    step_eid_op("bt1", "B", OperationKind.CLIENT, "SELECT_dbB"),
    step_eid_op("bt1", "B", OperationKind.CLIENT, "INSERT1_dbB"),
    # BT2
    step_eid_op("bt2", "A", OperationKind.SERVER, "server2"),
    step_eid_op("bt2", "A", OperationKind.CLIENT, "client2"),
    step_eid_op("bt2", "B", OperationKind.SERVER, "server2"),
    step_eid_op("bt2", "B", OperationKind.CLIENT, "SELECT_dbB"),
    step_eid_op("bt2", "B", OperationKind.CLIENT, "INSERT2_dbB"),
}


def fault_dbB_down(m: dict, base: List) -> Tuple[List, List, Optional[int]]:
    val: List = list(base)
    prb: List = [FLOOR] * N
    onset: Optional[int] = None
    mt = m["metric_type"]
    # 1. dbB.availability -> 0
    if m["kind"] == "db_avail" and m["db"] == "dbB":
        for i in range(INCIDENT_IDX, N):
            val[i], prb[i] = 0, AVAIL_SCORE
        return val, prb, INCIDENT_IDX
    # 2. Per-step RED on failing chain
    if m["kind"] == "bt_red" and m["step_id"] in DBB_DOWN_STEPS:
        if mt is MetricType.ERROR:
            for i in range(INCIDENT_IDX, N):
                val[i], prb[i] = ERR_FAULT, FAULT_SCORE
            onset = INCIDENT_IDX
        elif mt in (MetricType.LATENCY_50, MetricType.LATENCY_90):
            # fail-fast: latency collapses to LAT_FAIL_FAST. Probe score
            # tracks the latency drop as an anomaly too — it's an unexpected
            # negative deviation from baseline.
            ratio = 1.0 if mt is MetricType.LATENCY_50 else P90_RATIO
            for i in range(INCIDENT_IDX, N):
                val[i] = round(LAT_FAIL_FAST * ratio, 6)
                prb[i] = FAULT_SCORE
            onset = INCIDENT_IDX
    return val, prb, onset


# --- database-overload ---
# dbA.cpu ramps to DB_OVERLOAD_CPU (0.95); A.client.SELECT_dbA latency-50/90
# multiplied by LAT_OVERLOAD_MULT; parent A.server1 (BT1) and A.server2 (BT2)
# inherit the elevated latency (their SELECT_dbA child dominates). No errors.
OVERLOAD_LAT_STEPS: set[str] = {
    step_eid_op("bt1", "A", OperationKind.SERVER, "server1"),
    step_eid_op("bt1", "A", OperationKind.CLIENT, "SELECT_dbA"),
    step_eid_op("bt2", "A", OperationKind.SERVER, "server2"),
    step_eid_op("bt2", "A", OperationKind.CLIENT, "SELECT_dbA"),
}


def fault_overload(m: dict, base: List) -> Tuple[List, List, Optional[int]]:
    val: List = list(base)
    prb: List = [FLOOR] * N
    onset: Optional[int] = None
    mt = m["metric_type"]
    # 1. dbA.cpu -> 0.95 fraction
    if m["kind"] == "db_cpu" and m["db"] == "dbA":
        for i in range(INCIDENT_IDX, N):
            val[i] = round(DB_OVERLOAD_CPU, 4)
            prb[i] = FAULT_SCORE
        return val, prb, INCIDENT_IDX
    # 2. latency 10x on dbA-path steps (SELECT_dbA + its parent A.server*)
    if (m["kind"] == "bt_red" and m["step_id"] in OVERLOAD_LAT_STEPS
            and mt in (MetricType.LATENCY_50, MetricType.LATENCY_90)):
        for i in range(INCIDENT_IDX, N):
            val[i] = round(float(base[i]) * LAT_OVERLOAD_MULT, 6)
            prb[i] = FAULT_SCORE
        onset = INCIDENT_IDX
    return val, prb, onset


# ============================================================================
# --- database-rate / database-overflow / database-error-and-latency-relation ---
# step.1.26 Substep 2.
# ============================================================================
RATE_SURGE_MULT: float = 5.0           # rate × 5 from incident onwards
DBB_LOAD_CPU: float = 0.60             # dbB cpu under modest load
DBA_LAT_MULT_RATE: float = 5.0         # dbA-path latency multiplier under rate surge
DBB_LAT_MULT_RATE: float = 2.0         # dbB-path latency multiplier under rate surge
OVERFLOW_RAMP_SAMPLES: int = 6         # 3 min at 30 s/sample
OVERFLOW_ERROR_OFFSET: int = 6         # errors begin 3 min after rate surge
DBA_LAT_MULT_OVERFLOW: float = 10.0    # peak dbA-path latency multiplier
DBA_ERROR_RATE_OVERFLOW: float = 0.30  # queue-overflow error rate on dbA-path

# Steps whose latency is dominated by the dbA call (server parents + SELECT_dbA).
RATE_LAT_DBA_STEPS: set[str] = {
    step_eid_op("bt1", "A", OperationKind.SERVER, "server1"),
    step_eid_op("bt1", "A", OperationKind.CLIENT, "SELECT_dbA"),
    step_eid_op("bt2", "A", OperationKind.SERVER, "server2"),
    step_eid_op("bt2", "A", OperationKind.CLIENT, "SELECT_dbA"),
}

# Steps whose latency is dominated by dbB calls.
RATE_LAT_DBB_STEPS: set[str] = {
    step_eid_op("bt1", "B", OperationKind.SERVER, "server1"),
    step_eid_op("bt1", "B", OperationKind.CLIENT, "SELECT_dbB"),
    step_eid_op("bt1", "B", OperationKind.CLIENT, "INSERT1_dbB"),
    step_eid_op("bt2", "B", OperationKind.SERVER, "server2"),
    step_eid_op("bt2", "B", OperationKind.CLIENT, "SELECT_dbB"),
    step_eid_op("bt2", "B", OperationKind.CLIENT, "INSERT2_dbB"),
}

# Steps that fail in database-error-and-latency-relation (errors fire, latency collapses).
ERR_LAT_FAILING_STEPS: set[str] = {
    step_eid_op("bt1", "A", OperationKind.SERVER, "server1"),
    step_eid_op("bt1", "A", OperationKind.CLIENT, "SELECT_dbA"),
    step_eid_op("bt2", "A", OperationKind.SERVER, "server2"),
    step_eid_op("bt2", "A", OperationKind.CLIENT, "SELECT_dbA"),
}

# Steps downstream of the failure point — they do not execute, rate drops to 0.
ERR_LAT_SKIPPED_STEPS: set[str] = {
    # BT1 — after SELECT_dbA fails, A.server1 aborts; A.client.client1 and the
    # whole B-chain never run.
    step_eid_op("bt1", "A", OperationKind.CLIENT, "client1"),
    step_eid_op("bt1", "B", OperationKind.SERVER, "server1"),
    step_eid_op("bt1", "B", OperationKind.CLIENT, "SELECT_dbB"),
    step_eid_op("bt1", "B", OperationKind.CLIENT, "INSERT1_dbB"),
    step_eid_op("bt1", "B", OperationKind.CLIENT, "client1"),
    # BT2 — symmetric.
    step_eid_op("bt2", "A", OperationKind.CLIENT, "client2"),
    step_eid_op("bt2", "B", OperationKind.SERVER, "server2"),
    step_eid_op("bt2", "B", OperationKind.CLIENT, "SELECT_dbB"),
    step_eid_op("bt2", "B", OperationKind.CLIENT, "INSERT2_dbB"),
    step_eid_op("bt2", "B", OperationKind.CLIENT, "client2"),
}


def fault_rate(m: dict, base: List) -> Tuple[List, List, Optional[int]]:
    """database-rate: 5× rate surge → dbA saturated + 5× latency; dbB-path 2× latency.

    Only dbA saturates. dbB.cpu stays at baseline (no anomaly) — the rate
    surge does not push dbB into saturation. dbB-path latency rises modestly
    (rate-driven), but D2 residualization collapses it to ≈ 0.
    """
    val: List = list(base)
    prb: List = [FLOOR] * N
    onset: Optional[int] = None
    mt = m["metric_type"]
    if m["kind"] == "db_cpu" and m["db"] == "dbA":
        for i in range(INCIDENT_IDX, N):
            val[i] = round(DB_OVERLOAD_CPU, 4)
            prb[i] = FAULT_SCORE
        return val, prb, INCIDENT_IDX
    # dbB.cpu — keep OU baseline; no override, no anomaly.
    if m["kind"] != "bt_red":
        return val, prb, None
    if mt is MetricType.RATE:
        for i in range(INCIDENT_IDX, N):
            val[i] = round(float(base[i]) * RATE_SURGE_MULT, 3)
            prb[i] = FAULT_SCORE
        onset = INCIDENT_IDX
    elif mt in (MetricType.LATENCY_50, MetricType.LATENCY_90):
        # dbA-path latency: large rise (anomalous, fires probe).
        if m["step_id"] in RATE_LAT_DBA_STEPS:
            for i in range(INCIDENT_IDX, N):
                val[i] = round(float(base[i]) * DBA_LAT_MULT_RATE, 6)
                prb[i] = FAULT_SCORE
            onset = INCIDENT_IDX
        # dbB-path latency: smaller rise (within normal noise; no probe fires).
        elif m["step_id"] in RATE_LAT_DBB_STEPS:
            for i in range(INCIDENT_IDX, N):
                val[i] = round(float(base[i]) * DBB_LAT_MULT_RATE, 6)
    return val, prb, onset


def fault_overflow(m: dict, base: List) -> Tuple[List, List, Optional[int]]:
    """database-overflow: 5× rate surge, dbA cpu + latency ramp slowly; errors start after 3 min."""
    val: List = list(base)
    prb: List = [FLOOR] * N
    onset: Optional[int] = None
    mt = m["metric_type"]
    error_onset: int = INCIDENT_IDX + OVERFLOW_ERROR_OFFSET

    if m["kind"] == "db_cpu" and m["db"] == "dbA":
        for i in range(OVERFLOW_RAMP_SAMPLES):
            ramp_val: float = DB_CPU_MU + (DB_OVERLOAD_CPU - DB_CPU_MU) * (i + 1) / OVERFLOW_RAMP_SAMPLES
            val[INCIDENT_IDX + i] = round(ramp_val, 4)
        for i in range(INCIDENT_IDX + OVERFLOW_RAMP_SAMPLES, N):
            val[i] = round(DB_OVERLOAD_CPU, 4)
        for i in range(INCIDENT_IDX + 2, N):
            prb[i] = FAULT_SCORE
        return val, prb, INCIDENT_IDX + 2

    # dbB.cpu — keep OU baseline; no override, no anomaly.

    if m["kind"] != "bt_red":
        return val, prb, None

    if mt is MetricType.RATE:
        for i in range(INCIDENT_IDX, N):
            val[i] = round(float(base[i]) * RATE_SURGE_MULT, 3)
            prb[i] = FAULT_SCORE
        onset = INCIDENT_IDX
    elif mt in (MetricType.LATENCY_50, MetricType.LATENCY_90):
        if m["step_id"] in RATE_LAT_DBA_STEPS:
            for i in range(OVERFLOW_RAMP_SAMPLES):
                mult = 1.0 + (DBA_LAT_MULT_OVERFLOW - 1.0) * (i + 1) / OVERFLOW_RAMP_SAMPLES
                val[INCIDENT_IDX + i] = round(float(base[INCIDENT_IDX + i]) * mult, 6)
            for i in range(INCIDENT_IDX + OVERFLOW_RAMP_SAMPLES, N):
                val[i] = round(float(base[i]) * DBA_LAT_MULT_OVERFLOW, 6)
            for i in range(INCIDENT_IDX + 2, N):
                prb[i] = FAULT_SCORE
            onset = INCIDENT_IDX + 2
        elif m["step_id"] in RATE_LAT_DBB_STEPS:
            for i in range(INCIDENT_IDX, N):
                val[i] = round(float(base[i]) * DBB_LAT_MULT_RATE, 6)
                prb[i] = FAULT_SCORE
            onset = INCIDENT_IDX
    elif mt is MetricType.ERROR:
        if m["step_id"] in RATE_LAT_DBA_STEPS:
            for i in range(error_onset, N):
                val[i] = DBA_ERROR_RATE_OVERFLOW
                prb[i] = FAULT_SCORE
            onset = error_onset
    return val, prb, onset


def fault_err_lat(m: dict, base: List) -> Tuple[List, List, Optional[int]]:
    """database-error-and-latency-relation: dbA returns 100% errors immediately (fail-fast); BT chain aborts."""
    val: List = list(base)
    prb: List = [FLOOR] * N
    onset: Optional[int] = None
    mt = m["metric_type"]

    if m["kind"] != "bt_red":
        return val, prb, None

    if m["step_id"] in ERR_LAT_FAILING_STEPS:
        if mt is MetricType.ERROR:
            for i in range(INCIDENT_IDX, N):
                val[i], prb[i] = ERR_FAULT, FAULT_SCORE
            onset = INCIDENT_IDX
        elif mt in (MetricType.LATENCY_50, MetricType.LATENCY_90):
            ratio: float = 1.0 if mt is MetricType.LATENCY_50 else P90_RATIO
            for i in range(INCIDENT_IDX, N):
                val[i] = round(LAT_FAIL_FAST * ratio, 6)
                prb[i] = FAULT_SCORE
            onset = INCIDENT_IDX
    elif m["step_id"] in ERR_LAT_SKIPPED_STEPS:
        if mt is MetricType.RATE:
            for i in range(INCIDENT_IDX, N):
                val[i] = 0.0
                prb[i] = FAULT_SCORE
            onset = INCIDENT_IDX
        elif mt in (MetricType.LATENCY_50, MetricType.LATENCY_90):
            for i in range(INCIDENT_IDX, N):
                val[i] = None
        elif mt is MetricType.ERROR:
            for i in range(INCIDENT_IDX, N):
                val[i] = 0.0
    return val, prb, onset


# --- dataset registry: name -> (fault fn, rca-block fn, description) ---
def _rca_insert_errors(metrics: List[dict]) -> dict:
    svc_id: str = svc_microservice_eid("B")
    op_id: str = op_eid("B", OperationKind.CLIENT, "INSERT1_dbB")
    metric_id: str = next(
        m["metric_id"] for m in metrics
        if m["entity_id"] == op_id and m["bt"] == "bt1" and m["metric_type"] is MetricType.ERROR
    )
    return {"service_id": svc_id, "operation_id": op_id, "metric_id": metric_id}


def _rca_dbB_down(metrics: List[dict]) -> dict:
    svc_id: str = svc_pg_eid("dbB")
    metric_id: str = f"{svc_id}.{MetricType.AVAILABILITY.value}"
    return {"service_id": svc_id, "operation_id": None, "metric_id": metric_id}


def _rca_overload(metrics: List[dict]) -> dict:
    svc_id: str = svc_pg_eid("dbA")
    metric_id: str = f"{svc_id}.{MetricType.CPU.value}"
    return {"service_id": svc_id, "operation_id": None, "metric_id": metric_id}


def _rca_rate(metrics: List[dict]) -> dict:
    svc_id: str = svc_pg_eid("dbA")
    metric_id: str = f"{svc_id}.{MetricType.CPU.value}"
    return {"service_id": svc_id, "operation_id": None, "metric_id": metric_id}


def _rca_overflow(metrics: List[dict]) -> dict:
    svc_id: str = svc_pg_eid("dbA")
    metric_id: str = f"{svc_id}.{MetricType.CPU.value}"
    return {"service_id": svc_id, "operation_id": None, "metric_id": metric_id}


def _rca_err_lat(metrics: List[dict]) -> dict:
    op_id: str = op_eid("A", OperationKind.CLIENT, "SELECT_dbA")
    svc_id: str = svc_microservice_eid("A")
    metric_id: str = next(
        m["metric_id"] for m in metrics
        if m["entity_id"] == op_id and m["bt"] == "bt1" and m["metric_type"] is MetricType.ERROR
    )
    return {"service_id": svc_id, "operation_id": op_id, "metric_id": metric_id}


DATASETS_REGISTRY: dict = {
    "database-insert-errors": dict(
        fault=fault_insert_errors,
        rca=_rca_insert_errors,
        description=(
            "B.client.INSERT1_dbB errors at 100% from first_incident_time; failure "
            "propagates upstream through BT1 (B.server1 -> A.client1 -> A.server1). "
            "BT2 (uses INSERT2_dbB) stays clean. DBs (dbA, dbB) remain healthy."
        ),
    ),
    "database-dbB-down": dict(
        fault=fault_dbB_down,
        rca=_rca_dbB_down,
        description=(
            "dbB.availability drops to 0 at first_incident_time. Every op touching "
            "dbB errors 100% with fail-fast latency (collapsed to ~0.5 ms) and "
            "propagates upstream through both BTs (B.server* -> A.client* -> A.server*). "
            "dbA-path ops (A.client.SELECT_dbA) and B.client1/B.client2 stay clean."
        ),
    ),
    "database-overload": dict(
        fault=fault_overload,
        rca=_rca_overload,
        description=(
            "dbA.cpu rises to 95% at first_incident_time. A.client.SELECT_dbA "
            "latency increases 10x in both BTs, and the parent A.server1 (BT1) / "
            "A.server2 (BT2) inherit the elevated latency. No errors. dbB-path "
            "ops and the B/B.* chain remain unaffected."
        ),
    ),
    "database-rate": dict(
        fault=fault_rate,
        rca=_rca_rate,
        description=(
            "Workload surges 5x on every operation at first_incident_time. dbA.cpu "
            "saturates (0.95) and dbA-path latency (A.client.SELECT_dbA + the parent "
            "A.server*) rises 5x; dbB.cpu rises to a modest 0.60 (loaded, NOT "
            "anomalous) and dbB-path latency rises 2x. No errors. Root cause: "
            "dbA.cpu. Exercises D2 — rate confounds every metric on every step, "
            "but residualization should expose dbA.cpu as the only signal that "
            "exceeds what rate alone predicts."
        ),
    ),
    "database-overflow": dict(
        fault=fault_overflow,
        rca=_rca_overflow,
        description=(
            "Like database-rate, but dbA.cpu and dbA-path latency rise *slowly* over "
            "the first 6 samples (3 min) after the rate surge. After 3 min the "
            "dbA-path operations begin returning ~30% errors as the DB query queue "
            "overflows. dbB.cpu stays at the modest 0.60 (loaded, NOT anomalous); "
            "dbB-path latency rises 2x. Root cause: dbA.cpu — errors are a "
            "downstream consequence."
        ),
    ),
    "database-error-and-latency-relation": dict(
        fault=fault_err_lat,
        rca=_rca_err_lat,
        description=(
            "dbA's table is damaged: 100% of A.client.SELECT_dbA calls return errors "
            "*immediately* (fail-fast — latency drops to ~0.5 ms). Because the SELECT "
            "fails, A.server* aborts the BT; downstream steps (A.client.client*, the "
            "entire B-chain) do not execute and their rate drops to 0. dbA "
            "infrastructure metrics (cpu, availability) stay clean. Root cause: "
            "A.client.SELECT_dbA.error in BT1 — the most-downstream observable failure."
        ),
    ),
}


# --- I/O helpers ---
def make_event(m: dict, onset: int, base: List, value, score: float) -> AnomalyEvent:
    ts: int = TIMES[onset]
    pred: float = float(base[onset - 1]) if onset > 0 else float(base[0])
    upper: float = pred * 1.2 if pred != 0 else 0.1
    lower: float = pred * 0.8
    threshold: float = upper if value >= pred else lower
    ratio: float = (value / threshold) if threshold else 0.0
    return AnomalyEvent(
        id=f"{m['metric_id']}.{ts}", timestamp=ts, lifecycle=Lifecycle.OPEN,
        time_offset=ts - INCIDENT_TIME, entity_id=m["entity_id"],
        entity_type=m["entity_type"].value, metric_type=m["metric_type"].value,
        metric_id=m["metric_id"], value=float(value), prediction=pred,
        upper=float(upper), lower=float(lower), threshold=float(threshold),
        ratio=float(ratio), anomaly_score=score, bt_id=m["bt_id"], step_id=m["step_id"],
    )


def write_csv(path: Path, value_col: str, series: List) -> None:
    lines: List[str] = [f"time,{value_col}"]
    for t, v in zip(TIMES, series, strict=True):
        lines.append(f"{t}," + ("" if v is None else str(v)))
    path.write_text("\n".join(lines) + "\n")


def gen_dataset(name: str, topology: Topology, metrics: List[dict]) -> None:
    spec = DATASETS_REGISTRY[name]
    root: Path = SAMPLE_DATA / name
    for sub in ("topology", "key-metric-registry", "timeseries", "probes", "anomaly_events"):
        (root / sub).mkdir(parents=True, exist_ok=True)

    topology.save(root / "topology" / "topology.yaml")
    save_kmr([
        MetricDefinition(
            metric_id=m["metric_id"], entity_id=m["entity_id"], entity_type=m["entity_type"],
            operation_kind=m["operation_kind"], metric_type=m["metric_type"],
            file_name=m["file_name"],
            business_transaction_id=m["bt_id"], step_id=m["step_id"],
        )
        for m in metrics
    ], root / "key-metric-registry" / "key-metric-registry.csv")

    rng: random.Random = random.Random(SEED)
    events: List[AnomalyEvent] = []
    for m in metrics:
        base: List = baseline_series(m, rng)
        val, prb, onset = spec["fault"](m, base)
        write_csv(root / "timeseries" / m["file_name"], "value", val)
        write_csv(root / "probes" / m["file_name"], "anomaly_score", prb)
        if onset is not None:
            score: float = AVAIL_SCORE if m["metric_type"] is MetricType.AVAILABILITY else FAULT_SCORE
            events.append(make_event(m, onset, base, val[onset], score))

    save_anomaly_events(events, root / "anomaly_events")
    if not events:
        (root / "anomaly_events" / ".gitkeep").write_text("")

    cfg: dict = {
        "sample_interval": {"start_time": START, "end_time": TIMES[-1]},
        "first_incident_time": INCIDENT_TIME,
        "business_transaction_id": "bt1",
        "external_anomalies": True,
        "rca": spec["rca"](metrics),
        "description": spec["description"],
    }
    with open(root / "config.yaml", "w") as f:
        yaml.safe_dump(cfg, f, sort_keys=False)

    print(f"  {name}: {len(metrics)} metrics, {len(events)} anomaly_events")


def main() -> None:
    topology: Topology = build_topology()
    metrics: List[dict] = build_metrics(topology)
    print(f"topology: {len(topology.services)} services, "
          f"{len(topology.operation_ids)} operations, "
          f"{len(topology.business_transactions)} BTs; "
          f"{len(metrics)} metrics")
    names: Tuple[str, ...] = tuple(DATASETS_REGISTRY.keys())
    if len(sys.argv) > 1:
        if sys.argv[1] not in DATASETS_REGISTRY:
            sys.exit(f"unknown dataset {sys.argv[1]!r}; choose from {list(names)}")
        names = (sys.argv[1],)
    for name in names:
        gen_dataset(name, topology, metrics)
    print("done")


if __name__ == "__main__":
    main()
