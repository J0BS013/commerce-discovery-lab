# ADR 0005 — Opt-in category affinity

**Status** Accepted for local M6 use

**Hypothesis and baseline.** A synthetic user's prior category purchases could improve held-out ranking quality relative to the existing hybrid strategy.

**Decision.** The CLI's `personalized_v1` uses 0.65 normalized lexical score, 0.20 normalized popularity, and 0.15 category affinity. Affinity is the share of an identified user's purchased item lines in a category after deduplication by complete pre-validation order. Cold starts contribute zero affinity. Hard filters and deterministic tie-breaking still apply. The in-process cache includes the synthetic user ID for personalized requests.

**Measurement.** On the 107 seed-42 `demo` test cases with user history, personalized and hybrid both measured 0.897 NDCG@10. The result establishes no measured improvement for this synthetic query mix. The experimenter's holdout is sampled by query template, with at most twenty distinct users per template, so it is a stratified comparison of the ranking policies.

**Verification.** Tests exercise score changes for opposing affinities, the cold-start contribution, per-user cache isolation, and real held-out reports. No live visitor identity feeds the model.
