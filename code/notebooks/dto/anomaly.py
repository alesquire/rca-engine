"""AnomalyEvent DTO and YAML persistence helpers.

Per entity-contracts.md §Anomaly Event: each event is stored as one YAML file with an
arbitrary, FS-valid name that carries no semantic information. The canonical anomaly
`id` (format ``{metric_id}.{timestamp}``) lives inside the YAML payload and is the
only handle consumers may use to identify the event. Filenames are NEVER parsed.

Supplementary fields (debug-only, not load-bearing for identification): `entity_id`,
`entity_type`, `metric_type`, `bt_id`, `step_id`. The metric is resolved via
`metric_id` against KMR.
"""
from __future__ import annotations

import dataclasses
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional
from enum import Enum

import yaml


class Lifecycle(str, Enum):
    OPEN="open"
    CLOSE="close"


@dataclass(frozen=True)
class AnomalyEvent:
    id: str                    # canonical anomaly id; format: {metric_id}.{timestamp}
    timestamp: int
    lifecycle: Lifecycle
    time_offset: int           # timestamp - INJECT_TIME (set by the caller; useful for cascade ordering)
    entity_id: str             # supplementary (debug). entity_id of the metric's owner
    entity_type: str           # supplementary (debug). 'service' | 'operation'
    metric_type: str           # supplementary (debug). metric_type of the underlying metric
    metric_id: str             # KMR id of the underlying MetricDefinition (load-bearing)
    value: float                # value measured when anomaly event was created
    prediction: float           # expected value-prediction from anomaly processor
    upper: float                # upper limit of the confidence interval
    lower: float                # lower limit of the confidence interval
    threshold: float           # threshold used to detect anomaly
    ratio: float                # ratio how value exceeds threshold
    anomaly_score: float
    bt_id: Optional[str] = None       # supplementary (debug). entity_id of BT if applicable
    step_id: Optional[str] = None     # supplementary (debug). entity_id of transaction_step if applicable


def _round_floats(d: dict, sig: int = 3) -> dict:
    """Round floats and convert Enum values to strings."""
    result = {}
    for k, v in d.items():
        if isinstance(v, float) and v != 0:
            result[k] = float(f"{v:.{sig}g}")
        elif isinstance(v, Enum):
            result[k] = v.value
        else:
            result[k] = v
    return result


def save_anomaly_events(events: List[AnomalyEvent], dir_path: Path, sig_digits: int = 3) -> None:
    """Write each event to a YAML file with an arbitrary (UUID) name. The directory
    is cleared first so stale files do not accumulate. Per contract, the filename
    carries no information — the anomaly `id` inside the payload is authoritative.
    """
    dir_path.mkdir(parents=True, exist_ok=True)
    for f in dir_path.iterdir():
        if f.is_file():
            f.unlink()
    for e in events:
        path = dir_path / f"{uuid.uuid4().hex}.yaml"
        payload = _round_floats(dataclasses.asdict(e), sig_digits)
        with open(path, "w") as fh:
            yaml.safe_dump(payload, fh, sort_keys=False)


def load_anomaly_events(dir_path: Path) -> List[AnomalyEvent]:
    """Read every *.yaml in the directory. Filenames are opaque — events are
    identified by the `id` field in the payload, not by their on-disk name.
    """
    out: List[AnomalyEvent] = []
    for fpath in sorted(dir_path.glob("*.yaml")):
        with open(fpath) as fh:
            data = yaml.safe_load(fh)
        out.append(AnomalyEvent(**data))
    return out
