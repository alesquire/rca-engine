# Prophet — A Step-by-Step Tutorial

Parent document: [anomaly-detection.md](anomaly-detection.md) § 3. Prophet.

This tutorial explains **what Prophet does, how it learns, and how it predicts** — with worked examples for every concept. Math is not simplified; it is explained.

<!-- TOC -->
* [Prophet — A Step-by-Step Tutorial](#prophet--a-step-by-step-tutorial)
  * [The problem Prophet solves](#the-problem-prophet-solves)
  * [The core idea: decompose into named pieces](#the-core-idea-decompose-into-named-pieces)
  * [Component 1 — Trend g(t): the growth line](#component-1--trend-gt-the-growth-line)
    * [Simple linear trend](#simple-linear-trend)
    * [Piecewise-linear trend with changepoints](#piecewise-linear-trend-with-changepoints)
    * [Worked example: trend with one changepoint](#worked-example-trend-with-one-changepoint)
  * [Component 2 — Seasonality s(t): Fourier waves](#component-2--seasonality-st-fourier-waves)
    * [Why sines and cosines?](#why-sines-and-cosines)
    * [Fourier series for periodicity](#fourier-series-for-periodicity)
    * [Stacking multiple seasonalities](#stacking-multiple-seasonalities)
    * [Fourier order: how many waves?](#fourier-order-how-many-waves)
  * [Putting it together: the full model](#putting-it-together-the-full-model)
  * [How parameters shape the prediction](#how-parameters-shape-the-prediction)
    * [Effect of number of changepoints](#effect-of-number-of-changepoints)
    * [Effect of Fourier order](#effect-of-fourier-order)
    * [Effect of changepoint prior scale](#effect-of-changepoint-prior-scale)
    * [Parameter cheat sheet](#parameter-cheat-sheet)
  * [Learning — how are parameters found?](#learning--how-are-parameters-found)
    * [What "learning" means for Prophet](#what-learning-means-for-prophet)
    * [The likelihood function](#the-likelihood-function)
    * [Sparse prior on changepoints](#sparse-prior-on-changepoints)
    * [Optimization (L-BFGS)](#optimization-l-bfgs)
    * [What gets stored after learning](#what-gets-stored-after-learning)
  * [Inference — predicting one value](#inference--predicting-one-value)
    * [Closed-form evaluation](#closed-form-evaluation)
    * [Worked example](#worked-example)
    * [Why Prophet handles sparse data](#why-prophet-handles-sparse-data)
  * [Anomaly scoring](#anomaly-scoring)
  * [Limitations and when Prophet is not the right choice](#limitations-and-when-prophet-is-not-the-right-choice)
<!-- TOC -->

---

## The problem Prophet solves

You have a metric with **multiple seasonal patterns** (e.g., daily + weekly) or **sparse, irregular measurements** (some minutes have data, most don't). Classical time-domain models like SARIMA and Holt-Winters struggle here:
- SARIMA supports only one seasonal period $s$
- Both assume roughly evenly-spaced data

Prophet treats time as a **continuous variable** and models seasonality with **Fourier series** — trigonometric functions that don't care about gaps.

```mermaid
xychart-beta
    title "Metric with daily + weekly seasonality"
    x-axis ["Mon 0h", "Mon 12h", "Tue 0h", "Tue 12h", "Wed 0h", "Wed 12h", "Thu 0h", "Thu 12h", "Fri 0h", "Fri 12h", "Sat 0h", "Sat 12h", "Sun 0h", "Sun 12h"]
    y-axis "requests/sec" 0 --> 200
    line [40, 150, 45, 160, 42, 155, 48, 165, 50, 170, 20, 60, 15, 50]
```

Two patterns overlap: (1) daily — low at night, high at noon, (2) weekly — weekdays are busy, weekends are quiet. SARIMA can model one of these. Prophet models both simultaneously.

---

## The core idea: decompose into named pieces

Prophet writes the value at time $t$ as a sum of interpretable components:

$$
y(t) = g(t) + s(t) + \varepsilon_t
$$

| Component | Name | What it captures |
|-----------|------|-----------------|
| $g(t)$ | Trend | Long-term growth or decline, with possible bends (changepoints) |
| $s(t)$ | Seasonality | Repeating patterns — one or more, stacked |
| $\varepsilon_t$ | Noise | Random variation that no model can predict |

Each component is a simple mathematical function of $t$. The model finds the best coefficients for each function. That's it — no hidden state, no recursive updates, no Kalman filter.

---

## Component 1 — Trend g(t): the growth line

### Simple linear trend

The simplest trend is a straight line:

$$
g(t) = k \cdot t + m
$$

| Symbol | Meaning | Example |
|--------|---------|---------|
| $k$ | Slope — how fast the metric grows per unit time | $k = 0.5$ means +0.5 ms per minute |
| $m$ | Intercept — baseline value at $t = 0$ | $m = 100$ ms |

At $t = 60$ min: $g(60) = 0.5 \times 60 + 100 = 130$ ms.

### Piecewise-linear trend with changepoints

Real metrics don't grow at a constant rate. After a deployment, the trend may change. Prophet allows the slope to **bend** at specific times called **changepoints**.

$$
g(t) = \bigl(k + \mathbf{a}(t)^{\top} \mathbf{\delta}\bigr) \cdot t + \bigl(m + \mathbf{a}(t)^{\top} \mathbf{\gamma}\bigr)
$$

| Symbol | Meaning |
|--------|---------|
| $k$ | Base slope |
| $\mathbf{\delta}$ | Vector of slope adjustments at each changepoint |
| $\mathbf{a}(t)$ | Indicator vector: $a_j(t) = 1$ if $t \geq t_j$ (changepoint $j$ is active), else 0 |
| $\mathbf{\gamma}$ | Offset adjustments to keep the line continuous |

**In plain words:** the slope starts at $k$. At each changepoint $t_j$, the slope changes by $\delta_j$. So after the first changepoint, the slope is $k + \delta_1$. After the second, $k + \delta_1 + \delta_2$. And so on.

### Worked example: trend with one changepoint

$k = 2$ (initial slope), $m = 100$ (intercept), one changepoint at $t = 5$ with $\delta_1 = -1.5$.

| $t$ | Active changepoints | Effective slope | $g(t)$ |
|-----|---------------------|-----------------|--------|
| 0 | none | 2.0 | 100 |
| 2 | none | 2.0 | 104 |
| 4 | none | 2.0 | 108 |
| 5 | $t_1$ | 0.5 | 110 |
| 7 | $t_1$ | 0.5 | 111 |
| 10 | $t_1$ | 0.5 | 112.5 |

```mermaid
xychart-beta
    title "Piecewise-linear trend: slope changes at t=5"
    x-axis ["t0", "t1", "t2", "t3", "t4", "t5", "t6", "t7", "t8", "t9", "t10"]
    y-axis "g(t)" 95 --> 115
    line [100, 102, 104, 106, 108, 110, 110, 111, 111, 112, 112]
```

Before $t = 5$: steep climb (slope = 2). After $t = 5$: nearly flat (slope = 0.5). The line bends but stays **continuous** — no jump at the changepoint.

---

## Component 2 — Seasonality s(t): Fourier waves

### Why sines and cosines?

Any repeating pattern — no matter how complex — can be approximated by adding together sine and cosine waves of different frequencies. This is the **Fourier series** idea.

A single sine wave:

```mermaid
xychart-beta
    title "A single sine wave: sin(2*pi*t/24) - repeats every 24 hours"
    x-axis ["0h", "3h", "6h", "9h", "12h", "15h", "18h", "21h", "24h"]
    y-axis "amplitude" -12 --> 12
    line [0, 7, 10, 7, 0, -7, -10, -7, 0]
```

This captures "peak at 6 h, dip at 18 h". But real daily patterns are not perfect sine waves — the noon peak may be sharper, the night dip flatter. Solution: **add more waves**.

### Fourier series for periodicity

For a seasonal component with period $P$ (in days: $P = 1$ for daily, $P = 7$ for weekly):

$$
s(t) = \sum_{n=1}^{N} \left[ a_n \cos\!\left(\frac{2\pi n t}{P}\right) + b_n \sin\!\left(\frac{2\pi n t}{P}\right) \right]
$$

| Symbol | Meaning |
|--------|---------|
| $P$ | Period in days (1 for daily, 7 for weekly) |
| $N$ | Fourier order — how many wave pairs to use |
| $a_n, b_n$ | Amplitudes — learned from data |
| $n$ | Harmonic number: $n=1$ is the fundamental frequency, $n=2$ is twice as fast, etc. |

**Worked example: two harmonics for daily seasonality** ($P = 1$ day, $N = 2$).

Suppose $a_1 = -20$, $b_1 = 0$, $a_2 = 5$, $b_2 = 0$.

At noon ($t = 0.5$ day):

$$
s(0.5) = -20 \cos(2\pi \cdot 0.5) + 0 + 5 \cos(4\pi \cdot 0.5) + 0 = -20 \times (-1) + 5 \times 1 = 25
$$

At midnight ($t = 0$):

$$
s(0) = -20 \cos(0) + 5 \cos(0) = -20 + 5 = -15
$$

The seasonal component adds +25 at noon, -15 at midnight — a daily pattern.

### Stacking multiple seasonalities

Prophet's key advantage: **just add more Fourier series** for each period.

$$
s(t) = s_{\text{daily}}(t) + s_{\text{weekly}}(t)
$$

$$
s_{\text{daily}}(t) = \sum_{n=1}^{10} \left[ a_n \cos\!\left(\frac{2\pi n t}{1}\right) + b_n \sin\!\left(\frac{2\pi n t}{1}\right) \right]
$$

$$
s_{\text{weekly}}(t) = \sum_{n=1}^{4} \left[ c_n \cos\!\left(\frac{2\pi n t}{7}\right) + d_n \sin\!\left(\frac{2\pi n t}{7}\right) \right]
$$

Total Fourier coefficients: $(10 + 4) \times 2 = 28$. Each pair (a,b) or (c,d) is an independent parameter found during learning.

```mermaid
xychart-beta
    title "Stacked seasonality: daily + weekly"
    x-axis ["Mon 0h", "Mon 12h", "Tue 0h", "Tue 12h", "Wed 0h", "Wed 12h", "Thu 0h", "Thu 12h", "Fri 0h", "Fri 12h", "Sat 0h", "Sat 12h", "Sun 0h", "Sun 12h"]
    y-axis "seasonal component" -60 --> 80
    line "daily only" [  -30, 50, -30, 50, -30, 50, -30, 50, -30, 50, -30, 50, -30, 50]
    line "daily + weekly" [-30, 50, -25, 55, -20, 60, -15, 65, -10, 70, -50, 20, -55, 15]
```

Daily-only (blue) repeats identically every day. Daily + weekly (orange) adds a workweek boost that fades into a weekend dip.

### Fourier order: how many waves?

| Fourier order $N$ | Effect |
|-------------------|--------|
| 1–2 | Very smooth seasonal shape (gentle sine wave). May miss sharp peaks. |
| 5–10 | Captures most real shapes (sharp noon peaks, flat night periods). Default for daily. |
| 15–20 | Very detailed. Risks overfitting noise. |

```mermaid
xychart-beta
    title "Fourier order effect on daily pattern reconstruction"
    x-axis ["0h", "3h", "6h", "9h", "12h", "15h", "18h", "21h"]
    y-axis "seasonal" -40 --> 60
    line "N=1 (smooth)" [-20, -10, 10, 20, 20, 10, -10, -20]
    line "N=5 (detailed)" [-25, -20, 0, 30, 50, 30, -15, -25]
    line "N=15 (overfitted)" [-24, -22, -2, 32, 48, 33, -13, -27]
```

$N = 1$ makes a gentle wave. $N = 5$ captures the sharp noon peak. $N = 15$ is almost identical to $N = 5$ here — but on noisier data it would start fitting the noise.

---

## Putting it together: the full model

$$
y(t) = \underbrace{\bigl(k + \mathbf{a}(t)^{\top}\mathbf{\delta}\bigr)\,t + \bigl(m + \mathbf{a}(t)^{\top}\mathbf{\gamma}\bigr)}_{\text{piecewise-linear trend}} + \underbrace{\sum_{i}\sum_{n=1}^{N_i}\left[a_{i,n}\cos\!\left(\tfrac{2\pi n t}{P_i}\right) + b_{i,n}\sin\!\left(\tfrac{2\pi n t}{P_i}\right)\right]}_{\text{stacked Fourier seasonalities}} + \varepsilon_t
$$

This is a **closed-form function of $t$** — plug in any time, get a prediction. No recursion, no state, no previous values needed.

```mermaid
xychart-beta
    title "Full Prophet decomposition"
    x-axis ["D1 0h", "D1 6h", "D1 12h", "D1 18h", "D2 0h", "D2 6h", "D2 12h", "D2 18h", "D3 0h", "D3 6h", "D3 12h", "D3 18h"]
    y-axis "value" 40 --> 200
    line "trend g(t)" [100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111]
    line "trend + seasonality" [65, 121, 162, 83, 69, 125, 166, 87, 73, 129, 170, 91]
    line "actual (with noise)" [68, 118, 158, 87, 72, 128, 170, 84, 70, 133, 165, 94]
```

The trend (flat-ish) rises slowly. The seasonal component creates the daily wave. The actual data scatters around the prediction — that scatter is $\varepsilon_t$.

---

## How parameters shape the prediction

### Effect of number of changepoints

More changepoints = more flexible trend. Fewer = smoother trend.

```mermaid
xychart-beta
    title "Trend flexibility: 0 vs 2 vs 10 changepoints"
    x-axis ["t1", "t2", "t3", "t4", "t5", "t6", "t7", "t8", "t9", "t10", "t11", "t12"]
    y-axis "trend" 90 --> 140
    line "0 changepoints" [100, 103, 107, 110, 113, 117, 120, 123, 127, 130, 133, 137]
    line "2 changepoints" [100, 105, 110, 115, 117, 118, 119, 120, 125, 130, 135, 140]
    line "10 changepoints" [100, 108, 107, 116, 114, 118, 116, 121, 123, 131, 128, 138]
```

0 changepoints: straight line, misses bends. 2 changepoints: captures two major trend shifts. 10 changepoints: follows noise in the trend.

### Effect of Fourier order

Already shown above. Lower $N$ = smoother seasonal shape. Higher $N$ = more detailed but risk of overfitting.

### Effect of changepoint prior scale

Prophet uses a **Laplace prior** on the changepoint deltas $\delta_j$ to control flexibility. The prior scale $\tau$ (default: 0.05) determines how large the slope changes are allowed to be.

| $\tau$ value | Effect |
|-------------|--------|
| 0.001 | Very rigid — changepoints are essentially inactive, trend is nearly linear |
| 0.05 | Default — allows moderate bends |
| 0.5 | Very flexible — trend can bend sharply |

**Think of it as:** $\tau$ is a "budget" for bending. Small $\tau$ = tight budget, trend stays straight. Large $\tau$ = generous budget, trend tracks every wiggle.

### Parameter cheat sheet

| Question | Parameter | Typical choice |
|----------|-----------|---------------|
| How many trend bends are allowed? | `n_changepoints` | 25 (default), distributed evenly over first 80% of data |
| How sharp can trend bends be? | `changepoint_prior_scale` ($\tau$) | 0.05 (default); increase if trend clearly non-linear |
| How detailed is the daily shape? | Daily Fourier order $N$ | 10 (default in our module) |
| How detailed is the weekly shape? | Weekly Fourier order $N$ | 4 (typically enough for 5+2 pattern) |
| How detailed is the hourly shape? | Hourly Fourier order $N$ | 4 |

---

## Learning — how are parameters found?

### What "learning" means for Prophet

Given the model structure, learning finds the numeric values of:

| Parameters | Count | Description |
|------------|-------|-------------|
| $k, m$ | 2 | Base trend slope and intercept |
| $\delta_j$ | $J$ (number of changepoints) | Slope adjustments |
| $a_{i,n}, b_{i,n}$ | $2 \sum_i N_i$ | Fourier coefficients for all seasonalities |
| $\sigma_\varepsilon$ | 1 | Residual noise level |

For a typical model with 25 changepoints, daily ($N = 10$) and weekly ($N = 4$) seasonality: $2 + 25 + 2 \times (10 + 4) = 55$ parameters.

### The likelihood function

Prophet maximizes a Gaussian likelihood — same idea as SARIMA:

$$
\log \mathcal{L} = -\frac{n}{2}\log(2\pi\sigma^2) - \frac{1}{2\sigma^2}\sum_{t=1}^{n}\bigl(y_t - \hat{y}(t)\bigr)^2
$$

where $\hat{y}(t) = g(t) + s(t)$ is the prediction.

**In plain words:** find coefficients that make the predictions as close as possible to the actual values (minimize squared errors), and estimate the noise level.

### Sparse prior on changepoints

To prevent overfitting, Prophet adds a **Laplace (double-exponential) prior** on the changepoint deltas:

$$
\delta_j \sim \text{Laplace}(0, \tau)
$$

$$
p(\delta_j) = \frac{1}{2\tau}\exp\!\left(-\frac{|\delta_j|}{\tau}\right)
$$

This penalizes large slope changes. Most $\delta_j$ will be driven toward zero during optimization — so most changepoints are effectively "turned off." Only a few that genuinely improve the fit survive.

**Analogy.** You have 25 potential bend points on a ruler. The prior says: "bending is expensive — only bend where it really helps." After optimization, maybe 3–5 changepoints have non-negligible $\delta$, and the rest are practically zero.

### Optimization (L-BFGS)

The total objective is:

$$
\text{maximize}\quad \log \mathcal{L} + \sum_j \log p(\delta_j)
$$

This is a smooth, differentiable function. Prophet uses L-BFGS (Limited-memory BFGS) — a gradient-based optimizer that converges in tens of iterations.

```plantuml
@startuml
skinparam activity {
  BackgroundColor #EFEFEF
  BorderColor #555
}
title Prophet Learning Flow
start
:Input: time series (t, y) pairs;
:Place changepoint candidates
  evenly over first 80% of data;
:Build feature matrix X:
  - trend features (t, changepoint indicators)
  - Fourier features (sin/cos for each seasonality);
:Initialize all coefficients ~ 0;
repeat
  :Compute predictions
   y_hat = g(t) + s(t);
  :Compute log-likelihood
   + Laplace prior on deltas;
  :L-BFGS gradient step;
repeat while (not converged?) is (yes)
-> no;
:Store coefficients, changepoints,
  seasonal periods, sigma_residual;
stop
@enduml
```

**Typical training time:** seconds on 20 000 points (14 days at 1-min step). Comparable to SARIMA, much faster than TBATS.

### What gets stored after learning

| Stored value | Purpose |
|---|---|
| $k, m$ | Base trend parameters |
| $\delta_j$ for each changepoint | Slope adjustments |
| Changepoint locations $t_j$ | Where the bends are |
| $a_{i,n}, b_{i,n}$ for each seasonality | Fourier coefficients |
| Seasonal periods $P_i$ and orders $N_i$ | Seasonality structure |
| $\sigma_\varepsilon$ | Residual standard deviation |
| In-sample predicted values | For replaying predictions over training window |
| Trend scale factors | Internal normalization for numerical stability |

---

## Inference — predicting one value

### Closed-form evaluation

Given a time $t$ (any time — past, present, or future):

$$
\hat{y}(t) = g(t) + s(t)
$$

where:

$$
g(t) = \bigl(k + \sum_{j: t_j \leq t} \delta_j\bigr) \cdot t + \bigl(m + \text{offset}\bigr)
$$

$$
s(t) = \sum_{\text{daily}} + \sum_{\text{weekly}} = \sum_{n} a_n \cos\!\left(\frac{2\pi n t}{1}\right) + b_n \sin\!\left(\frac{2\pi n t}{1}\right) + \sum_{n} c_n \cos\!\left(\frac{2\pi n t}{7}\right) + d_n \sin\!\left(\frac{2\pi n t}{7}\right)
$$

This is a **pure function of $t$** — no previous values, no state. Just plug in the time and evaluate some sines, cosines, and a linear function.

**Computational cost:** O(K) where K = total Fourier terms (typically 20–50). Sub-millisecond.

### Worked example

Model: $k = 0.5$, $m = 100$, one changepoint at $t = 5$ with $\delta_1 = -0.3$.
Daily seasonality ($P = 1$, $N = 1$): $a_1 = -30$, $b_1 = 0$.

**Predict at $t = 3.5$ (noon on day 3, before changepoint at day 5):**

Trend: $g(3.5) = 0.5 \times 3.5 + 100 = 101.75$

Seasonality: $s(3.5) = -30 \cos(2\pi \times 3.5) + 0 = -30 \cos(7\pi) = -30 \times (-1) = +30$

Prediction: $\hat{y}(3.5) = 101.75 + 30 = 131.75$

**Predict at $t = 7.5$ (noon on day 7, after changepoint):**

Trend: $g(7.5) = (0.5 + (-0.3)) \times 7.5 + 100 + \gamma_1 = 0.2 \times 7.5 + 100 + 1.5 = 103.0$

*(The offset $\gamma_1 = -\delta_1 \times t_1 = 0.3 \times 5 = 1.5$ keeps the line continuous.)*

Seasonality: $s(7.5) = -30 \cos(2\pi \times 7.5) = -30 \times (-1) = +30$

Prediction: $\hat{y}(7.5) = 103.0 + 30 = 133.0$

Notice: after the changepoint, the trend slowed down (slope 0.2 instead of 0.5), but the seasonal component is unchanged.

### Why Prophet handles sparse data

Because inference is a closed-form function of $t$:
- **No step assumption.** SARIMA needs $X_{t-1}$. Prophet doesn't.
- **No gap interpolation.** Missing values are simply absent from the training set. The Fourier features are evaluated at whatever times are present.
- **Any future time.** Predictions at arbitrary times — no need to forecast step by step.

This is why Prophet is selected when coverage < 70% (see [anomaly-detection.md § Algorithm Selection Rules](anomaly-detection.md#algorithm-selection-rules)).

---

## Anomaly scoring

Same framework as all models:

$$
z_t = \frac{y_t - \hat{y}(t)}{\sigma_\varepsilon}
$$

```mermaid
xychart-beta
    title "Prophet anomaly detection: multi-seasonal prediction"
    x-axis ["Mon 0h", "Mon 12h", "Tue 0h", "Tue 12h", "Wed 0h", "Wed 12h", "Thu 0h", "Thu 12h"]
    y-axis "requests/sec" 0 --> 220
    line "predicted" [40, 150, 45, 160, 42, 155, 48, 165]
    line "+3 sigma" [60, 170, 65, 180, 62, 175, 68, 185]
    line "-3 sigma" [20, 130, 25, 140, 22, 135, 28, 145]
    line "actual" [38, 148, 43, 210, 44, 158, 46, 163]
```

Tue 12h: actual = 210, predicted = 160, $\sigma = 7$. $z = (210 - 160) / 7 = 7.1$ — anomaly.

| $\lvert z_t \rvert$ | Interpretation |
|----------|---------------|
| < 2 | Normal |
| 2-3 | Elevated |
| > 3 | Anomaly |

---

## Limitations and when Prophet is not the right choice

| Limitation | Why it matters | Better alternative |
|---|---|---|
| **No residual autocorrelation** | Like Holt-Winters, Prophet treats residuals as independent. Short-term patterns in the noise are missed. | SARIMA (AR/MA terms model noise structure) |
| **Heavier than Holt-Winters** | L-BFGS optimization with 50+ parameters takes seconds, not milliseconds. No online update. | Holt-Winters (O(1) update) |
| **Changepoint detection is retrospective** | Changepoints are placed on training data. Prophet cannot detect a changepoint at inference time. | Online Holt-Winters (adapts via smoothing) |
| **Fourier seasonality is rigid** | The seasonal shape is fixed after training. If the pattern changes (e.g., new work schedule), re-training is needed. | Holt-Winters ($\gamma$ adapts seasonality online) |
| **Overkill for simple series** | If there's no seasonality or a single simple cycle, Prophet's Fourier machinery adds complexity with no benefit. | Holt-Winters or SARIMA |

**When Prophet is the best choice:**
- **Multiple seasonal patterns** — daily + weekly, or daily + hourly. The Fourier stacking handles this natively.
- **Sparse or irregular data** — coverage below 70%. Closed-form evaluation handles gaps without interpolation.
- **Trend changepoints** — the piecewise-linear trend with Laplace prior adapts to structural shifts.
