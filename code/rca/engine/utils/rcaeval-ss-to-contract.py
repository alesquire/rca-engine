#!/usr/bin/env python3
"""
Convert one RCAEval RE2-SS (Sock Shop) case into one dataset folder that
conforms to sample-data/dataset-contract.md.

RE2-SS has NO traces.csv (only metrics.json + logs.csv), so unlike the
trace-based rcaeval-to-contract.py this path:
* reads USE (cpu/mem) and service-level RED (latency-50, error, workload
  -> rate) directly from metrics.json — these are already aggregated
  per-service series, NOT sparse per-second trace buckets, so the RE2-OB
  telegraph-noise problem does not arise here;
* builds topology from the canonical Sock Shop service call graph
  (front-end is the only entry; documented in the Sock Shop reference
  architecture and used unchanged by RCAEval);
* synthesizes BTs constrained by that topology (one front-end entry
  journey per primary call path) since there are no traces to cluster.

Usage:
    python rcaeval-ss-to-contract.py <rcaeval_case_dir> <out_dataset_dir>
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

import yaml

# Canonical Sock Shop call graph (caller -> callees). front-end is the
# sole ingress; *-db and infra are leaf backends.
SS_CALLS: dict[str, list[str]] = {
    "front-end": ["catalogue", "carts", "orders", "user", "payment", "shipping"],
    "orders": ["carts", "payment", "shipping", "user", "catalogue"],
    "catalogue": ["catalogue-db"],
    "carts": ["carts-db"],
    "user": ["user-db"],
    "shipping": ["rabbitmq"],
    "rabbitmq": ["queue-master"],
}

# Topology-constrained BTs: front-end entry journeys over SS_CALLS.
SS_BTS: dict[str, list[str]] = {
    "browse-catalogue": ["front-end", "catalogue", "catalogue-db"],
    "view-cart": ["front-end", "carts", "carts-db"],
    "login": ["front-end", "user", "user-db"],
    "place-order": ["front-end", "orders", "carts", "payment",
                    "shipping", "user"],
}

USE_RESOURCES = {"cpu", "mem"}            # MetricType-valid USE
RED_FROM = {"latency-50": "latency-50", "error": "error",
            "workload": "rate"}           # metrics.json key -> our metric_type


def parse_gt(case_name: str) -> tuple[str, str]:
    m = re.match(r"^re2ss_(.+)_(cpu|mem|disk|delay|loss|socket)_\d+$",
                 case_name)
    return (m.group(1), m.group(2)) if m else ("unknown", "unknown")


def _fl(x):
    try:
        v = float(x)
        return v if v == v else None
    except (TypeError, ValueError):
        return None


def _write_series(path: Path, series) -> None:
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time", "value"])
        for t, v in series:
            fv = _fl(v)
            if fv is not None:
                w.writerow([int(t), fv])


def convert(case_dir: Path, out_dir: Path) -> None:
    gt_service, gt_fault = parse_gt(case_dir.name)
    inject = int((case_dir / "analysis_start_time.txt").read_text().strip())
    mj = json.loads((case_dir / "metrics.json").read_text())
    first = next(iter(mj.values()))
    t_start, t_end = int(first[0][0]), int(first[-1][0])

    for sub in ("topology", "timeseries", "key-metric-registry",
                "anomaly_events"):
        (out_dir / sub).mkdir(parents=True, exist_ok=True)

    services = sorted({k.rsplit("_", 1)[0] for k in mj if "_" in k})
    kmr: list[dict] = []

    # ---- USE metrics (cpu/mem) per service ----
    for svc in services:
        for res in USE_RESOURCES:
            col = f"{svc}_{res}"
            if col not in mj:
                continue
            fname = f"{svc}.{res}.csv"
            _write_series(out_dir / "timeseries" / fname,
                          [(p[0], p[1]) for p in mj[col]])
            kmr.append(dict(metric_id=f"{svc}.{res}",
                            entity_id=f"service.{svc}",
                            entity_type="service", operation_kind="",
                            metric_type=res, business_transaction_id="",
                            step_id="", query="", anomaly_id="",
                            file_name=fname))

    # ---- topology: one server op per service + client ops per call edge ----
    svc_ops: dict[str, set[str]] = {s: {"server"} for s in services}
    edges: list[tuple[str, str]] = []
    for caller, callees in SS_CALLS.items():
        for callee in callees:
            if caller in services and callee in services:
                svc_ops[caller].add("client")
                edges.append((caller, callee))

    def op_id(svc: str, kind: str) -> str:
        return f"operation.{svc}.{kind}.{svc}"

    topo_services = []
    for svc in services:
        ops = [dict(entity_id=op_id(svc, k), operation_kind=k,
                    unique_name=op_id(svc, k), personal_name=f"{k}.{svc}")
               for k in sorted(svc_ops[svc])]
        topo_services.append(dict(entity_id=f"service.{svc}",
                                  archetype="microservice",
                                  unique_name=f"service.{svc}",
                                  personal_name=svc, operations=ops))
    topo_calls = [{"from": op_id(c, "client"), "to": op_id(t, "server"),
                   "type": "calls"} for c, t in edges]

    # ---- BTs constrained by the static topology ----
    bts = []
    for bt_name, path in SS_BTS.items():
        path = [s for s in path if s in services]
        if len(path) < 2:
            continue
        bt_id = f"business_transaction.{bt_name}"
        steps = []
        counter = [0]

        def add(svc, kind, parent_sid):
            counter[0] += 1
            i = counter[0]
            sid = f"transaction_step.{bt_name}.S{i}"
            steps.append(dict(entity_id=sid, unique_name=sid,
                              personal_name=f"S{i}",
                              operation=op_id(svc, kind),
                              parent=parent_sid, frequency=1.0))
            if kind == "server":
                _emit_red(mj, out_dir, kmr, bt_name, i, svc, sid, bt_id)
            return sid

        root_sid = add(path[0], "server", None)
        prev = root_sid
        for svc in path[1:]:
            cli = add(path[0], "client", prev)
            prev = add(svc, "server", cli)
        bts.append(dict(entity_id=bt_id, unique_name=bt_id,
                        personal_name=bt_name, root_step=root_sid,
                        steps=steps))

    (out_dir / "topology" / "topology.yaml").write_text(yaml.safe_dump(
        dict(services=topo_services, calls=topo_calls,
             business_transactions=bts), sort_keys=False))

    kmr_path = out_dir / "key-metric-registry" / "key-metric-registry.csv"
    with kmr_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(kmr[0].keys()))
        w.writeheader()
        w.writerows(kmr)

    # main BT = the one exercising the ground-truth service
    main_bt = next((b["personal_name"] for b in bts
                    if any(s["operation"].split(".")[1] == gt_service
                           for s in b["steps"])),
                   bts[0]["personal_name"] if bts else "")
    (out_dir / "config.yaml").write_text(yaml.safe_dump(dict(
        sample_interval=dict(start_time=t_start, end_time=t_end),
        first_incident_time=inject, business_transaction_id=main_bt,
        external_anomalies=False), sort_keys=False))
    (out_dir / "meta.yaml").write_text(yaml.safe_dump(dict(
        source="RCAEval", source_case=case_dir.name,
        ground_truth=f"{gt_service}_{gt_fault}", gt_service=gt_service,
        gt_fault=gt_fault, inject_time=inject), sort_keys=False))

    print(f"services={len(topo_services)} calls={len(topo_calls)} "
          f"bts={[b['personal_name'] for b in bts]} kmr={len(kmr)} "
          f"main_bt={main_bt} -> {out_dir}")


def _emit_red(mj, out_dir, kmr, bt_name, sidx, svc, sid, bt_id) -> None:
    for mkey, mtype in RED_FROM.items():
        col = f"{svc}_{mkey}"
        if col not in mj:
            continue
        fname = f"{bt_name}.S{sidx}.{svc}.server.{svc}.{mtype}.csv"
        _write_series(out_dir / "timeseries" / fname,
                      [(p[0], p[1]) for p in mj[col]])
        kmr.append(dict(
            metric_id=f"{bt_name}.S{sidx}.{svc}.server.{svc}.{mtype}",
            entity_id=sid, entity_type="operation",
            operation_kind="server", metric_type=mtype,
            business_transaction_id=bt_id, step_id=sid,
            query="", anomaly_id="", file_name=fname))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("case_dir", type=Path)
    ap.add_argument("out_dir", type=Path)
    a = ap.parse_args()
    convert(a.case_dir, a.out_dir)
