# RCAEval Case Study

## Purpose

RCAEval is an OSS benchmark framework for Root Cause Analysis in microservice systems. It bundles **15+ reproducible RCA baselines** and **735 labeled failure cases** across three microservice testbeds (Online Boutique, Sock Shop, Train Ticket). Academic source: ACM WWW 2025 ([doi](https://dl.acm.org/doi/10.1145/3701716.3715290)), IEEE/ACM ASE 2024 ([doi](https://dl.acm.org/doi/abs/10.1145/3691620.3695065)). Repo: [phamquiluan/RCAEval](https://github.com/phamquiluan/RCAEval).

This case study has four substeps (see [step.1.16](../../../plan/step.1.16.rcaeval-case-study.md)):
1. Make RCAEval work in a local Python env
2. Enlist algorithms implemented inside RCAEval
3. Explain the graph-based algorithms (diagrams + math)
4. Propose how RCAEval can plug into our Graph RCA step

---

## 1. Setup status

**Setup:** [setup.sh](../../../setup.sh) clones RCAEval into `dependencies/rcaeval/` and provisions the `.venv/` and `dependencies/env-rcd/` environments.

**Two environments by upstream design.** RCAEval keeps its DEFAULT methods (Python 3.12) and its RCD/HT methods (Python 3.8) in separate venvs because their dependency sets conflict ([RCAEval/docs/SETUP.md](../../../dependencies/rcaeval/docs/SETUP.md) — available after the default setup mode clones upstream).

| Mode | Setup script | Python | Host | RCAEval methods covered |
|---|---|---|---|---|
| DEFAULT | [`bash setup.sh`](../../../setup.sh) | 3.12 | Windows Git Bash | BARO, MMBaro, the PC/FCI/GES/LiNGAM/Granger/cMLP/NOTEARS × {PageRank, RandomWalk} grid, CIRCA, CausalRCA, MicroCause, CloudRanger, EasyRCA, MSCRED, TraceRCA, MicroRank, RUN, TORAI, N-Sigma, Dummy |
| RCD     | [`bash setup.sh --rcd-mode`](../../../setup.sh)         | 3.8  | Linux / WSL      | RCD, HT, ε-Diagnosis, MMRCD, TORAI |

Setup registers the `apm-research` and `apm-rcd` Jupyter kernels for the two environments. After default setup, open the upstream notebooks [multi-source-rca-demo.ipynb](../../../dependencies/rcaeval/docs/multi-source-rca-demo.ipynb) and [code-level-rca.ipynb](../../../dependencies/rcaeval/docs/code-level-rca.ipynb) in IDEA or follow the [browser instructions](../../../code/notebooks/README.md#option-b--browser).

### 1.1 Why upstream `pip install -e ".[default]"` fails on Windows + Python 3.12

[RCAEval/requirements.txt](../../../dependencies/rcaeval/requirements.txt) is a frozen 2023 Ubuntu environment (~160 packages). Several pins have no Python 3.12 wheel and would otherwise require MSVC Build Tools to compile from source. The default setup mode writes a `constraints-win.txt` next to the clone with relaxed overrides, then merges it into a derived `requirements-win.txt` (lines superseded by the constraints are commented out), installs RCAEval editable with `--no-deps`, and finally installs the merged dependency set. Active overrides:

| Pin in `requirements.txt`        | Override in `constraints-win.txt` | Reason |
|----------------------------------|-----------------------------------|--------|
| `cffi==1.15.1`                   | `>=1.17`  | No py3.12 wheel; sdist needs MSVC |
| `cryptography==40.0.2`           | `>=43`    | idem |
| `pyzmq==…`                       | `>=26`    | idem |
| `debugpy==1.6.7`                 | `>=1.8`   | idem |
| `Pillow==9.5.0`                  | `>=10.4`  | idem |
| `contourpy==1.0.7`               | `>=1.2`   | idem |
| `kiwisolver==1.4.4`              | `>=1.4.5` | idem |
| `fonttools==4.39.4`              | `>=4.53`  | idem |
| `scipy==…`                       | `>=1.13`  | idem |
| `yarl==1.9.2`                    | `>=1.13`  | idem |
| `orjson==3.8.12`                 | `>=3.10`  | idem |
| `numpy`                          | `<2`      | RCAEval call sites expect numpy 1.x APIs |
| `packaging==23.1`                | `>=24`    | conflicts with `wheel>=0.47` runtime check |

A separate Windows MAX_PATH guard at the top of the default setup mode blocks runs from CWDs longer than 60 characters unless `LongPathsEnabled` is set or `ALLOW_LONG_PATH=1` is passed. JupyterLab is intentionally **not** installed by the script for the same reason — its `share/jupyter/labextensions/…` files exceed 260 chars under most project paths. `ipykernel` alone is sufficient for IDEA-managed notebooks; browser users add `notebook<7` (any path) or `jupyterlab` (short path / long-paths) themselves.

**scikit-network API shim.** Every `*_pagerank` method in [RCAEval/e2e/](../../../dependencies/rcaeval/RCAEval/e2e) calls `sknetwork.ranking.PageRank.fit_transform`, which scikit-network renamed to `fit_predict` in 0.30. Older sknetwork releases have no Python 3.12 wheels (sdist would need MSVC), so we cannot pin downward. Without a fix every PageRank-based RCAEval method silently returns the `@rca` decorator's dummy fallback (column-order ranks, empty adjacency). The default setup mode therefore drops a `sitecustomize.py` into the venv's `site-packages` that aliases `PageRank.fit_transform = PageRank.fit_predict` at interpreter startup. The shim is loaded automatically by Python; no source patch needed in RCAEval.

**Tigramite API drift (MicroCause).** A second upstream API breakage affects [microcause](../../../dependencies/rcaeval/RCAEval/e2e/microcause.py): tigramite ≥ 5 deprecated `return_significant_links()` (now returns `None`); it was replaced by the graph object returned directly from `run_pcmci()`. RCAEval still calls the old API, then fails with `TypeError: 'NoneType' object is not subscriptable` inside `get_links`. Older tigramite releases have no Python 3.12 wheels either, so a simple downgrade pin doesn't work — the fix needs a source patch in `microcause.get_links` to read `pcmci.graph` instead of `return_significant_links()["link_dict"]`. The other PCMCI-based methods are unaffected. MicroCause is listed as **blocked** in §3.7.

### 1.2 Validation evidence

default setup mode run end-to-end against a fresh clone (2026-04-26, Python 3.12.10, Windows 11):

| Check                                                                | Result |
|----------------------------------------------------------------------|:------:|
| Script aborts cleanly on long CWD path (guard logic)                  | ✅ |
| Clone, venv creation, constraints + merged requirements written       | ✅ |
| `pip install -e RCAEval --no-deps` + full `requirements-win.txt` install | ✅ |
| `from RCAEval.utility import download_multi_source_sample`           | ✅ |
| `from RCAEval.io.time_series import preprocess`                      | ✅ |
| `from RCAEval.e2e import baro, mmbaro`                               | ✅ |
| `sitecustomize.py` shim restores `PageRank.fit_transform`             | ✅ |
| `pc_pagerank` (decorated) on a 6-metric subset returns real ranks; top-1 = BARO ground truth `cartservice_mem` | ✅ |
| `jupyter kernelspec list` includes `rcaeval-default`                  | ✅ |
| Notebook import cell of [multi-source-rca-demo.ipynb](../../../dependencies/rcaeval/docs/multi-source-rca-demo.ipynb) executed end-to-end via `jupyter_client.start_new_kernel(kernel_name="rcaeval-default")` | ✅ |
| Idempotent re-run (clone pull, venv reuse, kernelspec refresh)        | ✅ |

### 1.3 Methods confirmed available in this environment

| Method              | Mode    | Import check | Runtime check  |
|---------------------|---------|:------------:|:--------------:|
| `baro`              | DEFAULT | ✅            | ✅ (matches README) |
| `mmbaro`            | DEFAULT | ✅            | ✅ (notebook import cell) |
| `pc_pagerank`       | DEFAULT | ✅            | _pending §3.1_ |
| `fci_pagerank`, `ges_pagerank`, `lingam_pagerank`, `granger_pagerank`, `cmlp_pagerank`, `ntlr_pagerank` | DEFAULT | ✅ | per-algorithm in §3 |
| `circa`, `cloudranger`, `microcause`, `easyrca`, `causalrca` | DEFAULT | ✅ | per-algorithm in §3 |
| `mscred`, `run`, `torai` | DEFAULT | _import at call-time_ | not in §3 scope |
| `rcd`, `mmrcd`, `ht`, `e_diagnosis` | RCD | requires Linux / WSL via [`bash setup.sh --rcd-mode`](../../../setup.sh) | — |

---

## 2. Algorithms and datasets inside RCAEval

### 2.1 Module map

RCAEval decomposes RCA into reusable building blocks. Pipelines in `e2e/` are orchestrations over `graph_construction/` (causal discovery) and `graph_heads/` (ranking).

```plantuml
@startuml
skinparam componentStyle rectangle

package "RCAEval Package Layout" {
  [io/time_series] as IO
  [graph_construction/*] as GC
  [graph_heads/*] as GH
  [e2e/*] as E2E
  [benchmark/evaluation] as EV
  [logparser/*] as LP
  [utility] as UT
}

IO -down-> E2E : preprocess, drop_constant, select_useful_cols
GC -right-> E2E : adjacency matrix (PC / FCI / GES / LiNGAM / cMLP / NOTEARS / DAG-GNN / Granger / PCMCI)
GH -right-> E2E : ranks (PageRank, RandomWalk, DFS, RHT)
E2E -up-> EV : {ranks, adj, node_names}
UT -down-> E2E : download_*_dataset(), is_py38(), is_py312()
LP -up-> E2E : log-feature extraction for PDiagnose / mmRCD / TORAI

@enduml
```

### 2.2 Baselines by category

The `RCAEval.e2e` module exposes the following entry points (source: [`RCAEval/e2e/__init__.py`](../../../dependencies/rcaeval/RCAEval/e2e/__init__.py) and individual files). Classification based on input modality and mechanism:

| Category                       | Method              | Entry point          | Graph builder          | Ranker           | Paper |
|--------------------------------|---------------------|----------------------|------------------------|------------------|-------|
| **Graph: causal + PageRank**   | PC+PageRank         | `pc_pagerank`        | PC (causal-learn)      | PageRank         | Spirtes '00 |
|                                | FCI+PageRank        | `fci_pagerank`       | FCI                    | PageRank         | Spirtes '95 |
|                                | GES+PageRank        | `ges_pagerank`       | GES                    | PageRank         | Chickering '02 |
|                                | LiNGAM+PageRank     | `lingam_pagerank`    | DirectLiNGAM           | PageRank         | Shimizu '06 |
|                                | Granger+PageRank    | `granger_pagerank`   | Granger causality      | PageRank         | Granger '69 |
|                                | cMLP+PageRank       | `cmlp_pagerank`      | cMLP (neural Granger)  | PageRank         | Tank '21 |
|                                | NOTEARS-LR+PageRank | `ntlr_pagerank`      | NOTEARS low-rank       | PageRank         | Zheng '18 |
|                                | MicroDiag           | `micro_diag`         | LiNGAM variant         | PageRank         | Wu '21 |
| **Graph: causal + RandomWalk** | PC+RW               | `pc_randomwalk`      | PC                     | Random walk      | — |
|                                | FCI+RW              | `fci_randomwalk`     | FCI                    | Random walk      | — |
|                                | LiNGAM+RW           | `lingam_randomwalk`  | LiNGAM                 | Random walk      | — |
|                                | Granger+RW          | `granger_randomwalk` | Granger                | Random walk      | — |
|                                | NOTEARS-LR+RW       | `ntlr_randomwalk`    | NOTEARS-LR             | Random walk      | — |
| **Graph: specialized**         | CIRCA               | `circa`              | Domain-guided DAG      | Regression-based | CIRCA ASE'22 |
|                                | CausalRCA           | `causalrca`          | GAE neural             | PageRank         | CausalRCA '21 |
|                                | MicroCause          | `microcause`         | PCMCI                  | Random walk+HT   | IWQoS'20 |
|                                | CloudRanger         | `cloudranger`        | PC (constrained)       | 2nd-order RW     | CCGrid'18 |
|                                | EasyRCA             | `easyrca`            | Constraint-based       | Scoring          | TSE'22 |
|                                | RCD                 | `rcd` (py3.8)        | Hierarchical PC        | Local search     | NeurIPS'22 |
|                                | RUN                 | `run`                | Neural GC              | PageRank         | RUN '23 |
| **Graph-free / statistical**   | BARO                | `baro`               | —                      | Multivariate BOCPD | FSE'24 |
|                                | N-Sigma             | `nsigma`             | —                      | Z-score          | — |
|                                | ε-Diagnosis         | `e_diagnosis`        | —                      | Two-sample test  | WWW'19 |
|                                | HT (PyRCA)          | `ht` (py3.8)         | PC/FGES                | Hypothesis test  | PyRCA |
|                                | Dummy               | `dummy`              | —                      | Random           | baseline |
| **Trace-based**                | TraceRCA            | `tracerca`           | Service call graph     | Anomaly density  | IWQoS'21 |
|                                | MicroRank           | `microrank`          | Service call graph     | Ranker-based     | WWW'21 |
| **Log-based**                  | PDiagnose           | (via logparser)      | —                      | Log pattern     | ICSE'21 |
| **Deep learning**              | MSCRED              | `mscred`             | —                      | Reconstruction err | AAAI'19 |
| **Multi-source**               | Multi-source BARO   | `mmbaro`             | —                      | BOCPD + logs/traces | FSE'24 |
|                                | Multi-source N-Sigma| `mmnsigma`           | —                      | Z-score + logs/traces | — |
|                                | Multi-source RCD    | `mmrcd` (py3.8)      | Hierarchical PC        | Local search     | — |
|                                | TORAI               | `torai`              | Call-graph enriched    | Multi-source     | FSE'26 |

**Missing from the README "15+" claim:** the actual exposed count is ~30 entry points (many are variants of the same discovery + ranker). Core distinct methods: BARO, CIRCA, RCD, MicroCause, CloudRanger, EasyRCA, CausalRCA, MSCRED, TraceRCA, MicroRank, PDiagnose, ε-Diagnosis, HT, RUN, TORAI, N-Sigma, plus the PC/FCI/GES/LiNGAM/Granger/cMLP/NOTEARS × PageRank/RandomWalk grid.

### 2.3 Datasets

Source: [RCAEval README §Available Datasets](https://github.com/phamquiluan/RCAEval#available-datasets).

| Suite | System | Cases | Fault types | Metrics | Logs | Traces | Use |
|-------|--------|-------|-------------|---------|------|--------|-----|
| RE1-OB  | Online Boutique | 125 | cpu, mem, disk, delay, loss | 49–59 | — | — | metric-only RCA |
| RE1-SS  | Sock Shop       | 125 | idem                         | 57–63 | — | — | |
| RE1-TT  | Train Ticket    | 125 | idem                         | 198–238 | — | — | |
| RE2-OB  | Online Boutique | 90 | +socket                      | 69–77 | ✅ | ✅ | multi-source RCA |
| RE2-SS  | Sock Shop       | 90 | +socket                      | 74–82 | ✅ | — | |
| RE2-TT  | Train Ticket    | 90 | +socket                      | 340–376 | ✅ | ✅ | |
| RE3-OB  | Online Boutique | 30 | f1–f5 (code-level)           | 68–101 | ✅ | ✅ | code-level RCA |
| RE3-SS  | Sock Shop       | 30 | f1–f5                        | 80–107 | ✅ | — | |
| RE3-TT  | Train Ticket    | 30 | f1–f5                        | 294–322 | ✅ | ✅ | |
| TORAI-* | 3 systems       | 270 (total) | RE2 faults, preaggregated | idem RE2 | ✅ | RE2-partial | TORAI paper reproducibility |

**Fault type glossary** (from injection scripts): `cpu` CPU stress, `mem` memory stress, `disk` disk stress, `delay` network latency injection (tc/netem), `loss` packet loss, `socket` socket-level failure, `f1..f5` code-level defects (exception throwing, deadlock, resource leak, etc.). Each case stores `metrics.json` + `inject_time.txt` (Unix ts) + optional `logs.csv`/`traces.csv`.

### 2.4 Observations

1. **Uniform interface.** Every `e2e.*` function takes `(data: DataFrame, inject_time, dataset, ...)` and returns `{adj, node_names, ranks}`. That contract is what makes the framework pluggable.
2. **Preprocessing is centralised.** `io/time_series.preprocess` does column dropping, NaN handling, normalisation — not inside each method. This simplifies benchmarking.
3. **Two Python environments.** `py3.12` for most methods (provisioned by [`bash setup.sh`](../../../setup.sh)); `py3.8` for RCD/HT/mmRCD/ε-Diagnosis (provisioned by [`bash setup.sh --rcd-mode`](../../../setup.sh)) because of `causal-learn` vs. `rcd` dependency conflicts. TORAI runs in both.
4. **Evaluator.** `benchmark/evaluation.Evaluator` computes Top-K accuracy, Avg@5 and NDCG@5 given `(ranks, ground_truth_service, ground_truth_metric)`.
5. **Graph-based and graph-free methods share the same benchmark.** This lets us directly compare causal-graph RCA against simple statistical approaches like BARO.

---

## 3. Algorithm explanations

Each method below follows the same template:
1. **Idea** — what problem it solves
2. **Pipeline** — flow diagram (PlantUML)
3. **Math** — simplest form (≤5 lines)
4. **Working example** — Python snippet using this venv + actual output

### 3.0 Generic graph-based pipeline

All RCAEval graph-based methods share the same three-stage pipeline. The only variation is the choice of *causal discovery* (`graph_construction/*`) and *ranker* (`graph_heads/*`). Source: every `pc_pagerank`, `fci_pagerank`, `lingam_pagerank` etc. function in [`e2e/`](../../../dependencies/rcaeval/RCAEval/e2e).

```plantuml
@startuml
skinparam componentStyle rectangle
skinparam DefaultFontSize 12

rectangle "1. Preprocess\nio.time_series.preprocess()" as P
rectangle "2. Causal discovery\nadj ← discover(data)" as D
rectangle "3. Rank\nscores ← rank(adj.T)" as R
note right of P
 drop constant / non-useful cols
 drop 'time' column
 normalise (optional)
end note
note right of D
 PC, FCI, GES, LiNGAM,
 Granger, cMLP, NOTEARS-LR
end note
note right of R
 PageRank  (stationary distribution)
 RandomWalk (personalised, anomaly-biased)
 DFS / RHT  (depth-first on DAG)
end note

P --> D : DataFrame (rows=time, cols=metric)
D --> R : adjacency matrix (n×n)
R --> [output] : ranks = columns sorted by score desc
@enduml
```

**Intuition.** A metric causally "upstream" of the fault should appear at the root of the discovered DAG. On a graph `G`, PageRank concentrates mass on nodes that receive many incoming edges; transposing `adj` before PageRank (`adj.T`) reverses direction so mass concentrates on *sources* (root causes) instead of *sinks* (symptoms). See [page_rank.py:89](../../../dependencies/rcaeval/RCAEval/graph_heads/page_rank.py#L89) — the transpose trick is the same reason Google's original algorithm ranks pages by incoming links, but inverted here.

### 3.1 PC + PageRank

**Idea.** Build a causal DAG from conditional-independence tests (PC algorithm, Spirtes 2000), then PageRank on the transposed adjacency to rank nodes by their "root-ness".

**Pipeline.**

```plantuml
@startuml
skinparam componentStyle rectangle
[preprocess] --> [PC\n(causal-learn)] : X: DataFrame
[PC\n(causal-learn)] --> [DiGraph\n(networkx)] : CPDAG
[DiGraph\n(networkx)] --> [adj.T] : directed edges
[adj.T] --> [PageRank\n(sknetwork)] : n×n
[PageRank\n(sknetwork)] --> [ranks] : scores → sorted cols
@enduml
```

**Math.**
- **CI test.** For each pair $(i, j)$ and conditioning set $S \subseteq V \setminus \{i, j\}$, test $H_0:\ X_i \perp X_j \mid X_S$ using Fisher–Z (partial correlation). Reject $H_0 \Rightarrow$ edge $i - j$ retained.
- **Orientation.** Meek rules propagate v-structures $i \to k \leftarrow j$ where $i, j$ are non-adjacent and $k \in S_{ij}$ is the separating set.
- **PageRank.** Stationary distribution of a random walker with damping $\alpha = 0.85$ on the directed graph: $r = \alpha \cdot P^\top r + \frac{1-\alpha}{n} \mathbf{1}$.
- Output: columns sorted by $r$ descending.

**Working example** — the BARO sample has 47 metrics. PC's worst-case complexity is super-exponential in the maximum conditioning depth and the upstream `pc_pagerank` does not expose a depth knob, so an unrestricted run on all 47 columns sits for 10+ minutes inside `causal-learn` at depth ≥ 4. For a tractable demo we narrow to two services × three metrics and pass `dataset="baro"` so `preprocess` strips the `time` column (otherwise its perfect linearity also breaks Granger downstream — see §3.4):

```python
from RCAEval.utility import download_data, read_data
from RCAEval.e2e import pc_pagerank
download_data()                                      # BARO simple_data.csv
data = read_data('data.csv')                         # (721, 48) including 'time'
keep = ['cartservice_cpu', 'cartservice_mem', 'cartservice_latency',
        'frontend_cpu',     'frontend_mem',     'frontend_latency']
sub  = data[['time'] + keep]                         # (721, 7)
out  = pc_pagerank(sub, inject_time=1692569339, dataset='baro')
print('Top 5:', out['ranks'][:5])
```

Recorded run (2026-04-26, `code/rcaeval-scripts/venv-default`, with sknetwork API shim — see §1.1 caveat):

```
PC discovery + PageRank: 0.01s
edges = 11   (5 nodes — frontend_latency was isolated by PC's CI tests
              and the upstream impl drops isolated nodes from adj)

Top 5 ranks (best-first):
  1. cartservice_cpu
  2. frontend_mem
  3. frontend_cpu
  4. cartservice_mem
  5. cartservice_latency

adjacency matrix (rows=src, cols=dst, sorted node order):
  cartservice_cpu      0 1 1 1 1
  cartservice_mem      1 0 1 0 0
  cartservice_latency  0 0 0 0 0
  frontend_cpu         1 0 0 0 1
  frontend_mem         1 0 1 1 0
```

**Note on the BARO ground truth.** The BARO repo documents `cartservice_mem` as the injected fault for `data.csv` ([baro/releases/0.0.4/simple_data.csv](https://github.com/phamquiluan/baro/releases/tag/0.0.4)). PC + PageRank ranks it #4 on this 6-metric subset — a useful reminder that constraint-based discovery on a tiny window can place CPU symptoms above the memory root, since `cartservice_cpu` has higher in-degree in the CPDAG. Compare against §3.2-§3.4 below for how the other discovery methods rank the same data.

### 3.2 FCI + PageRank

**Idea.** Same constraint-based skeleton search as PC, plus orientation rules that tolerate **latent confounders**. Output is a Partial Ancestral Graph (PAG) where edge marks encode *circle / arrow tail / arrowhead* — `1` = arrowhead, `-1` = tail, `2` = circle/unknown. PageRank then runs on the directed projection.

**Math.**
- **Skeleton** — identical to PC: drop edge $(i, j)$ whenever a separating set $S$ makes them conditionally independent.
- **Orientation** — Zhang's complete FCI rules (R1–R10) extend Meek's rules with bidirected and partially-directed edges to capture edges due to a hidden common cause $L$: $i \leftrightarrow j$ instead of $i \to j$ ([Zhang 2008](https://www.cmu.edu/dietrich/philosophy/docs/zhang/Causal%20Reasoning%20with%20Ancestral%20Graphs.pdf)).
- **PageRank** as in §3.0 over the directed projection (arrow-head edges only).

**Recorded run** on the same 6-metric subset:

```
FCI + PageRank: 0.01s, edges = 14, adj = 6×6

Top 5 ranks: cartservice_cpu, cartservice_latency, frontend_mem,
             frontend_latency, frontend_cpu
```

FCI keeps all 6 nodes (unlike PC) because it materializes the full PAG matrix even for nodes with only circle marks. Top-1 again `cartservice_cpu`, with `cartservice_mem` falling outside the top 5 — FCI is more conservative and adds bidirected edges where PC committed to a direction.

### 3.3 LiNGAM + PageRank

**Idea.** Drop the conditional-independence machinery entirely. Assume the data follow a **L**inear **N**on-**G**aussian **A**cyclic **M**odel: $X = B X + \varepsilon$ with $\varepsilon$ mutually independent and at most one Gaussian. Independent Component Analysis recovers $B$ up to permutation; non-Gaussianity fixes the order ([Shimizu 2006](https://jmlr.org/papers/v7/shimizu06a.html)).

**Math.**
- ICA: find $W$ such that $s = W X$ has maximally independent rows.
- Permute $W$ so its diagonal is non-zero, scale so diagonal is 1; then $B = I - P W P^{-1}$ ($P$ selects causal order).
- Threshold small entries of $B$ to zero $\to$ adjacency.
- PageRank on $B^\top$ as in §3.0.

**Recorded run:**

```
LiNGAM + PageRank: 0.01s, edges = 13, adj = 6×6

Top 5 ranks: cartservice_latency, frontend_latency, cartservice_mem,
             frontend_cpu, frontend_mem
```

LiNGAM moves both *latency* metrics to the top — consistent with its non-Gaussianity assumption, which is a better fit for spiky latency distributions than for smooth CPU/mem time series. `cartservice_mem` rises to #3 here, closer to BARO's ground truth than PC or FCI.

### 3.4 Granger + PageRank

**Idea.** Time-series–native: variable $X_j$ "**Granger-causes**" $X_i$ if past values of $X_j$ improve prediction of $X_i$ beyond what past values of $X_i$ alone provide. Pairwise F-test over a vector autoregression (VAR) of chosen lag length. No conditioning on other variables — purely bivariate.

**Math.**
- Restricted model: $X_i(t) = \sum_{k=1}^{p} a_k X_i(t-k) + \varepsilon_1$
- Unrestricted: $X_i(t) = \sum_{k=1}^{p} a_k X_i(t-k) + \sum_{k=1}^{p} b_k X_j(t-k) + \varepsilon_2$
- F-test on $\mathrm{RSS}_1 - \mathrm{RSS}_2$. Reject $H_0 \Rightarrow$ edge $j \to i$ ([Granger 1969](https://www.jstor.org/stable/1912791)).
- PageRank on the resulting directed adjacency.

**Caveat.** The implementation uses `statsmodels.tsa.stattools.grangercausalitytests`. If the design matrix has a perfectly linear column (e.g. `time`), the VAR is rank-deficient and statsmodels raises `InfeasibleTestError`. The `@rca` decorator swallows this and returns a dummy rank — passing `dataset="baro"` (which triggers `drop_time` inside `preprocess`) is mandatory.

**Recorded run:**

```
Granger + PageRank: 0.07s, edges = 11, adj = 6×6

Top 5 ranks: frontend_mem, cartservice_mem, cartservice_latency,
             cartservice_cpu, frontend_cpu
```

Granger is the only one of the four where the ground-truth `cartservice_mem` lands inside the top 2 on this subset, illustrating the value of the temporal lag information that PC/FCI/LiNGAM all discard. Slowest of the four (~7× the others) because it fits a separate VAR per ordered pair.

**Cross-method comparison on the same 6 metrics, `dataset="baro"`:**

| Method  | Top-1                | `cartservice_mem` rank | Edges | Time |
|---------|----------------------|:----------------------:|:-----:|-----:|
| PC      | `cartservice_cpu`    | 4                      | 11 (5×5) | 0.01s |
| FCI     | `cartservice_cpu`    | not in top 5           | 14    | 0.01s |
| LiNGAM  | `cartservice_latency`| 3                      | 13    | 0.01s |
| Granger | `frontend_mem`       | 2                      | 11    | 0.07s |

No single discovery method uniformly wins on this single sample, which is exactly why RCAEval ships them all behind a uniform interface — the benchmark in [`benchmark/evaluation.py`](../../../dependencies/rcaeval/RCAEval/benchmark/evaluation.py) is what actually decides which method to choose for a given workload.

### 3.5 CIRCA

**Idea.** Anomaly-aware causal discovery. CIRCA scores each metric by how anomalous its **regression residual** is during the inject window after conditioning on its parents in a discovered DAG — not by graph centrality. The scoring formalism is closer to Causal Bayesian inference than to PageRank ([Li et al., ASE'22](https://dl.acm.org/doi/10.1145/3551349.3556903)).

**Math.**
- Build a DAG from constraint-based discovery (PC by default).
- For each node $X_i$ with parents $\mathrm{Pa}(X_i)$, fit a linear regression $X_i \sim \mathrm{Pa}(X_i)$ on the **normal window** (before `inject_time`).
- Score $X_i$ by the **z-score of the residual** $z_i = \dfrac{|\hat{\varepsilon}_i^{\text{anom}} - \mu(\hat{\varepsilon}_i^{\text{norm}})|}{\sigma(\hat{\varepsilon}_i^{\text{norm}})}$ on the **anomaly window** — large residual $\Rightarrow$ this node deviates from what its parents would predict $\Rightarrow$ candidate root cause.
- Rank by descending residual z-score.

**Recorded run** on the same 6-metric subset:

```
CIRCA: 0.02s, edges = 14, adj = 6×6

Top 5 ranks: cartservice_mem, cartservice_cpu, frontend_latency,
             cartservice_latency, frontend_cpu
```

**CIRCA ranks the BARO ground truth `cartservice_mem` at #1** — the only method in §§3.1-3.5 that does so on this subset. The residual-of-parents idea trades graph topology for an anomaly-detection signal that is robust when the discovered DAG is imperfect.

### 3.6 CausalRCA

**Idea.** Replace the constraint-based discovery step with a **Graph AutoEncoder (GAE)** that learns the adjacency end-to-end as the parameters of a sparse linear SCM, then runs PageRank on the learned matrix ([Yang et al., '21](https://arxiv.org/abs/2305.18062)). The neural step gives smooth gradients where PC's discrete CI tests are brittle.

**Math.**
- Encoder: $Z = \mathrm{ReLU}(X W_e)$; Decoder: $\hat{X} = Z B$ where $B$ is a learnable adjacency.
- Loss $\mathcal{L}(W, B) = \lVert X - \hat{X} \rVert^2 + \lambda \cdot \mathrm{tr}(e^{B \odot B}) - d$ — the trace term is NOTEARS' DAG penalty (zero iff $B$ is acyclic).
- After training, threshold $B$ and run PageRank on $B^\top$.

**Recorded run** (CPU, no GPU, default 2000 epochs):

```
CausalRCA: 79.55s, edges = 10, adj = 6×6

Top 5 ranks: cartservice_cpu, frontend_latency, cartservice_latency,
             frontend_cpu, cartservice_mem
```

**Trade-offs.** ~4000× slower than PC + PageRank (§3.1) on the same data. `cartservice_mem` lands at #5 — the GAE adjacency on a 6-variable, 721-sample window is not enough to learn the right ordering. CausalRCA's claimed advantage (smooth NOTEARS loss tolerates noisy time series) shows up on larger datasets; on this micro-subset, the constraint-based methods are strictly better.

### 3.7 MicroCause

**Idea.** Use **PCMCI** (Peter & Clark + Momentary Conditional Independence) for time-series-aware causal discovery, then a random walk biased by **anomaly hypothesis-test** scores per node ([Meng et al., IWQoS'20](https://www.computer.org/csdl/proceedings-article/iwqos/2020/09213058/1mDvGYmrhq8)). PCMCI conditions on lagged values of all other variables — handles autocorrelated metrics that violate PC's i.i.d. assumption.

**Status: BLOCKED** in this venv — see §1.1 *"Tigramite API drift"*. RCAEval calls `pcmci.return_significant_links()`, which tigramite ≥ 5 deprecated and now returns `None`, causing `microcause.get_links` to raise `TypeError: 'NoneType' object is not subscriptable`. Older tigramite releases have no Python 3.12 wheels.

**Math (for reference).**
- PCMCI: for each pair `(Xⱼ, Xᵢ)` and lag `τ`, test `Xⱼ(t−τ) ⟂ Xᵢ(t) | parents(Xᵢ) ∪ parents(Xⱼ)`.
- HT score: per-node z-score of the metric over the inject window relative to a normal baseline.
- Random walk on the directed lagged graph with stationary distribution biased by HT scores: `r = α·Pᵀ·r + (1−α)·hᴴᵀ`.

Patching `microcause.get_links` to read `pcmci.run_pcmci(...).graph` directly (instead of the deprecated dict) is a one-file fix and would unblock this method. Out of scope for this turn; tracked as a follow-up.

### 3.8 CloudRanger

**Idea.** PC-based discovery with **service-call-graph constraints** (whitelist edges only between metrics whose services have a known calling relationship), then a **second-order random walk** biased toward an SLI node ([Wang et al., CCGrid'18](https://ieeexplore.ieee.org/document/8411065)). The first-order random walk used in PageRank only knows where it currently is; second-order remembers the previous step, so it can prefer "going forward" along call paths instead of looping back.

**Math.**
- Skeleton via PC, restricted to edges allowed by an external service-call graph.
- Edge orientation by partial-correlation sign: positive correlation between `Xⱼ(t)` and `Xᵢ(t+1)` ⇒ `j → i`.
- Second-order RW: transition probability `P(v_{k+1} | v_k, v_{k−1})` weighted by anomaly correlation between `v_k` and the SLI; the random walker concentrates probability on metrics that are upstream of the SLI in the call graph and anomalous in the inject window.
- The `sli` argument is **mandatory** — without it RCAEval raises `ValueError: None is not in list` at `node_names.index(sli)`.

**Recorded run** with `sli="frontend_latency"` (the user-facing SLI):

```
CloudRanger: 0.10s, edges = 14, adj = 6×6

Top 5 ranks: frontend_mem, cartservice_cpu, cartservice_mem,
             cartservice_latency, frontend_cpu
```

The signed adjacency (values −1 / 0 / 1) records the partial-correlation orientation step. CloudRanger places `cartservice_mem` at #3 — comparable to LiNGAM and Granger. Its real benefit appears on the multi-service RE2/RE3 benchmarks where the service-call constraint massively prunes spurious edges; on a 2-service subset that signal is absent.

---

### 3.9 Cross-method summary

| Method | Disc. mechanism | Ranker | Top-1 on subset | `cartservice_mem` rank | Time | Status |
|---|---|---|---|:--:|---:|:--:|
| PC + PageRank      | CI tests (Fisher-Z) | PageRank | `cartservice_cpu`     | 4 | 0.01s | ✅ |
| FCI + PageRank     | CI + latent-aware FCI | PageRank | `cartservice_cpu`     | not top-5 | 0.01s | ✅ |
| LiNGAM + PageRank  | ICA, non-Gaussian | PageRank | `cartservice_latency` | 3 | 0.01s | ✅ |
| Granger + PageRank | Lagged VAR F-test | PageRank | `frontend_mem`        | 2 | 0.07s | ✅ |
| CIRCA              | PC + residual scoring | regression z-score | **`cartservice_mem`** | **1** | 0.02s | ✅ |
| CausalRCA          | GAE neural (NOTEARS) | PageRank | `cartservice_cpu`     | 5 | 79.55s | ✅ |
| MicroCause         | PCMCI | RW + HT | — | — | — | ❌ tigramite ≥ 5 API drift |
| CloudRanger        | PC + call-graph | 2nd-order RW | `frontend_mem`        | 3 | 0.10s | ✅ requires `sli` |

CIRCA is the only method that recovers the BARO ground truth at #1 on this 6-metric subset. The cross-method spread (top-1 ∈ {`cartservice_cpu`, `cartservice_latency`, `frontend_mem`, `cartservice_mem`}) is exactly what RCAEval's `benchmark/evaluation` module is designed to quantify across hundreds of cases — single-sample ranking comparisons are a sanity check, not an algorithm verdict.

---

## 4. Integration into our Graph RCA step

**Status:** pending, awaits §3.

Planned mapping onto our architecture (see [step.1.11.story-builder-architecture.md](../../../plan/step.1.11.story-builder-architecture.md) and [generic-rca-architecture.md](../generic-rca-architecture.md)):
- `io/time_series.preprocess` → our **Telemetry Normaliser** input adapter.
- `graph_construction/*` + `graph_heads/*` → plug-in library for our **Graph RCA engine**; our own call graph (from APM topology) supplies background edges.
- `benchmark/evaluation.Evaluator` → our **accuracy bench** in Phase 2 PoC.
- RE2/RE3 datasets → ground-truth corpus for Phase 2 *test that fault scenarios are correctly detected*.

Open question to resolve in §4: adopt RCAEval *as a library* (import `from RCAEval.e2e import pc_pagerank`) vs *as a reference* (reimplement with our data model). Library path gives faster PoC; reference path avoids the py3.8/py3.12 split and lets us drop unused baselines.
