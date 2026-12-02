# notebooks

Jupyter notebooks demonstrating the RCA pipeline end-to-end.

| Notebook                                                                                 | Purpose                                                                                                      |
|------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------|
| [rca-case-study-service-only.ipynb](../../obsolete/rca-case-study-service-only.ipynb)                   | Service-only RCA case study (no Operations tier). Uses legacy timeseries format.                             |
| [rca-case-study-service-and-operation.ipynb](../../obsolete/rca-case-study-service-and-operation.ipynb) | Service + Operation model with RED/USE metrics and operation kinds.                                          |
| [Two parallel Stories](../../docs/architecture/story-builder.md#8-two-parallel-stories---alignment-with-rca-case-study) | Worked example of Story Builder separation for independent failures. |
| [rca-case-study-bt.ipynb](../../obsolete/rca-case-study-bt.ipynb)                                       | BT-scoped Story Construction + Graph RCA case study, inline implementation. Reference notebook — kept intact. |
| [rca-notebook.ipynb](rca-notebook.ipynb)                                                 | Same BT-scoped pipeline as `rca-case-study-bt.ipynb`, but all calculation runs through the `orchestrator/` package; the notebook keeps only visualization. |
| [classification/pretrain.ipynb](classification/pretrain.ipynb)                           | Timeseries shape categorization — pre-training: extracts FFT/ACF features from labeled RPS series, visualizes periodograms and feature separation, writes `pretrain.yaml` [step.1.27]. |
| [classification/categorize.ipynb](classification/categorize.ipynb)                       | Timeseries shape categorization — apply: loads `pretrain.yaml`, categorizes a folder of series into `categorization.csv` (per-class factors, category, quality). |
| [classification/inspect-file.ipynb](classification/inspect-file.ipynb)                   | Timeseries shape categorization — single-file deep-dive: waveform, FFT periodogram, structure decomposition, how every feature/factor is computed, and the verdict. |

## Prerequisites

The notebooks expect the RCAEval virtual environment and Jupyter kernel. If you have not run the setup yet, follow the instructions in the project root README.md first.

## Data files

### Service + Operation Model

Located in [`sample-data/service-and-operation/`](../../data/sample-data/service-and-operation/):

```
sample-data/service-and-operation/
├── config.yaml                          # Time window parameters
├── key-metric-registry/
│   └── key-metrics-registry.csv         # KMR: 68 metrics
├── timeseries/                          # Per-metric CSV files
├── topology/
│   └── topology.yaml                    # Services, Operations, call graph
└── anomaly_events/                      # Generated AnomalyRaised events (YAML)
```

### Service-Only Model (Legacy)

The original Service-only inputs are absent from this checkout. They used:

```
sample-data/service-only/
├── config.yaml
└── timeseries/                          # Legacy per-service CSV files
```

## Run a notebook

### Option A — IDE (PyCharm / IDEA / VS Code)

Open the `.ipynb` file. Pick the kernel **Python 3.12 (APM Research)** from the kernel selector. Run cells.

### Option B — Browser

From the project root folder:

```bash
./.venv/Scripts/pip install "notebook<7"
./.venv/Scripts/jupyter notebook "code/notebooks/rca-notebook.ipynb"
```

In the kernel selector pick **Python 3.12 (APM Research)**.

## DTOs

Data Transfer Objects in [`dto/`](dto/) define the pipeline's data structures:

| DTO                              | Purpose                                                      |
|----------------------------------|--------------------------------------------------------------|
| [`MetricDefinition`](dto/kmr.py) | KMR row: entity_id, entity_type, operation_kind, metric_type |
| [`Topology`](dto/topology.py)    | Services, Operations (with kinds), and call graph            |
| [`AnomalyEvent`](dto/anomaly.py) | AnomalyRaised event with lifecycle, anomaly_score, etc.      |
| [`Story`](dto/story.py)          | Clustered anomaly events forming an incident                 |
| [`Config`](dto/config.py)        | Configuration (time windows, thresholds)                     |

## Orchestrator

The [`orchestrator/`](orchestrator/) package holds the BT-scoped RCA pipeline extracted from
`rca-case-study-bt.ipynb`, so it can run inside a notebook *or* headless in a tuning/testing loop.

| Module                                            | Purpose                                                                                          |
|---------------------------------------------------|--------------------------------------------------------------------------------------------------|
| [`Dataset`](orchestrator/dataset.py)              | Sample-data folder accessor: knows the on-disk layout and is the single place that touches the filesystem (load Config / KMR / Topology / timeseries / probes / anomaly events; save anomaly events / stories). |
| [`RCAConstants`](orchestrator/rca_constants.py)   | Every tunable coefficient (similarity weights, PPR damping, correlation gates) in one dataclass.  |
| [`StoryBuilder`](orchestrator/story_builder.py)   | Part A — stateful Story factory: holds the growing Story list and routes each AnomalyEvent (`add_anomaly`) into the most-similar Story or seeds a new one, using a blended similarity (`sim_time`/`sim_topo`/`sim_bt`/`sim_metric`). Pure logic, no I/O. |
| [`RCAOrchestrator`](orchestrator/rca_orchestrator.py) | Receives a `Dataset` (or path), pulls every DTO through it once, delegates Story construction to `StoryBuilder`, and runs Graph RCA. Exposes ordered methods (`detect_anomalies` → `build_stories` → `select_story` → `build_ppr_graph` → `normalize_transitions` → `run_pagerank` → `create_verdict`) plus a one-shot `calculate()`. |
| [`DatasetCalculator`](orchestrator/dataset_calculator.py) | Batch driver — runs `RCAOrchestrator.calculate()` over one dataset (`calculate(path)`) or many (`calculate_all(paths)`), sharing one `RCAConstants` across all of them. Use it from a plain `.py` script when the notebook is overkill (tuning sweeps, the Accuracy@k harness). |

`rca-notebook.ipynb` constructs an `RCAOrchestrator`, calls these methods step by step, and plots the
intermediate state. To sweep a parameter, pass a modified `RCAConstants` to the constructor.

## Utilities

Helper modules in [`utils/`](utils/):

| Module                                                            | Purpose                                                                                |
|-------------------------------------------------------------------|----------------------------------------------------------------------------------------|
| [`download_data.py`](utils/download_data.py)                      | Pull RCAEval sample datasets used by the case-study notebooks.                          |
| [`metrics_synthesis.py`](utils/metrics_synthesis.py)              | Synthesize per-Operation client/server RED metrics from raw datasets (step 1.18). |
| [`gen-basic-datasets.py`](utils/gen-basic-datasets.py)            | Generate the four step-1.24 tuning datasets (`basic-correct`, `basic-errors`, `basic-latency`, `basic-outage`). |
| [`gen-database-datasets.py`](utils/gen-database-datasets.py)      | Generate the three step-1.25 database datasets (`database-insert-errors`, `database-dbB-down`, `database-overload`). |
| [`verify-bt-dataset.py`](utils/verify-bt-dataset.py)              | Validate a BT-scoped dataset against the contract (topology references, KMR coverage, unique_name uniqueness). |

## Execution

The [`execution/`](execution/) package holds end-to-end test/run drivers that exercise the full pipeline against a dataset list.

| Module                                                                    | Purpose                                                                                |
|---------------------------------------------------------------------------|----------------------------------------------------------------------------------------|
| [`datasets.yaml`](execution/datasets.yaml)                                | Flat list of dataset paths (relative to repo root) consumed by the regression test. Append entries here when you produce new datasets. |
| [`regression-test.py`](execution/regression-test.py)                      | Substep-1.25.3 quality gate — runs `DatasetCalculator` over every dataset in `datasets.yaml` and applies seven checks. See [Regression test](#regression-test) below. |

## Regression test

[`execution/regression-test.py`](execution/regression-test.py) is the substep-1.25.3 quality gate. It loads the dataset list from [`execution/datasets.yaml`](execution/datasets.yaml), runs `DatasetCalculator` over every entry, applies seven checks against the resulting Story / Verdict / Troubleshooting, and prints a per-dataset pass/fail matrix plus a flat problem list.

### Run

```bash
python code/notebooks/execution/regression-test.py
```

Exit code 0 if every check passes on every dataset; 1 otherwise. No arguments — the dataset list is the only knob, edit `datasets.yaml` to add or remove entries.

### Checks

| Check | Rule |
|---|---|
| `ac_at_1` | Top-1 candidate matches the ground-truth `rca` block in the dataset's `config.yaml` (service_id + operation_id) |
| `ac_at_3` | Ground-truth root cause appears anywhere in the top-3 |
| `metric_match` | Top-1 candidate's `metric_id` matches the configured `metric_id`. Latency-family metrics (latency-50 / -90 / -95) are interchangeable when expected is also latency-family. |
| `verdict_present` | Selected Story carries a non-empty `verdict.root_cause` |
| `ppr_converged` | `troubleshooting.ppr.converged == True` within `max_iterations` |
| `anomalous_pairs_correlated` | Every `metric_pair_candidate` whose BOTH endpoints fired an anomaly yields non-zero correlation — either `computed` (Pearson) or `co_anomalous` (Jaccard, see [rca-case-study-basic.md §3.2.5](../../docs/root-cause-analysis/rca-case-study-basic.md)). Fails only on a true coverage gap (anomaly windows disjoint despite both ends firing). |
| `correlation_window_sufficient` | `correlation_window.samples >= n_min` |

### Adding a new dataset

1. Generate it with one of the `gen-*.py` scripts (or place it manually under `sample-data/`).
2. Ensure its `config.yaml` carries an `rca:` block (`service_id`, optionally `operation_id`, optionally `metric_id`) — the test relies on this for ground truth.
3. Append the dataset path to [`execution/datasets.yaml`](execution/datasets.yaml).
4. Rerun the test.
