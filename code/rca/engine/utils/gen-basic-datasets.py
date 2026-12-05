"""Generate the simple step-1.24 tuning datasets.

Emits `basic-correct`, `basic-errors`, `basic-latency`, `basic-outage` and
`basic-lifecycle` under `data/sample-data/`, each conforming to
`data/sample-data/dataset-contract.md`. The datasets share one topology (2 services
A/B, 4 operations each, 2 four-step BTs) and one KMR; they differ only in the
injected fault, the probes and the anomaly_events.

`basic-lifecycle` (step 1.30 G1) is `basic-latency` whose fault recovers
mid-capture: values return to baseline at RECOVERY_IDX and a CLOSE anomaly
event is emitted per faulted metric after CLOSE_CONFIRM consecutive normal
samples. It is the demonstrator for anomaly open/close lifecycle processing.

Baseline workload model (calibrated against the RCAEval re2-tt / re2-ss
datasets — healthy data is noisy but auto-correlated, never periodic):
  * every metric wanders via an Ornstein-Uhlenbeck (mean-reverting) process,
    no sine component;
  * rate is one series per BT, identical across all four steps (a synchronous
    chain processes the same request count at every hop);
  * latency (seconds) is composed leaf -> root: each parent step's latency is
    its child's latency plus an independent positive increment, so an upstream
    operation's latency always contains its callee's;
  * error is 0.0 in healthy data (matches RCAEval baselines).

Run: python code/rca/engine/utils/gen-basic-datasets.py [dataset-name]
"""
from __future__ import annotations

import math
import random
import sys
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dto.topology import Topology, Service, Operation, Call, BusinessTransaction, Step
from dto.kmr import MetricDefinition, EntityType, OperationKind, MetricType, save_kmr
from dto.anomaly import AnomalyEvent, Lifecycle, save_anomaly_events

SAMPLE_DATA: Path = PROJECT_ROOT / "data" / "sample-data"
NAMESPACE = "basic"
SEED = 12402

# --- time grid: 30 min, one sample per 30 s, incident at the 15-min mark ---
START = 1700000000
INTERVAL = 30
N = 61
INCIDENT_IDX = 30
TIMES = [START + i * INTERVAL for i in range(N)]
INCIDENT_TIME = TIMES[INCIDENT_IDX]

# --- basic-lifecycle: fault recovers mid-capture ---
RECOVERY_IDX = 45        # first healthy sample after the fault (22.5-min mark)
CLOSE_CONFIRM = 2        # CLOSE emitted on the (CLOSE_CONFIRM+1)-th consecutive normal sample
CLOSE_IDX = RECOVERY_IDX + CLOSE_CONFIRM

# --- baseline workload (Ornstein-Uhlenbeck noise; CVs calibrated to RCAEval) ---
OU_THETA = 0.25                                  # mean-reversion strength
RATE_MU = {"bt1": 40.0, "bt2": 25.0}             # requests/s per BT, identical across steps
RATE_CV = 0.08
LAT_LEAF_MU = {"bt1": 0.004, "bt2": 0.003}       # latency-50 (s) of the leaf step S4
LAT_INC_MU = {"bt1": [0.005, 0.0025, 0.0035],    # latency-50 (s) increments S1<-S2, S2<-S3, S3<-S4
              "bt2": [0.004, 0.0020, 0.0025]}
LAT_CV = 0.08
P90_RATIO = 1.6                                  # latency-90 / latency-50
P90_CV = 0.06

FLOOR = 0.05            # baseline anomaly_score (probes.SCORE_FLOOR)
FAULT_SCORE = 0.88      # anomaly_score on a faulted metric
AVAIL_SCORE = 0.9       # anomaly_score on the availability drop

ERR_FAULT = 0.30        # error rate during basic-errors
LAT_FAULT_DELTA = 0.15  # latency-50 spike (s) added at the fault step during basic-latency
OUTAGE_ERROR = 1.0      # 100% error rate on service-A ops during basic-outage
OUTAGE_LAT = 0.002      # latency collapses to 2 ms (fail-fast) during basic-outage

# --- topology shape: BT = ordered (service, operation) chain ---
OPS = ["server1", "server2", "client1", "client2"]
BT_CHAINS = {
    "bt1": [("A", "server1"), ("A", "client1"), ("B", "server1"), ("B", "client1")],
    "bt2": [("A", "server2"), ("A", "client2"), ("B", "server2"), ("B", "client2")],
}
RED = [MetricType.RATE, MetricType.ERROR, MetricType.LATENCY_50, MetricType.LATENCY_90]


def kind_of(op: str) -> OperationKind:
    return OperationKind.SERVER if op.startswith("server") else OperationKind.CLIENT


def svc_eid(svc: str) -> str:
    return f"service.microservice.{NAMESPACE}.{svc}"


def op_eid(svc: str, op: str) -> str:
    return f"operation.microservice.{NAMESPACE}.{svc}.{kind_of(op).value}.{op}"


def bt_eid(bt: str) -> str:
    return f"business_transaction.{bt}"


def step_eid(bt: str, svc: str, op: str) -> str:
    return f"transaction_step.{bt}." + op_eid(svc, op)[len("operation."):]


def build_topology() -> Topology:
    services = []
    for svc in ("A", "B"):
        ops = [
            Operation(entity_id=op_eid(svc, op), unique_name=op_eid(svc, op),
                      personal_name=f"{kind_of(op).value}.{op}", operation_kind=kind_of(op))
            for op in OPS
        ]
        services.append(Service(entity_id=svc_eid(svc), unique_name=svc_eid(svc),
                                personal_name=svc, archetype="microservice", operations=ops))
    calls = [
        Call(from_id=op_eid("A", "client1"), to_id=op_eid("B", "server1")),
        Call(from_id=op_eid("A", "client2"), to_id=op_eid("B", "server2")),
    ]

    bts = {}
    for bt, chain in BT_CHAINS.items():
        beid = bt_eid(bt)
        steps, parent = {}, None
        for idx, (svc, op) in enumerate(chain):
            seid = step_eid(bt, svc, op)
            steps[seid] = Step(entity_id=seid, unique_name=seid, personal_name=f"S{idx + 1}",
                               bt_id=beid, parent_id=parent, operation_id=op_eid(svc, op))
            parent = seid
        roots = [step_eid(bt, *chain[0])]
        bts[beid] = BusinessTransaction(entity_id=beid, unique_name=beid, personal_name=bt,
                                        root_step_ids=roots, steps=steps)
    return Topology(services=services, calls=calls, business_transactions=bts)


def build_metrics() -> list[dict]:
    """One record per metric, carrying both KMR fields and fault-targeting tags."""
    metrics: list[dict] = []
    for svc in ("A", "B"):
        eid = svc_eid(svc)
        metrics.append(dict(
            metric_id=f"{eid}.{MetricType.AVAILABILITY.value}", entity_id=eid,
            entity_type=EntityType.SERVICE, operation_kind=None,
            metric_type=MetricType.AVAILABILITY, bt_id=None, step_id=None,
            file_name=f"{svc}.availability.csv", svc=svc, bt=None, step_idx=None, op=None))
    for bt, chain in BT_CHAINS.items():
        beid = bt_eid(bt)
        for idx, (svc, op) in enumerate(chain):
            seid, oeid, k = step_eid(bt, svc, op), op_eid(svc, op), kind_of(op)
            for mt in RED:
                metrics.append(dict(
                    metric_id=f"{oeid}.{beid}.{seid}.{mt.value}", entity_id=oeid,
                    entity_type=EntityType.OPERATION, operation_kind=k, metric_type=mt,
                    bt_id=beid, step_id=seid,
                    file_name=f"{bt}.S{idx + 1}.{svc}.{k.value}.{op}.{mt.value}.csv",
                    svc=svc, bt=bt, step_idx=idx, op=op))
    return metrics


def ou(rng: random.Random, mu: float, std: float, n: int, floor: float | None = None) -> list[float]:
    """Ornstein-Uhlenbeck (mean-reverting) walk with stationary mean `mu` and std `std`."""
    sigma = std * math.sqrt(2 * OU_THETA - OU_THETA * OU_THETA)
    x, out = mu, []
    for _ in range(n):
        x += OU_THETA * (mu - x) + rng.gauss(0.0, sigma)
        if floor is not None and x < floor:
            x = floor
        out.append(x)
    return out


def build_components() -> dict[str, dict]:
    """Per-BT baseline workload components (deterministic; identical for every dataset)."""
    rng = random.Random(SEED)
    comp: dict[str, dict] = {}
    for bt in BT_CHAINS:
        rate = ou(rng, RATE_MU[bt], RATE_MU[bt] * RATE_CV, N)
        lat50: list[list[float]] = [[]] * 4
        lat50[3] = ou(rng, LAT_LEAF_MU[bt], LAT_LEAF_MU[bt] * LAT_CV, N)       # leaf step S4
        for idx in (2, 1, 0):                                                  # parent = child + increment
            inc_mu = LAT_INC_MU[bt][idx]
            inc = ou(rng, inc_mu, inc_mu * LAT_CV, N)
            lat50[idx] = [lat50[idx + 1][i] + inc[i] for i in range(N)]
        ratio = ou(rng, P90_RATIO, P90_RATIO * P90_CV, N, floor=1.05)
        comp[bt] = {"rate": rate, "lat50": lat50, "ratio": ratio}
    return comp


def metric_baseline(m: dict, comp: dict[str, dict]) -> list:
    """Healthy-workload series for one metric."""
    mt, bt, idx = m["metric_type"], m["bt"], m["step_idx"]
    if mt is MetricType.AVAILABILITY:
        return [1] * N
    c = comp[bt]
    if mt is MetricType.RATE:
        return [round(v, 3) for v in c["rate"]]
    if mt is MetricType.ERROR:
        return [0.0] * N
    if mt is MetricType.LATENCY_50:
        return [round(v, 6) for v in c["lat50"][idx]]
    return [round(c["lat50"][idx][i] * c["ratio"][i], 6) for i in range(N)]   # LATENCY_90


# Fault model. A fault originates at one step and propagates up the *caller* chain
# (callee -> caller), onsetting simultaneously, so latency composition is preserved.
# Faulted step indices: S1=0 (entry) .. S4=3 (leaf); B.server1 = S3 = idx 2.
def faulted_series(name: str, m: dict, comp: dict[str, dict]) -> tuple[list, list, int | None]:
    """Return (value_series, probe_series, anomaly_onset_idx|None) for one metric."""
    base = metric_baseline(m, comp)
    val, prb, onset = list(base), [FLOOR] * N, None
    mt, bt, idx, svc = m["metric_type"], m["bt"], m["step_idx"], m["svc"]
    inc = INCIDENT_IDX

    if name == "basic-correct":
        return val, prb, None

    if name == "basic-errors":
        # error on B.server1 (S3) and every upstream caller (S2, S1) of BT1
        if bt == "bt1" and mt is MetricType.ERROR and idx in (0, 1, 2):
            onset = inc
            for i in range(inc, N):
                val[i], prb[i] = ERR_FAULT, FAULT_SCORE
        return val, prb, onset

    if name == "basic-latency":
        # latency spike on B.server1 (S3) and every upstream caller (S2, S1) of BT1
        if bt == "bt1" and idx in (0, 1, 2) and mt in (MetricType.LATENCY_50, MetricType.LATENCY_90):
            onset = inc
            for i in range(inc, N):
                lat50_f = comp[bt]["lat50"][idx][i] + LAT_FAULT_DELTA
                v = lat50_f if mt is MetricType.LATENCY_50 else lat50_f * comp[bt]["ratio"][i]
                val[i], prb[i] = round(v, 6), FAULT_SCORE
        return val, prb, onset

    if name == "basic-lifecycle":
        # basic-latency fault that recovers: latency spike on B.server1 (S3) and
        # upstream callers (S2, S1) of BT1, back to baseline at RECOVERY_IDX
        if bt == "bt1" and idx in (0, 1, 2) and mt in (MetricType.LATENCY_50, MetricType.LATENCY_90):
            onset = inc
            for i in range(inc, RECOVERY_IDX):
                lat50_f = comp[bt]["lat50"][idx][i] + LAT_FAULT_DELTA
                v = lat50_f if mt is MetricType.LATENCY_50 else lat50_f * comp[bt]["ratio"][i]
                val[i], prb[i] = round(v, 6), FAULT_SCORE
        return val, prb, onset

    if name == "basic-outage":
        if mt is MetricType.AVAILABILITY:
            if svc == "B":
                onset = inc
                for i in range(inc, N):
                    val[i], prb[i] = 0, AVAIL_SCORE
            return val, prb, onset
        if svc == "B":                              # service B down: its operations stop reporting
            for i in range(inc, N):
                val[i], prb[i] = None, None
            return val, prb, None
        if mt is MetricType.ERROR:                  # service A operations fail on the dead dependency
            onset = inc
            for i in range(inc, N):
                val[i], prb[i] = OUTAGE_ERROR, FAULT_SCORE
        elif mt in (MetricType.LATENCY_50, MetricType.LATENCY_90):
            onset = inc
            for i in range(inc, N):
                val[i], prb[i] = OUTAGE_LAT, FAULT_SCORE
        return val, prb, onset

    return val, prb, onset


def make_event(m: dict, onset: int, base: list, value, score: float) -> AnomalyEvent:
    ts = TIMES[onset]
    pred = base[onset - 1]
    upper, lower = pred * 1.2, pred * 0.8
    threshold = upper if value >= pred else lower
    ratio = (value / threshold) if threshold else 0.0
    return AnomalyEvent(
        id=f"{m['metric_id']}.{ts}", timestamp=ts, lifecycle=Lifecycle.OPEN,
        time_offset=ts - INCIDENT_TIME, entity_id=m["entity_id"],
        entity_type=m["entity_type"].value, metric_type=m["metric_type"].value,
        metric_id=m["metric_id"], value=float(value), prediction=float(pred),
        upper=float(upper), lower=float(lower), threshold=float(threshold),
        ratio=float(ratio), anomaly_score=score, bt_id=m["bt_id"], step_id=m["step_id"])


def make_close_event(m: dict, close_idx: int, val: list, prb: list) -> AnomalyEvent:
    """CLOSE counterpart of an OPEN event: metric back inside the baseline band."""
    ts = TIMES[close_idx]
    value = val[close_idx]
    pred = val[close_idx - CLOSE_CONFIRM - 1]  # last faulted sample as reference prediction
    upper, lower = value * 1.2, value * 0.8
    return AnomalyEvent(
        id=f"{m['metric_id']}.{ts}", timestamp=ts, lifecycle=Lifecycle.CLOSE,
        time_offset=ts - INCIDENT_TIME, entity_id=m["entity_id"],
        entity_type=m["entity_type"].value, metric_type=m["metric_type"].value,
        metric_id=m["metric_id"], value=float(value), prediction=float(pred),
        upper=float(upper), lower=float(lower), threshold=float(upper),
        ratio=1.0, anomaly_score=prb[close_idx], bt_id=m["bt_id"], step_id=m["step_id"])


def write_csv(path: Path, value_col: str, series: list) -> None:
    lines = [f"time,{value_col}"]
    for t, v in zip(TIMES, series, strict=True):
        lines.append(f"{t}," + ("" if v is None else str(v)))
    path.write_text("\n".join(lines) + "\n")


# --- per-dataset ground truth for the config.yaml rca block ---
RCA = {
    "basic-errors": dict(svc="B", op="server1", mt=MetricType.ERROR, bt="bt1"),
    "basic-latency": dict(svc="B", op="server1", mt=MetricType.LATENCY_50, bt="bt1"),
    "basic-lifecycle": dict(svc="B", op="server1", mt=MetricType.LATENCY_50, bt="bt1"),
    "basic-outage": dict(svc="B", op=None, mt=MetricType.AVAILABILITY, bt=None),
}


def rca_block(name: str, metrics: list[dict]) -> dict | None:
    spec = RCA.get(name)
    if not spec:
        return None
    block = {"service_id": svc_eid(spec["svc"])}
    if spec["op"]:
        oeid = op_eid(spec["svc"], spec["op"])
        block["operation_id"] = oeid
        mid = next(m["metric_id"] for m in metrics
                   if m["entity_id"] == oeid and m["bt"] == spec["bt"] and m["metric_type"] is spec["mt"])
    else:
        mid = f"{svc_eid(spec['svc'])}.{spec['mt'].value}"
    block["metric_id"] = mid
    return block


def gen_dataset(name: str, topology: Topology, metrics: list[dict], comp: dict[str, dict]) -> None:
    root = SAMPLE_DATA / name
    for sub in ("topology", "key-metric-registry", "timeseries", "probes", "anomaly_events"):
        (root / sub).mkdir(parents=True, exist_ok=True)

    topology.save(root / "topology" / "topology.yaml")
    save_kmr([MetricDefinition(
        metric_id=m["metric_id"], entity_id=m["entity_id"], entity_type=m["entity_type"],
        operation_kind=m["operation_kind"], metric_type=m["metric_type"],
        file_name=m["file_name"], business_transaction_id=m["bt_id"], step_id=m["step_id"],
    ) for m in metrics], root / "key-metric-registry" / "key-metric-registry.csv")

    events: list[AnomalyEvent] = []
    for m in metrics:
        val, prb, onset = faulted_series(name, m, comp)
        write_csv(root / "timeseries" / m["file_name"], "value", val)
        write_csv(root / "probes" / m["file_name"], "anomaly_score", prb)
        if onset is not None:
            score = AVAIL_SCORE if m["metric_type"] is MetricType.AVAILABILITY else FAULT_SCORE
            events.append(make_event(m, onset, metric_baseline(m, comp), val[onset], score))
            if name == "basic-lifecycle":
                events.append(make_close_event(m, CLOSE_IDX, val, prb))

    save_anomaly_events(events, root / "anomaly_events")
    if not events:
        (root / "anomaly_events" / ".gitkeep").write_text("")

    cfg = {
        "sample_interval": {"start_time": START, "end_time": TIMES[-1]},
        "first_incident_time": INCIDENT_TIME,
        "business_transaction_id": "bt1",
        "external_anomalies": True,
    }
    rca = rca_block(name, metrics)
    if rca:
        cfg["rca"] = rca
    if name == "basic-lifecycle":
        cfg["lifecycle"] = {
            "recovery_time": TIMES[RECOVERY_IDX],   # first healthy sample
            "close_time": TIMES[CLOSE_IDX],         # CLOSE events timestamp
            # expected final Story status at end_time: all intervals closed,
            # t_inactive (60 min) not yet elapsed within the capture
            "expected_story_status": "COOLING",
        }
    with open(root / "config.yaml", "w") as f:
        yaml.safe_dump(cfg, f, sort_keys=False)

    print(f"  {name}: {len(metrics)} metrics, {len(events)} anomaly_events")


def main() -> None:
    names = ("basic-correct", "basic-errors", "basic-latency", "basic-outage", "basic-lifecycle")
    if len(sys.argv) > 1:
        if sys.argv[1] not in names:
            sys.exit(f"unknown dataset {sys.argv[1]!r}; choose from {names}")
        names = (sys.argv[1],)

    topology = build_topology()
    metrics = build_metrics()
    comp = build_components()
    print(f"topology: 2 services, {len(topology.operation_ids)} operations, "
          f"{len(topology.business_transactions)} BTs; {len(metrics)} metrics/dataset")
    for name in names:
        gen_dataset(name, topology, metrics, comp)
    print("done")


if __name__ == "__main__":
    main()
