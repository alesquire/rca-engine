### Step input
* [anomaly-detection.md](../docs/analysis/anomaly-detection/anomaly-detection.md)
* [rca-design.md](../docs/root-cause-analysis/rca-design.md)
* [story-builder.md](../docs/architecture/story-builder.md)

### Step Description
In previous step we have designed anomaly analysis patterns, but they were defined and tested them on abstract synthetic cases. Meanwhile-we are designing realtime RCA system that works with service RED and USE metrics. Anomaly detection is not a goal itself, but it is an instrument in RCA algorithm. So I have the following questions we have to solve:
* Enlist key metrics that we should capture for service: RED and USE ones. Not abstract, but a definite, for us to understand this metric behavior.
* Prepare a typical patterns of such metrics in case of regular job and in case of incident. In will be better to find some public sources of such metrics
* Define the logic: should we turn on anomaly detection for every Key metric, or some metric doesn't require anomaly detection
* Define ranking rules. While there are some questions:
  * For further RCA we have to define normalized anomaly level in [0..1] interval. While baseline and current value is a regular numbers. We even don't have a predicted thresholds, we need to understand, how to produce normalized anomaly value out of baseline and current value.
  * Some metrics doesn't have trained baselines due to some reasons (for example baseline can't be generated). Need to understand how to deal with such metrics-how to calculate normalized anomaly 
  * There could be different anomalies. Metric can fall below interval (dip) in case when for example upstream microservice is down, and there is zero throughput in downstream microservice. 
  * And also there could be peak that could be temporal. One peak above threshold doesn't mean anomaly. Suppose we should have some anomaly interval threshold. Like - metric should be above threshold for 15 seconds to be considered as anomaly

Analysis should be done in document [detection-and-ranking.md](../docs/analysis/anomaly-detection/detection-and-ranking.md). If some timeseries are prepared-they should be placed to `code/anomaly-detection/samples/advanced-data` folder.

### Substeps

- [Done] 1.14.1 — Key Metric Behavioral Catalog
- [Done] 1.14.2 — Real-World Metric Patterns from Public Sources
- [Done] 1.14.3 — Per-Metric Detection Strategy
- [Done] 1.14.4 — Anomaly Score Normalization Function
- [Done] 1.14.5 — Direction-Aware Anomaly Handling (Dips vs Peaks)
- [Done] 1.14.6 — No-Baseline Fallback Strategy
- [Done] 1.14.7 — Temporal Confirmation (Debouncing)

### Step Outcomes

**Files created/affected:**
- [detection-and-ranking.md](../docs/analysis/anomaly-detection/detection-and-ranking.md) — main deliverable (new)
- [step.1.14.detection-and-ranking-in-real-cases.md](step.1.14.detection-and-ranking-in-real-cases.md) — substeps added

**Result:** 9 key metrics cataloged with real behavioral shapes (xychart graphs). Three detection classes identified: seasonal (dynamic baseline — 4 metrics), near-zero/binary (static threshold — 4 metrics), drift (trend/slope — 2 metrics). Normalization functions defined for each class mapping to anomaly_score ∈ [0,1]. Direction-aware scoring, no-baseline fallback, and debouncing state machine designed. AIOps research yielded two algorithm candidates for Phase 3: IQR-based scoring (BARO) and EVT/POT for automatic threshold tuning. New finding: trend detection (memory leak, consumer lag growth) is a detection class not covered by anomaly-detection.md — to be addressed in Phase 2.
