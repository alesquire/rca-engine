### Step input
* [basic-correct](../data/sample-data/basic-correct) sample source
* [step.1.24.simple-cases-based-tuning.md](step.1.24.simple-cases-based-tuning.md) - a description of previously created samples

### Step Description
This step goal is to add a database to our outages samples and extend story building and RCA construction algorithms to support DB.
There are some database-related concepts:
* database is a Service. Service represents logical DB (in Oracle it is known as Scheme, in PG a database). Service has a dedicated attribute `archetype` that correspond to particular DB technology. It could be `pg`, `redis`, `oracle` etc.   
* entity_id format is described in [entity-contracts.md](../docs/contracts/entity-contracts.md#service)
* database (as Service) doesn't have Operations. Operations call database Service directly. 
* while a database has no operations-microservice has dedicated operations that call database. Operation has attributes:
  * operation_type: client
  * operation_name: `name that correspond to operation performed to DB`
* database participates in the business transaction step. step refers to database entity_id
* the database doesn't have RED metrics as RED metrics are read from traces and DB doesn't write traces. Database performance is measured in terms of service client operation and its RED metrics.   
* (temporary solution that will be revised later). Database writes USE metrics.

Our dataset logically extends `basic-correct` dataset with the following changes:
* microservice A calls database `dbA` once with operatoins `client.SELECT_dbA` 
* microservice B calls database `dbB` twice with operation `client.SELECT_dbB` and `client.INSERT_dbB`
* the call sequence for BT1 is the following:
```plantuml
@startuml

class "A.server1" as A_server1
class "A.client.SELECT_dbA" as A_client_SELECT_dbA
class "dbA" as dbA
class "A.client1" as A_client1
class "B.server1" as B_server1
class "B.client1" as B_client1
class "B.client.SELECT_dbB" as B_client_SELECT_dbB
class "B.client.INSERT1_dbB" as B_client_INSERT1_dbB
class "dbB" as dbB

A_server1 --> A_client_SELECT_dbA 
A_client_SELECT_dbA --> dbA
A_server1 -> A_client1
A_client1 -> B_server1
B_server1 --> B_client_SELECT_dbB
B_client_SELECT_dbB --> dbB
B_server1 --> B_client_INSERT1_dbB
B_client_INSERT1_dbB --> dbB
B_server1 -> B_client1

@enduml
```
* for BT2 it is the following
```plantuml
@startuml

class "A.server2" as A_server2
class "A.client.SELECT_dbA" as A_client_SELECT_dbA
class "dbA" as dbA
class "A.client2" as A_client2
class "B.server2" as B_server2
class "B.client2" as B_client2
class "B.client.SELECT_dbB" as B_client_SELECT_dbB
class "B.client.INSERT2_dbB" as B_client_INSERT2_dbB
class "dbB" as dbB

A_server2 --> A_client_SELECT_dbA 
A_client_SELECT_dbA --> dbA
A_server2 -> A_client2
A_client2 -> B_server2
B_server2 --> B_client_SELECT_dbB
B_client_SELECT_dbB --> dbB
B_server2 --> B_client_INSERT2_dbB
B_client_INSERT2_dbB --> dbB
B_server2 -> B_client2

@enduml
```
note, that SELECT operations are reused between transactions, while INSERT operations are used differently- INSERT1 in BT1 and INSERT2 in BT2.

### Substeps

#### Substep 1. Prepare initial datasets
In this step we assume DB has the following USE metrics:
* `availability`
* `cpu`

In this step we should prepare the following additional datasets that should follow [dataset-contract.md](../data/sample-data/dataset-contract.md):
* `database-insert-errors`. In BT we assume that `B.client.INSERT1_dbB` operations start failing 100% and this failure is distrubed upstream to B.server1, A.client1, A.server1. While all select operations are successful.

We should prepare this dataset and tune all algorithms to handle it.

#### Substep 2. Prepare additional datasets
The following datasets should be added:
* `database-dbB-down`. In this dataset dbB is fown, and it affects all operations with dbB. 100% error rate, but latency is decreased for operations that work with DB as a negative answer is returned immediately.
* `database-overload`. cpu on dbA is increased to 95%, and latency increases 10 times, to it affects all operations with this DB and all upstream operations.

#### Substep 3. Auto-tune pipeline
Now we have enough pipelines to start algorithms fine-tuning. We should implement test and verify cycle:
1. Prepare a list of datasets that should be calculated and store it in a dedicated YAML file near [dataset_calculator.py](../code/rca/engine/orchestrator/dataset_calculator.py). The initial list is
  [basic-errors](../data/sample-data/basic-errors), [basic-latency](../data/sample-data/basic-latency), [basic-outage](../data/sample-data/basic-outage), [database-dbB-down](../data/sample-data/database-dbB-down), [database-insert-errors](../data/sample-data/database-insert-errors), [database-overload](../data/sample-data/database-overload), [sample-data-bt](../data/sample-data/sample-data-bt)
2. Prepare a test that will calculate all datasets in the list and compares predicted value with a target one
3. Prepare and implement a set of additional quality checks. Test should call [dataset_calculator.py](../code/rca/engine/orchestrator/dataset_calculator.py). For example :
* there are no uncorrelated edges. all edges in topology have correlation and weight
* design some other sanity checks
4. Found problems should be prepared as a list. After test run and problems capturing, you should start an investigation cycle and propose the solution how to solve found issues and discrepancy between expected and predicted RC

#### Substep 4. Explore industry approaches for database USE metrics

Scope locked to `archetype = pg` (user, 2026-05-29); `redis`/`oracle` are future
work and reuse the framework below.

**Why DB USE is a special case in our model.** A DB Service owns **no RED** —
it writes no traces, so latency/error/rate of DB work live on the *caller's*
client operation (step body; D2). Therefore the USE set on the `pg` Service is
the **only first-class signal the DB itself owns**. It must do two jobs the
microservice USE set never has to do alone:
1. stand as a **credible root-cause anchor** (a DB-internal fault must be
   rankable on USE alone, because there is no DB-side RED to carry the symptom);
2. **lead** the caller's RED at positive lag so the D5 USE→RED correlation
   channel fires (`use_lead_max_lag` reuse).
This is why `cpu` + `availability` (D6, temporary) is too thin: neither leads a
*connection-exhaustion* or *lock-contention* slowdown, which are the dominant
DB failure modes the datasets in substeps 1–2 model.

**World practice — PostgreSQL, by USE category.** Industry monitors the DB as a
resource with utilization, saturation and internal-error signals, all sourced
from native cumulative-statistics views
([PostgreSQL 27.2 Cumulative Statistics](https://www.postgresql.org/docs/current/monitoring-stats.html))
and re-exported identically by Datadog DBM and the Prometheus exporter:

| USE role | Signal | Native source | What it measures | Proof |
|---|---|---|---|---|
| **Utilization** | host `cpu`, `mem` | OS / cgroup | DB process resource use (already in D6) | [Gregg USE](https://www.brendangregg.com/usemethod.html) |
| **Utilization** | cache hit ratio $h$ | `blks_hit`, `blks_read` (`pg_stat_database`) | read efficiency; a drop means the buffer pool no longer covers the working set → disk-I/O bound. Target ≥ 0.99 | [Datadog](https://www.datadoghq.com/blog/postgresql-monitoring/), [postgres_exporter](https://github.com/prometheus-community/postgres_exporter) |
| **Saturation** | connection saturation $s$ | `numbackends` (`pg_stat_database`) ÷ `max_connections` (`pg_settings`) | share of the connection pool in use; at $s=1$ new callers **block/refuse** → caller latency+error. The canonical DB saturation signal | [Datadog](https://www.datadoghq.com/blog/postgresql-monitoring/), [postgres_exporter](https://github.com/prometheus-community/postgres_exporter) |
| **Saturation** | lock waits / blocked backends | `pg_locks`, `pg_stat_activity.wait_event` | backends stalled on a contended lock — saturation of a logical resource; leads caller latency | [Datadog](https://www.datadoghq.com/blog/postgresql-monitoring/) |
| **Saturation** | temp-file spill | `temp_bytes`, `temp_files` (`pg_stat_database`) | queries exceeding `work_mem` spill to disk → slow | [Datadog](https://www.datadoghq.com/blog/postgresql-monitoring/) |
| **Saturation** | replication lag | WAL apply delay | stale replica; reads diverge | [Datadog](https://www.datadoghq.com/blog/postgresql-monitoring/) |
| **Error** | `deadlocks` | `deadlocks` (`pg_stat_database`) | transactions rolled back on lock conflict — DB-internal error, traffic-independent; any non-zero rate is a fault | [postgres_exporter](https://github.com/prometheus-community/postgres_exporter), [Datadog](https://www.datadoghq.com/blog/postgresql-monitoring/) |
| **Error** | transaction rollback rate | `xact_rollback` ÷ (`xact_commit`+`xact_rollback`) | share of failing transactions | [PostgreSQL stats](https://www.postgresql.org/docs/current/monitoring-stats.html) |
| **Availability** | `availability` | control-plane (not the DB) | up/down (already in D6); consistent with the down-service rule in [metrics-list.md §8](../docs/root-cause-analysis/metrics-list.md) | [Datadog no-data](https://docs.datadoghq.com/monitors/guide/on_missing_data/) |

with, for the two ratio signals (legend after each):

$$s = \frac{b}{B}\in[0,1], \qquad h = \frac{H}{H+R}\in[0,1]$$

— $b$ = `numbackends`, $B$ = `max_connections`; $H$ = `blks_hit`, $R$ = `blks_read`.

**Mapping to our model — `pg` USE vocabulary (locked, user 2026-05-29).** Keep
the set minimal: add only signals that (a) the caller RED cannot already see and
(b) plausibly *lead* it, so each new metric earns the D5 boost. All encode per
D6 (`entity_type = service`, `operation_kind`/`bt`/`step` null,
`metric_id = {service.entity_id}.{metric_type}`).

| metric_type | enum status | family | Role added vs. caller RED |
|---|---|---|---|
| `cpu` | exists ([kmr.py](../code/rca/engine/dto/kmr.py)) | USE | resource utilization (overload dataset) |
| `availability` | exists | AVAILABILITY | up/down anchor (dbB-down dataset) |
| `saturation` | exists | USE | **carries connection saturation $s$** (locked) — the leading signal for pool exhaustion; no new enum member needed |

The existing `saturation` enum member ([kmr.py:74](../code/rca/engine/dto/kmr.py))
holds connection saturation $s$, so the **only change** the pg datasets need
beyond D6 is to *populate* `saturation` on the DB Service — no new `MetricType`.
`mem`, cache-hit, lock-wait, temp-spill, deadlocks and rollback are documented
above as the industry-complete set but are **out of the PoC pg datasets** (user
2026-05-29); revisit only if a later scenario (e.g. lock-contention) requires a
dedicated channel.

**Impact (D6/D5 widening locked; downstream edits pending):**
- **D6 (locked):** the pg USE vocab is `cpu` + `availability` + `saturation`
  (connection-pool fraction $s = b/B$). `mem` is excluded.
- **D5:** the USE→RED channel already covers `saturation` (USE family); the
  `database-overload` scenario (substep 2) should be re-checked to confirm a
  saturation/cpu rise on `dbA` *leads* the caller `SELECT_dbA` latency.
- **[metrics-list.md](../docs/root-cause-analysis/metrics-list.md) (done):** §3 gains
  a PostgreSQL DB-monitoring row; new §6.2 "Database Services — USE is the only
  signal" holds the locked set; §9 gains a DB-USE contract-impact row.

### Design decisions (locked 2026-05-27)

The following decisions were locked during the design discussion before any data generation. They apply across all substeps unless explicitly revised.

#### D1. DB Service identity
- New `identity_type = synthetic` for `archetype = pg` (and future `redis`, `oracle`, ...).
- Single mandatory attribute: `db.name`.
- `unique_name = service.pg.{db.name}` (example: `service.pg.dbA`).
- `personal_name = {db.name}`.
- Adds a new row to the identity table in [entity-contracts.md](../docs/contracts/entity-contracts.md#service).

#### D2. DB client operation naming
- Caller-side operation_name keeps the DB target embedded literally: `SELECT_dbA`, `INSERT1_dbB`, `INSERT2_dbB`.
- `operation_kind = client`. `operation_details` unused.
- Examples:
  - `unique_name = operation.A.client.SELECT_dbA`
  - `unique_name = operation.B.client.INSERT1_dbB`
- `SELECT_dbA` and `SELECT_dbB` remain distinct operation entities (different operation_name strings ⇒ different entity_ids), and the destination DB Service is *also* recoverable from the topology call edge.

#### D3. Topology: Operation → Service call edges
- `topology.calls.to` may be a Service entity_id when the callee has no operations (DB, redis, ...).
- DB never has Operations. All access goes via the caller's client operation, with a single op→service call edge to the DB Service.
- entity-contracts.md topology example must be extended with an op→service edge.

#### D4. Step model: Step → Operation OR Service
- The current invariant `Step → Operation` is loosened to `Step → Operation | Service`.
- DB-pointing step rules:
  - `unique_name = transaction_step.{bt.local_name}.[parent_step_local_name].{service.local_name}` (suffix uses Service local_name in place of Operation local_name).
  - Always a leaf (no children).
  - No per-BT metrics on this step. USE on the DB Service stays at Service scope (no per-BT copies), consistent with [[bt-metric-keyed-by-step]].
- Each BT diagram in this step file now produces a leaf step per DB call (e.g., the step that holds `A.client.SELECT_dbA` is the parent; its child leaf step references `service.pg.dbA`).

#### D5. USE↔RED correlation channel on op→service call edges
- New rule: a `call` edge from an Operation to a *resource Service* (archetype whose entities have no Operations — `pg`, `redis`, `oracle`, future `topic`) is treated as containment-equivalent for the PPR edge-weight composition.
- Concretely:
  - Pair compatibility: include `src.RED × dst.USE` (today only RED×RED on call edges).
  - Lag handling: same as containment — dst USE leads src RED, `use_lead_max_lag` / `use_lead_min_samples` / `use_lead_min_corr` reused.
  - `λ_factor = λ_perim` (default 3.0) when the USE-leads-RED pattern fires; `1.0` otherwise.
- Predicate used by the algorithm: `archetype_has_no_operations(dst.archetype)`. Implementation will derive this from topology, not from a hard-coded archetype list.
- Note: today's `_tier` ([rca_orchestrator.py:309](../code/rca/engine/orchestrator/rca_orchestrator.py)) tags any service-attached metric as `USE` tier regardless of `MetricFamily`, so `MetricFamily.AVAILABILITY` metrics (`availability`, `restarts`) participate in the boost gate identically to `MetricFamily.USE` metrics (`cpu`, `mem`, `saturation`).

#### D6. DB metric vocabulary
- Reuse existing enum members from [kmr.py](../code/rca/engine/dto/kmr.py):
  - `MetricType.AVAILABILITY` (family = `AVAILABILITY`) — 0 = down, 1 = up.
  - `MetricType.CPU` (family = `USE`) — value range **0..1 fraction** (not 0..100 %).
  - `MetricType.SATURATION` (family = `USE`) — **connection-pool saturation** `numbackends / max_connections`, range **0..1 fraction** (added substep 4, user 2026-05-29). `mem`/cache-hit excluded from the PoC pg datasets.
- KMR encoding for all: `entity_type = service`, `operation_kind = null`, `business_transaction_id = null`, `step_id = null`.
- `metric_id = {service.entity_id}.{metric_type}` (per existing KMR rule).

#### D7. `database-insert-errors` failure model
- `B.client.INSERT1_dbB` is the *single* failing operation.
- Failure shape: **immediate error**. The failed call returns at-or-below baseline latency; no timeout.
- Upstream propagation: only error rate rises (no latency anomaly) on `B.server1`, `A.client1`, `A.server1`. Per-BT RED metrics keyed by the corresponding steps reflect the same shape.
- DB itself stays healthy throughout: `dbB.cpu` flat at baseline, `dbB.availability = 1`.
- Other ops on the same DB are unaffected: `B.client.SELECT_dbB` and `B.client.INSERT2_dbB` stay clean (op-specific fault, not DB-wide).
- Error rate trajectory: **step** transition at `first_incident_time` from 0 % to 100 %, held to `end_time` (no ramp).
- Expected RCA outcome: top-1 root cause = `B.client.INSERT1_dbB`. Neither `dbB` nor `B` Service should outrank it.

#### Contract updates required (out of this step's substeps)
The above decisions imply the following edits to [entity-contracts.md](../docs/contracts/entity-contracts.md) before substep 1 data generation:
- Add `pg + synthetic` row to the service identity table.
- Add an op→service example to the topology example.
- Document the loosened Step invariant (`Step → Operation | Service`) and the DB-step `unique_name` suffix rule.
- Add the resource-Service boost rule to the troubleshooting/edge-weights section (or the dedicated constants doc).