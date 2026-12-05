### Step input
* [architecture.md](../docs/architecture/architecture.md)
* [rca-design.md](../docs/root-cause-analysis/rca-design.md)
* [requirements.md](../docs/requirements.md)

### Overview
Goal of this step is to perform a design of Story Builder architecture component. This component is described on high level in [architecture.md](../docs/architecture/architecture.md). We should prepare design in document [story-builder.md](../docs/architecture/story-builder.md).
Design should follow Domain Driven Design pattern. We should describe:
1. Story data format. Use YAML-based pseudo format. Later we'll adapt it to particular programming language
2. Format of input data what is expected as input events (anomalies, deployment events etc.). Also, should be prepared in YAML pseudo format. 
3. Story preparation algorithm. You should explain all similarity calculations and explain-which metrics are expected and which are correlated. 
4. Story builder NFR calculation
5. Functional and non-functional requirements to RCA topology store, framework recommendation- what should be used as RCA topology store
6. Story storage. I assume typical story processing will last for 1 hour, so it should be persisted. Meanwhile, for PoC reasons it should be possible to store stories in memory
7. Case study that will describe the original demo application. Case study should contain case when there is an infrastructure problem (host outage) that affects some service, used by another service used by some BT.
8. Align the parallel-story example with the [original RCA case study](../obsolete/rca-case-study.md) and the original demo application.

Every list item from list above should be a substep to pe processed sequentially and should have a dedicated chapter. 

### Step outcomes

**Created:**
- [architecture/story-builder.md](../docs/architecture/story-builder.md) — detailed Story Builder design with 8 chapters: data format, input events, clustering algorithm, NFR calculation, topology store requirements, story storage, host outage case study, two parallel Stories case study

**Updated:**
- [architecture/architecture.md](../docs/architecture/architecture.md) — §3.9 Story Builder refreshed with link to story-builder.md, updated similarity formula (sim_bt replacing sim_tags), updated Story structure
- [architecture/rca-module-architecture.md](../docs/architecture/rca-module-architecture.md) — Inference table and data flow updated with link to story-builder.md, refreshed similarity formula and Story output format
- Original demo application document — added four frontend endpoints and their Business Transaction mapping

**Key design decisions:**
- 7 metrics defined: request_rate, error_rate, p95_latency (RED, endpoint-scoped), utilization, saturation, log_error_count (USE, entity-global), availability (cross-layer). Metric correlation 7×7 matrix defined.
- sim_tags replaced with sim_bt (bt_id match only). Infrastructure proximity captured by sim_topo via graph (region→AZ→DC→cluster→host hierarchy is part of topology).
- Depth-limited BFS (max 5 hops) for sim_topo instead of full shortest path — acceptable loss of precision for massive performance gain on 330k-node graph.
- Story storage: in-memory dict for active Stories, YAML files for closed Stories (PoC). NetworkX DiGraph for topology operations.

### Clarifications
* Metrics correlation groups (TODO in rca-design.md) should be defined in substep 3 (Story preparation algorithm)
* BT impact % calculation is NOT part of this step — it belongs to RCA Orchestrator
* Story storage (substep 6) should support time-window queries and historical story lookups, not just basic read/write

