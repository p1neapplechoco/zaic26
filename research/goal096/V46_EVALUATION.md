# V46 full public evaluation

V46 scored **0.921 PA: 944 correct, 23 wrong, 33 abstentions / 1,000**. V45 remains selected at **0.931 (948 / 17 / 35)**. Neither reaches the 0.96 goal.

V46 changed only the retrieval corpus: 238 R0 examples plus 18 certified fictional training examples. Its six-question synthetic pilot improved from 3C/2W/1A to 5C/1W/0A; that gain did not transfer to the full public set. The public transition table is saved in V46_COMPARISON.json. The later audit found net zero signed change among questions with changed retrieval; the entire observed ten-point loss came from unchanged retrieval. Thirteen changed outcomes had identical first prompts. All 1,877 saved V45 answered-plan cases replay identically on the new contexts. A new GPU driver and uncontrolled batch scheduling limit causal attribution. See V46_ANALYSIS.md and v46-context-parity/pod-summary.json.

All 1,000 outputs, terminal manifest, 216 frozen source payloads, model/config pins, canonical submission parity, frozen inputs, and absence of infrastructure failures passed the independent scorer. The checked reference was accessed only after inference terminated. No leaderboard submission was uploaded. Official accepted-alias sets remain unavailable. Full train performance is unmeasured.

V48 will retain R0 and isolate the four tested request-scope and tool-permission fixes. The experimental R1 corpus is not promoted.
