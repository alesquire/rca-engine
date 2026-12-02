<!-- TOC -->
    * [Step description](#step-description)
    * [Fault Scenarios for Algorithm Evaluation](#fault-scenarios-for-algorithm-evaluation)
    * [Step deliverables](#step-deliverables)
    * [Step outcomes](#step-outcomes)
      * [Summary overview.](#summary-overview-)
<!-- TOC -->

### Step description
Collect a list of algorithms used in chosen candidates. For the algorithms:
- make the explanation - what is the role and the purpose of the algorithm. Explanation should contain a scenario-which data algorithm accepts, which calculations are made, what is the result. Explanation should be simple and example-based
- how it works (technical and mathematical explanation)
- in which framework (from our candidates) its used. Proof link is required here
- does it require LLM/ML
- technical and computational algorithm complexity

### Fault Scenarios for Algorithm Evaluation
Algorithms must handle detection in these real-world symptoms and injected faults. Real-world examples show expected detection signals:
1. **Database down** — Product DB unreachable; detected via error cascade (Product → API Gateway → Frontend). Injection: Product DB becomes unreachable.
2. **Latency spike** — Payment Provider 10× slower; detected via P95 increase propagating upstream. Injection: Payment Provider response 10× normal.
3. **Resource exhaustion** — Cache memory full; detected via error rate spikes and intermittent failures. Injection: Redis memory full, evictions trigger.
4. **Deployment regression** — Bug in new service version; detected via localized error rate jump, no downstream impact. Injection: Order Service bug after deployment.
5. **Cascading failure** — DB connection pool saturated; detected via timeout cascade and network errors. Injection: Order DB connection pool saturated.

Real-world scenarios also include: User login failures (Identity Mgmt DB), checkout errors from load balancer misconfig, tax service bugs in logs, catalog slowness from concurrent migration, and Kafka consumption failures from network issues.

Each algorithm must rank the root cause in top-2 for at least 4 out of 5 scenarios.

### Step deliverables
Algorithms high level research and evaluation summary should be stored in `algorithms_summary.md` file. Every detailed algorithm description should be stored in a dedicated file within `algorithms` folder. We should build an algorithm evaluation table to choose ones that are useful.

### Step outcomes
Results are provided in files:
* [Algorithm survey](../docs/analysis/algorithms-survey-details.md)

#### Summary overview. 
Found 23 candidate algorithms that were grouped onto categories:
* Graph-based RCA Algorithms
* Causal Discovery Algorithms
* Causal Inference Algorithms
* Statistical RCA Algorithms
* Anomaly Detection Algorithms
* Machine Learning / Deep Learning