<img src="https://r2cdn.perplexity.ai/pplx-full-logo-primary-dark%402x.png" style="height:64px;margin-right:32px"/>

# There is such concept in Datadog as Resource [https://docs.datadoghq.com/tracing/glossary/\#resources](https://docs.datadoghq.com/tracing/glossary/#resources)

Resource belong to service. If there are several service instances (with different envs and versions)- will these instances have different resources?

Short answer:

- Different **envs** are treated as separate scopes, so you effectively get separate resource sets per `env+service`.
- Different **versions** of the same `env+service` **share the same resources**, but you can slice those resource metrics by `version` as a tag.


## How Datadog scopes resources

From the APM glossary:

- A **service** groups endpoints, queries, or jobs.[^1]
- A **resource** is a specific endpoint / query / job within that service (for example `GET /productpage`).[^1]

So “resource” is a name that’s **scoped to a service**.

## Cardinality rules that show the exact keys

The APM troubleshooting page has explicit limits for APM cardinality:

> Datadog accepts the following combinations for a given 40‑minute interval:
> -  5000 unique `environments` and `service` combinations
> -  100 unique `operation names` per `environment` and `service`
> -  1000 unique `resources` per `environment`, `service`, and `operation name`
> -  30 unique `versions` per `environment` and `service`[^1]

This tells us:

- **Resources are keyed by `(env, service, operation name, resource)`**.
- **Versions are a separate dimension keyed by `(env, service, version)`**, *not* part of the resource key.[^2][^1]


## What that means for your question

- If you run the same logical service in multiple **envs** (say `env=prod` and `env=staging`), Datadog treats these as **separate env–service combinations**.
    - The same resource name (for example `GET /checkout`) exists separately under `env=prod, service=checkout` and `env=staging, service=checkout`.
    - Metrics and traces are scoped per env; in the UI you normally select one env at a time.[^3][^1]
- If you have multiple **versions** of the same `env+service` (blue/green, canary, etc.), Datadog **does not create new resources per version**.
    - The resource identity is still “this operation within this env+service”.
    - `version` is a tag attached to spans and trace metrics, so you can break down a given resource’s metrics by version (for example, `GET /checkout` split by `version:1.2.3` vs `version:1.2.4`).[^4][^2]

So: multiple service instances across envs → separate resource sets per env; multiple versions of the same env+service → the **same resources**, enhanced with a `version` tag for filtering and comparison.
<span style="display:none">[^10][^11][^12][^13][^14][^15][^5][^6][^7][^8][^9]</span>

<div align="center">⁂</div>

[^1]: https://docs.datadoghq.com/tracing/troubleshooting/

[^2]: https://docs.datadoghq.com/tracing/metrics/metrics_namespace/

[^3]: https://docs.datadoghq.com/tracing/services/services_map/

[^4]: https://docs.datadoghq.com/getting_started/tagging/unified_service_tagging/

[^5]: https://docs.datadoghq.com/tracing/services/inferred_services/

[^6]: https://stackoverflow.com/questions/73192984/datadog-apm-resource-column-is-not-giving-correct-values

[^7]: https://www.datadoghq.com/blog/unified-service-tagging/

[^8]: https://docs.datadoghq.com/internal_developer_portal/software_catalog/entity_model/

[^9]: https://docs.datadoghq.com/tracing/guide/setting_primary_tags_to_scope/

[^10]: https://docs.datadoghq.com/extend/dogstatsd/

[^11]: https://docs.datadoghq.com/tracing/trace_collection/library_config/dotnet-framework/

[^12]: https://docs.datadoghq.com/standard-attributes/

[^13]: https://docs.datadoghq.com/tracing/trace_pipeline/ingestion_mechanisms/

[^14]: https://docs.lightstep.com/docs/ingest-traces-from-datadog

[^15]: https://docs.datadoghq.com/logs/log_configuration/attributes_naming_convention/

