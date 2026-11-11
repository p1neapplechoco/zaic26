# Repair identity review

Source-only audit. No production edits, GPU/model/network calls, public question overrides, or teaching rows. No model-merge patch is proposed.

## Exact model root cause

`semantic_relations.build_relations` collects `(model, plate)` from all normalized repair tickets, calls `observed_model_aliases`, rewrites ticket models through the resulting map, and persists both aliases and witnesses in capabilities. `NameIndex.from_semantic` subsequently loads those approved aliases. The pipeline is connected; this is not a lost-metadata bug.

The existing algorithm intentionally supports **formatting equivalence and one unique uppercase 2–3-letter initialism**. It requires at least two distinct shared plates, rejects another model on any abbreviation plate, and does not form transitive components.

The observed fragments fail those lexical gates:

- `Alpha` is five letters, not a 2–3-letter uppercase initialism.
- `Wave α` preserves the Greek letter as a literal model qualifier; punctuation/space normalization does not translate it to a word.
- `Ex` is a prefix of one word, not initials of at least two words. `RSX` is a retained suffix token; the initials of `Wave RSX` would be `wr`.
- Even a relaxed pair proposal for Alpha/Wave Alpha encounters the third family spelling on shared abbreviation plates, which the current counterevidence gate rejects.

The existing AB/Air Blade proposal does satisfy every gate: 79 distinct shared plates and no third model on its abbreviation plates. It is correctly persisted and used.

## Complete source graph

The raw repair ledger has 6,078 physical rows: **6,060 tickets and 18 note rows**. All ticket vehicle strings parse. Formatting alone gives 23 model classes over 3,054 normalized plates and 13 connected model/plate components. `source-model-graph.json` contains every class, every nonempty pair edge, component sizes, and source/code hashes.

The Alpha/Wave Alpha/Wave α component is closed: **919 tickets, 422 plates, no outside model label**. Pairwise shared plates are 81, 65, and 74. However, only 106 plates have multiple family spellings: 49 have two labels and 57 all three; **316 plates have only one observed label**.

| Label | All plates | Shared with another family label | Only this label observed |
|---|---:|---:|---:|
| Alpha | 167 | 89 | 78 |
| Wave Alpha | 261 | 98 | 163 |
| Wave α | 157 | 82 | 75 |

This is strong observational support for an alias hypothesis, but it does not prove every member identity. The same closed-component/repeated-plate criterion would also merge these currently protected qualifiers:

| Other closed component | Shared plates |
|---|---:|
| Future / Future 125 | 39 |
| Sirius / Sirius FI | 42 |
| Vario / Vario 125 | 30 |
| Vision / Vision 110 | 97 |
| Winner / Winner X | 14 |

Thus there is no unrelated-label collision inside the target component, yet the proposed **general graph rule is insufficient**: it cannot distinguish abbreviation, omitted displacement, a meaningful suffix, or reused/misrecorded plates. Existing tests explicitly preserve letter/number qualifiers and Greek-versus-word labels. A new approved model-identity policy must settle those distinctions before broadening the resolver.

`check_model_counterexamples.py` verifies 11 source-independent controls, including valid initialisms, two displacement values, omitted displacement, letter/word suffixes, Greek/word spelling, competing short-token expansions, repeated unrelated plate reuse, third-label counterevidence, insufficient repetition, and a transitive bridge. Every control passes under the current resolver. A component-union rule fails the intended distinctions. Model merging is withheld.

There is also a presentation issue already recorded in the V45 wrong audit: the exact requested full model was absent from raw name candidates while the profile's first-eight labels included the shorter form. Better candidates could preserve the literal request, but an exact full-model filter alone would still not establish the broader three-label population. It is not credited as a recovery.

## Job actions: explicit policy versus inference

The exact public rulebook row is pinned and copied in `approved-policy-row.json`, sourced from `data/public_test/rulebook.md:116`:

> `Nhớt` ghi trơn là nhớt máy, không phải nhớt láp; `ruột` ghi trơn là thay ruột mới, không phải vá.

The same row excludes bulbs/batteries from electrical repair and excludes warranty visits from job counts. Its full SHA256 is `53a8adbe0967bc3f630678b63c6d49fbe5acc38af033f1fd7af1906d3f8fab86`; the public rulebook SHA256 is `959ebb63b709fad68f7e8a339cde955c96b6e9af2e48141db3ad5a2429510e10`.

Current `_JOB_ALIASES` knows expanded engine-oil/tube-replacement spellings but omits those two bare source encodings. A gated normalization prototype is justified for exactly those definitions. The policy **does not** establish bare `vá` as tube versus tyre patch, or `làm điện` as the narrower electrical-repair category. Work co-occurrence is many-to-many by design and cannot prove those aliases. Gearbox fragments are likewise withheld.

`source-job-grain.json` applies only the authorized two source encodings to saved SEM36 facts, deduplicating by `(order_id, canonical_job)`. Job fact count stays **11,243**; keys change 92→90. Paid engine-oil tickets become 210+212=422, tube replacements 153+148=301; 88 other keys remain unchanged. Bare patch, electrical, gearbox, branded, and qualified unknown actions keep their original keys. These are source-only grain counts, not answers to selected public requests.

## Isolated policy prototype and integration limit

`bare-job-policy/prototype.patch` changes only a copied `semantic_relations.py`. The caller must explicitly supply the exact approved policy row and both pinned hashes. Missing, independent TRAIN, altered, or negated policy leaves the default alias map untouched. The test suite covers real normalization, source-name resolution, native execution, warranty exclusion, compound action separation, per-ticket canonical deduplication, negation, and unsupported aliases.

The complete final local inventory gives **9 failed /8 passed** against frozen source and **17 passed** with the isolated patch. Main `semantic_relations.py` still matches the frozen hash; `bare-job-policy/verification.json` pins that boundary and the portable patch.

The current production normalization API receives a shop README, not the global rulebook. Consequently this research harness supplies the authorization context explicitly through parsed README metadata; **no production caller is silently changed**. Promoting this would require a reviewed way to pass the selected rulebook authorization into preparation and include it in cache identity. This audit does not implement that plumbing or claim fresh public recovery. In particular, the saved wrong gearbox calculation is unaffected.
