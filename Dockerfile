# syntax=docker/dockerfile:1
FROM python:3.13.11-slim AS source
WORKDIR /code
COPY docker /code/docker
RUN python3 docker/extract_release.py docker/v45-source.tar.gz /code \
    && rm docker/v45-source.tar.gz
COPY start_jupyter.sh predict_notebook.ipynb /code/
COPY training_code/README.md /code/training_code/README.md
RUN cp docker/README.md /code/README.md
RUN cp docker/predict.sh /code/predict.sh && chmod +x /code/*.sh \
    && ln -s /code /app

# Small, model-free image for validating the judge's mounts and output contract.
FROM source AS validate
ENV PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
CMD ["bash", "/code/predict.sh"]

FROM python:3.13.11-slim AS weights
RUN pip install --no-cache-dir huggingface_hub==1.33.0
COPY docker/download_model.py docker/release.json /build/
RUN --mount=type=secret,id=hf_token python3 /build/download_model.py

FROM nvidia/cuda:13.2.0-devel-ubuntu22.04 AS runtime
COPY --from=ghcr.io/astral-sh/uv:0.11.7 /uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python UV_LINK_MODE=copy
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates libgomp1 libnuma1 libglib2.0-0 libgl1 \
    && rm -rf /var/lib/apt/lists/* \
    && uv python install 3.13.11 \
    && uv venv --python 3.13.11 /opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY docker/requirements.lock /tmp/requirements.txt
RUN uv pip install --no-cache -r /tmp/requirements.txt \
    && uv pip check \
    && flashinfer download-kernels --cuda-version 13.0 --sm 120a \
    && python3 -m ipykernel install --sys-prefix --name python3 \
    && rm /tmp/requirements.txt
WORKDIR /code
COPY --from=source /code /code
COPY --from=weights /model /code/saved_models/gemma
RUN ln -s /code /app
ENV PYTHONUNBUFFERED=1 PYTHONHASHSEED=0 HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 DO_NOT_TRACK=1 VLLM_NO_USAGE_STATS=1 \
    MODEL_PATH=/code/saved_models/gemma TENSOR_PARALLEL_SIZE=2 FLASHINFER_NO_DOWNLOAD=1 \
    MODEL_REVISION=43c9d014b231474fa7212dbb48a762566c2b255d \
    TOKENIZER_REVISION=43c9d014b231474fa7212dbb48a762566c2b255d \
    DATA_DIR=/data RESULT_DIR=/result
EXPOSE 9777
CMD ["bash", "/code/predict.sh"]
