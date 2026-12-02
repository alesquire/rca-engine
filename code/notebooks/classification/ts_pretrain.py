"""Pre-training: fit the categorizer coefficients from manually-labeled series.

Step 1 of two. Reads one sub-folder per category under a `timeseries/rate` root,
extracts the feature vector of every CSV, fits a multinomial logistic-regression
classifier, and writes its **coefficients** (standardization + weight matrix +
intercepts) to `pretrain.yaml`. The training set is not referenced again: step 2
(`ts_categorize`) reads only `pretrain.yaml`. See
`analysis/anomaly-detection/categorization.md` §4, §7.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yaml
from sklearn.linear_model import LogisticRegression

from ts_features import (
    CATEGORIES, FEATURE_NAMES, FeatureExtractor, FeatureVector,
    SEASON_BAND, SEASON_MIN_CYCLES, SUBHARMONICS, WEEKLY_DETECT_MIN_WEEKS,
)

REGULARIZATION: float = 2.0  # inverse-strength C of the logistic regression


@dataclass
class PretrainModel:
    """Fitted logistic-regression coefficients consumed by the categorizer."""
    features: List[str]
    mean: np.ndarray             # per-feature standardization mean
    std: np.ndarray              # per-feature standardization std
    classes: List[str]           # class order of the coefficient rows
    coefficients: np.ndarray     # (n_classes, n_features) weight matrix in standardized space
    intercepts: np.ndarray       # (n_classes,) bias per class
    counts: Dict[str, int] = field(default_factory=dict)

    def to_yaml_dict(self) -> dict:
        return {
            "features": self.features,
            "standardization": {
                "mean": [float(v) for v in self.mean],
                "std": [float(v) for v in self.std],
            },
            "model": {
                "kind": "multinomial logistic regression (standardized features)",
                "classes": list(self.classes),
                "coefficients": [[float(v) for v in row] for row in self.coefficients],
                "intercepts": [float(v) for v in self.intercepts],
            },
            "quality": "daily_seasonality * (1 - noise_level)",
            "meta": {
                "counts": dict(self.counts),
                "regularization_C": REGULARIZATION,
                "season_min_cycles": SEASON_MIN_CYCLES,
                "season_band": SEASON_BAND,
                "subharmonics": list(SUBHARMONICS),
                "weekly_detect_min_weeks": WEEKLY_DETECT_MIN_WEEKS,
            },
        }


class Pretrainer:
    """Fit and persist the logistic-regression categorization coefficients."""

    def __init__(self) -> None:
        self.extractor: FeatureExtractor = FeatureExtractor()
        self.samples: List[FeatureVector] = []
        self.labels: List[str] = []
        self.model: PretrainModel | None = None

    def fit(self, root: Path) -> PretrainModel:
        """Extract features for every labeled file and fit the logistic regression."""
        self.samples = []
        self.labels = []
        bad_files: List[str] = []
        for category in CATEGORIES:
            folder: Path = Path(root) / category
            for csv in sorted(folder.glob("*.csv")):
                df: pd.DataFrame = pd.read_csv(csv)
                if "time" not in df.columns or "value" not in df.columns:
                    print(f"  BAD {category}/{csv.name}  columns={list(df.columns)}", flush=True)
                    bad_files.append(f"{category}/{csv.name}")
                    continue
                fv: FeatureVector = self.extractor.extract(
                    df["time"].to_numpy(dtype=float), df["value"].to_numpy(dtype=float), csv.name)
                self.samples.append(fv)
                self.labels.append(category)
        if bad_files:
            raise ValueError(f"files missing 'time'/'value' columns: {bad_files}")

        matrix: np.ndarray = np.vstack([fv.standardized_input() for fv in self.samples])
        mean: np.ndarray = matrix.mean(axis=0)
        std: np.ndarray = matrix.std(axis=0)
        std[std == 0.0] = 1.0
        standardized: np.ndarray = (matrix - mean) / std

        classifier: LogisticRegression = LogisticRegression(max_iter=5000, C=REGULARIZATION)
        classifier.fit(standardized, np.array(self.labels))

        labels_arr: np.ndarray = np.array(self.labels)
        counts: Dict[str, int] = {c: int((labels_arr == c).sum()) for c in CATEGORIES}

        self.model = PretrainModel(
            features=list(FEATURE_NAMES), mean=mean, std=std,
            classes=[str(c) for c in classifier.classes_],
            coefficients=classifier.coef_, intercepts=classifier.intercept_, counts=counts)
        return self.model

    def self_test(self) -> Tuple[float, List[Tuple[str, str, str]]]:
        """Check that the fitted coefficients reproduce every manual label.

        Re-categorizes each training series with the persisted coefficients and
        returns the accuracy and the `(file_name, true_label, predicted_label)`
        mismatches — ideally empty.
        """
        if self.model is None:
            raise RuntimeError("fit() must run before self_test()")
        weights: np.ndarray = self.model.coefficients
        intercepts: np.ndarray = self.model.intercepts
        classes: List[str] = self.model.classes
        correct: int = 0
        mismatches: List[Tuple[str, str, str]] = []
        for sample, label in zip(self.samples, self.labels):
            standardized: np.ndarray = (sample.standardized_input() - self.model.mean) / self.model.std
            scores: np.ndarray = weights @ standardized + intercepts
            predicted: str = classes[int(np.argmax(scores))]
            if predicted == label:
                correct += 1
            else:
                mismatches.append((sample.file_name, label, predicted))
        return correct / len(self.samples), mismatches

    def save(self, path: Path) -> None:
        if self.model is None:
            raise RuntimeError("fit() must run before save()")
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            yaml.safe_dump(self.model.to_yaml_dict(), fh, sort_keys=False, allow_unicode=True)

    def features_table(self) -> pd.DataFrame:
        """Per-file features and labels, for notebook inspection."""
        rows: List[dict] = []
        for fv, label in zip(self.samples, self.labels):
            rows.append({
                "file_name": fv.file_name, "label": label,
                "zero_fraction": fv.zero_fraction,
                "coefficient_of_variation": fv.coefficient_of_variation,
                "permutation_entropy": fv.permutation_entropy,
                "spectral_entropy": fv.spectral_entropy, "seasonal_power": fv.seasonal_power,
                "low_frequency_power": fv.low_frequency_power,
                "level_variation": fv.level_variation,
                "cycle_autocorrelation": fv.cycle_autocorrelation,
                "dominant_period_days": fv.dominant_period_days,
                "daily_seasonality": fv.daily_seasonality,
                "weekly_seasonality": fv.weekly_seasonality, "noise_level": fv.noise_level,
                "click_factor": fv.click_factor, "envelope_roughness": fv.envelope_roughness,
                "peak_prominence": fv.peak_prominence, "floor_clipping": fv.floor_clipping,
                "quality": fv.quality,
            })
        return pd.DataFrame(rows)


def _project_root(start: Path) -> Path:
    """Walk up until the `timeseries/rate` folder is found; fall back to repo layout."""
    cur: Path = start
    for _ in range(6):
        if (cur / "timeseries" / "rate").exists():
            return cur
        cur = cur.parent
    return start.parents[2]


def main(argv: Optional[List[str]] = None) -> None:
    here: Path = Path(__file__).resolve().parent
    root: Path = _project_root(here)
    parser = argparse.ArgumentParser(description="Pre-train the timeseries categorizer into pretrain.yaml.")
    parser.add_argument("-s", "--source", type=Path, default=None,
                        help="folder with one labeled sub-folder per category "
                             "(default: <project>/timeseries/rate)")
    parser.add_argument("-o", "--out", type=Path, default=None,
                        help="folder to write pretrain.yaml (default: this module's folder)")
    parser.add_argument("--test", action="store_true",
                        help="run the leave-one-out self-test and report mismatches")
    args = parser.parse_args(argv)

    source: Path = args.source if args.source is not None else (root / "timeseries" / "rate")
    out_path: Path = (args.out if args.out is not None else here) / "pretrain.yaml"

    pretrainer: Pretrainer = Pretrainer()
    model: PretrainModel = pretrainer.fit(source)
    pretrainer.save(out_path)
    print(f"fitted on {sum(model.counts.values())} series from {source}: {model.counts}")
    print(f"written: {out_path}")

    if args.test:
        total: int = sum(model.counts.values())
        accuracy, mismatches = pretrainer.self_test()
        print(f"\nself-test (coefficients vs manual labels): accuracy {accuracy:.2f} "
              f"({total - len(mismatches)}/{total})")
        if mismatches:
            for file_name, true_label, predicted in mismatches:
                print(f"  MISMATCH {true_label}/{file_name} -> {predicted}")
        else:
            print("  all labeled series classified correctly")


if __name__ == "__main__":
    main()
