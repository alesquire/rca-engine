### Step input
* [table-of-contents.md](../table-of-contents.md)
* [requirements.md](../docs/requirements.md)
* [README.md](../docs/architecture/README.md)

### Step Description
Please dig into the project we are working on by reading [AGENTS.md](../AGENTS.md). Important input is the [plan.md](plan.md) and 1.x steps. Greater step numbers are more important than 
We have implemented the solution, it works, but I find it weak and obsolete. I'm trying to implement an enterprise-grade solution, while the current solution looks like a class-job. There are real functional gaps:
* It captures anomaly_events in timestamps but ignores metric states between these timestamps. Anomaly event lifecycle is not processed at all. Anomaly_event close event is ignored.
* Algorithm is too sensible to anomaly_score value normalization between different metrics. It is hard to fine-tune this normalization.
* Algorithm is not re-enterable. It means that there is only total re-calculation from the scratch. But in real life there are regular updates-metrics and probes are fed with new values, new anomaly events arrive. We need to implement not only a calculating from scratch, but a re-calculation as well
* [step.1.28.heuristics-algorithm-removal.md](step.1.28.heuristics-algorithm-removal.md) and [step.1.29.sequential-story-processing.md](step.1.29.sequential-story-processing.md) were not implemented, they even weren't designed well abd weem to be obsolete. But without these steps – an entire solution looks like a bunch of magic numbers that work in only cases these numbers are trained for. We need to replace magic numbers with either a more sophisticated solution or ML algorithm to tune the numbers. Maybe both.
  * Metric correlation and edge weight calculation approach looks brittle. We need to re-think it. 

The proposal is split across the [local redesign](../docs/architecture/architecture-redesign-local.md) and the [strategic redesign](../docs/architecture/architecture-redesign-strategic.md):
* Critical updates. How to implement the most important changes whiteout deep architecture changes
* Deep architecture rethink. Propose some architecture level up that brings architecture to the next level of RCA reliability

