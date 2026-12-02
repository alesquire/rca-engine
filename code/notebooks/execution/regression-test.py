"""Regression test for the RCA pipeline.

Loads the dataset list from `code/notebooks/execution/datasets.yaml`,
runs every dataset through `DatasetCalculator`, applies a fixed set of
quality checks against the resulting Story/Verdict/Troubleshooting, and
prints a per-dataset pass/fail matrix plus a flat problem list.

Per `plan/step.1.25.database-samples.md` substep 3.

Run: python code/notebooks/execution/regression-test.py
Exit: 0 if every check passes on every dataset; 1 otherwise.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

import yaml

PROJECT_ROOT: Path = Path(__file__).resolve().parents[3]
NB_ROOT: Path = PROJECT_ROOT / "code" / "notebooks"
if str(NB_ROOT) not in sys.path:
    sys.path.insert(0, str(NB_ROOT))

from orchestrator.dataset_calculator import DatasetCalculator
from orchestrator.rca_orchestrator import RCAOrchestrator
from dto.story import Story
from dto.kmr import MetricType, MetricFamily, family_of
from dto.verdict import Verdict, RootCauseCandidate

DATASETS_YAML: Path = Path(__file__).resolve().parent / "datasets.yaml"

# Ordered list of check names — used as column headers in the summary table.
CHECK_NAMES: Tuple[str, ...] = (
    "ac_at_1",
    "ac_at_3",
    "metric_match",
    "verdict_present",
    "ppr_converged",
    "anomalous_pairs_correlated",
    "correlation_window_sufficient",
)


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str = ""


@dataclass
class DatasetReport:
    path: str
    elapsed_s: float
    checks: List[CheckResult] = field(default_factory=list)

    @property
    def all_passed(self) -> bool:
        return all(c.passed for c in self.checks)


def load_dataset_list(yaml_path: Path) -> List[Path]:
    spec: dict = yaml.safe_load(yaml_path.read_text())
    return [PROJECT_ROOT / p for p in spec["datasets"]]


# --- individual checks ---
def check_ac_at_1(orch: RCAOrchestrator) -> CheckResult:
    """Top-1 candidate matches the ground-truth root cause from config.yaml."""
    spec = orch.config.rca
    if spec is None:
        return CheckResult("ac_at_1", passed=True, detail="no ground truth in config")
    ac = orch.accuracy()
    if ac.rank == 1:
        return CheckResult("ac_at_1", passed=True)
    if ac.rank is None:
        return CheckResult("ac_at_1", passed=False,
                           detail=f"miss: expected svc={spec.service_id} op={spec.operation_id}")
    return CheckResult("ac_at_1", passed=False, detail=f"correct candidate at rank {ac.rank}, not 1")


def check_ac_at_3(orch: RCAOrchestrator) -> CheckResult:
    """Ground-truth root cause appears anywhere in the top-3."""
    spec = orch.config.rca
    if spec is None:
        return CheckResult("ac_at_3", passed=True, detail="no ground truth in config")
    ac = orch.accuracy()
    if ac.rank is not None and ac.rank <= 3:
        return CheckResult("ac_at_3", passed=True, detail=f"rank {ac.rank}")
    if ac.rank is None:
        return CheckResult("ac_at_3", passed=False, detail="ground-truth RC not in verdict at all")
    return CheckResult("ac_at_3", passed=False, detail=f"correct candidate at rank {ac.rank}, beyond top-3")


def _metric_type_from_id(metric_id: str) -> Optional[MetricType]:
    """Recover MetricType from a metric_id by trying the trailing dot-segment(s).
    Returns None when no known MetricType matches."""
    for mt in MetricType:
        if metric_id.endswith("." + mt.value):
            return mt
    return None


def check_metric_match(orch: RCAOrchestrator) -> CheckResult:
    spec = orch.config.rca
    if spec is None or spec.metric_id is None:
        return CheckResult("metric_match", passed=True, detail="metric not specified in ground truth")
    if orch.story is None or orch.story.verdict is None or not orch.story.verdict.root_cause:
        return CheckResult("metric_match", passed=False, detail="no verdict to inspect")
    top: RootCauseCandidate = orch.story.verdict.root_cause[0]
    if top.metric_id is None:
        return CheckResult("metric_match", passed=True,
                           detail="top candidate has metric_id=null (propagated); skip")
    if top.metric_id == spec.metric_id:
        return CheckResult("metric_match", passed=True)
    # Latency-family exception: latency-50 / latency-90 / latency-95 are
    # interchangeable for matching purposes (same underlying signal at
    # different percentiles). Other families require exact metric match.
    exp_mt: Optional[MetricType] = _metric_type_from_id(spec.metric_id)
    top_mt: Optional[MetricType] = _metric_type_from_id(top.metric_id)
    if (exp_mt is not None and top_mt is not None
            and family_of(exp_mt) is MetricFamily.LATENCY
            and family_of(top_mt) is MetricFamily.LATENCY):
        return CheckResult("metric_match", passed=True,
                           detail=f"latency-family match: top={top_mt.value} vs expected={exp_mt.value}")
    return CheckResult("metric_match", passed=False,
                       detail=f"top metric_id={top.metric_id} != expected {spec.metric_id}")


def check_verdict_present(orch: RCAOrchestrator) -> CheckResult:
    if orch.story is None:
        return CheckResult("verdict_present", passed=False, detail="no story produced")
    if orch.story.verdict is None or not orch.story.verdict.root_cause:
        return CheckResult("verdict_present", passed=False, detail="story has no verdict / empty root_cause")
    return CheckResult("verdict_present", passed=True)


def check_ppr_converged(orch: RCAOrchestrator) -> CheckResult:
    if orch.story is None or orch.story.troubleshooting.ppr is None:
        return CheckResult("ppr_converged", passed=False, detail="no PPR trace")
    ppr = orch.story.troubleshooting.ppr
    if not ppr.converged:
        return CheckResult("ppr_converged", passed=False,
                           detail=f"PPR did not converge after {ppr.iterations} iterations (final_delta={ppr.final_delta:.2e})")
    return CheckResult("ppr_converged", passed=True)


def check_anomalous_pairs_correlated(orch: RCAOrchestrator) -> CheckResult:
    """Every metric pair whose BOTH endpoints fired an anomaly should yield
    a non-zero correlation — either via Pearson (`computed`) or via the
    `co_anomalous` Jaccard fallback. A pair that's both-anomalous yet
    yields zero correlation indicates a real coverage gap in the pair
    statistic (anomaly windows fully disjoint despite both endpoints firing).

    Pairs that fall through with `skipped_no_anomaly` are healthy: by
    definition at least one endpoint never fired, so there's nothing to
    correlate. They do NOT count as a check failure.
    """
    if orch.story is None:
        return CheckResult("anomalous_pairs_correlated", passed=False, detail="no story")
    bad: List[str] = []
    for ew in orch.story.troubleshooting.edge_weights:
        for pc in ew.metric_pair_candidates:
            if pc.src_anomalous and pc.dst_anomalous:
                if pc.correlation is None or pc.correlation == 0:
                    bad.append(f"{pc.src_metric_id} x {pc.dst_metric_id} ({pc.outcome})")
    if not bad:
        return CheckResult("anomalous_pairs_correlated", passed=True)
    summary: str = bad[0] if len(bad) == 1 else f"{len(bad)} pair(s); first: {bad[0]}"
    return CheckResult("anomalous_pairs_correlated", passed=False,
                       detail=f"both-anomalous pair(s) with zero correlation: {summary}")


def check_correlation_window_sufficient(orch: RCAOrchestrator) -> CheckResult:
    if orch.story is None or orch.story.troubleshooting.correlation_window is None:
        return CheckResult("correlation_window_sufficient", passed=False, detail="no correlation_window trace")
    cw = orch.story.troubleshooting.correlation_window
    if not cw.sufficient:
        return CheckResult("correlation_window_sufficient", passed=False,
                           detail=f"window has {cw.samples} samples < n_min={cw.n_min}")
    return CheckResult("correlation_window_sufficient", passed=True)


CHECKS = (
    check_ac_at_1,
    check_ac_at_3,
    check_metric_match,
    check_verdict_present,
    check_ppr_converged,
    check_anomalous_pairs_correlated,
    check_correlation_window_sufficient,
)


def run_all_checks(orch: RCAOrchestrator) -> List[CheckResult]:
    return [chk(orch) for chk in CHECKS]


def print_summary(reports: List[DatasetReport]) -> None:
    name_w: int = max(len(r.path) for r in reports)
    header: str = f"{'dataset':{name_w}s}  " + "  ".join(f"{n:>10s}" for n in CHECK_NAMES) + "    time"
    print(header)
    print("-" * len(header))
    for r in reports:
        cols: str = "  ".join(f"{'ok':>10s}" if c.passed else f"{'FAIL':>10s}" for c in r.checks)
        print(f"{r.path:{name_w}s}  {cols}  {r.elapsed_s:>5.2f}s")


def print_problems(reports: List[DatasetReport]) -> int:
    failures: List[Tuple[str, CheckResult]] = []
    for r in reports:
        for c in r.checks:
            if not c.passed:
                failures.append((r.path, c))
    if not failures:
        print("\nAll checks passed.")
        return 0
    print(f"\nProblems ({len(failures)}):")
    for path, c in failures:
        print(f"  - [{path}] {c.name}: {c.detail}")
    return 1


def main() -> int:
    datasets: List[Path] = load_dataset_list(DATASETS_YAML)
    print(f"Running regression suite over {len(datasets)} dataset(s) from {DATASETS_YAML.name}")
    print()

    import time
    calc: DatasetCalculator = DatasetCalculator()
    reports: List[DatasetReport] = []
    for d in datasets:
        rel_path: str = str(d.relative_to(PROJECT_ROOT)) if d.is_relative_to(PROJECT_ROOT) else str(d)
        t0: float = time.perf_counter()
        try:
            orch: RCAOrchestrator = calc.calculate(d)
            elapsed: float = time.perf_counter() - t0
            checks: List[CheckResult] = run_all_checks(orch)
        except Exception as exc:  # noqa: BLE001 — log+continue, do not abort the suite
            elapsed = time.perf_counter() - t0
            checks = [CheckResult(n, passed=False, detail=f"exception: {type(exc).__name__}: {exc}")
                      for n in CHECK_NAMES]
        reports.append(DatasetReport(path=rel_path, elapsed_s=elapsed, checks=checks))

    print()
    print_summary(reports)
    return print_problems(reports)


if __name__ == "__main__":
    sys.exit(main())
