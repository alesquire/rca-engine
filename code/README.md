# Code Directory

Reference Python implementations and Jupyter notebooks supporting the RCA research.

## Subdirectories

### `notebooks/`

Jupyter notebooks demonstrating the RCA pipeline end-to-end (Story Construction, Graph RCA, Service+Operation model). See [notebooks/README.md](notebooks/README.md) for the full notebook index, expected sample-data layout and DTO descriptions.

## Helper scripts

### `split_metrics.py`

Splits a multi-metric CSV (first column `time`, remaining columns one metric each) into one `time,value` CSV per metric.

```bash
python split_metrics.py <input_csv> [output_dir]
```

### `process_data.py`

Wrapper around `split_metrics.py` for the bundled `notebooks/data.csv` dataset; outputs to `sample-data/timeseries/`.

```bash
python process_data.py
```

### `notebooks/orchestrator/dataset_calculator.py`

Runs the RCA pipeline on one or more datasets. Processes each dataset through `RCAOrchestrator.calculate()`, persists anomaly events, stories and verdicts to disk, prints a brief summary per dataset, and reports overall accuracy (AC@1, AC@3).

**CLI Usage:**

```bash
# Process a single dataset
python notebooks/orchestrator/dataset_calculator.py <path/to/dataset>

# Process multiple datasets
python notebooks/orchestrator/dataset_calculator.py <path1> <path2> <path3>

# Use the default dataset list (defined in the file)
python notebooks/orchestrator/dataset_calculator.py
```

**Examples:**

```bash
python notebooks/orchestrator/dataset_calculator.py sample-data/basic-outage
python notebooks/orchestrator/dataset_calculator.py sample-data/basic-outage sample-data/database-overload
```

When run without arguments, uses the `DATASETS` list defined at the bottom of `dataset_calculator.py`.

## Requirements

Python 3.12. Run `setup.sh` from the project root to create the `.venv` and the `Python 3.12 (APM Research)` Jupyter kernel.
