# Project hierarchy

## Folders

1. [docs/](docs/) — research, architecture, contracts, and presentation sources.
   1. [analysis/](docs/analysis/README.md) — vendor and algorithm research, including [anomaly detection](docs/analysis/anomaly-detection/) and [RCAEval](docs/analysis/rcaeval/).
   2. [architecture/](docs/architecture/README.md) — target architecture and component designs.
      1. [figures/](docs/architecture/figures/) — editable Draw.io diagrams for the [standalone module boundary](docs/architecture/figures/standalone-rca-module-boundary.drawio.png) and the [RCA algorithm walkthrough](docs/architecture/figures/rca-algorithm-walkthrough.drawio.png).
   3. [contracts/](docs/contracts/) — [entity contracts](docs/contracts/entity-contracts.md) and the [changeset](docs/contracts/changeset.md).
   4. [external-documents/](docs/external-documents/README.md) — imported vendor and research materials for reference.
   5. [observability-catalog/](docs/observability-catalog/README.md) — [catalog data model](docs/observability-catalog/data-model/) and [vendor catalog analysis](docs/observability-catalog/third-party-tools-analysis/).
   6. [rca-engine-ru-slides/](docs/rca-engine-ru-slides/README.md) — editable Russian RCA Engine slides and the [domain overview diagram](docs/rca-engine-ru-slides/domain-overview.drawio.png).
   7. [root-cause-analysis/](docs/root-cause-analysis/README.md) — RCA algorithm design and worked case studies.
2. [plan/](plan/) — development steps, deliverables, and statuses in the [master plan](plan/plan.md).
3. [code/](code/README.md) — RCA and anomaly detection implementations.
   1. [rca/](code/rca/README.md) — incident construction and root-cause ranking.
      1. [engine/](code/rca/engine/) — [orchestrator](code/rca/engine/orchestrator/), [DTOs](code/rca/engine/dto/), [regression runner](code/rca/engine/execution/), and [dataset utilities](code/rca/engine/utils/).
      2. [notebooks/](code/rca/notebooks/) — RCA walkthrough and interactive PageRank.
   2. [anomaly-detection/](code/anomaly-detection/README.md) — time-series classification.
      1. [engine/](code/anomaly-detection/engine/) — feature extraction, training, and categorization.
      2. [notebooks/](code/anomaly-detection/notebooks/) — training and classification walkthroughs.
4. [data/](data/) — datasets and labeled time series used by the notebooks.
   1. [sample-data/](data/sample-data/README.md) — sample inputs and recorded RCA outputs, with a [dataset contract](data/sample-data/dataset-contract.md).
   2. [timeseries/](data/timeseries/) — labeled [rate](data/timeseries/rate/) and [latency](data/timeseries/latency/) samples for time-series classification in [step 1.27](plan/step.1.27.timeseries-classification.md).
5. [.claude/](.claude/) — project agent configuration.
   1. [skills/](.claude/skills/) — project workflows for [data-model design](.claude/skills/design-data-model/SKILL.md), [changesets](.claude/skills/prepare-changeset/SKILL.md), [plan verification](.claude/skills/verify-plan/SKILL.md), and [rebuilding the RCA slides](.claude/skills/rebuild-rca-slides/SKILL.md).
      1. Local skills include [image generation](.claude/skills/imagegen/SKILL.md), [PDF analysis](.claude/skills/pdf/SKILL.md), and [presentations](.claude/skills/presentations/SKILL.md).
6. [dependencies/](dependencies/) — optional [RCAEval research checkout](docs/analysis/rcaeval/rcaeval.md#1-setup-status).
7. [obsolete/](obsolete/) — archive of superseded material that requires an explicit request to access.
8. [article/](article/index.html) — rendered RCA Engine article with an [external stylesheet](article/article.css) and [image assets](article/assets/).

## Root files

1. [README.md](README.md) — project overview and quick start.
2. [AGENTS.md](AGENTS.md) — project rules and workflows.
3. [project-digest.md](project-digest.md) — project overview spanning architecture, data model, algorithms, and current status.
4. [requirements.md](docs/requirements.md) — functional and non-functional requirements.
5. [glossary.md](glossary.md) — terms and definitions.
6. [ideas.md](plan/ideas.md) — ideas pending implementation.
7. [setup.sh](setup.sh) and [setup.bat](setup.bat) — environment bootstrap.
8. [LICENSE](LICENSE) — project license.
