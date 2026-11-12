# V54 paired source intervention audit

There is **no observed DEV24 debt-alias coverage or deterministic contract intervention**. Intent and extraction metadata are identical on all24 questions; source certificates also do not change. No debt snapshot contract fires in either run. The one changed source line broadens a debt phrase that never occurs in this cohort.

The prefrozen debt case `e5a0a2b0023869bbd4b28a3e` remains all-UNKNOWN. Its original shop-prefix spelling fails the closed request frame before the source/name gates (`intent.py:1091–1107`). A lexical-only prefix correction matches both old and new frames and the stated cutoff; this does not prove downstream source/name availability. Its prompt, plans and prediction remain unchanged. The new alias therefore has no demonstrated benefit here.

The saved score summaries are negative: V53R2 has18C/6W/0A (PA0.5), V54 has14C/9W/1A (PA0.208333). All12 controls stay correct; the historical-error12 drops from6C/6W to2C/9W/1A. The paired transitions are four C→W and one W→A, with no improvement. These are recorded outcomes, not a causal estimate of the regex change.

Of24 questions, three have changed initial request hashes and entity/name-candidate payloads. All three still differ after sorting and exact source normalization: the selected eight share6,7 and3 names respectively. Every changed position ties on the actual Grounder rank key, while score and source-column sequences match. Thus this is changed top-k membership, not merely serialization order.

The unchanged order-sensitive path is `Grounder.from_db` (`src/agent/grounding.py:28–52`: `SELECT DISTINCT` without ordering), then insertion-preserving `EntityMatcher.names` (`fuzzy_normalizer.py:627–642`), its partial tie sort/top50 (`:653–686`), and Grounder's partial tie sort/top8 (`grounding.py:86–101`). Neither cut has a final name/code tie-break. This is a concrete preexisting reproducibility gap; the exact native row-order permutation was not captured or rerun. Only one of the five changed predictions shares this prompt drift.

Schemas and seeds match on all51 aligned samples. Initial request/schema/seed/settings match on45 pairs; ten of those have a changed first recorded plan. Across questions, nine change a first plan, seven change the sample/early-stop path, and five change the final prediction. Four prediction changes occur with unchanged saved initial request hashes. On42 answered pairs with the same final executed plan, saved answer hashes never change. Model/runtime/config and exact native prepared/raw bytes also match. Repeat generation variability is visible; its serving-level cause is not identified by this audit.

All observed intent findings are matches: no new contradiction or guard repair enforces the debt obligation. Saved final message traces differ on four questions, but one difference is repair history and must not be counted as an initial prompt change.

Actionable next steps: establish actual-request contract coverage before another bank; separately make candidate ordering deterministic before both top-k cuts if authorized. Keep the already-running V54 public payload frozen and V45 selected. No fix, source arithmetic, model/native call, reference/gold access or answer-body report was made. Earlier semantic inventories are unchanged.
