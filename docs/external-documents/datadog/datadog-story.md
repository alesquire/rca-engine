<img src="https://r2cdn.perplexity.ai/pplx-full-logo-primary-dark%402x.png" style="height:64px;margin-right:32px"/>

# let's focus on concept you mentioned as "story" when WatchDog groups events and anomalies together on temporal principle.

> Event Grouping: Related anomalies (in same service or correlated hosts) are grouped into "stories"
Impact Analysis: For each story, Watchdog examines:
Service Map (derived from traces) to identify upstream dependencies
Deployment events (who deployed what, when)
Infrastructure changes (host failures, disk full, resource exhaustion)

Give an explanation of this algrithm. Find attached files that describe graph and causal algirithms. define- how these algorithms should be modified to introduce Story. I souupse- there should be event and anomaly corelation etc.
You should prepare a new summary Markdown document that will merge graph, causal and story approach. and the second document should contain case study that will exmpain these algorithms working togeter. Try to keep source document style and content. I expect documents to be enriched.

I’ve created the two enriched documents you asked for and wired “Story” into the existing graph + causal design.

## New documents

1. **Summary:**
`graph-causal-story-summary.md` – merges graph, causal, and story concepts into one unified design doc, same style and structure as `graph-and-causal-summary.md`.[^1]
2. **Case study:**
`graph-causal-story-case-study.md` – extends the FE/CH/PAY/INV/DB incident example to show Story → Graph → Causal working together, same narrative style as `graph-and-causal-case-study.md`.[^2]

You can open and edit both directly in your repo.

***

## Algorithm for “Story” (how Watchdog-like grouping works)

Based on Datadog’s description: Watchdog detects anomalies, then creates a **feed of stories**, each story grouping related anomalies and later enriched with RCA (root cause + critical failure). The summary doc formalizes this as a third layer on top of graph and causal RCA.[^3][^4][^5]

### 1. Data model of a Story

In the new summary doc, a Story is defined as:

> **Story S = (T, Seeds, Anoms, Events, Subgraph)**
> - **T** – incident time window `[t_start, t_end]`
> - **Seeds** – triggering anomalies (e.g., SLO/FE anomaly)
> - **Anoms** – all anomalies clustered into the story
> - **Events** – relevant change events (deploys, infra changes) in/around T
> - **Subgraph** – induced topology subgraph over entities in Anoms/Events

Intuitively: “one coherent incident” with its own time window, symptoms, affected entities, and context.

### 2. Event/anomaly correlation and clustering

The Story algorithm works over **anomaly events** (metric/log/trace anomalies) plus **change events**:

- Anomaly A has: `time`, `entity_id`, `metric`, `score`, `tags`.
- Change event E has: `time`, `entity_id`/scope, `type` (deploy, infra change, etc.).

We define a similarity function between anomalies:

- **Temporal proximity:** high if timestamps are close.
- **Topological proximity:** high if entities are close in the service/infra graph (shortest-path distance small).
- **Tag similarity:** high if env/region/cluster/BT match.
- **Metric-type compatibility:** higher if metrics make sense together (latency↔latency, latency→errors along a call path).

Formally:

- Build an **anomaly graph**: nodes = anomalies, edges where `sim(Ai, Aj) ≥ θ`.
- **Stories = connected components** in this anomaly graph.
- Online: when a new anomaly arrives, attach to an existing story if `sim ≥ θ` to any of its anomalies; otherwise start a new story. If it matches multiple, merge those stories.

Change events are then attached to a Story if:

- Their time is within `[t_start − Δ_pre, t_end + Δ_post]`, and
- Their entity or tag-scope intersects any anomalous entity in that Story.

This matches Datadog’s behaviour of “grouping related anomalies into a single story” and associating deploys/infra issues with that story.[^6][^5][^3]

***

## How graph RCA is modified to use Stories

The existing graph RCA stays the same mathematically, but is now **scoped per Story** instead of global.[^1][^2]

1. **Story-scoped graph `G_S`:**
    - Nodes = all entities that appear in the Story’s anomalies and events plus their immediate neighbors in the global service/infra graph.
    - Edges = all dependency edges among those nodes (from global topology).
2. **Edge weights with story context:**
For each edge A → B in `G_S`:
    - Compute anomaly scores in the Story’s time window T.
    - Compute `move_together(A,B)` (correlation) in T only.
    - Set `edge_weight(A→B) = anomaly_score(B) × move_together(A,B)` (same as in your original case study, but now per Story).[^2]

For event edges (Deploy → DB etc.), weights are set heuristically from timestamp alignment, as already described in your summary (high if DB anomaly starts shortly after deploy).[^1][^2]
3. **Random walk starting from Story seeds:**
    - Start Personalized PageRank / random walk from **Story seeds** (e.g. FE error, SLO breach), with teleport back to those nodes.
    - Run on `G_S` only.
4. **Graph output per Story:**
For each Story, graph RCA produces:
    - Ranked suspects (services/hosts/events) within that incident.
    - Optional main propagation path(s).

This is exactly how the new case-study doc is structured: the FE/CH/PAY/INV/DB scenario is first turned into a Story S₁, then graph RCA runs inside S₁ and highlights PAY \& DB as main suspects.

***

## How causal RCA is modified to use Stories

Similarly, causal RCA is now **invoked per Story** on top of graph results.[^2][^1]

1. **Build a story-specific causal DAG `D_S`:**
    - Start from `G_S` and break cycles using temporal order and domain rules (DB → PAY → CH → FE, deploy → DB, etc.).
    - Map nodes to **metrics** (DB_latency, PAY_latency, CH_latency, FE_error) and **events** (Deploy_DB) like in your existing example.[^2]
    - Result is a DAG just for this Story.
2. **Reuse trained SCM:**
    - Fit causal equations once from historical “normal” data, as already defined (`PAY_lat = f(DB_lat)`, `CH_lat = f(PAY_lat, INV_lat)`, etc.).
    - For any Story that touches those metrics, you can plug in that SCM without retraining.[^2]
3. **Per-story counterfactuals and Shapley:**
    - Symptom = Story seed metric (e.g., FE error rate) in window T.
    - Suspects = top-K suspects from graph layer (PAY, DB, INV, plus deploy events).
    - For each suspect X: run “what if X were normal during this Story?”; measure how much the Story’s symptom improves.
    - Optionally compute Shapley values across suspects to split impact fairly, exactly as you already did for DB/PAY/INV, but now explicitly tagged as **“within Story S₁”**.[^2]
4. **Attach causal verdict back to Story:**
    - Root cause event (Deploy_DB), proximate root-cause service (DB), main propagators (PAY), minor contributors (INV).
    - Impact numbers (“fixing DB reduces FE error from 8% to 1.1% within this story”).

This matches Datadog’s description of a story enriched with a **probable root cause** and the **critical failure** (first visible symptom).[^3]

***

## How close this is to Watchdog “stories”

From Datadog docs and blogs:[^4][^5][^7][^3]

- Watchdog:
    - Detects anomalies across metrics/logs/traces.
    - **Groups related anomalies into a single story** when they affect multiple services or processes.
    - Each story has:
        - Timeframe of interest.
        - Summary + graph.
        - Dependency map for the services.
        - Impacted services/views/users.
        - After RCA: a **root cause** and a **critical failure**.

The two new docs mirror this:

- **Summary doc** formalizes Story as:
    - A clustering layer on top of anomaly + event streams.
    - The entry point for graph and causal RCA.
- **Case-study doc** applies it concretely to your FE/CH/PAY/INV/DB scenario and shows:
    - Story construction from raw anomalies + deploy.
    - Story-scoped graph RCA.
    - Story-scoped causal RCA with counterfactuals \& Shapley.

If you’d like, next step I can:

- Add a **short math-light appendix** that restates the similarity function and clustering algorithm in more algorithmic pseudo-code, or
- Help you adapt these docs into design tickets for the PoC implementation (components: Story Builder, Story-scoped Graph Engine, Story-scoped Causal Engine).
<span style="display:none">[^10][^11][^12][^13][^14][^15][^16][^17][^8][^9]</span>

<div align="center">⁂</div>

[^1]: ../rca-graph-vs-causal-merged.md#executive-summary

[^2]: ../rca-graph-vs-causal-merged.md#worked-example-with-numbers

[^3]: https://www.datadoghq.com/blog/datadog-watchdog-automated-root-cause-analysis/

[^4]: https://www.datadoghq.com/blog/watchdog/

[^5]: https://www.datadoghq.com/blog/watchdog-enhanced-visibility/

[^6]: https://www.anodot.com/learning-center/top-8-ai-powered-anomaly-detection-tools-for-time-series-data/

[^7]: https://www.datadoghq.com/blog/watchdog-live-processes/

[^8]: https://www.eyer.ai/blog/exploring-the-differences-datadog-watchdog-and-eyerai-in-the-monitoring-landscape/

[^9]: https://docs.datadoghq.com/integrations/windows-service/

[^10]: https://docs.cloudz.co.kr/en/support/solutions/articles/42000111656--datadog-utilizing-datadog-for-aiops-1-key-features-of-watchdog

[^11]: https://sciencelogic.com/blog/zebrium-rcaas-a-natural-evolution-from-datadog-watchdog-insights-log-anomaly-detection-2

[^12]: https://www.linkedin.com/posts/suresh-rajashekaraiah_automated-root-cause-analysis-with-datadog-activity-7359962900603555840-YUX8

[^13]: https://docs.datadoghq.com/watchdog/

[^14]: https://docs.datadoghq.com/dashboards/guide/custom_time_frames/

[^15]: https://docs.datadoghq.com/dashboards/graph_insights/watchdog_explains/

[^16]: https://openobserve.ai/blog/datadog-vs-openobserve-part-5-alerts/

[^17]: https://docs.datadoghq.com/watchdog/insights/

