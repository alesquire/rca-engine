"""Consistency check between topology, KMR, anomaly_events and the contract.

Verifies:
* All MetricType values in KMR are recognised by the contract enum
  (no obsolete 'workload'/'duration').
* Every KMR entity_id (operation/service) resolves to a node in topology.
* Every KMR step_id resolves to a step in its BT.
* Every BT step.operation references a real operation entity_id.
* Every step uniquely identifies itself within the BT.
* All anomaly_events reference KMR metric_ids and topology entity_ids.
* metric_family accepts every MetricType used by the dataset.
"""
from __future__ import annotations
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dto.kmr import load_kmr, MetricType, EntityType
from dto.topology import Topology
from dto.anomaly import load_anomaly_events

DEFAULT_DATA = PROJECT_ROOT / "data" / "sample-data" / "sample-data-bt"

# --- replicate notebook's metric_family for verification ---
def metric_family(metric_type):
    mt = metric_type if isinstance(metric_type, MetricType) else MetricType(metric_type)
    if mt in (MetricType.LATENCY_50, MetricType.LATENCY_90, MetricType.LATENCY_95):
        return 'latency'
    if mt in (MetricType.ERROR, MetricType.LOGS_ERROR):
        return 'error'
    if mt is MetricType.RATE:
        return 'rate'
    if mt in (MetricType.AVAILABILITY, MetricType.RESTARTS):
        return 'availability'
    return 'use'


def main():
    errors: list[str] = []

    data = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DEFAULT_DATA
    print(f"dataset: {data}")

    kmr = load_kmr(data / "key-metric-registry" / "key-metric-registry.csv")
    print(f"KMR rows: {len(kmr)}")

    topo_bt = Topology.load(data / "topology" / "topology.yaml")
    topo = topo_bt
    print(f"services: {len(topo.services)}; operations: {len(topo.operation_ids)}; "
          f"BTs: {len(topo_bt.business_transactions)}")

    svc_ids = set(topo.service_ids)
    op_ids = set(topo.operation_ids)
    valid_entity_ids = svc_ids | op_ids
    bt_ids = set(topo_bt.business_transactions)
    step_ids = {sid for bt in topo_bt.business_transactions.values() for sid in bt.steps}

    # 1. all MetricType values valid (load_kmr already raises on unknown)
    used_mts = {m.metric_type for m in kmr}
    print(f"distinct metric_types in KMR: {sorted(m.value for m in used_mts)}")

    # 2. entity_id refs
    for m in kmr:
        if m.entity_id not in valid_entity_ids:
            errors.append(f"KMR {m.metric_id}: entity_id {m.entity_id} not in topology")
        if m.business_transaction_id and m.business_transaction_id not in bt_ids:
            errors.append(f"KMR {m.metric_id}: bt_id {m.business_transaction_id} not in topology")
        if m.step_id and m.step_id not in step_ids:
            errors.append(f"KMR {m.metric_id}: step_id {m.step_id} not in topology")
        # contract: metric belongs to Service or Operation, never to Step/BT
        if m.entity_type == EntityType.SERVICE and m.entity_id not in svc_ids:
            errors.append(f"KMR {m.metric_id}: typed service but not a service")
        if m.entity_type == EntityType.OPERATION and m.entity_id not in op_ids:
            errors.append(f"KMR {m.metric_id}: typed operation but not an operation")

    # 3. step.operation / step.service references must exist
    svc_ids = {s.entity_id for s in topo.services}
    for bt in topo_bt.business_transactions.values():
        for s in bt.steps.values():
            if s.targets_service:
                if s.service_id not in svc_ids:
                    errors.append(f"BT {bt.entity_id} step {s.entity_id}: service {s.service_id} not in topology")
            else:
                if s.operation_id not in op_ids:
                    errors.append(f"BT {bt.entity_id} step {s.entity_id}: operation {s.operation_id} not in topology")
            if s.parent_id is not None and s.parent_id not in bt.steps:
                errors.append(f"BT {bt.entity_id} step {s.entity_id}: parent {s.parent_id} not in BT")

    # 4. unique_name uniqueness (natural_id mode requires it)
    all_unique = [s.unique_name for s in topo.services] + \
                 [op.unique_name for s in topo.services for op in s.operations] + \
                 [bt.unique_name for bt in topo_bt.business_transactions.values()] + \
                 [st.unique_name for bt in topo_bt.business_transactions.values() for st in bt.steps.values()]
    dups = {x for x in all_unique if all_unique.count(x) > 1}
    if dups:
        errors.append(f"duplicate unique_names: {dups}")
    # 5. entity_id == unique_name (natural_id)
    for s in topo.services:
        if s.entity_id != s.unique_name:
            errors.append(f"service.entity_id != unique_name: {s.entity_id} vs {s.unique_name}")
        for op in s.operations:
            if op.entity_id != op.unique_name:
                errors.append(f"op.entity_id != unique_name: {op.entity_id} vs {op.unique_name}")
    for bt in topo_bt.business_transactions.values():
        if bt.entity_id != bt.unique_name:
            errors.append(f"bt.entity_id != unique_name: {bt.entity_id} vs {bt.unique_name}")
        for st in bt.steps.values():
            if st.entity_id != st.unique_name:
                errors.append(f"step.entity_id != unique_name: {st.entity_id} vs {st.unique_name}")

    # 6. metric_id format = {entity_id}.[bt_id].[step_id].{metric_type}
    for m in kmr:
        parts = [m.entity_id]
        if m.business_transaction_id:
            parts.append(m.business_transaction_id)
        if m.step_id:
            parts.append(m.step_id)
        parts.append(m.metric_type.value)
        expected = ".".join(parts)
        if m.metric_id != expected:
            errors.append(f"KMR metric_id format mismatch: {m.metric_id}\n  expected: {expected}")

    # 7. anomaly events reference KMR metric_ids
    kmr_mids = {m.metric_id for m in kmr}
    evs_dir = data / "anomaly_events"
    evs = load_anomaly_events(evs_dir) if evs_dir.exists() else []
    print(f"anomaly_events: {len(evs)}")
    for ev in evs:
        if ev.metric_id not in kmr_mids:
            errors.append(f"anomaly_event {ev.id}: metric_id {ev.metric_id} not in KMR")
        if ev.entity_id not in valid_entity_ids:
            errors.append(f"anomaly_event {ev.id}: entity_id {ev.entity_id} not in topology")

    # 8. metric_family runs for every metric_type in KMR
    fams = {m.metric_type.value: metric_family(m.metric_type) for m in kmr}
    print(f"metric_family: {fams}")

    if errors:
        print(f"\nFAIL ({len(errors)} errors):")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)
    else:
        print("\nOK - dataset is consistent with topology, KMR and contract.")


if __name__ == "__main__":
    main()
