#!/usr/bin/env bash
set -euo pipefail
cd /code
exec jupyter lab --ip=0.0.0.0 --port=9777 --no-browser --allow-root \
    --ServerApp.root_dir=/code --IdentityProvider.token=zac2026 \
    --PasswordIdentityProvider.hashed_password="$(python3 -c 'from jupyter_server.auth import passwd; print(passwd("zac2026"))')"
