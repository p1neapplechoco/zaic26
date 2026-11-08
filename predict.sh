#!/usr/bin/env bash
# Official Entry Point for Zalo AI Challenge 2026: DataMate Solution Docker Container
# Requirements (Rule 8):
# - Input test set mounted at /data
# - Output written to /result/submission.jsonl
# - Logs written to /result/logs/
# - Network disabled during evaluation (--network none)

set -euo pipefail

DATA_DIR="${DATA_DIR:-/data}"
RESULT_DIR="${RESULT_DIR:-/result}"
LOG_DIR="${RESULT_DIR}/logs"

mkdir -p "${RESULT_DIR}"
mkdir -p "${LOG_DIR}"

echo "[predict.sh] Starting DataMate inference pipeline..."
echo "[predict.sh] Input directory: ${DATA_DIR}"
echo "[predict.sh] Result directory: ${RESULT_DIR}"

# MODEL_PATH starts local weights with network access disabled; otherwise use an existing local vLLM endpoint.
# MODEL_NAME defaults to gemma; TENSOR_PARALLEL_SIZE defaults to the target's two GPUs.
PLAN_ARGS=()
if [[ "${PLAN_STUB:-0}" == "1" ]]; then
    PLAN_ARGS+=(--stub)
fi
python3 -m src.plan.launch \
    --data-dir "${DATA_DIR}" \
    --output "${RESULT_DIR}/submission.jsonl" \
    --log-dir "${LOG_DIR}" "${PLAN_ARGS[@]}"

echo "[predict.sh] Finished successfully. Output generated at ${RESULT_DIR}/submission.jsonl"
