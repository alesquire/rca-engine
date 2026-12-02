# RCA System Development Plan
<!-- TOC -->
* [RCA System Development Plan](#rca-system-development-plan)
  * [Context](#context)
    * [Plan overview](#plan-overview)
  * [Plan execution rules](#plan-execution-rules)
  * [Plan](#plan)
    * [[In Progress] Phase 1. Analysis and design](#in-progress-phase-1-analysis-and-design)
    * [[Suspended] Phase 2. PoC](#suspended-phase-2-poc)
    * [[] Phase 3. Production readiness](#-phase-3-production-readiness)
    * [[] Phase 4. Agentic RCA](#-phase-4-agentic-rca-)
<!-- TOC -->

## Context
Build and automatic realtime Root Cause Analysis system.

### Plan overview
There are several phases, every phase reaches particular maturity level

| Phase                         | Description                                                                                                                                                                                                                                                                                    | Outcome                                                                                   |
|-------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------|
| Phase 1. Design               | Investigate market leaders, research algorithms, prepare architrcture and high level design.                                                                                                                                                                                                   | Define structure of future solution- basic algirithms and modules                         |
| Phase 2. PoC                  | PoC of runtime RCA on simple application (~10 services). Short list of technologies (microservice, DB and balancer). Simple correlation and graph algorithms. We should check correctness of all concepts and prove that at least for simple scenarios automatic RCA gives trustworthy results | Working proto that will cover only one application and will show an working E2E algorithm |
| Phase 3. Production readiness | Extend scope with wider technology set (Kafka, frontend apps) and apply on real production application (~100 services)                                                                                                                                                                         | Applicability to real production incidents and suspitions, measured MTTR improvement      |
| Phase 4. Agentic RCA          | Involve LLM into complex investigation scenarios to detect Root Cause within microservice, and more complex cases where hypothesis-based approach is required with try-and-check loop                                                                                                          | Agentic approach involved to complex root cause analysis                                  |

## Plan execution rules

* Plan items are enlisted in the [Plan](#plan) chapter of this document
* Plan item progress is tracked in []. It could be Done, In Progress, Suspended or empty
* Items with empty progress are treated as non-planned and lack description
* Items that are suspended are marked as `Suspended` or `Skipped` and should be ignored until they are made In Progress
* Every non-empty item has a dedicated file that contains a detailed description. File has the same name step <plan item name>.md 
* We are working within an In Progress plan item, so you should read only this plan item description
* Mark the task you are working on right now as In Progress
* When Plan item is completed, you should write a "Step outcomes" chapter that should contain all files that were created or affected during the step and short (3-5 sentences) description of the result 

## Plan

### [In Progress] Phase 1. Analysis and design
Decide which algorithms, tools, and approaches to use based on existing research.

- [Done] [step.1.1.candidates-research.md](step.1.1.candidates-research.md)
- [Done] [step.1.2.algorithms-overview.md](step.1.2.algorithms-overview.md)
- [Done] [step.1.3.graph-and-causal-algorithms-analysis.md](step.1.3.graph-and-causal-algorithms-analysis.md)
- [Done] [step.1.4.research-on-algorithms-to-support-business-transactions.md](step.1.4.research-on-algorithms-to-support-business-transactions.md)
- [Done] [step.1.5.topology-storage-architecture-and-db-structure.md](step.1.5.topology-storage-architecture-and-db-structure.md)
- [Done] [step.1.6.watchdog-stories.md](step.1.6.watchdog-stories.md)
- [Done] [step.1.7.api-clustering.md](step.1.7.api-clustering.md)
- [Done] [step.1.8.rum-domain.md](step.1.8.rum-domain.md)
- [Done] [step.1.9.data-model.md](step.1.9.data-model.md)
- [Done] [step.1.10.overall-architecture.md](step.1.10.overall-architecture.md)
- [Done] [step.1.11.story-builder-architecture.md](step.1.11.story-builder-architecture.md)
- [Done] [step.1.12.catalog-and-telemetry-module.md](step.1.12.catalog-and-telemetry-module.md)
- [Done] [step.1.13.anomaly-detection-algorithms-study.md](step.1.13.anomaly-detection-algorithms-study.md)
- [Done] [step.1.14.detection-and-ranking-in-real-cases.md](step.1.14.detection-and-ranking-in-real-cases.md)
- [Done] [step.1.15.metrics-detection-from-tracing.md](step.1.15.metrics-detection-from-tracing.md)
- [Done] [step.1.16.rcaeval-case-study.md](step.1.16.rcaeval-case-study.md)
- [Done] [step.1.17.story-builder-and-rca-update.md](step.1.17.story-builder-and-rca-update.md)
- [Done] [step.1.18.service-and-operation-models-in-rca.md](step.1.18.service-and-operation-models-in-rca.md)
- [Done] [step.1.19.business-operations-and-steps.md](step.1.19.business-operations-and-steps.md)
- [Done] [step.1.20.anomaly-score-and-correlation-window.md](step.1.20.anomaly-score-and-correlation-window.md)
- [Done] [step.1.21.rca-sharpening-on-real-dataset.md](step.1.21.rca-sharpening-on-real-dataset.md)
- [Done] [step.1.22.prepare-more-test-datasets.md](step.1.22.prepare-more-test-datasets.md)
- [Suspended] [step.1.23.prepare-metrics-list-and-rules.md](step.1.23.prepare-metrics-list-and-rules.md)
- [Done] [step.1.24.simple-cases-based-tuning.md](step.1.24.simple-cases-based-tuning.md)
- [Done] [step.1.25.database-samples.md](step.1.25.database-samples.md)
- [Suspended] [step.1.26.complex-causal-relationships.md](step.1.26.complex-causal-relationships.md)
- [Suspended] [step.1.27.timeseries-classification.md](step.1.27.timeseries-classification.md)
- [Skipped] [step.1.28.heuristics-algorithm-removal.md](step.1.28.heuristics-algorithm-removal.md)
- [Skipped] [step.1.29.sequential-story-processing.md](step.1.29.sequential-story-processing.md)
- [In Progress] [step.1.30.architecture-refresh.md](step.1.30.architecture-refresh.md)
- [In Progress] [step.1.31-beautify.md](step.1.31-beautify.md)

**Output:** Technology decisions documented

### [Suspended] Phase 2. PoC
Step-by-step implement prototype and update architecture and design documents

- [Done] [step.2.1.prepare-sample-application.md](step.2.1.prepare-sample-application.md)
- [Done] [step.2.2.load-and-fault-generator.md](step.2.2.load-and-fault-generator.md)
- [Suspended] [step.2.3.anomaly-detection-and-normalization.md](step.2.3.anomaly-detection-and-normalization.md)
- [Suspended] [step.2.4.offline-metrics-processing.md](step.2.4.offline-metrics-processing.md)
- [] Story Builder
- [] 3rd party RCA scenarios demo
- [] PyRCA on test application model
- [] Graph RCA learning and inference
- [] Event detection
- [] Error metric detection by logs
- [] Causal RCA

**Output:** Test that fault scenarios are correctly detected by RCA

### [] Phase 3. Production readiness
- [] Advanced API segmentation. Complex API clustering for cases where there is no url templates
- [] Key Metrics Registry should be autopopulated 
- [] Support extended number of technologies (Kafka, other DBs)

### [] Phase 4. Agentic RCA          