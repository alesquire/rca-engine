# SARIMA — A Step-by-Step Tutorial

Parent document: [anomaly-detection.md](anomaly-detection.md) § 1. SARIMA.

This tutorial explains **what SARIMA does, how it learns, and how it predicts** — with worked examples for every concept. Math is not simplified; it is explained.

<!-- TOC -->
* [SARIMA — A Step-by-Step Tutorial](#sarima--a-step-by-step-tutorial)
  * [The problem](#the-problem)
  * [Building SARIMA letter by letter](#building-sarima-letter-by-letter)
    * [AR — AutoRegressive: "the future depends on the recent past"](#ar--autoregressive-the-future-depends-on-the-recent-past)
    * [MA — Moving Average: "learn from past mistakes"](#ma--moving-average-learn-from-past-mistakes)
    * [I — Integrated: "work with changes, not raw values"](#i--integrated-work-with-changes-not-raw-values)
    * [Combining: ARIMA(p,d,q)](#combining-arimapdq)
    * [S — Seasonal: "the pattern repeats every s steps"](#s--seasonal-the-pattern-repeats-every-s-steps)
    * [Full model: SARIMA(p,d,q)(P,D,Q)s](#full-model-sarimapdqpdqs)
  * [How parameters shape the prediction](#how-parameters-shape-the-prediction)
    * [Experiment setup](#experiment-setup)
    * [Effect of p (AR order)](#effect-of-p-ar-order)
    * [Effect of d (differencing order)](#effect-of-d-differencing-order)
    * [Effect of q (MA order)](#effect-of-q-ma-order)
    * [Effect of s (seasonal period)](#effect-of-s-seasonal-period)
    * [Effect of P and Q (seasonal AR / MA)](#effect-of-p-and-q-seasonal-ar--ma)
    * [Parameter cheat sheet](#parameter-cheat-sheet)
  * [Learning — how are parameters found?](#learning--how-are-parameters-found)
    * [What "learning" means for SARIMA](#what-learning-means-for-sarima)
    * [Step 1 — Differencing (remove trend and seasonality)](#step-1--differencing-remove-trend-and-seasonality)
    * [Step 2 — Maximum Likelihood Estimation](#step-2--maximum-likelihood-estimation)
    * [Step 3 — Optimization (BFGS)](#step-3--optimization-bfgs)
    * [What gets stored after learning](#what-gets-stored-after-learning)
  * [Inference — predicting one value](#inference--predicting-one-value)
    * [In-sample prediction (time inside training window)](#in-sample-prediction-time-inside-training-window)
    * [Out-of-sample forecast (time after training window)](#out-of-sample-forecast-time-after-training-window)
    * [Worked example: forecast one step ahead](#worked-example-forecast-one-step-ahead)
  * [Residual standard deviation and anomaly scoring](#residual-standard-deviation-and-anomaly-scoring)
  * [Limitations and when SARIMA is not the right choice](#limitations-and-when-sarima-is-not-the-right-choice)
<!-- TOC -->

---

## The problem

You have a series of measurements over time — for example, API response latency measured every minute for 14 days. That gives you 20 160 numbers.

You want to answer: **"Given a new measurement at time $t$, is it normal or anomalous?"**

To answer, you need a **predicted value** $\hat{X}_t$ (what the metric *should* be at that time). Then you compare the actual value $X_t$ with the prediction. If they differ too much — anomaly.

SARIMA is one way to compute $\hat{X}_t$. It learns patterns from historical data and uses them to predict.

Below is what a typical API latency series looks like — a daily pattern (noon peak, night dip) with an upward trend and some noise:

```mermaid
xychart-beta
    title "API latency (ms) - 3 days, every 2 hours"
    x-axis ["D1 0h", "D1 6h", "D1 12h", "D1 18h", "D2 0h", "D2 6h", "D2 12h", "D2 18h", "D3 0h", "D3 6h", "D3 12h", "D3 18h"]
    y-axis "latency (ms)" 40 --> 180
    line [50, 52, 150, 85, 53, 57, 158, 90, 58, 62, 165, 98]
```

Three things are happening simultaneously: (1) a **trend** — the series creeps upward day by day, (2) a **daily pattern** — peak around noon, dip at night, (3) **noise** — random wobble around the pattern. SARIMA captures all three.

---

## Building SARIMA letter by letter

SARIMA = **S** + **AR** + **I** + **MA**. Each letter solves one specific problem. We will add them one at a time.

### AR — AutoRegressive: "the future depends on the recent past"

**Idea.** If the server was busy in the last minute, it is likely still busy now. The simplest model: *today's value is a fraction of yesterday's value, plus some random noise*.

**AR(1)** — depends on one past value:

$$
X_t = c + \varphi_1 \cdot X_{t-1} + \varepsilon_t
$$

| Symbol | Meaning |
|--------|---------|
| $X_t$ | value at time $t$ (what we predict) |
| $c$ | constant (baseline level) |
| $\varphi_1$ | AR coefficient — "how strongly the past pulls the future" |
| $X_{t-1}$ | previous value |
| $\varepsilon_t$ | random noise (unpredictable part) |

**Worked example.** Suppose $c = 10$, $\varphi_1 = 0.7$, and the last observed value was $X_{t-1} = 20$.

$$
\hat{X}_t = 10 + 0.7 \times 20 = 10 + 14 = 24
$$

The prediction is 24. If the actual value is 25, the error is $\varepsilon_t = 25 - 24 = 1$.

**AR(2)** — depends on *two* past values:

$$
X_t = c + \varphi_1 \cdot X_{t-1} + \varphi_2 \cdot X_{t-2} + \varepsilon_t
$$

Now the prediction uses both "one step ago" and "two steps ago". The parameter $p$ in ARIMA notation is the AR order: AR(1) has $p=1$, AR(2) has $p=2$.

**General AR($p$):**

$$
X_t = c + \sum_{i=1}^{p} \varphi_i \cdot X_{t-i} + \varepsilon_t
$$

**What $\varphi$ controls — visual comparison.** All three series below start at 100, use the same random shocks, but differ in $\varphi_1$. Notice how higher $\varphi$ makes the series "stickier" and slower to return to the mean ($c = 100$):

```mermaid
xychart-beta
    title "AR(1): effect of φ₁ on series shape (c=100, same noise)"
    x-axis ["t1","t2","t3","t4","t5","t6","t7","t8","t9","t10","t11","t12","t13","t14","t15","t16"]
    y-axis "value" 80 --> 130
    line "φ=0.0 (no memory)" [100, 108, 95, 112, 97, 103, 94, 110, 98, 106, 92, 109, 96, 104, 93, 107]
    line "φ=0.5 (moderate)" [100, 108, 101, 113, 103, 105, 97, 109, 102, 107, 98, 110, 101, 106, 97, 108]
    line "φ=0.9 (sticky)" [100, 108, 105, 117, 113, 115, 109, 121, 117, 123, 117, 128, 121, 127, 120, 130]
```

- **$\varphi = 0.0$ (blue):** jumpy, each value independent — the series snaps back to 100 immediately.
- **$\varphi = 0.5$ (orange):** moderate memory — drifts away from 100, but tends to return.
- **$\varphi = 0.9$ (green):** very sticky — once the series moves up, it stays up for many steps.

| $\varphi_1$ value | Behavior |
|---|---|
| $0.0$ | Past does not matter — each value is independent |
| $0.5$ | Moderate memory — values drift slowly |
| $0.9$ | Strong memory — the series is "sticky", slow to change |
| $1.0$ | Random walk — yesterday's value *is* today's best guess (no mean reversion) |
| $> 1.0$ | Explosive — predictions blow up (model is unstable) |

### MA — Moving Average: "learn from past mistakes"

**Idea.** Even after accounting for the past, our predictions have errors. If yesterday's prediction was too high, today's prediction should correct downward.

**MA(1)** — uses one past error:

$$
X_t = \mu + \varepsilon_t + \theta_1 \cdot \varepsilon_{t-1}
$$

| Symbol | Meaning |
|--------|---------|
| $\mu$ | mean level |
| $\varepsilon_t$ | today's random shock |
| $\theta_1$ | MA coefficient — "how much should we correct for yesterday's mistake" |
| $\varepsilon_{t-1}$ | yesterday's prediction error |

**Worked example.** $\mu = 100$, $\theta_1 = -0.4$. Yesterday's prediction was too high by 5 (error $\varepsilon_{t-1} = 5$).

$$
\hat{X}_t = 100 + (-0.4) \times 5 = 100 - 2 = 98
$$

The model says: "Our average is 100, but yesterday we over-predicted by 5, so let's correct down by $0.4 \times 5 = 2$."

**General MA($q$):**

$$
X_t = \mu + \varepsilon_t + \sum_{j=1}^{q} \theta_j \cdot \varepsilon_{t-j}
$$

The parameter $q$ is the MA order.

**What $\theta$ controls:**

| $\theta_1$ value | Behavior |
|---|---|
| $0.0$ | Past errors are ignored — no error correction |
| $-0.5$ | Moderate negative correction — if we overshoot, pull back |
| $+0.5$ | Moderate positive — errors tend to persist (momentum) |

### I — Integrated: "work with changes, not raw values"

**Problem.** AR and MA assume the series fluctuates around a constant mean. But many real metrics have a **trend** — the mean drifts up or down over time. A server gradually gets busier as traffic grows.

**Solution.** Instead of modeling the raw values $X_t$, model the **differences** $\Delta X_t = X_t - X_{t-1}$. Differences remove linear trends.

**Example.** Raw values: 100, 102, 105, 107, 110. The series is trending up — the mean is not constant.

Differences ($d=1$): 2, 3, 2, 3. Now the series fluctuates around ~2.5 — stationary. We can apply AR/MA to these differences.

The chart below shows a trending series (top) and its first difference (bottom). After differencing, the upward drift is gone — the differences fluctuate around a constant level:

```mermaid
xychart-beta
    title "Before differencing: raw series with upward trend"
    x-axis ["t1","t2","t3","t4","t5","t6","t7","t8","t9","t10","t11","t12"]
    y-axis "value" 90 --> 160
    line [100, 103, 108, 110, 115, 119, 122, 128, 130, 136, 140, 145]
```

```mermaid
xychart-beta
    title "After differencing (d=1): trend removed, stationary"
    x-axis ["t2","t3","t4","t5","t6","t7","t8","t9","t10","t11","t12"]
    y-axis "ΔX" 0 --> 8
    line [3, 5, 2, 5, 4, 3, 6, 2, 6, 4, 5]
```

**Second differencing** ($d=2$) removes quadratic trends — differences of differences:

| Step | Values |
|------|--------|
| Raw $X_t$ | 100, 102, 106, 112, 120 |
| $d=1$: $\Delta X_t$ | 2, 4, 6, 8 (still trending!) |
| $d=2$: $\Delta^2 X_t$ | 2, 2, 2 (stationary) |

In practice, $d=0$ or $d=1$ covers almost all real metrics. $d=2$ is rare.

### Combining: ARIMA(p,d,q)

ARIMA combines all three ideas:

1. **Difference** the series $d$ times to remove trend → get stationary series $W_t$
2. **Fit AR($p$) + MA($q$)** to $W_t$

$$
W_t = c + \sum_{i=1}^{p} \varphi_i \cdot W_{t-i} + \varepsilon_t + \sum_{j=1}^{q} \theta_j \cdot \varepsilon_{t-j}
$$

where $W_t = \Delta^d X_t$ (the $d$-th difference of the original series).

**ARIMA(1,1,1) worked example.** Our series is: 100, 103, 107, 109. Parameters: $c=1$, $\varphi_1 = 0.6$, $\theta_1 = -0.3$.

Step 1 — Difference ($d=1$): $W = [3, 4, 2]$.

Step 2 — Predict next $W_{t}$. Last difference $W_{t-1} = 2$, last error $\varepsilon_{t-1} = 0.5$:

$$
\hat{W}_t = 1 + 0.6 \times 2 + (-0.3) \times 0.5 = 1 + 1.2 - 0.15 = 2.05
$$

Step 3 — Convert back: $\hat{X}_t = X_{t-1} + \hat{W}_t = 109 + 2.05 = 111.05$.

### S — Seasonal: "the pattern repeats every s steps"

**Problem.** ARIMA only looks at the *immediately preceding* values. It cannot capture a pattern like "3 PM is always busy" unless $p$ is extremely large (1440 for a daily cycle at 1-min step).

**Solution.** Add a *second* set of AR/I/MA that operates at the **seasonal lag** $s$ instead of lag 1.

If your metric has daily seasonality and the step is 1 minute, then $s = 1440$ (1440 minutes in a day). The seasonal part says: "to predict 3:00 PM today, look at 3:00 PM *yesterday*."

**Seasonal AR(1) at lag $s$:**

$$
X_t = \Phi_1 \cdot X_{t-s} + \varepsilon_t
$$

"Today at 3 PM" depends on "yesterday at 3 PM", not on "today at 2:59 PM".

**Seasonal differencing** ($D=1$):

$$
\Delta_s X_t = X_t - X_{t-s}
$$

This removes the repeating daily shape, just like regular differencing removes a linear trend.

**Example.** Hourly temperatures (s=24): if Monday 3 PM is 22° and Tuesday 3 PM is 23°, the seasonal difference is 1°. If this difference is roughly constant across all hours, the seasonal pattern is stable.

The chart below shows two full daily cycles ($s = 12$ steps per cycle for readability). The shape repeats. After seasonal differencing ($X_t - X_{t-12}$), the repeating shape is removed and only the day-over-day change remains:

```mermaid
xychart-beta
    title "Series with daily seasonality (s=12, two cycles)"
    x-axis ["D1 0h","D1 2h","D1 4h","D1 6h","D1 8h","D1 10h","D1 12h","D1 14h","D1 16h","D1 18h","D1 20h","D1 22h","D2 0h","D2 2h","D2 4h","D2 6h","D2 8h","D2 10h","D2 12h","D2 14h","D2 16h","D2 18h","D2 20h","D2 22h"]
    y-axis "latency (ms)" 40 --> 170
    line [50, 45, 42, 55, 80, 120, 150, 155, 140, 110, 75, 55, 55, 50, 47, 60, 85, 125, 155, 160, 145, 115, 80, 60]
```

```mermaid
xychart-beta
    title "After seasonal differencing: Xₜ − Xₜ₋₁₂ (daily shape removed)"
    x-axis ["0h","2h","4h","6h","8h","10h","12h","14h","16h","18h","20h","22h"]
    y-axis "seasonal diff" 0 --> 10
    line [5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5]
```

The seasonal difference is roughly constant (~5 ms per day) — this is the trend component. Now ARIMA can model it easily.

### Full model: SARIMA(p,d,q)(P,D,Q)s

The full SARIMA model applies **both** a non-seasonal and a seasonal filter:

$$
\underbrace{\Phi_P(B^s)}_{\text{seasonal AR}} \; \underbrace{\varphi_p(B)}_{\text{AR}} \; \underbrace{\Delta_s^D \, \Delta^d}_{\text{differencing}} \; X_t \;=\; c \;+\; \underbrace{\Theta_Q(B^s)}_{\text{seasonal MA}} \; \underbrace{\theta_q(B)}_{\text{MA}} \; \varepsilon_t
$$

where $B$ is the **backshift operator**: $B \cdot X_t = X_{t-1}$, and $B^s \cdot X_t = X_{t-s}$.

**In plain words:** the model first removes trend (via $\Delta^d$) and seasonal pattern (via $\Delta_s^D$), then explains what remains using short-range memory (AR + MA at lag 1) and long-range seasonal memory (AR + MA at lag $s$).

**Parameter summary — 7 numbers define the model:**

| Parameter | Name | Controls | Typical values |
|-----------|------|----------|----------------|
| $p$ | AR order | How many recent values influence the next | 0–3 |
| $d$ | Differencing order | Trend removal | 0–1 |
| $q$ | MA order | How many recent errors influence the next | 0–3 |
| $P$ | Seasonal AR order | How many past *seasons* matter | 0–2 |
| $D$ | Seasonal differencing | Seasonal trend removal | 0–1 |
| $Q$ | Seasonal MA order | Error correction across seasons | 0–2 |
| $s$ | Seasonal period | Steps per cycle (e.g. 1440 for daily at 1-min step) | data-dependent |

---

## How parameters shape the prediction

### Experiment setup

Consider a metric — API latency in ms — measured every minute for 7 days. It has a daily seasonal pattern (peak at noon, dip at night) and some noise. We will show how changing each parameter affects the forecast.

### Effect of p (AR order)

$p$ controls the **short-term memory** — how strongly the most recent values influence the prediction.

| Model | Description | Forecast behavior |
|-------|-------------|-------------------|
| SARIMA(**0**,1,0)(0,1,0)₁₄₄₀ | No AR | Prediction = "today will change from yesterday exactly as yesterday changed from the day before." No short-term correction. |
| SARIMA(**1**,1,0)(0,1,0)₁₄₄₀ | AR(1) | Prediction also considers the most recent residual. If the last minute was unusually high, the forecast nudges upward. |
| SARIMA(**2**,1,0)(0,1,0)₁₄₄₀ | AR(2) | Considers two recent residuals. Captures short oscillations (e.g. a metric that bounces up-down-up). |

**Key insight.** Higher $p$ makes the forecast more responsive to what happened in the *last few minutes*. Too high → overfits to noise. Typical production value: $p = 1$ or $p = 2$.

The chart below shows the actual series (with a sudden spike at t8-t10) and predictions from two models. AR(0) ignores the spike entirely — its prediction is just the seasonal shape. AR(1) reacts and shifts its forecast up during and after the spike:

```mermaid
xychart-beta
    title "AR(0) vs AR(1): response to a spike"
    x-axis ["t1","t2","t3","t4","t5","t6","t7","t8","t9","t10","t11","t12","t13","t14","t15","t16"]
    y-axis "latency (ms)" 80 --> 170
    line "actual" [100, 105, 98, 103, 100, 97, 102, 140, 155, 145, 108, 103, 100, 98, 102, 99]
    line "AR(0) prediction" [100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100]
    line "AR(1) prediction" [100, 100, 104, 99, 102, 100, 98, 101, 132, 147, 138, 111, 105, 101, 99, 101]
```

AR(0) (flat line) has no short-term memory — it cannot react. AR(1) tracks the actual values with a one-step delay.

**Numerical example: AR(0) vs AR(1).**

Suppose the series has been differenced ($d=1$, $D=1$), and the recent differenced residuals are:

| $t$ | Residual $W_t$ |
|-----|-----------------|
| $t-3$ | +2.1 |
| $t-2$ | +3.0 |
| $t-1$ | +4.5 |

With $p=0$: $\hat{W}_t = c = 0$ (just the constant). Forecast: "the seasonal-differenced value is zero" → prediction equals the seasonal shape only.

With $p=1$, $\varphi_1 = 0.6$: $\hat{W}_t = 0.6 \times 4.5 = 2.7$. The model notices the recent upward drift and shifts the forecast up.

With $p=2$, $\varphi_1 = 0.5$, $\varphi_2 = 0.2$: $\hat{W}_t = 0.5 \times 4.5 + 0.2 \times 3.0 = 2.85$. Slightly different — the two-step memory smooths the recent trajectory.

### Effect of d (differencing order)

$d$ controls **trend handling**.

| $d$ | What gets removed | When to use |
|-----|-------------------|-------------|
| 0 | Nothing — series must already be stationary | Metric that fluctuates around a fixed mean (e.g., CPU idle %) |
| 1 | Linear trend | Metric that drifts up or down (e.g., growing request rate) |
| 2 | Quadratic trend | Very rare. Accelerating growth — almost never needed |

**Numerical example.**

Series: 100, 110, 120, 130 (linear trend: +10/step).

- $d=0$: model tries to fit AR/MA to 100, 110, 120, 130 — the mean is not constant, AR coefficients blow up or the fit is poor.
- $d=1$: differences are 10, 10, 10 — perfectly stationary. AR/MA can easily model this (residuals ≈ 0).

**Danger of $d=2$ when $d=1$ suffices:** Over-differencing introduces artificial oscillation. If the differences are already constant (10, 10, 10), second-differencing gives (0, 0) — not harmful here. But if the series has noise, over-differencing amplifies it.

### Effect of q (MA order)

$q$ controls **error correction memory** — how many past prediction mistakes feed back into the current prediction.

| Model | Description | Forecast behavior |
|-------|-------------|-------------------|
| SARIMA(1,1,**0**)(0,1,0)₁₄₄₀ | No MA | If yesterday's forecast was wrong by 50 ms, that error is forgotten immediately. |
| SARIMA(1,1,**1**)(0,1,0)₁₄₄₀ | MA(1) | Yesterday's error partially corrects today's forecast. If $\theta_1 = -0.4$ and the error was +50 ms (over-predicted), correction = $-0.4 \times 50 = -20$ ms. |
| SARIMA(1,1,**2**)(0,1,0)₁₄₄₀ | MA(2) | The last two errors contribute. Smooths the correction over a wider window. |

The chart below compares predictions with and without MA correction. The actual series shifts up at t6. Without MA ($q=0$), the model keeps under-predicting. With MA ($q=1$, $\theta=0.3$), each error feeds back into the next prediction, and the model catches up faster:

```mermaid
xychart-beta
    title "MA effect: error correction speeds up adaptation"
    x-axis ["t1","t2","t3","t4","t5","t6","t7","t8","t9","t10","t11","t12"]
    y-axis "latency (ms)" 90 --> 135
    line "actual" [100, 102, 99, 101, 100, 120, 122, 119, 121, 120, 118, 121]
    line "q=0 (no MA)" [100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100]
    line "q=1 (MA correction)" [100, 100, 101, 100, 101, 100, 106, 113, 116, 118, 119, 119]
```

Without MA the prediction stays flat at 100 (assuming AR-only model). With MA, each under-prediction error ($\varepsilon > 0$) pushes the next prediction upward, and the forecast converges toward the new level ~120 over several steps.

**Numerical example: MA(0) vs MA(1).**

Recent prediction errors: $\varepsilon_{t-2} = +8$, $\varepsilon_{t-1} = +12$ (model under-estimated by 12 ms last step).

With $q=0$: no correction. Forecast based only on AR terms.

With $q=1$, $\theta_1 = 0.3$: adds $0.3 \times 12 = 3.6$ to the forecast. Model: "I keep under-predicting, let me push the forecast up a bit."

### Effect of s (seasonal period)

$s$ is **not learned** — it is determined from the data before fitting. It defines the length of one seasonal cycle in data points.

| Step (Δt) | Seasonality | $s$ value |
|-----------|-------------|-----------|
| 1 min | Hourly | 60 |
| 1 min | Daily | 1 440 |
| 10 sec | Daily | 8 640 |
| 1 min | Weekly | 10 080 |

**What happens with wrong $s$?**

If the true pattern is daily ($s = 1440$) but you set $s = 60$ (hourly): the model will try to find a pattern that repeats every hour. It might find a weak one (or none), and the daily shape will leak into residuals — predictions will be poor.

If you set $s = 1440$ correctly: the seasonal differencing $X_t - X_{t-1440}$ removes the daily shape, leaving only the short-term and noise components for AR/MA to handle.

### Effect of P and Q (seasonal AR / MA)

These operate at the **seasonal lag** — they connect "same time today" with "same time yesterday" (or further back).

**Seasonal AR ($P=1$):**

$$
\hat{X}_t \;\text{depends on}\; X_{t-s} \quad\text{(same time, one season ago)}
$$

With $\Phi_1 = 0.8$: "3 PM today will be 80% of 3 PM yesterday (after removing trend)."

**Seasonal MA ($Q=1$):**

$$
\hat{X}_t \;\text{uses}\; \varepsilon_{t-s} \quad\text{(prediction error from the same time yesterday)}
$$

With $\Theta_1 = -0.5$: "If we over-predicted 3 PM yesterday by 10 ms, subtract $0.5 \times 10 = 5$ ms from today's 3 PM prediction."

**Numerical example: $P=0$ vs $P=1$.**

3 PM values over 3 days (after trend removal): 120, 125, 130.

With $P=0$: seasonal differencing handles the pattern mechanically ($X_t - X_{t-s}$ removes the daily shape), but there is no explicit dependence on yesterday's same-hour value.

With $P=1$, $\Phi_1 = 0.9$: the model directly says "3 PM today ≈ 0.9 × 3 PM yesterday", giving it a way to adapt when the 3 PM peak is gradually growing.

### Parameter cheat sheet

A quick reference for choosing parameters:

| Question about your data | Relevant parameter | Typical choice |
|---|---|---|
| Is there a trend (values drift up/down)? | $d$ | $d=1$ if yes, $d=0$ if no |
| Is recent past value informative? (sticky series) | $p$ | $p=1$ usually sufficient |
| Do prediction errors persist? | $q$ | $q=1$ for light correction |
| What is the repeating cycle length? | $s$ | Set from data: 60, 1440, etc. |
| Is there a seasonal trend (this week's peak > last week's)? | $D$ | $D=1$ if yes |
| Is "same time yesterday" informative? | $P$ | $P=1$ for clear daily patterns |
| Do seasonal prediction errors persist? | $Q$ | $Q=1$ for seasonal correction |

**The "airline model" SARIMA(0,1,1)(0,1,1)s** is the most common starting point in practice. It says:
- $d=1$: remove linear trend
- $q=1$: correct for yesterday's error
- $D=1$: remove seasonal pattern
- $Q=1$: correct for last season's error
- No AR terms ($p=0$, $P=0$): keep it simple

This works surprisingly well for many production metrics.

---

## Learning — how are parameters found?

### What "learning" means for SARIMA

The structure $(p,d,q)(P,D,Q)s$ is chosen beforehand (by the selector — see [anomaly-detection.md § Algorithm Selection Rules](anomaly-detection.md#algorithm-selection-rules)). **Learning** means finding the numeric values of:

- AR coefficients: $\varphi_1, \ldots, \varphi_p$
- MA coefficients: $\theta_1, \ldots, \theta_q$
- Seasonal AR coefficients: $\Phi_1, \ldots, \Phi_P$
- Seasonal MA coefficients: $\Theta_1, \ldots, \Theta_Q$
- Constant $c$
- Noise variance $\sigma^2_\varepsilon$

These are learned from the historical time series. The process has three steps.

### Step 1 — Differencing (remove trend and seasonality)

Before any optimization, the raw series $X_t$ is transformed:

$$
W_t = \Delta^d \, \Delta_s^D \, X_t
$$

For $d=1$, $D=1$, $s=1440$:

$$
W_t = (X_t - X_{t-1}) - (X_{t-1440} - X_{t-1441})
$$

This is a mechanical, deterministic step — no optimization involved.

**Worked example** ($d=1$, $D=1$, $s=4$ for simplicity):

| $t$ | $X_t$ | $X_t - X_{t-1}$ (regular diff) | $(X_t - X_{t-1}) - (X_{t-4} - X_{t-5})$ (seasonal diff) |
|-----|--------|------|------|
| 0 | 100 | — | — |
| 1 | 102 | 2 | — |
| 2 | 108 | 6 | — |
| 3 | 104 | -4 | — |
| 4 | 101 | -3 | — |
| 5 | 103 | 2 | $2 - 2 = 0$ |
| 6 | 110 | 7 | $7 - 6 = 1$ |
| 7 | 106 | -4 | $-4 - (-4) = 0$ |

The resulting $W_t$ values (0, 1, 0, ...) are now roughly stationary — both the upward trend and the repeating 4-step shape have been removed.

### Step 2 — Maximum Likelihood Estimation

Given the differenced series $W_t$, we need to find $\varphi$, $\theta$, $\Phi$, $\Theta$ that make the observed data **most probable**.

**Intuition.** Imagine you have a model that predicts each $W_t$. Each prediction has an error $\varepsilon_t = W_t - \hat{W}_t$. If the model is good, these errors should be small and normally distributed with variance $\sigma^2$.

The **likelihood** measures: "if the errors are truly $N(0, \sigma^2)$, how probable is it to see exactly the errors we got?"

$$
\mathcal{L}(\varphi, \theta, \Phi, \Theta, \sigma^2) = \prod_{t=1}^{n} \frac{1}{\sqrt{2\pi\sigma^2}} \exp\!\left(-\frac{\varepsilon_t^2}{2\sigma^2}\right)
$$

Taking the logarithm (for numerical convenience):

$$
\log \mathcal{L} = -\frac{n}{2}\log(2\pi\sigma^2) - \frac{1}{2\sigma^2}\sum_{t=1}^{n}\varepsilon_t^2
$$

**Maximizing log-likelihood** ≈ **minimizing $\sum \varepsilon_t^2$** (sum of squared prediction errors). It is similar to "find the coefficients that make the best predictions on the training data."

**Why not just minimize squared errors directly?** MLE also gives us the noise variance $\sigma^2$, which we need later to compute z-scores for anomaly detection.

### Step 3 — Optimization (BFGS)

The log-likelihood is a smooth function of the parameters $(\varphi, \theta, \Phi, \Theta)$. We find its maximum using **BFGS** — a gradient-based optimizer (quasi-Newton method).

```plantuml
@startuml
skinparam activity {
  BackgroundColor #EFEFEF
  BorderColor #555
}
title SARIMA Learning Flow
start
:Input: raw time series X_t;
:Apply differencing Δ^d Δ_s^D
  → stationary series W_t;
:Initialize parameters
  (φ, θ, Φ, Θ) ≈ 0;
repeat
  :Compute one-step predictions
   ĥW_t for each t using
   current (φ, θ, Φ, Θ);
  :Compute errors
   ε_t = W_t − ĥW_t;
  :Evaluate log-likelihood
   ℒ = −½ Σ ε_t² / σ² − ...;
  :Compute gradient ∂ℒ/∂params
   (analytically via Kalman filter);
  :BFGS update: adjust parameters
   in the direction of steepest ascent;
repeat while (not converged?) is (yes)
-> no;
:Store learned parameters +
  residual std σ_ε + in-sample
  predictions in baseline YAML;
stop
@enduml
```

**How many iterations?** Typically 10–50. Each iteration scans the entire series once → total cost is $O(n \cdot \text{iters} \cdot (p+q+P+Q)^2)$, where $n$ is the series length. For 20 000 points with a small model, this takes seconds.

### What gets stored after learning

After optimization converges, the following is saved to a YAML file:

| Stored value | Purpose |
|---|---|
| $\varphi_1 \ldots \varphi_p$ | AR coefficients |
| $\theta_1 \ldots \theta_q$ | MA coefficients |
| $\Phi_1 \ldots \Phi_P$ | Seasonal AR coefficients |
| $\Theta_1 \ldots \Theta_Q$ | Seasonal MA coefficients |
| $c$ | Constant term |
| $(p,d,q)(P,D,Q)s$ | Model structure |
| $\sigma_\varepsilon$ | Residual standard deviation |
| In-sample predicted values | For replaying predictions over the training window |
| Seasonal template $S[\text{phase}]$ | Per-phase average for pre-training-window backfill |
| Global mean $\bar{X}$ | Baseline level for pre-training-window backfill |
| Kalman filter state | Last state vector for out-of-sample forecasting |

---

## Inference — predicting one value

Given a trained model and a query time $t$, return $\hat{X}_t$. The chart below shows the three prediction zones: pre-training (seasonal template only), training window (Kalman-fitted values), and forecast (model extrapolation that decays toward the seasonal mean):

```mermaid
xychart-beta
    title "Three prediction zones: pre-window | training window | forecast"
    x-axis ["d1","d2","d3","d4","d5","d6","d7","d8","d9","d10","d11","d12","d13","d14","d15","d16"]
    y-axis "predicted value" 80 --> 140
    line "seasonal template (pre-window)" [105, 110, 108, 105, 110, 108, 105, 110, 108, 105, 110, 108, 105, 110, 108, 105]
    line "ARIMA-fitted (training window)" [0, 0, 0, 0, 100, 113, 107, 115, 122, 109, 118, 125, 112, 120, 0, 0]
    line "forecast (decays to seasonal)" [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 117, 112]
```

*Note: zeros represent zones where a given prediction method is not active.*

There are two modes.

### In-sample prediction (time inside training window)

If $t$ falls within the time range used for training, the predicted value was already computed during learning (the `fittedvalues` from the Kalman filter). We simply **look it up by index**:

$$
\text{idx} = \frac{t_{\text{epoch}} - t_{\text{start\_epoch}}}{\Delta t}
$$

$$
\hat{X}_t = \text{in\_sample\_predicted}[\text{idx}]
$$

This is an O(1) operation — no model computation needed.

**For times before the training window** (when the series is longer than the SARIMA training cap of 14 seasonal periods), the model returns a **seasonal template estimate**:

$$
\hat{X}_t = \bar{X} + S\bigl[t \bmod s\bigr]
$$

where $\bar{X}$ is the global mean and $S$ is the per-phase seasonal template computed from the full series. This captures the dominant periodic shape but lacks ARIMA short-term correction.

### Out-of-sample forecast (time after training window)

For a time $t$ beyond the last training point, the model **extends the Kalman filter forward**:

1. Compute how many steps ahead: $h = \lceil(t_{\text{epoch}} - t_{\text{last\_epoch}}) / \Delta t\rceil$
2. Run $h$ one-step forecasts using the stored ARIMA state
3. Add the seasonal component: $\hat{X}_t = \hat{W}_h + S\bigl[t \bmod s\bigr]$

Each forecast step uses the ARIMA recursion:

$$
\hat{W}_{t+h} = c + \sum_{i=1}^{p} \varphi_i \, \hat{W}_{t+h-i} + \sum_{j=1}^{q} \theta_j \, \hat{\varepsilon}_{t+h-j}
$$

where future errors $\hat{\varepsilon}$ are set to 0 (best guess = no shock), and past $\hat{W}$ values that fall inside the training window use actual values.

**Important.** The further ahead we forecast, the less reliable the prediction becomes — the AR/MA correction decays to zero and only the seasonal template remains. This is why SARIMA is best for short-horizon anomaly detection (scoring the *current* point), not long-range forecasting.

### Worked example: forecast one step ahead

Model: SARIMA(1,1,1)(0,1,0)₄ with $\varphi_1 = 0.6$, $\theta_1 = -0.3$, $c = 0$.

Known values:

| $t$ | $X_t$ | $\hat{X}_t$ | $\varepsilon_t$ |
|-----|--------|--------------|------------------|
| 8 | 115 | 113 | 2 |
| 9 | ? | ? | ? |

$s=4$, so $X_5 = 103$ (same phase, one season ago) and $X_9$ is unknown.

Step 1 — Last differenced value:
$$
W_8 = (X_8 - X_7) - (X_4 - X_3)
$$
Assume $X_7 = 112$, $X_4 = 101$, $X_3 = 104$:
$$
W_8 = (115 - 112) - (101 - 104) = 3 - (-3) = 6
$$

Step 2 — Predict next differenced value:
$$
\hat{W}_9 = c + \varphi_1 \cdot W_8 + \theta_1 \cdot \varepsilon_8 = 0 + 0.6 \times 6 + (-0.3) \times 2 = 3.0
$$

Step 3 — Invert the differencing:
$$
\hat{X}_9 = X_8 + (X_5 - X_4) + \hat{W}_9 = 115 + (103 - 101) + 3.0 = 120.0
$$

The model predicts 120.0 ms at time 9.

---

## Residual standard deviation and anomaly scoring

After the model is fitted, each in-sample prediction has an error $\varepsilon_t = X_t - \hat{X}_t$. The **residual standard deviation** summarizes how "noisy" the series is after removing trend and seasonality:

$$
\sigma_\varepsilon = \sqrt{\frac{1}{n-k}\sum_{t=1}^{n}\varepsilon_t^2}
$$

where $k$ is the number of estimated parameters (degrees of freedom correction).

The chart below shows SARIMA predictions (smooth curve), the actual values, and the $\pm 3\sigma$ band. The point at t10 breaks through the upper band — it is an anomaly:

```mermaid
xychart-beta
    title "Anomaly detection: actual vs predicted ± 3σ band"
    x-axis ["t1","t2","t3","t4","t5","t6","t7","t8","t9","t10","t11","t12","t13","t14","t15","t16"]
    y-axis "latency (ms)" 80 --> 170
    line "predicted" [100, 105, 115, 120, 118, 108, 100, 102, 112, 120, 117, 107, 100, 103, 113, 119]
    line "+3σ band" [115, 120, 130, 135, 133, 123, 115, 117, 127, 135, 132, 122, 115, 118, 128, 134]
    line "−3σ band" [85, 90, 100, 105, 103, 93, 85, 87, 97, 105, 102, 92, 85, 88, 98, 104]
    line "actual" [102, 107, 113, 122, 115, 110, 98, 104, 114, 155, 119, 105, 101, 105, 111, 120]
```

At t10 the actual value (155) is far above the upper band (135). The z-score: $(155 - 120) / 5 = 7.0$ — a clear anomaly.

**Anomaly scoring at inference time.** Given a new observation $(t, X_t)$:

$$
z_t = \frac{X_t - \hat{X}_t}{\sigma_\varepsilon}
$$

| $\lvert z_t \rvert$ | Interpretation |
|----------|---------------|
| < 2 | Normal — within typical noise |
| 2–3 | Elevated — worth watching |
| > 3 | Anomaly — outside 99.7% of expected variation |

**Example.** $\hat{X}_t = 120$, $\sigma_\varepsilon = 5$, observed $X_t = 138$.

$$
z_t = \frac{138 - 120}{5} = 3.6
$$

This is an anomaly — the actual value is 3.6 standard deviations above the prediction.

---

## Limitations and when SARIMA is not the right choice

| Limitation | Why it matters | Better alternative |
|---|---|---|
| **Single seasonality only** | SARIMA models one seasonal period $s$. If the metric has both daily *and* weekly patterns, it can only capture one. | Prophet (stacks multiple Fourier seasonalities) |
| **Requires dense, regular data** | The Kalman filter expects observations at every step. Sparse series (coverage < 70%) cause poor fits. | Prophet (continuous-time Fourier, gap-tolerant) |
| **Training window cap** | To keep training tractable, ARIMA fits on at most 14 seasonal periods. Longer history is summarized by the seasonal template (loses autocorrelation detail). | Holt-Winters (single-pass, no cap) |
| **Stationarity assumption** | After differencing, the series must be stationary. Abrupt level shifts (deployments, config changes) violate this. | Prophet (changepoint detection) |
| **No variance stabilization** | Assumes constant noise variance. If noise grows with level (heteroscedasticity), confidence intervals are wrong. | Prophet or log-transform preprocessing |

**When SARIMA is the best choice:** single strong seasonality (e.g., clear daily pattern), dense data (coverage ≥ 70%), at least 3 full seasonal cycles of history, and the metric does not have abrupt structural breaks. This covers a large share of RED/USE metrics in production APM systems.
