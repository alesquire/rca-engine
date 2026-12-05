"""Probes — anomaly-score timeseries DTO.

A probe is a per-metric, per-timestamp anomaly score in `[0, 1]` produced by the
external anomaly-detection engine. The on-disk layout is one CSV per metric in
`DATA_ROOT/probes/<file_name>`, where `<file_name>` matches the corresponding
KMR `MetricDefinition.file_name` exactly. The CSV must carry a `time` column
(epoch seconds, same cadence as the metric file) and an `anomaly_score` column;
all other columns are ignored.

In external mode (`config.external_anomalies: true`) probes are loaded from
disk. In internal mode they are computed in-notebook from the metric values
themselves via `compute_probes` using the legacy `1 - exp(-ratio/3)` formula
with `ratio = value / mean(baseline)`.

Both functions return a DataFrame of identical shape to the metric `data`
frame produced in cell 5: column `time` plus one column per `metric_id`,
indexed positionally. This lets the notebook do `probes[m.metric_id]` exactly
the way it does `data[m.metric_id]`.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import List

import numpy as np
import pandas as pd

from .kmr import MetricDefinition


PROBE_TIME_COL = "time"
PROBE_SCORE_COL = "anomaly_score"
ANOMALY_SCORE_FLOOR = 0.05


def save_probes(probes: pd.DataFrame, kmr: List[MetricDefinition], probes_dir: Path) -> None:
    """Save anomaly-score probes to `<probes_dir>/<file_name>.csv` for each metric.
    
    Creates the directory if it doesn't exist. Each metric gets its own CSV file
    with `time` and `anomaly_score` columns. The filename matches `MetricDefinition.file_name`.
    """
    probes_dir.mkdir(parents=True, exist_ok=True)
    for m in kmr:
        if m.metric_id not in probes.columns:
            continue
        fpath = probes_dir / m.file_name
        out_df = probes[[PROBE_TIME_COL, m.metric_id]].copy()
        out_df = out_df.rename(columns={m.metric_id: PROBE_SCORE_COL})
        out_df.to_csv(fpath, index=False)


def load_probes(probes_dir: Path, kmr: List[MetricDefinition]) -> pd.DataFrame:
    """Load `<probes_dir>/<file_name>` for every metric in `kmr` whose file exists.

    Returns a DataFrame with one `time` column (taken from the first probe file
    encountered) and one column per `metric_id` carrying its anomaly_score. Probe
    files without `time` or `anomaly_score` columns raise; extra columns are
    silently dropped.
    """
    columns: dict[str, pd.Series] = {}
    base_index: pd.Index | None = None
    for m in kmr:
        fpath = probes_dir / m.file_name
        if not fpath.exists():
            continue
        df = pd.read_csv(fpath)
        if PROBE_TIME_COL not in df.columns or PROBE_SCORE_COL not in df.columns:
            raise ValueError(
                f"probe file {fpath} must have columns "
                f"'{PROBE_TIME_COL}' and '{PROBE_SCORE_COL}'"
            )
        series = df.set_index(PROBE_TIME_COL)[PROBE_SCORE_COL]
        if base_index is None:
            base_index = series.index
        columns[m.metric_id] = series
    if base_index is None:
        return pd.DataFrame({PROBE_TIME_COL: []})
    out = pd.DataFrame(columns)
    out = out.reset_index().rename(columns={"index": PROBE_TIME_COL})
    return out


def compute_probes(
    data: pd.DataFrame,
    kmr: List[MetricDefinition],
    baseline_until: int,
) -> pd.DataFrame:
    """Compute the fallback anomaly_score timeseries from metric values.

    `baseline_until` is the boundary (exclusive) of the pre-incident baseline
    used to estimate the mean `mu` per metric. anomaly_score is the legacy
    `max(ANOMALY_SCORE_FLOOR, 1 - exp(-value/mu / 3))` applied row-wise; metrics
    whose baseline mean is non-positive or unavailable are filled with
    `ANOMALY_SCORE_FLOOR`.
    
    For inverse metrics (availability, restarts) where lower value = worse,
    the formula is inverted: when value drops significantly below mu, score → 1.
    
    Special case: when baseline mean = 0 (e.g., error metrics with no errors in baseline),
    any positive value during incident is treated as maximum anomaly (score = 1.0).
    """
    from .kmr import MetricFamily, family_of
    
    baseline = data[data[PROBE_TIME_COL] < baseline_until]
    out: dict[str, pd.Series] = {PROBE_TIME_COL: data[PROBE_TIME_COL]}
    for m in kmr:
        if m.metric_id not in data.columns:
            continue
        mu = float(baseline[m.metric_id].mean()) if m.metric_id in baseline.columns else 0.0
        if not mu or mu <= 0 or not math.isfinite(mu):
            # Special case: baseline mean is 0 (e.g., error metrics with no errors in baseline)
            # If value > 0 during incident, treat as maximum anomaly
            values = data[m.metric_id]
            if (values > 0).any():
                # Create score series: 1.0 for positive values, ANOMALY_SCORE_FLOOR for zero/NaN
                out[m.metric_id] = pd.Series(ANOMALY_SCORE_FLOOR, index=data.index)
                out[m.metric_id] = out[m.metric_id].where(values <= 0, 1.0)
            else:
                out[m.metric_id] = pd.Series(ANOMALY_SCORE_FLOOR, index=data.index)
            continue
        
        # Check if this is an inverse metric (availability family)
        metric_family = family_of(m.metric_type)
        is_inverse = metric_family == MetricFamily.AVAILABILITY
        
        if is_inverse:
            # For availability: value=mu (normal) => score~0, value=0 (down) => score=1
            # Use ratio = (mu - value) / mu = 1 - value/mu
            # When value=mu: ratio=0 => score = 1 - exp(0) = 0
            # When value=0: ratio=1 => score = 1 - exp(-1/3) ≈ 0.28
            # When value<0 (impossible but safe): ratio>1 => score → 1
            ratios = (mu - data[m.metric_id]) / mu
            # Clip ratios to [0, 1] to handle any unexpected values
            ratios = ratios.clip(lower=0, upper=1)
            anomaly_scores = 1.0 - np.exp(-ratios / 0.3)  # Stronger response to drops
            # For value=0: ratio=1, score = 1 - exp(-1/0.3) = 1 - exp(-3.33) ≈ 0.96
        else:
            # Standard metrics: higher value = more anomalous
            ratios = data[m.metric_id] / mu
            anomaly_scores = 1.0 - np.exp(-ratios / 3.0)
        
        out[m.metric_id] = anomaly_scores.clip(lower=ANOMALY_SCORE_FLOOR)
    return pd.DataFrame(out)
