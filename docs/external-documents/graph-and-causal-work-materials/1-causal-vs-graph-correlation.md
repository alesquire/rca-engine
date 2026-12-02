
# here you rely on an attached documents. They are given as a reference. I can't guarantee that they are precise and consistent/ use web search instead, also Academic papers to get the truth. Update previous answer and especially - a final table and add references not only to attached files but also to real external sources

Causal RCA and graph-based RCA both use a graph, but they use it for different things: graph-based RCA diffuses anomaly evidence over a dependency graph (any directed cyclic graph is fine), while causal RCA builds a *causal model* (usually a DAG or time-indexed graph) and answers “what-if” and attribution questions on that model.[^1][^2][^3][^4]

## Core difference: semantics and math

- **Graph-based RCA (topology‑driven)**
    - The graph encodes *dependency / correlation*: “service A calls B”, “A’s anomaly can propagate to B”.
    - Edges are not required to be strictly causal in the Pearl sense; they are influence paths used for propagation or scoring.[^5][^6]
    - Algorithms: random walk / Personalized PageRank, fault-tree / graph traversal, heuristic multi-signal scoring, etc.[^7][^3][^4]
- **Causal RCA (SCM / causal‑graph‑driven)**
    - The graph is a **causal graph**: usually a DAG with explicit causal mechanisms $X_i = f(PA_i, N_i)$, where edges mean “changing parent causes a change in child”.[^2][^8][^9][^1]
    - The model supports interventions and counterfactuals (“if node X had behaved normally, would the anomaly remain?”) and systematic attribution (e.g. Shapley values over an SCM).[^10][^8][^9]
    - Algorithms: structural causal models (SCMs), graphical causal models (GCMs), causal discovery (PC, LiNGAM, GES, Granger, neural Granger), Bayesian networks, CIRCA-style causal inference.[^11][^3][^4][^1][^2]

So: **graph-based RCA = propagate anomaly scores on a dependency graph; causal RCA = build and reason on a causal generative model, often over a derived (usually acyclic) graph.**

## Graph-based RCA in existing engines

Representative systems that are clearly graph-based:

- **MicroHECL (Alibaba)**
    - Constructs a *service call graph* from runtime service calls and metrics.[^6][^5]
    - Analyzes *anomaly propagation chains* along service dependencies and ranks candidate root causes via correlation analysis, pruning irrelevant calls for efficiency.[^5][^6]
    - This is exactly “dependency-graph + correlation” RCA: edges form a service dependency graph (which can be cyclic); ranking is based on how anomalies propagate along these paths, not on an explicit SCM.
- **MicroRCA**
    - Builds an *attributed graph* of services and hosts, runs anomaly detection, keeps an anomalous subgraph, then runs **Personalized PageRank (PPR)** to rank root causes based on anomaly scores and edge weights.[^12][^7]
    - PPR / random walk RCA is defined on arbitrary directed graphs; cycles are natural and simply part of the Markov chain.[^7][^12]
- **PyRCA graph-based models**
    - PyRCA exposes multiple “root cause scoring” models including *Random Walk-based RCA* and other graph-analysis methods that use a topology/causal graph and anomaly scores to rank nodes.[^3][^4][^13]
    - These methods treat the graph primarily as a structure to propagate scores; they can work on any directed graph, including cyclic ones.[^4][^3]
- **Microservice APM tools (Datadog, Dynatrace, SkyWalking, Coroot)**
    - Datadog Watchdog RCA: builds a dependency map of applications and infrastructure and “maps your applications and infrastructure and understands how these different components typically interact”, then uses that to identify probable root causes when anomalies appear. The description is about anomaly grouping and traversing a *service map*, not about fitting an SCM.[^14][^15]
    - Dynatrace Davis AI: Davis correlates “interdependent Davis events across time, processes, hosts, services, applications” over the Smartscape topology to identify a primary root-cause event. Public docs emphasize deterministic, context-aware event correlation over the dependency graph (fault-tree style), not formal causal modeling.[^16]
    - Apache SkyWalking: maintains topology and associates metrics with traces; the trace-metric association feature lets you drill down from metric anomalies to relevant traces and spans to find the root cause along the service topology. This is still correlation and traversal on a topology graph.[^17][^18][^19]
    - Coroot: auto-collects metrics, logs, traces via eBPF, builds a service map, monitors SLOs with multi-window burn-rate alerts, and applies AI to explain what happened and why. Public info shows burn-rate SLO logic and correlation across telemetry, not an exposed SCM or causal DAG.[^20][^21][^22][^23]

All of these are best classified as **graph-based RCA (or even just graph‑assisted correlation)**: the graph is a service/topology map, and the math is traversal, random walks, or heuristic scoring on that map.

## Causal RCA in existing engines

Systems that explicitly use causal modeling:

- **DoWhy GCM**
    - DoWhy’s GCM module defines a *graphical causal model* as a **causal DAG** plus a causal mechanism (conditional distribution) for each node.[^8][^1][^2]
    - The RCA tasks are explicitly causal: “attribute anomalies” by asking counterfactual questions about nodes and quantifying contributions, and “distribution change attribution” across two datasets.[^10][^8]
    - This is a textbook SCM/GCM approach: graph must be a *causal* graph (DAG, or a class of causal graphs supported by the library), and edges have interventional semantics.
- **PyRCA causal components**
    - The PyRCA technical report and docs say the library includes “various causal discovery methods to support causal graph construction, and multiple types of root cause scoring methods inspired by Bayesian analysis, graph analysis and causal analysis”.[^13][^24][^3]
    - Causal discovery methods include PC, GES, LiNGAM, and Granger variants, which produce (or approximate) causal DAGs over metrics/time series.[^24][^3]
    - Once it has a causal graph, PyRCA can use *Bayesian inference-based RCA* or causal-analysis-based scoring, which are genuine causal-inference methods (probabilistic reasoning on a causal DAG).[^3][^4]
- **RCAEval baselines \& newer causal work**
    - The RCAEval benchmark paper lists 15 baseline methods including *causal discovery* and *causal inference* based RCA (e.g., CausalRCA, variants using PC/GES/LiNGAM, Bayesian networks) alongside graph-based and statistical methods.[^25][^26][^27]
    - The RUN approach (Neural Granger Causal Discovery + PageRank) first learns a *causal graph* from time series via neural Granger, then applies Personalized PageRank to rank root causes. The discovery stage is causal; the ranking stage is graph-based.[^11]

So **DoWhy GCM, the causal part of PyRCA, and several RCAEval baselines are squarely in the “causal RCA” family: they build/assume a causal model and use causal queries for RCA.**

## How cycles are handled

Your concern is accurate: real service topology is usually a **directed cyclic graph (DCG)**, with mutual dependencies between services. The key is that graph-based RCA and causal RCA handle this differently.

### Graph-based RCA and cycles

- Algorithms like **Personalized PageRank / Random Walk** (MicroRCA, PyRCA, SparseRCA, RUN) are defined on general directed graphs; strongly connected components and cycles are normal.[^28][^12][^7][^11]
- MicroHECL’s call graph and anomaly propagation chains are built on a dynamically constructed service call graph, which can contain cycles; correlation analysis and pruning are applied on that graph.[^6][^5]
- Topology traversal in Datadog, Dynatrace, SkyWalking, Coroot is also naturally tolerant of cycles: they restrict search by time windows, direction (upstream/downstream), and stopping rules, not by requiring acyclicity.[^21][^14][^16][^17]

So **graph-based RCA engines directly operate on the DCG** that comes from traces or runtime monitoring.

### Causal RCA and cycles

- DoWhy GCM explicitly defines GCMs and SCMs on **causal DAGs**: a “graphical causal model consists of a causal directed acyclic graph (DAG) of variables and a causal mechanism for each variable”.[^1][^2][^8]
- Many causal discovery algorithms PyRCA and RCAEval rely on (PC, GES, LiNGAM) are designed for DAGs; cyclic causal models need special treatment and are not the default.[^26][^25][^24][^3]
- In microservice RCA, two common ways to reconcile this with cyclic topology are:
    - **Time-unrolling:** Use *temporal* causal discovery (e.g., Granger or neural Granger) so the graph is over time-lagged variables (A at $t$ → B at $t+\Delta$), which is acyclic in the time dimension even if the underlying topology is cyclic.[^11]
    - **Abstracted DAG:** Learn a causal DAG over a subset/aggregation of metrics where the discovered directions approximate dominant causal flows, ignoring some symmetrical or feedback relationships.[^24][^3]

Hence, in practice:

- **Topology / DCG** lives in the observability layer.
- **Causal RCA** typically uses a **derived causal graph (often DAG)** built from data (temporal causal discovery) and/or domain knowledge, not the raw DCG itself.[^1][^3][^11]


## What this implies for your architecture

Your DCG-centric PoC requirement (“entities may produce mutual affections … modeled by Directed Cyclic Graph”) is aligned with what production graph-based engines do, but it sits one layer *below* formal causal RCA.[^29][^5][^6]

A precise architecture that matches real engines looks like:

1. **Topology / Dependency Graph (DCG)**
    - Constructed from traces / service calls (SkyWalking STAM, MicroHECL, APM service maps).[^18][^17][^5][^6]
    - May be cyclic; used directly by graph-based RCA and as context for causal discovery.
2. **Graph-based RCA path (DCG → ranking)**
    - Inputs: DCG + anomaly scores.
    - Methods:
        - PPR / random-walk ranking (MicroRCA, PyRCA RW, RUN’s final step).[^12][^4][^7][^3][^11]
        - Anomaly propagation chain analysis and correlation scoring (MicroHECL).[^5][^6]
        - Heuristic multi-signal traversal on service map (Datadog RCA, Davis, SkyWalking trace-metric association).[^14][^16][^17]
3. **Causal RCA path (DCG + metrics → causal graph/SCM → causal RCA)**
    - **Causal graph builder:**
        - Uses time-series/metrics and maybe DCG as prior to learn a *causal graph* with Granger, neural Granger, PC, GES, LiNGAM, or expert rules (PyRCA, RUN, several RCAEval baselines).[^4][^25][^26][^3][^11]
    - **Causal RCA engine:**
        - Fits a GCM/SCM (DoWhy GCM style) and runs root-cause tasks (“attribute anomalies”, “distribution change attribution”).[^9][^8][^10][^1]
        - Or uses Bayesian inference over the learned DAG (PyRCA BI, some RCAEval methods).[^25][^26][^3][^4]

This matches both the academic ecosystem (DoWhy GCM, PyRCA, RCAEval, RUN) and how commercial tools actually work once you separate **topology (DCG)** from **causal graph (often DAG / time‑unrolled)**.

## Updated classification table with external evidence

Here is an updated, externally grounded view of how the main engines/libraries fit into “graph-based vs causal” and how they use graphs:


| Engine / Library | Uses dependency graph? | RCA family (primary) | How the graph is used | Evidence |
| :-- | :-- | :-- | :-- | :-- |
| **MicroHECL** | Yes – dynamically constructed service call graph | **Graph-based RCA** | Builds a service call graph; analyzes anomaly propagation chains along service dependencies; ranks root causes by correlation on that graph (can be cyclic). | [^5][^6] |
| **MicroRCA** | Yes – attributed service \& host graph | **Graph-based RCA** | Constructs attributed graph, does anomaly detection, keeps anomalous subgraph, then runs Personalized PageRank to rank root causes. Cycles are fine. | [^7][^12] |
| **PyRCA (graph methods)** | Yes – topology/causal graph | **Graph-based RCA** | Random Walk-based RCA and related models propagate anomaly scores on a topology/causal graph to compute root-cause scores. | [^3][^4][^13] |
| **DoWhy GCM** | Yes – *causal* DAG (not raw DCG) | **Causal RCA** | Defines a graphical causal model (DAG + mechanisms), supports root-cause tasks via counterfactual and Shapley-style attribution on anomalies and distribution changes. | [^10][^1][^2][^8][^9] |
| **PyRCA (causal parts)** | Yes – learned causal graph (often DAG) | **Hybrid: causal discovery + causal / graph scoring** | Includes multiple causal discovery algorithms to build a causal graph, then uses Bayesian inference, causal-analysis, or graph-based scoring on that graph. | [^3][^4][^13][^24] |
| **RCAEval** | Often yes – many baselines are graph-based/causal-graph-based | **Hybrid benchmark** | Provides 15 baselines spanning causal discovery, causal inference, graph-based RCA, and statistical methods on microservice telemetry datasets. | [^25][^26][^27] |
| **RUN (Neural Granger)** | Yes – causal graph over metrics | **Hybrid: causal discovery → graph-based ranking** | Learns a causal graph from time series via neural Granger; then applies Personalized PageRank with a personalization vector to rank root causes. | [^11] |
| **BARO** | No explicit service dependency graph | **Statistical RCA (graph-free)** | Uses Multivariate Bayesian Online Change Point Detection and nonparametric hypothesis testing directly on multivariate time-series metrics to detect anomalies and root causes. | [^30][^31][^32][^33][^34] |
| **Datadog Watchdog RCA** | Yes – service map / application \& infra graph | **Graph-based RCA / heuristic correlation** | Maps applications and infrastructure, groups anomalies, and uses knowledge of interactions to identify likely root causes on the service map; public info does not describe a formal SCM. | [^14][^15][^35] |
| **Dynatrace Davis AI** | Yes – Smartscape topology | **Graph-based RCA / rule-based fault tree** | Correlates Davis events across entities using Smartscape dependencies to determine a primary root cause; described as context-aware event correlation, not explicit causal modeling. | [^16] |
| **Apache SkyWalking** | Yes – topology via STAM and tracing | **Graph-assisted troubleshooting** | Uses topology and metrics–trace association to drill from metric anomalies to relevant traces along service dependencies to identify probable root causes. | [^17][^18][^19] |
| **Coroot** | Yes – automatic service map via eBPF | **Graph-assisted RCA + SLO-based alerting** | Builds service map, tracks SLOs with burn-rate thresholds, and applies AI to explain incidents using collected metrics/logs/traces; public docs emphasize SLO and correlation rather than formal causal graphs. | [^20][^21][^22][^23] |

This table reflects both your internal documents and external literature. Where your earlier architecture said “graph-based RCA vs causal RCA”, you can now confidently interpret that as:

- **Graph-based RCA block**: engines like MicroRCA, MicroHECL, PyRCA-RW, Watchdog, Davis, SkyWalking, Coroot – all operating directly on the DCG.
- **Causal RCA block**: DoWhy GCM, PyRCA’s causal graph + Bayesian/causal scoring, several RCAEval baselines, RUN – operating on a **derived causal graph (often DAG / time-indexed)** built from data (possibly using DCG as prior).

For your PoC, keeping both paths (DCG graph-based and optional causal-graph-based) in the architecture is consistent with how real engines are built; the main update is to make that “two-layer” graph story explicit and to ground “causal RCA” in the SCM/GCM world (DoWhy, PyRCA, RCAEval, RUN) rather than just “any method that uses a graph”.

