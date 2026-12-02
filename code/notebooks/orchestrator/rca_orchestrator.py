"""RCAOrchestrator — the BT-scoped RCA pipeline as a single class.

All calculation logic from `rca-case-study-bt.ipynb` runs here; the notebook
keeps only visualization. The orchestrator receives a `Dataset` (or a path,
which it wraps in one), loads every DTO through it once in the constructor,
and exposes the pipeline as ordered methods plus a one-shot `calculate()`:

    load (ctor) -> detect_anomalies -> build_stories -> select_story
                -> build_ppr_graph -> normalize_transitions
                -> run_pagerank -> create_verdict

Story construction (Part A) is delegated to `StoryBuilder`; folder structure
and I/O are encapsulated in `Dataset`; Graph RCA (Part B) and the rest of the
orchestration live here. Tunable coefficients come from `RCAConstants`.
"""
from __future__ import annotations

import warnings
from collections import defaultdict
from pathlib import Path
from dataclasses import dataclass
from typing import List, Optional, Union

import networkx as nx
import numpy as np
import pandas as pd

# Suppress expected numpy warnings from correlation calculations when
# series have zero/constant variance — these cases are handled explicitly.
warnings.filterwarnings("ignore", category=RuntimeWarning, module="numpy.lib.function_base")

from dto.anomaly import AnomalyEvent, Lifecycle
from dto.kmr import MetricType, MetricFamily, RcRole, family_of, rc_role_of
from orchestrator.causality_registry import CausalityRegistry, CausalityRule, default_registry
from dto.story import (
    CorrelationWindowTrace,
    DstAnomalyCandidate,
    EdgeWeightTrace,
    EdgeWeightValue,
    EntityVisits,
    MetricPairCandidate,
    PPRTrace,
    Story,
    TransitionMatrixEntry,
    UncorrelatedEdge,
    WeightedAnomalyScore,
)
from dto.verdict import RootCauseCandidate, Verdict, build_perimeter_rankings


@dataclass(frozen=True)
class AccuracyResult:
    """Outcome of comparing the verdict's top-K candidates to the ground-truth
    `rca` block in `config.yaml`. `rank` is the 1-based position at which the
    expected root cause is found in `Verdict.root_cause` (None ⇒ miss or no
    verdict). `has_ground_truth` is False for datasets whose config omits the
    `rca` block — those should be excluded from AC@k aggregates."""
    has_ground_truth: bool
    rank: Optional[int]
    k: int                              # how many candidates were available


@dataclass
class StorySelectionEntry:
    """One row in the story-selection trace produced by `calculate()`.

    The orchestrator runs the PPR pipeline on every Story and picks the one
    whose top-1 candidate carries the highest `perimeter_score`. This entry
    records what each Story's verdict looked like so callers can see WHY
    a particular Story was chosen (or rejected) without re-running the
    pipeline.
    """
    story_id: str
    bt_id: Optional[str]
    anomalies: int
    top_service_id: Optional[str]
    top_operation_id: Optional[str]
    top_metric_type: Optional[str]
    top_score: float
    top_perimeter_score: float
    winner: bool = False
from utils.ppr_graph import build_ppr_graph, MetricKeyTopology

from .dataset import Dataset
from .rca_constants import RCAConstants
from .story_builder import StoryBuilder

# Metric types considered by the internal anomaly-detection mode (cell 7).
DETECT_METRIC_TYPES = {MetricType.CPU, MetricType.LATENCY_50, MetricType.LATENCY_90, MetricType.AVAILABILITY}


class RCAOrchestrator:
    """Runs Story Construction + Graph RCA on one dataset."""

    # ----- construction & one-shot loading -----------------------------------
    def __init__(self, dataset: Union[Dataset, str, Path],
                 constants: Optional[RCAConstants] = None):
        self.dataset = dataset if isinstance(dataset, Dataset) else Dataset(dataset)
        self.constants = constants or RCAConstants()
        # D3 — causality registry. Source of truth for per-pair eligibility
        # and γ. Replaces the inlined `_compatible_pair` filter; runs alongside
        # the existing `λ_perim` boost until step.1.27 retires the latter.
        self.causality_registry: CausalityRegistry = default_registry()

        # results, filled by the pipeline methods
        self.anomaly_events: Optional[List[AnomalyEvent]] = None
        self.stories: Optional[List[Story]] = None
        self.story: Optional[Story] = None
        self.gs: Optional[nx.DiGraph] = None
        self.correlation_window: Optional[pd.DataFrame] = None
        self.correlation_window_start: Optional[int] = None   # unix-seconds, set in build_ppr_graph()
        self.correlation_window_end: Optional[int] = None     # unix-seconds, set in build_ppr_graph()
        self.edge_weights: dict = {}
        # PPR-graph node order. `transition_matrix` and `visits_distribution`
        # are indexed by position in this list; `node_to_index` is the reverse
        # lookup entity_id -> row/column index.
        self.nodes: List[str] = []
        self.node_to_index: dict = {}
        self.transition_matrix: Optional[np.ndarray] = None     # P, row-stochastic, shape (N, N)
        self.visits_distribution: Optional[np.ndarray] = None   # π, stationary distribution, length N
        self.structural_root: Optional[str] = None
        # Per-dataset trace of story selection — populated by `calculate()`.
        # Holds one StorySelectionEntry per Story that went through the PPR
        # pipeline; the entry with `winner=True` corresponds to `self.story`.
        self.story_selection: List[StorySelectionEntry] = []

        self._load()
        # Part A (anomaly similarity + clustering) lives in its own class.
        self.story_builder = StoryBuilder(self.topology, self.constants)

    def _load(self) -> None:
        """Pull config, KMR, timeseries, probes and topology from the Dataset — once."""
        self.config = self.dataset.load_config()
        self.analysis_start_time = self.config.analysis_start_time

        self.kmr = self.dataset.load_kmr()
        self.metrics, self.loaded = self.dataset.load_timeseries(self.kmr)

        if self.config.external_anomalies:
            self.probes = self.dataset.load_probes(self.loaded)
        else:
            self.probes = self.dataset.compute_probes(
                self.metrics, self.loaded, baseline_until=self.analysis_start_time, save=True)

        self.topology = self.dataset.load_topology()

    # ----- BT firing partition (read by the notebook plots) ------------------
    @property
    def bts_with_anomalies(self) -> List[str]:
        return sorted({a.bt_id for a in (self.anomaly_events or []) if a.bt_id})

    @property
    def use_anomaly_count(self) -> int:
        return sum(1 for a in (self.anomaly_events or []) if not a.bt_id)

    @property
    def bts_silent(self) -> List[str]:
        return sorted(set(self.topology.business_transactions) - set(self.bts_with_anomalies))

    # ----- step 1: anomaly detection (cell 7) --------------------------------
    def detect_anomalies(self) -> List[AnomalyEvent]:
        """Load pre-computed anomaly events, or compute them internally.

        Normalises the event stream for Story Builder:
        * keeps only ``lifecycle=open`` events — ``close`` events signal
          recovery and have no fault to localise, so the clusterer cannot
          route them.
        * sorts chronologically by timestamp (oldest first; ties broken by
          larger ratio first) so the online clustering routing reflects
          true arrival order.

        Every event carries an ``anomaly_score`` in ``[anomaly_score_floor, 1]`` —
        the *only* score concept the rest of the pipeline reads from this point on.
        """
        if self.config.external_anomalies:
            events: List[AnomalyEvent] = self.dataset.load_anomaly_events()
        else:
            events = self._detect_anomaly_events()
            self.dataset.save_anomaly_events(events)

        events = [e for e in events if e.lifecycle == Lifecycle.OPEN]
        events.sort(key=lambda e: (e.timestamp, -e.ratio))
        self.anomaly_events = events
        return events

    def _detect_anomaly_events(self) -> List[AnomalyEvent]:
        """Generate OPEN/CLOSE anomaly events using probes for anomaly_score.

        OPEN event detection:
        - Triggered when anomaly_score > anomaly_threshold for open_point_count consecutive points
        - anomaly_score is taken from pre-computed probes

        CLOSE event detection:
        - Triggered when anomaly_score < anomaly_threshold for close_point_count consecutive points

        OPEN and CLOSE events alternate: after OPEN we look for CLOSE, after CLOSE we look for OPEN.
        Two consecutive events of the same type cannot occur.
        """
        k = self.constants
        events: List[AnomalyEvent] = []

        # Detection window: only post-incident data
        detection_df = self.metrics[self.metrics['time'] >= self.analysis_start_time].reset_index(drop=True)
        probes_df = self.probes[self.probes['time'] >= self.analysis_start_time].reset_index(drop=True)

        if len(detection_df) == 0 or len(probes_df) == 0:
            return events

        anomaly_threshold = k.anomaly_threshold
        open_count_needed = k.open_point_count
        close_count_needed = k.close_point_count

        for m in self.loaded:
            if m.metric_id not in detection_df.columns or m.metric_id not in probes_df.columns:
                continue

            # State machine: looking_for_open -> looking_for_close -> looking_for_open ...
            looking_for_open = True
            open_consecutive_count = 0
            close_consecutive_count = 0

            for idx in range(len(detection_df)):
                value = float(detection_df.loc[idx, m.metric_id])
                anomaly_score = float(probes_df.loc[idx, m.metric_id])
                timestamp = int(detection_df.loc[idx, 'time'])

                is_anomalous = anomaly_score > anomaly_threshold
                is_normal = anomaly_score < anomaly_threshold

                if looking_for_open:
                    # Count consecutive anomalous points
                    if is_anomalous:
                        open_consecutive_count += 1
                        if open_consecutive_count >= open_count_needed:
                            # Create OPEN event
                            events.append(AnomalyEvent(
                                id=f'{m.metric_id}.{timestamp}',
                                timestamp=timestamp,
                                lifecycle=Lifecycle.OPEN,
                                time_offset=timestamp - self.analysis_start_time,
                                entity_id=m.entity_id,
                                entity_type=m.entity_type.value,
                                metric_type=m.metric_type.value,
                                metric_id=m.metric_id,
                                value=value,
                                prediction=0.0,  # Not used in internal detection mode
                                upper=0.0,
                                lower=0.0,
                                threshold=anomaly_threshold,
                                ratio=anomaly_score / anomaly_threshold if anomaly_threshold > 0 else 1.0,
                                anomaly_score=anomaly_score,
                                bt_id=m.business_transaction_id,
                                step_id=m.step_id
                            ))
                            looking_for_open = False
                            open_consecutive_count = 0
                    else:
                        # Reset counter if sequence breaks
                        open_consecutive_count = 0
                else:  # looking_for_close
                    # Count consecutive normal points
                    if is_normal:
                        close_consecutive_count += 1
                        if close_consecutive_count >= close_count_needed:
                            # Create CLOSE event
                            events.append(AnomalyEvent(
                                id=f'{m.metric_id}.{timestamp}',
                                timestamp=timestamp,
                                lifecycle=Lifecycle.CLOSE,
                                time_offset=timestamp - self.analysis_start_time,
                                entity_id=m.entity_id,
                                entity_type=m.entity_type.value,
                                metric_type=m.metric_type.value,
                                metric_id=m.metric_id,
                                value=value,
                                prediction=0.0,  # Not used in internal detection mode
                                upper=0.0,
                                lower=0.0,
                                threshold=anomaly_threshold,
                                ratio=anomaly_score / anomaly_threshold if anomaly_threshold > 0 else 1.0,
                                anomaly_score=anomaly_score,
                                bt_id=m.business_transaction_id,
                                step_id=m.step_id
                            ))
                            looking_for_open = True
                            close_consecutive_count = 0
                    else:
                        # Reset counter if sequence breaks
                        close_consecutive_count = 0

        return events

    # ----- step 2: story construction (delegated to StoryBuilder) ------------
    def build_stories(self) -> List[Story]:
        """Feed anomaly events one by one into StoryBuilder; persist to stories/."""
        if self.anomaly_events is None:
            self.detect_anomalies()
        self.story_builder.reset()
        for ev in self.anomaly_events:
            self.story_builder.add_anomaly(ev)
        self.stories = self.story_builder.stories
        self.dataset.save_stories(self.stories)
        return self.stories

    def select_story(self) -> Optional[Story]:
        """Pick the Story with the most anomalies for Graph RCA."""
        if self.stories is None:
            self.build_stories()
        self.story = self.story_builder.select()
        return self.story

    # ----- step 3: Graph RCA edge weights (cell 25) --------------------------
    def build_ppr_graph(self) -> Optional[nx.DiGraph]:
        """Build the KMR-entity PPR graph and its anomaly x correlation edge weights."""
        if self.story is None:
            self.select_story()
        if self.story is None:
            self.gs, self.edge_weights = None, {}
            return None

        self.gs = build_ppr_graph(self.story.incident_subgraph, self.topology)

        # Correlation window — see root-cause-analysis/rca-case-study.md
        # §"Graph RCA: Important: Use incident window only (not baseline)":
        #   left edge  = first anomaly arrival in the Story (when we first had
        #                a reason to watch; pre-baseline data would create
        #                false correlations against still-stable services).
        #   right edge = "now" — the natural right edge once the Story stabilises
        #                (no new arrivals for the inactivity timeout). In offline
        #                analysis "now" collapses to config.sample_interval.end_time.
        # Both bounds are exposed as instance attributes so callers can render them.
        self.correlation_window_start = min(a.timestamp for a in self.story.anomalies)
        self.correlation_window_end   = self.config.sample_interval.end_time
        self.correlation_window = self.metrics[
            (self.metrics["time"] >= self.correlation_window_start)
            & (self.metrics["time"] <= self.correlation_window_end)
        ].reset_index(drop=True)
        # Parallel slice of the per-sample anomaly_score (probes) for the same
        # window. Used by `_co_anomalous_jaccard` as the systematic fallback
        # when Pearson cannot be computed (one side flat, NaN, or missing).
        # Per `root-cause-analysis/rca-case-study-basic.md` §3.2.5.
        self.correlation_window_probes = self.probes[
            (self.probes["time"] >= self.correlation_window_start)
            & (self.probes["time"] <= self.correlation_window_end)
        ].reset_index(drop=True)

        self._metric_tier = {m.metric_id: ("USE" if m.is_service else "RED") for m in self.loaded}
        self._metric_type_of = {m.metric_id: m.metric_type for m in self.loaded}
        # Index metrics under the same key the PPR graph uses for its nodes:
        # `step_id` when present (BT-scoped RED), `entity_id` otherwise (USE on
        # a service, or RED on an operation in a non-BT Story). Without this,
        # `cols_of(step_node)` returned `[]` and every call-edge correlation
        # collapsed to 0.0.
        self._cols_by_entity = defaultdict(list)
        for m in self.loaded:
            if m.metric_id in self.correlation_window.columns:
                node_key = m.step_id if m.step_id else m.entity_id
                self._cols_by_entity[node_key].append(m.metric_id)

        # Per-node set of metric_type values that actually fired in the Story.
        # `correlation` and `containment_corr_boost` correlate ONLY columns
        # whose (endpoint, metric_type) is anomalous on that endpoint —
        # baseline-only metrics carry no incident signal and would otherwise
        # let unrelated noise drive `max |r|`.
        self._anom_metric_types_by_node: dict[str, set[str]] = defaultdict(set)
        for a in self.story.anomalies:
            anom_key = a.step_id if a.step_id else a.entity_id
            mt = a.metric_type.value if hasattr(a.metric_type, "value") else str(a.metric_type)
            self._anom_metric_types_by_node[anom_key].add(mt)

        # Inherit availability onto silent microservice operations (so the
        # broken `caller -> silent_op -> service` path re-correlates).
        self._inherit_down_service_telemetry()

        # Infer service-level saturation from rate anomalies on leaf services
        # (services that don't make cross-service calls). Without this, an
        # overload root whose only signal is a throughput spike is excluded
        # from teleport by D2-R1 and sinks to the floor.
        self._infer_workload_saturation()

        # D2 — residualize every non-rate column against its workload driver
        # (per [causal-algorithm-extensions.md §4.2]). Pair correlation in
        # `correlation_with_trace` reads from `correlation_window_residual`;
        # the raw `correlation_window` is kept for the std-flat classifier.
        self._build_workload_residuals()

        self.edge_weights = {(u, v): self._edge_weight(u, v) for u, v in self.gs.edges()}

        # Persist the per-edge breakdown into the Story's troubleshooting log
        # alongside the StoryBuilder add_anomaly trace, so the YAML on disk
        # carries a complete record of how every edge weight was composed.
        # Populate Story.troubleshooting.edge_weights using the new schema:
        #   src_entity_id, dst_entity_id, kind,
        #   metric_pair_candidates, dst_anomaly_candidates, weight.
        self.story.troubleshooting.edge_weights = [
            self._build_edge_weight_trace(row) for row in self.edge_summary()
        ]

        # Persist the correlation-window trace (window bounds + sample count
        # + whether it cleared the n_min threshold).
        samples: int = len(self.correlation_window)
        n_min:   int = int(self.constants.n_min)
        self.story.troubleshooting.correlation_window = CorrelationWindowTrace(
            start=int(self.correlation_window_start),
            end=int(self.correlation_window_end),
            duration_seconds=int(self.correlation_window_end - self.correlation_window_start),
            samples=samples,
            n_min=n_min,
            sufficient=(samples >= n_min),
        )

        # Persist the list of edges whose correlation could not be computed.
        # Mirrors `edge_weights[]` but spells out *why* — see UncorrelatedEdge
        # legend in dto/story.py.
        self.story.troubleshooting.uncorrelated_edges = self._build_uncorrelated_edges(
            self.story.troubleshooting.edge_weights, samples, n_min,
        )

        return self.gs

    @staticmethod
    def _build_uncorrelated_edges(
        edge_weight_traces: List[EdgeWeightTrace],
        samples: int,
        n_min: int,
    ) -> List[UncorrelatedEdge]:
        """Pick out every edge whose `correlation` was not actually computed
        and label the failure mode."""
        out: List[UncorrelatedEdge] = []
        window_short: bool = samples < n_min
        for trace in edge_weight_traces:
            correlated: bool = bool(
                trace.weight is not None
                and abs(trace.weight.correlation) > 0
            )
            if correlated:
                continue
            kind: str = trace.kind
            if window_short:
                reason = "window_too_short"
                explanation = (f"correlation window has {samples} sample(s), "
                               f"below n_min={n_min}; correlation neutralised to 1.0 storywide")
            elif not trace.metric_pair_candidates:
                reason = "no_candidate_pairs"
                explanation = (f"no compatible (src_metric, dst_metric) pair survived "
                               f"the {kind}-edge filter")
            else:
                reason = "all_pairs_skipped"
                outcomes: dict[str, int] = {}
                for p in trace.metric_pair_candidates:
                    outcomes[p.outcome] = outcomes.get(p.outcome, 0) + 1
                breakdown: str = ", ".join(
                    f"{n}× {o}" for o, n in sorted(outcomes.items(), key=lambda kv: -kv[1])
                )
                explanation = (f"{len(trace.metric_pair_candidates)} candidate pair(s), "
                               f"none reached a usable correlation: {breakdown}")
            out.append(UncorrelatedEdge(
                src_entity_id=trace.src_entity_id,
                dst_entity_id=trace.dst_entity_id,
                kind=kind,
                reason=reason,
                explanation=explanation,
            ))
        return out

    def _build_edge_weight_trace(self, row: dict) -> EdgeWeightTrace:
        """Convert one edge_summary row + its in-memory pair-trace into the
        persisted EdgeWeightTrace shape (with dst_anomaly_candidates)."""
        u, v = row["u"], row["v"]
        # Numpy scalars → plain floats for yaml.safe_dump.
        pair_candidates = [
            MetricPairCandidate(
                src_metric_id=p.src_metric_id, dst_metric_id=p.dst_metric_id,
                correlation=None if p.correlation is None else float(p.correlation),
                chosen=bool(p.chosen), outcome=p.outcome,
                src_flat=bool(p.src_flat), dst_flat=bool(p.dst_flat),
                src_anomalous=bool(p.src_anomalous), dst_anomalous=bool(p.dst_anomalous),
                lag=int(p.lag),
            )
            for p in row["pair_correlations"]
        ]
        dst_anoms = self._dst_anomaly_candidates(v)
        weight = EdgeWeightValue(
            value=float(row["weight"]),
            correlation=float(row["corr"]),
            dst_anomaly_score=float(row["anom_b"]),
            lambda_factor=float(row["boost"]),
        )
        return EdgeWeightTrace(
            src_entity_id=u, dst_entity_id=v, kind=row["kind"],
            metric_pair_candidates=pair_candidates,
            dst_anomaly_candidates=dst_anoms,
            weight=weight,
        )

    def _dst_anomaly_candidates(self, node_id) -> List[DstAnomalyCandidate]:
        """List of anomalies on `node_id` that contribute to anomaly_score(dst).
        The candidate that produced the max (after rate down-scaling) is marked
        `chosen=True`. Empty list when the node has no anomalies (caller is
        then using `anomaly_score_floor` as the value)."""
        rows: List[tuple[str, float]] = []
        for a in self.story.anomalies:
            anom_key = a.step_id if a.step_id else a.entity_id
            if anom_key != node_id:
                continue
            # D2-R1: `rc_role = trigger` is excluded from the candidate set
            # (never enters teleport mass, never appears as decisive metric).
            if rc_role_of(a.metric_type) is RcRole.TRIGGER:
                continue
            rows.append((a.metric_id, float(a.anomaly_score)))
        if not rows:
            return []
        best_score = max(s for _, s in rows)
        return [
            DstAnomalyCandidate(metric_id=mid, anomaly_score=float(s), chosen=(s == best_score))
            for mid, s in rows
        ]

    def _edge_kind(self, u, v) -> str:
        return self.gs.edges[u, v].get("rel", "call")

    def _co_anomalous_jaccard(self, metric_id_a: str, metric_id_b: str) -> float:
        """Anomaly-co-occurrence statistic — Jaccard overlap of the two metrics'
        per-sample anomaly indicators within the correlation window.

        Used as the systematic fallback whenever Pearson is inapplicable (any
        side has zero variance or returned NaN). The principle, in one line:
        when we can't measure shape correlation, we can still measure whether
        anomalous behaviour coincides in time. The indicator is
        `probe_score[t] >= anomaly_score_floor`. The result is in [0, 1]:
        1.0 when the two metrics fire on exactly the same samples, 0.0 when
        their anomaly windows are disjoint.

        Why Jaccard (and not e.g. overlap-count): symmetric, length-normalised,
        deterministic, and naturally returns 0 when one or both sides never
        fire — exactly the cases we want to drop. See `correlation_with_trace`
        and `containment_corr_boost_with_trace` for the call sites and
        `root-cause-analysis/rca-case-study-basic.md` §3.2.5 for the prose.
        """
        floor: float = self.constants.anomaly_score_floor
        probes_a = self.correlation_window_probes.get(metric_id_a)
        probes_b = self.correlation_window_probes.get(metric_id_b)
        if probes_a is None or probes_b is None:
            return 0.0
        ind_a = probes_a >= floor
        ind_b = probes_b >= floor
        union: int = int((ind_a | ind_b).sum())
        if union == 0:
            return 0.0
        intersection: int = int((ind_a & ind_b).sum())
        return intersection / union

    def _inherit_down_service_telemetry(self) -> None:
        """When a microservice's `availability` fires an anomaly and the
        microservice's operations stop emitting RED telemetry, copy the
        service's availability anomaly indicator onto each silent operation
        as that operation's `error` indicator.

        Effect: the broken call edge `caller_op -> silent_op` and the broken
        containment edge `silent_op -> service` both re-correlate, so PPR
        mass flows from the caller chain into the down service.

        Scope: only `archetype = microservice`. Resource Services have no
        operations and do not need inheritance — their callers' call edge
        already correlates with the service's USE metrics directly.
        Per causal-algorithm-extensions.md §4.1.
        """
        cw = self.correlation_window
        if cw is None or cw.empty:
            return
        cw_cols: set = set(cw.columns)

        # Idempotency: drop any inherited rows from a previous build_ppr_graph
        # call so re-running the pipeline on the same Story does not double-add.
        self.story.anomalies = [a for a in self.story.anomalies if ".inherited." not in a.id]

        # Find every microservice whose availability fired in the Story.
        down_avail: dict[str, AnomalyEvent] = {}
        for a in self.story.anomalies:
            if a.metric_type != MetricType.AVAILABILITY.value:
                continue
            svc = self.topology.service(a.entity_id)
            if svc is None or svc.archetype != "microservice":
                continue
            prev = down_avail.get(a.entity_id)
            if prev is None or a.anomaly_score > prev.anomaly_score:
                down_avail[a.entity_id] = a
        if not down_avail:
            return

        op_to_svc: dict[str, str] = {}
        for svc_id in down_avail:
            for op in self.topology.operations_of(svc_id):
                op_to_svc[op.entity_id] = svc_id
        if not op_to_svc:
            return
        md_by_id = {m.metric_id: m for m in self.loaded}

        inherited: List[AnomalyEvent] = []
        for node_key, cols in list(self._cols_by_entity.items()):
            if not cols:
                continue
            sample_md = md_by_id.get(cols[0])
            if sample_md is None or sample_md.entity_id not in op_to_svc:
                continue
            svc_id: str = op_to_svc[sample_md.entity_id]
            avail_anom: AnomalyEvent = down_avail[svc_id]
            avail_metric_id: str = avail_anom.metric_id
            if avail_metric_id not in cw_cols:
                continue

            red_cols: List[str] = [c for c in cols if self._tier(c) == "RED"]
            if not red_cols:
                continue
            # Silent <=> every RED column is fully NaN in the incident window.
            if not all(cw[c].isna().all() for c in red_cols):
                continue

            err_col: Optional[str] = next(
                (c for c in red_cols if self._metric_type_of.get(c) is MetricType.ERROR),
                None,
            )
            if err_col is None:
                continue

            # Substitute the silent operation's `error` values + probe with
            # the service's availability indicator: availability = 0 (down)
            # maps to error = 1 (every call into the dead op fails).
            cw[err_col] = (1.0 - cw[avail_metric_id]).astype(float)
            avail_probe_series = self.correlation_window_probes.get(avail_metric_id)
            if avail_probe_series is not None:
                self.correlation_window_probes[err_col] = avail_probe_series.copy()

            self._anom_metric_types_by_node[node_key].add(MetricType.ERROR.value)

            inherited.append(AnomalyEvent(
                id=f"{err_col}.inherited.{int(avail_anom.timestamp)}",
                timestamp=avail_anom.timestamp,
                lifecycle=Lifecycle.OPEN,
                time_offset=avail_anom.time_offset,
                entity_id=sample_md.entity_id,
                entity_type="operation",
                metric_type=MetricType.ERROR.value,
                metric_id=err_col,
                value=1.0,
                prediction=0.0,
                upper=0.0,
                lower=0.0,
                threshold=0.0,
                ratio=0.0,
                anomaly_score=float(avail_anom.anomaly_score),
                bt_id=sample_md.business_transaction_id,
                step_id=sample_md.step_id,
            ))

        if inherited:
            # Append in place so anomaly_score(), _dst_anomaly_candidates(),
            # and verdict construction all see the inherited rows.
            self.story.anomalies = list(self.story.anomalies) + inherited

    def _infer_workload_saturation(self) -> None:
        """When `rate` fires anomalously on the deepest service in the call
        chain (a "leaf service" — a service whose operations make no
        cross-service calls outward), synthesise a service-level `saturation`
        anomaly with `rc_role = resource`. Without this, an overload root
        whose only visible signal is a throughput spike (e.g. Jaeger API in
        jaeger-api_overload_2_new c2s) is excluded from teleport by D2-R1 and
        sinks to the floor.

        The rate signal remains excluded as a candidate by R1; only the
        inferred saturation anomaly enters teleport.

        Per problems-and-solutions.md P4.
        """
        # Idempotency — strip prior inferences first.
        self.story.anomalies = [
            a for a in self.story.anomalies if ".saturation_inferred." not in a.id
        ]

        floor: float = self.constants.anomaly_score_floor

        # A service has an external (cross-service) callee if any of its
        # Operations calls into another microservice/Service.
        services_with_external_callees: set = set()
        for c in self.topology.calls:
            src_svc: Optional[str] = self.topology.service_of(c.from_id)
            if src_svc is None:
                continue
            # Determine the destination service: if c.to_id is an Operation,
            # take its parent service; if it's already a Service, use as-is.
            if self.topology.service(c.to_id) is not None:
                dst_svc: Optional[str] = c.to_id
            else:
                dst_svc = self.topology.service_of(c.to_id)
            if dst_svc is not None and dst_svc != src_svc:
                services_with_external_callees.add(src_svc)

        # Pick max-rate-anomaly per service over its Operations, but only on
        # services that are leaves in the call chain.
        best_rate_per_service: dict[str, "AnomalyEvent"] = {}
        for a in self.story.anomalies:
            if a.metric_type != MetricType.RATE.value:
                continue
            svc_id: Optional[str] = self.topology.service_of(a.entity_id)
            if svc_id is None:
                continue
            if svc_id in services_with_external_callees:
                continue
            if float(a.anomaly_score) <= floor:
                continue
            prev = best_rate_per_service.get(svc_id)
            if prev is None or a.anomaly_score > prev.anomaly_score:
                best_rate_per_service[svc_id] = a

        inferred: List[AnomalyEvent] = []
        for svc_id, a in best_rate_per_service.items():
            inferred.append(AnomalyEvent(
                id=f"{svc_id}.saturation_inferred.{int(a.timestamp)}",
                timestamp=a.timestamp,
                lifecycle=Lifecycle.OPEN,
                time_offset=a.time_offset,
                entity_id=svc_id,
                entity_type="service",
                metric_type=MetricType.SATURATION.value,
                metric_id=f"{svc_id}.{MetricType.SATURATION.value}",
                value=float(a.value),
                prediction=float(a.prediction),
                upper=float(a.upper),
                lower=float(a.lower),
                threshold=float(a.threshold),
                ratio=float(a.ratio),
                anomaly_score=float(a.anomaly_score),
                bt_id=None,
                step_id=None,
            ))
        if inferred:
            self.story.anomalies = list(self.story.anomalies) + inferred

    def _build_workload_residuals(self) -> None:
        """D2 (causal-algorithm-extensions.md §4.2) — replace every non-rate
        column in the correlation window with its linear residual against the
        appropriate workload driver, so rate-confounded resource × symptom
        correlations collapse before they enter `correlation`.

        Driver selection:
        - per-operation RED  -> that operation's own rate (same entity_id and
          same step_id, when BT-scoped).
        - microservice USE   -> Σ rate over the microservice's Operations.
        - resource-Service USE -> Σ rate over inbound caller Operations.

        Fit `ŷ = α + β x` on the **pre-incident healthy window** (samples
        before `correlation_window_start`); apply on the incident window.
        Spikes that exceed what the healthy relationship predicts survive as
        large residuals; rate-driven co-movement collapses.
        """
        cw = self.correlation_window
        if cw is None or cw.empty:
            self.correlation_window_residual = cw
            return
        pre: pd.DataFrame = self.metrics[self.metrics["time"] < self.correlation_window_start]
        cw_cols: set = set(cw.columns)

        def rate_cols_for_service(svc_id: str) -> List[str]:
            if self.topology.is_resource_service(svc_id):
                owner_op_ids: set = {c.from_id for c in self.topology.calls if c.to_id == svc_id}
            else:
                owner_op_ids = {op.entity_id for op in self.topology.operations_of(svc_id)}
            return [
                m.metric_id for m in self.loaded
                if m.metric_type is MetricType.RATE
                and m.entity_id in owner_op_ids
                and m.metric_id in cw_cols
            ]

        rate_pre_by_service: dict[str, pd.Series] = {}
        rate_in_by_service: dict[str, pd.Series] = {}
        for svc_id in self.topology.service_ids:
            rcols: List[str] = rate_cols_for_service(svc_id)
            if not rcols:
                continue
            rcols_pre: List[str] = [c for c in rcols if c in pre.columns]
            if not rcols_pre:
                continue
            rate_pre_by_service[svc_id] = pre[rcols_pre].sum(axis=1)
            rate_in_by_service[svc_id]  = cw[rcols].sum(axis=1)

        def per_op_rate_col(md) -> Optional[str]:
            for r in self.loaded:
                if (r.metric_type is MetricType.RATE
                        and r.entity_id == md.entity_id
                        and r.business_transaction_id == md.business_transaction_id
                        and r.step_id == md.step_id
                        and r.metric_id in cw_cols):
                    return r.metric_id
            return None

        residual: pd.DataFrame = cw.copy()
        for md in self.loaded:
            col: str = md.metric_id
            if col not in cw_cols or md.metric_type is MetricType.RATE:
                continue
            if md.is_operation:
                rate_col: Optional[str] = per_op_rate_col(md)
                if rate_col is None or rate_col not in pre.columns:
                    continue
                driver_pre: pd.Series = pre[rate_col]
                driver_in:  pd.Series = cw[rate_col]
            else:
                driver_pre = rate_pre_by_service.get(md.entity_id)
                driver_in  = rate_in_by_service.get(md.entity_id)
                if driver_pre is None or driver_in is None:
                    continue
            if col not in pre.columns:
                continue
            x_pre: np.ndarray = driver_pre.astype(float).to_numpy()
            y_pre: np.ndarray = pre[col].astype(float).to_numpy()
            mask: np.ndarray = ~(np.isnan(x_pre) | np.isnan(y_pre))
            if int(mask.sum()) < 3:
                continue
            x_pre = x_pre[mask]
            y_pre = y_pre[mask]
            x_mean: float = float(x_pre.mean())
            var: float = float(np.mean((x_pre - x_mean) ** 2))
            if var < 1e-18:
                continue
            y_mean: float = float(y_pre.mean())
            cov: float = float(np.mean((x_pre - x_mean) * (y_pre - y_mean)))
            beta: float = cov / var
            alpha: float = y_mean - beta * x_mean
            x_in: np.ndarray = driver_in.astype(float).to_numpy()
            y_in: np.ndarray = cw[col].astype(float).to_numpy()
            residual[col] = y_in - (alpha + beta * x_in)
        self.correlation_window_residual = residual

    def _is_resource_service_edge(self, u, v) -> bool:
        """True iff this PPR edge is an Op/Step -> resource-Service `call` whose
        weight composition follows containment semantics (Decision D5).

        The edge stays `rel="call"` in the graph (so origins-detection still
        walks it as part of the failing call chain), but `_edge_weight` and
        `_compatible_pair` treat it as containment for pair compatibility
        (USE x RED) and the lambda_perim boost.
        """
        if self._edge_kind(u, v) != "call":
            return False
        return self.topology.is_resource_service(v)

    def _tier(self, col) -> str:
        return self._metric_tier.get(col, "RED")

    def _is_workload(self, col) -> bool:
        return self._metric_type_of.get(col) is MetricType.RATE

    def _cols_of(self, entity_id) -> List[str]:
        return self._cols_by_entity.get(entity_id, [])

    def _dst_archetype_class(self, dst_node_id) -> str:
        """For registry lookup: 'resource_service' when the dst node is a
        Service with no Operations (pg, redis, topic, ...), 'microservice'
        otherwise."""
        if self.topology.is_resource_service(dst_node_id):
            return "resource_service"
        return "microservice"

    def _pair_rule(self, col_a, col_b, kind, dst_archetype_class) -> "CausalityRule":
        """D3 — registry lookup for one candidate pair. Returns the matching
        CausalityRule or a reject sentinel. Trigger (`rate`) is always rejected
        — that case is encoded in the registry as the absence of any rule
        whose key contains `rate`."""
        if self._is_workload(col_a) or self._is_workload(col_b):
            from orchestrator.causality_registry import CausalityRule
            return CausalityRule(eligible=False, gamma=0.0, direction="src_to_dst")
        mt_src = self._metric_type_of.get(col_a)
        mt_dst = self._metric_type_of.get(col_b)
        if mt_src is None or mt_dst is None:
            from orchestrator.causality_registry import CausalityRule
            return CausalityRule(eligible=False, gamma=0.0, direction="src_to_dst")
        scope = "same_service" if kind in ("containment", "same_entity") else "cross_service"
        return self.causality_registry.lookup(
            mt_src.value, mt_dst.value, kind, scope, dst_archetype_class,
        )

    def _compatible_pair(self, col_a, col_b, kind) -> bool:
        """Backwards-compatible eligibility check. Delegates to the causality
        registry (D3). `dst_archetype_class` is not known at this entry point;
        we treat both microservice and resource_service callees as admissible
        if either has a matching rule (caller threads the right archetype
        through `_pair_rule` directly when γ is needed)."""
        for arch in ("microservice", "resource_service"):
            rule = self._pair_rule(col_a, col_b, kind, arch)
            if rule.eligible:
                return True
        return False

    def anomaly_score(self, entity_id) -> float:
        """Per-graph-node anomaly_score for Graph RCA: max anomaly_score across
        the anomalies that target this node, floored at `anomaly_score_floor`.

        `entity_id` here is a PPR graph node id — a step_id in a BT-scoped
        Story, a service/operation id otherwise. Anomalies are matched on the
        same convention (`a.step_id` if set, else `a.entity_id`), so a BT-scoped
        anomaly on operation O at step S correctly contributes to node S.

        D2-R1: trigger-role anomalies (`rate`) are excluded entirely from
        teleport mass — they cannot win as RC and cannot inflate an entity's
        rank by their loudness.
        """
        k = self.constants
        anomaly_scores: List[float] = []
        for a in self.story.anomalies:
            anomaly_key = a.step_id if a.step_id else a.entity_id
            if anomaly_key != entity_id:
                continue
            if rc_role_of(a.metric_type) is RcRole.TRIGGER:
                continue
            anomaly_scores.append(float(a.anomaly_score))
        return max(k.anomaly_score_floor, max(anomaly_scores, default=0.0))

    def correlation_with_trace(self, a, b, kind) -> tuple[float, Optional[str], Optional[str], List[MetricPairCandidate]]:
        """Same as `correlation` but also returns a per-pair trace.

        Every compatible `(src_metric_id, dst_metric_id)` pair becomes one
        `MetricPairCandidate` in the trace. The pair that produced the link's
        max |r| has `chosen=True`.
        """
        traces: List[MetricPairCandidate] = []
        if len(self.correlation_window) < self.constants.n_min:
            return 1.0, None, None, traces
        ca, cb = self._cols_of(a), self._cols_of(b)
        if not ca or not cb:
            return 0.0, None, None, traces
        anom_a = self._anom_metric_types_by_node.get(a, set())
        anom_b = self._anom_metric_types_by_node.get(b, set())
        # D2 — Pearson and flat-detection both read from the residualized
        # correlation window so rate-driven confounding (raw r ≈ 0.8 on test_app)
        # collapses before max-r aggregation.
        cw: pd.DataFrame = self.correlation_window_residual
        # D3 — registry decides eligibility AND per-pair γ. dst_archetype_class
        # is fixed per link.
        dst_arch: str = self._dst_archetype_class(b)
        best: float = 0.0
        best_idx: int = -1
        for x in ca:
            for y in cb:
                rule = self._pair_rule(x, y, kind, dst_arch)
                if not rule.eligible:
                    continue
                gamma: float = float(rule.gamma)
                sx, sy = cw[x], cw[y]
                sx_flat = sx.std(ddof=0) < 1e-9
                sy_flat = sy.std(ddof=0) < 1e-9
                x_anom = self._metric_type_of[x].value in anom_a
                y_anom = self._metric_type_of[y].value in anom_b
                r_abs: Optional[float] = None
                outcome: str
                # Three-way classification (see `rca-case-study-basic.md` §3.2.5):
                #   1. Pearson computable AND finite        -> `computed`
                #   2. Pearson blocked AND both ends anomalous on their endpoint
                #                                           -> `co_anomalous`
                #                                              (Jaccard overlap of
                #                                              per-sample anomaly
                #                                              indicators)
                #   3. otherwise                            -> `skipped_no_anomaly`
                #      (Pearson blocked AND at least one end is not anomalous —
                #      either both healthy-flat, or one varying while the other
                #      is silent on a node that never fired)
                if not (sx_flat or sy_flat):
                    r = sx.corr(sy)
                    if pd.isna(r):
                        # Pearson degenerate despite non-zero std: treat as blocked.
                        pearson_blocked = True
                    else:
                        r_abs = float(abs(r))
                        outcome = "computed"
                        pearson_blocked = False
                else:
                    pearson_blocked = True
                if pearson_blocked:
                    if x_anom and y_anom:
                        r_abs = self._co_anomalous_jaccard(x, y)
                        outcome = "co_anomalous"
                    else:
                        outcome = "skipped_no_anomaly"
                # D3 — apply per-rule γ to the per-pair correlation value.
                contribution: Optional[float] = None
                if r_abs is not None:
                    contribution = gamma * r_abs
                traces.append(MetricPairCandidate(
                    src_metric_id=x, dst_metric_id=y,
                    correlation=contribution, chosen=False, outcome=outcome,
                    src_flat=bool(sx_flat), dst_flat=bool(sy_flat),
                    src_anomalous=x_anom, dst_anomalous=y_anom,
                    lag=0,
                ))
                if contribution is not None and contribution > best:
                    best = contribution
                    best_idx = len(traces) - 1
        if best_idx >= 0:
            traces[best_idx].chosen = True
            return best, traces[best_idx].src_metric_id, traces[best_idx].dst_metric_id, traces
        return 0.0, None, None, traces

    def correlation(self, a, b, kind) -> tuple[float, Optional[str], Optional[str]]:
        """Thin wrapper around `correlation_with_trace` — discards the trace.
        Used on the hot path of `_edge_weight`."""
        r, sm, dm, _ = self.correlation_with_trace(a, b, kind)
        return r, sm, dm

    def _lag_corr(self, x, y, max_lag):
        n = len(x)
        best_r, best_lag = 0.0, 0
        for lag in range(0, max_lag + 1):
            if n - lag < self.constants.n_min:
                break
            xs = x.iloc[:n - lag].reset_index(drop=True) if lag else x.reset_index(drop=True)
            ys = y.iloc[lag:].reset_index(drop=True) if lag else y.reset_index(drop=True)
            if xs.std(ddof=0) < 1e-9 or ys.std(ddof=0) < 1e-9:
                continue
            r = xs.corr(ys)
            if pd.notna(r) and abs(r) > best_r:
                best_r, best_lag = abs(r), lag
        return best_r, best_lag

    def containment_corr_boost_with_trace(self, op, svc) -> tuple[float, float, int, Optional[str], Optional[str], List[MetricPairCandidate]]:
        """Same as `containment_corr_boost` but also returns the per-pair trace
        (one `MetricPairCandidate` per evaluated (RED-on-op × USE-on-svc) pair)."""
        k = self.constants
        traces: List[MetricPairCandidate] = []
        use_cols = [c for c in self._cols_of(svc)
                    if self._tier(c) == "USE" and not self._is_workload(c)]
        red_cols = [c for c in self._cols_of(op)
                    if self._tier(c) == "RED" and not self._is_workload(c)]
        anom_svc = self._anom_metric_types_by_node.get(svc, set())
        anom_op = self._anom_metric_types_by_node.get(op, set())
        # D2 — read from residualized window so a rate-driven cpu × latency
        # confound on the containment edge collapses before scoring.
        cw: pd.DataFrame = self.correlation_window_residual
        # D3 — registry decides eligibility AND per-pair γ on this edge.
        # `containment` kind; dst is the Service (USE-side); archetype derived
        # from the Service node — microservice if it has Operations, else
        # resource_service (D5 — call-edge treated as containment-equivalent).
        dst_arch: str = self._dst_archetype_class(svc)
        best_r: float = 0.0
        best_lag: int = 0
        best_idx: int = -1
        for u in use_cols:
            for r in red_cols:
                # Registry key for containment is (src=USE, dst=RED). The
                # pair iterated here is (u=USE, r=RED) — pass in that order.
                rule = self._pair_rule(u, r, "containment", dst_arch)
                if not rule.eligible:
                    continue
                gamma: float = float(rule.gamma)
                su, sr = cw[u], cw[r]
                su_flat = su.std(ddof=0) < 1e-9
                sr_flat = sr.std(ddof=0) < 1e-9
                u_anom = self._metric_type_of[u].value in anom_svc
                r_anom = self._metric_type_of[r].value in anom_op
                rr: Optional[float] = None
                lg: int = 0
                outcome: str
                # Same three-way classification as `correlation_with_trace`
                # (see `rca-case-study-basic.md` §3.2.5). On containment edges
                # the pair is RED×USE with lag-aware Pearson (USE leads RED);
                # the `co_anomalous` fallback keeps lag=0 because Jaccard
                # overlap is sample-aligned.
                pearson_blocked: bool
                if not (su_flat or sr_flat):
                    raw, lg_raw = self._lag_corr(su, sr, k.use_lead_max_lag)
                    if pd.isna(raw):
                        pearson_blocked = True
                    else:
                        rr = float(raw)
                        lg = int(lg_raw)
                        outcome = "computed"
                        pearson_blocked = False
                else:
                    pearson_blocked = True
                if pearson_blocked:
                    if u_anom and r_anom:
                        rr = self._co_anomalous_jaccard(r, u)
                        lg = 0
                        outcome = "co_anomalous"
                    else:
                        outcome = "skipped_no_anomaly"
                # D3 — apply per-rule γ to the per-pair correlation value.
                contribution: Optional[float] = None
                if rr is not None:
                    contribution = gamma * rr
                # src is the operation (RED metric), dst is the service (USE metric).
                traces.append(MetricPairCandidate(
                    src_metric_id=r, dst_metric_id=u,
                    correlation=contribution, chosen=False, outcome=outcome,
                    src_flat=bool(sr_flat), dst_flat=bool(su_flat),
                    src_anomalous=r_anom, dst_anomalous=u_anom,
                    lag=lg,
                ))
                if contribution is not None and contribution > best_r:
                    best_r, best_lag = contribution, lg
                    best_idx = len(traces) - 1
        if best_idx >= 0:
            traces[best_idx].chosen = True
            best_red_mt = traces[best_idx].src_metric_id
            best_use_mt = traces[best_idx].dst_metric_id
        else:
            best_red_mt = best_use_mt = None
        use_leads = best_lag >= k.use_lead_min_samples and best_r >= k.use_lead_min_corr
        return best_r, (k.lambda_perim if use_leads else 1.0), best_lag, best_red_mt, best_use_mt, traces

    def containment_corr_boost(self, op, svc) -> tuple[float, float, int, Optional[str], Optional[str]]:
        """Thin wrapper around `containment_corr_boost_with_trace` — discards the trace."""
        r, b, lg, smt, dmt, _ = self.containment_corr_boost_with_trace(op, svc)
        return r, b, lg, smt, dmt

    def _edge_weight(self, u, v) -> float:
        # Containment-equivalent edges: real containment (Op/Step -> owning
        # Service) AND op -> resource-Service call (Decision D5).
        if self._edge_kind(u, v) == "containment" or self._is_resource_service_edge(u, v):
            corr, boost, _, _, _ = self.containment_corr_boost(u, v)   # u=Op, v=Service
            return boost * self.anomaly_score(v) * corr
        corr, _, _ = self.correlation(u, v, "call")
        return self.anomaly_score(v) * corr

    def node_label(self, node_id: str) -> str:
        """Operation/service-centric label for a PPR graph node.

        The PPR graph mixes service nodes and step nodes (the per-BT instance
        of an operation). For readability we render every node in terms of the
        underlying operation and its service, never the bare step `personal_name`
        (`S1`, `S2` ...) which doesn't say which operation it stands for.
        """
        if self.topology.service(node_id) is not None:
            return self.topology.name_of(node_id)
        for bt in self.topology.business_transactions.values():
            step = bt.steps.get(node_id)
            if step is not None:
                if step.targets_service:
                    # service-targeting step (e.g. DB call): label uses the Service name
                    return self.topology.name_of(step.service_id)
                op_id = step.operation_id
                svc_id = self.topology.service_of(op_id) or op_id
                return f"{self.topology.name_of(svc_id)}.{self.topology.name_of(op_id)}"
        svc_id = self.topology.service_of(node_id) or node_id
        return f"{self.topology.name_of(svc_id)}.{self.topology.name_of(node_id)}"

    def edge_summary(self) -> List[dict]:
        """Per-edge weight breakdown (for the notebook table / external visualization).

        Each row carries the winning metric pair (`src_metric` / `dst_metric`)
        AND the full per-pair trace (`pair_correlations`) — every compatible
        pair the algorithm evaluated for this edge, with its outcome label
        and the resulting `|r|` (or None if skipped).
        """
        rows = []
        for (u, v), w in sorted(self.edge_weights.items(), key=lambda kv: -kv[1]):
            kind = self._edge_kind(u, v)
            if kind == "containment" or self._is_resource_service_edge(u, v):
                corr, boost, lag, src_mt, dst_mt, pair_traces = self.containment_corr_boost_with_trace(u, v)
            else:
                corr, src_mt, dst_mt, pair_traces = self.correlation_with_trace(u, v, "call")
                boost, lag = 1.0, 0
            rows.append(dict(
                u=u, v=v, kind=kind,
                anom_b=self.anomaly_score(v),
                corr=corr,
                src_metric=src_mt,
                dst_metric=dst_mt,
                lag=lag, boost=boost, weight=w,
                pair_correlations=pair_traces,
            ))
        return rows

    # ----- step 4: transition matrix (cell 27) -------------------------------
    def normalize_transitions(self) -> Optional[np.ndarray]:
        """Row-normalise edge weights into a row-stochastic transition_matrix.

        For every directed edge (u → v) in the PPR graph, divide its raw weight
        by the sum of u's outgoing weights so each row is a probability
        distribution. Dangling rows (no outgoing edges, or all weights zero)
        stay all-zero; their mass is redistributed via the teleport vector
        inside `run_pagerank`."""
        if self.gs is None:
            self.build_ppr_graph()
        if self.gs is None:
            self.nodes, self.node_to_index, self.transition_matrix = [], {}, None
            return None
        nodes = sorted(self.gs.nodes())
        node_to_index = {x: i for i, x in enumerate(nodes)}
        transition_matrix = np.zeros((len(nodes), len(nodes)))
        for u in nodes:
            out_weights = {v: self.edge_weights.get((u, v), 0.0) for v in self.gs.successors(u)}
            row_sum = sum(out_weights.values())
            if row_sum > 0:
                for v, w in out_weights.items():
                    transition_matrix[node_to_index[u], node_to_index[v]] = w / row_sum
        self.nodes, self.node_to_index, self.transition_matrix = nodes, node_to_index, transition_matrix
        return transition_matrix

    # ----- step 5: Personalized PageRank (cell 29) ---------------------------
    def run_pagerank(self) -> Optional[np.ndarray]:
        """Iterate the anomaly-restart Personalized PageRank update to its
        stationary visits_distribution.

        Update rule (matches rca-case-study-basic.md §3.4):
            visits_distribution = (1 - restart_probability) * transition_matrix.T @ visits_distribution
                                + (1 - restart_probability) * dangling_mass * weighted_anomaly_scores
                                + restart_probability * weighted_anomaly_scores
        where `weighted_anomaly_scores` is the per-entity raw anomaly_score
        normalised to sum=1 (this is the teleport vector) and
        `restart_probability` ρ is the per-step probability of teleporting
        instead of following an outgoing edge."""
        if self.transition_matrix is None:
            self.normalize_transitions()
        if not self.nodes:
            self.visits_distribution = None
            return None
        constants = self.constants
        absolute_anomaly_scores = np.array([self.anomaly_score(x) for x in self.nodes])
        weighted_anomaly_scores = absolute_anomaly_scores / absolute_anomaly_scores.sum()
        visits_distribution = weighted_anomaly_scores.copy()

        # Dangling-node correction: rows of `transition_matrix` that sum to 0
        # (a node with no outgoing edges) would let mass leak out of
        # `visits_distribution` every iteration. The canonical fix is to
        # redistribute the dangling mass per the teleport vector
        # `weighted_anomaly_scores`, equivalent to substituting that vector for
        # the dangling row. Without it the distribution stops summing to 1.
        dangling_mask = (self.transition_matrix.sum(axis=1) == 0).astype(float)
        iterations = 0
        final_delta = 0.0
        converged = False
        for i in range(constants.max_iterations):
            dangling_mass = float((visits_distribution * dangling_mask).sum())
            visits_distribution_next = (
                (1 - constants.restart_probability) * self.transition_matrix.T @ visits_distribution
                + (1 - constants.restart_probability) * dangling_mass * weighted_anomaly_scores
                + constants.restart_probability * weighted_anomaly_scores
            )
            final_delta = float(np.abs(visits_distribution_next - visits_distribution).sum())
            visits_distribution = visits_distribution_next
            iterations = i + 1
            if final_delta < constants.convergence_threshold:
                converged = True
                break
        self.visits_distribution = visits_distribution

        # Persist the full PPR runtime state into Story.troubleshooting.ppr,
        # using the canonical naming from rca-case-study-basic.md §3.4.
        # WeightedAnomalyScore[]:
        #   absolute_value = per-entity raw anomaly_score (max across its anomalies,
        #                    rate down-scaled, floored at anomaly_score_floor)
        #   weighted_value = absolute_value / Σ absolute_value
        weighted_anomaly_score_entries = [
            WeightedAnomalyScore(
                entity_id=node,
                weighted_value=float(weighted_anomaly_scores[i]),
                absolute_value=float(absolute_anomaly_scores[i]),
            )
            for i, node in enumerate(self.nodes)
        ]
        transition_matrix_entries = [
            TransitionMatrixEntry(
                from_entity_id=self.nodes[i],
                to_entity_id=self.nodes[j],
                weight=float(self.transition_matrix[i, j]),
            )
            for i in range(len(self.nodes))
            for j in range(len(self.nodes))
            if self.transition_matrix[i, j] > 0
        ]
        visits_distribution_entries = [
            EntityVisits(entity_id=node, value=float(visits_distribution[i]))
            for i, node in enumerate(self.nodes)
        ]
        self.story.troubleshooting.ppr = PPRTrace(
            restart_probability=float(constants.restart_probability),
            weighted_anomaly_scores=weighted_anomaly_score_entries,
            transition_matrix=transition_matrix_entries,
            visits_distribution=visits_distribution_entries,
            iterations=int(iterations),
            converged=bool(converged),
            final_delta=float(final_delta),
        )
        return visits_distribution

    # ----- step 6: verdict (cell 31) -----------------------------------------
    def create_verdict(self) -> Optional[Verdict]:
        """Roll PPR mass into a Verdict, apply the downstream-origin rule, persist."""
        if self.visits_distribution is None:
            self.run_pagerank()
        if self.story is None or self.visits_distribution is None:
            return None

        mkt = MetricKeyTopology(self.topology)
        visits_by_node = {entity: float(pi)
                          for entity, pi in zip(self.nodes, self.visits_distribution)}

        def service_of(eid):
            return eid if mkt.service(eid) is not None else (mkt.service_of(eid) or eid)

        perimeter_score_of: dict = {}
        for entity, visits in visits_by_node.items():
            svc = service_of(entity)
            perimeter_score_of[svc] = perimeter_score_of.get(svc, 0.0) + visits

        # Failing nodes in the PPR graph: anomalies whose key (step_id for
        # BT-scoped, entity_id otherwise — same convention as anomaly_score
        # and _cols_by_entity) is present in self.gs and whose metric is a
        # fault carrier (error / latency / availability).
        # AVAILABILITY is included so that a resource-Service outage
        # (e.g. dbB.availability=0) registers as a fault origin — without it,
        # the cascade leaf (the immediate caller of the failed resource) ends
        # up pinned as root by the origins logic below.
        fault_families = (MetricFamily.ERROR, MetricFamily.LATENCY, MetricFamily.AVAILABILITY)
        failing = set()
        for a in self.story.anomalies:
            anom_key = a.step_id if a.step_id else a.entity_id
            if anom_key in self.gs and family_of(a.metric_type) in fault_families:
                failing.add(anom_key)

        def failing_call_succ(n):
            return [w for w in self.gs.successors(n)
                    if self.gs.edges[n, w].get('rel') == 'call' and w in failing]

        origins = [n for n in failing if not failing_call_succ(n)]
        self.structural_root = (
            service_of(max(origins, key=lambda n: perimeter_score_of.get(service_of(n), 0.0)))
            if origins else None
        )

        perimeter_rankings = build_perimeter_rankings(
            self.story.anomalies, self.nodes, self.visits_distribution, topology=mkt)
        self.story.troubleshooting.perimeters = perimeter_rankings
        # Store structural_root for troubleshooting/diagnostics, but do NOT pass
        # it to Verdict.from_ppr() — root_cause is now always sorted by score.
        self.story.troubleshooting.structural_root = self.structural_root

        self.story.verdict = Verdict.from_ppr(
            self.story.anomalies, self.nodes, self.visits_distribution,
            topology=mkt, perimeter_rankings=perimeter_rankings)
        # NOTE: D4 (depth-bias tiebreak) is NOT applied here. Story selection
        # in `calculate()` uses raw top-1 perimeter_score to pick the primary
        # Story; applying D4 per-story would change the top-1 candidate and
        # cause the wrong Story to be selected. D4 fires only on the selected
        # winner in `calculate()` second pass.
        self.dataset.save_stories(self.stories)
        return self.story.verdict

    def _apply_depth_bias(self, verdict: Optional[Verdict]) -> None:
        """D4 (causal-algorithm-extensions.md §4.4) — post-PPR Verdict pass.

        Swap a shallow `symptom` candidate with a deeper `resource` candidate
        when (a) they are connected by a `call` chain in the Story's
        incident_subgraph with the shallow candidate upstream, and (b) their
        perimeter_score gap is within `depth_bias_tau · perimeter(shallow)`.

        Targets the "loud caller outranks the quiet down dependency" pattern
        (P2 in problems-and-solutions.md) — arango_is_down_new, pg_overload_new.
        """
        if verdict is None or len(verdict.root_cause) < 2:
            return
        tau: float = float(self.constants.depth_bias_tau)

        # Reachability runs on the topology's call edges (operation→operation
        # AND operation→Service for resource-Service targets). The PPR graph's
        # incident_subgraph may drop the op→resource-Service call edge — using
        # the topology avoids that gap. The shallow candidate is upstream of
        # the deep candidate when its operation/service can reach the deep
        # operation/service via topology call edges.
        topo_calls: nx.DiGraph = nx.DiGraph()
        for c in self.topology.calls:
            topo_calls.add_edge(c.from_id, c.to_id)

        def candidate_sources(c: RootCauseCandidate) -> List[str]:
            # The topology call graph has operations as edge endpoints and
            # services only as resource-Service call targets. A candidate
            # anchored on a microservice's bare service node (no operation_id)
            # is "upstream-reachable" if ANY of that microservice's operations
            # reaches the deep target.
            if c.operation_id is not None:
                return [c.operation_id]
            svc = self.topology.service(c.service_id) if c.service_id else None
            if svc is not None and svc.operations:
                return [op.entity_id for op in svc.operations]
            return [c.service_id] if c.service_id else []

        def candidate_targets(c: RootCauseCandidate) -> List[str]:
            # Resource Service candidates anchor on their service_id (the call
            # edge target). Microservice candidates with an operation_id
            # anchor on the operation. Microservice service nodes themselves
            # are not call targets, so fall back to operations.
            if c.operation_id is not None:
                return [c.operation_id]
            if c.service_id is not None:
                svc = self.topology.service(c.service_id)
                if svc is not None and not svc.operations:
                    return [c.service_id]
                if svc is not None and svc.operations:
                    return [op.entity_id for op in svc.operations]
                return [c.service_id]
            return []

        def reachable(src: RootCauseCandidate, dst: RootCauseCandidate) -> bool:
            srcs = candidate_sources(src)
            dsts = candidate_targets(dst)
            for s in srcs:
                if not topo_calls.has_node(s):
                    continue
                for d in dsts:
                    if s == d:
                        return True
                    if not topo_calls.has_node(d):
                        continue
                    try:
                        if nx.has_path(topo_calls, s, d):
                            return True
                    except nx.NetworkXNoPath:
                        pass
            return False

        candidates: List[RootCauseCandidate] = list(verdict.root_cause)
        # One pass top-down: for each position j > 0, find a deep resource at
        # position j and pull it up to the first shallow symptom above it that
        # (a) reaches j via call edges, (b) sits within τ. Iterate until no
        # more swaps fire (bounded by K * K for safety).
        changed = True
        max_iters: int = len(candidates) * len(candidates)
        iters = 0
        while changed and iters < max_iters:
            changed = False
            iters += 1
            for j in range(1, len(candidates)):
                deep = candidates[j]
                if deep.rc_role != RcRole.RESOURCE.value:
                    continue
                for i in range(j):
                    shallow = candidates[i]
                    # D4 lifts a deep resource over a shallower candidate on
                    # the same call chain. Shallow can be `symptom` (caller's
                    # error/latency) or `resource` (caller's own availability
                    # drop propagated from the deep dependency). Two cases
                    # share the same logic — the deeper resource is the RC.
                    if shallow.rc_role not in (RcRole.SYMPTOM.value, RcRole.RESOURCE.value):
                        continue
                    if not reachable(shallow, deep):
                        continue
                    gap: float = float(shallow.perimeter_score) - float(deep.perimeter_score)
                    threshold: float = tau * float(shallow.perimeter_score)
                    if gap > threshold:
                        continue
                    candidates.pop(j)
                    candidates.insert(i, deep)
                    changed = True
                    break
                if changed:
                    break

        verdict.root_cause = candidates

    # ----- one-shot pipeline -------------------------------------------------
    def calculate(self) -> Optional[Verdict]:
        """Run the full pipeline; pick the strongest Story by top-1 perimeter_score.

        Multi-incident datasets (e.g. faults affecting more than one BT) split
        into one Story per BT. Earlier behaviour picked the Story with the most
        anomalies, which on tied counts could drop the Story that actually
        carried the failing-Service anomaly. Instead, run the PPR pipeline on
        every Story, capture each one's top-1 `perimeter_score`, and promote
        the strongest as `self.story`. The decision trace lives on
        `self.story_selection` so callers can inspect what was rejected.
        """
        self.detect_anomalies()
        self.build_stories()
        if not self.stories:
            self.story = None
            self.story_selection = []
            return None

        # Pass 1: run verdict on every Story and record its top-1 candidate.
        self.story_selection = []
        for st in self.stories:
            self.story = st
            self.build_ppr_graph()
            self.normalize_transitions()
            self.run_pagerank()
            self.create_verdict()
            top: Optional[RootCauseCandidate] = (
                st.verdict.root_cause[0]
                if (st.verdict is not None and st.verdict.root_cause)
                else None
            )
            self.story_selection.append(StorySelectionEntry(
                story_id=st.id,
                bt_id=st.bt_id,
                anomalies=len(st.anomalies),
                top_service_id=top.service_id if top else None,
                top_operation_id=top.operation_id if top else None,
                top_metric_type=top.metric_type if top else None,
                top_score=top.score if top else 0.0,
                top_perimeter_score=top.perimeter_score if top else 0.0,
                winner=False,
            ))

        # Pick the Story whose top-1 sits in the strongest perimeter. Tie-break
        # falls through to `top_score`, then to anomaly count — deterministic.
        winner_entry: StorySelectionEntry = max(
            self.story_selection,
            key=lambda e: (e.top_perimeter_score, e.top_score, e.anomalies),
        )
        winner_entry.winner = True
        winner_story: Story = next(st for st in self.stories if st.id == winner_entry.story_id)

        # Pass 2: rerun the pipeline on the winner so orchestrator-level state
        # (`self.gs`, `self.edge_weights`, `self.correlation_window_*`, ...)
        # matches the chosen Story for downstream consumers (`edge_summary`,
        # the notebook visualisations, etc.).
        self.story = winner_story
        self.build_ppr_graph()
        self.normalize_transitions()
        self.run_pagerank()
        verdict = self.create_verdict()
        # D4 — depth-bias tiebreak. Applied only to the selected primary Story
        # so it does not perturb the Story-selection top-1 ordering above.
        self._apply_depth_bias(verdict)
        if verdict is not None:
            self.dataset.save_stories(self.stories)
        return verdict

    # ----- accuracy ----------------------------------------------------------
    def accuracy(self) -> AccuracyResult:
        """Match the verdict's top-K candidates against the ground-truth `rca`
        block from `config.yaml`. Match rule (per contract):
          * `service_id` must agree;
          * `operation_id`, if set in the spec, must agree with the candidate's;
          * `metric_id` is not required to match (propagated candidates carry
            `metric_id = null` even when their entity is correct).
        """
        candidates = (self.story.verdict.root_cause
                      if (self.story is not None and self.story.verdict is not None)
                      else [])
        spec = self.config.rca
        if spec is None:
            return AccuracyResult(has_ground_truth=False, rank=None, k=len(candidates))
        for i, c in enumerate(candidates, 1):
            if c.service_id != spec.service_id:
                continue
            if spec.operation_id and c.operation_id != spec.operation_id:
                continue
            return AccuracyResult(has_ground_truth=True, rank=i, k=len(candidates))
        return AccuracyResult(has_ground_truth=True, rank=None, k=len(candidates))
