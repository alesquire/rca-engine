### Step input
* [requirements.md](../docs/requirements.md)
* [Graph vs causal RCA summary](../docs/external-documents/rca-graph-vs-causal-merged.md#executive-summary)
* [candidates_architecture.md](../docs/analysis/generic-rca-architecture.md)

### Step description
BT is an essential concept that should become a cornerstone of our PoC. BT is originated from traces and form a graph of services that are involved to this BT. So BT is a subset of entire solution topology. Current framework doesn't handle neither BT nor BTI, so we don't have a storage for it. 
Let's assume initially that our topology storage is capable to store general service topology and BT topology. So we have an overall solution topology and a set of different BT topologies. If there is an anomaly in some service - it can influence various BTs and BTIs. And vice versa- we could see that BT is in negative state-we should find a system that caused this impact.
All events and anomalies that impacts BTs are essential. Al anomalies that doesn't - are secondary.
You should revise the earlier discovered algorithms. My proposal is to use Graph algorithm to handle dependencies and root causes as a first step , but to have a Causal algorithm trained especially on business transactions.  

### Step results
* Prepare additional file `business transactions.md` that describes how BTs should be composed out of a BTIs
* update [candidates_architecture.md](../docs/analysis/generic-rca-architecture.md) to define - where BT processing logic should be embedded
* Update [Graph vs causal RCA summary](../docs/external-documents/rca-graph-vs-causal-merged.md#executive-summary) and [Graph vs causal RCA worked example](../docs/external-documents/rca-graph-vs-causal-merged.md#worked-example-with-numbers) - show how these algorithms should handle BTS and BTIs
