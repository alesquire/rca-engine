"""Feature extraction for timeseries categorization.

All features are transparent to sampling step `dt` and series duration: `dt` is
inferred from the timestamps, the dominant period `P*` is detected from the
spectrum, and every band is expressed in physical time. See
`analysis/anomaly-detection/categorization.md` §3.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Tuple

import numpy as np
from scipy.ndimage import median_filter, uniform_filter1d

# category names
CATEGORIES: List[str] = ["smooth", "noizy", "rare", "flat-rate", "stairs"]

# feature-extraction parameters (stored in pretrain.yaml meta, never per-dataset constants)
SEASON_MIN_CYCLES: float = 3.0      # dominant period must repeat at least this many times
SEASON_MIN_LAG_FACTOR: float = 10.0  # and be slower than this many samples (reject HF noise)
SEASON_BAND: float = 0.15           # +/-15% band around P* and sub-harmonics
SUBHARMONICS: Tuple[float, ...] = (1.0, 2.0, 3.0)
SMOOTHNESS_LAG_DIVISOR: float = 24.0  # autocorrelation lag = P* / 24 (physical)
FALLBACK_LAG_SECONDS: float = 3600.0  # 1 hour, when no period is detected
SECONDS_PER_DAY: float = 86400.0
WEEKLY_MIN_WEEKS: float = 3.0       # weekly profile removal (noise structure) needs this many weeks
WEEKLY_DETECT_MIN_WEEKS: float = 2.0  # day-of-week weekly strength needs this many full weeks, else 0
WEEKLY_REQUIRES_DAILY: float = 0.1  # weekly is suppressed unless daily seasonality reaches this share
DAYS_PER_WEEK: int = 7
SECONDS_PER_WEEK: float = 7.0 * SECONDS_PER_DAY
NOISE_CLICK_SIGMA: float = 6.0      # an impulse (click) is a sample beyond this many robust HF sigmas
NOISE_DECLICK_PASSES: int = 3       # iterations removing impulses before measuring the hiss scale
SECOND_DIFF_WHITE_FACTOR: float = 6.0  # Var(2nd difference)/Var = 6 for white noise
PERMUTATION_ORDER: int = 4          # embedding dimension d of the Bandt-Pompe permutation entropy
ENVELOPE_WINDOW_SECONDS: float = 3600.0  # smoothing window (1 h) that isolates the daily envelope
PEAK_TOP_FRACTION: float = 0.005    # fraction of samples defining the dominant-peak tail (top 0.5%)
FLOOR_BAND_FRACTION: float = 0.05   # the floor = lowest 5% of the value range
FLOOR_FLAT_FRACTION: float = 0.01   # a sample is flat if |dx| < this fraction of the value range


@dataclass
class FeatureVector:
    """Per-series features. Every field has a self-descriptive name."""
    file_name: str
    sample_count: int               # number of samples n
    sampling_interval: float        # seconds between samples (median timestamp delta)
    mean: float                     # arithmetic mean of the values
    std: float                      # standard deviation of the values
    zero_fraction: float            # share of samples equal to 0
    coefficient_of_variation: float  # std / mean
    permutation_entropy: float      # ordinal complexity: 0 = deterministic/dwelling, 1 = memoryless
    spectral_entropy: float         # spectrum flatness (0 = a few tones, 1 = white noise)
    seasonal_power: float           # power fraction in the dominant-period band
    low_frequency_power: float      # power fraction at periods longer than half the series
    level_variation: float          # variance share carried by the rolling-median baseline (stairs)
    cycle_autocorrelation: float    # autocorrelation at lag = dominant_period / 24
    dominant_period_days: float     # detected dominant period in days (nan if none)
    daily_seasonality: float        # variance share of the 24 h cycle (0..1)
    weekly_seasonality: float       # day-of-week strength, 0 if no daily cycle (0..1)
    noise_level: float              # high-frequency hiss relative to level (0..1)
    click_factor: float             # relative energy of impulsive transients / clicks (0..1)
    envelope_roughness: float       # curvature of the 1 h envelope: smooth bump (low) vs erratic (high)
    peak_prominence: float          # share of de-seasonalized energy in the top 0.5% samples (dominant peak)
    floor_clipping: float           # share of samples flat against the low floor (calm baseline)

    def standardized_input(self) -> np.ndarray:
        """Feature vector fed to the classifier; the coefficient of variation is log-compressed.

        Stairs are placed by `level_variation` (variance share of the baseline), which is
        robust to the number of level shifts, rather than by the spectral `low_frequency_power`.
        """
        return np.array([self.zero_fraction, np.log1p(self.coefficient_of_variation),
                         self.spectral_entropy, self.seasonal_power, self.level_variation,
                         self.cycle_autocorrelation, self.noise_level, self.click_factor,
                         self.daily_seasonality, self.permutation_entropy,
                         self.envelope_roughness, self.peak_prominence, self.floor_clipping],
                        dtype=float)

    @property
    def quality(self) -> float:
        """Outlier visibility: would a single off-band point be obvious by eye?

        High only when a strong daily pattern makes the expected value predictable
        AND the noise band is tight: `daily_seasonality · (1 − noise_level)`. Noisy
        signals hide outliers; flat/sparse signals lack the seasonal context to judge
        whether a deviation matters.
        """
        return float(max(0.0, min(1.0, self.daily_seasonality * (1.0 - self.noise_level))))


FEATURE_NAMES: List[str] = [
    "zero_fraction", "log_coefficient_of_variation", "spectral_entropy", "seasonal_power",
    "level_variation", "cycle_autocorrelation", "noise_level", "click_factor", "daily_seasonality",
    "permutation_entropy", "envelope_roughness", "peak_prominence", "floor_clipping",
]


@dataclass
class Decomposition:
    """Additive structure split of a series: x ≈ level + daily + weekly + residual."""
    level: np.ndarray
    daily: np.ndarray
    weekly: np.ndarray
    residual: np.ndarray


class FeatureExtractor:
    """Compute the categorization feature vector from one timeseries."""

    def extract(self, times: np.ndarray, values: np.ndarray, file_name: str = "") -> FeatureVector:
        t: np.ndarray = np.asarray(times, dtype=float)
        x: np.ndarray = np.asarray(values, dtype=float)
        sample_count: int = len(x)
        sampling_interval: float = float(np.median(np.diff(t))) if sample_count > 1 else 1.0
        mean: float = float(np.mean(x))
        std: float = float(np.std(x))
        zero_fraction: float = float(np.mean(x == 0.0))
        coefficient_of_variation: float = std / mean if mean > 0 else 0.0
        permutation_entropy: float = self._permutation_entropy(x)

        if std == 0.0 or sample_count < 4:
            return FeatureVector(
                file_name, sample_count, sampling_interval, mean, std, zero_fraction,
                coefficient_of_variation, permutation_entropy, spectral_entropy=1.0,
                seasonal_power=0.0, low_frequency_power=0.0, level_variation=0.0,
                cycle_autocorrelation=0.0, dominant_period_days=float("nan"),
                daily_seasonality=0.0, weekly_seasonality=0.0, noise_level=0.0, click_factor=0.0,
                envelope_roughness=0.0, peak_prominence=0.0, floor_clipping=0.0)

        spectrum, period_seconds, duration_seconds = self._spectrum(x, sampling_interval)
        spectral_entropy: float = self._spectral_entropy(spectrum)
        dominant_period: float = self._dominant_period(
            spectrum, period_seconds, duration_seconds, sampling_interval)
        seasonal_power: float = self._seasonal_power(spectrum, period_seconds, dominant_period)
        low_frequency_power: float = float(
            spectrum[period_seconds > duration_seconds / 2.0].sum() / spectrum.sum())
        cycle_autocorrelation: float = self._cycle_autocorr(
            x, mean, sampling_interval, dominant_period)
        daily, weekly, noise, level_variation, click = self._descriptive_factors(x, sampling_interval)
        envelope_roughness: float = self._envelope_roughness(x, sampling_interval)
        peak_prominence: float = self._peak_prominence(x, sampling_interval)
        floor_clipping: float = self._floor_clipping(x)

        return FeatureVector(
            file_name, sample_count, sampling_interval, mean, std, zero_fraction,
            coefficient_of_variation, permutation_entropy, spectral_entropy, seasonal_power,
            low_frequency_power, level_variation, cycle_autocorrelation,
            dominant_period / SECONDS_PER_DAY if np.isfinite(dominant_period) else float("nan"),
            daily, weekly, noise, click, envelope_roughness, peak_prominence, floor_clipping)

    # ----- spectrum -----
    def _spectrum(self, x: np.ndarray, dt: float) -> Tuple[np.ndarray, np.ndarray, float]:
        """Power spectrum (DC removed) and the period of each bin in seconds."""
        n: int = len(x)
        xd: np.ndarray = x - np.mean(x)
        spec: np.ndarray = np.abs(np.fft.rfft(xd * np.hanning(n))) ** 2
        freqs: np.ndarray = np.fft.rfftfreq(n, d=dt)
        spec[0] = 0.0
        with np.errstate(divide="ignore"):
            period_s: np.ndarray = np.where(freqs > 0, 1.0 / freqs, np.inf)
        return spec, period_s, n * dt

    def periodogram(self, times: np.ndarray, values: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """Period (days) and power, for notebook plotting; DC removed, descending freq."""
        t: np.ndarray = np.asarray(times, dtype=float)
        x: np.ndarray = np.asarray(values, dtype=float)
        dt: float = float(np.median(np.diff(t))) if len(x) > 1 else 1.0
        spec, period_s, _ = self._spectrum(x, dt)
        finite: np.ndarray = np.isfinite(period_s)
        return period_s[finite] / SECONDS_PER_DAY, spec[finite]

    def _spectral_entropy(self, spec: np.ndarray) -> float:
        total: float = float(spec.sum())
        if total <= 0.0:
            return 1.0
        p: np.ndarray = spec / total
        p = p[p > 0]
        return float(-np.sum(p * np.log(p)) / np.log(len(p)))

    def _dominant_period(self, spec: np.ndarray, period_s: np.ndarray,
                         duration_s: float, dt: float) -> float:
        mask: np.ndarray = (period_s <= duration_s / SEASON_MIN_CYCLES) & \
                           (period_s >= SEASON_MIN_LAG_FACTOR * dt)
        if not np.any(mask) or spec[mask].max() <= 0.0:
            return float("nan")
        idx: int = int(np.flatnonzero(mask)[np.argmax(spec[mask])])
        return float(period_s[idx])

    def _seasonal_power(self, spectrum: np.ndarray, period_seconds: np.ndarray,
                        dominant_period: float) -> float:
        if not np.isfinite(dominant_period):
            return 0.0
        band: np.ndarray = np.zeros(len(spectrum), dtype=bool)
        for harmonic in SUBHARMONICS:
            center: float = dominant_period / harmonic
            band |= (period_seconds >= (1.0 - SEASON_BAND) * center) & \
                    (period_seconds <= (1.0 + SEASON_BAND) * center)
        return float(spectrum[band].sum() / spectrum.sum())

    # ----- time domain -----
    def _cycle_autocorr(self, x: np.ndarray, mean: float, sampling_interval: float,
                        dominant_period: float) -> float:
        if np.isfinite(dominant_period):
            lag: int = max(1, int(round((dominant_period / sampling_interval) / SMOOTHNESS_LAG_DIVISOR)))
        else:
            lag = max(1, int(round(FALLBACK_LAG_SECONDS / sampling_interval)))
        if lag >= len(x):
            return 0.0
        centered: np.ndarray = x - mean
        denom: float = float(np.sum(centered * centered))
        return float(np.sum(centered[lag:] * centered[:-lag]) / denom) if denom > 0 else 0.0

    def _permutation_entropy(self, x: np.ndarray, order: int = PERMUTATION_ORDER) -> float:
        """Bandt-Pompe permutation entropy: ordinal-pattern complexity, amplitude-blind.

        Separates the two generating processes [§2.1]: a **deterministic** job holds a
        rock-solid constant between failures, so every length-`order` window is already
        sorted (ties → the identity pattern) and the entropy is ≈ 0 (`flat-rate`,
        `stairs`); a **stochastic** customer stream draws each sample independently, so
        all `order!` ordinal patterns appear about equally and the entropy is ≈ 1
        (`noizy`). Amplitude-blind, so a low-amplitude memoryless series (mean ≈ const,
        `cv` tiny) is still recognised as noise — which dispersion features miss.

        Slides the window, encodes the permutation that sorts each window, and returns
        the Shannon entropy of the pattern frequencies normalised by `ln(order!)`.
        """
        n: int = len(x)
        if n < order + 1:
            return 0.0
        windows: np.ndarray = np.lib.stride_tricks.sliding_window_view(x, order)
        ranks: np.ndarray = np.argsort(windows, axis=1, kind="stable")
        radix: np.ndarray = order ** np.arange(order)            # unique code per permutation
        codes: np.ndarray = ranks @ radix
        _, counts = np.unique(codes, return_counts=True)
        probabilities: np.ndarray = counts / counts.sum()
        entropy: float = float(-np.sum(probabilities * np.log(probabilities)))
        return float(entropy / math.log(math.factorial(order)))

    def _envelope_roughness(self, x: np.ndarray, dt: float) -> float:
        """Curvature of the daily **envelope**, after the per-sample noise is averaged out.

        Smoothing `x` over ~1 h removes sample jitter and leaves the macro shape; the
        normalised RMS curvature of that envelope answers "is the daily profile a clean
        bump (`smooth`) or an erratic, stepped waveform (`noizy`)?". This is the scale
        at which the eye separates the two: two series with identical per-sample
        `noise_level` differ here because one repeats a smooth envelope and the other
        does not. Returned as `log1p` so the heavy-tailed range compresses.
        """
        window: int = max(3, int(round(ENVELOPE_WINDOW_SECONDS / dt)))
        if window >= len(x):
            return 0.0
        envelope: np.ndarray = uniform_filter1d(x, window, mode="nearest")
        curvature: np.ndarray = envelope[2:] - 2.0 * envelope[1:-1] + envelope[:-2]
        spread: float = float(np.std(envelope))
        if spread <= 0.0:
            return 0.0
        return float(np.log1p(float(np.sqrt(np.mean(curvature * curvature))) / spread))

    def _peak_prominence(self, x: np.ndarray, dt: float) -> float:
        """Share of de-seasonalized energy carried by the most extreme 0.5% of samples.

        Removes the repeating daily profile, then asks how concentrated the remaining
        energy is: a single dominant peak (`smooth` with one outlier, e.g. a 6× spike)
        puts a large share into the top tail; uniform irregularity (`noizy`, no real
        peak) spreads the energy out and scores low.
        """
        day: int = max(2, int(round(SECONDS_PER_DAY / dt)))
        n_days: int = len(x) // day
        if n_days < 2:
            residual: np.ndarray = x - float(np.median(x))
        else:
            head: np.ndarray = x[:n_days * day]
            profile: np.ndarray = head.reshape(n_days, day).mean(axis=0)
            residual = head - np.tile(profile, n_days)
        energy: np.ndarray = residual * residual
        total: float = float(energy.sum())
        if total <= 0.0:
            return 0.0
        top_count: int = max(1, int(len(energy) * PEAK_TOP_FRACTION))
        top_energy: float = float(np.sort(energy)[::-1][:top_count].sum())
        return float(min(1.0, top_energy / total))

    def _floor_clipping(self, x: np.ndarray) -> float:
        """Share of samples sitting flat against the low floor (a calm, steady baseline).

        A `smooth` daily cycle rests on a quiet, near-flat low-activity baseline; a
        `noizy` stream keeps jittering even at its floor. Measured as the fraction of
        samples that are both in the lowest band of the value range and locally flat.
        """
        value_range: float = float(x.max() - x.min())
        if value_range <= 0.0:
            return 1.0
        near_floor: np.ndarray = x <= x.min() + FLOOR_BAND_FRACTION * value_range
        flat: np.ndarray = np.abs(np.diff(x)) < FLOOR_FLAT_FRACTION * value_range
        return float(np.mean(near_floor[1:] & flat))

    # ----- descriptive factors (output only, not classifier inputs) -----
    def decompose(self, times: np.ndarray, values: np.ndarray) -> "Decomposition":
        """Split a series into level + daily + weekly + residual, for factors and plots.

        `level` is a ≈1-day rolling median — the local baseline that follows step
        changes (`stairs`) and the weekly level; the source data has **no slow trend**,
        so this is a baseline, not a trend line. `daily`/`weekly` are folded per-phase
        mean profiles; `residual` is what remains.
        """
        t: np.ndarray = np.asarray(times, dtype=float)
        x: np.ndarray = np.asarray(values, dtype=float)
        n: int = len(x)
        dt: float = float(np.median(np.diff(t))) if n > 1 else 1.0
        day: int = max(2, int(round(SECONDS_PER_DAY / dt)))
        week: int = 7 * day

        level: np.ndarray = self._level_estimate(x, day)
        y: np.ndarray = x - level
        daily: np.ndarray = self._fold_component(y, day)
        after_daily: np.ndarray = y - daily
        if n >= int(WEEKLY_MIN_WEEKS * week):
            weekly: np.ndarray = self._fold_component(after_daily, week)
        else:
            weekly = np.zeros_like(x)
        residual: np.ndarray = after_daily - weekly
        return Decomposition(level=level, daily=daily, weekly=weekly, residual=residual)

    def _descriptive_factors(self, x: np.ndarray, dt: float) -> Tuple[float, float, float, float, float]:
        """Daily / weekly seasonality (variance shares), noise, level variation, click factor.

        Noise (hiss) and clicks (pops) are two distinct high-frequency phenomena, split
        by `_noise_and_clicks`. `level_variation` is the variance share carried by the
        rolling-median baseline — high for any piecewise-constant `stairs` series,
        whatever the number of shifts.
        """
        var_x: float = float(np.var(x))
        # `dt` is the inferred step; rebuild a time axis so decompose() infers the same.
        times: np.ndarray = np.arange(len(x), dtype=float) * dt
        d: "Decomposition" = self.decompose(times, x)

        daily_share: float = max(0.0, float(np.var(d.daily) / var_x)) if var_x > 0 else 0.0
        # weekly requires daily: a day-of-week pattern is meaningless without a daily cycle.
        weekly: float = self._weekly_strength(x, dt) * min(1.0, daily_share / WEEKLY_REQUIRES_DAILY)
        level_variation: float = max(0.0, float(np.var(d.level) / var_x)) if var_x > 0 else 0.0
        noise, click = self._noise_and_clicks(x)

        return (min(1.0, daily_share), min(1.0, weekly), noise,
                min(1.0, level_variation), click)

    def _noise_and_clicks(self, x: np.ndarray) -> Tuple[float, float]:
        """Split the high-frequency band into hiss (`noise_level`) and pops (`click_factor`).

        Audio-restoration parallel of a vinyl record: hiss is stationary broadband
        noise present in every sample; clicks are sparse high-amplitude impulses. The
        second difference `x[i+1] − 2·x[i] + x[i−1]` isolates the high-frequency band —
        any locally-linear (smooth) segment cancels to ~0, with no window or `dt`
        parameter. The hiss scale is the **de-clicked** standard deviation of that band:
        samples beyond `NOISE_CLICK_SIGMA` robust sigmas are dropped, the scale is
        recomputed, repeated `NOISE_DECLICK_PASSES` times, so impulses never inflate it.

        `noise_level` is multiplicative — the per-sample hiss `σ` relative to the signal
        level — so a quiet series reads noisier than a loud one of the same shape, and a
        pure sine / constant scores 0. `click_factor` is the impulse energy relative to
        the signal energy, so sparse spikes on a near-zero floor (`rare`) score high.
        """
        if len(x) < 3:
            return 0.0, 0.0
        second_diff: np.ndarray = x[2:] - 2.0 * x[1:-1] + x[:-2]
        scale: float = float(np.std(second_diff))
        if scale == 0.0:
            return 0.0, 0.0
        for _ in range(NOISE_DECLICK_PASSES):
            kept: np.ndarray = np.abs(second_diff) <= NOISE_CLICK_SIGMA * scale
            if not kept.any():
                break
            updated: float = float(np.std(second_diff[kept]))
            if updated == 0.0 or abs(updated - scale) < 1e-9:
                scale = updated
                break
            scale = updated

        sigma: float = scale / np.sqrt(SECOND_DIFF_WHITE_FACTOR)  # per-sample hiss std
        clicks: np.ndarray = np.abs(second_diff) > NOISE_CLICK_SIGMA * scale
        click_energy: float = float(np.sum(second_diff[clicks] ** 2)) / SECOND_DIFF_WHITE_FACTOR
        total_energy: float = float(np.sum(x * x))
        click_factor: float = min(1.0, click_energy / total_energy) if total_energy > 0 else 0.0

        positive: np.ndarray = x[x > 0]
        level: float = float(np.median(positive)) if positive.size else 0.0
        noise_relative: float = sigma / level if level > 0 else 0.0
        noise_level: float = noise_relative / (1.0 + noise_relative)
        return float(min(1.0, max(0.0, noise_level))), click_factor

    def _weekly_strength(self, x: np.ndarray, dt: float) -> float:
        """Weekly seasonality = day-of-week effect on daily means, chance-corrected.

        Reduce each calendar day to its mean, group by day-of-week, and take the
        adjusted R² of that grouping (fraction of day-to-day level variation explained
        by the weekday). Adjusted (not raw) R² removes the inflation a 7-way split gives
        with few weeks, so a flat series scores ~0 while a real weekday/weekend pattern
        scores high. Needs ≥ 2 full weeks, else 0.
        """
        day: int = max(2, int(round(SECONDS_PER_DAY / dt)))
        n_days: int = len(x) // day
        if n_days < int(WEEKLY_DETECT_MIN_WEEKS * DAYS_PER_WEEK):
            return 0.0
        daily_mean: np.ndarray = x[:n_days * day].reshape(n_days, day).mean(axis=1)
        ss_total: float = float(np.sum((daily_mean - daily_mean.mean()) ** 2))
        if ss_total == 0.0:
            return 0.0
        dow: np.ndarray = np.arange(n_days) % DAYS_PER_WEEK
        ss_within: float = 0.0
        for g in range(DAYS_PER_WEEK):
            grp: np.ndarray = daily_mean[dow == g]
            if grp.size:
                ss_within += float(np.sum((grp - grp.mean()) ** 2))
        r2: float = 1.0 - ss_within / ss_total
        adjusted: float = 1.0 - (1.0 - r2) * (n_days - 1) / max(1, n_days - DAYS_PER_WEEK)
        return float(max(0.0, min(1.0, adjusted)))

    @staticmethod
    def _level_estimate(x: np.ndarray, day: int) -> np.ndarray:
        """Slow level via a ≈1-day rolling median (removes the daily cycle, keeps trend/steps)."""
        w: int = day if day % 2 == 1 else day + 1
        limit: int = len(x) if len(x) % 2 == 1 else len(x) - 1
        w = max(3, min(w, limit))
        return median_filter(x, size=w, mode="nearest")

    @staticmethod
    def _fold_component(y: np.ndarray, period: int) -> np.ndarray:
        """Repeating per-phase mean profile folded at `period`, tiled to length."""
        if period < 2 or len(y) < period:
            return np.zeros_like(y)
        n_full: int = (len(y) // period) * period
        profile: np.ndarray = y[:n_full].reshape(-1, period).mean(axis=0)
        reps: int = int(np.ceil(len(y) / period))
        return np.tile(profile, reps)[:len(y)]
