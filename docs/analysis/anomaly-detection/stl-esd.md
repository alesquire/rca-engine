# STL + Residual ESD — A Step-by-Step Tutorial

Parent document: [anomaly-detection.md](anomaly-detection.md) § 4. STL + Residual ESD.

This tutorial explains **what STL + ESD does, how it learns, and how it detects anomalies** — with worked examples for every concept. Math is not simplified; it is explained.

<!-- TOC -->
* [STL + Residual ESD — A Step-by-Step Tutorial](#stl--residual-esd--a-step-by-step-tutorial)
  * [The problem STL + ESD solves](#the-problem-stl--esd-solves)
  * [The core idea: decompose then test residuals](#the-core-idea-decompose-then-test-residuals)
  * [Step 1 — STL decomposition: Trend + Seasonal + Residual](#step-1--stl-decomposition-trend--seasonal--residual)
    * [What is LOESS?](#what-is-loess)
    * [LOESS worked example](#loess-worked-example)
    * [The STL algorithm](#the-stl-algorithm)
    * [STL decomposition visual](#stl-decomposition-visual)
  * [Step 2 — Anomaly detection in residuals: the Generalized ESD test](#step-2--anomaly-detection-in-residuals-the-generalized-esd-test)
    * [Why not just use a threshold?](#why-not-just-use-a-threshold)
    * [How Generalized ESD works](#how-generalized-esd-works)
    * [ESD worked example](#esd-worked-example)
  * [How parameters shape the model](#how-parameters-shape-the-model)
    * [Effect of seasonal period (s)](#effect-of-seasonal-period-s)
    * [Effect of LOESS window size](#effect-of-loess-window-size)
    * [Effect of robustness iterations](#effect-of-robustness-iterations)
    * [Parameter cheat sheet](#parameter-cheat-sheet)
  * [Learning — what gets computed and stored](#learning--what-gets-computed-and-stored)
    * [The STL fitting process](#the-stl-fitting-process)
    * [Residual standard deviation (robust)](#residual-standard-deviation-robust)
    * [What gets stored after learning](#what-gets-stored-after-learning)
  * [Inference — predicting one value](#inference--predicting-one-value)
    * [Phase lookup](#phase-lookup)
    * [Trend projection](#trend-projection)
    * [Worked example](#worked-example)
  * [Anomaly scoring](#anomaly-scoring)
  * [Comparing STL + ESD to the other models](#comparing-stl--esd-to-the-other-models)
  * [Limitations and when STL + ESD is not the right choice](#limitations-and-when-stl--esd-is-not-the-right-choice)
<!-- TOC -->

---

## The problem STL + ESD solves

You have a time series and want to find anomalies. But you don't want to assume a specific model (AR, MA, Fourier, etc.) — you just want to **peel away the obvious patterns** (trend + seasonality) and see what's left. If what's left is too big — it's an anomaly.

STL + ESD is the **non-parametric** approach in our toolkit. It makes no assumption about the mathematical form of the trend or seasonal pattern. It just looks at the data.

```mermaid
xychart-beta
    title "API latency: trend + daily pattern + one anomalous spike"
    x-axis ["D1 0h", "D1 6h", "D1 12h", "D1 18h", "D2 0h", "D2 6h", "D2 12h", "D2 18h", "D3 0h", "D3 6h", "D3 12h", "D3 18h"]
    y-axis "latency (ms)" 40 --> 220
    line [55, 60, 145, 80, 60, 65, 150, 85, 65, 70, 210, 92]
```

Day 3 at noon: 210 ms instead of the expected ~155 ms. Is this an anomaly? STL + ESD will (1) extract the daily pattern, (2) remove the upward trend, (3) test the residual at that point.

---

## The core idea: decompose then test residuals

STL + ESD works in two stages:

$$
X_t = T_t + S_t + R_t
$$

| Component | Name | How it's found | Purpose |
|-----------|------|----------------|---------|
| $T_t$ | Trend | LOESS smoothing | Slow-moving baseline |
| $S_t$ | Seasonal | LOESS on cycle-subseries | Repeating periodic shape |
| $R_t$ | Residual | $R_t = X_t - T_t - S_t$ | Everything left over — anomalies hide here |

Stage 1 (**STL**): decompose the series into $T + S + R$.
Stage 2 (**ESD**): test the residuals $R_t$ for outliers.

---

## Step 1 — STL decomposition: Trend + Seasonal + Residual

### What is LOESS?

LOESS (LOcally Estimated Scatterplot Smoothing) is the heart of STL. It is a way to draw a smooth curve through noisy data **without assuming any global shape** (not a straight line, not a polynomial — just "locally smooth").

**Idea.** To estimate the smooth value at time $t_0$:
1. Find the $k$ nearest data points to $t_0$
2. Give higher weight to closer points (using a tricube weight function)
3. Fit a local straight line (weighted least squares) through these points
4. The smooth value at $t_0$ is the line's value at $t_0$

$$
\min_{a,b}\;\sum_{i=1}^{k} w_i \cdot \bigl(y_i - (a + b \cdot (t_i - t_0))\bigr)^2
$$

$$
w_i = \text{tricube}\!\left(\frac{|t_i - t_0|}{h}\right) = \left(1 - \left(\frac{|t_i - t_0|}{h}\right)^3\right)^3
$$

where $h$ is the distance to the $k$-th nearest neighbor.

**In plain words:** LOESS draws a smooth line by fitting tiny local regressions at every point. Points far away from the current position have very little influence. This is why it's called "locally weighted."

### LOESS worked example

Data: $(1, 10), (2, 12), (3, 25), (4, 15), (5, 14), (6, 11)$. Window $k = 3$.

Estimate the smooth value at $t_0 = 3$:

1. Nearest 3 points: $(2, 12), (3, 25), (4, 15)$
2. Distances: $|2-3| = 1$, $|3-3| = 0$, $|4-3| = 1$. Max distance $h = 1$.
3. Weights: $w(0/1) = (1-0)^3 = 1.0$, $w(1/1) = (1-1)^3 = 0.0$.

Wait — the tricube weight at the boundary is zero, so only the center point contributes. With a larger window ($k = 5$):

1. Points: $(1,10), (2,12), (3,25), (4,15), (5,14)$. Max distance $h = 2$.
2. Weights: $w(2/2) = 0$, $w(1/2) = (1-0.125)^3 = 0.67$, $w(0) = 1.0$, $w(1/2) = 0.67$, $w(2/2) = 0$.
3. Weighted regression → smooth value at $t_0 = 3$ is about 19 (pulled toward 25 but moderated by neighbors).

The raw value is 25 (the spike), but the smoothed value is ~19. The residual at that point: $R_3 = 25 - 19 = 6$ — this spike partially survives into the residual, where ESD will test it.

```mermaid
xychart-beta
    title "LOESS smoothing: raw data vs smoothed curve"
    x-axis ["t1", "t2", "t3", "t4", "t5", "t6", "t7", "t8", "t9", "t10"]
    y-axis "value" 5 --> 30
    line "raw data" [10, 12, 25, 15, 14, 11, 13, 22, 14, 12]
    line "LOESS smooth" [11, 13, 17, 16, 13, 12, 13, 16, 15, 13]
```

The LOESS curve (orange) smoothly follows the data, flattening the spikes at t3 and t8. Those spikes end up in the residual.

### The STL algorithm

STL applies LOESS in a clever two-step loop:

```plantuml
@startuml
skinparam activity {
  BackgroundColor #EFEFEF
  BorderColor #555
}
title STL Decomposition Loop
start
:Input: series X_t, period s;
:Initialize T_t = 0;
repeat
  :1. De-trend: compute X_t - T_t;
  :2. Group by phase (t mod s)
   and LOESS-smooth each group
   -> seasonal estimate S_t;
  :3. De-season: compute X_t - S_t;
  :4. LOESS-smooth the
   de-seasoned series
   -> trend estimate T_t;
repeat while (T_t and S_t still changing?) is (yes)
-> converged;
:Compute residual
  R_t = X_t - T_t - S_t;
stop
@enduml
```

**Step 2 detail — cycle-subseries smoothing.** For daily seasonality with hourly data ($s = 24$), group all "3 AM" values across all days into one subseries, all "4 AM" values into another, etc. LOESS-smooth each subseries separately. This gives a seasonal value for each phase that evolves slowly over time.

**Step 4 detail — trend smoothing.** After removing the seasonal estimate, what remains should be the trend + residual. LOESS-smooth this to extract the trend.

The loop converges in 2–6 iterations. Each iteration refines $T$ and $S$ by feeding the improved estimate of one into the other.

### STL decomposition visual

```mermaid
xychart-beta
    title "Original series (trend + seasonal + residual)"
    x-axis ["D1 0h", "D1 6h", "D1 12h", "D1 18h", "D2 0h", "D2 6h", "D2 12h", "D2 18h", "D3 0h", "D3 6h", "D3 12h", "D3 18h"]
    y-axis "latency (ms)" 40 --> 180
    line [55, 60, 148, 82, 62, 67, 152, 88, 68, 75, 160, 95]
```

```mermaid
xychart-beta
    title "Extracted trend T_t (LOESS smooth of de-seasoned series)"
    x-axis ["D1 0h", "D1 6h", "D1 12h", "D1 18h", "D2 0h", "D2 6h", "D2 12h", "D2 18h", "D3 0h", "D3 6h", "D3 12h", "D3 18h"]
    y-axis "trend (ms)" 80 --> 110
    line [85, 87, 89, 91, 93, 95, 97, 99, 101, 103, 105, 107]
```

```mermaid
xychart-beta
    title "Extracted seasonal S_t (repeating daily shape)"
    x-axis ["D1 0h", "D1 6h", "D1 12h", "D1 18h", "D2 0h", "D2 6h", "D2 12h", "D2 18h", "D3 0h", "D3 6h", "D3 12h", "D3 18h"]
    y-axis "seasonal (ms)" -40 --> 60
    line [-30, -25, 55, -10, -30, -25, 55, -10, -30, -25, 55, -10]
```

```mermaid
xychart-beta
    title "Residual R_t = X_t - T_t - S_t (anomalies hide here)"
    x-axis ["D1 0h", "D1 6h", "D1 12h", "D1 18h", "D2 0h", "D2 6h", "D2 12h", "D2 18h", "D3 0h", "D3 6h", "D3 12h", "D3 18h"]
    y-axis "residual (ms)" -5 --> 8
    line [0, -2, 4, 1, -1, -3, 0, -1, -3, -3, 0, -2]
```

The residuals are small (mostly $\pm 3$ ms) — no anomalies in this clean series. If one residual were 20+ ms, ESD would flag it.

---

## Step 2 — Anomaly detection in residuals: the Generalized ESD test

### Why not just use a threshold?

A simple approach: flag any $R_t$ where $|R_t| > 3\sigma$. Problem: a single extreme outlier **inflates** $\sigma$, masking other outliers. If one value is 100 ms above baseline, the standard deviation jumps, and a 30 ms outlier now looks normal.

The **Generalized ESD test** (Rosner 1983) solves this by **iteratively removing the most extreme point** before re-computing the statistics.

### How Generalized ESD works

Given residuals $R_1, \ldots, R_n$ and a maximum number of outliers $k$ to test:

**For $i = 1, 2, \ldots, k$:**
1. Compute the test statistic for the most extreme residual:

$$
G_i = \frac{\max_t |R_t - \bar{R}|}{\hat{\sigma}}
$$

where $\bar{R}$ is the mean and $\hat{\sigma}$ is the standard deviation of the **current** (pruned) residuals.

2. Compute the critical value $\lambda_i$ from the Student's t-distribution:

$$
\lambda_i = \frac{(n-i)\,t_{p,\,n-i-1}}{\sqrt{(n-i-1+t_{p,\,n-i-1}^2)(n-i+1)}}
$$

where $t_{p,\,n-i-1}$ is the critical value at significance level $p = \alpha / (2(n - i + 1))$.

3. If $G_i > \lambda_i$ → the most extreme point is an outlier. Remove it from the set.
4. If $G_i \leq \lambda_i$ → stop. No more outliers.

**In plain words:** ESD asks "is the most extreme point really an outlier, or just normal noise?" If yes, remove it and ask again about the next most extreme point. Stop when the remaining points look normally distributed.

### ESD worked example

Residuals: $[2, -1, 3, -2, 1, 0, -1, 25, 2, -3]$. Test for up to $k = 2$ outliers at $\alpha = 0.05$.

**Iteration 1:**
- $\bar{R} = 2.6$, $\hat{\sigma} = 7.7$
- Most extreme: $R_8 = 25$, deviation $= |25 - 2.6| = 22.4$
- $G_1 = 22.4 / 7.7 = 2.91$
- Critical value $\lambda_1 \approx 2.29$ (for $n=10$, $\alpha=0.05$)
- $G_1 > \lambda_1$ → **$R_8$ is an outlier**. Remove it.

**Iteration 2:**
- Remaining: $[2, -1, 3, -2, 1, 0, -1, 2, -3]$
- $\bar{R} = 0.11$, $\hat{\sigma} = 1.9$
- Most extreme: $R_3 = 3$, deviation $= |3 - 0.11| = 2.89$
- $G_2 = 2.89 / 1.9 = 1.52$
- Critical value $\lambda_2 \approx 2.22$ (for $n=9$)
- $G_2 < \lambda_2$ → **not an outlier**. Stop.

Result: one anomaly found ($R_8 = 25$). Notice how after removing the extreme value, $\sigma$ dropped from 7.7 to 1.9. If we had used the original $\sigma$, we'd need $|R_t| > 3 \times 7.7 = 23.1$ to flag — and the point at 25 would barely pass, while moderate outliers at 15 would be completely hidden.

---

## How parameters shape the model

### Effect of seasonal period (s)

Like all seasonal models, $s$ must match the actual periodicity:

| Step (dt) | Seasonality | $s$ value |
|-----------|-------------|-----------|
| 1 min | Hourly | 60 |
| 1 min | Daily | 1 440 |
| 1 min | Weekly | 10 080 |

Wrong $s$ → the seasonal component captures noise, not the real pattern. Residuals become large and structured → anomaly detection suffers.

### Effect of LOESS window size

The LOESS window controls **how smooth** the trend and seasonal components are.

```mermaid
xychart-beta
    title "LOESS window effect on trend extraction"
    x-axis ["t1", "t2", "t3", "t4", "t5", "t6", "t7", "t8", "t9", "t10", "t11", "t12"]
    y-axis "trend" 90 --> 130
    line "actual" [100, 105, 98, 120, 108, 103, 112, 115, 106, 118, 110, 109]
    line "small window" [100, 104, 100, 115, 110, 105, 111, 114, 108, 116, 112, 110]
    line "large window" [103, 105, 106, 108, 109, 110, 110, 111, 111, 112, 112, 112]
```

| Window size | Effect |
|-------------|--------|
| Small | Trend follows short-term fluctuations — seasonal component gets "confused" |
| Large | Trend is very smooth — short-term patterns stay in the residual |
| Default ($2s + 1$) | Good balance for most series |

### Effect of robustness iterations

STL can run extra "robustness" iterations where points with large residuals get **downweighted** — reducing the influence of outliers on the decomposition.

| Robustness iterations | Effect |
|----------------------|--------|
| 0 | Standard LOESS. Outliers can distort trend and seasonal estimates. |
| 1–2 | Moderate robustness. Most outliers downweighted. |
| 6+ (default in statsmodels) | Highly robust. Only extreme outliers are resistant. |

**Why it matters for anomaly detection:** if an outlier distorts the trend estimate, it creates a false dip in the residual at neighboring points and shrinks the residual at the outlier itself — making it harder to detect.

### Parameter cheat sheet

| Question | Parameter | Typical choice |
|----------|-----------|---------------|
| What is the repeating cycle length? | $s$ (seasonal period) | Set from data: 60, 1440, etc. |
| How smooth should the trend be? | trend LOESS window | $2s + 1$ (default) |
| How smooth should the seasonal be? | seasonal LOESS window | 7 (default in statsmodels) |
| How resistant to outliers? | robustness iterations | 6 (default) |

---

## Learning — what gets computed and stored

### The STL fitting process

Unlike SARIMA and Prophet, STL has **no free parameters to optimize** (no MLE, no gradient descent). The decomposition is purely mechanical:

1. Choose window sizes and period $s$
2. Run the STL loop (2–6 passes of alternating LOESS)
3. Done

This makes STL the **most predictable** model: same input always produces the same output. No convergence issues, no local minima.

**Computational cost:** $O(n \cdot k)$ where $k$ is the LOESS window size. For 20 000 points, this takes milliseconds to seconds.

### Residual standard deviation (robust)

After decomposition, compute the residual spread. STL uses the **MAD** (Median Absolute Deviation) instead of standard deviation — MAD is robust to outliers:

$$
\sigma_{\text{residual}} = 1.4826 \cdot \operatorname{median}_t \bigl(|R_t - \operatorname{median}(R)|\bigr)
$$

The factor 1.4826 makes MAD consistent with the standard deviation for normal distributions: if the data is truly Gaussian, MAD-based $\sigma$ equals the true $\sigma$.

**Why MAD instead of standard deviation?** A single outlier at 100x the normal level inflates the standard deviation enormously. MAD ignores it — the median is barely affected by extreme values.

**Example:** Residuals: $[2, -1, 3, -2, 1, 0, -1, 25, 2, -3]$.

- Standard deviation: $\sigma = 7.7$ (inflated by the 25)
- MAD: median of $|R - \text{median}|$ = median of $[1.5, 1.5, 2.5, 2.5, 0.5, 0.5, 1.5, 24.5, 1.5, 3.5]$ = 1.5. $\sigma_{\text{MAD}} = 1.4826 \times 1.5 = 2.22$.

Using $\sigma_{\text{MAD}}$, the threshold $3\sigma = 6.7$ ms, and $R_8 = 25$ is clearly anomalous ($z = 25/2.22 = 11.3$). Using standard $\sigma$, the threshold would be $3 \times 7.7 = 23.1$ — much harder to breach.

### What gets stored after learning

| Stored value | Purpose |
|---|---|
| Seasonal template $S[\text{phase}]$ | One period of the seasonal pattern, indexed by $\text{phase} = t \bmod s$ |
| Last trend value $T_N$ | Anchor point for trend projection |
| Trend slope | $\Delta T / \Delta t$ from the last portion of the trend |
| $s$ (seasonal period) | For phase computation |
| $\sigma_{\text{residual}}$ (MAD-based) | For z-score computation |
| In-sample predicted values | For replaying predictions over training window |

**Note:** STL stores a **template** (one cycle of $S$), not the raw seasonal component. At inference, the phase determines which template entry to use.

---

## Inference — predicting one value

### Phase lookup

For a query time $t$, compute which position in the seasonal cycle it falls at:

$$
\text{phase} = t \bmod s
$$

Then look up $S[\text{phase}]$ — the seasonal component for that phase.

### Trend projection

The trend is projected linearly from the last known value:

$$
T_{\text{proj}}(t) = T_N + \text{slope} \cdot (t - t_N)
$$

### Worked example

Model after training: $s = 4$ (quarters of day), $T_N = 105$ at $t_N = 8$, slope $= 2.5$ per step.

Seasonal template:

| Phase | $S[\text{phase}]$ |
|-------|--------------------|
| 0 (night) | $-25$ |
| 1 (morning) | $+5$ |
| 2 (noon) | $+45$ |
| 3 (evening) | $-8$ |

**Predict at $t = 10$ (phase = $10 \bmod 4 = 2$ "noon"):**

$$
T_{\text{proj}}(10) = 105 + 2.5 \times (10 - 8) = 110
$$

$$
\hat{X}_{10} = 110 + 45 = 155
$$

**Predict at $t = 11$ (phase = 3 "evening"):**

$$
T_{\text{proj}}(11) = 105 + 2.5 \times 3 = 112.5
$$

$$
\hat{X}_{11} = 112.5 + (-8) = 104.5
$$

```mermaid
xychart-beta
    title "STL inference: trend projection + seasonal template"
    x-axis ["t8", "t9", "t10", "t11", "t12", "t13", "t14", "t15"]
    y-axis "prediction" 70 --> 170
    line "trend projection" [105, 108, 110, 113, 115, 118, 120, 123]
    line "prediction (trend + seasonal)" [80, 113, 155, 105, 90, 123, 165, 115]
```

The trend projects upward linearly. Adding the seasonal template creates the daily wave.

---

## Anomaly scoring

After computing $\hat{X}_t$, the anomaly score uses the **MAD-based** residual standard deviation:

$$
R_t = X_t - \hat{X}_t, \qquad z_t = \frac{R_t}{\sigma_{\text{residual}}}
$$

```mermaid
xychart-beta
    title "STL + ESD anomaly detection"
    x-axis ["t1", "t2", "t3", "t4", "t5", "t6", "t7", "t8", "t9", "t10", "t11", "t12"]
    y-axis "latency (ms)" 60 --> 200
    line "predicted" [80, 110, 155, 100, 85, 115, 160, 105, 90, 120, 160, 110]
    line "+3 sigma" [90, 120, 165, 110, 95, 125, 170, 115, 100, 130, 170, 120]
    line "-3 sigma" [70, 100, 145, 90, 75, 105, 150, 95, 80, 110, 150, 100]
    line "actual" [82, 108, 152, 103, 83, 113, 195, 107, 88, 118, 162, 108]
```

At t7: actual = 195, predicted = 160, band top = 170. $z = (195 - 160) / 3.3 = 10.6$ — anomaly.

| $\lvert z_t \rvert$ | Interpretation |
|----------|---------------|
| < 2 | Normal |
| 2-3 | Elevated |
| > 3 | Anomaly |

---

## Comparing STL + ESD to the other models

| Property | SARIMA | Holt-Winters | Prophet | **STL + ESD** |
|----------|--------|-------------|---------|---------------|
| Trend model | Differencing (linear) | Exponential smoothing | Piecewise linear | LOESS (arbitrary shape) |
| Seasonal model | ARIMA at lag $s$ | Recursive update | Fourier series | LOESS on cycle-subseries |
| Parametric? | Yes (ARIMA coefficients) | Yes (smoothing constants) | Yes (Fourier coefficients) | **No** (data-driven smoothing) |
| Residual model | AR + MA (autocorrelated) | Independent | Independent | Independent (ESD tested) |
| Multi-seasonality | No | No | Yes | Via MSTL variant |
| Free parameters | $p + q + P + Q + 1$ | 3 ($\alpha, \beta, \gamma$) | 25+ changepoints + Fourier | None (window sizes only) |
| Outlier robustness | Low | Low | Moderate (Laplace prior) | **High** (LOESS weighting + MAD + ESD) |

**STL + ESD's unique strength:** it is the most **robust** model. Outliers in the training data have minimal impact because (1) LOESS downweights extreme points, (2) MAD-based $\sigma$ resists inflation, (3) ESD iteratively identifies multiple outliers.

---

## Limitations and when STL + ESD is not the right choice

| Limitation | Why it matters | Better alternative |
|---|---|---|
| **No autocorrelation model** | Residuals are assumed independent. If residuals are correlated (common), predictions are less precise and confidence intervals are too narrow. | SARIMA (explicit AR/MA for residuals) |
| **Trend projection is linear** | After training, trend is extrapolated as a straight line. Cannot predict trend bends. | Prophet (changepoints) |
| **Requires dense data** | LOESS needs neighbors. Sparse series (coverage < 70%) leave gaps in the seasonal decomposition. | Prophet (Fourier, gap-tolerant) |
| **Single seasonality** (base STL) | Standard STL handles one period $s$. The MSTL variant extends this but adds complexity. | Prophet (native multi-seasonality) |
| **No online update** | Re-training from scratch required when the pattern changes. | Holt-Winters (O(1) update) |

**When STL + ESD is the best choice:**
- **Non-parametric fallback** — when you don't trust parametric assumptions (ARIMA structure, Fourier shape).
- **Outlier-heavy training data** — robust LOESS weighting + MAD + ESD handles dirty data better than any other model.
- **Single moderate-to-strong seasonality** where SARIMA conditions aren't quite met (borderline coverage, not enough data for 3 full cycles).
