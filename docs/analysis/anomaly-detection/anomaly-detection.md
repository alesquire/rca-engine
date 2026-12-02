# Anomaly Detection for RCA — Statistical Approach

<!-- TOC -->
* [Anomaly Detection for RCA — Statistical Approach](#anomaly-detection-for-rca--statistical-approach)
  * [Context](#context)
  * [Modern Anomaly Detection Algorithms with Seasonality Support](#modern-anomaly-detection-algorithms-with-seasonality-support)
  * [Algorithm Study](#algorithm-study)
    * [1. SARIMA](#1-sarima)
    * [2. Holt-Winters](#2-holt-winters)
    * [3. Prophet](#3-prophet)
    * [4. STL + Residual ESD](#4-stl--residual-esd)
    * [5. TBATS](#5-tbats)
  * [Target E2E Approach](#target-e2e-approach)
    * [Design Constraints](#design-constraints)
    * [Algorithm Selection Rules](#algorithm-selection-rules)
    * [Algorithm Applicability by Series Length](#algorithm-applicability-by-series-length)
    * [Learning Pipeline](#learning-pipeline)
    * [Baseline Parameter Structure](#baseline-parameter-structure)
    * [Inference Pipeline](#inference-pipeline)
    * [When Learning is Impractical](#when-learning-is-impractical)
  * [Sample Time Series](#sample-time-series)
  * [Module Architecture and Contracts](#module-architecture-and-contracts)
    * [Package Structure](#package-structure)
    * [Python API](#python-api)
      * [Baseline processor (facade)](#baseline-processor-facade)
      * [Low-level API](#low-level-api)
    * [CSV Contract](#csv-contract)
    * [Baseline YAML Contract](#baseline-yaml-contract)
    * [CLI Contract](#cli-contract)
<!-- TOC -->

## Context

This document prepares a statistics-based anomaly detection approach for the RCA pipeline.
Target algorithm is two-phase:
1. **Learning** — consumes a historical time series, produces baseline parameters.
2. **Inference** — consumes a single `(time, value)` point, returns predicted value and deviation (%), or `NaN` when no reliable answer is possible.

Input time series characteristics are defined in [step.1.13.anomaly-detection-algorithms-study.md](../../../plan/step.1.13.anomaly-detection-algorithms-study.md#input-timeseries-characteristics).

## Modern Anomaly Detection Algorithms with Seasonality Support

Four algorithms shortlisted. All are classical statistical forecasting methods (no deep learning) — matching the target for a lightweight, interpretable baseline in the RCA detection layer.

| # | Name | Source | Short description | Learning complexity | Inference complexity | Key features | Best applicable scenario |
|---|------|--------|-------------------|---------------------|----------------------|--------------|--------------------------|
| 1 | **SARIMA** (Seasonal ARIMA) | [statsmodels SARIMAX](https://www.statsmodels.org/stable/generated/statsmodels.tsa.statespace.sarimax.SARIMAX.html), Datadog Watchdog ([docs](https://docs.datadoghq.com/monitors/types/anomaly/)) | Combines autoregression (AR), differencing (I) and moving average (MA) with a seasonal copy of the same structure `(p,d,q)×(P,D,Q,s)`. Learns baseline via MLE, forecasts next value with confidence interval. | **Medium** — O(n·(p+q+P+Q)²) per MLE iteration, BFGS optimization. Typical fit on 14 days × 1-min data: seconds. | **Low** — O(p+q+P+Q) per one-step forecast using Kalman filter state update. Sub-millisecond. | Single seasonality, trend, confidence interval, principled residual analysis. Widely used in Datadog Watchdog ("Agile"/"Robust" modes). | **Single strong seasonality, dense, regular series.** Best when ACF detects exactly one dominant cycle (e.g., daily), coverage ≥ 70%, and history spans ≥ 3 seasonal periods. The ARIMA residual model captures short-term autocorrelation that simpler methods miss — ideal for metrics like API latency with a stable daily shape. |
| 2 | **Holt-Winters** (Triple Exponential Smoothing) | [statsmodels ExponentialSmoothing](https://www.statsmodels.org/stable/generated/statsmodels.tsa.holtwinters.ExponentialSmoothing.html), [Hyndman & Athanasopoulos FPP2 §7.3](https://otexts.com/fpp2/holt-winters.html) | Recursive smoothing of three components — level `L`, trend `T`, seasonal `S` — controlled by smoothing constants α, β, γ. Additive or multiplicative variants. Very cheap online update. | **Low** — O(n·s) for fitting, single pass over history. | **Very Low** — O(1) per step (few additions/multiplications to update L, T, S). | Single seasonality, trend, additive/multiplicative, fast online adaptation to level shifts. Referenced in WatchDog PDF Phase 3 as "Agile (Forecast)" algorithm. | **No seasonality or short/simple series.** Default fallback when ACF shows no strong seasonal peaks (max ACF ≤ 0.5) — runs in level + trend-only mode. Also selected for very short series (< 1 h or < 30 distinct points) where heavier models would overfit. Cheapest to train and evaluate. |
| 3 | **Facebook Prophet** | [Prophet docs](https://facebook.github.io/prophet/), [paper](https://peerj.com/preprints/3190/) | Decomposable model: `y(t) = g(t) + s(t) + h(t) + ε`, where `g` is a piecewise-linear trend, `s` is Fourier-series seasonality (daily/weekly/yearly stackable), `h` is holidays/events. Fit via Stan L-BFGS. Robust to missing points and outliers by design. | **Medium** — O(n) per L-BFGS iteration, converges in tens of iterations. Seconds on 14 days × 1 min. | **Low** — O(K) where K = total number of Fourier terms across seasonalities (typically 20–50). Pure feature evaluation, no state. | **Multi-seasonality** out of the box, handles missing data, trend changepoints, built-in uncertainty intervals. Used in many production anomaly-detection pipelines. | **Multi-seasonal or sparse/irregular series.** Selected when ACF detects two or more strong seasonal peaks (e.g., daily + weekly), or when coverage < 70% — Fourier-based seasonality and L-BFGS fitting handle gaps gracefully without interpolation. Also covers the heteroscedastic case that TBATS was designed for (see §5 — TBATS disqualified). |
| 4 | **STL + Residual ESD** (Seasonal-Trend decomposition by LOESS + Generalized ESD test) | [statsmodels STL](https://www.statsmodels.org/stable/generated/statsmodels.tsa.seasonal.STL.html), [Twitter AnomalyDetection paper](https://arxiv.org/abs/1704.07706), [Rosner 1983 ESD](https://doi.org/10.1080/00401706.1983.10487848) | Decomposes series into trend + seasonal + residual using locally weighted regression (LOESS). Anomalies detected by Generalized ESD test (S-H-ESD) on residual component. Robust to outliers via LOESS weighting. | **Low-Medium** — O(n·k) where k = LOESS window size. Typically fast on minutes-scale data. | **Very Low** — O(1) per step (look up stored seasonal/trend component by timestamp phase, subtract from input, compare against residual stddev). | Handles **multi-seasonality** via iterative/MSTL variant, robust to outliers, no parametric model assumption on residual distribution. Used in Twitter's production anomaly detection. | **Non-parametric fallback.** Used when there is a single moderate-to-strong seasonality but SARIMA conditions are not met (e.g., coverage is borderline, or duration is between 2s and 3s). Makes no distributional assumptions — LOESS simply "looks at the data." Good at anomaly *detection* in residuals via ESD test. |
| 5 | **TBATS** (Trigonometric seasonality, Box-Cox, ARMA errors, Trend, Seasonal) | [sktime TBATS](https://www.sktime.net/en/stable/api_reference/auto_generated/sktime.forecasting.tbats.TBATS.html), [De Livera, Hyndman, Snyder 2011](https://robjhyndman.com/papers/ComplexSeasonality.pdf) | State-space generalization of Holt-Winters with **multiple seasonal periods** represented by trigonometric (Fourier) terms, optional Box-Cox transform for variance stabilization, and ARMA residual modelling. | **High** — multiple candidate models evaluated via AIC; fit complexity roughly O(n·Σk_i) where k_i are Fourier orders per season. Slowest of the five. | **Low** — O(Σk_i) state update per step using Kalman-style recursion. | Native **multi-seasonality** (e.g., daily + weekly simultaneously), variance stabilization via Box-Cox, handles non-integer seasonal periods. Strongest forecaster when multiple overlapping cycles are present. | **Multi-seasonal with heteroscedastic variance** (theoretically). Ideal when the metric has overlapping cycles and variance that grows with level (e.g., latency or throughput during peak hours). **Disqualified** from PoC due to training time (~12 min on 20k points). Prophet covers this niche instead. |

**Selection rationale.** The general principle is: *use the simplest model whose assumptions hold for the input data*. Two data characteristics drive the choice:

1. **Seasonality structure** — the primary discriminator. ACF analysis at candidate lags (hourly, daily, weekly) determines whether the series has no seasonality, a single dominant cycle, or multiple overlapping cycles. No seasonality → Holt-Winters (cheapest, level + trend). Single strong cycle → SARIMA (captures autocorrelation in residuals). Multiple cycles → Prophet (Fourier terms stack naturally).
2. **Data density (coverage)** — the secondary filter. Classical time-domain models (SARIMA, Holt-Winters) assume roughly regular spacing and degrade on sparse series. When coverage drops below 70%, Prophet is preferred because its Fourier decomposition treats time as a continuous variable and does not require evenly spaced observations.

STL + ESD serves as a non-parametric safety net — it makes no distributional assumption on residuals and works when parametric models are borderline. The full decision tree is in [Algorithm Selection Rules](#algorithm-selection-rules).

**Legend for "Learning complexity"** (relative, CPU only):
- **Low** — linear in `n`, no matrix inversion, no optimization loop per step.
- **Medium** — polynomial in model order, but single pass of numerical optimization (BFGS/L-BFGS).
- **High** — multi-model search with repeated fits, or iterative optimization with large state.

**Legend for "Inference complexity"** (per single `(time,value)` point):
- **Very Low** — O(1), handful of arithmetic ops.
- **Low** — O(k) where k is small (model order or Fourier terms), still sub-millisecond.
- **Medium/High** — not represented in the shortlist.

## Algorithm Study

Each algorithm is described with: (a) **intuition** — school-level example, (b) **learning math** — what is computed and stored, (c) **inference math** — how a single point is scored. References to [WatchDog automatic RCA Architecture.pdf](../../external-documents/WatchDog%20automatic%20RCA%20Architecture.pdf) Parts 2–3 are given where the algorithm directly corresponds to a Watchdog phase.

### 1. SARIMA

> **Detailed tutorial:** [sarima.md](sarima.md) — step-by-step explanation of every parameter with worked numerical examples.

**Intuition (school example).**
Imagine a school cafeteria that records the number of lunches sold every hour, for 14 days. Three things are happening at the same time:
1. **Trend** — the school just grew, so each week the counts creep up by a few lunches.
2. **Daily pattern** — noon spikes, 15:00 drops.
3. **Sticky noise** — a busy hour tends to be followed by a busy hour (students come in waves).

SARIMA captures all three explicitly. You can think of the model as "today's lunch count depends on yesterday's, the same hour yesterday, and the *mistake* we made in predicting yesterday's count".

**Learning (what is fit).**
SARIMA has the compact form (WatchDog PDF §2.2.1):

$$
\Phi(B^{s})\,\phi(B)\,\nabla^{d}\,\nabla^{D}_{s}\,X_{t} \;=\; \Theta(B^{s})\,\theta(B)\,\varepsilon_{t}
$$

where $B$ is the backshift operator ($B X_t = X_{t-1}$), $\nabla = 1 - B$ is differencing, $s$ is the seasonal period, and $(p,d,q,P,D,Q)$ are small integer orders. The four polynomials are

$$
\phi(B)=1-\sum_{i=1}^{p}\phi_{i}B^{i},\quad
\theta(B)=1-\sum_{j=1}^{q}\theta_{j}B^{j},\quad
\Phi(B^{s})=1-\sum_{i=1}^{P}\Phi_{i}B^{is},\quad
\Theta(B^{s})=1-\sum_{j=1}^{Q}\Theta_{j}B^{js}.
$$

In plain words:
- $d$ **ordinary differences** remove non-seasonal trend.
- $D$ **seasonal differences** remove the repeating weekly/daily pattern.
- $p, P$ **AR terms** say "next value depends on previous values (and values one season back)".
- $q, Q$ **MA terms** say "next value depends on previous forecast errors".

Parameters $(\phi_i, \theta_j, \Phi_i, \Theta_j, \sigma^{2})$ are fit by Maximum Likelihood — BFGS minimizes the negative log-likelihood (WatchDog PDF §2.2.2):

$$
\mathcal{L} \;=\; -\frac{n}{2}\log\sigma^{2} \;-\; \frac{1}{2\sigma^{2}}\sum_{t=1}^{n}\varepsilon_{t}^{2}.
$$

The stored baseline is: $(p,d,q,P,D,Q,s)$, coefficient vector, residual variance $\sigma^{2}$, and the last state vector of the Kalman filter (needed to continue forecasting).

**Inference (one point).**
For an incoming point at time $t$, advance the Kalman filter one step to produce the one-step-ahead forecast $\hat{X}_{t}$ and its standard error $\sigma_{t}$. Then (WatchDog PDF §3.2.2):

$$
\mathrm{deviation}_\mathrm{pct} \;=\; 100 \cdot \frac{X_{t} - \hat{X}_{t}}{\max(|\hat{X}_{t}|,\varepsilon)},\qquad
z_{t} \;=\; \frac{X_{t} - \hat{X}_{t}}{\sigma_{t}}.
$$

Anomaly if $|z_t| > 3$.

### 2. Holt-Winters

**Intuition (school example).**
Same cafeteria. But instead of a heavy statistical machine, you keep three small post-it notes on the fridge:
- $L$ = **typical count today** (level)
- $T$ = **how much the level drifts per day** (trend)
- $S[h]$ = **"bump" for each hour of the day** (seasonal, $h = 0..23$)

Each new hour you nudge all three post-its slightly towards what actually happened. The size of the nudge is controlled by three smoothing constants $\alpha, \beta, \gamma \in (0,1)$: larger = react faster.

**Learning (recursive update, additive variant, WatchDog PDF §3.2.3 extended with seasonal term).**

$$
\begin{aligned}
L_{t} &= \alpha\,(X_{t} - S_{t-s}) + (1-\alpha)\,(L_{t-1} + T_{t-1}) \\
T_{t} &= \beta\,(L_{t} - L_{t-1}) + (1-\beta)\,T_{t-1} \\
S_{t} &= \gamma\,(X_{t} - L_{t})  + (1-\gamma)\,S_{t-s}
\end{aligned}
$$

Initial values: $L_0$ = mean of first season, $T_0$ = slope of first two seasons, $S_0..S_{s-1}$ = first-season deviations. Hyper-parameters $(\alpha, \beta, \gamma)$ selected by minimizing in-sample sum of squared errors.

Stored baseline: $(\alpha, \beta, \gamma, s, L_N, T_N, S_{N-s+1..N}, \sigma_{\text{residual}})$.

**Inference (one step ahead).**

$$
\hat{X}_{t} \;=\; L_{t-1} + T_{t-1} + S_{t-s},\qquad
z_{t} \;=\; \frac{X_{t} - \hat{X}_{t}}{\sigma_{\text{residual}}},\qquad
\mathrm{deviation}_\mathrm{pct} \;=\; 100 \cdot \frac{X_{t} - \hat{X}_{t}}{\max(|\hat{X}_{t}|,\varepsilon)}.
$$

Anomaly if $|z_t| > 3$. If the point is accepted as normal, the post-it notes are updated to $L_t, T_t, S_t$ and the baseline file can be rewritten — this is true **online** learning.

### 3. Prophet

**Intuition (school example).**
Prophet writes the cafeteria count as a **sum of named pieces**:
- $g(t)$ — a "growth line" that can bend at a few changepoints (school grew in September, stabilized in November).
- $s_{\text{week}}(t)$ — a wavy curve that repeats every 7 days (Mon high, Sat/Sun near zero).
- $s_{\text{day}}(t)$ — a wavy curve that repeats every 24 h (lunch spike).
- $h(t)$ — bumps on known holidays (+20 lunches on Pancake Day).
- $\varepsilon$ — everything we cannot explain.

Each wavy curve is a small sum of sines and cosines (a **Fourier series**): a handful of sin/cos waves add up to an arbitrary periodic shape.

**Learning math.**

$$
y(t) \;=\; g(t) \;+\; \sum_{i} s_{i}(t) \;+\; h(t) \;+\; \varepsilon_{t}
$$

$$
g(t) \;=\; \bigl(k + \mathbf{a}(t)^{\top}\mathbf{\delta}\bigr)\,t \;+\; \bigl(m + \mathbf{a}(t)^{\top}\mathbf{\gamma}\bigr)\qquad\text{(piecewise-linear trend with changepoints)}
$$

$$
s_{i}(t) \;=\; \sum_{n=1}^{N_{i}} \Bigl[\,a_{i,n}\cos\!\left(\tfrac{2\pi n t}{P_{i}}\right) + b_{i,n}\sin\!\left(\tfrac{2\pi n t}{P_{i}}\right)\Bigr]
$$

All coefficients $(k, m, \mathbf{\delta}, \mathbf{\gamma}, a_{i,n}, b_{i,n})$ are found by L-BFGS maximizing a Gaussian likelihood with sparse (Laplace) priors on the changepoint deltas $\mathbf{\delta}$ — this is what gives Prophet robustness to outliers and missing points.

Stored baseline: the coefficient vector plus the seasonal periods $P_i$, number of Fourier terms $N_i$, changepoint locations, and $\sigma_{\text{residual}}$.

**Inference.**

$$
\hat{X}_{t} \;=\; g(t) + \sum_{i} s_{i}(t) + h(t),\qquad
z_{t} \;=\; \frac{X_{t} - \hat{X}_{t}}{\sigma_{\text{residual}}}.
$$

Because inference is a closed-form function of $t$ (no state), Prophet handles **arbitrarily sparse** input without special logic — an important property given that our input series can drop 95% of steps.

### 4. STL + Residual ESD

**Intuition (school example).**
Take the 14-day cafeteria history and do three passes:
1. **Smooth it** with a sliding window — the smooth line is the **trend** $T_t$.
2. **Subtract** the trend. Group what's left by hour-of-day and average each group — that is the **seasonal** $S_t$.
3. What remains after subtracting both is the **residual** $R_t = X_t - T_t - S_t$ — the "surprise" for each time step.

Anomalies are simply **outliers in the residual series**. To decide which residuals are too big, use the **Generalized ESD test** (Rosner 1983): repeatedly compute the studentized deviation of the most extreme residual and compare with a critical value — points exceeding the critical value are flagged.

**Learning math.**
STL (Cleveland 1990) uses two nested LOESS smoothers. LOESS at a point $t_0$ solves a small weighted least-squares problem over the $k$ nearest neighbours:

$$
\min_{a,b}\;\sum_{i=1}^{k} w_{i}\,\bigl(y_{i} - (a + b\,(t_{i}-t_{0}))\bigr)^{2},\qquad
w_{i} \;=\; \text{tricube}\!\left(\frac{|t_{i}-t_{0}|}{h}\right).
$$

The STL outer loop alternates:
- **seasonal smoothing** — smooth $X_t - T_t^{(k)}$ cycle-subseries-wise,
- **trend smoothing** — smooth $X_t - S_t^{(k+1)}$ via LOESS.

After convergence, compute residual standard deviation (MAD-based for robustness):

$$
\sigma_{\text{residual}} \;=\; 1.4826 \cdot \operatorname{median}_{t}\bigl(|R_{t} - \operatorname{median}(R)|\bigr).
$$

Stored baseline: the seasonal component $S_t$ (one period, indexed by $\text{phase} = t \bmod s$), the last trend value $T_N$, a trend slope estimate, and $\sigma_{\text{residual}}$.

**Inference.**

$$
\text{phase} = t \bmod s,\qquad
\hat{X}_{t} = T_{\text{proj}}(t) + S[\text{phase}],\qquad
T_{\text{proj}}(t) = T_{N} + \text{slope}\cdot(t - t_{N}),
$$

$$
R_{t} = X_{t} - \hat{X}_{t},\qquad
z_{t} = \frac{R_{t}}{\sigma_{\text{residual}}}.
$$

Anomaly if $|z_t| > 3$.

### 5. TBATS

**Intuition (school example).**
Holt-Winters with post-it notes only works if there is **one** seasonal cycle. TBATS extends it to **several overlapping cycles** at once — e.g., "within a day" *and* "within a week" — by expressing each season as a sum of sines/cosines (like Prophet) and updating them via the same Kalman-style post-it recursion.

Before fitting, TBATS may apply a **Box-Cox transform** to stabilize variance (helps when the metric grows larger *and* noisier with the level — common for latency):

$$
y^{*}_{t} \;=\; \begin{cases}\dfrac{y_{t}^{\lambda}-1}{\lambda} & \lambda \neq 0 \\ \log y_{t} & \lambda = 0\end{cases}
$$

**Learning math (De Livera, Hyndman, Snyder 2011).**

$$
\begin{aligned}
y^{*}_{t} &= \ell_{t-1} + \varphi\,b_{t-1} + \sum_{i=1}^{T} s^{(i)}_{t - m_{i}} + d_{t} \\
\ell_{t}  &= \ell_{t-1} + \varphi\,b_{t-1} + \alpha\,d_{t} \\
b_{t}     &= (1-\varphi)\,\bar{b} + \varphi\,b_{t-1} + \beta\,d_{t} \\
s^{(i)}_{t} &= \sum_{j=1}^{k_{i}}\Bigl[s_{j,t-1}^{(i)}\cos\lambda_{j}^{(i)} + s_{j,t-1}^{*(i)}\sin\lambda_{j}^{(i)}\Bigr] + \gamma_{i}\,d_{t},
\qquad \lambda_{j}^{(i)} = \frac{2\pi j}{m_{i}} \\
d_{t}     &= \sum_{k=1}^{p}\phi_{k}\,d_{t-k} + \sum_{k=1}^{q}\theta_{k}\,\varepsilon_{t-k} + \varepsilon_{t}
\end{aligned}
$$

Parameters $(\lambda, \alpha, \beta, \varphi, \gamma_i, \phi_k, \theta_k)$ are fit by maximizing the state-space likelihood; model order is selected by AIC across a small grid of candidates.

Stored baseline: Box-Cox $\lambda$, all smoothing constants, per-season Fourier orders $k_i$, the final state vector, and $\sigma_{\text{residual}}$.

**Inference.**
Run one state-space step and invert the Box-Cox transform:

$$
\hat{y}^{*}_{t} \;=\; \ell_{t-1} + \varphi\,b_{t-1} + \sum_{i=1}^{T} s^{(i)}_{t-m_{i}},\qquad
\hat{X}_{t} \;=\; \text{BoxCox}^{-1}(\hat{y}^{*}_{t},\lambda),\qquad
z_{t} \;=\; \frac{X_{t}-\hat{X}_{t}}{\sigma_{\text{residual}}}.
$$

TBATS shines when the series has **multi-seasonality with variance that grows with level** — the hardest case in our input characteristics.

> **Disqualified from implementation.** TBATS multi-model AIC search makes training prohibitively slow for high-frequency data: ~12 min on 20 160 points (14 days at 1-min step) vs ~7 s for Prophet on the same input. The `tbats` Python package also has a compatibility issue with scikit-learn >= 1.8 (`force_all_finite` → `ensure_all_finite`). Prophet covers the multi-seasonal + heteroscedastic case adequately, so TBATS is excluded from the PoC.

## Target E2E Approach

### Design Constraints

1. Learning must tolerate sparse input (possibly 95% missing), short history (down to one point), and multiple seasonality flavors.
2. Inference must return a numeric deviation **or `NaN`** — never a wild guess.
3. Learnt parameters are stored **as a property of the timeseries** — one file per series, re-readable by the inference side.
4. No GPU, target runtime is Python CPU.
5. Library reuse over re-implementation (statsmodels, prophet, sktime).

### Algorithm Selection Rules

A single decision tree (inspired by WatchDog PDF §3.1 "Decision Point 1/2") picks the algorithm at learning time from data characteristics. Note the explicit **"no seasonality → simpler approach"** branch: when ACF shows no seasonal peaks above the threshold, there is no need to fit a heavy model and Holt-Winters (level + trend only, no seasonal term) is sufficient.

```plantuml
@startuml
skinparam activity {
  BackgroundColor #EFEFEF
  BorderColor #555
}
start
:Load series X, step Δt, value_type;
:Compute coverage = present_points / expected_points
  over the provided window;
if (duration < 1 hour\nOR distinct points < 30?) then (yes)
  :status = NO_BASELINE
    (TOO_SHORT);
  stop
endif
:Run seasonality detection
  (ACF at candidate lags: hourly/daily/weekly);
note right
  ACF(k) > 0.7 = strong
  ACF(k) > 0.5 = moderate
end note
if (no seasonal peak\n(max ACF <= 0.5)?) then (yes)
  #LightGreen:**Simpler approach**:
  select Holt-Winters
  without seasonal term
  (level + trend only);
elseif (single seasonal peak\nAND coverage > 70%\nAND duration >= 3·s?) then (yes)
  :Select **SARIMA**
    (Watchdog "Robust");
elseif (multiple seasonal peaks?) then (yes)
  :Select **Prophet**
    (multi-seasonal, decomposable);
elseif (coverage < 70%\nOR duration < 2·s?) then (yes)
  :Select **Prophet**
    (robust to sparsity);
else (otherwise)
  :Select **STL + ESD**
    (non-parametric fallback);
endif
:Fit chosen algorithm;
if (fit diagnostics pass?\n(residuals white-ish, CI finite,\nLjung-Box p > 0.01)) then (yes)
  :Persist baseline YAML;
  stop
else (no)
  :status = NO_BASELINE
    (FIT_FAILED);
  stop
endif
@enduml
```

**Seasonality detection** uses ACF as in WatchDog PDF §2.2.3:

$$
\text{ACF}(k) \;=\; \frac{\sum_{t=1}^{n-k}(X_{t}-\bar{X})(X_{t+k}-\bar{X})}{\sum_{t=1}^{n}(X_{t}-\bar{X})^{2}}.
$$

Compute $\text{ACF}(k)$ at candidate lags (hourly $= 3600/\Delta t$, daily $= 86400/\Delta t$, weekly $= 604800/\Delta t$). Keep lags whose ACF exceeds $0.5$ as **moderate** and $0.7$ as **strong**. Multiple strong lags ⇒ multi-seasonality branch.

### Algorithm Applicability by Series Length

Each algorithm has minimum data requirements and a training window cap that determines how much of the input history it can model. For the **compare/replay** use case (scoring the model against the original series), only the portion within the training window produces meaningful predictions; points outside the window are filled with the seasonal template estimate or left blank.

Let $s$ denote the primary seasonal period in points (e.g. $s = 1440$ for daily at 1-min step), and $n$ the total series length in points.

| Algorithm | Hard minimum | Seasonal minimum | Training window cap | Behavior when $n >$ cap |
|---|---|---|---|---|
| **SARIMA** | 30 points | $2s$ (to compute seasonal template) | $14s$ (ARIMA fit cost is $O(n)$; cap ensures ≥ 2 full weeks for daily period to capture weekday/weekend variation) | Seasonal template computed from full series; ARIMA residual model fitted on last $14s$ points. In-sample predictions available for the training window; pre-window points use seasonal template + global mean (no ARIMA correction). |
| **Holt-Winters** | 30 points | $2s$ (statsmodels requires $\geq 2$ full cycles for seasonal initialization) | None (single-pass $O(n \cdot s)$) | Full series is used. All points have in-sample predictions. |
| **STL + ESD** | 30 points | $2s$ (LOESS seasonal window needs $\geq 2$ cycles) | None ($O(n \cdot k)$ where $k$ is LOESS window) | Full series decomposed. All points have in-sample predictions. |
| **Prophet** | 30 points | None (Fourier terms fit any length) | None ($O(n)$ L-BFGS) | Full series is used. All points have in-sample predictions. |

**Practical examples** (daily seasonality, 1-min step, $s = 1440$):

| Series duration | $n$ | SARIMA coverage | Holt-Winters / STL coverage |
|---|---|---|---|
| 2 days | 2 880 | 100% (below cap) | 100% |
| 7 days | 10 080 | 100% (below cap) | 100% |
| 14 days | 20 160 | 100% (= cap) | 100% |
| 28 days | 40 320 | 50% (last 14 days) | 100% |

For SARIMA, points outside the training window receive a **seasonal-only estimate**: $\hat{X}_t = \bar{X} + S[\,t \bmod s\,]$, where $\bar{X}$ is the global series mean and $S$ is the per-phase seasonal template. This captures the dominant periodic pattern but lacks the ARIMA short-term autocorrelation correction.

### Learning Pipeline

```plantuml
@startuml
skinparam activity {
  BackgroundColor #EFEFEF
  BorderColor #555
}
start
:Input: timeseries CSV
  (header: value_type = absolute|relative);
:Parse & sort by time,
  compute step Δt distribution;
:Resample to uniform grid
  (forward-fill gaps up to 1 step,
   mark long gaps as missing);
:Clean outliers
  (3·MAD rule, known-incident filter);
:Detect seasonality (ACF scan);
:Apply **Algorithm Selection Rules**;
if (NO_BASELINE?) then (yes)
  :Emit baseline YAML with
    status = NO_BASELINE, reason;
  stop
endif
:Fit algorithm;
:Collect fit diagnostics:
  - residual std (MAD-based)
  - Ljung-Box p-value
  - coverage of confidence interval
  - AIC;
:Persist baseline YAML;
stop
@enduml
```

### Baseline Parameter Structure

One YAML per series. Shape is the same across algorithms; the `params` block is algorithm-specific.

```yaml
schema_version: 1
series_id: <free-form, e.g. service.api.latency>
value_type: absolute | relative
step_seconds: 60
trained_on:
  from: 2026-03-28T00:00:00Z
  to:   2026-04-11T00:00:00Z
  points: 20160
  coverage: 0.93
status: OK | NO_BASELINE
no_baseline_reason: null
seasonality:
  detected: [daily, weekly]
  primary_period_seconds: 86400
algorithm: sarima | holt_winters | prophet | stl_esd
residual_std: 12.4
diagnostics:
  ljung_box_pvalue: 0.18
  aic: 1234.5
params:
  # algorithm-specific, e.g. for sarima:
  order: [2, 1, 2]
  seasonal_order: [1, 1, 1, 1440]
  coefficients: [...]
  kalman_state: [...]
```

### Inference Pipeline

```plantuml
@startuml
skinparam activity {
  BackgroundColor #EFEFEF
  BorderColor #555
}
start
:Input:
  - baseline YAML
  - point (t, X_t);
if (status == NO_BASELINE?) then (yes)
  :return { predicted: NaN,
            deviation_pct: NaN,
            reason: NO_BASELINE };
  stop
endif
if (t outside [trained_from − grace,
               trained_to + max_forecast_horizon]?) then (yes)
  :return { predicted: NaN,
            deviation_pct: NaN,
            reason: OUT_OF_WINDOW };
  stop
endif
:Compute X̂_t via algorithm-specific inference
  (Kalman step / post-it update / Fourier eval);
:deviation_pct = 100 · (X_t − X̂_t) / max(|X̂_t|, ε);
:z = (X_t − X̂_t) / residual_std;
:return { predicted: X̂_t,
          deviation_pct,
          z_score: z };
stop
@enduml
```

### When Learning is Impractical

Learning returns `status = NO_BASELINE` and stops in any of these cases:

| Condition | Reason code | Rationale |
| --- | --- | --- |
| Effective history duration < $\max(3\cdot s_{\text{primary}},\,1\text{h})$ | `TOO_SHORT` | Cannot see even three seasonal cycles (WatchDog PDF §3.1 "Data Sufficiency" gate) |
| Coverage < 5% | `TOO_SPARSE` | No fit is stable |
| All values identical (constant series) | `CONSTANT` | Zero variance → deviation ill-defined |
| Fit diagnostics fail (CI infinite, residuals structured, Ljung-Box $p < 0.01$ and $\sigma_{\text{residual}}$ large) | `FIT_FAILED` | The chosen algorithm did not model the series well |
| Number of distinct values < 3 | `DEGENERATE` | Likely a boolean/enum metric in disguise |

In all other cases a baseline YAML is produced and inference can return numeric deviations.

## Sample Time Series

The original prototype generated twelve CSV samples with `generate-samples.py` and a fixed RNG seed of 42. The generator and samples are absent from this checkout. Every sample follows the file format:

```
value_type,<absolute|relative>
time,value
<ISO-8601 UTC timestamp>,<numeric value>
...
```

Coverage matrix — each row maps a sample to the characteristics from [Input timeseries characteristics](../../../plan/step.1.13.anomaly-detection-algorithms-study.md#input-timeseries-characteristics):

| # | File | Nature | Value type | Step | Duration | Seasonality | Notable characteristic |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `api-latency-strong-daily-1min.csv` | RED (latency) | absolute | 1 min | 14 d | strong daily | smooth, ~0.3% outliers |
| 2 | `api-rps-multi-seasonal-1min.csv` | RED (rps) | absolute | 1 min | 14 d | daily + weekly | multi-seasonality, weekend dip |
| 3 | `cpu-moderate-daily-10sec.csv` | USE (cpu) | relative (%) | 10 s | 3 d | moderate daily | noisier, clipped 0–100 |
| 4 | `memory-linear-growth-no-season-1min.csv` | USE (memory) | absolute | 1 min | 14 d | none | slow linear trend, no seasonality |
| 5 | `error-rate-sparse-spikes-1min.csv` | RED (errors) | relative (%) | 1 min | 7 d | none | **~10% coverage** (very sparse) + spikes |
| 6 | `disk-io-weekly-1min.csv` | USE (disk I/O) | absolute | 1 min | 14 d | weekly only | step-function weekday/weekend |
| 7 | `queue-depth-noisy-no-season-1sec.csv` | gauge (queue) | absolute | 1 s | 2 h | none | fine-grain random walk |
| 8 | `db-conn-daily-outliers-1min.csv` | gauge (connections) | absolute | 1 min | 7 d | strong daily | ~0.8% outliers |
| 9 | `saturation-too-short-10sec.csv` | USE (saturation) | relative (%) | 10 s | 30 min | — | intentional `TOO_SHORT` edge case |
| 10 | `network-tput-heteroscedastic-1min.csv` | USE (network) | absolute | 1 min | 14 d | daily + trend | **variance grows with level** (heteroscedastic) |
| 11 | `single-point.csv` | — | absolute | — | 1 point | — | edge case → `TOO_SHORT` |
| 12 | `constant-flat-1min.csv` | — | absolute | 1 min | 2 h | — | edge case → `CONSTANT` |

Characteristic-coverage check (all input requirements are exercised by at least one sample):

| Requirement | Covered by sample(s) |
| --- | --- |
| RED metric | 1, 2, 5 |
| USE metric | 3, 4, 6, 9, 10 |
| Absolute value | 1, 2, 4, 6, 7, 8, 10, 11, 12 |
| Relative value (%) | 3, 5, 9 |
| 1-second step | 7 |
| 10-second step | 3, 9 |
| 1-minute step | 1, 2, 4, 5, 6, 8, 10, 12 |
| Very sparse (≥ 90% missing) | 5 |
| Strong seasonality | 1, 2, 6, 8 |
| Moderate seasonality | 3, 10 |
| No seasonality | 4, 7 |
| Daily seasonality | 1, 2, 3, 8, 10 |
| Weekly seasonality | 2, 6 |
| Multiple seasonalities | 2 |
| Outliers (< 1%) | 1 (0.3%), 2 (0.2%), 3 (0.5%), 8 (0.8%) |
| Short duration (< 1 day) | 7, 9, 11, 12 |
| Full 14-day duration | 1, 2, 4, 6, 10 |
| Single point (minimum) | 11 |

## Module Architecture and Contracts

Implementation: `code/anomaly-detection`. Runtime dependencies: `numpy`, `pandas`, `statsmodels`, `PyYAML`.

```plantuml
@startuml
skinparam packageStyle rectangle
skinparam component {
  BackgroundColor #EFEFEF
  BorderColor #555
}

package "anomaly_detection" {
  component "cli.py" as CLI
  component "io.py" as IO
  component "baseline.py" as BL
  component "preprocessing.py" as PP
  component "seasonality.py" as SEAS
  component "selector.py" as SEL

  package "training" {
    component "base.py\n(Trainer ABC, FitResult)" as T_BASE
    component "sarima.py" as T_SARIMA
    component "holt_winters.py" as T_HW
    component "stl_esd.py" as T_STL
  }

  package "evaluation" {
    component "base.py\n(Evaluator ABC)" as E_BASE
    component "sarima.py" as E_SARIMA
    component "holt_winters.py" as E_HW
    component "stl_esd.py" as E_STL
  }
}

CLI --> IO : read CSV\nwrite CSV
CLI --> BL : load/save YAML
CLI --> PP : resample
CLI --> SEAS : detect
CLI --> SEL : select algorithm
CLI --> T_BASE : create trainer
CLI --> E_BASE : create evaluator

T_SARIMA --|> T_BASE
T_HW --|> T_BASE
T_STL --|> T_BASE

E_SARIMA --|> E_BASE
E_HW --|> E_BASE
E_STL --|> E_BASE

T_BASE ..> BL : FitResult.params\n→ Baseline.params
BL ..> E_BASE : Baseline.params\n→ Evaluator.load()

@enduml
```

**Data flow:** CSV → `io.read_series_csv` → `preprocessing.resample_to_uniform` → `seasonality.detect_seasonality` → `selector.select_algorithm` → `Trainer.fit()` → `FitResult` → `baseline.save_baseline` (YAML). On evaluation: YAML → `baseline.load_baseline` → `Evaluator.load(params)` → `Evaluator.forecast_one(t)` → predicted value + deviation.

### Package Structure

```
anomaly_detection/
├── cli.py              # CLI entry point, verb dispatch
├── baseline_processor.py         # facade API: train() and predict_value()
├── io.py               # CSV read/write
├── baseline.py         # Baseline dataclass, YAML load/save
├── preprocessing.py    # step detection, resample to uniform grid
├── seasonality.py      # ACF-based seasonality detection
├── selector.py         # algorithm selection decision tree
├── errors.py           # NoBaselineError, OutOfWindowError
├── training/           # fit-only, one file per algorithm
│   ├── base.py         #   Trainer ABC, FitResult
│   ├── sarima.py       #   SarimaTrainer
│   ├── holt_winters.py #   HoltWintersTrainer
│   ├── stl_esd.py      #   StlEsdTrainer
│   └── prophet.py      #   ProphetTrainer
└── evaluation/         # forecast-only, one file per algorithm
    ├── base.py         #   Evaluator ABC
    ├── sarima.py       #   SarimaEvaluator
    ├── holt_winters.py #   HoltWintersEvaluator
    ├── stl_esd.py      #   StlEsdEvaluator
    └── prophet.py      #   ProphetEvaluator
```

Training and evaluation are separate packages by design: a training adapter never imports evaluation code and vice-versa. They communicate exclusively through the serializable `params` dict persisted in the baseline YAML.

### Python API

#### Baseline processor (facade)

`baseline_processor.py` provides the high-level facade for use from other Python code. The model store is a directory; each series gets `{series_name}.yaml`.

```python
from anomaly_detection.baseline_processor import train, predict_value

# Train: auto-select algorithm, fit, persist YAML to model store
baseline = train("data/my-series.csv", model_store="models/")
# baseline.algorithm → "sarima", baseline.status → "OK"

# Predict: load stored baseline, return predicted value at time t
result = predict_value("my-series", t, model_store="models/")
# result.predicted → 120.5, result.algorithm → "sarima", result.reason → None
```

| Function | Parameters | Returns |
|---|---|---|
| `train(csv_path, model_store, series_name=None)` | CSV path, store dir, optional name override | `Baseline` (also persisted as YAML) |
| `predict_value(series_name, t, model_store)` | series key, UTC datetime, store dir | `PredictionResult(.predicted, .residual_std, .algorithm, .reason)` |

`predict_value` returns `reason="NO_BASELINE"` if no YAML exists, or `reason="FORECAST_NAN"` if the model produces a non-finite value.

#### Low-level API

**Training** — create a trainer, call `fit`, get a `FitResult`:

```python
from anomaly_detection import training as training_pkg
from anomaly_detection.seasonality import detect_seasonality

trainer = training_pkg.create("sarima")          # or "holt_winters", "stl_esd"
seasonality = detect_seasonality(series, step_seconds)
fit = trainer.fit(series, seasonality, step_seconds)
# fit.params    → dict (serializable to YAML)
# fit.residual_std → float
# fit.aic       → float | None
```

`Trainer.fit(series, seasonality, step_seconds) → FitResult`

| Parameter | Type | Description |
|---|---|---|
| `series` | `pd.Series` (DatetimeIndex, UTC) | Uniform-grid time series |
| `seasonality` | `SeasonalityProfile` | Result of `detect_seasonality` |
| `step_seconds` | `int` | Grid step in seconds |
| **Returns** | `FitResult` | `.params`, `.residual_std`, `.aic`, `.ljung_box_pvalue` |

**Evaluation** — create an evaluator, load params, forecast:

```python
from anomaly_detection import evaluation as evaluation_pkg

evaluator = evaluation_pkg.create("sarima")
evaluator.load(baseline.params, baseline.step_seconds)
predicted = evaluator.forecast_one(t)              # single datetime → float
series    = evaluator.forecast_range(start, end, step_seconds)  # → pd.Series
```

`Evaluator.forecast_one(t) → float`

| Parameter | Type | Description |
|---|---|---|
| `t` | `datetime` (UTC) | Timestamp to predict |
| **Returns** | `float` | Predicted value (NaN if unreliable) |

`Evaluator.forecast_range(start, end, step_seconds) → pd.Series`

| Parameter | Type | Description |
|---|---|---|
| `start` | `datetime` (UTC) | Range start (inclusive) |
| `end` | `datetime` (UTC) | Range end (inclusive) |
| `step_seconds` | `int` | Output grid step |
| **Returns** | `pd.Series` (DatetimeIndex) | Predicted values |

### CSV Contract

**Input CSV** (time series):

```
value_type,<absolute|relative>
time,value
2026-03-28T00:00:00Z,100.5
2026-03-28T00:01:00Z,98.2
...
```

- Line 1: `value_type,absolute` or `value_type,relative`
- Line 2: header `time,value`
- Lines 3+: ISO-8601 UTC timestamp, float value
- Timestamps need not be sorted; duplicates are collapsed to their mean

**Output CSV** (compare / predict):

```
time,source,holt_winters,sarima,stl_esd
2026-03-28T00:00:00Z,100.500000,100.595876,100.848457,105.026045
...
```

- Column `source` contains the original values (empty for `predict`)
- One column per algorithm, named by algorithm key
- Empty cell = no prediction available (e.g. NaN, before training window)

**Naming convention:** `{series-id}-{algorithm}.yaml` for auto-generated baselines, `{series-id}-compared.csv` / `{series-id}-predicted.csv` suggested for outputs.

### Baseline YAML Contract

One YAML per series per algorithm. Shape is uniform across algorithms; the `params` block is algorithm-specific.

```yaml
schema_version: 1
series_id: api-latency-strong-daily-1min
value_type: absolute
step_seconds: 60
trained_on:
  from: '2026-03-28T00:00:00Z'
  to:   '2026-04-10T23:59:00Z'
  points: 20160
  coverage: 1.0
status: OK                           # OK | NO_BASELINE
no_baseline_reason: null             # TOO_SHORT | CONSTANT | TOO_SPARSE | FIT_FAILED | DEGENERATE
seasonality:
  detected: [daily]
  primary_period_seconds: 86400
algorithm: sarima                    # sarima | holt_winters | stl_esd
residual_std: 9.455
training_time_seconds: 4.134
diagnostics:
  ljung_box_pvalue: 0.210
  aic: 147669.32
params:
  # algorithm-specific — see per-algorithm sections below
```

**Algorithm-specific `params`:**

| Algorithm | Key fields in `params` |
|---|---|
| `sarima` | `order`, `period`, `seasonal_template`, `coefficients`, `warmup_deseason`, `in_sample_predicted`, `in_sample_start_epoch`, `last_epoch`, `last_phase`, `step_seconds`, `residual_std` |
| `holt_winters` | `alpha`, `beta`, `gamma`, `level`, `trend`, `seasonal_period`, `seasonal_state`, `in_sample_predicted`, `in_sample_start_epoch`, `start_epoch`, `last_epoch`, `step_seconds` |
| `stl_esd` | `trend_last`, `trend_slope`, `seasonal_template`, `period`, `residual_std`, `global_mean`, `last_epoch`, `step_seconds` |
| `prophet` | `growth`, `changepoints`, `k`, `m_param`, `delta`, `trend_t_scale`, `trend_start`, `seasonalities`, `in_sample_predicted`, `in_sample_start_epoch`, `last_epoch`, `step_seconds`, `residual_std` |

### CLI Contract

Entry point: `anomaly-detection <verb> [options]` (or `python -m anomaly_detection.cli <verb> [options]`).

| Verb | Input | Output | Description |
|---|---|---|---|
| `train` | `--input CSV --algorithm NAME --output YAML` | YAML | Fit one algorithm, save baseline |
| `train-auto` | `--input CSV --output YAML` | YAML | Auto-select algorithm, fit, save |
| `train-all` | `--input CSV --output-prefix PREFIX` | `PREFIX.{algo}.yaml` per algorithm | Fit all algorithms |
| `compare` | `--input CSV --baseline YAML [YAML...]  --output CSV` | CSV (`time,source,algo...`) | Replay baselines over input window |
| `predict` | `--baseline YAML [YAML...] --seconds N --output CSV` | CSV (`time,source,algo...`) | Forecast N seconds ahead |
| `train-all-and-compare` | `--input CSV --output CSV` | CSV + `{series}-{algo}.yaml` per algorithm | Train all + compare in one step |
| `train-all-and-predict` | `--input CSV --seconds N --output CSV` | CSV + `{series}-{algo}.yaml` per algorithm | Train all + predict in one step |
| `evaluate` | `--baseline YAML --time ISO --value N` | JSON to stdout | Score single point against baseline |
| `bp-train` | `--input CSV --model-store DIR` | YAML in model store | Baseline processor: auto-train and store |
| `bp-predict` | `--series-name NAME --time ISO --model-store DIR` | JSON to stdout | Baseline processor: predict from stored baseline |

`evaluate` / `bp-predict` JSON output:

```json
{
  "predicted": 120.2,
  "deviation_pct": 2.66,
  "z_score": 0.71,
  "reason": null
}
```

`reason` is `null` on success. On failure: `NO_BASELINE`, `OUT_OF_WINDOW`, `FORECAST_NAN`, or the training reason (`TOO_SHORT`, `CONSTANT`, `TOO_SPARSE`, `FIT_FAILED`, `DEGENERATE`).
