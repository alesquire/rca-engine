This folder contains the target architecture and detailed component designs. Architecture synthesized from candidate analysis lives in [analysis/generic-rca-architecture.md](../analysis/generic-rca-architecture.md) (generic reference from candidates, not our target).

* [architecture.md](architecture.md) — top-level target architecture: module decomposition (Catalog, Telemetry, RCA, Incident Management), end-to-end processing flow, tool-block mapping.
* Domain overview for [step 1.31](../../plan/step.1.31-beautify.md) — [editable PNG](../rca-engine-ru-slides/domain-overview.drawio.png).
* Standalone RCA module boundary for [step 1.31](../../plan/step.1.31-beautify.md) — [Editable Draw.io PNG](figures/standalone-rca-module-boundary.drawio.png).
* RCA algorithm walkthrough for [step 1.31](../../plan/step.1.31-beautify.md) — [Editable Draw.io PNG](figures/rca-algorithm-walkthrough.drawio.png).
* Cartservice outage [case study](../rca-engine-ru-slides/03-cartservice-topology.html) — editable Draw.io PNGs for the [full topology](../rca-engine-ru-slides/cartservice-full-topology.drawio.png), [cart operation detail](../rca-engine-ru-slides/cartservice-topology.drawio.png), [anomaly detection](../rca-engine-ru-slides/cartservice-detection.drawio.png), and [Story correlation](../rca-engine-ru-slides/cartservice-story.drawio.png).
* [architecture-redesign-local.md](architecture-redesign-local.md) — step 1.30, Level 1: gap register, critical updates C1–C4 (lifecycle, robust severity with worked cases, re-entrancy, knob retirement), G1 implementation plan with steps and gates.
* [architecture-redesign-strategic.md](architecture-redesign-strategic.md) — step 1.30, Level 2: rare-incident applicability analysis, code-derived behavior models research (contracts, queueing, digital twin, LLM extraction), design changes D1–D4, target components, migration path, open decisions.
* [rca-module-architecture.md](rca-module-architecture.md) — detailed design of the RCA Module: internal diagram, data flow, RCA Topology Storage, Learning, Inference.
* [story-builder.md](story-builder.md) — Story Builder component design: data format, input events, similarity algorithm, NFR calculation, topology store requirements, storage, case studies.
* [story-algorithm-appendix.md](story-algorithm-appendix.md) — pseudo-code appendix for the story construction algorithm: similarity function, online clustering, event attachment, graph/causal integration.
* [volumetrics_calculator.xlsx](volumetrics_calculator.xlsx) — spreadsheet for sizing telemetry/storage volumes (binary).
