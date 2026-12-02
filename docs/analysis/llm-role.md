# Role of LLM in Root Cause Analysis

## 1. Industry Pattern: Two-Layer Architecture

All major RCA vendors follow the same architectural pattern — **deterministic algorithms first, LLM second**.

| Layer | What it does | Latency | Deterministic? |
|-------|-------------|---------|----------------|
| **Layer 1: Algorithmic RCA** | Graph traversal, causal inference, statistical correlation on structured metrics/topology | Seconds | Yes |
| **Layer 2: LLM Post-processing** | Summarization, remediation suggestions, cross-domain reasoning on unstructured data (logs, events) | Seconds–minutes | No |

The LLM never replaces the algorithmic core — it consumes its output as context. This is not an arbitrary design choice; it addresses a fundamental constraint: LLMs cannot reliably perform numerical anomaly detection or graph propagation scoring, while algorithms cannot interpret unstructured logs or generate human-readable explanations.

### 1.1 Coroot

**Algorithmic layer**: eBPF-based telemetry collection → dependency graph traversal from affected service → ML-based anomaly correlation against collected metrics. Explicitly stated: *"This step uses various machine learning techniques, but it doesn't involve LLMs"* ([source](https://coroot.com/blog/we-built-ai-powered-root-cause-analysis-that-actually-works/)).

**LLM layer**: Receives enriched context (identified anomalies, dependency relationships, supporting telemetry) from Layer 1. Summarizes findings and suggests remediation. Supports Claude 3.7 Sonnet (recommended), GPT-4o, any OpenAI-compatible API. Enterprise tier only ([source](https://coroot.com/ai)).

**Boundary**: Coroot's blog states they *"don't need anomaly detection"* in the classical sense — they explain SLO violations through structured cause-effect traversal. LLM adds explanation, not detection ([source](https://coroot.com/blog/engineering/ai-powered-root-cause-analysis-based-on-precise-telemetry-data/)).

### 1.2 Dynatrace (Davis AI)

Dynatrace uses the term **"hypermodal AI"** for their three-layer approach ([source](https://www.dynatrace.com/news/press-release/dynatrace-expanding-davis-hypermodal-ai/)):

| Sub-layer | Function |
|-----------|----------|
| **Predictive AI** | Forecasting using historical patterns (seasonality, trends). Anticipates issues before they manifest. |
| **Causal AI** | Deterministic RCA via Smartscape topology. Groups anomalies, pinpoints root causes, assesses business impact. Produces **fact-based, reproducible** answers. |
| **Generative AI** (Davis CoPilot) | Natural language interface. Receives context from predictive + causal layers to generate recommendations, create dashboards, suggest automation workflows. |

Key quote: *"Predictive AI and causal AI provide deterministic answers and reliable automation, while the precise context additionally enriches generative AI"* ([source](https://www.dynatrace.com/news/blog/hypermodal-ai-dynatrace-expands-davis-ai-with-davis-copilot/)).

**Boundary**: Causal AI performs all root cause identification. Generative AI never overrides causal conclusions — it translates them into actionable recommendations and natural language.

### 1.3 Datadog (Watchdog + Bits AI)

**Algorithmic layer (Watchdog)**: Anomaly detection (SARIMA, seasonal decomposition), service map traversal, causal chain identification. Maps topology and identifies *"the first sign of failure in a causal chain initiated by the root cause"* ([source](https://www.datadoghq.com/blog/datadog-watchdog-automated-root-cause-analysis/)).

**LLM layer (Bits AI SRE)**: Goes further than Coroot/Dynatrace — acts as an autonomous **reasoning agent** that dynamically generates hypotheses, queries telemetry, reads runbooks, and validates findings as "validated, invalidated, or inconclusive". Described as *"a deep research agent, independently performing complex, multi-step root cause analyses"* ([source](https://www.datadoghq.com/blog/bits-ai-sre/)).

**Boundary**: Watchdog handles detection and structured correlation. Bits AI handles investigation requiring multi-step reasoning, cross-source data synthesis, and unstructured data interpretation (logs, runbook matching, change analysis).

## 2. Academic Perspective: Where LLM is Essential

### 2.1 RCACopilot (Microsoft, EuroSys 2024)

Pipeline: Incident → Handler matching → Diagnostic data collection → LLM summarization → Root cause prediction via chain-of-thought + nearest neighbor search. Achieves **76.6% accuracy** on production incidents. Key insight: diagnostic data often exceeds 2000 tokens with low readability — LLM is needed to compress and interpret it before prediction ([source](https://yinfangchen.github.io/assets/pdf/rcacopilot_paper.pdf)).

### 2.2 FSE 2024 Study: LLM Agents for RCA

Key findings from empirical study of LLM-based RCA agents ([source](https://arxiv.org/html/2403.04123v1)):

| Aspect | Finding |
|--------|---------|
| **Hallucination rate** | 26-40% in retrieval-based approaches; 4-6% in agent approaches |
| **Accuracy** | ~35% for LLM agents vs ~39% for traditional retrieval baselines |
| **Strength** | Multi-step reasoning, tool orchestration, error self-correction |
| **Weakness** | Zero-shot brittleness, struggles with domain-specific query languages |

**Critical conclusion**: *"Successful RCA requires (1) symptoms in incident reports, (2) additional diagnostic information, (3) domain expertise."* LLMs unlock autonomous diagnostic data collection (requirement 2), which traditional ML cannot do.

## 3. Applicability Boundary: Algorithm vs LLM

### 3.1 General Boundary Definition

| Task category | Algorithm alone | LLM required | Why |
|---------------|:-:|:-:|-----|
| **Anomaly detection** on metrics (threshold, Z-score, change-point) | + | | Numerical computation, well-defined math |
| **Graph propagation** scoring (PageRank, random walk) | + | | Deterministic graph algorithm |
| **Causal inference** (Granger, Shapley attribution, counterfactual) | + | | Statistical/mathematical framework |
| **Temporal correlation** (cause before effect) | + | | Timestamp comparison, sliding window |
| **Deploy event correlation** (timestamp heuristic) | + | | Rule: anomaly starts 5-30 min after deploy → score 0.9 |
| **Metric-to-metric correlation** across topology edges | + | | Pearson/Spearman on structured time-series |
| **Log pattern extraction** (repeated patterns → metrics) | + | | Regex/drain-based log parsing |
| **Unstructured log interpretation** (stacktraces, error messages) | | + | Requires semantic understanding of code/language |
| **Cross-domain reasoning** (connecting DB CPU spike + unusual SQL + migration event) | | + | Requires synthesis across heterogeneous signals |
| **Remediation suggestion** ("restart pod X", "rollback deploy Y") | | + | Requires domain knowledge + context |
| **Natural language explanation** of causal chain | | + | Translation from graph/scores to human language |
| **Runbook matching** (connecting incident to operational procedure) | | + | Semantic matching of unstructured documents |
| **Hypothesis generation** beyond known topology | | + | Creative reasoning about unknown failure modes |

### 3.2 Where the Boundary Lies

The boundary is defined by **data structure**:

- **Structured data** (metrics, topology edges, timestamps, deploy events) → algorithms are sufficient and more reliable
- **Unstructured data** (log text, error messages, stacktraces, runbooks, change descriptions) → LLM is required for interpretation
- **Cross-domain synthesis** (connecting findings from metrics + logs + events into coherent narrative) → LLM adds significant value

## 4. Mapping to Project Requirements

### 4.1 Five PoC Fault Scenarios

| # | Scenario | Algorithm alone? | LLM adds value? | Reasoning |
|---|----------|:---:|:---:|-----------|
| 1 | **Database down** (Product DB unreachable → cascade) | **Yes** | Low | Clear signal: error rate spike on Product Service + DB health metric = 0 + dependency edge exists. Graph traversal ranks DB as root cause. |
| 2 | **Latency spike** (Payment Provider 10x slow → cascade) | **Yes** | Low | Temporal correlation + graph propagation. Latency anomaly on Payment Provider precedes downstream latency. PPR/Shapley attribute correctly. |
| 3 | **Resource exhaustion** (Redis memory full, evictions) | **Yes** | Low | Resource metric anomaly (memory %, eviction rate) + dependency graph edge from Cart Service → Redis. Standard metric correlation. |
| 4 | **Deployment regression** (Order Service new version → error rate) | **Mostly** | Medium | Deploy event timestamp + error rate spike correlation is algorithmic (timestamp heuristic). But explaining *why* the new version fails (log analysis) needs LLM. |
| 5 | **Cascading failure** (Order DB connection pool → multi-service) | **Yes** | Medium | Graph propagation detects cascade path algorithmically. LLM helps produce human-readable explanation of the multi-hop causal chain. |

**Conclusion for PoC**: All 5 scenarios are solvable by algorithms alone at the detection/ranking level. The PoC success criteria (rank root cause in top-2) does not require LLM.

### 4.2 Broader Requirements Scenarios (from requirements.md §3)

| Scenario | Algorithm covers | LLM essential for |
|----------|-----------------|-------------------|
| **User can't login** (DB down → Identity Management errors) | Error rate anomaly + graph traversal to DB | — |
| **Checkout 50% errors** (load balancer misconfiguration after deploy) | Deploy event correlation + traffic anomaly on balancer downstream | Understanding *what specifically* is misconfigured (log/config analysis) |
| **Mobile app can't load taxes** (NullPointerException in Tax Calculator) | Error rate anomaly + graph traversal to Tax Calculator | **Interpreting stacktrace/exception from logs** — this is unstructured text requiring semantic understanding |
| **Product catalog slow** (DB migration consuming CPU) | Resource anomaly (CPU) + temporal correlation with migration start | Connecting "unusual SQL query flow" from Migration service — requires log interpretation to identify migration as cause |
| **Order checkout not performed** (Kafka consumer network issue) | Consumption lag anomaly + consumer error rate | Interpreting host-level "destination unreachable" error from logs, connecting it to Kafka consumer failure |

### 4.3 Summary

```
                    PoC Scope (requirements.md)
                    ========================

   Algorithms alone          Algorithms + LLM benefit
   ─────────────────         ────────────────────────
   ✓ Anomaly detection       ○ Log-based root cause explanation
   ✓ Topology traversal      ○ Stacktrace interpretation
   ✓ Causal ranking          ○ Remediation suggestions
   ✓ Deploy correlation      ○ Cross-signal narrative
   ✓ Cascade detection       ○ Runbook matching
   ✓ Metric correlation

   All 5 PoC scenarios       3 of 5 broader scenarios
   are fully covered         benefit from LLM for
   by algorithms alone       unstructured data analysis
```

The PoC requirement (line 120 of requirements.md) correctly excludes LLM: *"LLM-based investigation or natural language RCA reports — Out of scope"*. This is appropriate because all 5 fault scenarios produce clear structured metric signals detectable by graph + causal + statistical algorithms.

LLM becomes essential when the system must handle **production incidents with unstructured evidence** (log messages, stacktraces, configuration changes) — which is the production phase beyond PoC.

## 5. Sources

- [Coroot: AI-powered RCA that actually works](https://coroot.com/blog/we-built-ai-powered-root-cause-analysis-that-actually-works/)
- [Coroot: AI RCA based on precise telemetry data](https://coroot.com/blog/engineering/ai-powered-root-cause-analysis-based-on-precise-telemetry-data/)
- [Coroot AI Benchmark](https://coroot.com/ai-benchmark)
- [Dynatrace: Hypermodal AI press release](https://www.dynatrace.com/news/press-release/dynatrace-expanding-davis-hypermodal-ai/)
- [Dynatrace: Davis CoPilot announcement](https://www.dynatrace.com/news/blog/hypermodal-ai-dynatrace-expands-davis-ai-with-davis-copilot/)
- [Datadog: Watchdog automated RCA](https://www.datadoghq.com/blog/datadog-watchdog-automated-root-cause-analysis/)
- [Datadog: Bits AI SRE](https://www.datadoghq.com/blog/bits-ai-sre/)
- [RCACopilot paper (Microsoft, EuroSys 2024)](https://yinfangchen.github.io/assets/pdf/rcacopilot_paper.pdf)
- [FSE 2024: Exploring LLM-based Agents for RCA](https://arxiv.org/html/2403.04123v1)
