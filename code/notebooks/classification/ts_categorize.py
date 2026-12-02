"""Categorization: assign shape-class factors and a quality score to series.

Loads `pretrain.yaml`, then for an arbitrary folder of CSV timeseries produces
`categorization.csv` with one row per file: a `{category}_factor` column per
class, the argmax `category`, and a `quality` score. See
`analysis/anomaly-detection/categorization.md` §4–§5.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
import yaml

from ts_features import CATEGORIES, FeatureExtractor, FeatureVector


class Categorizer:
    """Logistic-regression categorizer. Reads coefficients from `pretrain.yaml` only.

    Step 2 of two: it never sees the training set — every number it uses comes from
    `pretrain.yaml`. Categorization is `softmax(W · standardized + b)`.
    """

    def __init__(self, mean: np.ndarray, std: np.ndarray, classes: List[str],
                 coefficients: np.ndarray, intercepts: np.ndarray) -> None:
        self.mean: np.ndarray = mean
        self.std: np.ndarray = std
        self.classes: List[str] = classes
        self.coefficients: np.ndarray = coefficients   # (n_classes, n_features)
        self.intercepts: np.ndarray = intercepts       # (n_classes,)
        self.extractor: FeatureExtractor = FeatureExtractor()

    @classmethod
    def load(cls, path: Path) -> "Categorizer":
        with open(path, "r", encoding="utf-8") as fh:
            data: dict = yaml.safe_load(fh)
        mean: np.ndarray = np.array(data["standardization"]["mean"], dtype=float)
        std: np.ndarray = np.array(data["standardization"]["std"], dtype=float)
        classes: List[str] = list(data["model"]["classes"])
        coefficients: np.ndarray = np.array(data["model"]["coefficients"], dtype=float)
        intercepts: np.ndarray = np.array(data["model"]["intercepts"], dtype=float)
        return cls(mean, std, classes, coefficients, intercepts)

    def factors(self, fv: FeatureVector) -> Dict[str, float]:
        """Class probabilities = softmax of the linear scores `W · standardized + b`."""
        standardized: np.ndarray = (fv.standardized_input() - self.mean) / self.std
        scores: np.ndarray = self.coefficients @ standardized + self.intercepts
        scores -= scores.max()
        weights: np.ndarray = np.exp(scores)
        probabilities: np.ndarray = weights / weights.sum()
        by_class: Dict[str, float] = {c: float(p) for c, p in zip(self.classes, probabilities)}
        return {c: by_class.get(c, 0.0) for c in CATEGORIES}

    def categorize_series(self, times: np.ndarray, values: np.ndarray, file_name: str) -> dict:
        fv: FeatureVector = self.extractor.extract(times, values, file_name)
        factors: Dict[str, float] = self.factors(fv)
        category: str = max(factors, key=factors.get)
        row: dict = {"file_name": file_name}
        for c in CATEGORIES:
            row[f"{c}_factor"] = round(factors[c], 4)
        row["category"] = category
        row["quality"] = round(fv.quality, 4)
        row["daily_seasonality"] = round(fv.daily_seasonality, 4)
        row["weekly_seasonality"] = round(fv.weekly_seasonality, 4)
        row["noise_level"] = round(fv.noise_level, 4)
        row["click_factor"] = round(fv.click_factor, 4)
        row["envelope_roughness"] = round(fv.envelope_roughness, 4)
        row["peak_prominence"] = round(fv.peak_prominence, 4)
        row["floor_clipping"] = round(fv.floor_clipping, 4)
        return row

    @staticmethod
    def _identifier(path: Path) -> str:
        """Path relative to the current working directory, with forward slashes."""
        return Path(os.path.relpath(Path(path), Path.cwd())).as_posix()

    def categorize_file(self, path: Path) -> dict:
        """Categorize a single CSV timeseries."""
        df: pd.DataFrame = pd.read_csv(path)
        return self.categorize_series(
            df["time"].to_numpy(dtype=float), df["value"].to_numpy(dtype=float), self._identifier(path))

    def categorize_folder(self, folder: Path) -> pd.DataFrame:
        """Categorize every valid CSV under `folder` (recursively).

        `file_name` is the path relative to the current working directory; files
        lacking the `time`/`value` columns are skipped (not a timeseries).
        """
        files: List[Path] = sorted(Path(folder).rglob("*.csv"))
        rows: List[dict] = []
        for csv in files:
            df: pd.DataFrame = pd.read_csv(csv)
            if "time" not in df.columns or "value" not in df.columns:
                continue
            rows.append(self.categorize_series(
                df["time"].to_numpy(dtype=float), df["value"].to_numpy(dtype=float), self._identifier(csv)))
        return pd.DataFrame(rows)

    def categorize_path(self, source: Path) -> pd.DataFrame:
        """Categorize a folder or a single file into one result table."""
        source = Path(source)
        if source.is_file():
            return pd.DataFrame([self.categorize_file(source)])
        return self.categorize_folder(source)

    def categorize_to_csv(self, source: Path, out_path: Path) -> pd.DataFrame:
        result: pd.DataFrame = self.categorize_path(source)
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        result.to_csv(out_path, index=False, encoding="utf-8")
        return result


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
    parser = argparse.ArgumentParser(description="Categorize timeseries shapes into categorization.csv.")
    parser.add_argument("-i", "--input", type=Path, default=None,
                        help="source folder of CSV series, or a single CSV file "
                             "(default: <project>/timeseries/rate)")
    parser.add_argument("-o", "--out", type=Path, default=None,
                        help="folder to write categorization.csv (default: this module's folder)")
    parser.add_argument("-p", "--pretrain", type=Path, default=None,
                        help="path to pretrain.yaml (default: this module's pretrain.yaml)")
    args = parser.parse_args(argv)

    source: Path = args.input if args.input is not None else (root / "timeseries" / "rate")
    out_path: Path = (args.out if args.out is not None else here) / "categorization.csv"
    pretrain_path: Path = args.pretrain if args.pretrain is not None else (here / "pretrain.yaml")

    categorizer: Categorizer = Categorizer.load(pretrain_path)
    result: pd.DataFrame = categorizer.categorize_to_csv(source, out_path)
    print(f"categorized {len(result)} series from {source}")
    print(f"written: {out_path}")


if __name__ == "__main__":
    main()
