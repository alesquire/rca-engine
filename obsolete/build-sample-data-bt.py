"""Build BT-scoped sample dataset under sample-data/sample-data-bt.

For step 1.19 substep 2. Reads the existing service-and-operation dataset and
emits per-(BT, step) MetricDefinitions plus per-step timeseries copies.

Inputs (read-only):
  sample-data/service-and-operation/timeseries/*.csv
  sample-data/service-and-operation/topology/topology.yaml
  sample-data/service-and-operation/config.yaml

Outputs (rewritten):
  sample-data/sample-data-bt/timeseries/{kmr_id}.csv
  sample-data/sample-data-bt/key-metric-registry/key-metrics-registry.csv
  sample-data/sample-data-bt/topology/topology.yaml          (verbatim copy for now; revamped in substep 3)
  sample-data/sample-data-bt/config.yaml                     (verbatim copy)

KMR id format:
  - service USE metric : "{service}.{metric_type}"                                   (unchanged)
  - BT-scoped RED      : "{bt_id}.{step_id}.{entity_id}.{metric_type}"
        e.g. purchase.S8.cartservice.server.GetCart.latency-50

Step-to-operation mapping is taken from
  root-cause-analysis/business-transaction-case-study.md.
"""
from __future__ import annotations

import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dto.config import load_config
from dto.kmr import (
    EntityType,
    MetricDefinition,
    MetricType,
    OperationKind,
    save_kmr,
)
from dto.topology import Topology
from dto.topology_bt import BusinessTransaction, Step, TopologyBT

ROOT = Path(__file__).resolve().parents[3] / "sample-data"
SRC = ROOT / "service-and-operation"
DST = ROOT / "sample-data-bt"

SRC_TS = SRC / "timeseries"
DST_TS = DST / "timeseries"
DST_KMR = DST / "key-metric-registry" / "key-metrics-registry.csv"


@dataclass(frozen=True)
class StepDef:
    bt_id: str
    step_id: str
    service: str
    op_kind: OperationKind | None  # None for BT root frontend.server.frontend? No — root is server too.
    op_name: str                   # for cartservice.client.redis, op_name = "redis"


# Step trees from business-transaction-case-study.md.
GET_PRODUCTS_STEPS = [
    StepDef("get-products", "S1", "frontend",              OperationKind.SERVER, "frontend"),
    StepDef("get-products", "S2", "frontend",              OperationKind.CLIENT, "ListProducts"),
    StepDef("get-products", "S3", "productcatalogservice", OperationKind.SERVER, "ListProducts"),
    StepDef("get-products", "S4", "frontend",              OperationKind.CLIENT, "ListRecommendations"),
    StepDef("get-products", "S5", "recommendationservice", OperationKind.SERVER, "ListRecommendations"),
    StepDef("get-products", "S6", "recommendationservice", OperationKind.CLIENT, "GetProduct"),
    StepDef("get-products", "S7", "productcatalogservice", OperationKind.SERVER, "GetProduct"),
    StepDef("get-products", "S8", "frontend",              OperationKind.CLIENT, "GetAds"),
    StepDef("get-products", "S9", "adservice",             OperationKind.SERVER, "GetAds"),
]

PURCHASE_STEPS = [
    StepDef("purchase", "S1",  "frontend",              OperationKind.SERVER, "frontend"),
    StepDef("purchase", "S2",  "frontend",              OperationKind.CLIENT, "AddItem"),
    StepDef("purchase", "S3",  "cartservice",           OperationKind.SERVER, "AddItem"),
    StepDef("purchase", "S4",  "cartservice",           OperationKind.CLIENT, "redis"),
    StepDef("purchase", "S5",  "frontend",              OperationKind.CLIENT, "PlaceOrder"),
    StepDef("purchase", "S6",  "checkoutservice",       OperationKind.SERVER, "PlaceOrder"),
    StepDef("purchase", "S7",  "checkoutservice",       OperationKind.CLIENT, "GetCart"),
    StepDef("purchase", "S8",  "cartservice",           OperationKind.SERVER, "GetCart"),
    StepDef("purchase", "S9",  "cartservice",           OperationKind.CLIENT, "redis"),
    StepDef("purchase", "S10", "checkoutservice",       OperationKind.CLIENT, "GetProduct"),
    StepDef("purchase", "S11", "productcatalogservice", OperationKind.SERVER, "GetProduct"),
    StepDef("purchase", "S12", "checkoutservice",       OperationKind.CLIENT, "Convert"),
    StepDef("purchase", "S13", "currencyservice",       OperationKind.SERVER, "Convert"),
    StepDef("purchase", "S14", "checkoutservice",       OperationKind.CLIENT, "GetQuote"),
    StepDef("purchase", "S15", "shippingservice",       OperationKind.SERVER, "GetQuote"),
    StepDef("purchase", "S16", "checkoutservice",       OperationKind.CLIENT, "Charge"),
    StepDef("purchase", "S17", "paymentservice",        OperationKind.SERVER, "Charge"),
    StepDef("purchase", "S18", "checkoutservice",       OperationKind.CLIENT, "ShipOrder"),
    StepDef("purchase", "S19", "shippingservice",       OperationKind.SERVER, "ShipOrder"),
    StepDef("purchase", "S20", "checkoutservice",       OperationKind.CLIENT, "SendOrderConfirmation"),
    StepDef("purchase", "S21", "emailservice",          OperationKind.SERVER, "SendOrderConfirmation"),
    StepDef("purchase", "S22", "checkoutservice",       OperationKind.CLIENT, "EmptyCart"),
    StepDef("purchase", "S23", "cartservice",           OperationKind.SERVER, "EmptyCart"),
    StepDef("purchase", "S24", "cartservice",           OperationKind.CLIENT, "redis"),
]

ALL_STEPS: list[StepDef] = GET_PRODUCTS_STEPS + PURCHASE_STEPS

# Steps on the cartservice-CPU incident critical path (latency anomaly propagates here).
# Only `purchase` BT steps. `get-products` BT has no critical-path steps.
# Reference: root-cause-analysis/business-transaction-case-study.md "Anomaly scenario".
ANOMALOUS_STEPS: set[tuple[str, str]] = {
    ("purchase", "S1"),    # frontend.server.frontend  (BT root)
    ("purchase", "S2"),    # frontend.client.AddItem
    ("purchase", "S3"),    # cartservice.server.AddItem
    ("purchase", "S5"),    # frontend.client.PlaceOrder
    ("purchase", "S6"),    # checkoutservice.server.PlaceOrder
    ("purchase", "S7"),    # checkoutservice.client.GetCart
    ("purchase", "S8"),    # cartservice.server.GetCart
    ("purchase", "S22"),   # checkoutservice.client.EmptyCart
    ("purchase", "S23"),   # cartservice.server.EmptyCart
}

USE_METRICS = (MetricType.CPU, MetricType.MEM)
RED_METRICS = (MetricType.RATE, MetricType.LATENCY_50, MetricType.LATENCY_90)
# Only frontend.server.frontend has an `error` timeseries in the source dataset.
RED_WITH_ERROR = (MetricType.ERROR,)

HEALTHY_RNG_SEED = 19


def step_metric_id(s: StepDef, m: MetricType) -> str:
    return f"{s.bt_id}.{s.step_id}.{s.service}.{s.op_kind.value}.{s.op_name}.{m.value}"


def source_op_filename(s: StepDef, m: MetricType) -> str:
    return f"{s.service}.{s.op_kind.value}.{s.op_name}.{m.value}.csv"


def reset_dst() -> None:
    if DST.exists():
        shutil.rmtree(DST)
    DST_TS.mkdir(parents=True, exist_ok=True)
    DST_KMR.parent.mkdir(parents=True, exist_ok=True)


def copy_static_files() -> None:
    shutil.copy2(SRC / "config.yaml", DST / "config.yaml")


def write_topology_with_bt() -> None:
    """Copy services/operations/calls from the source topology and append BT/step sections."""
    src_topo = Topology.load(SRC / "topology" / "topology.yaml")
    bts: dict[str, BusinessTransaction] = {}
    for bt_id, steps in (("get-products", GET_PRODUCTS_STEPS), ("purchase", PURCHASE_STEPS)):
        bt_steps: dict[str, Step] = {}
        # Steps in the order they appear; parent inferred from the case-study tables.
        for s in steps:
            op_id = f"{s.service}.{s.op_kind.value}.{s.op_name}"
            bt_steps[s.step_id] = Step(
                id=s.step_id,
                bt_id=bt_id,
                parent_id=_parent_for(bt_id, s.step_id),
                operation_id=op_id,
                frequency=1.0,
            )
        bts[bt_id] = BusinessTransaction(id=bt_id, root_step_id="S1", steps=bt_steps)
    topo_dst_dir = DST / "topology"
    topo_dst_dir.mkdir(parents=True, exist_ok=True)
    TopologyBT(topology=src_topo, business_transactions=bts).save(topo_dst_dir / "topology.yaml")


# ---- step-parent maps (mirrors business-transaction-case-study.md) ----
_GP_PARENTS = {
    "S1": None, "S2": "S1", "S3": "S2", "S4": "S1", "S5": "S4",
    "S6": "S5", "S7": "S6", "S8": "S1", "S9": "S8",
}
_PURCHASE_PARENTS = {
    "S1": None,  "S2": "S1",  "S3": "S2",   "S4": "S3",   "S5": "S1",
    "S6": "S5",  "S7": "S6",  "S8": "S7",   "S9": "S8",   "S10": "S6",
    "S11": "S10","S12": "S6", "S13": "S12", "S14": "S6",  "S15": "S14",
    "S16": "S6", "S17": "S16","S18": "S6",  "S19": "S18", "S20": "S6",
    "S21": "S20","S22": "S6", "S23": "S22", "S24": "S23",
}


def _parent_for(bt_id: str, step_id: str) -> str | None:
    if bt_id == "get-products":
        return _GP_PARENTS[step_id]
    if bt_id == "purchase":
        return _PURCHASE_PARENTS[step_id]
    raise KeyError(bt_id)


def build_use_metrics(inject_time: int) -> list[MetricDefinition]:
    """Service-level USE metrics.

    `cartservice.cpu` is the incident root cause — copied verbatim from the source.
    All other USE series are healthified post-inject so the dataset isolates the cause to
    `cartservice.cpu` only.
    """
    defs: list[MetricDefinition] = []
    rng = np.random.default_rng(HEALTHY_RNG_SEED + 1)
    services_in_bts = sorted({s.service for s in ALL_STEPS} | {"redis"})
    for svc in services_in_bts:
        for m in USE_METRICS:
            src = SRC_TS / f"{svc}.{m.value}.csv"
            if not src.exists():
                continue
            md = MetricDefinition.for_service(svc, m)
            dst = DST_TS / md.timeseries_filename()
            is_root_cause = (svc == "cartservice" and m == MetricType.CPU)
            if is_root_cause:
                shutil.copy2(src, dst)
            else:
                healthify_post_inject(src, dst, inject_time, rng)
            defs.append(md)
    return defs


HEALTHY_CLIP_MAX = 2.0   # post-inject values are clipped to <= mu * HEALTHY_CLIP_MAX
HEALTHY_CLIP_MIN = 0.5   # and >= mu * HEALTHY_CLIP_MIN


def healthify_post_inject(src_path: Path, dst_path: Path, inject_time: int, rng: np.random.Generator) -> None:
    """Rewrite the post-inject window so the column reads as healthy.

    Pre-inject rows are kept verbatim. Post-inject values are bootstrap-sampled from the
    pre-inject window and clipped to ``[mu * 0.5, mu * 2.0]`` so they cannot exceed the
    z-score detector's 2.5×μ threshold. This avoids inheriting upstream-cascade noise that
    is present in some source CSVs (e.g., cartservice.client.redis derives from
    cartservice's own legacy data).
    """
    df = pd.read_csv(src_path)
    df["value"] = df["value"].astype(float)
    pre_values = df[df["time"] < inject_time]["value"].to_numpy()
    post_mask = df["time"] >= inject_time
    n_post = int(post_mask.sum())
    if n_post and len(pre_values):
        mu = float(pre_values.mean())
        samples = rng.choice(pre_values, size=n_post, replace=True)
        if mu > 0:
            samples = np.clip(samples, mu * HEALTHY_CLIP_MIN, mu * HEALTHY_CLIP_MAX)
        df.loc[post_mask, "value"] = samples
    df.to_csv(dst_path, index=False)


def build_bt_red_metrics(inject_time: int) -> list[MetricDefinition]:
    """Per-(BT, step) RED MetricDefinitions and timeseries.

    On-critical-path steps inherit the source CSV verbatim (anomaly preserved).
    Off-path steps are written with a healthy post-inject window so anomaly detection
    correctly attributes the incident only to the cartservice cascade.
    """
    defs: list[MetricDefinition] = []
    rng = np.random.default_rng(HEALTHY_RNG_SEED)
    for s in ALL_STEPS:
        on_path = (s.bt_id, s.step_id) in ANOMALOUS_STEPS
        candidate_metrics = list(RED_METRICS)
        if s.service == "frontend" and s.op_kind == OperationKind.SERVER and s.op_name == "frontend":
            candidate_metrics.extend(RED_WITH_ERROR)
        for m in candidate_metrics:
            src = SRC_TS / source_op_filename(s, m)
            if not src.exists():
                continue
            entity_id = f"{s.service}.{s.op_kind.value}.{s.op_name}"
            md_id = step_metric_id(s, m)
            md = MetricDefinition(
                id=md_id,
                entity_id=entity_id,
                entity_type=EntityType.OPERATION,
                operation_kind=s.op_kind,
                metric_type=m,
                business_transaction_id=s.bt_id,
                step_id=s.step_id,
            )
            dst = DST_TS / md.timeseries_filename()
            # `rate` is a workload signal — never anomalised; copy verbatim regardless of path.
            if on_path or m == MetricType.RATE:
                shutil.copy2(src, dst)
            else:
                healthify_post_inject(src, dst, inject_time, rng)
            defs.append(md)
    return defs


def main() -> None:
    if not SRC_TS.exists():
        raise SystemExit(f"source dataset not found: {SRC_TS}")
    reset_dst()
    copy_static_files()
    write_topology_with_bt()
    cfg = load_config(SRC / "config.yaml")
    inject_time = cfg.analysis_start_time
    use_defs = build_use_metrics(inject_time)
    red_defs = build_bt_red_metrics(inject_time)
    all_defs = use_defs + red_defs
    save_kmr(all_defs, DST_KMR)
    on_path = sum(1 for s in ALL_STEPS if (s.bt_id, s.step_id) in ANOMALOUS_STEPS)
    print(f"USE rows: {len(use_defs)} (1 anomalous: cartservice.cpu)")
    print(f"BT-scoped RED rows: {len(red_defs)}")
    print(f"on-critical-path steps: {on_path} (all in `purchase` BT)")
    print(f"timeseries files written: {len(list(DST_TS.glob('*.csv')))}")
    print(f"KMR: {DST_KMR}")


if __name__ == "__main__":
    main()
