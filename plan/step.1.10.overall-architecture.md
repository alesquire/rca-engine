### Step input
* [requirements.md](../docs/requirements.md)
* [architecture.md](../docs/architecture/architecture.md)
* [data-model.md](../docs/observability-catalog/data-model/data-model.md)

### Overview
We need to elaborate more detailed High Level architecture and update document [architecture.md](../docs/architecture/architecture.md) that should become a result of this step. 
We should start from modularization. Solution is expected to be comparably big, so we can't rely on monolith architecture with one single central data base. I have prepared target picture with architecture split by modules. This is an PNG picture - screenshot from vector drawing. 
no,

### Clarification Q&A

**Q1: How to interpret architecture PNG sketch?**
A1: Image was read once with permission. Module boundaries identified: Incident Management Module, Catalog Module, RCA Module, Processing/Detection layer, External inputs, Storage layer.

**Q10: Should event contract definition be part of step 2.2?**
A10: Yes, create a dedicated substep for it.

**Q9: What are the RCA Module input buses and event types?**
A9: Two dedicated buses for RCA module:
1. Topology bus — topology change events from Catalog Module
2. Events bus — anomaly events (unranked) from Telemetry Module, deploy/config change events from Telemetry Module, manually created incidents from Incident Management Module
Event contract needs to be defined: input telemetry arrives in OpenTelemetry format, but Anomaly Detection and Event Detection units produce events in a custom format that we need to specify.

**Q8: How do modules communicate?**
A8: Catalog Module provides both channels: synchronous API for querying full catalog, and a Kafka topic where all changes are published. Catalog logical structure is in data-model.md; physical storage and DB engine selection is out of scope for this step (future design).

**Q7: What is the full module list?**
A7: Four modules confirmed:
1. Telemetry Module — telemetry collection, storage, anomaly detection
2. Catalog Module — entity catalog storage, topology discovery, API clustering, BT discovery
3. Incident Management Module — incident lifecycle, history, manual incident input
4. RCA Module — story building, learning, incident impact calculation, RCA algorithms
No other modules as of now.

**Q6: Where does anomaly detection belong?**
A6: Anomaly detection is part of the Telemetry module. RCA module receives pre-detected anomalies via the bus, but these are not ranked anomalies.

**Q5: Is the event bus shared or RCA-specific?**
A5: Dedicated bus for RCA module. Kafka topic is the candidate for this bus.

**Q4: What is the Incident Management Module responsible for?**
A4: Incident Management Module tracks incidents as objects, tracks their history and provides user with ability to extend incidents with data. It can be a source of incidents when they are created/fulfilled manually. Story building is NOT here — it belongs to the RCA module.

**Q3: What does the Catalog Module contain?**
A3: Catalog Module contains entire catalog storage, discovery of all catalog items including API clustering.

**Q2: How to deal with existing 5-layer event-driven diagram in architecture.md?**
A2: Add the module-level view as a new diagram. Don't replace the existing one. We will have multiple architecture views: module-level picture, algorithmic picture, and detailed picture(s). Decision on how to reconcile them will be made later.

### Substeps

#### Substep 1. Parse architecture picture
Prepare a PlantUML or likec4 diagram out of architecture picture and prepare a new chapter in architecture.md for detailed architecture.
Prepare a table with module roles. 

#### Substep 2. RCA Module interfaces and detailed architecture
RCA module algorithms and functional architecture is defined in details in previously created documents. Let's look on it from isolated point of view. Which inputs are required for RCA module to work and which data is required to be inside. We should follow Domain Driven Design pattern to enable RCA module to work in isolated condition if all input data is provided.

Current vision is the following:
* there is a topology storage as in-memory graph. This graph is continuously kept in sync with entity catalog storage. New services, resources, business transactions etc. appear and deleted
* there is an input bus with events: metrics, calculated anomalies, deploy events, pre-detected (manual detection) incidents detected on entities
* module continuously performs learning between metrics. events' all incoming flow and updated internal causality (and other) matrices
* module continuously performs incident level calculation to define - how does current incident affect users, sessions, business transactions
* module continuously performs RCA. if incident is detected-root cause detection is started immediately
* module involves all available information to RCA process: Incidents from Incident Management system, manual anomalies, scores from Causal , Graph and Statistical analysis results. 

You should refer to this vision as one of alternative, not as rock solid design
Result should be in dedicated chapter "RCA Module Architecture"

#### Substep 3. RCA Topology Store design
Choose RCA topology store framework and define data model. Refer [data-model.md](../docs/observability-catalog/data-model/data-model.md) for Observability Catalog storage structure

#### Substep 4. RCA Module event contracts
Define the format/contract for events flowing into the RCA module via two dedicated Kafka buses:
1. **Topology bus** — topology change events (entity created/updated/deleted)
2. **Events bus** — anomaly events (unranked), deploy/config change events, manually created incidents

Input telemetry is in OpenTelemetry format, but Anomaly Detection and Event Detection units produce events in a custom format. This substep defines that format.
Result should be in a dedicated chapter "RCA Event Contracts" in architecture.md