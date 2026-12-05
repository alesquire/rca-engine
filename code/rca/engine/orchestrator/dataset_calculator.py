"""DatasetCalculator — run RCAOrchestrator.calculate() over one or many datasets.

Two ways to use this file:

1. **As an importable class** — `from orchestrator import DatasetCalculator`.
2. **As a standalone script** — open this file in your IDE, edit the `DATASETS`
   list at the bottom (paste/uncomment dataset paths), then Run. Each dataset is
   processed via `RCAOrchestrator.calculate()`; anomaly events, stories and
   verdicts are persisted to disk and a one-line summary is printed per dataset.

A single `RCAConstants` is shared across all orchestrators built by one
calculator instance, so tuning sweeps work by constructing a calculator with
the desired constants and running it over the dataset corpus.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Iterable, List, Optional, Union

# Ensure `code/rca/engine/` is on sys.path so `orchestrator.*`, `dto.*` and
# `utils.*` all resolve whether this file is imported as a package module or
# launched as a standalone script (the IDE puts only the script's own
# directory on sys.path).
_ENGINE_ROOT: Path = Path(__file__).resolve().parents[1]
if str(_ENGINE_ROOT) not in sys.path:
    sys.path.insert(0, str(_ENGINE_ROOT))

from dto.verdict import RootCauseCandidate
from orchestrator.dataset import Dataset
from orchestrator.rca_constants import RCAConstants
from orchestrator.rca_orchestrator import RCAOrchestrator


DatasetInput = Union[Dataset, str, Path]


class DatasetCalculator:
    """Run the RCA pipeline on one or many datasets and return their orchestrators."""

    # Default dataset list used when running as a CLI script without arguments.
    DATASETS: List[Path] = None  # Initialized via _init_datasets()

    def __init__(self, constants: Optional[RCAConstants] = None):
        self.constants: RCAConstants = constants or RCAConstants()

    @classmethod
    def _init_datasets(cls) -> None:
        """Initialize DATASETS class variable if not already set."""
        if not hasattr(cls, 'DATASETS') or cls.DATASETS is None:
            cls.DATASETS = cls._default_datasets()

    @staticmethod
    def _default_datasets() -> List[Path]:
        """Return the default list of datasets for CLI execution."""
        sample_data: Path = Path(__file__).resolve().parents[4] / "data" / "sample-data"
        return [sample_data / "basic-outage", sample_data / "basic-latency"]

    def calculate(self, dataset: DatasetInput) -> RCAOrchestrator:
        """Calculate one dataset. Returns the constructed RCAOrchestrator
        (anomaly events / stories / verdict are already persisted on disk).
        """
        orch: RCAOrchestrator = RCAOrchestrator(dataset, constants=self.constants)
        orch.calculate()
        return orch

    def calculate_all(self, datasets: Iterable[DatasetInput]) -> List[RCAOrchestrator]:
        """Calculate every dataset in `datasets` one by one, printing results
        and timing for each. Returns one orchestrator per input, in iteration order.
        If an error occurs for a dataset, it is printed and processing continues."""
        orchestrators: List[RCAOrchestrator] = []
        for d in datasets:
            try:
                start_time = time.perf_counter()
                orch = self.calculate(d)
                elapsed = time.perf_counter() - start_time
                orchestrators.append(orch)
                self._print_result(orch, elapsed)
            except Exception as e:
                dataset_path = str(d.path if isinstance(d, Dataset) else d)
                print(f"  ERROR processing {dataset_path}: {e}")
        return orchestrators

    def _print_result(self, orch: RCAOrchestrator, elapsed: float) -> None:
        """Print a one-line summary for a single dataset."""
        project_root: Path = Path(__file__).resolve().parents[4]
        dataset_path: Path = orch.dataset.path.resolve()
        display_name: str = dataset_path.name
        if dataset_path.is_relative_to(project_root):
            display_name = dataset_path.relative_to(project_root).as_posix()

        n_stories: int = len(orch.stories or [])
        if orch.story is None or orch.story.verdict is None:
            print(f"  {display_name:48s} stories={n_stories}  (no verdict)  [{elapsed:.2f}s]")
            return

        v = orch.story.verdict
        top: Optional[RootCauseCandidate] = v.root_cause[0] if v.root_cause else None
        rc_svc: str = orch.topology.name_of(top.service_id) if top else "-"
        rc_op: str = orch.topology.name_of(top.operation_id) if top and top.operation_id else "-"
        rc_metric: str = top.metric_type if top and top.metric_type else "-"
        perim_score: float = top.perimeter_score if top else 0.0

        ac = orch.accuracy()
        if not ac.has_ground_truth:
            ac_tag = "AC=n/a (no ground truth)"
        elif ac.rank is None:
            ac_tag = f"AC@{ac.k} miss"
        else:
            ac_tag = f"AC@{ac.k} hit (rank {ac.rank})"

        print(f"  {display_name:48s} stories={n_stories}  "
              f"root_cause={rc_svc}  operation={rc_op}  metric={rc_metric}  "
              f"perimeter_score={perim_score:.3f}  {ac_tag}  [{elapsed:.2f}s]")


# ============================================================================
# Executable entry point — runnable from the IDE.
# Edit the DATASETS list below: uncomment / paste the dataset paths to process.
#
# CLI usage:
#   python dataset_calculator.py <dataset_path> [<dataset_path> ...]
#   python dataset_calculator.py  # runs default DatasetCalculator.DATASETS list
# ============================================================================
if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Run RCA pipeline on one or more datasets."
    )
    parser.add_argument(
        "datasets",
        nargs="*",
        type=Path,
        help="Path(s) to dataset directory(ies). If omitted, uses default DATASETS list."
    )
    args = parser.parse_args()

    # Initialize default datasets if needed
    DatasetCalculator._init_datasets()
    DATASETS: List[Path] = args.datasets if args.datasets else DatasetCalculator.DATASETS

    print(f"\n=== Processing {len(DATASETS)} dataset(s) ===")
    calculator: DatasetCalculator = DatasetCalculator()
    orchestrators: List[RCAOrchestrator] = calculator.calculate_all(DATASETS)

    # Print final accuracy summary
    ac_total: int = 0          # datasets with ground truth (denominator for AC@k)
    ac_hits: dict = {1: 0, 3: 0}
    for o in orchestrators:
        ac = o.accuracy()
        if ac.has_ground_truth:
            ac_total += 1
            if ac.rank is not None and ac.rank <= 1:
                ac_hits[1] += 1
            if ac.rank is not None and ac.rank <= 3:
                ac_hits[3] += 1

    if ac_total > 0:
        print(f"\n=== Accuracy over {ac_total} dataset(s) with ground truth ===")
        print(f"  AC@1 = {ac_hits[1]}/{ac_total} = {ac_hits[1] / ac_total:.2%}")
        print(f"  AC@3 = {ac_hits[3]}/{ac_total} = {ac_hits[3] / ac_total:.2%}")

    sys.exit(0 if len(orchestrators) == len(DATASETS) else 1)
