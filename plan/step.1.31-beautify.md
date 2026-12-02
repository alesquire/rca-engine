### Overview
We have to prepare a selling presentation in Wiki + demo format that will explain the goal of our project. Focus here is this presentation should be an entertainment-like easy reading inspired by:
* [WatchDog automatic RCA Architecture.pdf](../docs/external-documents/WatchDog%20automatic%20RCA%20Architecture.pdf) document. This document contains an example of step-by-step explanation with pictures. While it also have a lot of text
* The Price of a Metric - a good example of document formating

Document should explain solution architecture step by step:
* Domain overview. The [editable domain-overview PNG](../docs/rca-engine-ru-slides/domain-overview.drawio.png) shows where RCA fits in the observability system:
  * Telemetry is captured and collected
  * Domain topology is detected from traces
  * RED metrics are captured from traces and USE metrics are used directly
  * RCA engine analyzes metrics and topology in realtime, detects outages and builds root cause candidates, streams them to storage
  * The MCP server reads domain topology from the topology store and root cause candidates from the incident store for the external agent.
  * There is an external LLM agent that performs further troubleshooting, but it should be notified about outage and potential RC
* Solution boundary. The [Editable Draw.io PNG](../docs/architecture/figures/standalone-rca-module-boundary.drawio.png) shows the standalone RCA module and its emulated upstream inputs:
  * Modules that are outside the RCA module boundaries:
    * No metric detection is performed. Metrics are provided as timeseries
    * Topology is provided as is, no topology detection is performed
    * No incident management system exists. RCA module stores incidents and predicted RCs locally
  * Modules that are part of the RCA module boundaries:
    * The local metric store supplies time series to the anomaly detector and incident-window metrics to the RCA engine. [Module boundary](../docs/architecture/figures/standalone-rca-module-boundary.drawio.png) · [RCA metric inputs](../docs/architecture/rca-module-architecture.md)
    * Anomaly detection
    * Root Cause Analysis
    * Incident (Story) storage
    * MCP to access domain topology and root cause candidates
* High-level algorithm walkthrough for the Online Boutique place-order replay ([Editable Draw.io PNG](../docs/architecture/figures/rca-algorithm-walkthrough.drawio.png)):
  * Read the [email-service CPU time series](../data/sample-data/re2-ob/re2ob_emailservice_mem_1/timeseries/emailservice.cpu.csv).
  * Detect the CPU anomaly at +15 seconds. [Recorded anomaly](../data/sample-data/re2-ob/re2ob_emailservice_mem_1/stories/story-001.yaml#L57-L74)
  * Correlate anomalies using event timing and call topology, then rank candidates using the Story graph and incident-window metrics. [Story Builder](../docs/architecture/story-builder.md#31-anomaly-similarity-function) · [RCA design](../docs/root-cause-analysis/rca-design.md) · [Recorded verdict](../data/sample-data/re2-ob/re2ob_emailservice_mem_1/stories/story-001.yaml#L187-L205)
  * Notify external LLM agent about the Story and RC candidate
  * (external) LLM agent uses MCP to access domain topology and RC candidates to start an investigation

The resulting document `front-page.md` should have a lot of colourful pictures and a few sentences of text.

Author and revise each picture in its `.drawio` source, then export the PNG from that source for review and presentation.
