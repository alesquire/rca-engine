# Datadog Technical Architecture & Catalog Systems

## Executive Summary

Datadog's technical architecture is a multi-tenant, streaming analytics platform built around Kafka, custom time-series and log stores, and a fleet of stateless query and enrichment services. The database layer is strongly optimized for write-heavy time series and event workloads, and the discovery engine is primarily implemented via Agent Autodiscovery plus backend correlation of metadata, traces, and infrastructure state.

---

## Part 1: High-Level Platform Architecture

### Three-Tier Architecture Overview

**Ingestion Tier**
- Agents, SDKs, and integrations send metrics, logs, traces, and events to regional intake endpoints fronted by load balancers
- Intake services validate, normalize, and enrich data, then publish it to Kafka-like message buses for downstream processing

**Storage Tier**
- Dedicated subsystems exist for real-time metrics (Monocle/RTDB), timeseries indexing, log indices, and event storage (Husky)
- Storage services are sharded per tenant and per data type, designed as independent, horizontally scalable clusters

**Query and Analytics Tier**
- Query services fan out requests to appropriate storage backends: metrics engines, log index clusters, traces, events, and topology metadata
- Alerting, dashboards, APM, and infrastructure/service maps are built on top of these query services
- Shares indexing/tagging infrastructure across components

**Control Plane**
- Shared control plane tracks shard assignments, tenancy routing, and configuration for intake, storage, and query workers
- Enables safe rebalancing and scaling

---

## Part 2: Metrics Database Architecture

### Conceptual Split: Storage vs. Indexing

Datadog's metrics platform conceptually separates concerns:

**Timeseries DB (values)**
- Stores tuples of `<timeseries_id, timestamp, value>` (typically float64)
- Timeseries IDs are opaque numeric identifiers encoding metric name, tag set, and type via a separate index

**Timeseries Index (tags/metadata)**
- Stores tuples of `<timeseries_id, tags>` where tags is the full tag set (host, service, env, region, custom labels, etc.)
- Implemented as a custom database on top of RocksDB, optimized for filtering and grouping by tags at query time

### Benefits of Split Architecture

- Very compact, sequential storage of numeric time series data
- Flexible tag-based search and aggregation without denormalizing tags into the metric values store
- Allows independent scaling of index vs. values layers

### Metrics Pipeline: Intake → Storage → Query

**1. Intake**
- Agents send batched metrics to intake services
- Normalization of tags, application of rollups
- Data written to Kafka partitioned by tenant and metric key
- Related data lands on same downstream shards

**2. Storage**
- Kafka consumers implement short-term metrics storage layer
- Two main services:
  - **Timeseries DB service:** append-only storage of `<timeseries_id, timestamp, value>`
  - **Timeseries Index service:** maintains `<timeseries_id, tags>` and supports tag-based lookup/grouping
- Newer real-time storage (Monocle / Rust RTDB): uses log-structured merge tree (LSM) per shard for write-heavy workloads
- Data sharded by tenant, further partitioned by metric families to balance load and locality

**3. Query**
- Metrics query service receives requests with filters: metric name, tag selectors, time ranges, group-by dimensions
- Flow:
  1. Use index service to resolve set of timeseries IDs matching metric + tag filters
  2. Fan out to relevant RTDB nodes for those IDs and retrieve time-bucketed values
  3. Perform aggregations (sum, avg, percentile, etc.) and downsampling
  4. Return results for dashboards and alerts

### Key Architectural Choices

**LSM-based storage for metrics**
- Metrics are write-dominant; LSM trees buffer writes in memory and flush as sorted segments
- Minimizes random disk I/O, supports very high ingest rates
- Compaction merges segments over time, trading background work for predictable read paths and lower storage cost

**Shard-per-core (RTDB / Monocle)**
- Each node runs multiple independent shards, often one per CPU core
- Improves cache locality and reduces cross-core contention
- Fits well with batched time-series access patterns and heavy aggregation workloads

**Separate index vs. values**
- Tag changes and cardinality growth absorbed in index without rewriting all metric values
- Queries needing subset of series use index to prune work before touching value storage
- Improves performance at scale

**Tenant-aware sharding**
- Husky event storage and metrics engines route all tenant data to bounded sets of shards
- Simplifies multi-tenant isolation and cost control
- Locality of tenant data aids caching, compaction, and data protection

---

## Part 3: Logs, Events, and Husky Event Store

### Husky: Third-Generation Event Storage

Provides scalable ingestion architecture with exactly-once semantics for events using:
- Deterministic routing and sharding per tenant
- Ingestion workers (writers) that are stateless
- Event consumption from tenant shards with in-memory deduplication
- Event IDs and metadata stored in FoundationDB with transactional semantics

### Conflict Handling and Rebalancing

When shards are reassigned:
- Optimistic concurrency and versioned updates detect conflicts
- Workers refresh event-ID caches and adjust Kafka offsets as needed
- Architecture allows horizontal scaling while preserving correctness and tenant isolation

### Log Index Architecture

Datadog's log indexes are described as:
- Distributed, timeseries, columnar store
- Optimized for large scans and aggregations
- Columnar layout supports selective field reading (timestamp, service, status)
- Efficient compression critical for cost-effective log analytics

---

## Part 4: Discovery Engine - Agent Autodiscovery

### Purpose

Automatically detect what services/containers are running on a host and apply the right monitoring checks and configurations without manual per-instance setup.

### Core Mechanism

- Agent loads configuration templates for checks (NGINX, Redis, PostgreSQL, etc.) from multiple sources
- Sources: local files, key-value stores, orchestrator metadata
- Each template associated with container identifiers and selectors (labels, annotations, image names, etc.)
- Agent inspects local environment (Docker, Kubernetes, ECS, etc.) and matches containers to templates

### Dynamic Config Application

For each matched container, Agent instantiates concrete check configuration:
- `check_name + init_config + instance_config` derived from template
- As containers move or IPs change, Agent regenerates configurations
- Checks automatically follow the workload

### Kubernetes Example

Autodiscovery supports Kubernetes annotations:
```
service-discovery.datadoghq.com/<container_identifier>.check_names
...init_configs
...instances
```

These annotations tell the Agent which checks to run for a pod/container and how.

Agent watches Kubernetes API or local metadata endpoints to stay updated on pod lifecycles.

### Backend Service Discovery and Topology

Beyond the Agent, Datadog's backend builds higher-level service maps:

**Service detection via traces and metadata**
- APM instrumentation sends traces with service names, environments, resource names
- Backend aggregates into service entities

**Agents and integrations add metadata**
- Host, container, orchestrator metadata (labels, cluster, namespace, etc.)
- Used as tags in metrics and logs

**Topology and maps**
- Correlating tags across metrics, traces, logs infers service-to-service calls and dependencies
- Infrastructure topology inferred from tags
- Host agents, container agents, integration collectors continuously send metadata
- Topology graph updates as environment changes

### Autodiscovered Integrations

Some integrations (e.g., Confluent Cloud connectors) are autodiscovered by:
- Polling external APIs
- Listing resources
- Proposing them for monitoring
- Represented as entities in Datadog with metrics and status

### Architectural Rationale

**Agent-centric design**
- Pushing discovery close to workload (Agent) allows Datadog to react quickly to container/process changes
- Avoids heavy central polling
- Avoids tight coupling to single orchestrator
- Keeps central control plane simpler
- Agent normalizes environment-specific details

**Metadata as unifying key**
- Tags derived from orchestrator metadata, traces, host information provide uniform way to describe services
- Same tag system drives discovery views, dashboards, alert scoping, access patterns in metrics/log indexes
- Reduces conceptual and implementation duplication

---

## Part 5: Datadog Catalog Architecture

### Distinction: Software Catalog vs. Service Catalog vs. Infrastructure List

**Service Catalog (old name)**
- Original feature focused only on services (APM/USM-discovered services plus manually registered)
- Essentially a "services registry" with metadata and ownership around each service

**Software Catalog (current, superset)**
- Expanded capabilities of Datadog's Software Catalog, formerly Service Catalog
- Adds entity types: datastore, queue, API, system, custom entities
- Richer relationships and scorecards
- Uses same core catalog engine

**Infrastructure List (not a catalog)**
- Central, high-level view of every host in environment
- Can filter and sort using host tags
- Backed by infrastructure metadata
- NOT part of Software Catalog entity graph

### Three-Layer Model Sharing Tags

1. **Software Catalog (top layer) – logical components and relationships**
   - Entities: services, APIs, datastores, queues, systems, custom entities
   - Source: service definitions (YAML/JSON), APM/USM discovery, imports from ServiceNow/Backstage
   - Role: Single source of truth for software components, unifying real-time observability data

2. **Infrastructure Inventory (middle layer) – physical infrastructure primitives**
   - Hosts, containers, processes tracked separately in Infrastructure List
   - Linked to services via unified service tagging
   - Backed by Agent discovery and cloud integrations

3. **Resource Catalog (infrastructure governance layer)**
   - Unified inventory of cloud resources across AWS, Azure, GCP
   - Tracks hundreds of resource types via cloud integrations
   - Provides governance, compliance tracking, security posture visualization

---

## Part 6: Core Catalog Systems

### 1. Software Catalog

#### Native Entity Types (Schema v3)

| Entity Kind | Purpose | Example Use Case |
|---|---|---|
| service | Deployable business service or microservice | Web API, worker process, backend service |
| datastore | Persistent data storage component | PostgreSQL database, Redis cache, MongoDB cluster |
| queue | Message queue or event stream | Kafka topic, RabbitMQ queue, AWS SQS |
| api | Published API interface | REST API, gRPC service, GraphQL endpoint |
| system | Logical grouping of related components | "Checkout System" containing cart service + payment queue + order DB |
| frontend | Browser-based or mobile application | React SPA, mobile app (linked to RUM data) |

#### Schema Structure (v3)

Entities defined through Kubernetes-style declarative schema (v3), stored as YAML or JSON files:

```yaml
apiVersion: v3
kind: service
metadata:
  name: shopping-cart
  displayName: Shopping Cart
  namespace: default
  owner: backend-team
  additionalOwners:
    - name: sre-team
      type: operator
  tags:
    - env:production
    - tier:critical
  links:
    - name: runbook
      url: https://example.com/runbook
  contacts:
    - email: team@example.com
spec:
  lifecycle: production
  tier: 1
  type: web
  languages:
    - python
    - go
  dependsOn:
    - service:auth-api
    - datastore:postgres-db
  datadog:
    performanceData:
      tags:
        - service:shopping-cart
        - env:production
```

#### Entity Creation & Discovery Pathways

**1. Automatic APM discovery**
- When APM tracing is instrumented, Datadog auto-detects services from trace metadata
- Each unique service tag becomes a `kind:service` entity in Software Catalog
- Populated with performance data, topology, tags
- Discovery continuous and real-time: new services appear as traces arrive

**2. Universal Service Monitoring (USM)**
- For uninstrumented workloads, USM uses eBPF to parse HTTP/S traffic at kernel level
- Automatically discovers services and adds them to catalog with RED metrics
- Works regardless of programming language

**3. Agent Autodiscovery (Container Integrations)**
- For containers and Kubernetes pods, Agent's Autodiscovery feature automatically detects running workloads
- Scans container labels, Kubernetes annotations, orchestrator metadata
- Matches containers to configuration templates
- Instantiates monitoring checks dynamically as containers start/stop
- Does not directly create Software Catalog entities but complements APM/USM discovery by enriching metadata

**4. Cloud Resource Discovery**
- Resource Catalog populates via cloud provider API polling
- AWS, Azure, GCP integrations enabled
- Datadog periodically queries cloud APIs and ingests resource metadata
- Asynchronous, eventual consistency: new resources appear within minutes

**5. Manual Entity Declaration**
- YAML files committed to repositories (.datadog/entity.datadog.yaml)
- API: HTTP POST to /api/v2/catalog/entity with JSON payload
- Terraform: datadog_software_catalog resource
- UI: "Create Entity" wizard

#### Relationships and Hierarchy

Relationships modeled as directed, typed edges between entities:

| Relationship | Source → Target | Description | Example |
|---|---|---|---|
| dependsOn | Service/API/Queue → Service/Datastore/Queue | Declares explicit dependencies | shopping-cart → auth-api |
| componentOf | Service/Datastore/Queue/API → System | Declares membership in logical system | payment-service → checkout-system |
| providesApi | Service → API | Service implements API | user-service → user-api |
| consumesApi | Service → API | Service calls API | web-frontend → user-api |

**Hierarchical Grouping vs. Strict Hierarchy**

Unlike Dynatrace's strict 5-tier hierarchy (Datacenter → Host → Process → Service → Application), Datadog uses:
- **Flat graph model:** Services linked via `dependsOn`; Systems group components
- **System entities:** Logical containers grouping related services, datastores, queues, APIs
- **Service Map clustering:** APM/USM automatically cluster services by call volume/affinity
- **No formal infrastructure hierarchy:** Hosts/containers tracked separately, linked via tags, not formal relationships

#### Entity Identification

Entity IDs are human-readable, user-defined names specified in `metadata.name` field:

```yaml
apiVersion: v3
kind: service
metadata:
  name: shopping-cart       # This becomes the entity ID
  namespace: default        # Optional, defaults to "default"
```

Referenced as `service:shopping-cart` or `service:default/shopping-cart`

**Trade-offs**
- Pros: Human-readable, easy to reference in configs and dashboards
- Cons: Requires manual coordination to avoid naming collisions; renaming requires updating all references

#### Entity Metadata

**Core Metadata (all entity kinds)**

| Field | Purpose | Example |
|---|---|---|
| metadata.name | Unique identifier | payment-api |
| metadata.displayName | Human-friendly label | Payment Processing API |
| metadata.owner | Primary owning team | payments-team |
| metadata.tags | Filter/group entities; link to metrics | ['env:prod', 'tier:critical', 'region:us-east'] |
| metadata.links | External resources | Runbooks, docs, repos (with type/provider) |
| metadata.contacts | On-call/team contacts | Email, Slack, MS Teams |
| metadata.integrations.pagerduty | PagerDuty service URL | https://acme.pagerduty.com/service-directory/PXYZ |

**Spec Fields (vary by kind)**

For `kind:service`:
- `spec.lifecycle`: Stage (production, experimental, deprecated)
- `spec.tier`: Criticality (1, 2, 3, 4 or critical, high, medium, low)
- `spec.type`: Service type (web, grpc, rest, graphql, worker, custom)
- `spec.languages`: Implementation languages (['python', 'go'])
- `spec.datadog.performanceData.tags`: Metric filter tags (['service:shopping-cart', 'env:prod'])

#### Performance Data Linking

The `spec.datadog` section connects catalog entities to observability data:

```yaml
spec:
  datadog:
    performanceData:
      tags: ['service:shopping-cart', 'env:production']
    logs:
      - name: "Error logs"
        query: "service:shopping-cart status:error"
    events:
      - name: "Deployments"
        query: "tags:deployment AND service:shopping-cart"
```

Allows catalog UI to display real-time performance metrics, logs, events directly on entity detail page.

### 2. Resource Catalog

Datadog's infrastructure governance layer, providing unified inventory of cloud resources across AWS, Azure, and Google Cloud Platform.

#### Supported Resource Types (Examples)

**AWS:** aws_ec2_instance, aws_s3_bucket, aws_rds_instance, aws_lambda_function, aws_ecs_task, aws_vpc, aws_security_group

**Azure:** azure_vm, azure_app_service, azure_blob_storage, azure_sql_database, azure_container_instance

**GCP:** gcp_compute_instance, gcp_compute_instance_template, gcp_storage_bucket, gcp_sql_instance

#### Discovery Mechanism

Resources discovered automatically via cloud provider API polling when cloud integrations enabled:
- Datadog periodically queries cloud APIs (e.g., AWS EC2 DescribeInstances, Azure Resource Manager)
- Ingests resource metadata: names, IDs, tags, configuration
- Asynchronous, eventual consistency: new resources appear within minutes

#### Governance Capabilities

- **Inventory views:** Filter, group, drill into resources by type, region, account, user-defined tags
- **Tagging policies:** Define/enforce tagging rules (e.g., "all VMs must have a team tag")
- **Compliance tracking:** Custom policies track adherence to infrastructure best practices
- **Security posture:** Visualize misconfigurations/threats via map view or list, grouped by type/severity

#### Separation from Metrics

Resource Catalog entities NOT co-located with metrics data; stored in separate metadata/catalog store and linked via tags (e.g., service, env, region).

### 3. Infrastructure Primitives

Datadog tracks infrastructure-level entities—hosts, containers, processes—outside formal catalog systems. Appear in dedicated views (Infrastructure List, Host Maps, Container Maps); foundation for metric collection.

#### Entity Types

| Entity Type | Description | Discovery Mechanism |
|---|---|---|
| Host | Physical server, VM, or cloud instance running Datadog Agent | Agent reports hostname and metadata |
| Container | Docker container, Kubernetes pod, ECS task | Agent scans container runtime and K8s API |
| Process | Running OS process on a host | Agent collects process list |

#### Hierarchy and Relationships

Two-level infrastructure hierarchy:
1. **Host (top level)** → runs Datadog Agent
2. **Container (child of Host)** → runs inside host or VM

Processes tracked but NOT formally modeled as distinct entities with IDs; attributes of hosts/containers.

**Contrast with Dynatrace:** Dynatrace models 5-tier hierarchy (Datacenter → Host → Process → Service → Application); Datadog does not have Datacenter/Process entities in catalog.

#### Linking to Services

Infrastructure entities connect to Software Catalog services via unified service tagging (service, env, version tags):
- Service Map correlates trace-derived service topology with infrastructure metadata
- Shows which hosts/containers run which services
- Relationship is tag-based and implicit, not formal catalog relationship like Dynatrace

### 4. Database Monitoring Entities

Databases NOT automatically first-class entities in Software Catalog or Resource Catalog by default.

#### How Databases Appear

- **Resource Catalog:** Cloud-managed databases (aws_rds_instance, gcp_sql_instance) if cloud integration enabled
- **Software Catalog:** Databases can be manually declared as `kind:datastore` entities
- **DBM views:** Database Monitoring provides specialized interfaces for query metrics, schemas, recommendations

#### Manual Creation

Databases do NOT auto-populate Software Catalog from DBM telemetry; engineers must manually create datastore entities or rely on cloud resource discovery.

---

## Part 7: Comparison to Dynatrace Model

| Dimension | Dynatrace | Datadog |
|---|---|---|
| Entity universality | Every monitored object is an ENTITY with unique ID | Separate systems: Software Catalog (services), Resource Catalog (infrastructure), Infrastructure List (hosts/containers), DBM (databases) |
| Entity ID format | Deterministic hash (e.g., SERVICE-649B4E44CBA804F4) from attributes; stable across executions | Human-readable metadata.name (e.g., shopping-cart); user-defined, requires naming conventions |
| Auto-creation | Entities auto-created by OneAgent via discovery; manual via CUSTOM_DEVICE | Multiple pathways: APM traces, USM (eBPF), Agent autodiscovery, cloud integrations, manual YAML/API |
| Hierarchy | Strict 5-tier: Datacenter → Host → Process → Service → Application | Flat graph model: Services linked via dependsOn; Systems group components; no Datacenter/Process entities in catalog |
| Database modeling | Non-tier entities monitored via extensions | Not first-class catalog entities; tracked via DBM product or manual kind:datastore declarations |
| Infrastructure entities | Host, Process, Datacenter are first-class entities | Hosts/containers tracked separately in Infrastructure List; linked via tags, not formal relationships |
| Relationship types | Implicit via hierarchy (Service belongs to Process, Process runs on Host) | Explicit typed relationships: dependsOn, componentOf, providesApi |
| Topology discovery | OneAgent builds topology automatically | APM traces infer service dependencies; USM discovers HTTP-level calls; Service Map clusters by affinity |
| Cross-layer linking | Single entity DB unifies infrastructure and services (e.g., SERVICE → PROCESS → HOST) | Tag-based linking (service, env, host tags) across separate systems; must pivot between views |
| Entity schema | Centralized, proprietary entity model | Kubernetes-style YAML v3 schema with apiVersion, kind, metadata, spec |

---

## Part 8: Key Architectural Rationale

### End-to-End Flow

1. **Agents discover workloads, configure checks automatically, emit telemetry enriched with tags**
2. **Intake normalizes and routes telemetry into Kafka, then into specialized databases**
   - LSM-based time series engines
   - Log column stores
   - Husky event storage
3. **Index services map tags and metric/log identities to physical shards and time series**
   - Enable fast tag-based filtering/grouping during queries
4. **Query and analytics services compose results across backends**
   - Power dashboards, alerts, APM views, topology maps

### Key Design Trade-Offs

- **Separate index vs. value stores:** Flexibility for high-cardinality tags without penalizing write path
- **LSM trees and per-core sharding:** Match streaming, append-only nature of metrics/events, enabling trillions of points per day
- **Agent-based discovery with tag-centric modeling:** System extensible as new runtimes, orchestrators, integrations appear
- **Multi-catalog architecture:** Trades unified querying for specialized features (Resource Catalog governance, Software Catalog scorecards)

---

## Part 9: Practical Recommendations

### For Organizations Considering Datadog's Catalog Model

1. **Adopt unified service tagging early**
   - service, env, version tags are primary linkage mechanism
   - Unifies Software Catalog entities, metrics, logs, traces, infrastructure
   - Enforce consistent tagging via CI/CD pipelines

2. **Leverage USM for brownfield services**
   - Enable Universal Service Monitoring to auto-populate catalog with uninstrumented services
   - Avoid months-long manual APM rollout

3. **Define custom entity types strategically**
   - For pipelines, libraries, non-native components, create custom kinds early
   - Establish governance patterns before organic sprawl

4. **Combine APM and Resource Catalog**
   - Link cloud resources (via tags) to services in Software Catalog
   - Bridge infrastructure-application gap

5. **Plan for database entity management**
   - If databases are critical dependencies, establish process to create kind:datastore entities
   - DBM will not auto-populate catalog

---

## Conclusion

Datadog's architecture prioritizes:
- **Specialized optimization** for each observability domain (metrics, logs, traces, events)
- **Tag-driven unification** across separate systems
- **Breadth-first product strategy** over monolithic entity model
- **Flexibility and extensibility** for distinct observability needs

This offers flexibility and cost-effectiveness but requires users to orchestrate multiple subsystems and manage cross-catalog linking via tagging conventions.
