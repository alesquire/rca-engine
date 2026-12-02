"""StoryBuilder — stateful Story factory and online anomaly clusterer.

Part A of the RCA pipeline. Anomalies arrive one at a time (online clustering);
the builder *holds* the growing list of Stories and, per event, decides via a
blended similarity (temporal, topological, business-transaction, metric-family)
whether the event joins the most-similar existing Story or seeds a new one.
Each affected Story's incident_subgraph is refreshed on every addition.
Pure logic — no disk I/O.
"""
from __future__ import annotations

import math
from typing import List, Optional

import networkx as nx

from dto.kmr import MetricFamily, family_of, family_sim
from dto.anomaly import AnomalyEvent
from dto.story import AddAnomalyTrace, Story
from dto.topology import Topology

from .rca_constants import RCAConstants


class StoryBuilder:
    """Stateful Story factory: routes AnomalyEvents into Stories (notebook Part A)."""

    def __init__(self, topology: Topology, constants: RCAConstants):
        self.topology = topology
        self.constants = constants
        # Service+Operation graph: drives topological similarity and the
        # service-scoped incident subgraph fallback.
        self.topo = topology.to_digraph()
        self.topo_und = self.topo.to_undirected()
        # The Stories accumulated so far — this builder owns them.
        self.stories: List[Story] = []

    def reset(self) -> None:
        """Drop all accumulated Stories so the builder can cluster a fresh stream."""
        self.stories = []

    # ----- anomaly similarity (notebook cell 14) -----------------------------
    def topo_distance_sim(self, e1: str, e2: str) -> float:
        md = self.constants.topo_max_depth
        if e1 == e2:
            return 1.0
        if e1 not in self.topo_und or e2 not in self.topo_und:
            return 0.0
        try:
            d = nx.shortest_path_length(self.topo_und, e1, e2)
        except nx.NetworkXNoPath:
            return 0.0
        return 0.0 if d > md else 1.0 / (1.0 + d)

    @staticmethod
    def metric_family_sim(fa, fb) -> float:
        fa_e = fa if isinstance(fa, MetricFamily) else MetricFamily(fa)
        fb_e = fb if isinstance(fb, MetricFamily) else MetricFamily(fb)
        return family_sim(fa_e, fb_e)

    def sim_time(self, a, b) -> float:
        return math.exp(-abs(a.timestamp - b.timestamp) / self.constants.tau)

    def sim_topo(self, a, b) -> float:
        return self.topo_distance_sim(a.entity_id, b.entity_id)

    @staticmethod
    def sim_bt(a, b) -> float:
        ba, bb = a.bt_id, b.bt_id
        if ba and bb:
            return 1.0 if ba == bb else 0.0
        return 0.5

    def sim_metric(self, a, b) -> float:
        return self.metric_family_sim(family_of(a.metric_type), family_of(b.metric_type))

    def sim(self, a, b) -> float:
        k = self.constants
        return (k.w_time * self.sim_time(a, b) + k.w_topo * self.sim_topo(a, b)
                + k.w_bt * self.sim_bt(a, b) + k.w_metric * self.sim_metric(a, b))

    # ----- online clustering (notebook cells 17-18) --------------------------
    def _incident_subgraph_for(self, story: Story) -> nx.DiGraph:
        """Build incident subgraph for a Story.

        For BT-scoped Stories (bt_id is set), returns the BT subgraph plus any
        service entities from anomalies (e.g. USE metrics with bt_id=null that
        joined this Story). For non-BT Stories, returns the service/operation
        subgraph around anomalous entities.
        """
        if story.bt_id is not None:
            # Start with BT subgraph
            sg = self.topology.bt_subgraph(story.bt_id).copy()
            # Add service entities from anomalies that may not be in the BT subgraph
            # (e.g. USE metrics with bt_id=null that joined this Story)
            for a in story.anomalies:
                if a.entity_id not in sg and self.topology.service(a.entity_id) is not None:
                    sg.add_node(a.entity_id, kind="service")
            return sg
        
        # Non-BT Story: service/operation subgraph around anomalous entities
        anom_ents = {a.entity_id for a in story.anomalies if a.entity_id in self.topo}
        nodes = set(anom_ents)
        for n in anom_ents:
            nodes.update(self.topo.successors(n))
            nodes.update(self.topo.predecessors(n))
        return self.topo.subgraph(nodes).copy()

    def add_anomaly(self, event: AnomalyEvent) -> None:
        """Route one AnomalyEvent into all compatible Stories, or seed a new one.

        An event with bt_id=null (typically a USE/service metric) can join multiple
        Stories. Events with a specific bt_id can only join Stories with the same
        bt_id (or Stories without bt_id yet). If no compatible Story exists, a new
        Story is seeded.

        Call once per event, in arrival order; the builder accumulates the result
        in `self.stories`. Every decision is recorded into each target Story's
        `troubleshooting.add_anomaly` log.
        """
        compatible_stories: List[Story] = []
        best_anom_per_story: dict = {}  # story_idx -> best matching anomaly
        
        for idx, st in enumerate(self.stories):
            # BT compatibility check: event with bt_id can only join Story
            # with same bt_id (or Story with no bt_id yet)
            if event.bt_id is not None and st.bt_id is not None and event.bt_id != st.bt_id:
                continue  # incompatible bt_id, skip this Story
            
            # Find best matching anomaly in this Story
            best_anom: Optional[AnomalyEvent] = None
            best_sim: float = 0.0
            for a in st.anomalies:
                s = self.sim(event, a)
                if s > best_sim:
                    best_anom, best_sim = a, s
            
            if best_sim >= self.constants.theta:
                compatible_stories.append(st)
                best_anom_per_story[id(st)] = best_anom

        # If no compatible Story found, seed a new one
        if not compatible_stories:
            story = Story.seed(event, len(self.stories) + 1)
            self.stories.append(story)
            trace = AddAnomalyTrace(
                event_id=event.id, closest_event_id=None, bt_id=story.bt_id,
                sim_total=0.0, sim_time=0.0, sim_topo=0.0, sim_bt=0.0, sim_metric=0.0,
                decision="seed",
            )
            story.troubleshooting.add_anomaly.append(trace)
            story.incident_subgraph = self._incident_subgraph_for(story)
            return

        # Add event to all compatible Stories
        for st in compatible_stories:
            best_anom = best_anom_per_story[id(st)]
            st.add_anomaly(event)
            trace = AddAnomalyTrace(
                event_id=event.id,
                closest_event_id=best_anom.id,
                bt_id=st.bt_id,
                sim_total=self.sim(event, best_anom),
                sim_time=self.sim_time(event, best_anom),
                sim_topo=self.sim_topo(event, best_anom),
                sim_bt=self.sim_bt(event, best_anom),
                sim_metric=self.sim_metric(event, best_anom),
                decision="attach",
            )
            st.troubleshooting.add_anomaly.append(trace)
            st.incident_subgraph = self._incident_subgraph_for(st)

    def select(self) -> Optional[Story]:
        """Pick the held Story with the most anomalies for Graph RCA, or None."""
        return max(self.stories, key=lambda s: len(s.anomalies)) if self.stories else None
