# DataMate V45 Docker package

This package runs the selected V45 DataMate baseline. It preserves the frozen planner, configuration and original R0-238 retrieval examples; it does not use later experimental candidates.

| Frozen input | SHA256 / revision |
| --- | --- |
| V45 source freeze (58 source files) | `1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d` |
| `candidate-config.json` | `29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8` |
| Original R0-238 `src/plan/examples.jsonl` | `5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3` |
| `google/gemma-4-12B-it` weights and tokenizer | `43c9d014b231474fa7212dbb48a762566c2b255d` |

The full Gemma checkpoint has **11,959,730,224 total parameters**. No fine-tuning, LoRA or additional inference model is selected. Weights are installed at `/code/saved_models/gemma`. The source-only release archive, `docker/v45-source.tar.gz`, contains the 58 frozen source files, configuration and source manifest. The image copies no research tree, benchmark reference answers, saved submissions or prepared benchmark caches. The frozen training-derived example pool is an intentional inference asset.

The container uses CUDA 13.2, local model files and local vLLM. All packages and model assets must be installed during the build; inference makes no downloads or external API calls. `/code/predict.sh` is the default entrypoint; `/app` is a compatibility symlink to `/code`.

The planner uses a 32,768-token context, up to three samples at temperature 0.6, a 4,096-token output limit, up to two repairs and two retrieved examples. It executes structured plans against the prepared source data and validates results before agreement or abstention. The runner uses 32 question workers and a serving limit of 48 sequences.

## Build and run

Docker BuildKit and the buildx plugin are required. Accept the Gemma model license and supply a permitted Hugging Face token through the BuildKit secret. Do not put tokens in build arguments, image environment variables or files copied into the image.

```bash
docker build --secret id=hf_token,env=HF_TOKEN -t zac2026-datamate:v45 .
mkdir -p result
docker run --rm --gpus all --network none --shm-size=8g \
  -v "$PWD/data/private_test:/data:ro" \
  -v "$PWD/result:/result" \
  zac2026-datamate:v45
```

The mounted `/data` directory is the DataMate split itself: `questions.jsonl`, `rulebook.md`, `calendar.csv` and `data/<business>/` source files. The runner writes `/result/submission.jsonl` and `/result/logs/`; temporary preparation lives outside the read-only input. It prints model-load and prediction timings. Defaults use tensor parallelism across two GPUs. For a one-GPU compatibility check, add `-e TENSOR_PARALLEL_SIZE=1`; this changes the serving setup and needs its own capacity/runtime validation.

The full weights alone require about 23.9 GB. At packaging preparation, this workspace had about 15 GB free, so a full image build and GPU validation cannot be claimed here; allow additional disk for CUDA layers, build caches and the exported image.

## CPU packaging smoke

```bash
docker build --network none --target validate -t zac2026-datamate:validate .
docker run --rm --network none -e PLAN_STUB=1 \
  -v "$PWD/data/private_test:/data:ro" \
  -v "$PWD/result:/result" \
  zac2026-datamate:validate
```

This checks packaging and output plumbing with abstentions. It loads no model and provides no accuracy, GPU or inference-speed evidence.

## Notebook timing

```bash
docker run --rm --gpus all --shm-size=8g \
  -p 127.0.0.1:9777:9777 \
  -v "$PWD/data/private_test:/data:ro" \
  -v "$PWD/result:/result" \
  zac2026-datamate:v45 bash /code/start_jupyter.sh
```

Open `http://127.0.0.1:9777` with token `zac2026` and run all cells in `/code/predict_notebook.ipynb`. The notebook separates seeding, loading resources, reading the split and prediction, and writes `/result/jupyter_submission.jsonl`. Matching shell/notebook answers is required and still needs GPU validation; the `jupyter_` prefix avoids overwriting the shell output. Per-question logs measure question reading and solve attempts; shared preparation and model loading are reported separately. This command publishes only the local notebook UI; use the earlier `--network none` invocation to verify network-isolated prediction.

## Export

```bash
docker save zac2026-datamate:v45 | gzip > zac2026-datamate-v45.tar.gz
md5sum zac2026-datamate-v45.tar.gz
docker load -i zac2026-datamate-v45.tar.gz
```

Repeat the offline run on the loaded image before submitting the archive and checksum.

The supplied Docker guide is for **LifeMate**. This package follows its common CUDA/offline/Jupyter/export conventions while retaining DataMate's typed answer format and two-GPU target. It does not use audio, `ToolEnv`, tool catalogs, `tool_calls` or `state_hash`. The guide's single-GPU example is not the DataMate default. Training provenance is documented in [training_code/README.md](../training_code/README.md).
