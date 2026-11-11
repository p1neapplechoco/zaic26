# V48 full public evaluation

V48 is independently verified at **0.925 PA:944 correct,19wrong,37abstentions/1,000**.
V45 remains selected at **0.931 (948/17/35)**; V46 was0.921 (944/23/33). The0.96goal is unmet.

V48 retains originalR0 retrieval238examples and f3ce948's four generic request/schema fixes.
Its56native prepared files are byte-identical toV46 and all97rawinputs are pinned.
All218frozenpayloads, model/tokenizer/config, exact1,000canonicaloutputs, before/after
inputs and zero infrastructure failures passed the unchanged independent scorer.
The reference was parsed only after inference ended. No leaderboard upload was made.

This is a losing candidate against the selected baseline. Driver and scheduling
variation limit causal interpretation; do not attribute the raw delta solely to
source fixes. V48 full train performance is unmeasured. Full-token-loss validation
and actual end-to-end validation are separate metrics from public PA.

The additional cohort/weekday fixes on main, including SEM37 typed datecoverage,
were not in this run. Their final fullsuite is still pending. No pretrained model
has been finetuned. The controlled LoRA pilot uses native153train/93lossval targets;
all94end-to-end validation cases, including the explicit quarantine, remain visible.
