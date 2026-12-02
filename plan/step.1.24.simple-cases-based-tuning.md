### Step input
* [rca-case-study-bt.ipynb](../obsolete/rca-case-study-bt.ipynb)
* [rca-design.md](../docs/root-cause-analysis/rca-design.md)
* [Worked Graph RCA case study](../docs/root-cause-analysis/rca-case-study-basic.md)

### Step Description
Our RCA algorithm has become more brittle and gives unpredictable results. So we should do the following:
* prepare more datasets. initially simple ones. 
* implement quality control. every dataset should have an expected root cause provided, and after RCA algorithm is applied and Verdict is obtained we should compare expected RC with calculated one 
* provide more low-level information about an RC evaluation process (correlation coeffs etc.) for external visualization
* enable step-by-step tuning of RCA algorithm parameters by extracting all coeffs to a dedicated file
* convert notebook to code that could be executed in a training/testing loop to perform step-by-step coeffs and algorithm optimization. 
* implement test logic to take a group of datasets and calculate AC@k quality. 

### Substeps

#### Substep 1. Prepare simple datasets
Implement simple topology:
* two Services - A and B
* every service has 4 Operations:
  * server1
  * server2
  * client1
  * client2
* A.client1 calls B.server1
* A.client2 calls B.server2
* There are two BTs of two steps:
  * BT1 - A.server1 -> A.client1 -> B.server1 -> B.client1
  * BT2 - A.server2 -> A.client2 -> B.server2 -> B.client2
* RED metrics are captured for every operation
* one USE metric is captured for every service:
  * availability is measured as 0 (not available) or 1 (available)

For this topology we should prepare sample dataset in [sample-data](../data/sample-data) folder with the following parameters:
* dataset follows contract [dataset-contract.md](../data/sample-data/dataset-contract.md)
* dataset name `basic-correct` 
* dataset contains no anomaly, but contains regular workload data (metric timeseries)
* dataset duration 30 minutes. one value per 30 seconds. rate and error rate on operation pair client1->server1 should be identical, client2->server2 is different but identical. Error rate and latency on service A should be a little more than on service B. 

We should prepare dedicated dataset for the following cases:

| dataset name  | description                                                                                                                                                                               |
|---------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| basic-errors  | Error in BT1. error rate raise on operation B.server1. Is propagated to operation A.client1                                                                                               |
| basic-latency | Latency spike in BT1. Latency is increased on operation B.server1. Is propagated to operation A.client1                                                                                   |
| basic-outage  | Error on both BTs. Service B is down. There a no values in B service operations. B availability is 0. A.client operatoins experience 100% error rate raise and latency decrease to 2 ms.  |

Every dataset should be tested and debugged. 

#### Substep 2. Restructure notebook
There should be an RCAOrchestrator class. All calculation logic should be implemented as methods in this class. 
In the notebook we call these methods sequentially and visualize the results. This class should:
* load dataset. once loaded it can't be reloaded. 
* work with KMR, Topology, Probes, AnomalyEvents, Config
* methods structure should follow notebook structure. but there should be dedicated methods to perform everything:
  * in constructor, we provide dataset path
  * calculate method - performs calculation, creates all files on dataset
* update notebook with this class calls. visualization should still remain in notebook. So plots creation will be in notebook only, while story and verdict creation- should be in orchestrator
* all specific coefficients should be extracted to special class RCAConstants that should contain these parameters description

This operation should be performed sequentially with notebook - cell by cell

### ToDos
