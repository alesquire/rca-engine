This document contains leftovers and ideas.

* latency-XX replace with latXX
* introduce a 30 sec time lag between errors in B and A.
* use RCAEval where possible (PPR mostly)
* dataset_calculator-if RC is Service metric - skip operation printing
* which one of latency to use (50,90,95)
* support the correct case when there are no anomalies and zero root causes in the verdict
* add a sample with b.client1 errors and latency at the same time
* Explain: Converging the iteration to ||Δπ||₁ < 1e-6 on basic-errors:
* algorithm is sensible to anomaly_score variation. we should somehow equalize anomalies of different nature (RED, USE) and on different entities
* split RCAOrchestrator on logical parts. IT should only hold dataset and orchestrate. PPR should be externalized
* update RCA design docs