"""Config DTO and YAML I/O.

Loads scenario-binding configuration from `config.yaml` in the sample-data
directory: the time window for the dataset and (for BT-scoped notebooks) the
focus business-transaction whose case study the notebook narrates.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import yaml


@dataclass(frozen=True)
class SampleInterval:
    start_time: int
    end_time: int


@dataclass(frozen=True)
class RootCauseSpec:
    """Expected (ground-truth) root cause of a dataset, used to score RCA accuracy.

    Per entity-contracts.md §Dataset configuration. `operation_id` is set only when
    the root cause is in an operation; `metric_id` names the offending KMR metric.
    """
    service_id: str
    operation_id: Optional[str] = None
    metric_id: Optional[str] = None


@dataclass(frozen=True)
class Config:
    sample_interval: SampleInterval
    analysis_start_time: int
    # Focus BT for BT-scoped notebooks. None for non-BT datasets (service-and-operation).
    business_transaction_id: Optional[str] = None
    # If True, anomaly events are loaded from anomaly_events/ directory instead of being computed.
    external_anomalies: bool = False
    # Expected root cause for accuracy scoring. None when the dataset has no fault.
    rca: Optional[RootCauseSpec] = None


def load_config(path: Path) -> Config:
    """Load config from YAML file."""
    with open(path) as f:
        data = yaml.safe_load(f)
    rca_data = data.get("rca")
    rca = None
    if rca_data and rca_data.get("service_id"):
        rca = RootCauseSpec(
            service_id=rca_data["service_id"],
            operation_id=rca_data.get("operation_id") or None,
            metric_id=rca_data.get("metric_id") or None,
        )
    return Config(
        sample_interval=SampleInterval(
            start_time=data["sample_interval"]["start_time"],
            end_time=data["sample_interval"]["end_time"],
        ),
        analysis_start_time=data["first_incident_time"],
        business_transaction_id=data.get("business_transaction_id"),
        external_anomalies=data.get("external_anomalies", False),
        rca=rca,
    )
