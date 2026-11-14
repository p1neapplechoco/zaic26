"""Build-time only: fetch the seven pinned assets, without copying HF credentials."""
import hashlib
import json
from pathlib import Path
import shutil

from huggingface_hub import hf_hub_download


release = json.loads(Path(__file__).with_name("release.json").read_text())
secret = Path("/run/secrets/hf_token")
token = secret.read_text().strip() if secret.exists() else None
destination = Path("/model")
destination.mkdir()
for name, expected in release["model_files"].items():
    source = Path(hf_hub_download(release["model_repo"], name,
                                revision=release["model_revision"], token=token))
    with source.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if source.stat().st_size != expected["bytes"] or digest != expected["sha256"]:
        raise RuntimeError("Model asset checksum mismatch: " + name)
    shutil.copyfile(source, destination / name)
print("Verified pinned V45 model assets", flush=True)
