"""Generate detailed per-Connection timeseries + Key-Metrics Registry (KMR) + Topology from legacy timeseries.

For substep 3 of step 1.18: every inter-service call ("connection") produces a **pair** of
Operation entities — one server-side (on the callee) and one client-side (on the caller) —
each with its own RED metrics.

Reads from  sample-data/service-only/timeseries/{svc}_{metric}.csv  (legacy per-Service files).
Writes:
  sample-data/service-and-operation/timeseries/
    {service}.{metric}.csv                            — USE metrics (cpu, mem)
    {service}.{kind}.{operation}.{metric}.csv         — RED metrics (rate, latency-*, error)
  sample-data/service-and-operation/key-metric-registry/key-metrics-registry.csv
  sample-data/service-and-operation/topology/topology.yaml

USE metrics (cpu, mem) attach to the Service tier and are copied verbatim from the legacy file.

RED metrics (rate, latency-50, latency-90, error) attach to the Operation tier. Per Service:
  - SERVER side — split the callee Service's legacy RED data across its server ops.
  - CLIENT side — derived from the corresponding server-side data:
      * rate    : server_rate / num_callers + jitter (each caller gets an equal share)
      * latency : server_latency × 1.05 + jitter      (network overhead model)
      * error   : same scheme as latency

For connections whose callee has no server ops (e.g., redis), client-side RED is synthesized
from the caller's own legacy data scaled down (since redis-call latencies are typically small
relative to the caller's request handling).

The script is idempotent — re-running clears the destination directory before regenerating.
"""
import sys
from pathlib import Path

# Allow `from dto.X import ...` when running this script directly.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from dto.kmr import MetricDefinition, save_kmr, OperationKind, MetricType
from dto.topology import Topology

ROOT = Path(__file__).resolve().parents[4] / "data" / "sample-data"
SRC = ROOT / "service-only" / "timeseries"
DST = ROOT / "service-and-operation" / "timeseries"
KMR_PATH = ROOT / "service-and-operation" / "key-metric-registry" / "key-metrics-registry.csv"
TOPOLOGY_PATH = ROOT / "service-and-operation" / "topology" / "topology.yaml"

# Server-side operations per Service (the operations a Service implements / serves).
SERVER_OPS = {
    "frontend":              ["frontend"],            # user-facing handler
    "checkoutservice":       ["PlaceOrder"],
    "cartservice":           ["GetCart", "AddItem", "EmptyCart"],
    "paymentservice":        ["Charge"],
    "productcatalogservice": ["GetProduct", "ListProducts"],
    "currencyservice":       ["Convert", "GetSupportedCurrencies"],
    "recommendationservice": ["ListRecommendations"],
    "adservice":             ["GetAds"],
    "shippingservice":       ["GetQuote", "ShipOrder"],
    "emailservice":          ["SendOrderConfirmation"],
    "redis":                 [],   # data store, no Operation tier
}

# Per-connection definitions: (caller_svc, callee_svc, op_name).
# Each connection generates a CLIENT op on the caller and connects it to the matching SERVER
# op on the callee. If the callee has no server ops (e.g. redis), op_name = callee Service name
# and the client op connects directly to the callee Service node.
CONNECTIONS = [
    ("frontend",              "checkoutservice",       "PlaceOrder"),
    ("frontend",              "cartservice",           "AddItem"),
    ("frontend",              "cartservice",           "GetCart"),
    ("frontend",              "productcatalogservice", "ListProducts"),
    ("frontend",              "productcatalogservice", "GetProduct"),
    ("frontend",              "recommendationservice", "ListRecommendations"),
    ("frontend",              "adservice",             "GetAds"),
    ("frontend",              "currencyservice",       "Convert"),
    ("frontend",              "currencyservice",       "GetSupportedCurrencies"),
    ("checkoutservice",       "cartservice",           "GetCart"),
    ("checkoutservice",       "cartservice",           "EmptyCart"),
    ("checkoutservice",       "paymentservice",        "Charge"),
    ("checkoutservice",       "shippingservice",       "GetQuote"),
    ("checkoutservice",       "shippingservice",       "ShipOrder"),
    ("checkoutservice",       "currencyservice",       "Convert"),
    ("checkoutservice",       "emailservice",          "SendOrderConfirmation"),
    ("checkoutservice",       "productcatalogservice", "GetProduct"),
    ("recommendationservice", "productcatalogservice", "GetProduct"),
    ("cartservice",           "redis",                 "redis"),
]

USE_METRICS         = ("cpu", "mem")
RED_METRICS_LEGACY  = ("workload", "latency-50", "latency-90", "error")
RED_METRICS         = ("rate",     "latency-50", "latency-90", "error")
NETWORK_OVERHEAD    = 1.05   # client-side latency = server-side × NETWORK_OVERHEAD
REDIS_CLIENT_SCALE  = 0.3    # cartservice→redis client metrics are a fraction of cartservice's totals


def _server_op_weights(n: int, met: str, rng) -> list[float]:
    """Per-op weight for splitting a Service's RED metric across its server ops."""
    if met == "rate":
        fractions = np.ones(n) / n + rng.normal(0, 0.05, n)
        fractions = np.clip(fractions, 0.05, None)
        fractions /= fractions.sum()
        return list(fractions)
    return [1.0 + 0.05 * (i - (n - 1) / 2.0) for i in range(n)]


def main():
    DST.mkdir(parents=True, exist_ok=True)
    # Clear stale output files before regenerating.
    for f in DST.glob("*.csv"):
        f.unlink()

    rng = np.random.default_rng(seed=42)
    written = 0
    defs: list[MetricDefinition] = []

    # Index callers per server op so client-side rate can be split equally across them.
    callers_per_server_op: dict[tuple[str, str], list[str]] = {}
    for caller, callee, op in CONNECTIONS:
        callers_per_server_op.setdefault((callee, op), []).append(caller)

    # --- 1. USE metrics per Service (verbatim copy) ---
    for svc in SERVER_OPS:
        for met in USE_METRICS:
            src = SRC / f"{svc}_{met}.csv"
            if not src.exists():
                continue
            md = MetricDefinition.for_service(svc, MetricType(met))
            pd.read_csv(src).to_csv(DST / md.timeseries_filename(), index=False)
            defs.append(md)
            written += 1

    # --- 2. SERVER-side RED per server op (split callee's legacy data across its server ops) ---
    # Cache the resulting per-op time-series so client-side derivation can reuse them.
    server_data: dict[tuple[str, str, str], np.ndarray] = {}
    common_time: pd.Series | None = None

    for svc, ops in SERVER_OPS.items():
        if not ops:
            continue
        n = len(ops)
        for met_legacy, met in zip(RED_METRICS_LEGACY, RED_METRICS, strict=True):
            src = SRC / f"{svc}_{met_legacy}.csv"
            if not src.exists():
                continue
            df = pd.read_csv(src)
            base = df["value"].to_numpy(dtype=float)
            if common_time is None:
                common_time = df["time"]

            weights = _server_op_weights(n, met, rng)
            for i, op in enumerate(ops):
                v = base * weights[i] * (1 + rng.normal(0, 0.02, len(base)))
                server_data[(svc, op, met)] = v
                md = MetricDefinition.for_operation(svc, op, OperationKind.SERVER, MetricType(met))
                pd.DataFrame({"time": df["time"], "value": v}).to_csv(
                    DST / md.timeseries_filename(), index=False,
                )
                defs.append(md)
                written += 1

    # --- 3. CLIENT-side RED per (caller, op_name) — derived from server-side data ---
    seen_client_ops: set[tuple[str, str]] = set()   # dedupe (caller, op_name) across connections
    for caller, callee, op_name in CONNECTIONS:
        if (caller, op_name) in seen_client_ops:
            continue
        seen_client_ops.add((caller, op_name))

        callee_has_op = op_name in SERVER_OPS.get(callee, [])
        n_callers = max(len(callers_per_server_op.get((callee, op_name), [])), 1)

        for met_legacy, met in zip(RED_METRICS_LEGACY, RED_METRICS, strict=True):
            v: np.ndarray | None = None

            if callee_has_op:
                server_v = server_data.get((callee, op_name, met))
                if server_v is None:
                    continue
                jitter = 1 + rng.normal(0, 0.02, len(server_v))
                if met == "rate":
                    v = (server_v / n_callers) * jitter
                else:
                    v = server_v * NETWORK_OVERHEAD * jitter
            else:
                # Callee has no server ops (e.g. redis) — synthesize from caller's legacy data scaled.
                src = SRC / f"{caller}_{met_legacy}.csv"
                if not src.exists():
                    continue
                base = pd.read_csv(src)["value"].to_numpy(dtype=float)
                jitter = 1 + rng.normal(0, 0.02, len(base))
                v = base * REDIS_CLIENT_SCALE * jitter

            if v is None or common_time is None:
                continue
            md = MetricDefinition.for_operation(caller, op_name, OperationKind.CLIENT, MetricType(met))
            pd.DataFrame({"time": common_time, "value": v}).to_csv(
                DST / md.timeseries_filename(), index=False,
            )
            defs.append(md)
            written += 1

    save_kmr(defs, KMR_PATH)

    # --- 4. Build topology: services + operations (server + client per service) + call edges ---
    operations: dict[str, dict[str, str]] = {}
    for svc, ops in SERVER_OPS.items():
        operations[svc] = {op: OperationKind.SERVER.value for op in ops}
    for caller, _callee, op_name in CONNECTIONS:
        operations.setdefault(caller, {})
        # Same op_name on both sides is allowed because they have distinct entity_ids
        # (different `kind` segment). Server entries take precedence if they collide
        # — in this dataset they don't.
        operations[caller].setdefault(op_name, OperationKind.CLIENT.value)

    calls = []
    for caller, callee, op_name in CONNECTIONS:
        caller_op = f"{caller}.client.{op_name}"
        if op_name in SERVER_OPS.get(callee, []):
            callee_op = f"{callee}.server.{op_name}"
        else:
            callee_op = callee   # connect directly to the callee Service node
        calls.append((caller_op, callee_op))

    topology = Topology(
        services=list(SERVER_OPS.keys()),
        operations=operations,
        calls=calls,
    )
    topology.save(TOPOLOGY_PATH)

    print(f"wrote {written} timeseries files to {DST}")
    print(f"wrote KMR with {len(defs)} rows to {KMR_PATH}")
    print(f"wrote topology to {TOPOLOGY_PATH} "
          f"({len(topology.services)} services, {len(topology.operation_ids)} operations, {len(topology.calls)} calls)")


if __name__ == "__main__":
    main()
