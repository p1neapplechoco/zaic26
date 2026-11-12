What this change does: anchors an already recognized adjacent explicit-month comparison to the month named in the request. It changes no engine, source plan or model-origin validation.

The initial new trusted hook hardened four inherited parser ambiguities. Root narrowed the change by removing that hook. All four independent negative/source-literal checks now pass, and two checks of the real deterministic PlanPipeline._intent path still accept the requested-month previous period and reject execution-time last_month. Final b097 changes only _question_semantics.

Verdict: Ship the narrowed source candidate for root native gating.

Not checked: native fullgate/activation or quality. Broader inherited deterministic date/name ambiguity remains outside this correction. No real QA/reference/model/native calls.
