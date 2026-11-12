Root deploys only the five reopened regular archive members into fresh `/marimo/goal096-clean-dev-val394-base-v1`. The source, cold cache, clean 115-row retrieval view and all 394 original validation identities remain fixed; all 22 protected validation IDs remain in evaluation. No training is authorized by this tool.

Run source-only preflight first:

```sh
python -B -I /marimo/goal096-clean-dev-val394-base-v1/controller.py --mode preflight --pins-sha256 91118eaa5f38237d1a63d8386832eafcfc5877e9f67372576c45ec29c31aafa8
```

Only after the actual child and controller both pass with rc0, root binds the actual `out/preflight/RESULT.json` SHA and invokes the same controller with `--mode inference --preflight-sha256 ACTUAL_SHA`. The controller checks actual preflight exit, same package and runtime identity before dispatch. The inference child uses 16 workers and unchanged production solve with three samples, two repairs and SDK retries2; it never resamples a failed question. Its journal retains the complete394 denominator and initial-message/schema identity against full input capture.

Eighteen fictional controls passed; native preflight and generation were not run by the tool authors. SQL trace dates/datetimes/Decimals are represented as strings only within traces; normal predictions and plans remain strict JSON. No official reference or diagnostic score file is opened.
