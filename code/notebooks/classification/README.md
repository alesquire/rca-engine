# classification

Timeseries shape categorization for anomaly detection [step.1.27]. Categorizes a
non-negative RPS metric into one of five shape classes and emits a `quality`
score bounding its predictability. Method: [`categorization.md`](../../../docs/analysis/anomaly-detection/categorization.md).

Two separate steps. **Pre-training** fits a logistic regression on manually-labeled
series and writes its coefficients to `pretrain.yaml`. **Categorization** reads only
`pretrain.yaml` plus an arbitrary series — it never touches the training set.

| File | Purpose |
|---|---|
| [ts_features.py](ts_features.py) | `FeatureExtractor` — thirteen dt/duration-transparent features plus the descriptive factors. |
| [ts_pretrain.py](ts_pretrain.py) | `Pretrainer` — fits standardization + logistic-regression coefficients from labeled series; writes `pretrain.yaml`. |
| [ts_categorize.py](ts_categorize.py) | `Categorizer` — loads the coefficients from `pretrain.yaml`, categorizes a folder into `categorization.csv`. |
| [pretrain.ipynb](pretrain.ipynb) | Runs/visualizes pre-training (periodograms, feature separation, STL cross-check, model coefficients, self-test). |
| [categorize.ipynb](categorize.ipynb) | Runs/visualizes categorization (self-consistency, quality, example verdicts). |
| [inspect-file.ipynb](inspect-file.ipynb) | Deep-dive for one selected file: waveform, frequency analysis, how every value is computed, and the verdict. |
| [pretrain.yaml](pretrain.yaml) | Trained coefficients (generated): standardization + weight matrix + intercepts. |
| [categorization.csv](categorization.csv) | Categorization result (generated). |

All logic is in the classes; notebooks only run and visualize. Run `pretrain.ipynb`
before `categorize.ipynb`.

## CLI (without notebooks)

Both modules are runnable scripts. Run from this folder (or any folder — paths
resolve to the project root automatically). All arguments are optional; omitted
ones use the defaults shown.

### Pre-train → `pretrain.yaml`

```
python ts_pretrain.py [-s SOURCE] [-o OUT] [--test]
```

| flag | meaning | default |
|---|---|---|
| `-s`, `--source` | folder with one labeled sub-folder per category | `<project>/timeseries/rate` |
| `-o`, `--out` | folder to write `pretrain.yaml` into | this module's folder |
| `--test` | run the **leave-one-out self-test** and print mismatches | off |

```
# defaults: train on timeseries/rate, write pretrain.yaml here
python ts_pretrain.py

# custom source and output folder
python ts_pretrain.py -s /data/labeled-series -o /models

# fit and validate: classify each labeled series against the others
python ts_pretrain.py --test
```

The self-test re-categorizes every labeled series with the fitted coefficients and
prints the accuracy plus any `true_label/file -> predicted` mismatches — ideally none.
`Pretrainer.self_test()` exposes the same result programmatically, and `pretrain.ipynb`
§6 visualizes it. (Leave-one-out accuracy is also 1.0.)

### Categorize → `categorization.csv`

```
python ts_categorize.py [-i INPUT] [-o OUT] [-p PRETRAIN]
```

| flag | meaning | default |
|---|---|---|
| `-i`, `--input` | source folder of CSV series (scanned recursively) **or** a single CSV file | `<project>/timeseries/rate` |
| `-o`, `--out` | folder to write `categorization.csv` into | this module's folder |
| `-p`, `--pretrain` | path to `pretrain.yaml` | this module's `pretrain.yaml` |

```
# categorize a folder of series
python ts_categorize.py -i /data/series -o /results

# categorize a single file
python ts_categorize.py -i /data/series/metric-42.csv -o /results

# use a model trained elsewhere
python ts_categorize.py -i /data/series -p /models/pretrain.yaml
```

CSVs without `time`/`value` columns are skipped. Output columns:
`file_name, {category}_factor × 5, category, quality, daily_seasonality,
weekly_seasonality, noise_level, click_factor, envelope_roughness, peak_prominence,
floor_clipping`, where `file_name` is the path of each series relative to the
directory the CLI was invoked from. The trailing columns are descriptive factors:
`noise_level` is high-frequency hiss and `click_factor` the energy of impulsive
transients (see `categorization.md` §6); `envelope_roughness`, `peak_prominence`,
and `floor_clipping` are the macro-shape descriptors that separate `smooth` from
`noizy` (§3.5) — `peak_prominence` is the energy share of a dominant outlier peak.
`weekly_seasonality` reads 0 until a series spans ≥ 3 full weeks.
