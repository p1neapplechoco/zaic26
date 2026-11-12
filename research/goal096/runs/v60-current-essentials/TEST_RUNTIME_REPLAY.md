Restore the evaluation environment first with Python3.13, vLLM0.33.0, Torch2.14.0, Transformers5.20.2, OpenAI3.49.0 and DuckDB1.5.4, preserving the previously pinned SDK files. The native full suite also needs its notebook and synthetic training dependencies; the first fresh pod lacked them. The successful environment installed:

```bash
uv pip install --python /marimo/zaic26-evaluation-venv/bin/python pytest==9.2.0 peft==0.21.2 accelerate==1.15.0 marimo==0.25.2 jedi==0.20.1 markdown==3.11.2 pymdown-extensions==11.0.2 tomlkit==0.15.2 loro==1.17.1 docutils==0.23 itsdangerous==2.2.0 narwhals==2.28.0
```

Restore the14 exact tokenizer/Tiny-model fixture files with the held `candidate-native-full-tools/FIXTURE_INPUTS.json` and `restore_test_fixtures.py`. Their cache is `/marimo/goal096-native-cpu-fixtures-v1/hub`; refs/main must point to the pinned commit IDs. The full worker sets offline flags and a fresh bytecode prefix and rehashes all14 files before/after. Its Tiny CUDA train/resume/merge test operates on the synthetic fixture, separate from the selected Gemma and rejected four-update adapter.

The frozen source capsule includes every232 original payload path plus feature tests and63 generic support files. Preserve all307 regular archive members. Native full proof checks every4167 selected ID,4010 baseline IDs,49 inherited day-count cases and13 original skip IDs/reasons. Restore failure history as evidence; never turn missing dependencies or omitted helpers into new skips. The110-test focused environment probe passed before the successful fresh full run.
