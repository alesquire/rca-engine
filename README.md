## Realtime Automatic Root Cause Analysis system

### Project Goal
Project goal is to build a realtime Root Cause Analysis (RCA) system with capabilities inspired by Datadog Watchdog and Dynatrace Davis AI, and other modern OpenSource RCA engine.
System should:

| What                                                                                     | How                                                                                                                                 |
|------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------|
| Reduce Mean Time To Recovery - time SRE spends to detect problem location and root cause | By knowing observed system architecture (entities, relationships), runtime state and statistically correct behavior                 |
| Reduce configuration time SRE engineer spends on Observability platform configuration    | Automatic discovering of all observed system services, resources and business transactions and applying default monitoring patterns |

![domain-overview.drawio.png](docs/rca-engine-ru-slides/domain-overview.drawio.png)

Generic approach:
* We build a Digital Twin of observed system with all
* Continuously track main signals (RED, USE metrics) and changes being made
* Continuously learn solution behavior patterns - regular (correct) state and failed (malicious) cases
* Automatically detect anomalies in signals and relationships - deviations from expected behavior
* Perform Root Cause Analysis to detect what caused current problem and why, by using:
  * Relationships to determine possible cause directions
  * Long-term and short-term signals correlation patterns
  * Heuristical algorithms (incl. LLM-based) that make and checks hypothesis

### Quick Start

Use Python 3.12 and Bash (Git Bash on Windows). From the repository root, copy and run each command separately.

1. Install the dependencies and generate the demo inputs.

   `bash setup.sh`

2. Run RCA on one model.

   `./.venv-rca/Scripts/python.exe code/rca/engine/orchestrator/dataset_calculator.py data/sample-data/basic-outage`

On Linux or macOS, use `./.venv-rca/bin/python` in the examples. The [setup script](setup.sh) installs the CLI and Jupyter dependencies into `.venv-rca` and creates two synthetic models locally.

#### Read the result

The [calculator](code/rca/engine/orchestrator/dataset_calculator.py) prints this summary for `basic-outage`. The elapsed time varies by run.

```text
=== Processing 1 dataset(s) ===
  data/sample-data/basic-outage                    stories=2  root_cause=B  operation=-  metric=availability  perimeter_score=0.761  AC@3 hit (rank 1)  [0.19s]

=== Accuracy over 1 dataset(s) with ground truth ===
  AC@1 = 1/1 = 100.00%
  AC@3 = 1/1 = 100.00%
```

The [pipeline](code/rca/engine/orchestrator/rca_orchestrator.py) writes `story-001.yaml` and `story-002.yaml` under `data/sample-data/basic-outage/stories/`. Open `data/sample-data/basic-outage/stories/story-001.yaml` and find `verdict.root_cause`. The first entry ranks service `B` and its availability metric as the top candidate. `operation_id: null` means the candidate is at service level.

```yaml
verdict:
  root_cause:
  - service_id: service.microservice.basic.B
    operation_id: null
    step_id: null
    metric_id: service.microservice.basic.B.availability
    metric_type: availability
    rc_role: resource
    score: 0.314
    perimeter_score: 0.761
```

This excerpt shows the top candidate. The same file contains the full ranking, the incident's anomalies, and the `troubleshooting` trace.

#### Run a set of models

`./.venv-rca/Scripts/python.exe code/rca/engine/orchestrator/dataset_calculator.py data/sample-data/basic-outage data/sample-data/basic-latency`

Pass one directory per model. The calculator prints a separate summary for each and saves results in that model's `stories/` directory. It reports AC@1 and AC@3 over models whose `config.yaml` defines the expected root cause. See the [dataset layout](code/rca/engine/orchestrator/dataset.py).

#### Develop in the notebook

`./.venv-rca/Scripts/python.exe -m notebook code/rca/notebooks/rca-notebook.ipynb`

1. Open the [RCA notebook](code/rca/notebooks/rca-notebook.ipynb) in Jupyter or your IDE and select **Python 3.12 (RCA Engine)** from `.venv-rca`.
2. Set `DATA_ROOT` in the first code cell to the model directory. A fresh checkout uses the generated `basic-latency` model.
3. Run cells manually from top to bottom and inspect the anomaly timeline, transaction topology, Story assembly, and root-cause ranking.
4. Make algorithm changes in the shared [orchestrator](code/rca/engine/orchestrator/), then restart the kernel and rerun the affected stages with their preceding cells.

### Project Structure
See [RCA](code/rca/README.md) and [anomaly detection](code/anomaly-detection/README.md) for the engine and notebook entry points, and the [project index](table-of-contents.md) for the full hierarchy.

### Development Approach
Development is performed using Claude Code, so main project rules are described in [AGENTS.md](AGENTS.md)
