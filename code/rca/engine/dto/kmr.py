"""Key-Metrics Registry — DTOs and CSV I/O.

KMR is the central catalog of metrics tracked by the RCA pipeline. Every row
maps one timeseries to its entity (Service or Operation), its kind (SERVER,
CLIENT, etc.), and its metric type (cpu, mem, latency-50, etc.), plus stubs
for business-transaction membership, PromQL query, and external anomaly_id.

`MetricDefinition` is the in-memory representation. `load_kmr` / `save_kmr`
read and write the on-disk CSV at `DATA_ROOT/key-metric-registry/key-metrics-registry.csv`.

**Entity types:**
- `SERVICE` — a microservice, database, or infrastructure component
- `OPERATION` — an endpoint or function provided/consumed by a service

**Operation kinds** (for OPERATION entities only):
- `SERVER` — incoming call (service provides)
- `CLIENT` — outgoing call (service consumes)
- `PRODUCER` — outgoing message publish
- `CONSUMER` — incoming message consume
- `INTERNAL` — internal operation (not part of cross-service call)

**Metric types:**
- USE metrics (for SERVICE): `cpu`, `mem` etc.
- RED metrics (for OPERATION): `rate`, `error`, `latency-50`, `latency-90`, etc.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import List, Optional

import pandas as pd


class EntityType(str, Enum):
    """Type of entity that owns a metric."""
    SERVICE = "service"
    OPERATION = "operation"


class OperationKind(str, Enum):
    """Kind of operation — direction of interaction.
    
    Matches OTel span-kind taxonomy:
    - SERVER: incoming call (service provides)
    - CLIENT: outgoing call (service consumes)
    - PRODUCER: outgoing message publish
    - CONSUMER: incoming message consume
    - INTERNAL: internal operation (not part of cross-service call)
    """
    SERVER = "server"
    CLIENT = "client"
    PRODUCER = "producer"
    CONSUMER = "consumer"
    INTERNAL = "internal"


class MetricType(str, Enum):
    """Type of metric.

    USE metrics (attach to Service):
    - cpu, mem, disk, network

    RED metrics (attach to Operation):
    - rate (requests/sec), error, latency-50, latency-90, latency-95, latency-99
    """
    # USE metrics
    CPU = "cpu"
    MEM = "mem"
    RESTARTS="restarts"
    AVAILABILITY="availability" # TODO: update metrics correlation
    LOGS_ERROR="logs_error"
    SATURATION="saturation"

    # RED metrics
    RATE = "rate"
    ERROR = "error"
    LATENCY_50 = "latency-50"
    LATENCY_90 = "latency-90"
    LATENCY_95 = "latency-95"

    @property
    def family(self) -> "MetricFamily":
        return _METRIC_TYPE_FAMILY[self]

    @property
    def rc_role(self) -> "RcRole":
        return _METRIC_TYPE_RC_ROLE[self]


class RcRole(str, Enum):
    """Causal role of a MetricType for the RCA algorithm.

    Defined by step.1.26 / [causal-algorithm-extensions.md §2](../../../root-cause-analysis/causal-algorithm-extensions.md).

    - TRIGGER: workload-driven (`rate`). Never a root cause; never enters
      teleport mass; rejected by the causality registry on either side.
    - RESOURCE: service's own headroom (`cpu`, `availability`, `restarts`,
      `logs_error`, `saturation`, `mem`). Can be RC only on its own service —
      via containment (microservice) or as a resource-Service call target (D5).
    - SYMPTOM: what users feel (`error`, `latency-*`). Can be RC only at the
      most-downstream failing node along the call chain.
    """
    TRIGGER = "trigger"
    RESOURCE = "resource"
    SYMPTOM = "symptom"


_METRIC_TYPE_RC_ROLE: dict[MetricType, RcRole] = {
    MetricType.RATE:         RcRole.TRIGGER,
    MetricType.CPU:          RcRole.RESOURCE,
    MetricType.MEM:          RcRole.RESOURCE,
    MetricType.AVAILABILITY: RcRole.RESOURCE,
    MetricType.RESTARTS:     RcRole.RESOURCE,
    MetricType.SATURATION:   RcRole.RESOURCE,
    MetricType.LOGS_ERROR:   RcRole.RESOURCE,
    MetricType.ERROR:        RcRole.SYMPTOM,
    MetricType.LATENCY_50:   RcRole.SYMPTOM,
    MetricType.LATENCY_90:   RcRole.SYMPTOM,
    MetricType.LATENCY_95:   RcRole.SYMPTOM,
}


def rc_role_of(metric_type) -> RcRole:
    """Return the RcRole for a MetricType (or its string value)."""
    mt = metric_type if isinstance(metric_type, MetricType) else MetricType(metric_type)
    return _METRIC_TYPE_RC_ROLE[mt]


class MetricFamily(str, Enum):
    """Semantic grouping of `MetricType` values for cross-metric similarity.

    Used by Story clustering (sim_metric) and by Graph RCA gates that need to
    distinguish triggers (rate) from symptoms (latency/error) and from
    resource pressure (use). Membership is fixed by `_METRIC_TYPE_FAMILY`.
    """
    LATENCY      = "latency"        # response-time symptom
    ERROR        = "error"          # reliability symptom (request error AND error-log volume)
    RATE         = "rate"           # request volume — trigger, not a fault
    USE          = "use"            # resource pressure: cpu / mem / saturation
    AVAILABILITY = "availability"   # availability drop / pod restarts


_METRIC_TYPE_FAMILY: dict[MetricType, MetricFamily] = {
    MetricType.LATENCY_50:  MetricFamily.LATENCY,
    MetricType.LATENCY_90:  MetricFamily.LATENCY,
    MetricType.LATENCY_95:  MetricFamily.LATENCY,
    MetricType.ERROR:       MetricFamily.ERROR,
    MetricType.LOGS_ERROR:  MetricFamily.ERROR,
    MetricType.RATE:        MetricFamily.RATE,
    MetricType.CPU:         MetricFamily.USE,
    MetricType.MEM:         MetricFamily.USE,
    MetricType.SATURATION:  MetricFamily.USE,
    MetricType.AVAILABILITY: MetricFamily.AVAILABILITY,
    MetricType.RESTARTS:    MetricFamily.AVAILABILITY,
}


def family_of(metric_type) -> MetricFamily:
    """Return the MetricFamily for a MetricType (or its string value)."""
    mt = metric_type if isinstance(metric_type, MetricType) else MetricType(metric_type)
    return _METRIC_TYPE_FAMILY[mt]


# Cross-family semantic compatibility for sim_metric (Story clustering).
# Missing/!=-listed pairs fall back to FAMILY_SIM_DEFAULT via family_sim().
FAMILY_SIM_DEFAULT: float = 0.3
FAMILY_SIM: dict[tuple[MetricFamily, MetricFamily], float] = {
    (MetricFamily.LATENCY,      MetricFamily.LATENCY):      1.0,
    (MetricFamily.ERROR,        MetricFamily.ERROR):        1.0,
    (MetricFamily.RATE,         MetricFamily.RATE):         0.5,
    (MetricFamily.USE,          MetricFamily.USE):          0.8,
    (MetricFamily.AVAILABILITY, MetricFamily.AVAILABILITY): 1.0,
    (MetricFamily.LATENCY,      MetricFamily.ERROR):        0.7,
    (MetricFamily.LATENCY,      MetricFamily.USE):          0.7,
    (MetricFamily.LATENCY,      MetricFamily.RATE):         0.4,
    (MetricFamily.ERROR,        MetricFamily.USE):          0.5,
    (MetricFamily.ERROR,        MetricFamily.RATE):         0.4,
    (MetricFamily.USE,          MetricFamily.RATE):         0.3,
    # availability (reliability/health) couples tightly to error, then to
    # latency and to use (resource exhaustion -> restarts/unavailability)
    (MetricFamily.AVAILABILITY, MetricFamily.ERROR):        0.8,
    (MetricFamily.AVAILABILITY, MetricFamily.LATENCY):      0.6,
    (MetricFamily.AVAILABILITY, MetricFamily.USE):          0.6,
}


def family_sim(fa: MetricFamily, fb: MetricFamily) -> float:
    """Symmetric cross-family similarity lookup."""
    return FAMILY_SIM.get((fa, fb), FAMILY_SIM.get((fb, fa), FAMILY_SIM_DEFAULT))

KMR_FIELDS = (
    "metric_id", "entity_id", "entity_type", "operation_kind", "metric_type",
    "business_transaction_id", "step_id", "query", "anomaly_id", "file_name",
)


@dataclass(frozen=True)
class MetricDefinition:
    metric_id: str              # metric id (per entity-contracts.md §KMR). Format: {entity_id}.{metric_type}
    entity_id: str              # entity id, format depends on entity_type
    entity_type: EntityType
    operation_kind: Optional[OperationKind]  # is relevant only for Operation type entities - can be server, client, consumer, producer, internal
    metric_type: MetricType     # one of fixed metric types: rate, cpu, errors etc.
    file_name: str = ""         # stored timeseries filename. FS-safe, opaque, independent of any other field (per entity-contracts.md §KMR)
    business_transaction_id: Optional[str] = None   # id of business transaction if this metric was captured as part of BT
    step_id: Optional[str] = None                   # id of particular step in business Transaction
    query: Optional[str] = None                     # PQL query to read metric value. should contain all parameters inside (i.e. not a template)
    anomaly_id: Optional[str] = None                # id of anomaly if static Anomaly Analyzer configuration was created. Is empty if probing was used w/o anomaly configuration creation

    @property
    def is_service(self) -> bool:
        return self.entity_type == EntityType.SERVICE

    @property
    def is_operation(self) -> bool:
        return self.entity_type == EntityType.OPERATION

    @classmethod
    def for_service(cls, entity_id: str, metric_type: MetricType, file_name: str) -> "MetricDefinition":
        return cls(
            metric_id=f"{entity_id}.{metric_type.value}",
            entity_id=entity_id,
            entity_type=EntityType.SERVICE,
            operation_kind=None,
            metric_type=metric_type,
            file_name=file_name,
        )

    @classmethod
    def for_operation(
        cls,
        service_name: str,
        operation_name: str,
        operation_kind: OperationKind,
        metric_type: MetricType,
        file_name: str,
    ) -> "MetricDefinition":
        """Create a MetricDefinition for an Operation entity.

        Entity ID format: {service_name}.{operation_kind}.{operation_name}
        Example: cartservice.server.GetCart
        """
        entity_id = f"{service_name}.{operation_kind.value}.{operation_name}"
        return cls(
            metric_id=f"{entity_id}.{metric_type.value}",
            entity_id=entity_id,
            entity_type=EntityType.OPERATION,
            operation_kind=operation_kind,
            metric_type=metric_type,
            file_name=file_name,
        )


def load_kmr(path: Path) -> List[MetricDefinition]:
    df = pd.read_csv(path).fillna("")
    if "file_name" not in df.columns:
        raise ValueError(f"KMR at {path} is missing required column 'file_name' (per entity-contracts.md §KMR)")
    out: List[MetricDefinition] = []
    for _, row in df.iterrows():
        entity_type = EntityType(row["entity_type"])
        operation_kind = None
        if entity_type == EntityType.OPERATION and row.get("operation_kind"):
            operation_kind = OperationKind(row["operation_kind"])
        out.append(MetricDefinition(
            metric_id=row["metric_id"],
            entity_id=row["entity_id"],
            entity_type=entity_type,
            operation_kind=operation_kind,
            metric_type=MetricType(row["metric_type"]),
            file_name=row["file_name"],
            business_transaction_id=(row["business_transaction_id"] or None),
            step_id=(row["step_id"] or None),
            query=(row["query"] or None),
            anomaly_id=(row["anomaly_id"] or None),
        ))
    return out


def save_kmr(definitions: List[MetricDefinition], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for m in definitions:
        rows.append({
            "metric_id": m.metric_id,
            "entity_id": m.entity_id,
            "entity_type": m.entity_type.value,
            "operation_kind": m.operation_kind.value if m.operation_kind else "",
            "metric_type": m.metric_type.value,
            "business_transaction_id": m.business_transaction_id or "",
            "step_id": m.step_id or "",
            "query": m.query or "",
            "anomaly_id": m.anomaly_id or "",
            "file_name": m.file_name,
        })
    pd.DataFrame(rows, columns=list(KMR_FIELDS)).to_csv(path, index=False)
