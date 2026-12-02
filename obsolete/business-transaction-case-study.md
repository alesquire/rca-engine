# Business Transaction Case Study — get-products and purchase

This case study defines two Business Transactions (BTs) used by the BT-scoped RCA notebook ([rca-case-study-bt.ipynb](rca-case-study-bt.ipynb)). It is the design output of Substep 1 of [step.1.19](../plan/step.1.19.business-operations-and-steps.md).

## Context

* BT/BTI/Step concepts: see [analysis/business-transactions.md](../docs/analysis/business-transactions.md) (the legacy design — main idea only) and the data model in the [step description](../plan/step.1.19.business-operations-and-steps.md).
* Underlying topology: [sample-data/service-and-operation/topology/topology.yaml](../data/sample-data/service-and-operation/topology/topology.yaml). The two BTs reuse the existing service edges — no new operations or edges are introduced.
* Existing operation/metric catalog: [sample-data/service-and-operation/key-metric-registry/key-metric-registry.csv](../data/sample-data/service-and-operation/key-metric-registry/key-metric-registry.csv).

## Modeling rules

* **One step = one operation = one span.** A cross-service call produces two steps: a `client.X` step on the caller and a `server.X` step on the callee.
* **Step parent.** Every non-root step has a parent step. The parent of a server step is the corresponding client step on the caller side; the parent of a client step is the server step (or another client step) that initiated it.
* **Subgraph layout.** In the diagrams below each service is rendered as a Mermaid subgraph. The flow alternates `server → client` (within a service subgraph) → `server → client → ...` (across subgraphs).
* **Repeated step (×N).** When the same operation is called multiple times within one BT instance (e.g., once per cart item), it is modeled as a single step with frequency annotation, not N separate steps.

## Color legend

* **Light blue, black font** — BT root step.
* **Light orange, black font** — repeated step (×N).
* **Light red, black font** — step on the incident critical path (latency anomaly).
* **Dark grey, white font** — healthy step (no anomaly).

## BT `get-products`

User opens the catalog page. Repeated operation: `recommendationservice.client.GetProduct` and its `productcatalogservice.server.GetProduct` callee (called once per recommended item). `cartservice` does NOT participate.

```mermaid
flowchart LR
    User([User])
    subgraph FE [frontend]
        S1["S1<br/>server.frontend"]
        S2["S2<br/>client.ListProducts"]
        S4["S4<br/>client.ListRecommendations"]
        S8["S8<br/>client.GetAds"]
    end
    subgraph PC [productcatalogservice]
        S3["S3<br/>server.ListProducts"]
        S7["S7<br/>server.GetProduct"]
    end
    subgraph RS [recommendationservice]
        S5["S5<br/>server.ListRecommendations"]
        S6["S6 ×N<br/>client.GetProduct"]
    end
    subgraph AD [adservice]
        S9["S9<br/>server.GetAds"]
    end

    User --> S1
    S1 --> S2 --> S3
    S1 --> S4 --> S5 --> S6 --> S7
    S1 --> S8 --> S9

    classDef default fill:#3b3b3b,stroke:#888,color:#fff
    classDef root fill:#e1f5ff,stroke:#0077b6,stroke-width:2px,color:#000
    classDef repeated fill:#fff4e1,stroke:#e07b00,stroke-width:2px,color:#000
    class S1 root
    class S6,S7 repeated
```

Step tree:

| Step ID | Operation | Parent | Frequency | Notes |
|---------|-----------|--------|-----------|-------|
| S1 | `frontend.server.frontend` | — | 100% | BT root (incoming HTTP) |
| S2 | `frontend.client.ListProducts` | S1 | 100% | — |
| S3 | `productcatalogservice.server.ListProducts` | S2 | 100% | — |
| S4 | `frontend.client.ListRecommendations` | S1 | 100% | — |
| S5 | `recommendationservice.server.ListRecommendations` | S4 | 100% | — |
| S6 | `recommendationservice.client.GetProduct` | S5 | 100% | Repeated ×N per recommended item |
| S7 | `productcatalogservice.server.GetProduct` | S6 | 100% | Callee of S6; repeated ×N |
| S8 | `frontend.client.GetAds` | S1 | 100% | — |
| S9 | `adservice.server.GetAds` | S8 | 100% | — |

Services in BT topology: `frontend`, `productcatalogservice`, `recommendationservice`, `adservice`. `cartservice`, `redis`, `checkoutservice`, `paymentservice`, `currencyservice`, `shippingservice`, `emailservice` are excluded.

## BT `purchase`

User adds an item to cart and checks out. Two top-level user actions: `AddItem` and `PlaceOrder`. The `PlaceOrder` flow internally re-reads the cart, looks up products and currency conversions per item (×N), reserves shipping, charges payment, ships, sends confirmation, and empties the cart. Repeated operations (×N items): `checkoutservice.client.GetProduct`/`server.GetProduct` and `checkoutservice.client.Convert`/`server.Convert`. Each `cartservice.server.*` step has a `cartservice.client.redis` child step (Redis backs the cart state).

```mermaid
flowchart LR
    User([User])
    subgraph FE [frontend]
        S1["S1<br/>server.frontend"]
        S2["S2<br/>client.AddItem"]
        S5["S5<br/>client.PlaceOrder"]
    end
    subgraph CS [cartservice]
        S3["S3<br/>server.AddItem"]
        S4["S4<br/>client.redis"]
        S8["S8<br/>server.GetCart"]
        S9["S9<br/>client.redis"]
        S23["S23<br/>server.EmptyCart"]
        S24["S24<br/>client.redis"]
    end
    subgraph RD [redis]
        RDS([redis])
    end
    subgraph CK [checkoutservice]
        S6["S6<br/>server.PlaceOrder"]
        S7["S7<br/>client.GetCart"]
        S10["S10 ×N<br/>client.GetProduct"]
        S12["S12 ×N<br/>client.Convert"]
        S14["S14<br/>client.GetQuote"]
        S16["S16<br/>client.Charge"]
        S18["S18<br/>client.ShipOrder"]
        S20["S20<br/>client.SendOrderConfirmation"]
        S22["S22<br/>client.EmptyCart"]
    end
    subgraph PC [productcatalogservice]
        S11["S11 ×N<br/>server.GetProduct"]
    end
    subgraph CY [currencyservice]
        S13["S13 ×N<br/>server.Convert"]
    end
    subgraph SH [shippingservice]
        S15["S15<br/>server.GetQuote"]
        S19["S19<br/>server.ShipOrder"]
    end
    subgraph PM [paymentservice]
        S17["S17<br/>server.Charge"]
    end
    subgraph EM [emailservice]
        S21["S21<br/>server.SendOrderConfirmation"]
    end

    User --> S1
    S1 --> S2 --> S3 --> S4 --> RDS
    S1 --> S5 --> S6
    S6 --> S7 --> S8 --> S9 --> RDS
    S6 --> S10 --> S11
    S6 --> S12 --> S13
    S6 --> S14 --> S15
    S6 --> S16 --> S17
    S6 --> S18 --> S19
    S6 --> S20 --> S21
    S6 --> S22 --> S23 --> S24 --> RDS

    classDef default fill:#3b3b3b,stroke:#888,color:#fff
    classDef root fill:#e1f5ff,stroke:#0077b6,stroke-width:2px,color:#000
    classDef repeated fill:#fff4e1,stroke:#e07b00,stroke-width:2px,color:#000
    classDef anomaly fill:#ffe1e1,stroke:#c1121f,stroke-width:2px,color:#000
    class S1 root
    class S2,S5,S6,S7,S22,S3,S8,S23 anomaly
    class S10,S11,S12,S13 repeated
```

Step tree:

| Step ID | Operation | Parent | Frequency | Notes |
|---------|-----------|--------|-----------|-------|
| S1 | `frontend.server.frontend` | — | 100% | BT root (incoming HTTP) |
| S2 | `frontend.client.AddItem` | S1 | 100% | User action: add to cart; on critical path |
| S3 | `cartservice.server.AddItem` | S2 | 100% | On critical path |
| S4 | `cartservice.client.redis` | S3 | 100% | Healthy (Redis is fine) |
| S5 | `frontend.client.PlaceOrder` | S1 | 100% | User action: checkout; on critical path |
| S6 | `checkoutservice.server.PlaceOrder` | S5 | 100% | On critical path |
| S7 | `checkoutservice.client.GetCart` | S6 | 100% | On critical path |
| S8 | `cartservice.server.GetCart` | S7 | 100% | On critical path |
| S9 | `cartservice.client.redis` | S8 | 100% | Healthy (Redis is fine) |
| S10 | `checkoutservice.client.GetProduct` | S6 | 100% | Repeated ×N per item |
| S11 | `productcatalogservice.server.GetProduct` | S10 | 100% | Callee of S10; repeated ×N |
| S12 | `checkoutservice.client.Convert` | S6 | 100% | Repeated ×N per item |
| S13 | `currencyservice.server.Convert` | S12 | 100% | Callee of S12; repeated ×N |
| S14 | `checkoutservice.client.GetQuote` | S6 | 100% | — |
| S15 | `shippingservice.server.GetQuote` | S14 | 100% | — |
| S16 | `checkoutservice.client.Charge` | S6 | 100% | — |
| S17 | `paymentservice.server.Charge` | S16 | 100% | — |
| S18 | `checkoutservice.client.ShipOrder` | S6 | 100% | — |
| S19 | `shippingservice.server.ShipOrder` | S18 | 100% | — |
| S20 | `checkoutservice.client.SendOrderConfirmation` | S6 | 100% | — |
| S21 | `emailservice.server.SendOrderConfirmation` | S20 | 100% | — |
| S22 | `checkoutservice.client.EmptyCart` | S6 | 100% | On critical path |
| S23 | `cartservice.server.EmptyCart` | S22 | 100% | On critical path |
| S24 | `cartservice.client.redis` | S23 | 100% | Healthy (Redis is fine) |

Services in BT topology: all services from the Online Boutique architecture except `adservice` and `recommendationservice`.

## Anomaly scenario and incident critical path

`cartservice` CPU saturation is the root cause (preserves the prior RCAEval problem domain — see [rca-case-study.md](rca-case-study.md)). The incident critical path is exactly:

`cartservice CPU` → `cartservice` server latency → `checkoutservice` latency → `frontend` latency

Only these three services experience anomalies. `redis`, `productcatalogservice`, `currencyservice`, `shippingservice`, `paymentservice`, `emailservice` stay healthy — they are called by `checkoutservice` but their own server-side latency does not change.

Propagation, step by step:

1. `cartservice.cpu` (USE) saturates.
2. **cartservice server latency** — incoming-request server steps S3 (`server.AddItem`), S8 (`server.GetCart`), S23 (`server.EmptyCart`) slow down because requests queue on the saturated CPU. The `cartservice.client.redis` steps S4, S9, S24 stay healthy — they measure the call to Redis, which is itself healthy.
3. **checkoutservice latency** — client steps S7 (`client.GetCart`), S22 (`client.EmptyCart`) wait on cartservice; their parent S6 (`server.PlaceOrder`) accumulates the wait. The other PlaceOrder children S10/S12/S14/S16/S18/S20 stay healthy (they call healthy services).
4. **frontend latency** — S2 (`client.AddItem`) waits on cartservice directly; S5 (`client.PlaceOrder`) accumulates the checkoutservice wait; S1 (`server.frontend`) is the BT-level symptom seen by the user.

`get-products` does not touch `cartservice`, so its root step (`frontend.server.frontend`) remains healthy. This per-BT differentiation is the core demonstration of BT-scoped RCA.
