This folder contains technology research on how realtime Root Cause Analysis is implemented by modern frameworks. The survey was performed in several steps, each step produced one or more documents:

### Candidate frameworks and generic architecture
* [candidates.md](candidates.md) — initial list of known RCA frameworks (23 systems analyzed, 7 chosen for further investigation — Dynatrace, Datadog, etc.). Selected candidates listed in [selected-candidates.md](selected-candidates.md).
* [generic-rca-architecture.md](generic-rca-architecture.md) — generic 10-step RCA architecture synthesized from the selected candidates; explains how each candidate implements every step and which low-level algorithms are used.
* [algorithms-survey-details.md](algorithms-survey-details.md) — catalogue of low-level algorithms used in RCA architectures with mathematical explanations.

### Specific functional scenarios
* [business-transactions.md](business-transactions.md) — how RCA tools track business transactions.
* [log-based-rca.md](log-based-rca.md) — how logs are mined to detect events used by RCA.
* [real-user-monitoring.md](real-user-monitoring.md) — how end-user experience (Mobile and Web) is detected and analyzed.
* [llm-role.md](llm-role.md) — how LLM is incorporated into the overall RCA cycle.
* [api-clustering.md](api-clustering.md) — clustering raw URLs into API endpoints for stable per-Operation telemetry.
* [advanced-metrics-discovery.md](advanced-metrics-discovery.md) — research on advanced metric discovery and synthesis from traces.
* [rum-scenarios-telemetry-demo.html](rum-scenarios-telemetry-demo.html) — interactive demo of RUM telemetry scenarios.

### Anomaly detection
* [anomaly-detection/anomaly-detection.md](anomaly-detection/anomaly-detection.md) — statistics-based anomaly detection design: algorithm comparison, selection rules, module architecture and contracts.
* [anomaly-detection/sarima.md](anomaly-detection/sarima.md) — SARIMA tutorial with worked numerical examples.
* [anomaly-detection/holt-winters.md](anomaly-detection/holt-winters.md) — Holt-Winters algorithm description.
* [anomaly-detection/prophet.md](anomaly-detection/prophet.md) — Prophet algorithm description.
* [anomaly-detection/stl-esd.md](anomaly-detection/stl-esd.md) — STL+ESD decomposition-based detection.
* [anomaly-detection/detection-and-ranking.md](anomaly-detection/detection-and-ranking.md) — detection-and-ranking flow used to feed the RCA pipeline.

### RCAEval framework
* [rcaeval/algorithms.md](rcaeval/algorithms.md) — algorithms summary.
* [rcaeval/rcaeval.md](rcaeval/rcaeval.md) — RCAEval framework overview.
* [rcaeval/torai.md](rcaeval/torai.md) — TORAI algorithm in detail.
* [rcaeval/torai-step-by-step.ipynb](rcaeval/torai-step-by-step.ipynb) — Jupyter notebook demonstrating TORAI usage.
* [rcaeval/operation-level-data.md](rcaeval/operation-level-data.md) — RCAEval datasets that ship pre-extracted per-Operation RED timeseries (used by step 1.18 case study).
* [rcaeval/non-uniform-edge-handling.md](rcaeval/non-uniform-edge-handling.md) — how RCAEval algorithms treat heterogeneous edge types (Service↔Operation vs Operation↔Operation).
