# M1 retrieval algorithms

The tokenizer casefolds Unicode and splits on non-alphanumeric characters. It drops combining marks by default and can preserve accents. Numbers and alphanumeric model IDs remain searchable. Stored term frequencies count repeated document tokens. Candidate retrieval deduplicates query tokens.

Both retrieval paths use the title, description, and product attributes sorted by key. They match the union of the documents for each query token. Category selections are an exact match with OR semantics within the selected categories. Category, stock, and inclusive price bounds are combined with AND. An empty query returns `empty_query`. A well-formed query with no eligible candidates returns `no_matches`.

- **Catalog.** A hash map uses O(n) space for n products. Lookup is O(1) on average, with O(n) worst-case lookup under hash collisions. Adding a duplicate ID raises an error. An unknown ID returns no product.
- **Naive retrieval.** The scan tokenizes every product for each request. Its expected matching time is O(L + T) for L document characters and T document tokens, plus query processing.
- **Inverted index.** Building the index takes expected O(n + L + T) time. The retained index uses O(V + P) entries for V distinct tokens and P distinct token/product postings. Each posting holds a product ID and one frequency. A query with q tokens and A accessed postings uses expected O(q + A) time to union postings, after tokenization.
- **Filtering and ordering.** Filtering takes expected O(m) time for m candidates. The final ID ordering takes O(r log r) for r eligible results. The engine holds a fixed catalog in memory. It builds and retains the index when first needed for indexed retrieval or when reporting the index term count. Naive retrieval can run without constructing the index.
