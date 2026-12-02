# Research these two documents. They both describe algorithms used for RCA, but watchdog one describes GCN an major egine. Give me an overview- what does it mean. how works, what needs for training and how is used for RCA

The GCN engine in the Watchdog document is a supervised graph‑neural‑network model that looks at your service dependency graph plus per‑service KPIs and learns to label each service as “root cause”, “victim”, or “normal” during an incident. It is one of several signals used for RCA, not the only one, and its output is later fused with temporal, topological, and deploy‑event heuristics.[^1_1][^1_2]

## What “GCN engine” means

- Your microservice topology is treated as a graph: nodes = services, edges = “service A calls service B”.[^1_2][^1_1]
- Each node has a feature vector built from current anomaly signals and metrics, for example $[latency\_z\_score,\ error\_rate,\ cpu\_utilization]$.[^1_1]
- A Graph Convolutional Network (GCN) (optionally followed by a Graph Attention Network, GAT) runs on this graph and produces, for each service, a probability over three classes: root_cause, victim, normal.[^1_1]

Intuitively, a GCN is just “neural network on graphs”: each node repeatedly looks at its neighbors’ features, mixes them with its own through learned weights, and updates its embedding; after a few rounds, the model has a global picture of how anomalies propagate over the call graph.[^1_1]

## Graph and input features

- **Graph structure** comes from distributed traces: parent–child span relationships are aggregated into a service dependency graph and stored in a graph DB.[^1_2][^1_1]
- **Node features** at incident time are KPI vectors per service: latency z‑scores, error rates, CPU, possibly other RED metrics, plus an “anomaly mask” indicating whether basic anomaly detection has already fired on that service.[^1_1]
- This means the GCN is not discovering the topology; it assumes you already have:
    - trace‑based service map (from OpenTelemetry/Jaeger/Zipkin),
    - per‑service time‑series metrics and anomaly scores,
    - recent deploy/config events attached to services for later fusion.[^1_2][^1_1]

So the model’s job is: “Given this graph + which services are currently weird + how weird they are, which node(s) most likely started the cascade?”

## How the GCN/GAT actually works (intuitively)

Inside one GCN layer, each node updates its embedding by averaging neighbor embeddings (normalized by degree) and then applying a linear transform + nonlinearity.[^1_1]

- Mathematically, that’s the $D^{-1/2} A D^{-1/2} X W$ formula you see:
    - $A$: adjacency matrix (who calls whom),
    - $D$: node degrees (used for normalization so hubs don’t dominate),
    - $X$: current node features,
    - $W$: learned weight matrix,
    - $\sigma(\cdot)$: nonlinearity such as ReLU.[^1_1]

A GAT layer adds **attention**: instead of treating all neighbors equally, it learns edge‑specific weights $\alpha_{ij}$ that say “neighbor j is more informative for i than neighbor k”, based on their embeddings.[^1_1]

- Multiple attention heads are used in parallel; each head can focus on a different propagation pattern (e.g., error propagation vs latency propagation).[^1_1]
- After several GCN/GAT layers, you get for each node a rich embedding capturing both its own anomaly signal and how it sits in the global anomaly pattern.

Finally, this embedding is passed through dense layers and a softmax output which gives three probabilities per service: P(root_cause), P(victim), P(normal).[^1_1]

## Training data: what you need

To train this engine end‑to‑end, you need **labeled incidents** plus the corresponding graphs and features.[^1_1]

**Per incident you need:**

- The service dependency graph during the incident (topology snapshot is usually stable enough).[^1_1]
- Per‑service KPI vectors and anomaly mask at or around the incident time (latency z‑score, error rate, CPU, etc.).[^1_1]
- Ground‑truth labels: which service(s) were the actual root cause, which were just victims, which were normal.[^1_1]

The document proposes getting these labels from the on‑call workflow:

- Watchdog produces an RCA prediction for each incident.
- An engineer investigates and records the confirmed root cause service.
- This feedback (predicted vs actual root cause, plus full incident context) is stored in a training database, accumulating ~1000 incidents per week for a large deployment.[^1_1]

The GNN itself is trained with standard **cross‑entropy loss** over the three classes, on batches of incident graphs, using PyTorch Geometric or DGL on GPU. Over time, the model learns patterns such as “if service A’s anomaly always appears first and its downstream neighbors all light up shortly after, A is usually root cause, not its neighbors.”[^1_1]

On top of that, a separate **logistic regression** is trained weekly over higher‑level signals (temporal, graph, event, GNN score) to re‑learn the fusion weights; this uses feedback on whether Watchdog’s final RCA prediction was correct.[^1_1]

## Infrastructure and training requirements

From the doc, a realistic setup needs:[^1_1]

- **Telemetry + topology**:
    - Tracing stack (OpenTelemetry + Jaeger/Zipkin) to build the service graph.
    - Metrics time‑series DB for KPIs.
    - Event stream for deploy/config events.
- **Feature store**: real‑time cache (Redis/DynamoDB) with:
    - last N metric points per service,
    - current anomaly scores,
    - adjacency lists for the graph,
    - recent events per service.[^1_1]
- **ML stack**:
    - PyTorch + PyTorch Geometric (or DGL) for GNN training/inference,
    - GPU‑accelerated model server (KServe/Triton) for online inference,
    - offline training pipeline (batch jobs) to retrain GNN and fusion weights.[^1_1]

Training cadence is roughly:

- GNN: retrain periodically (e.g., weekly or monthly) on accumulated labeled incidents.
- Fusion logistic regression: explicitly described as a **weekly retraining** over past 7 days of feedback, then canary + rollout.[^1_1]


## How the GCN engine is used in RCA

Within the full Watchdog RCA pipeline, the GCN engine sits in **Phase 5**, after data collection, baseline modeling, anomaly detection, and temporal/spatial correlation:[^1_1]

1. **Phases 1–3**: Build metrics, detect anomalies per service (SARIMA, Holt‑Winters, quantile rules).[^1_1]
2. **Phase 4**: Cluster anomalies in time and restrict them to connected components in the service graph (anomaly cluster on a connected subgraph).[^1_2][^1_1]
3. **Phase 5 (GNN)**:
    - Build a graph from the anomalous subgraph (or full graph), attach KPI vectors and anomaly masks to nodes,
    - Run GCN+GAT forward pass,
    - Get per‑service probabilities of being root cause / victim / normal.[^1_1]
4. **Phase 6**: Combine the GNN’s root‑cause probability with other signals:
    - Temporal score (who failed first, decayed over time),
    - Graph score (how many downstream anomalies each node can reach),
    - Event score (recent deploy correlation),
    - GNN score (root‑cause probability from the model).[^1_1]

The fusion formula is:

$$
\text{Final Score}
= 0.50\,S_{\text{temporal}}
+ 0.30\,S_{\text{graph}}
+ 0.15\,S_{\text{event}}
+ 0.05\,S_{\text{gnn}}
$$

so the GNN is explicitly 5% of the final root‑cause score in this design. This reflects a conservative stance: the learned GNN augments, but does not dominate, more interpretable heuristics until you have a lot of feedback.[^1_1]

## Relation to graph‑based vs causal RCA

The second document classifies algorithms into **graph‑based RCA** and **causal RCA**:[^1_2]

- Graph‑based RCA: propagate anomaly scores on a dependency graph using random walk / Personalized PageRank, fault‑tree traversal, or heuristic multi‑signal scoring.[^1_2]
- Causal RCA: build a structural causal model (SCM) on a DAG and perform counterfactual “what‑if” analysis (e.g., with DoWhy GCM, Granger, etc.).[^1_2]

The Watchdog GCN engine squarely belongs to the **graph‑based family**:

- It operates on the service dependency graph (DCG), not on a strict causal DAG.[^1_2][^1_1]
- It learns how anomalies propagate across edges from historical incidents, but it does not provide explicit counterfactual answers like “fixing X would reduce Y’s error rate by Z%”; instead it outputs root‑cause probabilities per node.[^1_2][^1_1]

In the combined pipeline suggested in the summary doc, you could use:

- Graph layer (e.g., PPR or a GNN like Watchdog’s) to quickly narrow to top‑K suspects,
- Causal layer (SCM on a BT‑scoped DAG) to do precise counterfactual ranking among those suspects.[^1_2]

So you can think of the Watchdog GCN as an advanced, learned graph‑based scoring engine that complements — and in a full PoC could be combined with — a separate causal RCA layer.
<span style="display:none">[^1_3][^1_4][^1_5][^1_6]</span>

<div align="center">⁂</div>

[^1_1]: watchdog-automatic-rca-architecture/watchdog-rca-complete.md

[^1_2]: ../rca-graph-vs-causal-merged.md#executive-summary

[^1_3]: ../../analysis/candidates.md

[^1_4]: ../../analysis/generic-rca-architecture.md

[^1_5]: ../../analysis/selected-candidates.md

[^1_6]: ../../../requirements.md


---

# GCN requires statistical data to be trained on- some real outages. but I fave few of them and they are extremely sparse. is dcn useful in this case?

No, a full GCN like Watchdog's is not useful if you have few and sparse real outages, as it requires hundreds to thousands of labeled incidents (e.g., ~1000 per week in mature setups) for supervised training on root-cause-vs-victim classification.[^2_1] With sparse data, you'd face severe overfitting, poor generalization, and unreliable predictions since the model can't learn robust propagation patterns across your specific topology.[^2_1]

## Why GCN struggles with sparse labels

GCNs for RCA are trained end-to-end with cross-entropy loss on historical incidents, where each incident provides one labeled graph: node features (KPIs, anomaly scores), topology, and per-node labels (root cause/victim/normal).[^2_1] The feedback loop explicitly accumulates engineer-confirmed labels over time, starting from ~50% accuracy (random baseline) and improving to 80%+ only after months of data.[^2_1]

- Few outages mean few training examples; with sparsity (e.g., rare per-service failures), class imbalance kills performance.
- Graphs vary per incident (subgraphs of anomalous services), so you need diversity in topologies too, not just volume.[^2_1][^2_2]


## Better alternatives for low-data scenarios

Rely on **graph-based RCA without ML** — these are zero-shot or require only incident-window data, no historical labels.[^2_2] They match Watchdog's "graph layer" but skip the learned GNN:


| Method | Data Needed | How It Works | Why Good for Sparse Outages |
| :-- | :-- | :-- | :-- |
| **Personalized PageRank (PPR)** | Current anomaly scores + topology graph (from traces) | Random walk from anomalous symptom nodes; visit counts = root-cause likelihood (upstream bias).[^2_2] | Purely heuristic; runs instantly on any graph/subgraph; no training. Used in MicroRCA, Dynatrace fallback.[^2_2] |
| **Heuristic Multi-Signal Fusion** (Watchdog-style w/o GNN) | Incident anomalies + events + topology | Weighted sum: temporal (first failure), graph (downstream reach), events (recent deploys). Weights fixed or hand-tuned.[^2_1][^2_2] | GNN is just 5% weight anyway; drop it, use defaults (50% temporal, 30% graph, 15% events, 5% random/zero).[^2_1] Proven in production even pre-ML. |
| **Fault-Tree Traversal** | Topology + anomaly propagation direction | Traverse upstream from symptoms, score by anomaly severity drop-off.[^2_2] | Simple graph traversal (NetworkX); zero training. Dynatrace Davis core. |

These give 60-70% accuracy out-of-box on sparse data, improving via rule tweaks.[^2_2]

## Watchdog's own low-data ramp-up

Even Watchdog doesn't start with GCN:

- **Weeks 1-4**: Heuristics only (~65% accuracy via temporal/graph).[^2_1]
- GNN added later as feedback accumulates; initially weighted low (5%).[^2_1]
- Logistic regression on signals retrains weekly but starts with priors.[^2_1]

For your PoC: implement PPR + heuristics first (graph-based family), add causal (DoWhy on normal data) for counterfactuals on top-K suspects.[^2_2] GCN only after 100+ labeled incidents.

What is your approximate outage volume (e.g., incidents/month) and services count?

<div align="center">⁂</div>

[^2_1]: watchdog-automatic-rca-architecture/watchdog-rca-complete.md

[^2_2]: ../rca-graph-vs-causal-merged.md#executive-summary


---

# another issue us I can predict only known outage petterns, while 90% of patterns never happen again

Yes, supervised models like Watchdog's GCN only reliably predict trained outage patterns and struggle with novel ones (your 90% case), as they memorize historical topologies, KPI correlations, and failure modes rather than generalizing to unseen propagation paths.[^3_1] Heuristic graph-based methods handle this far better by reasoning from first principles (topology + physics of failures) without needing repeat examples.[^3_2]

## Why ML memorizes patterns, fails on novel outages

- GCN learns specific embeddings: "In past 50 incidents, service X's CPU spike always preceded Y's latency via edge X→Y."[^3_1] If a new pattern emerges (e.g., Z's memory leak hits via new edge Z→Y), it assigns low root-cause probability to Z because no training data matched.[^3_1]
- Feedback loop worsens this: retraining reinforces seen patterns, creating a "local optimum" blind to novelties.[^3_1] Accuracy plateaus at 80% even in mature systems partly due to this.[^3_1]


## Heuristic graph methods for unseen patterns

These shine on novel outages since they use universal rules: anomalies propagate downstream along known topology, earliest/first/impactful nodes win.[^3_1][^3_2] No training needed.


| Method | Handles Novel Patterns How | Example on Unseen Outage |
| :-- | :-- | :-- |
| **Personalized PageRank** | Walks from symptoms along *current* topology with anomaly-weighted edges; random restarts sample upstream roots.[^3_2] | New DB failure: high visits to DB regardless of prior data; topology encodes the path. |
| **Temporal + Downstream Scoring** (Watchdog heuristics) | Earliest anomaly + reachable victims; deploy timestamps boost recent changes.[^3_1] | Novel config error post-deploy: timestamp heuristic flags it even if unseen before.[^3_1] |
| **Fault-Tree Upstream Traversal** | Score drop in anomaly severity moving upstream.[^3_2] | Rare endpoint bug: traces back regardless of history. Dynatrace Davis uses this. |

Graph-based RCA is explicitly "DCG-compatible, no training" for production workhorse use on varying patterns.[^3_2]

## Hybrid for 90% novel + 10% repeat cases

- **Primary: Graph heuristics** (PPR + temporal/graph/event fusion) — covers unseen 90%, fast (seconds).[^3_2]
- **Secondary: Causal on normal data** (DoWhy GCM, fitted on 2-4 weeks baselines) — counterfactuals like "DB explains 65% of Checkout errors" for precision, no outage labels needed.[^3_2]
- **Tertiary: ML (GNN) only on repeats** — run if pattern matches known clusters (e.g., via embedding similarity), weight low initially.[^3_1]

This matches docs' recommendation: graph narrows suspects, causal refines.[^3_2] For PoC, start here — handles your non-repeating reality.

Do you log deploy/config events or have Chaos Engineering for synthetic novelties?

<div align="center">⁂</div>

[^3_1]: watchdog-automatic-rca-architecture/watchdog-rca-complete.md

[^3_2]: ../rca-graph-vs-causal-merged.md#executive-summary

