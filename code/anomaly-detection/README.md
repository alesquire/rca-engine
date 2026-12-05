# Anomaly detection

This module classifies time series by shape to inform the choice of anomaly detection rule. The feature extraction and supervised classifier are described in the [categorization design](../../docs/analysis/anomaly-detection/categorization.md).

## Engine

| Module | Purpose |
|---|---|
| [ts_features.py](engine/ts_features.py) | Extract shape, seasonality, and noise features. |
| [ts_pretrain.py](engine/ts_pretrain.py) | Fit logistic regression on labeled CSV series and save the coefficients as `pretrain.yaml`. |
| [ts_categorize.py](engine/ts_categorize.py) | Load the coefficients and classify one CSV or all series in a directory. |

1. Follow the [Quick Start](../../README.md#quick-start) to install dependencies.
2. Train on the labeled classes under `data/timeseries/rate/` from the repository root with `./.venv-rca/Scripts/python.exe code/anomaly-detection/engine/ts_pretrain.py`.
3. Categorize a single series with `./.venv-rca/Scripts/python.exe code/anomaly-detection/engine/ts_categorize.py -i data/timeseries/rate/noizy/14.csv`.

The CLI defaults to the engine directory for `pretrain.yaml` and `categorization.csv`. Use `-o` to choose an output directory, `-s` to select training data, or `-p` to load a different model. Run either script with `--help` for the complete options. On Linux or macOS, use `./.venv-rca/bin/python`.

## Notebooks

Open a notebook with the **Python 3.12 (RCA Engine)** kernel and run its cells manually. The notebooks call the same engine modules as the CLI.

| Notebook | Purpose |
|---|---|
| [Pretrain](notebooks/pretrain.ipynb) | Fit the classifier and inspect feature separation, coefficients, and validation. |
| [Categorize](notebooks/categorize.ipynb) | Load the fitted model, save results, and compare classifications with labels. |
| [Inspect a file](notebooks/inspect-file.ipynb) | Examine the waveform, frequency analysis, and classification for one series. |
