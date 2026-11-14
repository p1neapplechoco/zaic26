# V45 Docker test submission

Google URL: https://drive.google.com/file/d/1MkKh7c5Nl7BW3xWZYfSPsUuULRsPVWK2/view

MD5 of the complete compressed image archive:

```text
c9e5e2448fbf697e37045c20ce4e3e23
```

File: `zac2026-datamate-v45.tar.gz` — 31,916,159,613 bytes (31.9 GB). Public reader access
and the Google Drive MD5 are verified. Image tag: `zac2026-datamate:v45`.

The image packages frozen V45 from `b3fb9822f8be18bf41d7acd7acfe0cc852cc7f06`. Its historical
public PA remains 0.931; this packaging run does not measure accuracy.

The final image filesystem passed offline GPU preflight, the normal prediction
entrypoint and all timing-notebook code cells. Both inference runs handled the
same three source-only questions, made four planner calls, reported no
infrastructure failures and produced identical outputs. A separate fictional
generation call also completed. See [the validation receipt](v45-docker-gpu-smoke.json).

Validation used one NVIDIA RTX PRO 6000 Blackwell GPU (96 GB), TP1, isolated
loopback-only network namespaces, local weights and the completed image's
filesystem. A Docker daemon could not be started in this Molab sandbox; Docker
reload and the two-GPU judge configuration remain unverified. The published
image defaults to TP2; use `-e TENSOR_PARALLEL_SIZE=1` on a one-GPU machine.

[Build/run instructions](../../docker/README.md) · [machine-readable delivery](v45-docker.json).
Essential receipts and the complete small build context are backed up and
independently read back from [private Hugging Face](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/tree/1550dce62066417fb5880b790f2c18d0bb07cb47/docker/v45/2026-11-14/c9e5e2448fbf697e37045c20ce4e3e23).
The 31.9 GB image is stored on Drive rather than duplicated in that backup.
