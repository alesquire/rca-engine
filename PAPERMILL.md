# Papermill Notebook Execution Guide

## Overview

Run the [RCA notebook](code/notebooks/rca-notebook.ipynb) from the command line with [Papermill](https://papermill.readthedocs.io/).

## Prerequisites

[Project setup](setup.sh) installs Papermill and registers the `apm-research` kernel.

## Basic Usage

Run from the project root.

```bash
.venv/Scripts/python.exe -m papermill code/notebooks/rca-notebook.ipynb output.ipynb -k apm-research
```

### Select a dataset

The notebook reads `DATA_ROOT` from its first cell and defaults to [sample-data-bt](data/sample-data/sample-data-bt).

Change `DATA_ROOT` in that cell before execution to select another [project dataset](data/sample-data/README.md).

## External Anomalies Mode

Set `external_anomalies: true` in the selected dataset configuration to use the precomputed events under `anomaly_events/`.

See the [dataset configuration contract](docs/contracts/entity-contracts.md#dataset-configuration-configyaml).

## Troubleshooting

### "No module named 'dto'" or "No module named 'RCAEval'"

Ensure you're using the venv Python, not the global Python:
```bash
.venv/Scripts/python.exe -m papermill ...
```

Run from the project root so the first cell can resolve local modules.

### "Kernel not found"

Re-run setup to register the kernel:
```bash
bash setup.sh
```

Or manually:
```bash
.venv/Scripts/python.exe -m ipykernel install --user --name apm-research --display-name "Python (apm-research)"
```

### "execution_count is a required property"

The notebook should have `execution_count: null` for all code cells. Re-run setup or manually clean the notebook:
```bash
# In Jupyter: Cell -> All Output -> Clear
```

## See Also

- [Papermill Documentation](https://papermill.readthedocs.io/)
- [setup.sh](setup.sh) - Setup script that installs Papermill and configures notebooks
- [README.md](README.md) - Project overview
