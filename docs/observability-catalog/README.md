This folder contains the observability catalog model (what entities exist and how they relate) and analysis of how reference vendors implement their catalogs.

## Files

### `data-model/` — our catalog model
* [data-model.md](data-model/data-model.md) — logical data model: layers (Definition, Service, Process, BT, RUM, Resource), entities, telemetry relationships, sizing estimates.
* [data-model-specific-scenarios.md](data-model/data-model-specific-scenarios.md) — edge cases and specific scenarios the data model must cover.
* [model-qa.md](data-model/model-qa.md) — closed design questions with rationale (ServerAPI vs Endpoint, Process/Cluster semantics, etc.).
* [entity-contracts.md](../contracts/entity-contracts.md) — entity ID formats and field contracts (Service, Operation, BusinessTransaction, Step, anomaly). Replaces the historical per-layer Go contracts.

### `third-party-tools-analysis/` — synthesized vendor views
Single source of truth for how each reference vendor implements catalog/topology. **Raw imported materials** live in [../external-documents/](../external-documents/); content here is the synthesized view used by our design.

* [datadog.md](third-party-tools-analysis/datadog.md) — Datadog topology architecture: logical/physical structure, K8s entities, Watchdog RCA usage.
* [dynatrace.md](third-party-tools-analysis/dynatrace.md) — Dynatrace Smartscape topology, Davis AI RCA usage.
* [coroot.md](third-party-tools-analysis/coroot.md) — Coroot topology architecture and RCA usage.
* [datadog-software-catalog.md](third-party-tools-analysis/datadog-software-catalog.md) — Datadog's Software Catalog product (complementary to datadog.md).
