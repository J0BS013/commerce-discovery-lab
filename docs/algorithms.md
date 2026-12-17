# Retrieval, ranking, and autocomplete

The tokenizer casefolds Unicode and splits on non-alphanumeric characters. It drops combining marks by default and can preserve accents. Numbers and alphanumeric model IDs remain searchable. Stored term frequencies count repeated document tokens. Candidate retrieval deduplicates query tokens.

Both retrieval paths use the title, description, and product attributes sorted by key. They match the union of the documents for each query token. Category selections are an exact match with OR semantics within the selected categories. Category, stock, and inclusive price bounds are combined with AND. An empty query returns `empty_query`. A well-formed query with no eligible candidates returns `no_matches`.

- **Catalog.** A hash map uses O(n) space for n products. Lookup is O(1) on average, with O(n) worst-case lookup under hash collisions. Adding a duplicate ID raises an error. An unknown ID returns no product.
- **Naive retrieval.** The scan tokenizes every product for each request. Its expected matching time is O(L + T) for L document characters and T document tokens, plus query processing.
- **Inverted index.** Building the index takes expected O(n + L + T) time. The retained index uses O(V + P) entries for V distinct tokens and P distinct token/product postings. Each posting holds a product ID and one frequency. A query with q tokens and A accessed postings uses expected O(q + A) time to union postings, after tokenization.
- **Filtering and ordering.** Filtering takes expected O(m) time for m candidates. The final ID ordering takes O(r log r) for r eligible results. The engine holds a fixed catalog in memory. It builds and retains the index when first needed for indexed retrieval or when reporting the index term count. Naive retrieval can run without constructing the index.

## BM25 and Top-K

The lexical strategy uses corpus-wide document frequency and average document length, with configurable `k1` and `b` defaulting to 1.2 and 0.75. Hard filters determine scoring eligibility without changing those corpus statistics. Query tokens are deduplicated and accumulated in lexical order for reproducible floating-point results. Empty queries and zero-match queries return empty hits with a reason. A zero internal limit returns no hits and preserves the eligible candidate count.

The scorer uses expected O(A) time to accumulate scores once query tokens and eligible IDs have been prepared, with A accessed postings and O(r) accumulator space for r eligible products. Top-K uses the standard library's `heapq` with the worst retained item at the root. This makes each replacement a single heap operation. For m scored inputs and h = min(m, k), selection takes O(m log(h + 1)) time, ordering the retained entries takes O(h log(h + 1)) time, and the heap uses O(h) space. Higher scores come first and ties sort by ascending ID. Tests compare the output with a full sort across seeded inputs and equal scores.

## Autocomplete

The trie combines one count per product containing a catalog term with one count per occurrence of a normalized full query from before the validation cutoff. The same normalized term occupies one terminal, with its counts added together. Prefix lookup uses the same normalization as retrieval. A blank or missing prefix has no suggestions. The default limit is 10 and the maximum is 20. Suggestions order by descending frequency and then ascending term.

Trie insertion and prefix lookup take expected O(P) time for P input characters. Visiting the matching subtree takes O(V) node visits, followed by bounded heap selection over the terminals visited. The trie retains one node per distinct character prefix and a term and weight per terminal. Traversal uses a stack proportional to subtree depth and visits the whole matching subtree to find the highest weights.

## Ranked result cache

The in-process cache uses a hash map and doubly linked list. Reads and writes move an entry to the most-recent end and evict from the least-recent end when full. Lookup and updates take expected O(1) time, with hash-map worst-case O(c) for capacity c. The service retains at most c result sets, each capped by the search limit. A capacity of zero disables storage.

The cache key includes the snapshot's index version, normalized query, filters, limit, and strategy. The service serializes lookup, insertion, and index replacement with a lock. Scoring runs outside the lock on the index captured at the start of the request. In-flight requests can finish against that version, and their results enter the cache only if the captured index is still active. Replacing the index clears the cache.

## Purchase popularity and hybrid ranking

The popularity baseline ranks eligible lexical candidates using the number of distinct pre-validation purchase baskets containing each product. Counts are transformed with `log1p` and divided by the maximum transformed count frozen at snapshot load. Missing counts contribute zero. These counts use complete training baskets, while the recommendation graph below caps each basket for pair generation.

The hybrid score combines 80% per-query min-max normalized BM25 and 20% normalized purchase popularity. A component that is constant across eligible products contributes zero and is identified in the response. Empty candidates return an empty result. These weights are fixed for the demo. Evaluation and tuning belong to later milestones.

## Recommendation graph and category baseline

The repository groups synthetic purchase lines by order ID. Every line of a training order must fall in the half-open interval from the observation start to the validation cutoff. An order spanning a cutoff contributes neither edges nor popularity. Each product contributes at most once per order.

The graph keeps the first 50 distinct known product IDs in purchase-row order for each basket. Each unordered pair increments both adjacency directions once. This produces a positive integer score per edge, with no self-loops. The same capped baskets supply each product's purchase count, including products bought alone. Category lists sort once by descending purchase count and then ascending ID. In-stock products with no training purchases have a count of zero.

At request time the graph excludes out-of-stock neighbors before Top-K selection. It fills remaining slots from category popularity, excluding the anchor and every product already selected. The graph may suggest another category if the products share a training order. Category fallback is labeled separately and stays in the anchor's category.

For a basket with u retained distinct items, pair generation takes expected O(u²) time. A graph with p observed products and e distinct undirected edges retains O(p + e) entries plus up to n catalog records for n products. Category list preparation takes at most O(n log n) time. For an item with d graph neighbors, eligibility scanning takes O(d) expected time and bounded heap selection takes O(d log(k + 1)) for limit k. The snapshot reader groups purchase rows in memory across Parquet batches to detect orders crossing the cutoff. The basket cap bounds graph pair generation, while input grouping uses space proportional to the distinct training order lines and tracked order IDs.
