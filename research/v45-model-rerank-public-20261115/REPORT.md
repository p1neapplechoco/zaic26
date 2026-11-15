# Better retrieval tags did not improve public answers

The full paired PUBLIC1000 run rejects the global model selector. Original
lexical V45 scores **943 correct, 18 wrong, 39 abstentions; PA 0.925**. Model
selection scores **941 correct, 24 wrong, 35 abstentions; PA 0.917**, a paired
change of **−0.008**. The selected historical V45 result remains 0.931. These
are scores against the user's local reference, not new official submissions.

Both arms use the same original source58, CACHE8/SEM36 prepared data, R0-238
corpus, configuration29 and Gemma weights. Each has 16 workers under one owned
service. No lot-source patch, fictional stock teacher or trained adapter enters
this comparison. The only planning intervention is example selection. All 1,000
questions are retained; references are decoded locally after native completion
and source/model/input/call-trace checks.

The selector gains eight A→C and five W→C cases. It loses eight C→W and seven
C→A, and also turns three A into W. There are 928 C→C, 13 W→W and 28 A→A
ties. In total, raw correct answers decrease by two and wrong answers increase
by six. Reduced abstention does not establish better quality. Date and boolean
accuracy remain perfect in both arms; the other output types show no net gain
in correct counts except for offsetting changes within businesses.

The earlier original-corpus proxy improved joint top-two coverage from 89.32%
to 94.02%, but stored measure/operation/output tags omit predicates, periods,
identity, unit scope and the effect of demonstration wording. This completed
answer test is the decisive evidence for this variant. The TRAIN20 lot-source
test's 19C/0W/1A result is a separate, historically exposed source stratum and
does not override the public regression.

The auxiliary selector makes 916 actual generations and records 1,008 cache
hits, with zero fallback or cutoff. It uses 10,734,222 prompt tokens and 12,008
completion tokens. Lexical planning uses 2,142 logical calls, 26,823,261 prompt
tokens and 1,897,092 completion tokens, with 105 cutoffs. Selector-arm planning
uses 2,161 calls, 27,046,508 prompt and 1,918,150 completion tokens, with 96
cutoffs. Including auxiliary calls, prompt tokens increase by about 40.9%.
Token totals include reused context; they are not a billing estimate. Shared
wall time is 6,355.703 seconds (about 106 minutes).

Both native arm exits and the actual owned worker exit are zero; model-service
cleanup completes. CPU preflight matches all 97 raw and 56 prepared files.
[HF_COMPLETE.json](HF_COMPLETE.json) independently verifies all 123 members of
the [private terminal archive](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/blob/548222f08eab65598d7e320d45104213dc92ffcb/experiments/v45-model-rerank-public/2026-11-15/public1000-v1/checkpoints/1000-1000-COMPLETE-1.tar.gz),
SHA256 `2f16be73272aca62f644a471960d0a17c482e0ccc9a9f76227e2d8b8cfc4e66c`.
The post-exit analyzer replays original lexical admission and ordering, model
selector requests/replies/cache groups, planner prompts/schemas/seeds/usage and
the original vote before opening the reference file. All 41 focused tests pass.
Detailed traces remain private; compact metrics and provenance are retained here.

This is one concurrent stochastic run on historically used public data.
Hardware and batching can contribute to variation from the historical 0.931;
the fresh lexical arm is the relevant paired control. Global model selection
is not promoted. The 0.95+ objective remains unmet. Follow-up diagnosis separates
new wrong answers, changed abstentions/corrections and failures shared by both
arms, using source evidence before proposing another production change.

The post-grade source audits cover all 72 cases outside C→C. See
[new wrong answers](diagnosis/NEW_WRONG.md),
[changed corrections and abstentions](diagnosis/CHANGED_OTHER.md), and
[persistent failures](diagnosis/PERSISTENT.md). Their coverage is disjoint;
mechanisms can overlap and their counts do not add up to prospective gains.
Correct samples sometimes lose quorum, but reducing quorum is not validated.
Manual executable plans establish engine coverage, not planner recovery.
Reference-dependent customer display forms and manually substituted regional
item synonyms are explicitly excluded from claims of automatic recoverability.

The snapshot audit proves unrequested `per_day` arithmetic distortion even
when request intent is unknown. Current main already rejects that modifier for
endpoint states and pooled ratios. It was included in the earlier V48 bundled
PUBLIC1000 experiment (944C/19W/37A, PA 0.925), which did not beat selected V45.
The bundle does not isolate the modifier restriction's effect. This continuation
adds diagnosis and evidence, not a duplicate production fix or a claimed gain.
Unsolicited daily scaling of additive debt flows is a separate request-binding
gap: these measures legitimately support daily averages, so a snapshot-only ban
does not address it. A future change needs positive evidence of the requested
statistic while preserving legitimate averages.
