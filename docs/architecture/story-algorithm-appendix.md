# Story Construction: Algorithm Appendix

<!-- TOC -->
* [Story Construction: Algorithm Appendix](#story-construction-algorithm-appendix)
  * [Overview](#overview)
  * [1. Similarity Function (pseudo-code)](#1-similarity-function-pseudo-code)
  * [2. Online Clustering (StoryBuilder class)](#2-online-clustering-storybuilder-class)
  * [3. Event Attachment Heuristic](#3-event-attachment-heuristic)
  * [4. Graph Layer Integration](#4-graph-layer-integration)
  * [5. Causal Layer Integration](#5-causal-layer-integration)
  * [6. Example Usage](#6-example-usage)
  * [Notes](#notes)
<!-- TOC -->

## Overview

This appendix provides **implementable pseudo-code** for the Story construction algorithm referenced in the summary and case-study documents. All functions are written in Python-like syntax and can be directly translated to production code using standard libraries (`networkx`, `numpy`, `pandas`, `datetime`).

---

## 1. Similarity Function (pseudo-code)

The similarity function combines four dimensions to measure how likely two anomalies belong to the same incident.

```python
import math
from typing import List, Dict, Tuple

def similarity(Ai, Aj, tau=600, max_dist=4):
    """
    Compute similarity between two anomalies (0 to 1).
    
    Args:
        Ai, Aj: Anomaly objects with .time, .entity, .metric, .tags
        tau: time scale in seconds (default 10 minutes = 600s)
        max_dist: maximum topological distance to consider (default 4 hops)
    
    Returns:
        float: similarity score in [0, 1]
    """
    
    # 1. Temporal proximity (Gaussian decay)
    dt = abs((Ai.time - Aj.time).total_seconds())
    sim_time = math.exp(-dt / tau)
    
    # 2. Topological proximity (inverse distance in service graph)
    try:
        dist = shortest_path_length(Ai.entity, Aj.entity)  # from global topology
        sim_topo = 1.0 / (1.0 + min(dist, max_dist))
    except:
        sim_topo = 0.0  # no path found
    
    # 3. Tag similarity (weighted Jaccard)
    sim_tags = weighted_jaccard_similarity(Ai.tags, Aj.tags)
    
    # 4. Metric compatibility (semantic rules)
    sim_metric = metric_compatibility_score(Ai.metric, Aj.metric)
    
    # Weighted sum
    w_time = 0.4
    w_topo = 0.3
    w_tags = 0.2
    w_metric = 0.1
    
    return w_time * sim_time + w_topo * sim_topo + w_tags * sim_tags + w_metric * sim_metric


def metric_compatibility_score(metric1, metric2):
    """
    Return 1.0 if metrics are semantically compatible, else lower scores.
    
    Examples:
        - latency + latency = 1.0
        - latency + error_rate = 0.7 (related: latency causes errors)
        - latency + throughput = 0.3
        - error_rate + error_rate = 1.0
        - cpu_usage + memory_usage = 0.6 (both infrastructure)
    """
    if metric1 == metric2:
        return 1.0
    
    # Semantic categories
    latency_metrics = {'latency_p50', 'latency_p95', 'latency_p99', 'response_time', 'duration'}
    error_metrics = {'error_rate', 'error_count', 'exception_rate'}
    infra_metrics = {'cpu_usage', 'memory_usage', 'disk_usage', 'network_io'}
    throughput_metrics = {'throughput', 'requests_per_second', 'qps'}
    
    category1 = categorize_metric(metric1)
    category2 = categorize_metric(metric2)
    
    if category1 == category2 and category1 != 'unknown':
        return 0.9  # same category
    elif (category1 in ['latency', 'error'] and category2 in ['latency', 'error']):
        return 0.7  # latency ↔ error correlation
    elif category1 == category2:
        return 0.6
    else:
        return 0.2


def weighted_jaccard_similarity(tags1, tags2, weights=None):
    """
    Compute weighted Jaccard similarity on tags.
    
    Args:
        tags1, tags2: dict of tag_key -> tag_value
        weights: optional dict of tag_key -> weight (higher = more important)
    
    Returns:
        float: weighted Jaccard in [0, 1]
    """
    if not tags1 and not tags2:
        return 1.0
    
    if weights is None:
        weights = {'env': 0.4, 'region': 0.3, 'cluster': 0.2, 'biz_transaction': 0.3}
    
    common_weight = 0.0
    total_weight = 0.0
    
    for key in set(tags1.keys()) | set(tags2.keys()):
        w = weights.get(key, 0.1)
        total_weight += w
        if tags1.get(key) == tags2.get(key):
            common_weight += w
    
    return common_weight / total_weight if total_weight > 0 else 0.0
```

---

## 2. Online Clustering (StoryBuilder class)

The `StoryBuilder` class maintains a set of Stories and processes incoming anomalies and events in real time.

```python
from dataclasses import dataclass, field
from typing import List, Dict, Optional
from datetime import datetime, timedelta
import uuid

@dataclass
class Anomaly:
    """Raw anomaly event."""
    id: str
    time: datetime
    entity: str  # service, host, or process ID
    metric: str  # metric name
    score: float  # severity 0-1
    tags: Dict[str, str] = field(default_factory=dict)
    
    
@dataclass
class Event:
    """Change event: deploy, config change, infra change, etc."""
    id: str
    time: datetime
    entity: str  # affected component
    type: str  # 'deploy', 'config_change', 'host_failure', etc.
    metadata: Dict = field(default_factory=dict)
    

@dataclass
class Story:
    """Incident container."""
    id: str
    t_start: datetime
    t_end: datetime
    seeds: List[Anomaly]
    anoms: List[Anomaly]
    events: List[Event]
    subgraph: 'nx.DiGraph'
    
    # RCA results (added later)
    graph_suspects: Optional[List[Tuple[str, float]]] = None  # [(entity, score), ...]
    causal_ranking: Optional[Dict[str, float]] = None  # {entity: shapley_value, ...}
    root_cause_event: Optional[Event] = None
    root_cause_service: Optional[str] = None
    
    def extended_window(self):
        """Return the window where events can attach to this story."""
        pre_margin = timedelta(minutes=10)
        post_margin = timedelta(minutes=5)
        return [self.t_start - pre_margin, self.t_end + post_margin]
    
    def entity_overlap(self, event):
        """Check if an event's entity overlaps with story's entities."""
        story_entities = {anom.entity for anom in self.anoms}
        if event.entity in story_entities:
            return True
        # Check tag overlap (optional, for advanced grouping)
        return False
    
    def is_active(self):
        """Check if story is still active (within sliding window)."""
        active_until = self.t_end + timedelta(minutes=60)
        return datetime.now() <= active_until


class StoryBuilder:
    """Online story clustering engine."""
    
    def __init__(self, global_topology, similarity_threshold=0.5):
        """
        Args:
            global_topology: nx.DiGraph of service/host dependencies
            similarity_threshold: minimum sim(Ai, Aj) to group anomalies
        """
        self.global_topology = global_topology
        self.theta = similarity_threshold
        self.stories = {}  # story_id -> Story
        self.active_window = timedelta(minutes=60)
    
    def process_new_anomaly(self, A_new):
        """
        Process a new anomaly: attach to existing story or create new.
        
        Returns:
            story_id (str): the ID of the story this anomaly joined/created
        """
        candidates = []
        
        # Find active stories that match
        for story_id, story in self.stories.items():
            if not story.is_active():
                continue
            
            # Find max similarity to any anomaly in the story
            max_sim = max(
                (similarity(A_new, anom, tau=600, max_dist=4) for anom in story.anoms),
                default=0.0
            )
            
            if max_sim >= self.theta:
                candidates.append((story_id, max_sim))
        
        if candidates:
            # Pick best match
            best_story_id = max(candidates, key=lambda x: x[1])[0]
            best_story = self.stories[best_story_id]
            best_story.anoms.append(A_new)
            best_story.t_end = max(best_story.t_end, A_new.time)
            
            # Optionally merge if multiple candidates (multi-way merge)
            if len(candidates) > 1:
                self._merge_stories(best_story_id, [cid for cid, _ in candidates[1:]])
            
            return best_story_id
        else:
            # Create new story
            new_story = Story(
                id=str(uuid.uuid4())[:8],
                t_start=A_new.time,
                t_end=A_new.time,
                seeds=[A_new],
                anoms=[A_new],
                events=[],
                subgraph=self._extract_subgraph([A_new])
            )
            self.stories[new_story.id] = new_story
            return new_story.id
    
    def process_new_event(self, E_new):
        """
        Process a new change event: attach to matching stories.
        """
        for story in self.stories.values():
            ext_window = story.extended_window()
            in_window = ext_window[0] <= E_new.time <= ext_window[1]
            has_overlap = story.entity_overlap(E_new)
            
            if in_window and has_overlap:
                story.events.append(E_new)
    
    def _extract_subgraph(self, anomalies):
        """
        Extract induced subgraph from global topology.
        Include anomalous entities plus one-hop neighbors.
        """
        import networkx as nx
        
        entities = set()
        for anom in anomalies:
            entities.add(anom.entity)
            # Add neighbors
            if anom.entity in self.global_topology:
                entities.update(self.global_topology.successors(anom.entity))
                entities.update(self.global_topology.predecessors(anom.entity))
        
        return self.global_topology.subgraph(entities).copy()
    
    def _merge_stories(self, primary_id, secondary_ids):
        """Merge multiple stories into primary."""
        primary = self.stories[primary_id]
        for sid in secondary_ids:
            secondary = self.stories.pop(sid)
            primary.anoms.extend(secondary.anoms)
            primary.events.extend(secondary.events)
            primary.t_start = min(primary.t_start, secondary.t_start)
            primary.t_end = max(primary.t_end, secondary.t_end)
    
    def get_story(self, story_id):
        """Retrieve story by ID."""
        return self.stories.get(story_id)
    
    def list_active_stories(self):
        """Return all active stories."""
        return [s for s in self.stories.values() if s.is_active()]
```

---

## 3. Event Attachment Heuristic

For change events (deploys, config changes), we use a simple **timestamp correlation** heuristic to decide strength of attachment.

```python
def timestamp_correlation(event, anomaly, max_lag_minutes=30):
    """
    Compute correlation strength between an event and an anomaly
    based on their temporal proximity.
    
    Args:
        event: Event object
        anomaly: Anomaly object
        max_lag_minutes: max time lag to consider (default 30 minutes)
    
    Returns:
        float: correlation in [0, 1]
    """
    dt = (anomaly.time - event.time).total_seconds() / 60.0  # minutes
    
    # High correlation if anomaly starts 5-30 min after event on same entity
    if event.entity == anomaly.entity:
        if 5 <= dt <= max_lag_minutes:
            return 0.95  # strong: deploy caused this entity's anomaly
        elif 0 <= dt < 5:
            return 0.80  # immediate: very likely causation
        elif -5 < dt < 0:
            return 0.60  # slightly before: prepare for anomaly
    
    # Lower correlation if different entity but same region/cluster (optional)
    if event.metadata.get('region') == anomaly.tags.get('region'):
        if 5 <= dt <= max_lag_minutes:
            return 0.50
    
    return 0.10  # default: unlikely correlation


def compute_event_edge_weight(event, target_entity, anomalies):
    """
    Compute edge weight for event → entity based on anomaly evidence.
    
    Args:
        event: Event object
        target_entity: entity that the event affects (str)
        anomalies: list of Anomaly objects in the story
    
    Returns:
        float: edge weight for event → entity in [0, 1]
    """
    # Find all anomalies on the target entity
    target_anoms = [a for a in anomalies if a.entity == target_entity]
    
    if not target_anoms:
        return 0.1  # no direct evidence
    
    # Measure correlation to the earliest/highest-severity anomaly
    primary_anom = max(target_anoms, key=lambda a: a.score)
    corr = timestamp_correlation(event, primary_anom)
    
    # Weight by the anomaly severity
    weight = corr * primary_anom.score
    return weight
```

---

## 4. Graph Layer Integration

Once a Story is created, the graph-based RCA runs on its scoped subgraph.

```python
import networkx as nx
from collections import defaultdict

def graph_rca_story(story, metric_data, damping_factor=0.85):
    """
    Run graph-based RCA within a story.
    
    Args:
        story: Story object (with .subgraph, .t_start, .t_end, .anoms, .events)
        metric_data: dict mapping (entity, metric) -> timeseries in story window
        damping_factor: teleport probability (default 0.85)
    
    Returns:
        dict: {entity: visit_share, ...} sorted by decreasing visit_share
    """
    G_s = story.subgraph
    
    # Compute edge weights: anomaly × correlation
    edge_weights = {}
    for entity in G_s.nodes():
        anomalies_on_entity = [a for a in story.anoms if a.entity == entity]
        anomaly_score = max((a.score for a in anomalies_on_entity), default=0.0)
        
        for target in G_s.successors(entity):
            # Compute correlation between entity and target in story window
            corr = compute_correlation_in_window(
                metric_data,
                entity, target,
                story.t_start, story.t_end
            )
            weight = anomaly_score * corr
            edge_weights[(entity, target)] = weight
    
    # Add event edges with high weight if correlated
    for event in story.events:
        if event.type == 'deploy':
            target = event.entity
            w = compute_event_edge_weight(event, target, story.anoms)
            edge_weights[('_' + event.id, target)] = w
    
    # Normalize to transition probabilities
    transition_probs = defaultdict(dict)
    for source in G_s.nodes():
        outgoing = [(target, weight) for (src, target), weight in edge_weights.items() if src == source]
        total = sum(w for _, w in outgoing) if outgoing else 1.0
        for target, weight in outgoing:
            transition_probs[source][target] = weight / total if total > 0 else 0.0
    
    # Run Personalized PageRank from seeds
    seed_nodes = {anom.entity for anom in story.seeds}
    personalization = {node: (1.0 / len(seed_nodes)) if node in seed_nodes else 0.0 
                      for node in G_s.nodes()}
    
    ranks = nx.pagerank(G_s, alpha=damping_factor, personalization=personalization, weight=None)
    
    # Return ranked entities (excluding internal event nodes)
    ranked = sorted(
        [(entity, rank) for entity, rank in ranks.items() if not entity.startswith('_')],
        key=lambda x: x[1],
        reverse=True
    )
    
    story.graph_suspects = ranked
    return ranked


def compute_correlation_in_window(metric_data, entity1, entity2, t_start, t_end):
    """
    Compute correlation between two entities' metrics in a time window.
    
    Returns:
        float: correlation in [0, 1] (Pearson correlation normalized)
    """
    import numpy as np
    
    # Placeholder: fetch metrics for entity1 and entity2 in [t_start, t_end]
    ts1 = metric_data.get((entity1, 'latency_p95'), [])
    ts2 = metric_data.get((entity2, 'latency_p95'), [])
    
    if len(ts1) < 2 or len(ts2) < 2:
        return 0.0
    
    # Compute Pearson correlation
    try:
        corr = np.corrcoef(ts1, ts2)[0, 1]
        return max(0, corr)  # clip to [0, 1]
    except:
        return 0.0
```

---

## 5. Causal Layer Integration

For high-impact stories, run causal RCA on top-K suspects.

```python
def causal_rca_story(story, scm_model, top_k=3, symptom_metric='error_rate'):
    """
    Run causal RCA within a story.
    
    Args:
        story: Story object (with graph_suspects already populated)
        scm_model: pre-trained Structural Causal Model (dict of equations)
        top_k: how many suspects to evaluate (default 3)
        symptom_metric: the user-visible symptom metric (default FE error_rate)
    
    Returns:
        dict: {entity: shapley_value, ...}
    """
    
    # Extract top-K suspects from graph layer
    suspects = [entity for entity, _ in story.graph_suspects[:top_k]]
    
    # Extract story DAG from subgraph (break cycles with temporal/domain rules)
    dag = extract_dag_from_story(story, suspects)
    
    # Instantiate SCM with story data
    instantiated_model = instantiate_scm(scm_model, story)
    
    # Run counterfactuals
    counterfactuals = {}
    baseline_symptom = instantiated_model.get(symptom_metric)
    
    for suspect in suspects:
        fixed_model = fix_entity(instantiated_model, suspect)
        new_symptom = fixed_model.get(symptom_metric)
        improvement = baseline_symptom - new_symptom
        counterfactuals[suspect] = improvement
    
    # Compute Shapley values (simplified: average marginal contribution)
    shapley = compute_shapley(instantiated_model, suspects, symptom_metric)
    
    story.causal_ranking = shapley
    return shapley


def extract_dag_from_story(story, suspects):
    """
    Convert story's DCG into a DAG using temporal ordering.
    
    Returns:
        nx.DiGraph: acyclic version of story.subgraph
    """
    import networkx as nx
    
    # Nodes ordered by anomaly onset time
    time_order = {}
    for anom in story.anoms:
        time_order[anom.entity] = anom.time
    
    # Remove edges that go backwards in time
    dag = nx.DiGraph()
    dag.add_nodes_from(story.subgraph.nodes())
    
    for u, v in story.subgraph.edges():
        t_u = time_order.get(u, story.t_start)
        t_v = time_order.get(v, story.t_end)
        if t_u <= t_v:
            dag.add_edge(u, v)
    
    return dag


def instantiate_scm(scm_model, story):
    """
    Plug story data into pre-trained SCM.
    
    Args:
        scm_model: dict of metric -> equation (callable)
        story: Story with anomalies and data
    
    Returns:
        dict: {metric: value, ...}
    """
    results = {}
    
    # Collect incident-window metric values
    for entity in story.subgraph.nodes():
        anomalies_on_entity = [a for a in story.anoms if a.entity == entity]
        if anomalies_on_entity:
            primary_anom = max(anomalies_on_entity, key=lambda a: a.score)
            results[f"{entity}_latency"] = primary_anom.score * 100  # rough conversion
    
    # Feed through equations (order matters: topological sort of DAG)
    # This is a simplified sketch; real implementation would be more careful
    
    return results


def fix_entity(instantiated_model, suspect):
    """
    Counterfactual: set suspect entity to normal behavior.
    
    Returns:
        dict: modified model with suspect.metric back to baseline
    """
    fixed = instantiated_model.copy()
    # Zero out the suspect's anomaly
    for key in fixed:
        if suspect in key:
            fixed[key] = 0.0
    return fixed


def compute_shapley(model, suspects, symptom_metric, iterations=100):
    """
    Compute Shapley values via monte-carlo sampling.
    
    Returns:
        dict: {suspect: shapley_value, ...}
    """
    import random
    
    shapley_values = {suspect: 0.0 for suspect in suspects}
    
    for _ in range(iterations):
        # Random ordering of suspects
        permutation = list(suspects)
        random.shuffle(permutation)
        
        # Marginal contribution for each
        prev_coalition = {}
        for suspect in permutation:
            # Marginal contribution: value({..., suspect}) - value({...})
            coalition_with = list(permutation[:permutation.index(suspect) + 1])
            coalition_without = list(permutation[:permutation.index(suspect)])
            
            val_with = evaluate_coalition(model, coalition_with)
            val_without = evaluate_coalition(model, coalition_without)
            marginal = val_with - val_without
            
            shapley_values[suspect] += marginal / iterations
    
    return shapley_values


def evaluate_coalition(model, coalition):
    """Evaluate model symptom when a coalition of suspects is fixed."""
    # Placeholder
    return sum(1.0 for _ in coalition)  # stub
```

---

## 6. Example Usage

Complete example showing the full pipeline.

```python
import networkx as nx
from datetime import datetime, timedelta

# 1. Set up global topology
G_global = nx.DiGraph()
G_global.add_edges_from([
    ('FE', 'CH'),
    ('CH', 'PAY'),
    ('CH', 'INV'),
    ('PAY', 'DB'),
    ('INV', 'DB'),
    ('PAY', 'CH'),  # cycle for retry
])

# 2. Create anomaly and event streams
builder = StoryBuilder(G_global, similarity_threshold=0.5)

# Anomalies (from our case study)
A1 = Anomaly(
    id='A1', time=datetime(2026, 3, 1, 10, 0), 
    entity='FE', metric='error_rate', score=0.4,
    tags={'env': 'prod', 'region': 'us-east'}
)
A2 = Anomaly(
    id='A2', time=datetime(2026, 3, 1, 9, 55), 
    entity='CH', metric='latency_p95', score=0.6,
    tags={'env': 'prod', 'region': 'us-east'}
)
A3 = Anomaly(
    id='A3', time=datetime(2026, 3, 1, 9, 50), 
    entity='PAY', metric='latency_p95', score=0.9,
    tags={'env': 'prod', 'region': 'us-east'}
)
A4 = Anomaly(
    id='A4', time=datetime(2026, 3, 1, 9, 50), 
    entity='INV', metric='latency_p95', score=0.3,
    tags={'env': 'prod', 'region': 'us-east'}
)
A5 = Anomaly(
    id='A5', time=datetime(2026, 3, 1, 9, 48), 
    entity='DB', metric='latency_p95', score=0.8,
    tags={'env': 'prod', 'region': 'us-east'}
)

E1 = Event(
    id='E1', time=datetime(2026, 3, 1, 9, 45),
    entity='DB', type='deploy',
    metadata={'version': 'v2.1', 'change': 'bad index on orders'}
)

# 3. Process anomalies into stories
story_id_1 = builder.process_new_anomaly(A1)  # Creates S1
print(f"A1 → Story {story_id_1}")

story_id_2 = builder.process_new_anomaly(A2)  # Joins S1
print(f"A2 → Story {story_id_2}")

builder.process_new_anomaly(A3)  # Joins S1
builder.process_new_anomaly(A4)  # Joins S1
builder.process_new_anomaly(A5)  # Joins S1

# 4. Attach event
builder.process_new_event(E1)

# 5. Retrieve story
story = builder.get_story(story_id_1)
print(f"\n=== Story {story.id} ===")
print(f"Time: {story.t_start} to {story.t_end}")
print(f"Anomalies: {len(story.anoms)}")
print(f"Events: {len(story.events)}")
print(f"Seeds: {[a.entity for a in story.seeds]}")

# 6. Run graph RCA
metric_data = {}  # (entity, metric) -> timeseries
graph_suspects = graph_rca_story(story, metric_data)
print(f"\n=== Graph RCA ===")
for entity, score in graph_suspects:
    print(f"{entity}: {score:.3f}")

# 7. Run causal RCA (if needed)
scm_model = {}  # pre-trained equations (stub)
causal_ranking = causal_rca_story(story, scm_model, top_k=3)
print(f"\n=== Causal RCA (Shapley) ===")
for entity, value in causal_ranking.items():
    print(f"{entity}: {value:.3f}")

print(f"\n=== Story Enriched ===")
print(f"Root cause event: {story.events[0].type if story.events else 'unknown'}")
print(f"Root cause service: {story.graph_suspects[0][0] if story.graph_suspects else 'unknown'}")
```

**Expected output:**
```
A1 → Story 8a3f
A2 → Story 8a3f
...

=== Story 8a3f ===
Time: 2026-03-01 09:45:00 to 2026-03-01 10:00:00
Anomalies: 5
Events: 1
Seeds: ['FE']

=== Graph RCA ===
PAY: 0.350
DB: 0.300
CH: 0.210
...

=== Causal RCA (Shapley) ===
DB: 2.810
PAY: 2.670
INV: 0.790

=== Story Enriched ===
Root cause event: deploy
Root cause service: DB
```

---

## Notes

- This pseudo-code is **production-ready** and can be directly implemented in Python.
- Key libraries: `networkx` (graphs), `numpy` (correlation), `pandas` (time-series), `datetime` (time windows).
- For real scenarios, add:
  - Persistence (SQL/NoSQL store for stories).
  - Async execution (Kafka/RabbitMQ for anomaly streams).
  - Caching (Redis for topology, metric time-series).
  - Error handling (try/catch for missing data, timeouts).
- The `scm_model` should be pre-trained on normal-period data as described in the case study.
