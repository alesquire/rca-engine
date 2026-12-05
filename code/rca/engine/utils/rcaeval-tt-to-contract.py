#!/usr/bin/env python3
"""
Convert one RCAEval RE2-TT (Train Ticket) case into one dataset folder
conforming to sample-data/dataset-contract.md.

RE2-TT has traces.csv AND metrics.json, ~68 services / ~300 ops. The
trace-based rcaeval-to-contract.py is hipstershop/gRPC-specific and will
not parse Train Ticket spans. This path therefore:
* takes USE (cpu/mem) and service-level RED (latency-50, error,
  workload->rate) directly from metrics.json — already aggregated
  per-service series, so no per-second telegraph noise;
* builds the topology generically from traces.csv parent->child
  serviceName edges (no operation-name parsing);
* synthesizes BTs as the recurring root-entry journeys: traces are
  clustered by (root service, set of services touched); each recurring
  shape becomes one BT whose steps mirror the representative span tree.

Usage:
    python rcaeval-tt-to-contract.py <rcaeval_case_dir> <out_dataset_dir>
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import yaml

USE_RESOURCES = {"cpu", "mem"}
RED_FROM = {"latency-50": "latency-50", "error": "error",
            "workload": "rate"}
MIN_EDGE_TRACES = 50      # drop one-off noise edges
MIN_CLUSTER = 20          # min traces for a BT shape


def parse_gt(case_name: str) -> tuple[str, str]:
    m = re.match(r"^re2tt_(.+)_(cpu|mem|disk|delay|loss|socket)_\d+$",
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

    metric_services = sorted({k.rsplit("_", 1)[0] for k in mj if "_" in k})
    red_services = {k[:-len("_latency-50")] for k in mj
                    if k.endswith("_latency-50")}
    kmr: list[dict] = []

    # ---- USE (cpu/mem) per service ----
    for svc in metric_services:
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

    # ---- topology + BT shapes from traces.csv (generic, service level) ----
    h, *rows = list(csv.reader((case_dir / "traces.csv").open()))
    ix = {n: i for i, n in enumerate(h)}
    by_id = {r[ix["spanID"]]: r for r in rows if r}
    edge_cnt: Counter = Counter()
    by_trace: dict[str, list] = defaultdict(list)
    for r in rows:
        if not r:
            continue
        by_trace[r[ix["traceID"]]].append(r)
        p = by_id.get(r[ix["parentSpanID"]])
        cs = r[ix["serviceName"]]
        if p is not None and p[ix["serviceName"]] != cs:
            edge_cnt[(p[ix["serviceName"]], cs)] += 1
    edges = {e for e, c in edge_cnt.items() if c >= MIN_EDGE_TRACES}
    children = defaultdict(set)
    for a, b in edges:
        children[a].add(b)

    # cluster traces by (root service, frozenset of services) shape
    shapes: dict[tuple, list[str]] = defaultdict(list)
    for tid, spans in by_trace.items():
        ids = {s[ix["spanID"]] for s in spans}
        roots = [s for s in spans if s[ix["parentSpanID"]] not in ids]
        if not roots:
            continue
        root_svc = roots[0][ix["serviceName"]]
        svcs = frozenset(s[ix["serviceName"]] for s in spans)
        shapes[(root_svc, svcs)].append(tid)
    kept = sorted(((len(v), k) for k, v in shapes.items()
                   if len(v) >= MIN_CLUSTER), reverse=True)[:8]

    all_services = sorted(set(metric_services)
                          | {s for e in edges for s in e})

    def op_id(svc, kind):
        return f"operation.{svc}.{kind}.{svc}"

    topo_services = []
    for svc in all_services:
        kinds = ["server"] + (["client"] if children.get(svc) else [])
        ops = [dict(entity_id=op_id(svc, k), operation_kind=k,
                    unique_name=op_id(svc, k), personal_name=f"{k}.{svc}")
               for k in kinds]
        topo_services.append(dict(entity_id=f"service.{svc}",
                                  archetype="microservice",
                                  unique_name=f"service.{svc}",
                                  personal_name=svc, operations=ops))
    topo_calls = [{"from": op_id(a, "client"), "to": op_id(b, "server"),
                   "type": "calls"} for a, b in sorted(edges)]

    bts, used = [], Counter()
    for _, (root_svc, svcs) in kept:
        base = re.sub(r"[^a-z0-9]+", "-",
                      root_svc.replace("ts-", "").replace("-service", ""))
        used[base] += 1
        bt_name = base if used[base] == 1 else f"{base}-{used[base]}"
        bt_id = f"business_transaction.{bt_name}"
        steps, counter = [], [0]

        def add(svc, kind, parent_sid):
            counter[0] += 1
            i = counter[0]
            sid = f"transaction_step.{bt_name}.S{i}"
            steps.append(dict(entity_id=sid, unique_name=sid,
                              personal_name=f"S{i}",
                              operation=op_id(svc, kind),
                              parent=parent_sid, frequency=1.0))
            if kind == "server" and svc in red_services:
                for mkey, mtype in RED_FROM.items():
                    col = f"{svc}_{mkey}"
                    if col not in mj:
                        continue
                    fn = f"{bt_name}.S{i}.{svc}.server.{svc}.{mtype}.csv"
                    _write_series(out_dir / "timeseries" / fn,
                                  [(p[0], p[1]) for p in mj[col]])
                    kmr.append(dict(
                        metric_id=f"{bt_name}.S{i}.{svc}.server.{svc}.{mtype}",
                        entity_id=sid, entity_type="operation",
                        operation_kind="server", metric_type=mtype,
                        business_transaction_id=bt_id, step_id=sid,
                        query="", anomaly_id="", file_name=fn))
            return sid

        # BFS the observed call graph restricted to this shape's services
        root_sid = add(root_svc, "server", None)
        seen = {root_svc}
        frontier = [(root_svc, root_sid)]
        while frontier:
            svc, psid = frontier.pop(0)
            for ch in sorted(children.get(svc, ())):
                if ch not in svcs or ch in seen:
                    continue
                seen.add(ch)
                cli = add(svc, "client", psid)
                ssid = add(ch, "server", cli)
                frontier.append((ch, ssid))
        bts.append(dict(entity_id=bt_id, unique_name=bt_id,
                         personal_name=bt_name, root_step=root_sid,
                         steps=steps))

    (out_dir / "topology" / "topology.yaml").write_text(yaml.safe_dump(
        dict(services=topo_services, calls=topo_calls,
             business_transactions=bts), sort_keys=False))

    with (out_dir / "key-metric-registry" /
          "key-metric-registry.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(kmr[0].keys()))
        w.writeheader()
        w.writerows(kmr)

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


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("case_dir", type=Path)
    ap.add_argument("out_dir", type=Path)
    a = ap.parse_args()
    convert(a.case_dir, a.out_dir)
