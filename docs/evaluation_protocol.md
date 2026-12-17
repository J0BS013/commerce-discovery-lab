# Offline evaluation and benchmark protocol

## Temporal evaluation

The CLI verifies the snapshot and records its dataset version, seed, index version, run timestamp, and configuration hash. Training uses complete synthetic purchase baskets and query history strictly before the validation cutoff. Both validation and test use those same frozen features. BM25 uses `k1=1.2` and `b=0.75`. Hybrid combines normalized lexical and purchase components at 0.8 and 0.2. The test set did not select these weights.

Search evaluation takes one normalized query template per holdout, with an in-stock candidate pool. The fixed intent map assigns grades to catalog product types independently of retrieval, ranking, scores, and exposure logs. Positive judgments are stored at one row per case and product in `qrels.parquet`. Unjudged items count as zero gain. Templates outside the intent map are reported separately. Known templates without positives remain in the case report even when they have no judgment rows.

Precision divides the number of retrieved positives by K, including missing slots. Recall divides by all judged positives. NDCG uses gain `2^grade - 1` and logarithmic discount. Recall and NDCG omit cases without positives from their macro means and report the contributing-case coverage. MRR counts the first positive within K and uses zero for a miss. Every strategy uses the same case set and cutoffs.

Recommendation cases use the first product clicked in a complete held-out session as the anchor. Positives are distinct eligible purchases that happen after the click. Candidates are in-stock products excluding the anchor and prior purchases recorded for the same synthetic user. Anonymous sessions have no prior user history. Earlier holdout purchases affect candidate exclusion only. They never update graph or popularity weights. Sessions without an eligible future purchase do not contribute to recommendation quality. The report records HitRate@K, Recall@K, the share of distinct categories among returned items, and the share of the in-stock catalog returned across cases. Search and recommendation metrics stay in separate groups.

The intent map treats items of the same synthetic type similarly and covers a small recurring vocabulary. The generator selects both exposure and later purchases using controlled rules, so observed results can reflect exposure bias and item popularity skew. The graph can provide few useful neighbors when training baskets are sparse. These metrics measure this synthetic protocol, with no evidence about user experience or commercial impact.

## Computational benchmark

The seed controls the probe order and the tie-heavy Top-K fixture. Each paired implementation receives the same queries, filters, prefixes, scored rows, or cache requests. Before timing, the runner checks candidate sets and order, Top-K items, autocomplete suggestions, and ranked results for equality. An equivalence failure blocks the run artifact.

The runner measures the first timed pass without a series warmup and a second phase after warming all case classes, using `perf_counter_ns`. The cold LRU is reset before every measured request. This defines an application-cache experiment on a running Python process. It does not measure machine cold starts or disk-cache behavior. Search and trie build timings are measured separately.

Each timing series records the sample counts and p50, p95, and p99 for the operation and its case classes. p50 is the sample median, and p95 and p99 use nearest ranks. An untimed `tracemalloc` pass over the same case classes estimates peak Python allocations during requests, with the prepared indexes and native allocations outside that figure. The report also records CPU, logical CPUs, RAM, OS, Python, dataset/index versions, and the Git HEAD at measurement time when available. No time thresholds are enforced by CI.

The indexed and naive retrieval variants share matching and filter rules. The Top-K comparison exercises a complete scored list for both full sort and heap selection. Autocomplete scanning and trie completion use identical normalized catalog and training-query weights. The ranking comparison uses the same lexical requests with cache storage disabled or enabled. The popular repeated inputs in the warm cache workload should not be generalized to a real query distribution.
