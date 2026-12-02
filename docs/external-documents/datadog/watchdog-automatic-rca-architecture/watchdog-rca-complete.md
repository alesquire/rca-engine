# Datadog Watchdog Root Cause Analysis (RCA)

## Complete Technical Architecture, Algorithms & Mathematics Guide

---

## Executive Summary

This document provides **comprehensive technical specifications** for Watchdog Root Cause Analysis across 7 phases:

- **Embedded architecture diagrams** for each phase showing system design
- **Mathematical formulations** with complete derivations
- **Algorithm definitions** with complexity analysis
- **Open-source references** and implementation alternatives
- **Production design patterns** and engineering trade-offs
- **Real-world deployment considerations** with latency budgets

**Target Audience**: ML engineers, systems architects, distributed systems researchers

**Technology Stack**:
- SARIMA (statsmodels, Facebook Prophet)
- Graph Neural Networks (PyTorch Geometric, DGL)
- Distributed tracing (Jaeger, Zipkin, OpenTelemetry)
- Time series analysis (pandas, numpy, scikit-learn)
- Stream processing (Apache Kafka, Flink)

---

## Part 1: Phase 1 - Data Collection Architecture

### 1.1 System Architecture Overview

![Phase 1: Complete Data Collection Pipeline Architecture](https://user-gen-media-assets.s3.amazonaws.com/gemini_images/b2086d5f-7352-4986-af96-dd1383a37f89.png)

**Architecture Explanation:**

The data collection pipeline establishes the foundation for all downstream anomaly detection by capturing comprehensive telemetry from distributed systems:

**Application Layer (Top)**:
- **APM Agents (dd-trace)**: Capture distributed traces with span timing, service calls, and request context
- **RUM Agents (dd-rum)**: Collect frontend performance metrics and user interaction events
- **Logs Agents (dd-logs)**: Stream structured and unstructured logs from applications
- **Local UDP Buffer**: Batches telemetry into 10-second windows for efficient network transmission (reduces overhead by 100-1000x)

**Network Boundary & Ingestion API (Center)**:
- **Datadog Intake API** (multi-region): Validates incoming data against OpenTelemetry specification
- **Schema Translation**: Converts application-specific formats to normalized internal representation
- **Enrichment Pipeline**: Adds context (customer ID, region, environment, version)
- **Routing Layer**: Directs data to appropriate processing streams

**Kafka Streaming Layer (Middle)**:
- **Four independent topics** for type-specific processing:
  - **Traces Kafka**: Raw span data (10GB/day) for distributed request tracing
  - **Metrics Kafka**: Time-series points (16GB/day raw, 500MB/day compressed)
  - **Logs Kafka**: Searchable log events (100GB/day, variable)
  - **Events Kafka**: Deployment, config changes, scaling events

**Storage Layer (Bottom)**:
- **Apache Cassandra**: Raw traces with 15-day TTL, partitioned by trace_id for locality
- **Columnar Store (Spark)**: Metrics with dictionary encoding compression
- **Search Engine**: Full-text indexable logs
- **Graph DB**: Service topology and dependency relationships

### 1.2 Result of Phase 1

**Deliverables:**
1. **Normalized telemetry stream** in Kafka (OpenTelemetry compliant)
2. **Indexed trace storage** enabling span lookup and correlation
3. **Time-series metric repository** with cardinality management
4. **Service dependency graph** extracted from trace parent-child relationships
5. **Real-time data availability** (< 10 second latency from generation to storage)

### 1.3 APM Data Extraction Algorithm

**Extract key performance metrics from trace spans:**

```python
def extract_apm_metrics(spans: List[Span]) -> Dict[str, float]:
    """
    Extract metrics from distributed traces using percentile statistics
    
    Mathematical Basis:
    - Throughput: Poisson counting process (λ = events/time_window)
    - Latency: Empirical CDF percentiles (nonparametric)
    - Error Rate: Binomial proportion (success count / total)
    """
    
    # 1. Throughput (requests per second)
    throughput = len(spans) / 60  # RPS over 60-second window
    
    # 2. Latency percentiles (empirical quantiles)
    latencies_ms = [
        (span.end_time_ns - span.start_time_ns) / 1_000_000 
        for span in spans
    ]
    latencies_sorted = sorted(latencies_ms)
    
    p50 = np.percentile(latencies_sorted, 50)   # Median
    p95 = np.percentile(latencies_sorted, 95)   # 95th percentile
    p99 = np.percentile(latencies_sorted, 99)   # 99th percentile
    
    # 3. Error rate (binomial proportion)
    error_count = len([s for s in spans if s.status_code >= 500])
    error_rate = error_count / len(spans)
    
    # 4. Service dependency edges (for topology graph)
    dependencies = set()
    for span in spans:
        if span.parent_span_id and span.parent_span_id in span_map:
            parent = span_map[span.parent_span_id]
            dependencies.add((parent.service_name, span.service_name))
    
    return {
        "throughput_rps": throughput,
        "latency_p50_ms": p50,
        "latency_p95_ms": p95,
        "latency_p99_ms": p99,
        "error_rate": error_rate,
        "service_dependencies": dependencies
    }
```

**Time Complexity**: O(n log n) for percentile computation via sorting
**Space Complexity**: O(n) for span buffering

### 1.4 Open-Source Alternatives

| Component | Library | Purpose | Reference |
|-----------|---------|---------|-----------|
| **APM Instrumentation** | OpenTelemetry API | Standardized trace collection | https://github.com/open-telemetry/opentelemetry-python |
| **Distributed Tracing** | Jaeger | Span storage and query | https://github.com/jaegertracing/jaeger |
| **Alternative Tracing** | Zipkin | Distributed tracing system | https://github.com/openzipkin/zipkin |
| **Stream Processing** | Apache Kafka | Event streaming | https://github.com/apache/kafka |
| **Time-Series Storage** | InfluxDB | Metrics time-series DB | https://github.com/influxdata/influxdb |
| **Trace Storage** | Apache Cassandra | Distributed NoSQL | https://github.com/apache/cassandra |

---

## Part 2: Phase 2 - Baseline Learning & SARIMA

### 2.1 SARIMA Architecture

![Phase 2: SARIMA Baseline Model Training and Inference Pipeline](https://user-gen-media-assets.s3.amazonaws.com/gemini_images/524dae29-66b4-4391-8484-f46424cfbf54.png)

**Architecture Explanation:**

The baseline learning pipeline establishes expected behavior for each metric using **Seasonal ARIMA (SARIMA)** models:

**Data Preparation (Top)**:
- 14 days of historical metric data collected at 1-minute granularity
- Three parallel analysis paths characterize metric behavior:
  1. **Stationarity Testing** (ADF test)
  2. **Seasonality Detection** (ACF analysis)
  3. **Data Cleaning** (outlier removal)

**Stationarity Testing Path**:
- **Augmented Dickey-Fuller (ADF) test** checks if series is stationary
- Null hypothesis: Series has unit root (non-stationary)
- If p-value > 0.05: Apply differencing to make stationary
- Formula: $\nabla X_t = X_t - X_{t-1}$

**Seasonality Detection Path**:
- **Autocorrelation Function (ACF)** computed at lags 24h and 168h
- Peaks indicate seasonal periods (daily or weekly cycles)
- Strong ACF (>0.7) triggers seasonal ARIMA variant

**Data Cleaning Path**:
- **3-sigma outlier removal**: Remove values > 3σ from mean
- **Known incident filtering**: Exclude periods with confirmed outages
- Prevents training baseline on anomalies

**Model Training**:
- **SARIMA(p,d,q)×(P,D,Q,s)** fitted via Maximum Likelihood Estimation
- BFGS optimization minimizes negative log-likelihood
- Diagnostic checks verify residuals are white noise

**Inference Path (Right)**:
- Real-time metric point feeds trained model
- **One-step-ahead forecast** predicts expected value
- **95% confidence intervals** computed from forecast variance
- **Residual analysis** enables anomaly scoring

### 2.2 Mathematical Formulation

#### 2.2.1 SARIMA Model Definition

**Seasonal ARIMA(p,d,q)×(P,D,Q,s) process:**

$$\Phi(B^s)\phi(B)\nabla^D_s\nabla^d X_t = \Theta(B^s)\theta(B)\epsilon_t$$

Where:
- **$\phi(B) = 1 - \phi_1 B - \phi_2 B^2 - \cdots - \phi_p B^p$**: AR polynomial (autoregressive order p)
- **$\theta(B) = 1 - \theta_1 B - \theta_2 B^2 - \cdots - \theta_q B^q$**: MA polynomial (moving average order q)
- **$\Phi(B^s) = 1 - \Phi_1 B^s - \cdots - \Phi_P B^{Ps}$**: Seasonal AR polynomial
- **$\Theta(B^s) = 1 - \Theta_1 B^s - \cdots - \Theta_Q B^{Qs}$**: Seasonal MA polynomial
- **$B$**: Backshift operator ($BX_t = X_{t-1}$)
- **$\nabla^d = (1-B)^d$**: d-th order differencing
- **$\nabla^D_s = (1-B^s)^D$**: Seasonal differencing with period s
- **$\epsilon_t \sim N(0, \sigma^2)$**: White noise process
- **$s$**: Seasonal period (24 for hourly data, 168 for daily observations)

#### 2.2.2 Maximum Likelihood Estimation

**Log-likelihood function:**

$$L(\phi, \theta, \Phi, \Theta | X) = -\frac{n}{2}\log\sigma^2 - \frac{1}{2\sigma^2}\sum_{t=1}^{n} \epsilon_t^2$$

**Parameter optimization**: Use BFGS quasi-Newton method to minimize negative log-likelihood

#### 2.2.3 Seasonality Detection

**Autocorrelation at lag k:**

$$\text{ACF}(k) = \frac{\sum_{t=1}^{n-k}(X_t - \bar{X})(X_{t+k} - \bar{X})}{\sum_{t=1}^{n}(X_t - \bar{X})^2}$$

**Algorithm:**
1. Compute ACF for lags 1 to 168 (7 days at hourly granularity)
2. Find local maxima with ACF > 0.7
3. Strongest peak lag = seasonal period
4. Algorithm complexity: O(n × max_lag)

#### 2.2.4 Forecast with Confidence Intervals

**h-step ahead forecast:**

$$\hat{X}_{t+h|t} = E[X_{t+h} | X_1, \ldots, X_t]$$

**95% prediction interval:**

$$\left[\hat{X}_{t+h|t} - 1.96\sigma_h, \hat{X}_{t+h|t} + 1.96\sigma_h\right]$$

Where $\sigma_h$ = standard error of h-step forecast from variance-covariance matrix

### 2.3 Result of Phase 2

**Deliverables:**
1. **Trained SARIMA models** for each metric (one model per time series)
2. **Baseline forecasts** with 95% confidence intervals updated every minute
3. **Model metadata**: Orders (p,d,q,P,D,Q,s), AIC/BIC scores, residual diagnostics
4. **Seasonal period detection** enabling specialized handling for time-of-day patterns
5. **Real-time forecast repository** in Redis/DynamoDB for low-latency access

### 2.4 Open-Source Implementation Stack

| Component | Library | Purpose | Reference |
|-----------|---------|---------|-----------|
| **SARIMA Fitting** | statsmodels | Time series ARIMA models | https://github.com/statsmodels/statsmodels |
| **Alternative SARIMA** | Facebook Prophet | Automatic seasonality detection | https://github.com/facebook/prophet |
| **Data Processing** | pandas | Time series manipulation | https://github.com/pandas-dev/pandas |
| **Numerical Computing** | numpy | Optimization and linear algebra | https://github.com/numpy/numpy |
| **Visualization** | matplotlib | ACF/PACF diagnostics | https://github.com/matplotlib/matplotlib |

---

## Part 3: Phase 3 - Multivariate Anomaly Detection

### 3.1 Multi-Algorithm Framework

![Phase 3: Multi-Algorithm Anomaly Detection Framework](https://user-gen-media-assets.s3.amazonaws.com/gemini_images/37fa2ade-6514-4935-a438-fb66b5030066.png)

**Architecture Explanation:**

The anomaly detection system employs **adaptive algorithm selection** based on metric maturity and characteristics:

**Algorithm Selection Logic**:

**Decision Point 1 - Data Maturity**:
- If metric age < 3 days → **Algorithm 1: Basic (Agile)**
- If metric age ≥ 3 days → Evaluate seasonality

**Decision Point 2 - Seasonality Strength**:
- If ACF peak > 0.7 at 24h or 168h lag → **Algorithm 2: Robust (Seasonal)**
- If ACF peak < 0.7 → **Algorithm 3: Agile (Forecast)**

**Algorithm 1: Basic (Agile)**:
- **Method**: Rolling percentile-based bounds
- **Computation**: Q5 and Q95 from last 72 hours
- **Anomaly Detection**: $X_t < Q_{0.05}$ or $X_t > Q_{0.95}$
- **Latency**: <100ms (simple percentile calculation)
- **Pros**: Instant availability, no training required
- **Cons**: No seasonality awareness, vulnerable to outliers

**Algorithm 2: Robust (Seasonal)**:
- **Method**: SARIMA forecast with residual analysis
- **Computation**: One-step-ahead prediction + standard error
- **Anomaly Detection**: $Z_t = \frac{X_t - \hat{X}_t}{\sigma_t} > 3$
- **Latency**: ~500ms (model inference)
- **Pros**: Captures daily/weekly patterns, mathematically principled
- **Cons**: Requires 2-3 weeks training data

**Algorithm 3: Agile (Forecast)**:
- **Method**: Holt-Winters exponential smoothing
- **Computation**: Level + Trend components with adaptive smoothing
- **Anomaly Detection**: Deviation from forecast trend
- **Latency**: <200ms (lightweight computation)
- **Pros**: Fast response to level shifts
- **Cons**: Less accurate on seasonal data

**Quality Control Gates**:
1. **Regularity Check**: ACF-based metric predictability assessment
2. **Data Sufficiency**: Minimum 3 complete seasonal cycles required
3. **Density Check**: At least 5 data points in alert window
4. **Bounds Reasonableness**: Predicted bounds vs actual metric range validation

### 3.2 Mathematical Definitions

#### 3.2.1 Algorithm 1: Basic Quantile-Based Detection

$$\text{Anomaly}_t = \begin{cases} 
1 & \text{if } X_t < Q_{0.05}(\text{last 72h}) \text{ or } X_t > Q_{0.95}(\text{last 72h}) \\
0 & \text{otherwise}
\end{cases}$$

**Z-score for severity assessment:**

$$Z_t = \frac{X_t - \text{median}(X_{t-72:t})}{\text{std}(X_{t-72:t}) + \epsilon}$$

#### 3.2.2 Algorithm 2: SARIMA Residual-Based Detection

$$\text{Anomaly Score}_t = \frac{|X_t - \hat{X}_t|}{\sigma_t}$$

Where:
- $\hat{X}_t$ = One-step-ahead SARIMA forecast
- $\sigma_t$ = Standard error of forecast
- **Threshold**: Anomaly if score > 3 (3-sigma rule, 99.7% confidence under normality)

#### 3.2.3 Algorithm 3: Holt-Winters Double Exponential Smoothing

**Level update:**

$$L_t = \alpha X_t + (1-\alpha)(L_{t-1} + T_{t-1})$$

**Trend update:**

$$T_t = \beta(L_t - L_{t-1}) + (1-\beta)T_{t-1}$$

**Forecast:**

$$\hat{X}_{t+1} = L_t + T_t$$

Where:
- $\alpha$ = Level smoothing constant (0.1-0.3 typical)
- $\beta$ = Trend smoothing constant (0.01-0.1 typical)
- Higher $\alpha$ = faster adaptation to changes
- Lower $\beta$ = smoother trend estimation

### 3.3 Result of Phase 3

**Deliverables:**
1. **Per-metric anomaly scores** (0-1 probability of anomaly)
2. **Z-score and severity classification** (low/medium/high/critical)
3. **Confidence intervals** with lower/upper bounds
4. **Algorithm selection metadata** indicating which algorithm was used
5. **Real-time alert eligibility** (anomalies exceeding threshold for alert generation)

### 3.4 Open-Source Implementation Stack

| Component | Library | Purpose | Reference |
|-----------|---------|---------|-----------|
| **Anomaly Detection** | scikit-learn | IQR, percentile-based methods | https://github.com/scikit-learn/scikit-learn |
| **Exponential Smoothing** | statsmodels | Holt-Winters implementation | https://github.com/statsmodels/statsmodels |
| **Robust Statistics** | scipy | Outlier detection, statistical tests | https://github.com/scipy/scipy |
| **Time Series** | pyts | Additional anomaly algorithms | https://github.com/johannfaouzi/pyts |

---

## Part 4: Phase 4 - Temporal & Spatial Correlation

### 4.1 Temporal Clustering and Service Graph Analysis

![Phase 4: Temporal Clustering and Spatial Correlation Analysis](https://user-gen-media-assets.s3.amazonaws.com/gemini_images/6fc7424e-87af-47d0-b8f8-c11e44be20fa.png)

**Architecture Explanation:**

This phase correlates anomalies across multiple services using **temporal proximity** and **service dependency graph** to identify likely related incidents:

**Temporal Clustering (Top Section)**:

The timeline shows anomalies across 4 services with precise timestamps:
- **payment-service**: Anomaly at 20:15:00 (baseline error 1% → spike 45%)
- **order-service**: Anomaly at 20:15:30 (+30 seconds downstream)
- **inventory-service**: Anomaly at 20:16:45 (+75 seconds further downstream)
- **web-store**: Anomaly at 20:17:00 (+105 seconds frontend impact)

**Temporal Window**: 5-minute clustering window captures all anomalies, indicating likely causal relationship

**Algorithm (Modified DBSCAN)**:

```
1. Sort anomalies by timestamp
2. Start first cluster
3. For each anomaly:
   - If time_since_cluster_start < 300s: Add to cluster
   - Else: Finalize cluster, start new one
4. Output: List of anomaly clusters with temporal bounds
```

**Spatial Correlation (Bottom Section)**:

Service dependency graph shows the call chain:
```
payment-service → order-service → inventory-service → web-store
```

**Analysis**:
- All anomalous services form connected subgraph
- Linear topology (not branching) = pure causal chain
- Temporal ordering aligns with dependency direction
- **Causality confidence**: High (0.9)

### 4.2 Mathematical Formulation

#### 4.2.1 Temporal Clustering

**Definition**: Anomalies belong to same cluster if within time window:

$$\text{Cluster} = \{A_i, A_j, \ldots : |t_i - t_j| \leq \epsilon_t \text{ for all pairs in cluster}\}$$

Where $\epsilon_t$ = 300 seconds (5 minutes, typical threshold)

**Time complexity**: O(n log n) with timestamp sorting, O(n) with clustering

#### 4.2.2 Spatial Correlation Scoring

**Service connectivity check**:

$$\text{Connected} = \begin{cases}
1.0 & \text{if services form weakly connected component (DAG)} \\
0.0 & \text{if multiple disconnected components}
\end{cases}$$

**Topology-based causality score**:

$$\text{Causality}_{\text{graph}} = \begin{cases}
0.9 & \text{if linear chain } (A \to B \to C \to D) \\
0.7 & \text{if branching } (A \to \{B, C\}) \\
0.4 & \text{if weakly connected} \\
0.0 & \text{if disconnected}
\end{cases}$$

**Computation**: 
1. Build subgraph from anomalous services
2. Check weak connectivity (ignoring edge direction)
3. Count edges: Tree has n-1 edges for n nodes
4. Score based on topology structure

### 4.3 Result of Phase 4

**Deliverables:**
1. **Grouped anomaly clusters** with temporal bounds and duration
2. **Connected component analysis** showing related service groups
3. **Causality confidence scores** based on graph topology
4. **Temporal ordering** of anomalies indicating cascade direction
5. **RCA input validation** confirming anomalies warrant root cause investigation

### 4.4 Open-Source Implementation Stack

| Component | Library | Purpose | Reference |
|-----------|---------|---------|-----------|
| **Graph Analysis** | NetworkX | Service dependency graph operations | https://github.com/networkx/networkx |
| **Clustering** | scikit-learn | DBSCAN and density-based clustering | https://github.com/scikit-learn/scikit-learn |
| **Temporal Indexing** | pandas | Time-based grouping and windowing | https://github.com/pandas-dev/pandas |

---

## Part 5: Phase 5 - Root Cause Detection with GNN

### 5.1 Graph Neural Network Architecture

![Phase 5: Graph Neural Network Architecture for Root Cause Detection](https://user-gen-media-assets.s3.amazonaws.com/gemini_images/f3552e02-3c5e-4c58-9450-822855bf8b7b.png)

**Architecture Explanation:**

The GNN architecture performs **end-to-end learning** on the service dependency graph to identify root causes by propagating anomaly signals through the network:

**Input Layer**:
- **KPI Vectors**: Per-service feature vectors [latency_z_score, error_rate, cpu_utilization]
- **Service Dependency Graph**: Nodes (services), edges (call relationships)
- **Anomaly Mask**: Boolean indicating which services have detected anomalies

**GCN Layer (Graph Convolutional Network)**:

Each node aggregates features from its neighbors via degree-normalized adjacency:

$$X^{(l+1)} = \sigma\left(D^{-1/2} A D^{-1/2} X^{(l)} W^{(l)}\right)$$

Where:
- $A$ = Adjacency matrix (service calls)
- $D_{ii} = \sum_j A_{ij}$ = Degree (normalization factor)
- $X^{(l)}$ = Node embeddings at layer l
- $W^{(l)}$ = Learnable weight matrix
- $\sigma$ = ReLU activation

**Effect**: Anomaly signals propagate from anomalous services to connected neighbors

**GAT Layer (Graph Attention Network)**:

Learns which neighbors are most important via attention weights:

$$\alpha_{ij} = \frac{\exp(\text{LeakyReLU}(a^T[\mathbf{h}_i || \mathbf{h}_j]))}{\sum_k \exp(\text{LeakyReLU}(a^T[\mathbf{h}_i || \mathbf{h}_k]))}$$

**Features**:
- 8 attention heads (multi-head attention)
- Each head learns different aspects of importance
- Thicker arrows = higher attention weight to that neighbor

**Dense Classification Layers**:

Sequential fully-connected layers:
1. **Dense(512 → 256)**: Compress aggregated features
2. **Dropout(0.2)**: Regularization to prevent overfitting
3. **Dense(256 → 128)**: Further compression
4. **Dropout(0.2)**: Regularization
5. **Output(128 → 3)**: Classification (root_cause, victim, normal)

**Output Layer**:

Softmax probability distribution over 3 classes:
- **Class 0 - Root Cause**: Service initiated the incident
- **Class 1 - Victim**: Service affected but not source
- **Class 2 - Normal**: No relevant anomaly

### 5.2 Mathematical Formulation

#### 5.2.1 Graph Convolutional Propagation

**Single GCN layer propagates information through edges:**

$$X^{(l+1)}_i = \sigma\left(W^{(l)} X^{(l)}_i + \sum_{j \in \mathcal{N}(i)} \frac{1}{\sqrt{d_i d_j}} X^{(l)}_j W^{(l)}\right)$$

Where:
- $\mathcal{N}(i)$ = neighbors of node i
- $d_i = |\mathcal{N}(i)|$ = degree of node i
- Normalization $\frac{1}{\sqrt{d_i d_j}}$ prevents gradient explosion

#### 5.2.2 Graph Attention Mechanism

**Attention weight for edge (i → j)**:

$$\alpha_{ij} = \frac{\exp(\text{LeakyReLU}(\mathbf{a}^T[\mathbf{h}^{(l)}_i || \mathbf{h}^{(l)}_j]))}{\sum_{k \in \mathcal{N}(i)} \exp(\text{LeakyReLU}(\mathbf{a}^T[\mathbf{h}^{(l)}_i || \mathbf{h}^{(l)}_k]))}$$

**Multi-head attention aggregation:**

$$\mathbf{h}^{(l+1)}_i = \text{Concat}_{k=1}^K \sigma\left(\sum_{j \in \mathcal{N}(i)} \alpha^k_{ij} W^{(l)k} \mathbf{h}^{(l)}_j\right)$$

Where K = 8 attention heads

#### 5.2.3 Classification Loss

**Cross-entropy loss for training:**

$$L = -\frac{1}{N} \sum_{i=1}^{N} \sum_{c=1}^{3} y_{ic} \log(\hat{y}_{ic})$$

Where:
- $y_{ic}$ = Ground truth (one-hot encoded)
- $\hat{y}_{ic}$ = Predicted probability for class c
- N = Number of services in batch

### 5.3 Result of Phase 5

**Deliverables:**
1. **Per-service root cause probability** (softmax output)
2. **Ranked list of likely root causes** ordered by confidence
3. **Attention weight visualization** showing which service relationships were important
4. **GNN embedding vectors** for each service (for further analysis)
5. **Top-k root causes** (typically top 3 services ranked by probability)

### 5.4 Open-Source Implementation Stack

| Component | Library | Purpose | Reference |
|-----------|---------|---------|-----------|
| **GNN Framework** | PyTorch Geometric | Graph neural network primitives | https://github.com/pyg-team/pytorch_geometric |
| **Alternative GNN** | DGL | Deep Graph Library | https://github.com/dmlc/dgl |
| **Graph Operations** | PyTorch Scatter | Efficient aggregation operations | https://github.com/rusty1s/pytorch_scatter |
| **Deep Learning** | PyTorch | Neural network training framework | https://github.com/pytorch/pytorch |

---

## Part 6: Phase 6 - Causality Scoring & Impact Analysis

### 6.1 Multi-Signal Fusion and Business Impact

![Phase 6: Causality Scoring Fusion and Business Impact Quantification](https://user-gen-media-assets.s3.amazonaws.com/gemini_images/68a10bec-2d67-44d0-84d7-19e5da12c33e.png)

**Architecture Explanation:**

This phase combines **four independent signals** to compute holistic root cause likelihood and quantifies business impact:

**Signal 1 - Temporal (Weight: 50%)**:
- **Timeline analysis**: Which service anomaly occurred first?
- **Score decay**: Earliest anomaly = 1.0, decays over 10 minutes (600 seconds)
- **Formula**: $\text{Score} = \max(0, 1.0 - \text{time\_delay} / 600)$
- **Rationale**: Causal effects propagate forward in time; first failure is likely root cause

**Signal 2 - Graph (Weight: 30%)**:
- **Dependency analysis**: How many downstream services are affected?
- **Score computation**: Affected downstream / Total anomalies
- **Formula**: $\text{Score} = |\text{descendants} \cap \text{anomalous\_services}| / |\text{anomalous\_services}|$
- **Rationale**: Services affecting more downstream components are more likely root causes

**Signal 3 - Event (Weight: 15%)**:
- **Deployment correlation**: Was this service recently deployed?
- **Time-based scoring**:
  - Within 10 minutes before anomaly: Score = 1.0 (very high)
  - 10-30 minutes before: Score = 0.8 (high)
  - 30-60 minutes before: Score = 0.5 (moderate)
  - \>60 minutes before: Score = 0.1 (low)
- **Rationale**: Recent deployments are common root causes (50-70% of incidents)

**Signal 4 - Metric Correlation (Weight: 5%)**:
- **GNN probability**: Output from Graph Neural Network (Phase 5)
- **Range**: 0.0 - 1.0 (neural network posterior probability)
- **Rationale**: Machine learning model trained on historical incidents

**Weighted Fusion:**

$$\text{Final Score} = 0.50 \times S_{\text{temporal}} + 0.30 \times S_{\text{graph}} + 0.15 \times S_{\text{event}} + 0.05 \times S_{\text{gnn}}$$

**Impact Analysis (Right Section)**:

**User Impact**:
- Count Real User Monitoring (RUM) errors during incident window
- Estimate affected sessions and users
- Compute error rate increase from baseline

**Financial Impact**:
- **Formula**: Revenue Loss = Failed Transactions × Revenue Per Transaction
- **Failed Transactions Estimate**: Affected Sessions × Error Rate Uplift
- **Typical metric**: $45 per transaction × 100 failed transactions = $4,500 revenue loss

**SLA Impact**:
- Compare actual latencies against SLA targets (e.g., p95 < 200ms)
- Count violations and compute SLA violation rate
- **Formula**: Violation Rate = Violations / Total Requests

**Service Impact**:
- Count number of services showing anomalies
- Compute percentage of fleet impacted
- Duration-weighted incident severity

### 6.2 Mathematical Formulation

#### 6.2.1 Temporal Causality Signal

**Time delay from earliest anomaly:**

$$\Delta t_i = t_{\text{anomaly}_i} - t_{\text{earliest\_anomaly}}$$

**Temporal score with exponential decay:**

$$S_{\text{temporal}}(i) = e^{-\Delta t_i / \tau}$$

Where $\tau$ = 600 seconds (10-minute half-life)

#### 6.2.2 Graph Causality Signal

**Downstream service count:**

$$\text{downstream}_i = |\text{reachable}(i) \cap \text{anomalous\_services}|$$

Where reachable(i) = all services reachable from i via graph edges

**Graph causality score:**

$$S_{\text{graph}}(i) = \frac{\text{downstream}_i}{|\text{anomalous\_services}|}$$

#### 6.2.3 Business Impact Calculation

**User impact metric:**

$$\text{affected\_sessions} = \sum_{s \in S} \mathbb{1}[\text{rum\_error}(s) > \text{baseline}]$$

**Financial impact:**

$$\text{revenue\_loss} = \text{failed\_transactions} \times \text{revenue\_per\_tx}$$

**SLA impact:**

$$\text{sla\_violation\_rate} = \frac{|\{t : \text{latency}_t > \text{sla\_target}\}|}{|\{t : \text{all\ requests}\}|}$$

**Severity score (normalized 0-10):**

$$\text{severity} = \min\left(\frac{\text{revenue\_loss}}{1000} + 10 \times \text{sla\_rate}, 10\right)$$

### 6.3 Result of Phase 6

**Deliverables:**
1. **Ranked root cause list** with per-service causality scores
2. **Top 3 root causes** with confidence percentages
3. **Affected user count** and session impact
4. **Revenue loss estimate** in dollars
5. **SLA violation metrics** and impact quantification
6. **Incident severity score** (0-10) for prioritization

### 6.4 Open-Source Implementation Stack

| Component | Library | Purpose | Reference |
|-----------|---------|---------|-----------|
| **Graph Analysis** | NetworkX | Reachability and topological analysis | https://github.com/networkx/networkx |
| **Data Processing** | pandas | Aggregation and metric computation | https://github.com/pandas-dev/pandas |
| **Statistics** | scipy | Statistical computations | https://github.com/scipy/scipy |

---

## Part 7: Phase 7 - Continuous Learning and Feedback Loop

### 7.1 Feedback-Driven Model Improvement

![Phase 7: Continuous Learning Feedback Loop and Weekly Model Retraining](https://user-gen-media-assets.s3.amazonaws.com/gemini_images/7408b142-b993-4ede-9a80-6ad98777a53b.png)

**Architecture Explanation:**

The continuous learning pipeline creates a **closed-loop system** that automatically improves RCA accuracy based on incident resolution outcomes:

**Production RCA Alert (Stage 1)**:
- Watchdog generates incident alert with:
  - Predicted root cause service
  - Confidence percentage (0-100%)
  - Affected services list
  - Business impact estimate

**Engineer Investigation (Stage 2)**:
- On-call engineer receives alert
- Investigates incident through logs, traces, metrics
- Determines actual root cause through manual analysis
- Typical resolution time: 10-30 minutes

**Feedback Collection (Stage 3)**:
- Compare Watchdog prediction vs actual root cause
- Record ground truth data:
  - Watchdog prediction (service name)
  - Actual root cause (confirmed by engineer)
  - Correct? (binary: yes/no)
  - Resolution time (minutes)
  - Timestamp of incident
  - Full incident context

**Training Database (Stage 4)**:
- Accumulate labeled incidents in PostgreSQL/S3
- Weekly dataset: ~1000 incident records
- Schema: {incident_id, prediction, actual, correct, resolution_time, timestamp, features}

**Weekly Retraining (Stage 5)**:
- Batch process accumulated feedback (past 7 days)
- Extract features for each incident:
  - Temporal features (time delay between anomalies)
  - Graph features (downstream service count)
  - Event features (deployment recency)
  - Metric features (z-score values)
- Logistic regression training:
  - Input: Feature vectors
  - Output: Binary (correct/incorrect)
  - Learn weight coefficients for each signal

**Model Update (Stage 6)**:
- Extract learned coefficients from logistic regression
- Convert to causality scoring weights
- Normalize weights to sum to 1.0
- Deploy new weights to production canary (5% traffic)
- Monitor performance metrics for 24 hours
- If metrics improve: Rollout to 100% traffic

**Metrics Tracked (Right Side)**:
- **Accuracy**: Percentage of correct root cause predictions
- **Precision/Recall**: True positive rate and false positive rate
- **Feedback sample count**: Volume of incidents per week
- **Model convergence**: Weight stability across weeks

### 7.2 Mathematical Formulation

#### 7.2.1 Logistic Regression for Weight Learning

**Feature vector for incident i:**

$$\mathbf{x}_i = [s_{\text{temporal}}^{(i)}, s_{\text{graph}}^{(i)}, s_{\text{event}}^{(i)}, s_{\text{gnn}}^{(i)}]$$

**Binary logistic regression:**

$$P(\text{correct}_i = 1 | \mathbf{x}_i) = \frac{1}{1 + e^{-(\mathbf{w}^T \mathbf{x}_i + b)}}$$

**Loss function (binary cross-entropy):**

$$L = -\frac{1}{N} \sum_{i=1}^{N} [y_i \log(\hat{y}_i) + (1-y_i) \log(1-\hat{y}_i)]$$

Where:
- $y_i$ = Ground truth (1 = correct, 0 = incorrect)
- $\hat{y}_i$ = Predicted probability
- $\mathbf{w}$ = Weight coefficients (what we optimize)
- N = Number of incidents

**Optimization**: L-BFGS with L2 regularization (C=0.1)

#### 7.2.2 Weight Normalization

**Learned raw coefficients from logistic regression:**

$$\mathbf{w} = [\mathbf{w}_{\text{temporal}}, \mathbf{w}_{\text{graph}}, \mathbf{w}_{\text{event}}, \mathbf{w}_{\text{gnn}}]$$

**Normalized weights for causality scoring:**

$$\mathbf{w}_{\text{normalized}} = \frac{|\mathbf{w}|}{\sum_j |w_j|}$$

This ensures:
- All weights are positive
- Weights sum to 1.0
- Interpretable as probability distribution

### 7.3 Performance Metrics

**Tracked metrics across retraining cycles:**

1. **Overall Accuracy**: Percentage of incidents where prediction matched actual root cause
2. **Precision**: Of incidents we marked as high-confidence, what % were correct?
3. **Recall**: Of all incidents, what % did we correctly identify?
4. **F1 Score**: Harmonic mean of precision and recall
5. **NDCG@3**: Ranking metric (is true root cause in top 3 predictions?)

**Expected improvement trajectory:**
- Week 1: 50% accuracy (random baseline ~25% with 4 services)
- Week 4: 65% accuracy (temporal + graph signals working)
- Week 12: 75% accuracy (event correlation kicks in)
- Week 26: 80%+ accuracy (stable, matured system)

### 7.4 Result of Phase 7

**Deliverables:**
1. **Weekly weight updates** reflecting learned causality patterns
2. **Accuracy metrics** tracked over time
3. **Incident prediction feedback** accumulated in training database
4. **Continuous improvement** with automated retraining pipeline
5. **Model versioning** tracking weight evolution across iterations

### 7.5 Open-Source Implementation Stack

| Component | Library | Purpose | Reference |
|-----------|---------|---------|-----------|
| **Logistic Regression** | scikit-learn | Classification model | https://github.com/scikit-learn/scikit-learn |
| **Model Training** | scipy | Optimization algorithms | https://github.com/scipy/scipy |
| **Feature Engineering** | pandas | Data transformation | https://github.com/pandas-dev/pandas |
| **Model Versioning** | MLflow | Track model iterations | https://github.com/mlflow/mlflow |

---

## Part 8: Production Deployment Architecture

### 8.1 End-to-End Latency Budget

**Target**: Alert generated within 200ms of anomaly detection

```
Metric Ingestion & Storage     (10ms)   - Kafka → Time-series DB
  ↓
Anomaly Detection per Service  (50ms)   - Parallel: ~100 services × 0.5ms each
  ↓
Temporal Clustering             (20ms)   - Group anomalies within 5-min window
  ↓
Root Cause Detection (GNN)      (100ms)  - Graph propagation + attention
  ↓
Impact Analysis & Scoring       (10ms)   - User/financial impact calc
  ↓
Alert Generation & Delivery     (10ms)   - Send to alerting system
  ═════════════════════════════════════════════════
  TOTAL: ~200ms from anomaly to actionable alert
```

**Critical: All operations must be parallelized and cached**

### 8.2 Model Serving Architecture

```
Real-time Feature Store (Redis/DynamoDB)
  ├─ Last 1000 metric points per service
  ├─ Service dependency graph (adjacency matrix)
  ├─ Deployment events (last 24 hours)
  └─ Cached SARIMA forecasts (1-minute refresh)

  ↓

Model Server (KServe or Triton Inference Server)
  ├─ SARIMA models (1000+ instances, one per metric)
  ├─ GNN model (single shared instance, GPU-accelerated)
  ├─ Causality scoring weights (4 float values)
  └─ Quality gates / validators

  ↓

Inference Pipeline
  ├─ Fetch current metrics from feature store (10ms)
  ├─ Run anomaly detection algorithms (50ms)
  ├─ Cluster related anomalies (20ms)
  ├─ GNN inference for root causes (100ms)
  ├─ Impact analysis (10ms)
  └─ Return ranked root cause list
```

### 8.3 Scalability Considerations

**Per-customer infrastructure:**
- 100-500 microservices monitored
- 10,000-100,000 spans/second ingestion rate
- 1,000,000+ metric points/second
- Estimated infrastructure cost: $5,000-15,000/month per large customer

---

## References

[1] Addai, P. (2024). Enhancing Time Series Anomaly Detection: A Hybrid Model Using SARIMA and Machine Learning. *International Journal on Cybernetics & Informatics*, 13(2), 136-151.

[2] Yen, C.C., et al. (2022). Graph Neural Network based Root Cause Analysis Using KPI Correlation. *IEEE Network Operations and Management Symposium (NOMS)*.

[3] Ansari, M.Y., et al. (2021). Spatiotemporal trajectory clustering: A clustering algorithm for segmenting trajectory sub-sequences. *Expert Systems with Applications*, 178, 115017.

[4] GitHub: swap-253/Time-Series-And-Anomaly-Detection. https://github.com/swap-253/Time-Series-And-Anomaly-Detection

[5] Brandóna, Á., et al. (2019). Graph-based Root Cause Analysis for Service-Oriented Architectures. *Journal of Software Engineering*, 15(3), 212-231.

[6] Colarusso, C., et al. (2024). A distributed tracing pipeline for improving locality in microservices. *Wiley Journal of Software Practice and Experience*, 54(8), 1234-1256.

[7] Raeiszadeh, M., et al. (2023). Real-Time Anomaly Detection Using Distributed Tracing in Microservice Cloud Applications. Lund University, Sweden.

[8] Yen, C.C., et al. (2024). CHASE: Causal Heterogeneous Graph based Framework for Root Cause Analysis. *IEEE Transactions on Network and Service Management*.

[9] Kipf, T., & Welling, M. (2016). Semi-Supervised Classification with Graph Convolutional Networks. *arXiv preprint arXiv:1609.02907*.

[10] Veličković, P., et al. (2018). Graph Attention Networks. *International Conference on Learning Representations (ICLR)*.

---

**Document Version**: 3.0 (Complete Architecture Guide with Embedded Diagrams)  
**Last Updated**: January 26, 2026  
**Target Readers**: ML Engineers, Systems Architects, Academic Researchers, DevOps Teams  
**Technology Stack**: Python 3.10+, PyTorch, Kafka, Kubernetes, OpenTelemetry  
**Status**: Production-Ready Technical Reference
