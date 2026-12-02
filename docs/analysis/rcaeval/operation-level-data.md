# RCAEval — Operation-level data sources

## Purpose

Step 1.18 introduces a Service + Operation model in RCA (RED metrics on Operations, USE metrics on Services). This note answers four questions for substeps 2 and 3:

1. Which RCAEval datasets ship **pre-extracted Operation-level timeseries** (no trace processing on our side)?
2. Which datasets ship a **prepared topology graph** with Service ↔ Operation distinction?
3. Which RCAEval methods consume multi-tier (Service + Operation) data, and what column layout do they expect?
4. **Recommendation** for the case-study notebook: keep current synthetic dataset, or import a richer one for substep 3?

Scope: **timeseries + graph samples only**. Trace processing is upstream (per [step.1.18](../../../plan/step.1.18.service-and-operation-models-in-rca.md) — "we assume metrics are already captured and graph is also prepared").

## 1. Datasets with pre-extracted Operation-level timeseries

RCAEval's downloadable dataset bundles fall into three tiers. Source: [RCAEval/utility/__init__.py](../../../dependencies/rcaeval/RCAEval/utility/__init__.py) `download_*_sample()` and `download_*_dataset()` functions.

| Bundle | Files shipped | Operation-level RED? | Service-level USE? | Service-level RED aggregate? |
|---|---|:---:|:---:|:---:|
| `download_data` (BARO simple) | `data.csv` (47 cols) | ❌ | ✅ `_cpu`, `_mem` | ✅ `_latency` |
| `download_multi_source_sample` | `metrics.csv`, `tracets_lat.csv`, `tracets_err.csv`, `traces.csv`, `logs.csv`, `logts.csv`, `inject_time.txt`, `cluster_info.json` | ✅ via `tracets_*` | ✅ via `metrics.csv` | ✅ via `metrics.csv` |
| RE1-OB / RE2-OB / RE3-OB (Zenodo, 125–270 cases) | per-case folders mirroring `multi-source-data` | ✅ (RE2/RE3 only) | ✅ | ✅ |

**Key file: `tracets_lat.csv`** — pre-extracted per-Operation latency time series. Verified column layout from the downloaded sample (1442 rows, 1Hz):

```
time, currencyservice_Convert, frontendservice_frontend,
productcatalogservice_GetProduct, currencyservice_GetSupportedCurrencies,
cartservice_GetCart, recommendationservice_ListRecommendations,
adservice_GetAds, productcatalogservice_ListProducts, cartservice_AddItem,
shippingservice_GetQuote, traceservice_Export, health_Check,
checkoutservice_PlaceOrder, paymentservice_Charge, shippingservice_ShipOrder,
cartservice_EmptyCart, emailservice_SendOrderConfirmation
```

Column naming convention: `<service>_<operation>`. 17 Operations across 11 Services. `tracets_err.csv` mirrors the same layout for error rate. Both files are produced upstream by RCAEval's trace-extraction utility (we do not invoke it; we treat these CSVs as input).

**`metrics.csv`** in the same bundle holds:
- Per-Service USE: `<service>_cpu`, `<service>_mem`, `<service>_diskio`
- Per-Service RED aggregate: `<service>_latency-50`, `<service>_latency-90` (aggregate of all the service's Operations)

This means a single bundle covers both layers: Operation-level RED in `tracets_*.csv`, Service-level USE + aggregate RED in `metrics.csv`.

## 2. Datasets with a prepared topology graph

**RCAEval ships no separate graph file.** Topology must come from one of three places:

| Source | Granularity | Notes |
|---|---|---|
| Static service map (per testbed, README) | Service → Service | Online Boutique map known a priori; this is what [the original Service-only notebook](../../../obsolete/rca-case-study-service-only.ipynb) uses |
| `traces.csv` parent-span chains | Service → Service or Operation → Operation | Requires trace processing — out of scope per Q1 answer |
| Constructed by methods at runtime | Method-specific | `cloudranger`, `microrank`, `tracerca` build call graphs internally from trace data |

**Implication.** For the case-study notebook we declare a static topology table (already present in current notebook for Service edges) and extend it manually — for substep 3 each Service → Service edge expands to one Operation → Operation pair. The 17 Operations in `tracets_lat.csv` provide the closed list of Operation identifiers.

## 3. Methods that consume multi-tier (Service + Operation) data

Source: [RCAEval/e2e/](../../../dependencies/rcaeval/RCAEval/e2e/) — grep for `tracets_lat`/`tracets_err`/`operationName`.

| Method | Consumes Operation-level? | How | Notes |
|---|:---:|---|---|
| `mmbaro` ([baro.py](../../../dependencies/rcaeval/RCAEval/e2e/baro.py)) | ✅ | Z-score per column on `metrics`, `logts`, `tracets_lat`, `tracets_err` separately, then merged ranking | Graph-free; treats all sources uniformly. Demoed in [multi-source-rca-demo.ipynb](../../../dependencies/rcaeval/docs/multi-source-rca-demo.ipynb). |
| `mmnsigma` ([baro.py:63](../../../dependencies/rcaeval/RCAEval/e2e/baro.py#L63)) | ✅ | Same pattern as `mmbaro` | Z-score variant |
| `mmrcd` ([mmrcd.py:427](../../../dependencies/rcaeval/RCAEval/e2e/mmrcd.py#L427)) | ✅ | Hierarchical PC discovery across modalities | py3.8 venv only |
| `torai` ([torai.py:74](../../../dependencies/rcaeval/RCAEval/e2e/torai.py#L74)) | ✅ | Multi-source ensemble, call-graph aware | Multi-source RCA |
| `tracerca` ([tracerca.py](../../../dependencies/rcaeval/RCAEval/e2e/tracerca.py)) | ⚠️ | Per-Operation anomaly density from raw `traces.csv` (does its own trace processing) | Out of scope per Q1 |
| `microrank` ([microrank.py:275](../../../dependencies/rcaeval/RCAEval/e2e/microrank.py#L275)) | ⚠️ | Same — builds call graph from raw spans | Out of scope per Q1 |
| `pc_pagerank` and the rest of the discovery × ranker grid | ❌ | Single `DataFrame` input only — would need a horizontally concatenated frame | Operate on `metrics.csv` alone in current usage |

The "Service + Operation" support inside RCAEval is concentrated in the **multi-source family** (`mmbaro`, `mmnsigma`, `mmrcd`, `torai`). They expect a dict `{ "metric": ..., "tracets_lat": ..., "tracets_err": ..., ... }` — already aligned with the column convention `<service>_<metric>` for metrics and `<service>_<operation>` for tracets.

## 4. Recommendation for the case-study notebook

**Substep 2 (interim, 2 Operations per Service)** — synthesize from the historical Service-only time series. Cheap, preserves the known `cartservice` fault scenario, no network/data-format work. Split rule: each `<svc>_<RED>.csv` becomes `<svc>.client_<RED>.csv` (~30%) and `<svc>.server_<RED>.csv` (~70%) with mild jitter. USE metrics stay per-Service.

**Substep 3 (target, per-pair Operations)** — replace synthetic data with **`download_multi_source_sample()`** from RCAEval. Two reasons:

1. The sample ships exactly what we need: per-Operation RED timeseries (`tracets_lat.csv`, `tracets_err.csv`) plus per-Service USE (`metrics.csv`). Layout and naming match the model in [rca-design.md](../../root-cause-analysis/rca-design.md).
2. The 17 Operations are real (not synthetic), enabling validation against `mmbaro` ranking output as a sanity cross-check.

Trade-off: the `multi-source-data` sample's injected fault is `redis_mem` (different from current notebook's `cartservice` scenario). Either accept that and re-frame the notebook narrative, or pick a different RCAEval case from the RE2-OB Zenodo dataset (90 cases, includes a `cartservice_*` family). Decision deferred to substep 3 when the choice has direct impact on notebook narrative.

**Topology** — static Service → Service map kept as today's notebook; for substep 3 expanded by code into Operation → Operation pairs using `tracets_lat.csv` columns as the closed list of Operation IDs. No trace processing required.

## Summary

- ✅ Pre-extracted per-Operation RED timeseries available in `multi-source-data` (and RE2/RE3 Zenodo bundles) via `tracets_lat.csv` / `tracets_err.csv`.
- ✅ Per-Service USE in `metrics.csv` of the same bundle — multi-tier model fully covered.
- ❌ No prepared graph file; topology stays statically declared in the notebook.
- ✅ Multi-source RCAEval methods (`mmbaro`, `mmnsigma`, `mmrcd`, `torai`) consume Service + Operation data via a `{metric, tracets_lat, tracets_err, ...}` dict.
- 🎯 Substep 2 → synthesize; substep 3 → import `download_multi_source_sample()`.
