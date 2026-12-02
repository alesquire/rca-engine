#!/usr/bin/env python3
"""
Convert one RCAEval case directory (RE1/RE2/RE3 layout) into one dataset folder
that conforms to sample-data/dataset-contract.md.

Decisions (forced by the real RE2-OB data, see step.1.22 substep 1):
* USE metrics come from metrics.csv `<service>_<resource>` columns.
* Operation latency/error come from tracets_lat.csv / tracets_err.csv
  columns `<service>_<Operation>` (authoritative; request-rate is the
  per-interval non-null count of the latency series).
* A span's logical call is read from its OWN serviceName + gRPC operationName
  (`...hipstershop.CartService/AddItem` -> callee `cartservice`, method
  `AddItem`). This recovers edges even when the callee emits no spans
  (cartservice/adservice/shipping/redis have none). Health-check and
  OTel-export spans are dropped as infra noise; `frontendservice` -> `frontend`.
* Business transactions use refined Rule 1: a "journey" is a trace's call
  shape (set of backend ops under the single `frontend` HTTP root). Traces are
  clustered by shape; each recurring shape becomes one BT named by its most
  distinctive operation; steps mirror the span tree of the most complete trace
  in the cluster, frequency = fraction of cluster traces containing the edge.

Usage:
    python rcaeval-to-contract.py <rcaeval_case_dir> <out_dataset_dir> [--gt SERVICE_RESOURCE]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import yaml

_SVC_ALIAS = {"frontendservice": "frontend"}
_DROP_OP = re.compile(r"health|TraceService/Export", re.IGNORECASE)
_GRPC = re.compile(r"([A-Za-z]+)Service/([A-Za-z0-9_]+)")


def norm_service(name: str) -> str:
    return _SVC_ALIAS.get(name, name)


def parse_call(operation_name: str) -> tuple[str, str] | None:
    """`grpc.hipstershop.CartService/AddItem` -> ('cartservice','AddItem')."""
    if not operation_name or _DROP_OP.search(operation_name):
        return None
    m = _GRPC.search(operation_name)
    if not m:
        return None
    return f"{m.group(1).lower()}service", m.group(2)


def _write_series(path: Path, rows: list[tuple[int, float]]) -> None:
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time", "value"])
        w.writerows(rows)


def _read_csv(path: Path) -> tuple[list[str], list[list[str]]]:
    with path.open() as f:
        r = list(csv.reader(f))
    return r[0], r[1:]


def parse_ground_truth(case_name: str) -> tuple[str, str]:
    """`re2ob_checkoutservice_cpu_1` -> ('checkoutservice','cpu')."""
    m = re.match(r"^re\d(?:ob|ss|tt)_(.+)_"
                 r"(cpu|mem|disk|delay|loss|socket|f\d)_\d+$", case_name)
    if not m:
        return "unknown", "unknown"
    return norm_service(m.group(1)), m.group(2)


def convert(case_dir: Path, out_dir: Path, ground_truth: str | None) -> None:
    inject_time = int((case_dir / "analysis_start_time.txt").read_text().strip())
    gt_service, gt_fault = parse_ground_truth(case_dir.name)

    for sub in ("topology", "timeseries", "key-metric-registry",
                "anomaly_events"):
        (out_dir / sub).mkdir(parents=True, exist_ok=True)

    kmr: list[dict] = []
    services: dict[str, set[str]] = defaultdict(set)

    # ---- USE metrics from metrics.json (only MetricType-valid resources) ----
    mj = json.loads((case_dir / "metrics.json").read_text())
    first = next(iter(mj.values()))
    ts_all = [int(p[0]) for p in first]
    t_start, t_end = min(ts_all), max(ts_all)

    USE_RESOURCES = {"cpu", "mem"}
    for col, series in mj.items():
        svc, _, resource = col.rpartition("_")
        svc = norm_service(svc)
        if svc in ("frontend-external",) or resource not in USE_RESOURCES:
            continue
        services[svc]
        mid, fname = f"{svc}.{resource}", f"{svc}.{resource}.csv"
        _write_series(out_dir / "timeseries" / fname,
                      [(int(p[0]), float(p[1])) for p in series])
        kmr.append(dict(metric_id=mid, entity_id=f"service.{svc}",
                        entity_type="service", operation_kind="",
                        metric_type=resource, business_transaction_id="",
                        step_id="", query="", anomaly_id="", file_name=fname))

    # ---- parse traces ----
    th, trows = _read_csv(case_dir / "traces.csv")
    ix = {n: k for k, n in enumerate(th)}
    by_trace: dict[str, list[list[str]]] = defaultdict(list)
    for row in trows:
        by_trace[row[ix["traceID"]]].append(row)

    # ---- RED per server operation, bucketed per second from spans ----
    red_lat: dict[tuple, dict[int, list]] = defaultdict(lambda: defaultdict(list))
    red_err: dict[tuple, Counter] = defaultdict(Counter)
    red_cnt: dict[tuple, Counter] = defaultdict(Counter)
    for r in trows:
        if not r:
            continue
        opn = r[ix["operationName"]]
        csvc = norm_service(r[ix["serviceName"]])
        call = parse_call(opn)
        if call is None:
            if not (csvc == "frontend" and opn == "frontend"):
                continue
            key = ("frontend", "frontend")
        else:
            callee, meth = call
            if csvc != callee:        # client side; RED emitted on server only
                continue
            key = (csvc, meth)
        try:
            sec = int(r[ix["startTimeMillis"]]) // 1000
        except (ValueError, KeyError):
            continue
        red_cnt[key][sec] += 1
        try:
            if float(r[ix["statusCode"]]) != 0.0:
                red_err[key][sec] += 1
        except ValueError:
            pass
        try:
            red_lat[key][sec].append(float(r[ix["duration"]]))
        except ValueError:
            pass
    grid = list(range(t_start, t_end + 1))

    edges: set[tuple[str, str, str, str]] = set()
    op_global: Counter[tuple[str, str]] = Counter()  # (svc,op) -> #traces
    trace_shapes: dict[str, frozenset] = {}
    trace_trees: dict[str, dict] = {}  # tid -> {root_spanid, span:{id->(csvc,callee,meth,parent)}}

    for tid, spans in by_trace.items():
        span_by_id = {s[ix["spanID"]]: s for s in spans}
        nodes, root = {}, None
        for s in spans:
            csvc = norm_service(s[ix["serviceName"]])
            opn = s[ix["operationName"]]
            call = parse_call(opn)
            if call is None and not (csvc == "frontend" and opn == "frontend"):
                continue
            nodes[s[ix["spanID"]]] = dict(
                csvc=csvc, callee=call[0] if call else None,
                meth=call[1] if call else "frontend",
                parent=s[ix["parentSpanID"]])
            if csvc == "frontend" and opn == "frontend":
                root = s[ix["spanID"]]
        if root is None:
            continue
        shape = set()
        for n in nodes.values():
            if n["callee"] and n["callee"] != n["csvc"]:
                edges.add((n["csvc"], n["meth"], n["callee"], n["meth"]))
                services[n["csvc"]].add(n["meth"])
                services[n["callee"]].add(n["meth"])
                shape.add((n["callee"], n["meth"]))
        for so in shape:
            op_global[so] += 1
        trace_shapes[tid] = frozenset(shape)
        trace_trees[tid] = dict(root=root, nodes=nodes)

    # ---- cluster traces by call shape (refined Rule 1) ----
    clusters: dict[frozenset, list[str]] = defaultdict(list)
    for tid, sh in trace_shapes.items():
        if sh:
            clusters[sh].append(tid)
    # keep recurring shapes only (drop one-off noise)
    kept = sorted([(len(v), k) for k, v in clusters.items()
                   if len(v) >= 2], reverse=True)

    # Name each BT by its most *distinctive* frontend entry call, not its
    # most frequent one. GetProduct is on almost every page, so frequency
    # collapses every BT to "getproduct"; instead score each frontend entry
    # op by how few BTs it appears in (cluster document frequency) — a rare
    # op like PlaceOrder uniquely identifies the checkout journey.
    def _fe_ops(tids: list[str]) -> Counter:
        c: Counter = Counter()
        for t in tids:
            for n in trace_trees[t]["nodes"].values():
                if (n["csvc"] == "frontend" and n["callee"]
                        and n["callee"] != "frontend"):
                    c[n["meth"]] += 1
        return c

    shape_fe = {sh: _fe_ops(clusters[sh]) for _, sh in kept}
    cluster_df: Counter = Counter()
    for c in shape_fe.values():
        for op in c:
            cluster_df[op] += 1

    def emit_red(bt_name, sidx, svc, op, parent_sid, bt_id):
        sid = f"transaction_step.{bt_name}.S{sidx}"
        key = (svc, op)
        for mt in ("rate", "latency-50", "error"):
            fname = f"{bt_name}.S{sidx}.{svc}.server.{op}.{mt}.csv"
            if mt == "rate":
                rows = [(t, float(red_cnt[key].get(t, 0))) for t in grid]
            elif mt == "error":
                rows = [(t, float(red_err[key].get(t, 0))) for t in grid]
            else:
                rows = [(t, statistics.median(red_lat[key][t])
                         if red_lat[key].get(t) else 0.0) for t in grid]
            _write_series(out_dir / "timeseries" / fname, rows)
            kmr.append(dict(
                metric_id=f"{bt_name}.S{sidx}.{svc}.server.{op}.{mt}",
                entity_id=sid, entity_type="operation",
                operation_kind="server", metric_type=mt,
                business_transaction_id=bt_id, step_id=sid,
                query="", anomaly_id="", file_name=fname))
        return sid

    bts, used_names = [], Counter()
    for _, shape in kept:
        tids = clusters[shape]
        rep = max(tids, key=lambda t: len(trace_trees[t]["nodes"]))
        tree = trace_trees[rep]
        fe = shape_fe[shape]
        # least common across BTs wins; tie-break by higher in-cluster
        # count then name, for deterministic output
        anchor_op = (min(fe, key=lambda o: (cluster_df[o], -fe[o], o))
                     if fe else "journey")
        base = re.sub(r"[^a-z0-9]+", "-", anchor_op.lower()).strip("-")
        used_names[base] += 1
        bt_name = base if used_names[base] == 1 else f"{base}-{used_names[base]}"
        bt_id = f"business_transaction.{bt_name}"

        nodes = tree["nodes"]
        children = defaultdict(list)
        for sid_, n in nodes.items():
            children[n["parent"]].append(sid_)

        steps, counter = [], [0]
        cluster_edges = Counter()  # distinct traces containing the edge
        for t in tids:
            seen_e = {(n["csvc"], n["callee"], n["meth"])
                      for n in trace_trees[t]["nodes"].values()
                      if n["callee"] and n["callee"] != n["csvc"]}
            for e in seen_e:
                cluster_edges[e] += 1

        def add(svc, kind, op, parent_sid, freq):
            counter[0] += 1
            i = counter[0]
            sid = f"transaction_step.{bt_name}.S{i}"
            steps.append(dict(entity_id=sid, unique_name=sid,
                              personal_name=f"S{i}",
                              operation=f"operation.{svc}.{kind}.{op}",
                              parent=parent_sid, frequency=round(freq, 3)))
            if kind == "server":
                emit_red(bt_name, i, svc, op, parent_sid, bt_id)
            return sid

        root_sid = add("frontend", "server", "frontend", None, 1.0)

        def walk(span_id, parent_sid):
            n = nodes[span_id]
            cur = parent_sid
            if n["callee"] and n["callee"] != n["csvc"]:
                freq = min(1.0, cluster_edges[(n["csvc"], n["callee"],
                                                n["meth"])] / len(tids))
                cli = add(n["csvc"], "client", n["meth"], parent_sid, freq)
                cur = add(n["callee"], "server", n["meth"], cli, freq)
            for ch in children.get(span_id, []):
                walk(ch, cur)

        for ch in children.get(tree["root"], []):
            walk(ch, root_sid)

        bts.append(dict(entity_id=bt_id, unique_name=bt_id,
                         personal_name=bt_name, root_step=root_sid,
                         steps=steps))

    # main BT = the one exercising the ground-truth service (the scenario
    # the dataset is built to test); fall back to the largest journey.
    def _touches_gt(b: dict) -> bool:
        return any(s["operation"].split(".", 3)[1] == gt_service
                   for s in b["steps"])

    if bts:
        gt_bts = [b for b in bts if _touches_gt(b)]
        main_bt = max(gt_bts or bts,
                      key=lambda b: len(b["steps"]))["personal_name"]
    else:
        main_bt = ""

    # ensure every operation referenced by a BT step exists in topology
    for b in bts:
        for s in b["steps"]:
            _, bsvc, _bkind, bop = s["operation"].split(".", 3)
            services[bsvc].add(bop)

    # ---- topology ----
    topo_services = []
    for svc in sorted(services):
        ops = [dict(entity_id=f"operation.{svc}.{k}.{op}", operation_kind=k,
                    unique_name=f"operation.{svc}.{k}.{op}",
                    personal_name=f"{k}.{op}")
               for op in sorted(services[svc]) for k in ("server", "client")]
        topo_services.append(dict(entity_id=f"service.{svc}",
                                  archetype="microservice",
                                  unique_name=f"service.{svc}",
                                  personal_name=svc, operations=ops))
    topo_calls = [{"from": f"operation.{cs}.client.{co}",
                   "to": f"operation.{ts}.server.{to}", "type": "calls"}
                  for (cs, co, ts, to) in sorted(edges)]
    (out_dir / "topology" / "topology.yaml").write_text(yaml.safe_dump(
        dict(services=topo_services, calls=topo_calls,
             business_transactions=bts), sort_keys=False))

    kmr_path = out_dir / "key-metric-registry" / "key-metric-registry.csv"
    with kmr_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(kmr[0].keys()))
        w.writeheader()
        w.writerows(kmr)

    (out_dir / "config.yaml").write_text(yaml.safe_dump(dict(
        sample_interval=dict(start_time=t_start, end_time=t_end),
        first_incident_time=inject_time,
        business_transaction_id=main_bt,
        external_anomalies=False), sort_keys=False))
    (out_dir / "meta.yaml").write_text(yaml.safe_dump(dict(
        source="RCAEval", source_case=case_dir.name,
        ground_truth=f"{gt_service}_{gt_fault}",
        gt_service=gt_service, gt_fault=gt_fault,
        inject_time=inject_time), sort_keys=False))

    print(f"services={len(topo_services)} calls={len(topo_calls)} "
          f"bts={len(bts)} ({[b['personal_name'] for b in bts]}) "
          f"kmr={len(kmr)} -> {out_dir}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("case_dir", type=Path)
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--gt", default=None)
    a = ap.parse_args()
    convert(a.case_dir, a.out_dir, a.gt)
