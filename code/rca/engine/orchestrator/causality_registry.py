"""Causality registry — D3 of step.1.26 (causal-algorithm-extensions.md §4.3).

Replaces the previously scattered pair-compatibility table + `λ_perim` boost
+ `rate_trigger_kappa` demotion + per-edge USE-leads-RED guard with one
extensible table keyed by:

    (src_metric_type, dst_metric_type, edge_kind, scope, dst_archetype_class)

Each rule says whether the pair is admitted, what strength γ ∈ [0, 1] to
apply, what causal direction the rule encodes (used by D4), and what runtime
condition (if any) must hold.

Per-pair contribution: ``γ · |r|`` when admitted and condition holds; 0
otherwise. The link's `correlation = max contribution` over admitted pairs.

`rate` (rc_role = trigger) is rejected on both sides — see R1 in D2.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

from dto.kmr import MetricType


EdgeKind = str        # "containment" | "call" | "same_entity"
Scope = str           # "same_service" | "cross_service"
ArchetypeClass = str  # "microservice" | "resource_service" | "any"


@dataclass(frozen=True)
class CausalityRule:
    """One row of the causality registry."""
    eligible: bool
    gamma: float                              # ∈ [0, 1] per design
    direction: str                            # "src_to_dst" | "dst_to_src" | "bidirectional"
    condition_name: Optional[str] = None      # name of a predicate evaluated against the pair's data


# Sentinel reject rule — returned for any key not explicitly admitted.
_REJECT = CausalityRule(eligible=False, gamma=0.0, direction="src_to_dst", condition_name=None)


class CausalityRegistry:
    """Keyed lookup of causal-influence rules. Seeded from
    causal-algorithm-extensions.md §4.3."""

    def __init__(self) -> None:
        self._rules: dict[Tuple[str, str, EdgeKind, Scope, ArchetypeClass], CausalityRule] = {}
        self._fire_count: dict[Tuple[str, str, EdgeKind, ArchetypeClass], int] = {}
        self._load_seed_rules()

    # ---- seed rules ---------------------------------------------------------
    def _load_seed_rules(self) -> None:
        cpu = MetricType.CPU.value
        avail = MetricType.AVAILABILITY.value
        sat = MetricType.SATURATION.value
        error = MetricType.ERROR.value
        l50 = MetricType.LATENCY_50.value
        l90 = MetricType.LATENCY_90.value
        l95 = MetricType.LATENCY_95.value
        latencies = (l50, l90, l95)

        # ---- Containment (USE × RED, same service, microservice or resource) ----
        for dst_arch in ("microservice", "resource_service"):
            for lat in latencies:
                # cpu → latency: saturation channel (USE leads RED).
                self._add(cpu, lat, "containment", "same_service", dst_arch,
                          CausalityRule(True, 0.9, "src_to_dst", "use_leads_red"))
                # availability partial → latency.
                self._add(avail, lat, "containment", "same_service", dst_arch,
                          CausalityRule(True, 0.6, "src_to_dst", "availability_partial"))
                # saturation (synthetic) → latency: same channel as cpu.
                self._add(sat, lat, "containment", "same_service", dst_arch,
                          CausalityRule(True, 0.9, "src_to_dst", "use_leads_red"))
            # availability partial → error.
            self._add(avail, error, "containment", "same_service", dst_arch,
                      CausalityRule(True, 0.2, "src_to_dst", "availability_partial"))
            # Saturation (synthetic resource signal) → error: when the
            # service is overloaded, errors fire as a downstream effect.
            self._add(sat, error, "containment", "same_service", dst_arch,
                      CausalityRule(True, 0.6, "src_to_dst", "use_leads_red"))
            # cpu → error: rejected — cpu does not directly cause error.
            self._add(cpu, error, "containment", "same_service", dst_arch,
                      CausalityRule(False, 0.0, "src_to_dst", None))

        # ---- Call edges, microservice callee (RED × RED, cross_service) ----
        # Symptom propagates callee → caller (dst → src in our orientation).
        self._add(error, error, "call", "cross_service", "microservice",
                  CausalityRule(True, 1.0, "dst_to_src", None))
        for lat in latencies:
            self._add(lat, lat, "call", "cross_service", "microservice",
                      CausalityRule(True, 1.0, "dst_to_src", None))
            # latency_callee → error_caller: timeout from slow callee.
            self._add(lat, error, "call", "cross_service", "microservice",
                      CausalityRule(True, 0.6, "dst_to_src", "callee_timeout"))
            # error_caller → latency_callee: rejected.
            self._add(error, lat, "call", "cross_service", "microservice",
                      CausalityRule(False, 0.0, "src_to_dst", None))

        # ---- Call edges, resource-Service callee (D5: caller RED × callee USE) ----
        # Treated as containment-equivalent. Re-use the containment γ values.
        for lat in latencies:
            self._add(lat, cpu, "call", "cross_service", "resource_service",
                      CausalityRule(True, 0.9, "dst_to_src", "use_leads_red"))
            self._add(lat, avail, "call", "cross_service", "resource_service",
                      CausalityRule(True, 0.6, "dst_to_src", "availability_partial"))
            self._add(lat, sat, "call", "cross_service", "resource_service",
                      CausalityRule(True, 0.9, "dst_to_src", "use_leads_red"))
        self._add(error, cpu, "call", "cross_service", "resource_service",
                  CausalityRule(True, 0.9, "dst_to_src", "use_leads_red"))
        self._add(error, avail, "call", "cross_service", "resource_service",
                  CausalityRule(True, 0.6, "dst_to_src", "availability_partial"))
        self._add(error, sat, "call", "cross_service", "resource_service",
                  CausalityRule(True, 0.6, "dst_to_src", "use_leads_red"))

    def _add(
        self,
        src_mt: str, dst_mt: str,
        edge_kind: EdgeKind, scope: Scope, dst_archetype_class: ArchetypeClass,
        rule: CausalityRule,
    ) -> None:
        self._rules[(src_mt, dst_mt, edge_kind, scope, dst_archetype_class)] = rule

    # ---- query --------------------------------------------------------------
    def lookup(
        self,
        src_mt: str, dst_mt: str,
        edge_kind: EdgeKind, scope: Scope, dst_archetype_class: ArchetypeClass,
    ) -> CausalityRule:
        """Return the matching rule, or the reject sentinel.

        Lookup falls back from a specific `dst_archetype_class` to "any" when
        no archetype-specific rule exists.
        """
        rule = self._rules.get((src_mt, dst_mt, edge_kind, scope, dst_archetype_class))
        if rule is not None:
            self._fire_count[(src_mt, dst_mt, edge_kind, dst_archetype_class)] = (
                self._fire_count.get((src_mt, dst_mt, edge_kind, dst_archetype_class), 0) + 1
            )
            return rule
        rule = self._rules.get((src_mt, dst_mt, edge_kind, scope, "any"))
        if rule is not None:
            return rule
        return _REJECT

    # ---- diagnostics --------------------------------------------------------
    def fire_audit(self) -> dict:
        """Return a snapshot of how many times each rule fired since last reset."""
        return dict(self._fire_count)

    def reset_fire_audit(self) -> None:
        self._fire_count.clear()


# Module-level singleton — orchestrator constructs once per pipeline run.
def default_registry() -> CausalityRegistry:
    return CausalityRegistry()
