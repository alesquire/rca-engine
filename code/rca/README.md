# RCA

The [engine](engine/) runs incident construction and root-cause ranking on one or more datasets. The [notebooks](notebooks/) call the engine and visualize its intermediate results.

## Module architecture

```plantuml
@startuml
skinparam componentStyle rectangle
skinparam packageStyle rectangle
top to bottom direction

package "notebooks/" {
  component "RCA notebook" as Notebook
  component "PageRank walker" as Walker
}

package "engine/" {
  component "Regression runner" as Regression
  component "DatasetCalculator\nSingle run or batch CLI" as Calculator
  component "RCAOrchestrator\nAnomaly events, correlation, PPR, verdict" as Orchestrator
  component "StoryBuilder\nGroups anomalies into incidents" as Builder
  component "Dataset\nLoads inputs and persists results" as Dataset
  component "RCAConstants / CausalityRegistry" as Rules
  component "ppr_graph\nBuilds the ranking graph" as Graph

  package "dto/" {
    component "Config, Topology, MetricDefinition\nAnomalyEvent" as InputDTO
    component "Story\nAnomalies, Verdict, StoryTroubleshooting" as OutputDTO
  }
}

database "Dataset inputs\nConfig, KMR, topology, time series,\noptional probes and anomaly events" as Inputs
artifact "stories/story-*.yaml" as Results

Notebook --> Orchestrator : calls stages and plots results
Regression --> Calculator : runs datasets from datasets.yaml
Calculator --> Orchestrator : calculate() per dataset
Orchestrator --> Builder : groups AnomalyEvent objects
Orchestrator --> Graph : builds the PPR graph
Orchestrator --> Rules : reads parameters and rules
Orchestrator --> Dataset : loads data and saves results
Dataset ..> InputDTO : loads typed inputs
Builder ..> OutputDTO : builds Stories
Orchestrator ..> OutputDTO : adds verdict and trace
Inputs --> Dataset : YAML and CSV
Dataset --> Results : writes Story YAML
Results --> Walker : reads the saved PPR trace
@enduml
```

1. The [RCA notebook](notebooks/rca-notebook.ipynb) calls stages individually, while the [CLI and batch runner](engine/orchestrator/dataset_calculator.py) call `calculate()` for each dataset.
2. The [orchestrator](engine/orchestrator/rca_orchestrator.py) detects or loads anomaly events, builds Stories, ranks candidates per Story, and selects the strongest result.
3. [Dataset](engine/orchestrator/dataset.py) writes the enriched Story data to YAML, which the [PageRank walker](notebooks/ppr.html) reads to replay the saved ranking graph.

## Run the engine

1. Install the Python environment and generate the demo data using the [Quick Start](../../README.md#quick-start).
2. From the repository root, run `./.venv-rca/Scripts/python.exe code/rca/engine/orchestrator/dataset_calculator.py data/sample-data/basic-outage`.
3. Add a directory argument for each additional dataset, or omit the arguments to run both demo datasets.
4. Open the generated YAML in each dataset's `stories/` directory to inspect the verdict and supporting evidence.

On Linux or macOS, use `./.venv-rca/bin/python`.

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

## Notebooks and visualizations

1. Open the [RCA notebook](notebooks/rca-notebook.ipynb), select **Python 3.12 (RCA Engine)**, and run the cells manually to inspect the pipeline stage by stage.
2. Open the [interactive PageRank walker](notebooks/ppr.html) and select a generated Story YAML, or serve the repository with `./.venv-rca/Scripts/python.exe -m http.server 8000 --bind 127.0.0.1` and load a demo Story at [the local walker URL](http://localhost:8000/code/rca/notebooks/ppr.html).

## DTOs

Data Transfer Objects in [`dto/`](engine/dto/) define the pipeline's data structures:

| DTO                              | Purpose                                                      |
|----------------------------------|--------------------------------------------------------------|
| [`MetricDefinition`](engine/dto/kmr.py) | KMR row: entity_id, entity_type, operation_kind, metric_type |
| [`Topology`](engine/dto/topology.py)    | Services, Operations (with kinds), and call graph            |
| [`AnomalyEvent`](engine/dto/anomaly.py) | AnomalyRaised event with lifecycle, anomaly_score, etc.      |
| [`Story`](engine/dto/story.py)          | Clustered anomaly events forming an incident                 |
| [`Verdict`](engine/dto/verdict.py)      | Ranked root-cause candidates                                 |
| [`StoryTroubleshooting`](engine/dto/story.py) | Correlation and PageRank traces for the incident        |
| [`Config`](engine/dto/config.py)        | Configuration (time windows, thresholds)                     |

## Orchestrator

The [`orchestrator/`](engine/orchestrator/) package holds the BT-scoped RCA pipeline extracted from
`rca-case-study-bt.ipynb`, so it can run inside a notebook *or* headless in a tuning/testing loop.

| Module                                            | Purpose                                                                                          |
|---------------------------------------------------|--------------------------------------------------------------------------------------------------|
| [`Dataset`](engine/orchestrator/dataset.py)              | Sample-data folder accessor: knows the on-disk layout and is the single place that touches the filesystem (load Config / KMR / Topology / timeseries / probes / anomaly events; save anomaly events / stories). |
| [`RCAConstants`](engine/orchestrator/rca_constants.py)   | Every tunable coefficient (similarity weights, PPR damping, correlation gates) in one dataclass.  |
| [`StoryBuilder`](engine/orchestrator/story_builder.py)   | Part A — stateful Story factory: holds the growing Story list and routes each AnomalyEvent (`add_anomaly`) into the most-similar Story or seeds a new one, using a blended similarity (`sim_time`/`sim_topo`/`sim_bt`/`sim_metric`). Pure logic, no I/O. |
| [`RCAOrchestrator`](engine/orchestrator/rca_orchestrator.py) | Receives a `Dataset` (or path), pulls every DTO through it once, delegates Story construction to `StoryBuilder`, and runs Graph RCA. Exposes ordered methods (`detect_anomalies` → `build_stories` → `select_story` → `build_ppr_graph` → `normalize_transitions` → `run_pagerank` → `create_verdict`) plus a one-shot `calculate()`. |
| [`DatasetCalculator`](engine/orchestrator/dataset_calculator.py) | Batch driver — runs `RCAOrchestrator.calculate()` over one dataset (`calculate(path)`) or many (`calculate_all(paths)`), sharing one `RCAConstants` across all of them. Use it from a plain `.py` script when the notebook is overkill (tuning sweeps, the Accuracy@k harness). |

`rca-notebook.ipynb` constructs an `RCAOrchestrator`, calls these methods step by step, and plots the
intermediate state. To sweep a parameter, pass a modified `RCAConstants` to the constructor.

## Utilities

Helper modules in [`utils/`](engine/utils/):

| Module                                                            | Purpose                                                                                |
|-------------------------------------------------------------------|----------------------------------------------------------------------------------------|
| [`download_data.py`](engine/utils/download_data.py)                      | Pull RCAEval sample datasets used by the case-study notebooks.                          |
| [`metrics_synthesis.py`](engine/utils/metrics_synthesis.py)              | Synthesize per-Operation client/server RED metrics from raw datasets (step 1.18). |
| [`gen-basic-datasets.py`](engine/utils/gen-basic-datasets.py)            | Generate the four step-1.24 tuning datasets (`basic-correct`, `basic-errors`, `basic-latency`, `basic-outage`). |
| [`gen-database-datasets.py`](engine/utils/gen-database-datasets.py)      | Generate the three step-1.25 database datasets (`database-insert-errors`, `database-dbB-down`, `database-overload`). |
| [`verify-bt-dataset.py`](engine/utils/verify-bt-dataset.py)              | Validate a BT-scoped dataset against the contract (topology references, KMR coverage, unique_name uniqueness). |

## Execution

The [`execution/`](engine/execution/) package holds end-to-end test/run drivers that exercise the full pipeline against a dataset list.

| Module                                                                    | Purpose                                                                                |
|---------------------------------------------------------------------------|----------------------------------------------------------------------------------------|
| [`datasets.yaml`](engine/execution/datasets.yaml)                                | Flat list of dataset paths (relative to repo root) consumed by the regression test. Append entries here when you produce new datasets. |
| [`regression-test.py`](engine/execution/regression-test.py)                      | Substep-1.25.3 quality gate — runs `DatasetCalculator` over every dataset in `datasets.yaml` and applies seven checks. See [Regression test](#regression-test) below. |
| [`rcaeval-benchmark.py`](engine/execution/rcaeval-benchmark.py) | CLI runner for the archived RCAEval benchmark workflow. |

## Regression test

[`execution/regression-test.py`](engine/execution/regression-test.py) is the substep-1.25.3 quality gate. It loads the dataset list from [`execution/datasets.yaml`](engine/execution/datasets.yaml), runs `DatasetCalculator` over every entry, applies seven checks against the resulting Story / Verdict / Troubleshooting, and prints a per-dataset pass/fail matrix plus a flat problem list.

### Run

```bash
./.venv-rca/Scripts/python.exe code/rca/engine/execution/regression-test.py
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

1. Generate it with one of the `gen-*.py` scripts (or place it manually under `data/sample-data/`).
2. Ensure its `config.yaml` carries an `rca:` block (`service_id`, optionally `operation_id`, optionally `metric_id`) — the test relies on this for ground truth.
3. Append the dataset path to [`execution/datasets.yaml`](engine/execution/datasets.yaml).
4. Rerun the test.
