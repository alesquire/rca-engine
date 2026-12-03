# Timeseries Categorization for Anomaly Detection

Categorize a non-negative `request-per-second` (RPS) metric into a shape class, and emit a `quality` score that bounds how well the shape can be predicted and how easily an anomalous value is detected.

## 1. Input contract

1. One series per file, columns `time` (unix seconds) and `value` (float, non-negative).
2. Sampling step `dt` and duration are **inferred per series**, never assumed; the reference set happens to be `dt = 60 s` over ≈ 19 days but the algorithm is transparent to both [§3.4].
   1. `dt` = median of consecutive `time` deltas.
   2. The dominant seasonal period is detected from the spectrum, not fixed at 24 h.
3. File name carries no information and is ignored [step.1.27 §Step input].
4. Origin is zero: `value = 0` is a valid measurement (no traffic), not a gap.
5. Seasonal features need ≥ 3 cycles of the dominant period; shorter series degrade gracefully (a window with no level shift reads as `flat-rate`, not `stairs`).

## 2. Categories

Five RPS shape classes select the [prototype detection policy](../../rca-engine-ru-slides/11-anomaly-classification.html).

| category | shape | detection strategy | typical predictability |
|---|---|---|---|
| `smooth` | strong daily seasonality, low noise | Holt-Winters with a ±10% tolerance around the forecast | high |
| `noizy` | daily seasonality buried in noise | Holt-Winters with a ±25% tolerance around the forecast | medium |
| `rare` | mostly zero, sparse non-zero events | fixed upper threshold without model fitting | low |
| `flat-rate` | single constant level, tiny jitter | fixed lower threshold without model fitting | high |
| `stairs` | piecewise-constant, level shifts | excluded from detection while level shifts remain unpredictable for the current model | level shifts outside model scope |

### 2.1 Generating process

Two physical sources produce the five shapes; the **source**, not the amplitude, sets the class.

| source | mechanism | shapes | temporal signature |
|---|---|---|---|
| **scheduled job → clustered service** | a regular caller hits a clustered service at a machine-set rate; a pod or balancer failure drops the rate briefly (`clicks`) | `flat-rate` (one constant level), `stairs` (instant level shifts) | rock-solid constant between drops: $x_i = x_{i-1}$, so $\rho_1 \to 1$, permutation entropy $\to 0$ |
| **stochastic customer demand** | independent customers arrive (Poisson); the per-interval count is a random draw | `smooth` (high volume → daily cycle, small relative noise), `noizy` (low volume → memoryless noise), `rare` (near-zero volume → mostly zero) | each sample is an independent draw: $\rho_1 \to 0$, permutation entropy $\to 1$ |

1. The job source is **deterministic**: between failures the rate holds a constant (or a piecewise constant for `stairs`) with **zero deviation** — `4 4 4 4 10 4 4 4` is a `flat-rate` with one drop, not noise.
2. The customer source is **stochastic Poisson**: count variance ≈ mean, so $\text{coefficient of variation} = 1/\sqrt{\lambda}$ — a **low-volume** stream (`noizy`, e.g. `5, 6, 22` arrivals per minute) is dominated by noise; the **same** source at high volume is `smooth`. This is why `noise_level` is multiplicative and a quiet series reads noisier [§6.1].
3. The classes are two sources at different settings: `smooth`/`noizy`/`rare` are one source at high / low / near-zero volume; `flat-rate`/`stairs` are one source at zero / `N` changepoints [§2.3].
4. The decisive measurement is therefore **temporal dependence**, not dispersion: a low-amplitude memoryless stream (`cv` tiny, every sample an independent draw) is `noizy`, never `flat-rate` — caught by `permutation_entropy` [§3], which dispersion features miss.

### 2.2 Representative shapes

One real reference file per category, plotted at full resolution (every sample).

![Representative source series](images/category-waveforms.png)

### 2.3 Classification is soft

1. A series may show symptoms of several classes; output is a probability vector, not a hard label.
2. `noizy` is `smooth` at lower volume: the same Poisson source, with the daily cycle buried once $1/\sqrt{\lambda}$ noise dominates [§2.1].
3. `flat-rate` is `stairs` with zero changepoints; both belong to the deterministic, level-based family.
4. The five classes are kept distinct because each selects a different detection strategy [§2 table].

## 3. Feature set

Ten core features per series: two distributional, two from the Fourier spectrum, one from the rolling-median baseline, two from the time domain (autocorrelation, ordinal complexity), and three macro-scale shape descriptors (the classifier adds `noise_level`, `click_factor`, and `daily_seasonality` from §6). Every feature has a self-descriptive name and an exact formula; none needs a model fit.

| feature | domain | formula | separates |
|---|---|---|---|
| `zero_fraction` | distribution | $\dfrac{1}{n}\sum_{i=1}^{n}\mathbb{1}[\,x_i = 0\,]$ | `rare`, `noizy` from the rest |
| `coefficient_of_variation` | distribution | $\dfrac{\text{std}}{\text{mean}}$ | `flat-rate` (very low) |
| `spectral_entropy` | Fourier | $-\dfrac{1}{\ln m}\sum_{j=1}^{m} p_j \ln p_j$ | structured (`smooth`,`stairs`) vs noise (`rare`,`flat-rate`) |
| `seasonal_power` | Fourier | $\dfrac{1}{T}\sum_{j \in \text{seasonal band}} P_j$ | `smooth`,`noizy` (seasonal) |
| `level_variation` | structure | $\operatorname{Var}(\text{level}) / \operatorname{Var}(x)$, level = 1-day rolling median | `stairs` (level shifts, any count) |
| `cycle_autocorrelation` | time | $\dfrac{\sum_{i} (x_i-\text{mean})(x_{i-\ell}-\text{mean})}{\sum_{i} (x_i-\text{mean})^2}$ | `flat-rate`,`rare` (low) vs `smooth`,`stairs` |
| `permutation_entropy` | time (ordinal) | $-\dfrac{1}{\ln d!}\sum_{\pi} q_\pi \ln q_\pi$, $q_\pi$ = frequency of ordinal pattern $\pi$ over length-$d$ windows ($d = 4$) | **deterministic** job (`flat-rate`,`stairs`: low) vs **stochastic** demand (`noizy`,`smooth`: high) [§2.1] |
| `envelope_roughness` | macro shape | $\ln\!\big(1 + \mathrm{RMS}(\Delta^2 \bar{x}) / \operatorname{std}(\bar{x})\big)$, $\bar{x}$ = 1 h moving average | clean daily bump (`smooth`: ~0.00) vs erratic envelope (`noizy`: high) [§3.5] |
| `peak_prominence` | macro shape | top-$0.5\%$ share of de-seasonalized energy $\sum_{\text{top}}r^2 / \sum r^2$ | one dominant outlier peak (`smooth`/`rare`/`flat-rate`) vs none (`noizy`) |
| `floor_clipping` | macro shape | fraction of samples flat against the lowest 5% of the range | calm/zero baseline (`smooth`,`rare`) vs a floor that keeps jittering (`noizy`) |

Symbols, each with its own formula:

| symbol | definition |
|---|---|
| $x_i$ | the `i`-th value; $n$ the sample count |
| $\text{mean}$ | $\frac{1}{n}\sum_i x_i$ |
| $\text{std}$ | $\sqrt{\frac{1}{n}\sum_i (x_i-\text{mean})^2}$ |
| $\text{duration}$ | $n \cdot dt$, where $dt$ = median timestamp delta |
| $P_j$ | power at spectral bin `j`: $\lvert \text{FFT}(w\cdot(x-\text{mean}))_j\rvert^2$, Hann window $w$, bin 0 (DC) set to 0; $m$ = number of bins; $T=\sum_j P_j$ |
| $p_j$ | normalized power $P_j/T$ (the spectral probability used by the entropy) |
| $\text{period}_j$ | $1/\text{freq}_j$, the physical period of bin `j` |
| $\text{dominant period}$ | $\text{period}_j$ of the strongest peak among bins with $\text{period}_j \le \text{duration}/3$ and $\ge 10\,dt$ |
| seasonal band | bins within $\pm 15\%$ of the dominant period and its sub-harmonics ($/2,/3$) |
| $\ell$ | autocorrelation lag in samples = round$(\text{dominant period}/dt/24)$, i.e. one-24th of a cycle |
| $\pi,\,q_\pi$ | an ordinal pattern (the permutation that sorts a length-$d$ window, ties by position) and its relative frequency; $d=4$ embedding dimension, $d!=24$ patterns |
| $\mathbb{1}[\cdot]$ | indicator: 1 if true, else 0 |

### 3.1 Measured separation

Means over all labeled files; each row is dominated by one or two features (bold) that place the class.

| category | `zero_fraction` | `coefficient_of_variation` | `permutation_entropy` | `spectral_entropy` | `seasonal_power` | `level_variation` | `cycle_autocorrelation` |
|---|---|---|---|---|---|---|---|
| `smooth` | 0.00 | 0.64 | **0.96** | 0.21 | **0.81** | 0.18 | 0.94 |
| `noizy` | **0.19** | 1.02 | 0.71 | 0.62 | **0.38** | 0.13 | 0.45 |
| `rare` | **0.97** | 12+ | 0.04 | 0.86 | 0.07 | 0.03 | 0.11 |
| `flat-rate` | 0.00 | **0.03** | **0.29** | 0.87 | 0.19 | 0.00 | 0.36 |
| `stairs` | 0.00 | 0.29 | 0.47 | 0.20 | 0.12 | **0.96** | 0.89 |

### 3.2 How the Fourier spectrum drives the decision

The periodogram is plotted as **relative power** (each $P_j$ divided by total power $T$) on a **log period** axis — normalizing removes the signal level so the shapes are directly comparable, and the log axis exposes structure from minutes to weeks. The five categories are visibly distinct:

![Normalized periodograms](images/category-periodograms.png)

Three numbers are extracted from this spectrum, and how:

1. **`dominant_period`** — the period of the strongest peak among bins that repeat ≥ 3 times in the series (`period ≤ duration/3`) and are slower than high-frequency noise (`period ≥ 10·dt`). For `smooth`/`noizy` it lands at **1.00 day** automatically (green line); for the others no real peak exists.
2. **`spectral_entropy`** — the flatness of the normalized spectrum $\{p_j\}$. A few sharp peaks ⇒ low entropy (`smooth` 0.21, `stairs` 0.20); a flat spectrum ⇒ high entropy (`rare` 0.86, `flat-rate` 0.87). It answers "is there *any* tonal structure?"
3. **`seasonal_power`** — the fraction of power inside the seasonal band (the blue strip around the dominant period and its sub-harmonics). High ⇒ a daily cycle carries the energy (`smooth` 0.81, `noizy` 0.38); ≈ 0 otherwise.
4. **`low_frequency_power`** (the orange strip, periods > duration/2) is a *visual* level-shift indicator: a single shift dumps energy at the lowest frequency. It is **not** a classifier feature, because a many-shift staircase spreads its energy across shorter periods and scores low. The classifier instead uses **`level_variation`** [§3 table], the variance share of the rolling-median baseline, which is **0.96 for every `stairs` series regardless of shift count** (see `57.csv`, an 8-shift staircase) and ≤ 0.18 elsewhere.
5. Decision: low entropy + high `seasonal_power` ⇒ seasonal family; high `level_variation` ⇒ `stairs`; high entropy with low `level_variation` ⇒ structureless, split first by **`permutation_entropy`** (deterministic `flat-rate` low vs memoryless `noizy` high [§2.1]), then by `zero_fraction` (`rare`) and `coefficient_of_variation`.

### 3.3 Methods considered

Each candidate was measured on the labeled set; adoption is by discriminative power against cost.

| method | output | result | decision |
|---|---|---|---|
| FFT periodogram | `spectral_entropy`, `seasonal_power` | clean separation, O(n log n) | **adopted** — the structural core |
| Baseline variance share | `level_variation` | `stairs` 0.90–1.00 (any shift count) vs ≤ 0.24 elsewhere | **adopted** — the stairs feature |
| Cycle-lag autocorrelation | `cycle_autocorrelation` | isolates `flat-rate`/`rare` (≈0.13) vs `smooth`/`stairs` (≈0.9) | **adopted** |
| Permutation entropy (Bandt–Pompe, order 4) | `permutation_entropy` | separates deterministic job (`flat-rate`/`stairs` ≤ 0.47) from memoryless demand (`noizy` 0.71); amplitude-blind, so low-amplitude noise is still noise | **adopted** — the deterministic-vs-stochastic axis [§2.1] |
| Mean-crossing rate / lag-1 autocorrelation $\rho_1$ | crossings, $\rho_1$ | agree with `permutation_entropy` on every file (job ≈ 0 crossings, $\rho_1>0$; demand high crossings, white noise $\rho_1<0$) | **corroboration only** — redundant with `permutation_entropy` |
| Spectral low-frequency power | `low_frequency_power` | high only for *few-shift* `stairs` (0.55); misses many-shift (`57.csv` 0.18) | computed as a periodogram diagnostic, **not** a classifier feature |
| STL decomposition | seasonal/trend strength | matches `seasonal_power` | **cross-check only** — > 10 min/file on full series; shown in notebook on a downsample (the source data has no trend, so the STL trend panel is not used) |
| ADF / KPSS stationarity | unit-root p-values | `stairs` uniquely non-stationary (ADF p 0.49, KPSS p 0.01) | rejected — redundant with `level_variation` |
| Changepoint count (hourly median) | level-shift count | `stairs` count 0–8, inconsistent | rejected — noisy; `level_variation` is the reliable proxy |
| Roughness (mean \|Δx\| / std) | smoothness | overlaps `cycle_autocorrelation`; unstable when `std` tiny | rejected — superseded |

1. The frequency domain supplies two of the six core features (`spectral_entropy`, `seasonal_power`); STL and stationarity are retained as visual confirmations in the notebook, not as production features.
2. Production features avoid per-file model fits (STL, ADF) so categorization stays fast on arbitrary folders [step.1.27 §5].

### 3.4 Transparency to sampling step and duration

All features are invariant to `dt` and length by construction, not by tuning (the classifier also uses `noise_level`, `click_factor`, and `daily_seasonality` from §6, which are likewise transparent).

| feature | invariance mechanism |
|---|---|
| `zero_fraction`, `coefficient_of_variation` | pure distribution statistics — independent of `dt` and sample count |
| `spectral_entropy` | entropy of the normalized spectrum — scale-free |
| `seasonal_power` | spectral band defined in **physical period** (dominant period), converted via inferred `dt` |
| `level_variation` | variance ratio of the 1-day rolling-median baseline — both windows scale with `dt` |
| `cycle_autocorrelation` | autocorrelation at a **physical lag** = dominant period / 24, not a fixed sample lag |
| `permutation_entropy` | ordinal-pattern entropy — amplitude-blind and a pure ratio in $[0,1]$; the deterministic/stochastic verdict is preserved under resampling |

1. Validated empirically: resampling the reference set to `dt = 300 s` (5× coarser) changes every feature mean by ≤ 0.07; the class separation is preserved.
2. Truncation shortens frequency resolution and can move an event out of the window; this changes the label correctly (a `stairs` window with no visible shift is `flat-rate`), it is not a defect.

### 3.5 Macro-scale separation: `smooth` vs `noizy`

The `smooth`/`noizy` boundary is **not** a per-sample question. Two series can share the same `noise_level`, `coefficient_of_variation`, `daily_seasonality`, and day-lag autocorrelation yet differ by class — the distinction lives at the **daily-envelope** scale, where the eye reads it.

![smooth/90 vs noizy/96](images/smooth-vs-noizy-envelope.png)

| | [`smooth/90`](../../../data/timeseries/rate/smooth/90.csv) | [`noizy/96`](../../../data/timeseries/rate/noizy/96.csv) |
|---|---|---|
| `noise_level` (per-sample) | 0.21 | 0.18 — **indistinguishable** |
| `envelope_roughness` | **0.004** (clean repeating bump) | 0.009 (erratic) |
| `peak_prominence` | **0.205** (a 6× outlier spike) | 0.076 (no real peak) |
| `floor_clipping` | **0.62** (calm flat nights) | 0.27 (jitters at the floor) |

1. The two are twins on every per-sample and spectral feature; the second-difference `noise_level` even rates `90` *noisier*. None of those features can separate them.
2. The three macro descriptors do: `90` is a clean reproducible daily bump with one outlier peak on a calm baseline; `96` is an erratic envelope with no dominant peak that keeps jittering at its floor.
3. `envelope_roughness` smooths over the per-sample jitter (1 h moving average) and measures the curvature of what remains — the daily *shape*, not its texture [§3 table].
4. The three features are dt-transparent: the smoothing window is 1 h of physical time, the peak tail is a sample fraction, and the floor band is a fraction of the value range.

## 4. Classification method

Two separate steps. **Pre-training** fits a multinomial **logistic regression** on the labeled features and writes its coefficients to `pretrain.yaml` [§7]. **Categorization** loads only `pretrain.yaml` and an arbitrary series — it never touches the training set. The thirteen features are `[zero_fraction, coefficient_of_variation, spectral_entropy, seasonal_power, level_variation, cycle_autocorrelation, noise_level, click_factor, daily_seasonality, permutation_entropy, envelope_roughness, peak_prominence, floor_clipping]`; `permutation_entropy` separates the deterministic job (`flat-rate`/`stairs`) from memoryless demand (`noizy`) even at low amplitude [§2.1], the three macro descriptors separate `smooth` from `noizy` at the envelope scale where per-sample noise cannot [§3.5], `click_factor` separates the impulsive `rare` series, and `level_variation` places `stairs` regardless of shift count.

### 4.1 Pipeline

```plantuml
@startuml
skinparam monochrome true
skinparam shadowing false
start
partition "Pre-train (once)" {
  :extract 13 features for every labeled series;
  :standardize (record mean, std);
  :fit logistic regression -> weights W, intercepts b;
  :write standardization + W + b to pretrain.yaml;
}
partition "Categorize (per series)" {
  :read pretrain.yaml (no training data);
  :extract 13 features of x;
  :standardize with stored mean, std;
  :scores = W . standardized + b;
  :factor_c = softmax(scores);
  :category = argmax_c factor_c;
  :quality = daily_seasonality * (1 - noise_level);
}
stop
@enduml
```

### 4.2 Factors

1. Standardize each feature with the pre-train mean and std; `coefficient_of_variation` enters as $\log(1+\text{coefficient of variation})$ first, so the heavy `rare` tail does not swamp the `flat-rate` signal.
2. Linear score per class `c`: $s_c = \mathbf{W}_c \cdot \mathit{standardized} + b_c$, with weight row $\mathbf{W}_c$ and bias $b_c$ from `pretrain.yaml`.
3. Per-class factor is the softmax of the scores:
   $$\text{factor}_c = \frac{e^{s_c}}{\sum_{k} e^{s_k}}$$
4. `category` is the class with the maximal factor; the factor vector sums to 1 [step.1.27 §result].

### 4.3 Why logistic regression

1. The model is **compact coefficients** (a `5 × 13` weight matrix + 5 biases), not a copy of the training set — categorization reads numbers, never the labelled examples.
2. It learns per-feature weights, so it resolves the boundary cases a centroid cannot: e.g. `15.csv` is seasonal but noisy, and the model down-weights its `smooth`-like seasonality against its high `noise_level` to land it in `noizy`.
3. Self-consistency is 1.00 and leave-one-out is 0.99; the macro descriptors [§3.5] resolve the `smooth`/`noizy` envelope boundary that per-sample noise alone could not.
4. Re-training after a label correction is just moving the file between folders and re-running pre-training.

## 5. Quality

`quality ∈ [0, 1]` answers one question: **if a single point were off-band, would it be obvious by eye?**

$$\text{quality} = \text{daily seasonality} \cdot (1 - \text{noise level})$$

| category | quality | why |
|---|---|---|
| `smooth` | high (~0.6) | a clean daily curve makes a deviation stand out |
| `noizy` | low (~0.2) | an outlier hides inside the noise |
| `flat-rate`, `stairs` | low (~0.05) | no seasonal context — a deviation cannot be judged as important |
| `rare` | low (~0.1) | sparse and intermittent; nothing to compare an outlier against |

1. Both poles required: a strong daily pattern (predictable expected value) **and** a tight noise band.
2. Pure sine → `daily_seasonality → 1`, `noise_level → 0` ⇒ `quality → 1`; white noise → `noise_level → 1` ⇒ `quality → 0` [step.1.27 §quality].

## 6. Descriptive factors

Four `[0, 1]` factors describe the series independently of its class. Two seasonal factors build on an additive split; two high-frequency factors (`noise_level`, `click_factor`) split the fast band into hiss and clicks.

$$x = \text{level} + \text{daily} + \text{weekly} + \text{residual}$$

| component | definition |
|---|---|
| `level` | rolling median of `x` over a ≈1-day window — the local baseline that follows step changes and the weekly level. The source data has **no slow trend**, so this is a baseline, not a trend line. |
| `daily` | profile of `x − level` folded at 1 day: the mean value for each time-of-day, tiled back over the series |
| `weekly` | profile of `x − level − daily` folded at 7 days, kept only when ≥ 3 full weeks exist |
| `residual` | the remainder `x − level − daily − weekly` |

| factor | meaning | formula |
|---|---|---|
| `daily_seasonality` | share of variance from the 24 h cycle | $\operatorname{Var}(\text{daily}) / \operatorname{Var}(x)$ |
| `weekly_seasonality` | day-of-week effect on the daily level (chance-corrected) | $\text{adjusted }R^2 \cdot \min\!\big(1,\ \tfrac{\text{daily seasonality}}{0.1}\big)$ |
| `noise_level` | high-frequency hiss relative to level | $\dfrac{\sigma}{\sigma + \text{level}}$ |
| `click_factor` | relative energy of impulsive transients | $\dfrac{\sum_{i \in C}(\Delta^2 x_i)^2 / 6}{\sum_i x_i^2}$ |

1. `weekly_seasonality` is the **adjusted** R² of a day-of-week grouping of the per-day means: the adjustment removes the inflation a 7-way grouping gives with few weeks, so a flat series scores ~0 while a real weekday/weekend pattern scores high (`39.csv` → 0.99). It returns `0` below 2 full weeks.
   1. Adjusted $R^2 = 1 - (1-R^2)\,\dfrac{D-1}{D-7}$, with `D` = number of full days and 7 day-of-week groups.
   2. Weekly requires daily: the `min(1, daily_seasonality/0.1)` factor forces no weekly seasonality when there is no daily cycle.

### 6.1 Noise vs clicks

The fast band of a `rate` metric holds two physically distinct phenomena — the same split a vinyl-record restorer makes between **hiss** (de-noising) and **pops** (de-clicking):

| phenomenon | factor | character | restoration analogy |
|---|---|---|---|
| **noise** | `noise_level` | an almost-constant random signal, energy concentrated at high frequency, the same pattern along the whole series | surface hiss |
| **clicks** | `click_factor` | rare short transients with a large amplitude jump, sparse against an otherwise clean signal | scratch pops |

1. The high-frequency band is the **second difference** $\Delta^2 x_i = x_{i+1} - 2x_i + x_{i-1}$: any locally-linear (smooth) segment cancels to ≈ 0, with no window or `dt` parameter.
2. The hiss scale `σ` is the **de-clicked** standard deviation of $\Delta^2 x$: samples beyond `6σ` are dropped and `σ` recomputed (3 passes), then $\sigma = \text{std}_{\text{de-clicked}}(\Delta^2 x)/\sqrt{6}$ (the $\sqrt{6}$ is the white-noise second-difference factor). Clicks never inflate the hiss.
3. `noise_level` is **multiplicative** — hiss relative to the signal level: noise amplitude on a `rate` metric scales with amplitude, and a **quiet** series reads noisier than a **loud** one of the same shape ([smooth/91](../../../data/timeseries/rate/smooth/91.csv), mean 20, scores above the loud [smooth/78](../../../data/timeseries/rate/smooth/78.csv), mean 190).
4. Reference poles: a pure sine / constant has $\Delta^2 x = 0$ ⇒ `noise_level = 0`; white noise ⇒ `noise_level → 1`.
5. `click_factor` is the impulse set `C = {i : |Δ²xᵢ| > 6σ}` energy over the signal energy: sparse spikes on a near-zero floor (`rare`) score high while their hiss stays ≈ 0, so `rare` separates as *clicks*, not noise.
6. The two are independent: [smooth/79](../../../data/timeseries/rate/smooth/79.csv) has the lowest hiss of its group yet the highest `click_factor` — visually clean with a few fallouts.

| category | `noise_level` (median, range) | `click_factor` (median, range) | reads as |
|---|---|---|---|
| `smooth` | 0.019 (0.003–0.21) | 0.0001 (0–0.0005) | clean record |
| `noizy` | 0.185 (0.044–0.52) | 0.0044 (0–0.14) | hiss |
| `rare` | 0.000 (0–0.08) | 0.159 (0.08–0.77) | clicks, no hiss |
| `flat-rate` | 0.000 (0–0.009) | 0.0001 (0–0.0002) | rock-solid constant + drops |
| `stairs` | 0.007 (0–0.06) | 0.0001 (0–0.0001) | level steps |

## 7. Pre-train artifact

`pretrain.yaml` is the entire hand-off between the two steps: pre-training writes it, categorization reads it and nothing else. It holds only **coefficients** — no training series, no labels — so it stays small (≈ 100 lines) and human-readable.

| key | shape | content | used by categorization to… |
|---|---|---|---|
| `features` | 13 strings | ordered feature names the coefficients correspond to | confirm/order the extracted feature vector |
| `standardization.mean` | 13 floats | per-feature mean over the training set | centre each feature: $\text{standardized}=(\text{feature}-\text{mean})/\text{std}$ |
| `standardization.std` | 13 floats | per-feature std over the training set | scale each feature (same line) |
| `model.classes` | 5 strings | class order of the coefficient rows | label the score/probability of each row |
| `model.coefficients` | 5 × 13 floats | logistic-regression weight matrix `W` (standardized space) | linear score $s_c=\mathbf{W}_c\cdot\text{standardized}+b_c$ |
| `model.intercepts` | 5 floats | per-class bias `b` | the `+ b_c` term of the score |
| `quality` | string | the formula `daily_seasonality * (1 - noise_level)` | documents how `quality` is computed from the extracted factors |
| `meta` | mixed | training counts per class, `regularization_C`, feature-extraction params (`season_band`, `subharmonics`, `weekly_detect_min_weeks`, …) | provenance only; not required to categorize |

1. Categorization is fully determined by `standardization` + `model`: `scores = coefficients · standardized + intercepts`, then `softmax` [§4.2]. Nothing else is consulted.
2. The thirteen `features` are computed from the input series alone — `dt` and the dominant period are inferred per series [§3.4], so no sampling-step or duration constant is stored.
3. `quality` carries no trained coefficients; it is a fixed function of two already-extracted factors, recorded as a string for transparency.
4. To retrain, fix the labels (move a file between category folders) and re-run pre-training; only the numbers in this file change.
