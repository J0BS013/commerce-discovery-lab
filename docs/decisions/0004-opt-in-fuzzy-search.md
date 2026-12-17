# ADR 0004 — Opt-in fuzzy search

**Status** Accepted for local M6 use

**Hypothesis and baseline.** A bounded spelling rewrite can recover some synthetic typo queries that exact lexical BM25 misses.

**Decision.** The CLI's `fuzzy_v1` strategy uses banded Levenshtein distance on unknown alphabetic tokens of 5–32 characters. It makes at most four attempts per query, accepts distance up to two, and scans at most 1,024 high-frequency terms per matching length bucket. It prefers the closest candidate, then higher document frequency, then lexical order. Existing terms and model numbers retain exact matching. Rewritten queries use the same lexical scoring and hard filters, and the response includes the rewrites.

**Measurement.** Seed 42 on `demo` gave 40 held-out typo cases. At K=10, typo NDCG rose from 0.500 to 0.812 and typo cases with no results fell from 20 to zero. Across all 220 cases, the fuzzy variant returned results for 20 cases with no judged relevant product. The closed vocabulary and two controlled typo templates limit how far these results generalize.

**Verification.** Exhaustive short-string tests compare the banded distance with a full dynamic-programming matrix. Retrieval tests cover unknown terms, model numbers, original terms, and stock filtering. The ordinary API exposes the established strategies.
