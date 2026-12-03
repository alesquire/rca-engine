# Holt-Winters — A Step-by-Step Tutorial

Parent document: [anomaly-detection.md](anomaly-detection.md) § 2. Holt-Winters.

This tutorial explains **what Holt-Winters does, how it learns, and how it predicts** — with worked examples for every concept. Math is not simplified; it is explained.

<!-- TOC -->
* [Holt-Winters — A Step-by-Step Tutorial](#holt-winters--a-step-by-step-tutorial)
  * [The problem Holt-Winters solves](#the-problem-holt-winters-solves)
  * [The post-it note metaphor](#the-post-it-note-metaphor)
  * [Building up from Simple Exponential Smoothing](#building-up-from-simple-exponential-smoothing)
    * [Level only — Simple Exponential Smoothing](#level-only--simple-exponential-smoothing)
    * [Level + Trend — Double Exponential Smoothing (Holt)](#level--trend--double-exponential-smoothing-holt)
    * [Level + Trend + Seasonality — Triple Exponential Smoothing (Holt-Winters)](#level--trend--seasonality--triple-exponential-smoothing-holt-winters)
  * [Additive vs Multiplicative seasonality](#additive-vs-multiplicative-seasonality)
  * [How smoothing constants shape the model](#how-smoothing-constants-shape-the-model)
    * [Effect of alpha (level smoothing)](#effect-of-alpha-level-smoothing)
    * [Effect of beta (trend smoothing)](#effect-of-beta-trend-smoothing)
    * [Effect of gamma (seasonal smoothing)](#effect-of-gamma-seasonal-smoothing)
    * [Smoothing constant cheat sheet](#smoothing-constant-cheat-sheet)
  * [Learning — how are constants found?](#learning--how-are-constants-found)
    * [Initialization](#initialization)
    * [Optimization](#optimization)
    * [What gets stored after learning](#what-gets-stored-after-learning)
  * [Inference — predicting one value](#inference--predicting-one-value)
    * [One-step-ahead forecast](#one-step-ahead-forecast)
    * [Multi-step forecast](#multi-step-forecast)
    * [Worked example](#worked-example)
  * [Online update — learning never stops](#online-update--learning-never-stops)
  * [Anomaly scoring](#anomaly-scoring)
  * [Limitations and when Holt-Winters is not the right choice](#limitations-and-when-holt-winters-is-not-the-right-choice)
<!-- TOC -->

---

## The problem Holt-Winters solves

You have a metric measured over time. It may have:
- A **level** — the typical value right now (e.g., average latency is ~100 ms)
- A **trend** — the level is slowly drifting (e.g., +2 ms per day)
- A **seasonal pattern** — a shape that repeats every cycle (e.g., noon peak, night dip)

You want a prediction $\hat{X}_t$ so you can compare against the actual value $X_t$ and flag anomalies.

Holt-Winters tracks all three components with a single pass through the data — no matrix inversion, no optimization loop per step. This makes it the **cheapest** model in our toolkit.

```mermaid
xychart-beta
    title "API latency with level, trend, and daily seasonality"
    x-axis ["D1 0h", "D1 6h", "D1 12h", "D1 18h", "D2 0h", "D2 6h", "D2 12h", "D2 18h", "D3 0h", "D3 6h", "D3 12h", "D3 18h"]
    y-axis "latency (ms)" 40 --> 180
    line [55, 58, 140, 80, 60, 63, 148, 85, 65, 68, 155, 92]
```

Three things visible: baseline around 100 ms (level), creeping up each day (trend), noon peak (seasonality).

---

## The post-it note metaphor

Imagine you are the on-call engineer. Every minute, a new latency number appears. You keep **three post-it notes** on your monitor:

| Post-it | Symbol | What it tracks | Example |
|---------|--------|----------------|---------|
| **Level** | $L_t$ | "What is the typical value *right now*?" | 102 ms |
| **Trend** | $T_t$ | "How fast is the level changing?" | +0.5 ms per step |
| **Seasonal** | $S_t$ | "How much does *this time of day* differ from the level?" | +40 ms at noon, -20 ms at 3 AM |

Each time a new measurement arrives, you **nudge** all three post-its slightly toward reality. The nudge size is controlled by three constants $\alpha, \beta, \gamma$ — each between 0 and 1. Larger = react faster to new data.

---

## Building up from Simple Exponential Smoothing

### Level only — Simple Exponential Smoothing

The simplest version: no trend, no seasonality. Just track the current level.

$$
L_t = \alpha \cdot X_t + (1 - \alpha) \cdot L_{t-1}
$$

**In words:** the new level is a weighted average of "what we just observed" ($X_t$) and "what we thought the level was" ($L_{t-1}$).

**Worked example.** $\alpha = 0.3$, $L_0 = 100$.

| $t$ | $X_t$ (actual) | $L_t$ (updated level) | Calculation |
|-----|----------------|----------------------|-------------|
| 1 | 108 | 102.4 | $0.3 \times 108 + 0.7 \times 100$ |
| 2 | 95 | 100.2 | $0.3 \times 95 + 0.7 \times 102.4$ |
| 3 | 110 | 103.1 | $0.3 \times 110 + 0.7 \times 100.2$ |
| 4 | 104 | 103.4 | $0.3 \times 104 + 0.7 \times 103.1$ |

The level smoothly follows the data without jumping wildly. The forecast is simply $\hat{X}_{t+1} = L_t$.

```mermaid
xychart-beta
    title "Simple Exponential Smoothing: actual vs level (alpha=0.3)"
    x-axis ["t1", "t2", "t3", "t4", "t5", "t6", "t7", "t8", "t9", "t10"]
    y-axis "value" 85 --> 120
    line "actual" [100, 108, 95, 110, 104, 92, 112, 106, 98, 107]
    line "level (smoothed)" [100, 102, 100, 103, 103, 100, 104, 104, 102, 104]
```

The smoothed level (orange) is less noisy than the actual values (blue). It captures the overall behavior but ignores short spikes.

### Level + Trend — Double Exponential Smoothing (Holt)

Add a **trend** post-it to track whether the level is drifting.

$$
L_t = \alpha \cdot X_t + (1 - \alpha) \cdot (L_{t-1} + T_{t-1})
$$

$$
T_t = \beta \cdot (L_t - L_{t-1}) + (1 - \beta) \cdot T_{t-1}
$$

The level update now accounts for the trend: instead of just $L_{t-1}$, it uses $L_{t-1} + T_{t-1}$ — "where would the level be if it kept drifting?"

The trend update compares the current level to the previous one: $L_t - L_{t-1}$ is the observed step. It blends this with the previous trend estimate.

**Forecast:** $\hat{X}_{t+h} = L_t + h \cdot T_t$ (project the level forward by $h$ steps along the trend).

**Worked example.** $\alpha = 0.5$, $\beta = 0.3$, $L_0 = 100$, $T_0 = 2$ (series is growing by ~2 per step).

| $t$ | $X_t$ | $L_t$ | $T_t$ | Forecast $\hat{X}_{t+1}$ |
|-----|--------|--------|--------|--------------------------|
| 1 | 105 | 103.5 | 2.45 | 105.95 |
| 2 | 108 | 106.97 | 2.76 | 109.73 |
| 3 | 111 | 110.37 | 2.95 | 113.32 |

The model learns that each step increases by ~3, and the forecast leads accordingly.

### Level + Trend + Seasonality — Triple Exponential Smoothing (Holt-Winters)

Now add the **seasonal** post-it. For a daily cycle with hourly data, there are $s = 24$ seasonal values — one per hour.

$$
L_t = \alpha \cdot (X_t - S_{t-s}) + (1 - \alpha) \cdot (L_{t-1} + T_{t-1})
$$

$$
T_t = \beta \cdot (L_t - L_{t-1}) + (1 - \beta) \cdot T_{t-1}
$$

$$
S_t = \gamma \cdot (X_t - L_t) + (1 - \gamma) \cdot S_{t-s}
$$

| Equation | What it does |
|----------|-------------|
| Level $L_t$ | Strips out the seasonal bump ($X_t - S_{t-s}$) before estimating the level |
| Trend $T_t$ | Same as before — how fast is the level drifting? |
| Season $S_t$ | The seasonal deviation for this time slot. Blends the current observation's deviation ($X_t - L_t$) with the previous estimate from one cycle ago ($S_{t-s}$) |

**The key trick:** the level equation subtracts the seasonal component, so the level sees only the de-seasonalized value. The seasonal equation subtracts the level, so it sees only the seasonal deviation. They separate cleanly.

**Forecast:**

$$
\hat{X}_{t+h} = L_t + h \cdot T_t + S_{t+h-s}
$$

"Where will the level be in $h$ steps?" plus "what is the seasonal bump at that future time?"

---

## Additive vs Multiplicative seasonality

The equations above are the **additive** variant: $X_t = L_t + T_t + S_t + \varepsilon_t$. The seasonal effect is a fixed *number* of milliseconds.

The **multiplicative** variant: $X_t = (L_t + T_t) \cdot S_t \cdot \varepsilon_t$. The seasonal effect is a *ratio* — if the level doubles, the seasonal swing doubles too.

```mermaid
xychart-beta
    title "Additive seasonality: constant swing regardless of level"
    x-axis ["D1 0h", "D1 6h", "D1 12h", "D1 18h", "D2 0h", "D2 6h", "D2 12h", "D2 18h", "D3 0h", "D3 6h", "D3 12h", "D3 18h"]
    y-axis "value" 40 --> 200
    line [60, 70, 140, 80, 80, 90, 160, 100, 100, 110, 180, 120]
```

```mermaid
xychart-beta
    title "Multiplicative seasonality: swing grows with level"
    x-axis ["D1 0h", "D1 6h", "D1 12h", "D1 18h", "D2 0h", "D2 6h", "D2 12h", "D2 18h", "D3 0h", "D3 6h", "D3 12h", "D3 18h"]
    y-axis "value" 40 --> 260
    line [48, 56, 112, 64, 72, 84, 168, 96, 108, 126, 252, 144]
```

In the additive chart, the noon-to-night swing is always ~80 ms. In the multiplicative chart, as the level grows from ~80 to ~160, the swing grows from ~64 to ~144 — proportional.

**Which to use?** If the seasonal peaks grow taller as the overall metric rises → multiplicative. If the peaks stay the same height → additive. Most APM latency metrics are additive; throughput/request-count metrics often multiplicative.

---

## How smoothing constants shape the model

### Effect of alpha (level smoothing)

$\alpha$ controls **how quickly the level reacts to new observations**.

```mermaid
xychart-beta
    title "Effect of alpha: level response to a sudden shift at t6"
    x-axis ["t1", "t2", "t3", "t4", "t5", "t6", "t7", "t8", "t9", "t10", "t11", "t12"]
    y-axis "level estimate" 90 --> 155
    line "actual" [100, 102, 98, 101, 100, 140, 142, 138, 141, 140, 139, 141]
    line "alpha=0.1 (slow)" [100, 100, 100, 100, 100, 104, 108, 111, 114, 117, 119, 121]
    line "alpha=0.5 (medium)" [100, 101, 99, 100, 100, 120, 131, 134, 138, 139, 139, 140]
    line "alpha=0.9 (fast)" [100, 102, 98, 101, 100, 136, 141, 138, 141, 140, 139, 141]
```

| $\alpha$ | Behavior |
|----------|----------|
| 0.1 | Slow. Takes many steps to adapt to a level shift. Good for stable, noisy series. |
| 0.5 | Balanced. Responds in a few steps. |
| 0.9 | Fast. Tracks the data closely — but also tracks noise. |

**When $\alpha = 1.0$:** $L_t = X_t$. The level equals the last observation — no smoothing at all.
**When $\alpha = 0.0$:** $L_t = L_{t-1} + T_{t-1}$. The level ignores observations entirely — forecast only from trend.

### Effect of beta (trend smoothing)

$\beta$ controls **how quickly the trend estimate changes**.

| $\beta$ | Behavior |
|---------|----------|
| 0.0 | Trend never changes. Set once during initialization and stays fixed. |
| 0.1 | Very stable trend. Resists short-term acceleration/deceleration. Good default. |
| 0.5 | Responsive trend. Picks up changes in growth rate within a few steps. |
| 1.0 | Trend equals the latest step difference — extremely volatile. |

**Practical note.** For anomaly detection, we typically want a **stable** trend ($\beta \approx 0.05$–$0.2$). A volatile trend makes predictions jittery, which inflates residuals and reduces anomaly sensitivity.

### Effect of gamma (seasonal smoothing)

$\gamma$ controls **how fast the seasonal pattern adapts**.

```mermaid
xychart-beta
    title "Effect of gamma: seasonal adaptation when noon peak grows"
    x-axis ["D1 0h", "D1 12h", "D2 0h", "D2 12h", "D3 0h", "D3 12h", "D4 0h", "D4 12h"]
    y-axis "predicted noon peak" 130 --> 175
    line "actual noon" [140, 140, 155, 155, 165, 165, 170, 170]
    line "gamma=0.1" [140, 140, 142, 142, 144, 144, 147, 147]
    line "gamma=0.5" [140, 140, 148, 148, 156, 156, 163, 163]
    line "gamma=0.9" [140, 140, 154, 154, 164, 164, 169, 169]
```

With $\gamma = 0.1$, the model barely adjusts its seasonal estimate — the noon prediction lags behind reality for many cycles. With $\gamma = 0.9$, it catches up within one cycle.

### Smoothing constant cheat sheet

| Question | Constant | Low value (0.05–0.2) | High value (0.5–0.9) |
|----------|----------|----------------------|----------------------|
| How fast should the level adapt? | $\alpha$ | Smooth, ignores outliers | Responsive, tracks every wiggle |
| How fast should the trend adapt? | $\beta$ | Stable long-term trend | Tracks acceleration/deceleration |
| How fast should the seasonal shape adapt? | $\gamma$ | Rigid seasonal pattern | Pattern can change cycle to cycle |

---

## Learning — how are constants found?

### Initialization

Before any optimization, the model needs starting values. Given a series with at least 2 full seasonal cycles ($2s$ points):

1. **$L_0$** — mean of the first full cycle: $L_0 = \frac{1}{s}\sum_{t=1}^{s} X_t$
2. **$T_0$** — slope between first two cycles: $T_0 = \frac{1}{s}\sum_{t=1}^{s} \frac{X_{t+s} - X_t}{s}$
3. **$S_1, \ldots, S_s$** — seasonal deviations: $S_t = X_t - L_0$ for $t = 1, \ldots, s$

**Worked example.** Daily seasonality, $s = 4$ (quarters of day for simplicity). First 8 values:

| $t$ | $X_t$ |
|-----|--------|
| 1 (night) | 60 |
| 2 (morning) | 100 |
| 3 (noon) | 150 |
| 4 (evening) | 90 |
| 5 (night) | 65 |
| 6 (morning) | 105 |
| 7 (noon) | 155 |
| 8 (evening) | 95 |

$L_0 = (60 + 100 + 150 + 90) / 4 = 100$

$T_0 = \frac{1}{4}\left[\frac{65-60}{4} + \frac{105-100}{4} + \frac{155-150}{4} + \frac{95-90}{4}\right] = \frac{1}{4}(1.25 + 1.25 + 1.25 + 1.25) = 1.25$

Seasonal deviations: $S_1 = 60 - 100 = -40$, $S_2 = 0$, $S_3 = +50$, $S_4 = -10$.

### Optimization

After initialization, the model runs the recursive update equations over the entire training series for a given $(\alpha, \beta, \gamma)$ triple. The sum of squared one-step-ahead prediction errors is:

$$
\text{SSE}(\alpha, \beta, \gamma) = \sum_{t=1}^{n}(X_t - \hat{X}_t)^2
$$

The optimizer (L-BFGS or Nelder-Mead) searches over $\alpha, \beta, \gamma \in (0, 1)$ to minimize SSE.

```plantuml
@startuml
skinparam activity {
  BackgroundColor #EFEFEF
  BorderColor #555
}
title Holt-Winters Learning Flow
start
:Input: time series X_t, seasonal period s;
:Initialize L_0, T_0, S_1..S_s
  from first two cycles;
:Pick starting (alpha, beta, gamma);
repeat
  :Run HW update equations
   through entire series;
  :Compute SSE =
   sum of squared one-step errors;
  :Optimizer adjusts
   (alpha, beta, gamma);
repeat while (SSE still improving?) is (yes)
-> no;
:Store (alpha, beta, gamma, s,
  L_N, T_N, S_{N-s+1..N},
  sigma_residual, in-sample predictions);
stop
@enduml
```

**Key difference from SARIMA:** Holt-Winters optimization has only 3 parameters ($\alpha, \beta, \gamma$) regardless of model complexity. SARIMA may have 6+ coefficients. This is why HW is faster to fit.

**Local CPU measurement.** The RCA baseline uses additive seasonality with trend disabled. On an AMD Ryzen 9 9950X with one compute thread, `statsmodels` 0.14.6 took a median of **18.2 ms of process CPU time** and **18.8 ms elapsed per fit** across seven batches of 30 fits after one warm-up. The first 14 days of [`smooth/90.csv`](../../../data/timeseries/rate/smooth/90.csv) were aligned to a one-minute grid of 20,160 points by interpolating 20 missing training values. The period was 1,440 steps. Initialization used the first two cycles, then L-BFGS-B optimized α and γ without a brute-force search and converged in 15 iterations. Fitted values were α = 0.553 and γ = 0.121. Timing includes initialization and fitting. CSV loading, resampling, imports, and forecasting happen outside the measurement.

The [slide plot](../../rca-engine-ru-slides/holt-winters-metric-fit.png) compares a full day of observations on day 16 with forecasts fitted on the first 14 days for [smooth/43](../../../data/timeseries/rate/smooth/43.csv) and [noizy/86](../../../data/timeseries/rate/noizy/86.csv). The tolerance is ±10% of the forecast for `smooth` and ±25% for `noizy`. The plot shows both bands on the same percent scale. A controlled drop was added to `smooth` by reducing its observations by 40% for 24 minutes. The `noizy` observations remain as recorded. Coverage within the band is 88.8% and 99.9%, respectively, for the displayed examples.

### What gets stored after learning

| Stored value | Purpose |
|---|---|
| $\alpha, \beta, \gamma$ | Smoothing constants |
| $s$ | Seasonal period (in steps) |
| $L_N$ | Last level estimate |
| $T_N$ | Last trend estimate |
| $S_{N-s+1}, \ldots, S_N$ | Last full cycle of seasonal components |
| $\sigma_\varepsilon$ | Residual standard deviation |
| In-sample predicted values | For replaying predictions over the training window |

---

## Inference — predicting one value

### One-step-ahead forecast

The simplest case: predict the next value after the training window.

$$
\hat{X}_{N+1} = L_N + 1 \cdot T_N + S_{N+1-s}
$$

"Current level + one step of trend + the seasonal component from the same phase one cycle ago."

### Multi-step forecast

For $h$ steps ahead:

$$
\hat{X}_{N+h} = L_N + h \cdot T_N + S_{N+h-s \cdot \lceil h/s \rceil}
$$

The trend accumulates linearly. The seasonal component **repeats cyclically** — it is looked up by phase: $\text{phase} = (N + h) \bmod s$, then $S[\text{phase}]$.

```mermaid
xychart-beta
    title "Holt-Winters forecast: level + trend + seasonal"
    x-axis ["D1 0h", "D1 6h", "D1 12h", "D1 18h", "D2 0h", "D2 6h", "D2 12h", "D2 18h"]
    y-axis "component value" 0 --> 180
    line "level + trend" [100, 101, 102, 103, 104, 105, 106, 107]
    line "full prediction" [80, 111, 152, 93, 84, 115, 156, 97]
```

The flat-ish line is the level + trend. The wavy line adds the seasonal component on top — night dips below, noon peaks above.

### Worked example

Model after training: $L_N = 100$, $T_N = 0.5$, $s = 4$, seasonal components:

| Phase | $S$ |
|-------|-----|
| 0 (night) | $-30$ |
| 1 (morning) | $+10$ |
| 2 (noon) | $+50$ |
| 3 (evening) | $-10$ |

**Predict $h = 1$ (next step, phase = 1 "morning"):**

$$
\hat{X}_{N+1} = 100 + 1 \times 0.5 + 10 = 110.5
$$

**Predict $h = 3$ (phase = 3 "evening"):**

$$
\hat{X}_{N+3} = 100 + 3 \times 0.5 + (-10) = 91.5
$$

**Predict $h = 5$ (phase = 1 "morning" again, next cycle):**

$$
\hat{X}_{N+5} = 100 + 5 \times 0.5 + 10 = 112.5
$$

Notice: same phase (morning, $S = +10$), but 2 ms higher due to the trend ($5 \times 0.5$ vs $1 \times 0.5$).

---

## Online update — learning never stops

Holt-Winters can update its state when the detector accepts a new observation as normal. The fitted coefficients remain fixed during the update. The RCA variant uses level and seasonality and omits the trend term.

After accepting $X_t$ as normal:

$$
L_t = \alpha \cdot (X_t - S_{t-s}) + (1 - \alpha) \cdot (L_{t-1} + T_{t-1})
$$

$$
T_t = \beta \cdot (L_t - L_{t-1}) + (1 - \beta) \cdot T_{t-1}
$$

$$
S_t = \gamma \cdot (X_t - L_t) + (1 - \gamma) \cdot S_{t-s}
$$

The recursive update changes the level and the seasonal component for the current phase. The slide examples use a frozen state after fitting, and the RCA prototype has yet to implement online state updates or automatic refitting.

**When to skip the update:** hold the current state when the configured detector flags the observation. This keeps the anomaly out of the normal baseline.

---

## Anomaly scoring

Same as all our models. After predicting $\hat{X}_t$:

$$
z_t = \frac{X_t - \hat{X}_t}{\sigma_\varepsilon}
$$

```mermaid
xychart-beta
    title "Anomaly detection: actual vs predicted with 3-sigma band"
    x-axis ["t1", "t2", "t3", "t4", "t5", "t6", "t7", "t8", "t9", "t10", "t11", "t12"]
    y-axis "latency (ms)" 60 --> 190
    line "predicted" [100, 110, 150, 90, 100, 110, 150, 90, 100, 110, 150, 90]
    line "+3 sigma" [115, 125, 165, 105, 115, 125, 165, 105, 115, 125, 165, 105]
    line "-3 sigma" [85, 95, 135, 75, 85, 95, 135, 75, 85, 95, 135, 75]
    line "actual" [102, 108, 148, 92, 98, 112, 180, 88, 101, 109, 152, 91]
```

At t7, the actual value (180) breaks above the +3$\sigma$ band (165). The z-score: $(180 - 150) / 5 = 6.0$ — clear anomaly.

| $\lvert z_t \rvert$ | Interpretation |
|----------|---------------|
| < 2 | Normal |
| 2-3 | Elevated |
| > 3 | Anomaly |

---

## Limitations and when Holt-Winters is not the right choice

| Limitation | Why it matters | Better alternative |
|---|---|---|
| **Single seasonality only** | Like SARIMA, it models one period $s$. Cannot capture daily + weekly simultaneously. | Prophet (stacks Fourier seasonalities) |
| **Requires dense data** | The recursive update expects a value at every step. Missing steps propagate the previous state unchanged, degrading the fit. | Prophet (gap-tolerant Fourier) |
| **Requires $\geq 2s$ points** | Initialization needs at least two full seasonal cycles. With hourly data and daily seasonality ($s = 1440$), that is 2 days minimum. | Prophet (no minimum cycles) |
| **No residual autocorrelation modeling** | After removing level + trend + season, HW assumes residuals are independent. If residuals are correlated (common in APM data), predictions are less precise. | SARIMA (AR/MA terms model residual structure) |
| **Sensitive to outliers during training** | Outliers directly affect $L_t$, $T_t$, $S_t$ updates. Can distort the model for many steps. | STL + ESD (robust LOESS weighting) |

**When Holt-Winters is the best choice:**
- **No seasonality detected** — runs in level + trend mode only ($\gamma$ inactive). Cheapest and simplest.
- **Short or simple series** — fewer than 3 seasonal cycles, where SARIMA and Prophet would overfit.
- **Online adaptation needed** — the O(1) update is unmatched; all other models require full re-training.
