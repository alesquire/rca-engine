# Latency categorization (PROPOSED)

Status: proposed taxonomy and method for verification. Companion to [categorization.md](categorization.md); covers the **latency** metric of [step.1.27 §Substep 2](../../../plan/step.1.27.timeseries-classification.md). Categorization logic is shared with rate; only the pre-train is metric-specific.

## 1. Metric nature

1. Latency is one-sided: a method has a **floor** — its fastest execution — and an open upper tail.
2. The body is **log-normal**; the right tail follows a power law [[The baseline for response latency distributions, arXiv:0908.3432](https://arxiv.org/abs/0908.3432)].
   1. Consequence: all analysis is on `log` latency; the **median** (not mean) anchors the level.
3. The upper tail saturates at a **cap** (`value = 10.0000` exactly) — a timeout, censored data, not a level.
4. Seasonality is weak: latency tracks contention, not a customer day-curve.

## 2. Method: decomposition, not shape-matching

1. The industry decomposes a metric into **level + seasonal + spike + residual** [[Datadog, US 11816120](https://patents.google.com/patent/US11816120)], rather than matching a time-domain shape.
2. A short spike is a **click** (one slow request) = the spike component: an outlier, not an anomaly.
   1. Anomaly = a sustained change of level/seasonal vs. expectation; rare clicks (a few per hour) are ignored.
   2. Clicks are reported as descriptors (`click_factor` energy, `click-rate` per hour), never as a category.

![Clicks are outliers, ignored — not anomalies](images/latency-clicks-are-outliers.png)

Figure 1. Smooth bodies with rare clicks (red), stripped before categorizing.

3. The predictability axis is **forecastability**, not noise amplitude: how much of the body the level+seasonal components explain.
   1. `13` (tight-band but periodic) is forecastable; `22` (tighter band, structureless) is not — band width does not decide.
4. Forecastability is measured **out-of-sample** so a wandering baseline cannot be mistaken for structure: a daily profile built on half the days is scored on the held-out days.

$$R^2 = 1 - \frac{\operatorname{Var}(\text{held-out day} - \text{seasonal profile})}{\operatorname{Var}(\text{held-out day})}$$

![Latency forecastability: fitted forecast vs body](images/latency-forecastability.png)

Figure 2. Gray = log body, red = fitted level+seasonal. High R² tracks the body (smooth); flat red over jitter = noizy.

## 3. Categories

1. Three classes, by forecastability `R²` of the de-clicked log body.
2. No `rare`: latency never reaches zero (the floor is always present).
3. No `stairs`: stepped-looking series are wandering + noisy, not rock-solid segments → they fall into `noizy`.

| category | rule | de-clicked body | quality | members |
|---|---|---|---|---|
| **flat-rate** | `R²` ≈ 1, zero body variance | constant at the floor | highest | 1, 4, 5, 10, 18, 26, 31 |
| **smooth** | `R²` ≳ 0.4 | repeatable daily structure; forecastable | high → medium | 13, 20, 28, 33 |
| **noizy** | `R²` ≲ 0.4 | structureless or wandering body | low | 2, 3, 6, 7, 8, 9, 11, 12, 14, 15, 16, 17, 19, 21, 22, 23, 24, 25, 27, 29, 30, 32 |

![Latency flat-rate series](images/latency-cat-flat-rate.png)

Figure 3a. flat-rate — pinned at the floor.

![Latency smooth series](images/latency-cat-smooth.png)

Figure 3b. smooth — repeatable, forecastable body.

![Latency noizy series](images/latency-cat-noizy.png)

Figure 3c. noizy — structureless or wandering (incl. tight-band jitter like 22).

## 4. Quality

1. Quality is one-sided: only upward deviation is detectable; it tracks how forecastable the body is.
2. High for `flat-rate` (any lift off the floor is unmistakable) and `smooth` (deviation from the forecast); low for `noizy` (a real shift hides in the residual).
3. `9` is the low-quality limit: a wandering baseline, `R²` ≈ 0 — no forecast and no fixed band hold.
