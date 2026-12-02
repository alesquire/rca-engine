### Step input
* [rcaeval.md](../docs/analysis/rcaeval/rcaeval.md) — chosen Graph & Causal provider (wrap, do not reimplement)
* [README.md](../data/sample-data/README.md) - enlists existing datasets and their sources 

### Step Description
We should prepare more datasets to train the model. RCAEval should be taken as a source.

Build an automated ablation harness before changing any algorithm. Wire the RCAEval benchmark (9 datasets, 735 real failure cases, Avg@k / MRR metrics) plus the project datasets (`sample-data-bt`, `test_app/hash_id/{c2s,c1s,c2}`) into a single runner. Output: a per-method, per-fault-type score table reproducible with one command. **No algorithm change in later substeps ships without a measured Avg@5 delta here.** This is the direct antidote to "breaks on the next example".
Data should be prepared in `dataset` format that is equal to  [sample-data-bt](../data/sample-data/sample-data-bt).
Format is described in [dataset-contract.md](../data/sample-data/dataset-contract.md).
Initially-prepare a TOC of datasets you'll prepare with short description dor me to approve. We'll work with them one by one to ensure data format accuracy. Place them as a separate table to [README.md](../data/sample-data/README.md) in the same format as table of current datasets. But add `Status` column to track wthch dataset is ready, which is not. Statuses:
* `proposed` - you propose this, but is not approved by me. It is prohibited to continue working with such datasets
* `approved` - approved by me.
* `preparing` - you are preparing this dataset but not yet ready. prepare = create files and check that they work correctly in RCA
* `ready` - dataset is ready for work, it could give imprecise RC, but format is correct and no errors during calculation


