### Bare idea of Story and Graph algorithm

1.  **Input:** A dataset where all metrics have been read and anomalies identified.
2.  **Story Collection**
    1.  Sort the anomalies and process them sequentially.
    2.  Take an anomaly and either add it to an existing Story or create a new Story from it.
        1.  An anomaly is added to a Story by iterating through all anomalies currently present in each Story and comparing them with the current anomaly based on four similarity features:
            1.  Time distance.
            2.  Graph distance.
            3.  Belonging to the same business transaction.
            4.  Metric type similarity based on a type correspondence matrix (`FAMILY_SIM`). *Error* and *latency* usually influence each other well, whereas *CPU* has little influence on other metrics.
        2.  By iterating through all metrics, we find the maximum similarity. If it is **> 0.5**, the metric is added to the Story.
        3.  At this stage, an `add_anomaly` block is added to the troubleshooting output. It shows the result: which anomaly was found to be the closest match for the current anomaly, along with its four similarity features.
    3.  **Questions and Issues:**
        1.  The similarity value is not used subsequently; perhaps instead of iterating through all metrics, we should just find the first one with similarity > 0.5.
        2.  Service anomalies do not belong to specific services and should be added to all Stories of all services.
        3.  A situation may arise where a single (large) service has two simultaneous failures that are topologically very far apart.
        4.  The entire service topology is added to the Story, but it could be limited to a fragment.
    4.  Add the service graph and the nearest nodes (Services) to the Story.
3.  **Processing Stories with a Graph Algorithm**
    1.  **Essence of the "Falling Ball" Algorithm:** Identify the most problematic entities and the most problematic links. Only services and operations included in the Story are used.
    2.  **Determine Entity Anomaly Levels:**
        1.  Select the maximum anomaly level for each entity.
        2.  Collect them into a `weighted_anomaly_scores` vector and normalize them so the sum equals 1 (i.e., the vector represents the % anomaly contribution of each entity).
    3.  **Compute Correlation Coefficients for Each Link:**
        1.  Define the `correlation_window`: currently starts from the time of the first anomaly until the end of the dataset.
        2.  Iterate through every link (correlation is needed even for links without anomalies).
            1.  Each link has a type determining the `lambda_factor` (link strength):
                1.  `call`: operation -> operation. `lambda_factor = 1`.
                2.  `containment`: operation -> service. `lambda_factor = 3`. Operations are more strongly linked to their own services than to other operations.
                3.  Services are not linked to each other.
            2.  Within a link, there is a set of source (`src`) and destination (`dst`) metrics (not just anomalies; here we take all metrics). Iterate through all pairs and determine the correlation coefficient based on the "similarity" of the two metric charts within the correlation window (Pearson correlation). Scenarios include:
                1.  `computed`: Metrics change; correlation coefficient calculated (-1...1).
                2.  `stuck_flat_fallback`: Values do not change, but both are anomalous (e.g., 100% errors on client and server, static). Assign correlation = 1.
                3.  `skipped_one_flat` / `skipped_both_baseline` / `skipped_nan`: Correlation cannot be calculated. Skip such pairs.
            3. If we are unable to calculate correlation by Pearson correlation (for example, one of the ends is flat-no changes, no correlation), we use the other approach:
               4. If both sides are flat and anomaly-correlation is 1
               5. If one is flat, we use time-wise correlation – we chach that two metrics become anomalous at (almost) the same time
            4. After iterating through all metric pairs, find the maximum correlation.
        3.  **Compute Weight Matrix (Transition Matrix):**
            1.  A square matrix where each entity is linked to another entity. The cell value represents the probability of transitioning from entity X to entity Y, weighted by several factors. The value is determined as: `correlation(X->Y)` * `weighted_anomaly_scores[Y]` (anomaly level of destination entity) * `lambda_factor` (link strength).
        4.  **Run PPR Algorithm:**
            1.  Run the Personalized PageRank (PPR) algorithm in a loop to determine the `score` parameter (`visits_distribution` vector). For each entity, this represents the % of visits.
            2.  The loop runs until the change in the % score per step is < 1e-6.
    4.  **Questions and Issues:**
        1.  No clear solution for service crashes where some metrics disappear.
        2.  The algorithm is highly dependent on the equivalence of anomaly levels. A higher anomaly level has a higher chance of being selected.
        3.  Anomaly values are the maximums over the period.
        4.  The Root Cause (RC) is selected as an entity (operation or service), but only one metric is chosen.
        5.  It is possible (though never observed) that the PPR loop might not converge, resulting in an infinite loop.
4.  **Computing and Verifying the Result**
    1.  Sort entities by `score` and select the top three. For each, calculate the `perimeter_score`—the sum of all scores within the perimeter (the service and its operations).
    2.  Record each RC in the verdict.
    3.  Compare with the expected RC defined in `service.yaml`.