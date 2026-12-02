"""Tunable coefficients of the RCA pipeline.

Every magic number that used to sit inline in `rca-case-study-bt.ipynb` lives
here, in one frozen dataclass, so step-1.24 tuning is a single edit site.
`RCAOrchestrator` takes an `RCAConstants` instance; pass a modified copy
(`dataclasses.replace(consts, theta=0.6)`) to sweep a parameter.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RCAConstants:
    # --- Anomaly detection (internal mode; unused when external_anomalies=true) ---
    # The z-score machinery below is detection-internal — every downstream
    # stage of the pipeline reads only `anomaly_score`.
    z_thresh: float = 2.5            # value > z_thresh * baseline_mean => anomaly
    anomaly_score_decay: float = 3.0  # k in severity squash 1 - exp(-ratio / k)
    anomaly_score_floor: float = 0.05  # minimum anomaly_score (used at detection and during Graph RCA)
    
    # --- Anomaly event generation (from probes) ---
    anomaly_threshold: float = 0.5   # threshold for OPEN/CLOSE event generation
    open_point_count: int = 2        # consecutive points >= threshold to trigger OPEN
    close_point_count: int = 3       # consecutive points < threshold to trigger CLOSE

    # --- Story construction: anomaly similarity (Part A) ---
    tau: float = 600.0               # temporal-decay constant (s) in sim_time = exp(-|dt|/tau)
    theta: float = 0.5               # similarity threshold to attach an anomaly to a Story
    w_time: float = 0.4              # weight of sim_time in the blended similarity
    w_topo: float = 0.3              # weight of sim_topo
    w_bt: float = 0.2                # weight of sim_bt
    w_metric: float = 0.1            # weight of sim_metric
    topo_max_depth: int = 5          # max hop distance counted by sim_topo (beyond => 0)

    # --- Graph RCA: edge weights (Part B) ---
    # `anomaly_score_floor` (above) is reused as the floor for the per-entity
    # anomaly_score in Graph RCA — same minimum value as detection.
    rate_trigger_kappa: float = 0.15  # down-weight for rate anomalies (rate is a trigger, not a fault)
    lambda_perim: float = 3.0        # USE-leads-RED boost: applied on containment edges (Op/Step -> owning Service) AND on op->resource-Service call edges (dst Service has no Operations: pg, redis, ...). See entity-contracts.md troubleshooting.edge_weights.
    n_min: int = 10                  # min samples to trust a Pearson correlation
    use_lead_max_lag: int = 5        # samples: search depth for USE leading RED
    use_lead_min_samples: int = 1    # min positive lead (samples) to call USE causal
    use_lead_min_corr: float = 0.30  # min lag-aligned |r| to trust the USE->RED lead

    # --- Graph RCA: Personalized PageRank ---
    restart_probability: float = 0.15    # ρ in the PPR update: teleport vs follow-edge probability
    max_iterations: int = 60             # PPR iteration cap
    convergence_threshold: float = 1e-6  # stop when the L1 step delta on visits_distribution falls below this

    # --- Verdict: D4 depth-bias tiebreak (causal-algorithm-extensions.md §4.4) ---
    depth_bias_tau: float = 0.85         # swap shallow symptom <-> deep resource when the perimeter_score gap is <= tau * perimeter(shallow)
