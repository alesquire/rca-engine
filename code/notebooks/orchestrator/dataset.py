"""Dataset — on-disk layout of one sample-data directory and all its I/O.

A `Dataset` knows where every artefact lives under the dataset root and how to
read or write it. Folder structure (per `sample-data/dataset-contract.md`):

    <path>/
      config.yaml
      key-metric-registry/key-metric-registry.csv
      topology/topology.yaml
      timeseries/<file_name>.csv      (one per KMR row, file_name is opaque)
      probes/<file_name>.csv          (optional, paired with timeseries)
      anomaly_events/*.yaml           (one event per file, UUID names)
      stories/*.yaml                  (one story per file; written by the pipeline)

The class is the single place that touches the filesystem so the orchestrator,
notebooks and tuning scripts share one consistent view.
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Tuple

import numpy as np
import pandas as pd

from dto.anomaly import AnomalyEvent, save_anomaly_events, load_anomaly_events
from dto.config import Config, load_config
from dto.kmr import MetricDefinition, load_kmr
from dto.probes import (
    load_probes as _load_probes_csv,
    compute_probes as _compute_probes,
    save_probes as _save_probes,
)
from dto.story import Story, save_stories
from dto.topology import Topology


class Dataset:
    """Sample-data folder accessor: paths + DTO loaders/savers in one place."""

    def __init__(self, path):
        self.path = Path(path)

    # ----- folder layout -----
    @property
    def config_path(self) -> Path:
        return self.path / "config.yaml"

    @property
    def kmr_path(self) -> Path:
        return self.path / "key-metric-registry" / "key-metric-registry.csv"

    @property
    def topology_path(self) -> Path:
        return self.path / "topology" / "topology.yaml"

    @property
    def timeseries_dir(self) -> Path:
        return self.path / "timeseries"

    @property
    def probes_dir(self) -> Path:
        return self.path / "probes"

    @property
    def anomaly_events_dir(self) -> Path:
        return self.path / "anomaly_events"

    @property
    def stories_dir(self) -> Path:
        return self.path / "stories"

    # ----- DTO loaders -----
    def load_config(self) -> Config:
        return load_config(self.config_path)

    def load_kmr(self) -> List[MetricDefinition]:
        return load_kmr(self.kmr_path)

    def load_topology(self) -> Topology:
        return Topology.load(self.topology_path)

    def load_timeseries(self, kmr: List[MetricDefinition]) -> Tuple[pd.DataFrame, List[MetricDefinition]]:
        """Read every metric whose file exists into one DataFrame keyed by metric_id.

        Returns `(metrics, loaded)` — the DataFrame (one column per `metric_id`
        plus a `time` column) and the subset of KMR entries whose timeseries
        was actually present (i.e. became a column in `metrics`).
        """
        columns: dict = {}
        loaded: List[MetricDefinition] = []
        for m in kmr:
            fpath = self.timeseries_dir / m.file_name
            if not fpath.exists():
                continue
            columns[m.metric_id] = pd.read_csv(fpath).set_index("time")["value"]
            loaded.append(m)
        metrics = pd.DataFrame(columns).reset_index().rename(columns={"index": "time"})
        metrics = metrics.replace([np.inf, -np.inf], np.nan).dropna(axis=1, how="all")
        loaded = [m for m in loaded if m.metric_id in metrics.columns]
        return metrics, loaded

    def load_probes(self, kmr: List[MetricDefinition]) -> pd.DataFrame:
        """Load pre-computed anomaly-score timeseries from `probes/`."""
        return _load_probes_csv(self.probes_dir, kmr)

    def compute_probes(self, metrics: pd.DataFrame, kmr: List[MetricDefinition],
                       baseline_until: int, save: bool = False) -> pd.DataFrame:
        """Compute anomaly-score probes from metric values (internal mode).
        
        If `save=True`, also writes the probes to disk under `probes/`.
        """
        probes = _compute_probes(metrics, kmr, baseline_until=baseline_until)
        if save:
            _save_probes(probes, kmr, self.probes_dir)
        return probes

    def load_anomaly_events(self) -> List[AnomalyEvent]:
        return load_anomaly_events(self.anomaly_events_dir)

    # ----- DTO savers -----
    def save_anomaly_events(self, events: List[AnomalyEvent]) -> None:
        save_anomaly_events(events, self.anomaly_events_dir)

    def save_stories(self, stories: List[Story]) -> None:
        save_stories(stories, self.stories_dir)
