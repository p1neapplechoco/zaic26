# Original R0 retrieval proxy screen

No variant is selected or promoted. Normalization and IDF concentrate more
matching neighbors in the top two, while both reduce overall coverage of at
least one matching neighbor. These are retrieval proxies, not model answer
accuracy, signed-score gains, or evidence of better cutoff recovery.

The screen uses only the original 238-row R0 pool. Its 234 supported queries span
20 businesses; four unanswerable rows are excluded from queries and neighbors.
Each query excludes every example from its own business. No TRAIN/public
evaluation question, reference, prediction, or added teacher enters the screen.
Fictional test rows never enter the corpus. No model or GPU calls were made.

## Fixed alternatives

- `original_lexical`: unchanged V45 masked whitespace-token Jaccard.
- `normalized_jaccard`: after the original mask, tokens are
  `re.findall(r"@entity|#|\w+", ...)`; uniform set Jaccard.
- `normalized_idf_jaccard`: the same tokens, weighted set Jaccard, with
  `idf(t) = 1 + log((N + 1) / (df(t) + 1))`. Statistics are computed once from all
  238 original masked pool questions, including the four unanswerable questions.
  Query-only tokens have `df=0`. There are no synonym lists, stopword lists,
  learned labels, question IDs, business IDs, or answer-specific rules.

The two wrappers call original `ExamplePool.pick(k=len(rows))` to obtain the
eligible indices, then rerank only those indices. Original business exclusion,
allowlists, supported-plan exclusion, enabled-measure checks, plan validation,
surface/profile checks, row indices/digests, tie ordering and audit fields remain
available. The existing intent bonus is preserved if explicitly requested; this
screen uses lexical policy throughout. The original source is not edited.

## Coverage versus concentration

All percentages below concern exact source-plan tag-set agreement across
measure, operation, output type/projection and grouping. Joint agreement means
all four tag sets match. Neighbor agreement at two is the mean fraction of the
two neighbors that match. Hit at two means at least one matches.

- Original: joint neighbor agreement **79.9145%**; joint hit **89.3162%**;
  joint top-one **82.4786%**; equal-operation macro neighbor agreement **65.7170%**.
- Normalized: joint neighbor agreement **82.2650%**; joint hit **88.4615%**;
  joint top-one **82.9060%**; macro neighbor agreement **67.3070%**.
- Normalized IDF: joint neighbor agreement **82.6923%**; joint hit **88.8889%**;
  joint top-one **84.6154%**; macro neighbor agreement **71.4870%**.

Against original, normalized IDF gains joint hit coverage on five queries and
loses it on six. Its joint matching-neighbor count improves on 22 queries and
falls on ten. Plain normalization gains joint hit coverage on four and loses it
on six. **Neither candidate dominates original.**

Aggregate queries are 162/234 queries. Their joint hit rate drops from
**150/162 (92.5926%)** original to **148/162 (91.3580%)** normalized and
**147/162 (90.7407%)** normalized IDF. Thus the macro improvement must not hide
an aggregate-query coverage regression.

## Equal-operation detail

Joint neighbor agreement at two, in original / normalized / normalized-IDF order:

- Aggregate, 162 queries: **86.1111% / 89.1975% / 87.6543%**.
- Aggregate plus ordered items, six: **41.6667% / 50.0000% / 50.0000%**.
- Percent change, 22: **95.4545% / 95.4545% / 97.7273%**.
- Ranking, 19: **47.3684% / 52.6316% / 52.6316%**.
- Share, 11: **77.2727% / 77.2727% / 90.9091%**.
- Threshold, 14: **46.4286% / 39.2857% / 50.0000%**.

The small threshold group regresses under plain normalization. Ranking joint
agreement remains only 52.6316% under either candidate. Full dimension-specific
micro, equal-operation macro, operation strata, per-query matches and neighbor
audits are preserved in the [private full audit](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/blob/c7fd9f64024109d953473f8bb66a8c64bdd933d0/experiments/v45-lot-stock/2026-11-15/essentials-v1-and-v2-launch/research/v45-retrieval-screen-20261114/results.json).
The compact `SUMMARY.json` retains aggregate results, source maps and the full-audit hash.

## Limits and verification

This is a corpus-internal, templated-example retrieval proxy. The source plans
supply evaluation tags; set agreement does not check threshold values, periods,
units, predicate scope, leaf correspondence, numeric answers or executor
correctness. Similar cross-business templates can make agreement optimistic.
Query masking uses question text and numeric masking only, with no
source-plan-derived query entities or intent. Real inference supplies linked
name candidates, so its tokenization can differ.

IDF includes held-out-business question text, without its plan tags affecting
weights; the business holdout applies to neighbors rather than to these
label-free corpus statistics. No receiving-business data/profile is loaded, so
the screen cannot apply its enabled-tool/surface gate. The wrapper still
forwards those gates when a caller supplies them. There is no confidence or
accuracy claim, hyperparameter sweep, external holdout, or production change.

Six fictional tests cover punctuation and markers, original candidate gating
and audit identity, IDF rare-term behavior, preserved intent bonus, generator
name candidates and operation-balanced aggregation. They pass. An upstream
prompt/planning run produced 37 passes and four failures, each because the
frozen checkout lacks `data/train/rulebook.md`:

- `test_plan_prompt.py::test_blind_extractor_uses_same_compact_capability_metadata`
- `test_plan_planning.py::test_stop_after_two_agreeing_samples_preserves_answer`
- `test_plan_planning.py::test_third_sample_resolves_first_two_disagreement`
- `test_plan_planning.py::test_larger_sample_budget_does_not_stop_at_two`

The full frozen default suite stops during collection in
`test_plan_ranking_identity_policy.py` (missing `data/public_test/rulebook.md`)
and `test_plan_rules.py` (missing `data/train/rulebook.md`). Those fixtures were
not added or changed. `VERIFICATION.json` records focused checks and file pins.
All 58 frozen source files match the before/after map in `SUMMARY.json`.

Original pool SHA256:
`5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3`.
The imported source path is recorded in `SUMMARY.json`. To reproduce from this
worktree with the existing project virtual environment:

```bash
PYTHONDONTWRITEBYTECODE=1 \
PYTHONPATH=/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45 \
/home/pineapple/Desktop/projects/zaic26/.venv/bin/python \
research/v45-retrieval-screen-20261114/screen.py
```
