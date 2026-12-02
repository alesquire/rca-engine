# RCA edge semantics in the Service+Operation model — a case study

## Purpose

[Step 1.18](../../plan/step.1.18.service-and-operation-models-in-rca.md) substep 4 asks: when our topology has both Service↔Operation containment edges and Operation↔Operation call edges, how should the RCA algorithm treat them differently?

This document walks through one concrete fault scenario from the case-study notebook ([rca-case-study-service-and-operation.ipynb](../../obsolete/rca-case-study-service-and-operation.ipynb)) and shows three concrete issues caused by uniform edge handling, plus the proposed fix for each.

Survey of how RCAEval handles this question is in a sibling note ([non-uniform-edge-handling.md](../analysis/rcaeval/non-uniform-edge-handling.md)). The headline finding: PC's `BackgroundKnowledge` encodes the user's intuition ("CPU on A doesn't cause latency on B") via regex, but it's off by default in all e2e methods and too coarse to distinguish same-service from cross-service. **TORAI is unrelated to this question** — it clusters Services by anomaly-signature similarity and does not consume the call graph; reuse of TORAI is limited to display ergonomics (the two-stage hierarchical print). The substantive proposals below stand on their own.

## How the non-uniform graph should look

The two edge kinds in our topology are visually distinct: containment edges live **inside** a Service "perimeter"; call edges **cross** perimeters via client/server Operation pairs. The diagram below shows the cartservice CPU fault chain in the form the algorithm should perceive.

<svg viewBox="0 0 1000 460" xmlns="http://www.w3.org/2000/svg" font-family="system-ui, -apple-system, Segoe UI, sans-serif">
  <defs>
    <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto">
      <path d="M 0 1 L 9 5 L 0 9 z" fill="#263238"/>
    </marker>
    <marker id="arrSpurious" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto">
      <path d="M 0 1 L 9 5 L 0 9 z" fill="#C62828"/>
    </marker>
  </defs>

  <rect width="1000" height="460" fill="#fafafa"/>
  <text x="500" y="26" text-anchor="middle" font-size="16" font-weight="600" fill="#263238">
    Service + Operation topology — non-uniform graph
  </text>
  <text x="500" y="44" text-anchor="middle" font-size="12" fill="#666">
    Container = Service perimeter (containment, USE×RED)  ·  Arrow = inter-service call (RED×RED)
  </text>

  <!-- frontend perimeter -->
  <rect x="20" y="70" width="200" height="220" rx="10" fill="#E3F2FD" stroke="#1976D2" stroke-width="2"/>
  <rect x="20" y="70" width="200" height="28" rx="10" fill="#1976D2"/>
  <text x="120" y="89" text-anchor="middle" fill="white" font-weight="700" font-size="13">frontend</text>
  <text x="120" y="113" text-anchor="middle" fill="#0D47A1" font-size="10" font-style="italic">USE: cpu, mem</text>
  <rect x="38" y="128" width="164" height="32" rx="4" fill="#FFF3E0" stroke="#F57C00" stroke-width="1.5"/>
  <text x="120" y="148" text-anchor="middle" font-size="12" fill="#212121">server.frontend</text>
  <rect x="38" y="170" width="164" height="32" rx="4" fill="#FFF3E0" stroke="#F57C00" stroke-width="1.5"/>
  <text x="120" y="190" text-anchor="middle" font-size="12" fill="#212121">client.PlaceOrder</text>
  <rect x="38" y="212" width="164" height="32" rx="4" fill="#FFF3E0" stroke="#F57C00" stroke-width="1.5"/>
  <text x="120" y="232" text-anchor="middle" font-size="12" fill="#212121">client.GetCart</text>

  <!-- checkoutservice perimeter -->
  <rect x="280" y="70" width="200" height="180" rx="10" fill="#E3F2FD" stroke="#1976D2" stroke-width="2"/>
  <rect x="280" y="70" width="200" height="28" rx="10" fill="#1976D2"/>
  <text x="380" y="89" text-anchor="middle" fill="white" font-weight="700" font-size="13">checkoutservice</text>
  <text x="380" y="113" text-anchor="middle" fill="#0D47A1" font-size="10" font-style="italic">USE: cpu, mem</text>
  <rect x="298" y="128" width="164" height="32" rx="4" fill="#FFF3E0" stroke="#F57C00" stroke-width="1.5"/>
  <text x="380" y="148" text-anchor="middle" font-size="12" fill="#212121">server.PlaceOrder</text>
  <rect x="298" y="170" width="164" height="32" rx="4" fill="#FFF3E0" stroke="#F57C00" stroke-width="1.5"/>
  <text x="380" y="190" text-anchor="middle" font-size="12" fill="#212121">client.GetCart</text>

  <!-- cartservice perimeter — RED, fault -->
  <rect x="540" y="70" width="200" height="280" rx="10" fill="#FFEBEE" stroke="#C62828" stroke-width="3"/>
  <rect x="540" y="70" width="200" height="28" rx="10" fill="#C62828"/>
  <text x="640" y="89" text-anchor="middle" fill="white" font-weight="700" font-size="13">cartservice  🔴 CPU saturated</text>
  <text x="640" y="113" text-anchor="middle" fill="#B71C1C" font-size="10" font-style="italic">USE: cpu (anomalous), mem</text>
  <rect x="558" y="128" width="164" height="32" rx="4" fill="#FFCDD2" stroke="#C62828" stroke-width="1.5"/>
  <text x="640" y="148" text-anchor="middle" font-size="12" fill="#212121">server.GetCart</text>
  <rect x="558" y="170" width="164" height="32" rx="4" fill="#FFCDD2" stroke="#C62828" stroke-width="1.5"/>
  <text x="640" y="190" text-anchor="middle" font-size="12" fill="#212121">server.AddItem</text>
  <rect x="558" y="212" width="164" height="32" rx="4" fill="#FFCDD2" stroke="#C62828" stroke-width="1.5"/>
  <text x="640" y="232" text-anchor="middle" font-size="12" fill="#212121">server.EmptyCart</text>
  <rect x="558" y="290" width="164" height="32" rx="4" fill="#FFF3E0" stroke="#F57C00" stroke-width="1.5"/>
  <text x="640" y="310" text-anchor="middle" font-size="12" fill="#212121">client.redis</text>

  <!-- redis -->
  <rect x="800" y="200" width="160" height="100" rx="10" fill="#E3F2FD" stroke="#1976D2" stroke-width="2"/>
  <rect x="800" y="200" width="160" height="28" rx="10" fill="#1976D2"/>
  <text x="880" y="219" text-anchor="middle" fill="white" font-weight="700" font-size="13">redis</text>
  <text x="880" y="245" text-anchor="middle" fill="#0D47A1" font-size="10" font-style="italic">USE: cpu, mem</text>
  <text x="880" y="262" text-anchor="middle" fill="#999" font-size="10" font-style="italic">(no Operation tier)</text>

  <!-- Call edges -->
  <path d="M 202 186 L 298 144" stroke="#263238" stroke-width="1.8" fill="none" marker-end="url(#arr)"/>
  <path d="M 462 186 L 558 144" stroke="#263238" stroke-width="1.8" fill="none" marker-end="url(#arr)"/>
  <path d="M 202 228 Q 380 380 558 156" stroke="#263238" stroke-width="1.8" fill="none" marker-end="url(#arr)"/>
  <path d="M 722 306 Q 770 280 800 250" stroke="#263238" stroke-width="1.8" fill="none" marker-end="url(#arr)"/>

  <!-- Bottom legend / annotations -->
  <g transform="translate(20, 370)">
    <rect width="290" height="76" fill="white" stroke="#bbb" rx="6"/>
    <text x="14" y="22" font-size="12" font-weight="700" fill="#1976D2">Within-perimeter (containment)</text>
    <text x="14" y="40" font-size="11" fill="#444">Ops inside one container share parent's USE.</text>
    <text x="14" y="55" font-size="11" fill="#444">Local coupling: same OS, sub-second.</text>
    <text x="14" y="70" font-size="11" fill="#444">Pair set: <tspan font-weight="700">USE × RED</tspan>.</text>
  </g>
  <g transform="translate(330, 370)">
    <rect width="280" height="76" fill="white" stroke="#bbb" rx="6"/>
    <text x="14" y="22" font-size="12" font-weight="700" fill="#263238">Cross-perimeter (call)</text>
    <text x="14" y="40" font-size="11" fill="#444">caller.client.X → callee.server.X across</text>
    <text x="14" y="55" font-size="11" fill="#444">a network. Coupling via remote latency.</text>
    <text x="14" y="70" font-size="11" fill="#444">Pair set: <tspan font-weight="700">RED × RED</tspan>.</text>
  </g>
  <g transform="translate(630, 370)">
    <rect width="350" height="76" fill="white" stroke="#bbb" rx="6"/>
    <text x="14" y="22" font-size="12" font-weight="700" fill="#C62828">Algorithm consequence</text>
    <text x="14" y="40" font-size="11" fill="#444">— Containment weight × λ_perim (≈ 3) → Service</text>
    <text x="14" y="55" font-size="11" fill="#444">  accumulates the perimeter's PPR mass.</text>
    <text x="14" y="70" font-size="11" fill="#444">— Call edges keep standard weight.  — Rank by perimeter.</text>
  </g>
</svg>

The cartservice perimeter (red) holds the root cause and three of the cascade's four affected Operations. Mass propagates **inside** the perimeter via implicit containment (Ops share Service's USE). Mass propagates **between** perimeters via explicit call arrows. The algorithm should treat these two propagation modes differently — they aren't the same physical phenomenon.

## Issue 1 — Cross-service spurious correlations

When `correlation(A, B)` iterates **all** metric pairs of A × B, including pairs like `cartservice.cpu` vs `checkoutservice.server.PlaceOrder.latency-90`, it lands a high Pearson correlation (`r ≈ 0.97`) because both series spike together during the cascade. **Statistically real, physically wrong**: cartservice's CPU has no direct effect on checkoutservice's processing — both spike because the call chain forwards the latency.

<svg viewBox="0 0 720 200" xmlns="http://www.w3.org/2000/svg" font-family="system-ui, sans-serif">
  <defs>
    <marker id="arrBad" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" orient="auto">
      <path d="M 0 1 L 9 5 L 0 9 z" fill="#C62828"/>
    </marker>
    <marker id="arrOk" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" orient="auto">
      <path d="M 0 1 L 9 5 L 0 9 z" fill="#1B5E20"/>
    </marker>
  </defs>
  <rect width="720" height="200" fill="#fafafa"/>

  <!-- cartservice metric -->
  <rect x="30" y="40" width="170" height="60" rx="6" fill="#FFCDD2" stroke="#C62828" stroke-width="2"/>
  <text x="115" y="62" text-anchor="middle" font-size="12" font-weight="700" fill="#212121">cartservice.cpu</text>
  <text x="115" y="82" text-anchor="middle" font-size="11" fill="#444">(USE — Service tier)</text>

  <!-- cartservice.server.GetCart -->
  <rect x="30" y="125" width="170" height="50" rx="6" fill="#FFE0B2" stroke="#F57C00" stroke-width="2"/>
  <text x="115" y="143" text-anchor="middle" font-size="12" font-weight="700">cartservice.server.GetCart</text>
  <text x="115" y="160" text-anchor="middle" font-size="11" fill="#444">.latency-90 (RED)</text>

  <!-- checkoutservice.server.PlaceOrder.lat -->
  <rect x="450" y="40" width="240" height="60" rx="6" fill="#FFF3E0" stroke="#F57C00" stroke-width="2"/>
  <text x="570" y="62" text-anchor="middle" font-size="12" font-weight="700">checkoutservice.server.PlaceOrder</text>
  <text x="570" y="82" text-anchor="middle" font-size="11" fill="#444">.latency-90 (RED)</text>

  <!-- spurious cross-service edge -->
  <path d="M 200 60 L 450 60" stroke="#C62828" stroke-width="2.2" stroke-dasharray="6,4" fill="none" marker-end="url(#arrBad)"/>
  <text x="325" y="50" text-anchor="middle" font-size="11" font-weight="700" fill="#C62828">SPURIOUS r ≈ 0.97</text>
  <text x="325" y="78" text-anchor="middle" font-size="10" fill="#C62828" font-style="italic">cross-service USE → RED  (forbidden by Fix A)</text>

  <!-- legitimate same-service edge -->
  <path d="M 115 100 L 115 125" stroke="#1B5E20" stroke-width="2.2" fill="none" marker-end="url(#arrOk)"/>
  <text x="240" y="115" text-anchor="middle" font-size="11" fill="#1B5E20">legitimate same-service USE → RED  (kept)</text>

  <!-- legitimate call edge between RED and RED -->
  <path d="M 200 150 L 450 70" stroke="#1B5E20" stroke-width="2.2" fill="none" marker-end="url(#arrOk)"/>
  <text x="450" y="155" text-anchor="end" font-size="11" fill="#1B5E20">legitimate call: RED↔RED across services</text>
</svg>

### Fix A — edge-type-aware metric pair filter

Restrict the `correlation` candidate set per edge kind:

| Edge kind                                    | Allowed metric pairs                                                                      |
|----------------------------------------------|-------------------------------------------------------------------------------------------|
| **Containment** `Op → parent Service`        | **USE × RED** — Service's CPU/mem genuinely drives the Operation's RED                    |
| **Call** `caller.client.X → callee.server.X` | **RED × RED** — call latency depends on remote RED, not on remote USE                     |

This is the precise version of [RCAEval's regex BackgroundKnowledge](../../dependencies/rcaeval/RCAEval/graph_construction/pc.py) (`pc.py:6-9`) — forbid cross-service `cpu/mem → latency` while keeping the legitimate same-service pair.

```python
def correlation(a, b, edge_kind):           # 'containment' | 'call'
    pairs = compatible_pairs(cols_of(a), cols_of(b), edge_kind)
    return max((abs(WIN[x].corr(WIN[y])) for (x, y) in pairs), default=0.0)
```

`compatible_pairs` filters by metric type per edge kind (~8 LOC).

## Issue 2 — PPR mass diluted across Service+Operations

Containment and call edges have **comparable** weights today, so PPR mass leaks out of the cartservice perimeter to upstream Services. The "Service + its Ops = one entity" assumption isn't reflected in the graph weights.

| node                                      | π (current uniform)  |
|-------------------------------------------|---------------------:|
| cartservice                               | 0.059                |
| cartservice.server.GetCart                | 0.022                |
| cartservice.server.AddItem                | 0.015                |
| cartservice.server.EmptyCart              | ≈ 0.012              |
| cartservice.client.redis                  | ≈ 0.005              |
| **cartservice perimeter total**           | **≈ 0.113**          |
| productcatalogservice (downstream effect) | 0.037                |

The cartservice perimeter (0.113) clearly dominates productcatalogservice (0.037) when summed, but the **Service-only column** shows them only 1.6× apart — the gap is hidden because mass is split across the perimeter members.

### Fix B — containment-edge weight boost

$$w(\text{Op} \rightarrow \text{Service}) \;=\; \lambda_{\text{perim}} \cdot \text{anomaly\_score}(\text{Service}) \cdot \text{move\_together}(\text{Op}, \text{Service})$$

$$w(\text{client} \rightarrow \text{server}) \;=\; \text{anomaly\_score}(\text{server}) \cdot \text{move\_together}(\text{client}, \text{server})$$

With `λ_perim = 3.0`, containment becomes a stronger spring than calls — Service accumulates mass aggressively, less leaks across:

<svg viewBox="0 0 760 220" xmlns="http://www.w3.org/2000/svg" font-family="system-ui, sans-serif">
  <rect width="760" height="220" fill="#fafafa"/>
  <text x="180" y="22" text-anchor="middle" font-size="13" font-weight="700" fill="#263238">Before — uniform weights</text>
  <text x="570" y="22" text-anchor="middle" font-size="13" font-weight="700" fill="#263238">After — λ_perim = 3</text>
  
  <!-- Before: bars per node -->
  <g transform="translate(40, 50)">
    <text x="0" y="0" font-size="11" fill="#444">cartservice (Service)</text>
    <rect x="160" y="-10" width="118" height="14" fill="#C62828"/>
    <text x="288" y="0" font-size="11" fill="#444">π=0.059</text>

    <text x="0" y="22" font-size="11" fill="#444">server.GetCart</text>
    <rect x="160" y="12" width="44" height="14" fill="#F57C00"/>
    <text x="216" y="22" font-size="11" fill="#444">0.022</text>

    <text x="0" y="44" font-size="11" fill="#444">server.AddItem</text>
    <rect x="160" y="34" width="30" height="14" fill="#F57C00"/>
    <text x="202" y="44" font-size="11" fill="#444">0.015</text>

    <text x="0" y="66" font-size="11" fill="#444">server.EmptyCart</text>
    <rect x="160" y="56" width="24" height="14" fill="#F57C00"/>
    <text x="196" y="66" font-size="11" fill="#444">~0.012</text>

    <text x="0" y="88" font-size="11" fill="#444">client.redis</text>
    <rect x="160" y="78" width="10" height="14" fill="#F57C00"/>
    <text x="184" y="88" font-size="11" fill="#444">~0.005</text>

    <line x1="160" y1="100" x2="280" y2="100" stroke="#888" stroke-width="0.7"/>
    <text x="0" y="120" font-size="11" font-weight="700" fill="#444">perimeter total</text>
    <rect x="160" y="110" width="226" height="14" fill="#888"/>
    <text x="396" y="120" font-size="11" font-weight="700" fill="#444">≈ 0.113</text>
  </g>

  <!-- divider -->
  <line x1="380" y1="40" x2="380" y2="200" stroke="#bbb" stroke-dasharray="4,4"/>

  <!-- After: bars (mass redistributed) -->
  <g transform="translate(420, 50)">
    <text x="0" y="0" font-size="11" fill="#444">cartservice (Service)</text>
    <rect x="160" y="-10" width="220" height="14" fill="#C62828"/>
    <text x="385" y="0" font-size="11" fill="#444">π≈0.110</text>

    <text x="0" y="22" font-size="11" fill="#444">server.GetCart</text>
    <rect x="160" y="12" width="30" height="14" fill="#F57C00"/>
    <text x="195" y="22" font-size="11" fill="#444">~0.015</text>

    <text x="0" y="44" font-size="11" fill="#444">server.AddItem</text>
    <rect x="160" y="34" width="20" height="14" fill="#F57C00"/>
    <text x="190" y="44" font-size="11" fill="#444">~0.010</text>

    <text x="0" y="66" font-size="11" fill="#444">server.EmptyCart</text>
    <rect x="160" y="56" width="16" height="14" fill="#F57C00"/>
    <text x="186" y="66" font-size="11" fill="#444">~0.008</text>

    <text x="0" y="88" font-size="11" fill="#444">client.redis</text>
    <rect x="160" y="78" width="6" height="14" fill="#F57C00"/>
    <text x="180" y="88" font-size="11" fill="#444">~0.003</text>

    <line x1="160" y1="100" x2="380" y2="100" stroke="#888" stroke-width="0.7"/>
    <text x="0" y="120" font-size="11" font-weight="700" fill="#444">perimeter total</text>
    <rect x="160" y="110" width="226" height="14" fill="#888"/>
    <text x="392" y="120" font-size="11" font-weight="700" fill="#444">≈ 0.146</text>
  </g>

  <text x="180" y="180" text-anchor="middle" font-size="11" fill="#666" font-style="italic">
    Service holds ~52% of perimeter
  </text>
  <text x="570" y="180" text-anchor="middle" font-size="11" fill="#666" font-style="italic">
    Service holds ~75% of perimeter
  </text>
  <text x="380" y="208" text-anchor="middle" font-size="11" fill="#666">
    cross-service leakage drops correspondingly
  </text>
</svg>

After: containment carries 3× more weight per edge, so the Service node absorbs proportionally more of the random-walker visits. Cross-perimeter leakage to productcatalogservice / checkoutservice drops.

## Issue 3 — Verdict duplication

Today's top-5 lists `cartservice` plus three of its server Operations as four separate suspect rows:

```
   1  cartservice                              Service    cpu          0.059
   2  productcatalogservice                    Service    -            0.037
   3  productcatalogservice.server.GetProduct  Operation  latency-50   0.028
   4  cartservice.server.GetCart               Operation  latency-90   0.022
   5  cartservice.server.AddItem               Operation  latency-90   0.015
```

Four of five rows describe **two** incidents (cartservice perimeter, productcatalogservice perimeter). An operator reads it as "five separate suspects" when there are really two affected perimeters.

### Fix C — perimeter-aggregated ranking

Roll PPR scores up to the parent Service before sorting:

$$\pi_{\text{perim}}(S) \;=\; \pi(S) + \sum_{\text{Op}\,\in\,S}\pi(\text{Op})$$

Display each perimeter with its strongest direct anomaly and the contributing child Operations:

```
Suspect perimeters (top 3):
  1. cartservice                π_perim ≈ 0.146   metric=cpu (direct)
       └ server.GetCart           π=0.015   latency-90
       └ server.AddItem           π=0.010   latency-90
       └ server.EmptyCart         π=0.008   latency-90
       └ client.redis             π=0.003   latency-90

  2. productcatalogservice       π_perim ≈ 0.078   (propagated, no direct)
       └ server.GetProduct        π≈0.025   latency-50
       └ server.ListProducts      π≈0.016   latency-50

  3. checkoutservice             π_perim ≈ 0.030   (propagated)
       └ server.PlaceOrder        π≈0.018   latency-90
```

Reads as "the cartservice perimeter is the suspect, with cpu the root signal and three GetCart/AddItem/EmptyCart Operations showing the latency cascade."

## Combined effect

| Aspect                                | Before                                                                    | After A+B+C                                                                              |
|---------------------------------------|---------------------------------------------------------------------------|------------------------------------------------------------------------------------------|
| Spurious cross-service `cpu↔latency`  | computed and used in edge weights                                         | filtered out at `correlation` time                                                     |
| `cartservice` perimeter mass          | 0.113 spread over Service + 4 Ops; Service alone shows 0.059              | ≈ 0.146 attributed primarily to Service line; Ops contribute via drill-down              |
| Top suspect (Service tier)            | cartservice (0.059), 1.6× over productcatalogservice (0.037)              | cartservice perimeter (0.146), ~1.9× over productcatalogservice perimeter (0.078)        |
| Verdict readability                   | 5 rows, two of them downstream effects, one unrelated                     | 3 perimeters with per-perimeter symptom drill-down                                       |

## Implementation summary

| Fix                                          | Where                                                                          | LOC |
|----------------------------------------------|--------------------------------------------------------------------------------|----:|
| A — edge-type-aware metric pair filter       | `correlation` in §B.1 — add `edge_kind`, `compatible_pairs` helper          |   8 |
| B — containment edge weight boost            | `edge_weight` in §B.1 — add `LAMBDA_PERIM = 3.0`, 1 conditional               |   3 |
| C — perimeter-aggregated ranking             | rewrite §B.4 verdict — rollup by parent Service, indent child Ops             |  20 |

~30 LOC, two cells, no new modules. The DTO model already provides everything: `MetricDefinition.entity_type` distinguishes Service vs Operation; `Topology.containment_edges()` vs `Topology.calls` distinguish edge kinds; rolling up to parent Service is `entity_id.split('.', 1)[0]` for Operations.
