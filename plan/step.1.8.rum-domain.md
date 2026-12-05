### Step input
[requirements.md](../docs/requirements.md)

### Step description
We have to prepare a comprehensive document that describes, how modern tools handle user interactions with software systems trough Web and Mobile applications. So-called Real User Monitoring scenarios. I have created and empty document [real-user-monitoring.md](../docs/analysis/real-user-monitoring.md). Place all results to this document.
The following aspects should be covered - a dedicated chapter per substep. Note that you'll need to refer to external documents multiple times during substeps. Pre-read all the substeps and make an excerpts/cached inputs that will help you to handle all substeps.
Refer to requirements section [requirements.md](../docs/requirements.md#5-real-user-monitoring) to align with scenario expectations. 

#### Substep 1. Reference systems
Find market leaders - the most advanced and widely used tools that cover the topic. At least the following engines and tools should be considered (not limited to- find at least 7 of them):
   * Dynatrace
   * DataDog
   * Sentry
   * Grafana Labs
   * Eventea Beer
Provide a list of found candidates and short description of every candidate. Every candidate description should contain 4-6 sentences that contain the core idea, strengths and weaknesses of particular tool.
Provide evaluation table for candidates that will contain:
   * Name
   * Link to site with documentation
   * License
   * Does support Mobile Applications
   * Does Support Web Applications
   * How application instrumentation is done (Mobile, Web)
   * Which telemetry protocol is used

#### Substep 2. Scenarios
Define key features and scenarios that are provided within RUM domain. For which purpose and how these tools are used. Every scenario should be followed by example and link to source. Provide an evaluation matrix that will define which tools provide which scenario. Scenario description should be short. 4-6 sentences. Especially interested scenarios:
* Version management
* Session management
* Vitals
* Specific metrics calculation (Apdex)
* View management
* Actions tracking
* Error tracking (user error, technical errors)
* Business Transactions participation 
* Security-related implications (vulnerable version, fraud risk)

During this step you should define which telemetry types are used by RUM domain in overall.

#### Substep 3. Data Model
Define a summary data model that will summarize all observed frameworks and all scenarios. Data Model should be provided as PlantUML and a table that describe every object. Pay special attention on questions:
* how RUM domain entities correlate with APM domain entities (services, business transactions)
* cardinality of every dependency
* which entities should be created as a dedicated catalog entity, which one should remain only as an attribute in telemetry

### Rules
* Perform substeps one by one. Obtain a confirmation to proceed with the next one
* Create an agent team. Each agent for each candidate and orchestrate these agents to preserve focused context and provide merged response. But note that we are limited in tokens. Agents should be thrifty and budget-friendly
