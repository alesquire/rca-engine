```plantuml
@startuml
' ===========================
' Software Catalog Entity Model (v3-style)
' ===========================

entity "Entity" as Entity {
  * entity_id       : string <<PK>>
  --
  api_version       : string
  kind              : string
  metadata_name     : string
  display_name      : string
  description       : string
  lifecycle         : string
  tier              : string
  type              : string
  languages         : string
  tags              : json
  extensions        : json
}

' Optional typed specializations (can also be just kind values on Entity)
entity "System" as System {
  * entity_id : string <<PK,FK>>
}

entity "ServiceEntity" as ServiceEntity {
  * entity_id : string <<PK,FK>>
}

entity "Datastore" as Datastore {
  * entity_id : string <<PK,FK>>
}

entity "Queue" as Queue {
  * entity_id : string <<PK,FK>>
}

entity "APIEntity" as APIEntity {
  * entity_id : string <<PK,FK>>
}

entity "Library" as Library {
  * entity_id : string <<PK,FK>>
}

Entity ||--|| System
Entity ||--|| ServiceEntity
Entity ||--|| Datastore
Entity ||--|| Queue
Entity ||--|| APIEntity
Entity ||--|| Library

' ---------------------------
' System components
' ---------------------------
entity "SystemComponent" as SystemComponent {
  * system_entity_id    : string <<FK>>
  * component_entity_id : string <<FK>>
  --
  component_role        : string  ' service / datastore / queue / api / library
}

System ||--o{ SystemComponent : "has component"
Entity ||--o{ SystemComponent : "is component of"

' ---------------------------
' Ownership
' ---------------------------
entity "Owner" as Owner {
  * owner_id    : string <<PK>>
  --
  name         : string
  type         : string   ' team, operator, stakeholder, etc.
}

entity "EntityOwner" as EntityOwner {
  * entity_id  : string <<FK>>
  * owner_id   : string <<FK>>
  --
  role        : string    ' primary, additional
}

Entity ||--o{ EntityOwner : "owned by"
Owner  ||--o{ EntityOwner : "owns"

' ---------------------------
' Contacts
' ---------------------------
entity "Contact" as Contact {
  * contact_id : string <<PK>>
  --
  entity_id    : string <<FK>>
  name         : string
  type         : string   ' email, slack, oncall, etc.
  value        : string
}

Entity ||--o{ Contact : "has contact"

' ---------------------------
' Links (docs, repos, runbooks)
' ---------------------------
entity "Link" as Link {
  * link_id    : string <<PK>>
  --
  entity_id    : string <<FK>>
  name         : string
  type         : string   ' runbook, doc, repo, dashboard, etc.
  provider     : string
  url          : string
}

Entity ||--o{ Link : "has link"

' ---------------------------
' Integrations (PagerDuty, etc.)
' ---------------------------
entity "IntegrationEndpoint" as IntegrationEndpoint {
  * integration_id : string <<PK>>
  --
  entity_id        : string <<FK>>
  provider         : string   ' pagerduty, opsgenie, etc.
  key              : string
  value            : string
}

Entity ||--o{ IntegrationEndpoint : "has integration"

' ---------------------------
' Code locations
' ---------------------------
entity "CodeLocation" as CodeLocation {
  * code_location_id : string <<PK>>
  --
  entity_id         : string <<FK>>
  repository_url    : string
}

entity "CodePath" as CodePath {
  * code_path_id     : string <<PK>>
  --
  code_location_id  : string <<FK>>
  path_glob         : string
}

Entity       ||--o{ CodeLocation : "has code"
CodeLocation ||--o{ CodePath     : "has path"

' ---------------------------
' Saved queries (logs/events)
' ---------------------------
entity "SavedQuery" as SavedQuery {
  * saved_query_id : string <<PK>>
  --
  entity_id       : string <<FK>>
  type            : string   ' log or event
  name            : string
  query           : string
}

Entity ||--o{ SavedQuery : "has saved query"

' ---------------------------
' Inheritance between entities
' ---------------------------
entity "EntityInheritance" as EntityInheritance {
  * child_entity_id  : string <<FK>>
  * parent_entity_id : string <<FK>>
  --
  mode              : string   ' explicit / implicit
}

Entity ||--o{ EntityInheritance : "inherits from (child)"
Entity ||--o{ EntityInheritance : "is parent of"

@enduml
```

| Class / Entity            | Description                                                                                                                                                                                                                                        |
|:--------------------------|:---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Entity**                | Generic catalog item representing any component (system, service, datastore, queue, API, library, or custom type); holds common fields such as `apiVersion`, `kind`, `metadata.name`, display name, lifecycle, tier, tags, and extensions.[^2][^1] |
| **System**                | High‑level logical grouping of components (services, datastores, queues, APIs, libraries, etc.) that together deliver a product or capability; used to model application or domain‑level systems (for example “shopping-cart”).[^2][^3]            |
| **ServiceEntity**         | Deployed application/service instance (for example API, backend, worker) that usually maps to APM services; carries ownership, runtime metadata, and links to code, runbooks, dashboards, and telemetry.[^2][^4]                                   |
| **Datastore**             | Any persistent storage component such as databases, data warehouses, caches, or object stores that services depend on; modeled as its own entity kind (for example `datastore:orders-postgres`).[^2][^3]                                           |
| **Queue**                 | Message broker or queueing component (for example Kafka topics, SQS queues, RabbitMQ queues) used for async communication between services, represented as a first‑class entity kind.[^2][^3]                                                      |
| **APIEntity**             | Logical API surface (HTTP, gRPC, etc.) that may be exposed by one or more services; used to model endpoints and contracts separately from the underlying service implementations.[^2][^3]                                                          |
| **Library**               | Shared code library, SDK, or internal package that multiple services depend on; treated as an entity so that ownership, scorecards, and dependencies can be tracked even if it is not directly deployed.[^5][^1]                                   |
| **CustomEntity**          | User‑defined entity type created via “custom entity types” (for example pipeline, CI job, AI agent, internal tool) so teams can model architecture components beyond the built‑in kinds.[^5][^1]                                                   |
| **SystemComponent**       | Join/relationship entity linking a `System` to its component entities (services, datastores, queues, APIs, libraries), capturing that “system X consists of components A, B, C…”.[^2]                                                              |
| **Owner**                 | Team or group that can be assigned as primary or additional owner of entities, enabling clear responsibility mapping across services, systems, and other components.[^2][^6]                                                                       |
| **EntityOwner**           | Join entity connecting an `Entity` with one or more `Owner` records and a role (for example primary, additional), representing the ownership list on each entity.[^2][^6]                                                                          |
| **Contact**               | Contact method attached to an entity, such as email, Slack channel, on‑call rotation, or ticket queue, defined in `metadata.contacts` to help teams reach the right people quickly.[^2][^6]                                                        |
| **Link**                  | Documentation or tooling link associated with an entity (runbooks, dashboards, repos, design docs, status pages, etc.), defined in `metadata.links`.[^2]                                                                                           |
| **IntegrationEndpoint**   | External system integration reference for an entity, such as PagerDuty or Opsgenie services and other providers, used to tie catalog entries into incident and on‑call tools.[^2][^6]                                                              |
| **CodeLocation**          | Code repository location for an entity, defined via `datadog.codeLocations` (repository URL and root), connecting catalog entries to the source code that implements them.[^2]                                                                     |
| **CodePath**              | One of potentially many sub‑paths or globs within a repository that belong to an entity (for example specific service or library folders), allowing fine‑grained mapping from code structure to catalog entities.[^2]                              |
| **SavedQuery**            | Predefined log or event query (for example deployment events, domain‑specific events) attached to an entity so users can pivot directly from the catalog to filtered telemetry views.[^2]                                                          |
| **Integration (logical)** | High‑level notion that an entity is connected to an external system (for example ticketing, CI/CD, security scanner); in the ER model, materialized via `IntegrationEndpoint` rows with provider‑specific keys/values.[^2][^6]                     |
| **EntityInheritance**     | Relationship capturing explicit or implicit inheritance between entities where a child entity derives metadata from a parent (for example components inheriting system‑level fields), as described in the v3 entity model.[^2]                     |


[^1]: https://docs.datadoghq.com/internal_developer_portal/software_catalog/entity_model/custom_entities/

[^2]: https://docs.datadoghq.com/internal_developer_portal/software_catalog/entity_model/

[^3]: https://docs.datadoghq.com/internal_developer_portal/software_catalog/entity_model/native_entities/

[^4]: https://www.datadoghq.com/product/internal-developer-portal/

[^5]: https://www.datadoghq.com/blog/software-catalog-custom-entities/

[^6]: https://docs.datadoghq.com/internal_developer_portal/

[^7]: https://www.devopsdigest.com/datadog-launches-internal-developer-portal

[^8]: https://app.daily.dev/posts/model-your-architecture-with-custom-entities-in-the-datadog-software-catalog-bohxoq0xy

[^9]: https://datadoghq.dev/datadog-api-client-ruby/DatadogAPIClient/V2/SoftwareCatalogAPI.html

[^10]: https://www.facebook.com/datadoghq/posts/model-your-architecture-your-way-with-custom-entities-in-the-datadog-software-ca/1281943823949378/

[^11]: https://docs.datadoghq.com/api/latest/software-catalog/

