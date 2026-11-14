#!/usr/bin/env bash
set -euo pipefail
exec python3 /code/docker/predict.py "$@"
