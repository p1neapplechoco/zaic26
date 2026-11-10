# /// script
# requires-python = ">=3.11"
# dependencies = ["marimo>=0.25.2,<0.26", "huggingface_hub>=1.0,<2"]
# ///
"""Reusable Molab setup with editable credential variables. Keep filled copies private."""
import marimo

__generated_with = "0.25.2"
app = marimo.App(width="medium")


@app.cell
def setup_intro():
    import marimo as mo
    import os
    from pathlib import Path
    import re
    import json
    import tempfile
    from datetime import datetime, timezone

    mo.md(r"""
    # Molab: credentials, health, and recovery

    **Start here after each pod restart.** Runtime health checks refresh every
    minute while the notebook is open. Use the refresh control to pause them
    or change the interval. Model workloads are started separately.

    1. Edit `HF_TOKEN` and `GH_TOKEN` in the **credentials cell** below and run
       that cell. The values are also made available to libraries through the
       process environment. Status displays show only whether they are set.
       **Keep filled copies private:** tokens pasted into source are visible
       to anyone who can view or download that source.
    2. Attach a GPU in the notebook specs when needed. Check the runtime below.
    3. For durable progress, select exact non-secret files and an existing
       **private Hugging Face model repository** that you own, then checkpoint.
       Downloaded/generated workspace files are otherwise scratch.

    | Name | When it is needed |
    |---|---|
    | `HF_TOKEN` | Private checkpoint read/write; gated models if applicable. The pinned public Gemma download can work anonymously. |
    | `GH_TOKEN` | Only for a private GitHub checkout. Setup does not clone or store Git credentials. |
    | `OUTPUT_REPO` | Optional default `owner/private-repo`; configuration, not a token. |
    | `MOLAB_WORKSPACE` | Optional workspace path; configuration, not a token. |

    Local vLLM needs no OpenAI service key. The marimo **pairing token** belongs
    in your local agent's environment; it is session-specific and does not
    extend the pod's lifetime.

    **Provider limits:** up to **12 hours** per session and shutdown after
    **90 minutes idle**. This notebook cannot override either limit. Save
    during work, rather than waiting for a shutdown callback. A refresh here
    checks health; it does not guarantee uptime or reset a provider deadline.

    [Molab session limits](https://docs.marimo.io/guides/molab/) ·
    [Storage policy](https://marimo.io/pages/molab/storage)
    """)
    return mo, os, Path, re, json, tempfile, datetime, timezone


@app.cell(hide_code=False)
def setup_credentials(os):
    # Replace each right-hand side with your quoted token, e.g. "hf_...".
    # Environment values are optional defaults; no Secrets panel is required.
    HF_TOKEN = os.environ.get("HF_TOKEN", "")
    GH_TOKEN = os.environ.get("GH_TOKEN", "")

    # Mirror edits (including clearing a token) for libraries and subprocesses.
    os.environ["HF_TOKEN"] = HF_TOKEN.strip()
    os.environ["GH_TOKEN"] = GH_TOKEN.strip()
    return GH_TOKEN, HF_TOKEN


@app.cell
def recovery_tools(Path, os, re):
    import hashlib as _hashlib
    import time as _time

    def setup_safe_name(name):
        if (not isinstance(name, str) or not name or "\\" in name
                or any(ord(c) < 32 for c in name) or ":" in name
                or any(p in {"", ".", ".."} for p in name.split("/"))
                or any(re.search(r"(?:^\.env|^\.git$|secret|credential|token)", p, re.I)
                       for p in name.split("/"))
                or Path(name).suffix not in {".json", ".jsonl", ".md", ".csv"}):
            raise ValueError("Choose relative, non-secret JSON/JSONL/Markdown/CSV files")
        return name

    def setup_capture(root, names):
        root = Path(root).expanduser().resolve(strict=True)
        names = list(names)
        if not names or len(names) > 1024 or len(set(names)) != len(names):
            raise ValueError("Choose 1–1024 unique files")
        files, entries, total = {}, {}, 0
        secrets = [v.encode() for k, v in os.environ.items()
                   if len(v) >= 8 and re.search(r"TOKEN|SECRET|PASSWORD|API_KEY", k, re.I)]
        for name in names:
            setup_safe_name(name)
            source = root / name
            if any(p.is_symlink() for p in [source, *source.parents] if p != root):
                raise ValueError("Symlinks cannot be checkpointed")
            source.resolve(strict=True).relative_to(root)
            with source.open("rb") as stream:
                size = os.fstat(stream.fileno()).st_size
                if total + size > 128 * 1024 * 1024:
                    raise ValueError("Small recovery files only: maximum 128 MiB per checkpoint")
                data = stream.read(size)
            total += len(data)
            if any(secret in data for secret in secrets):
                raise ValueError("Selected file contains a configured credential")
            if name.endswith(".jsonl"):
                data = data[:data.rfind(b"\n") + 1]
            files[name] = data
            entries[name] = {"size": len(data), "sha256": _hashlib.sha256(data).hexdigest()}
        return {"manifest": {"version": 1, "files": entries}, "files": files}

    def setup_restore(destination, manifest, files):
        destination = Path(destination).expanduser()
        if destination.exists() or destination.is_symlink():
            raise FileExistsError("Restore needs a new directory; existing progress is preserved")
        entries = manifest.get("files", {})
        if manifest.get("version") != 1 or not entries or set(entries) != set(files) or len(entries) > 1024:
            raise ValueError("Invalid checkpoint manifest")
        total = 0
        for name, entry in entries.items():
            setup_safe_name(name)
            data = files[name]
            total += len(data)
            if (total > 128 * 1024 * 1024 or len(data) != entry["size"]
                    or _hashlib.sha256(data).hexdigest() != entry["sha256"]):
                raise ValueError("Checkpoint size/hash verification failed")
        destination.mkdir(parents=True, exist_ok=False)
        for name, data in files.items():
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(data)
        return destination

    def setup_download(url, token, max_bytes, *, deadline=None):
        import httpx

        deadline = deadline if deadline is not None else _time.monotonic() + 60
        data = bytearray()
        # httpx strips Authorization on cross-origin redirects (HF serves blobs via a CDN).
        with httpx.Client(follow_redirects=True, timeout=10, max_redirects=8) as client:
            with client.stream("GET", url, headers={"Authorization": f"Bearer {token}"}) as response:
                response.raise_for_status()
                if int(response.headers.get("content-length", "0")) > max_bytes:
                    raise ValueError("Download exceeds checkpoint byte limit")
                for chunk in response.iter_bytes(chunk_size=65536):
                    if _time.monotonic() >= deadline:
                        raise TimeoutError("Restore deadline exceeded")
                    if len(data) + len(chunk) > max_bytes:
                        raise ValueError("Download exceeds checkpoint byte limit")
                    data.extend(chunk)
        return bytes(data)

    return setup_capture, setup_download, setup_restore, setup_safe_name


@app.cell
def setup_controls(Path, mo, os):

    _default = "/marimo/zaic26-v6" if Path("/marimo/zaic26-v6").is_dir() else str(Path.cwd())
    setup_config = mo.ui.dictionary({
        "workspace": mo.ui.text(value=os.environ.get("MOLAB_WORKSPACE", _default), label="Workspace"),
        "repo": mo.ui.text(value=os.environ.get("OUTPUT_REPO", ""), label="Private HF model repo"),
        "files": mo.ui.text_area(value="", label="Exact relative checkpoint files, one per line"),
        "snapshot": mo.ui.text(value="", label="Snapshot ID to restore"),
        "revision": mo.ui.text(value="", label="Exact 40-character HF commit to restore"),
        "restore_to": mo.ui.text(value=str(Path(_default) / "restored-checkpoint"), label="New restore directory"),
    }).form(submit_button_label="Apply settings")
    setup_health_button = mo.ui.run_button(label="Check credentials and runtime")
    setup_access_button = mo.ui.run_button(label="Verify private backup access")
    setup_backup_button = mo.ui.run_button(label="Checkpoint selected files")
    setup_restore_button = mo.ui.run_button(label="Restore verified checkpoint")
    mo.vstack([
        setup_config,
        mo.hstack([setup_health_button, setup_access_button]),
        mo.hstack([setup_backup_button, setup_restore_button]),
        mo.md("Checkpoints contain only the named files, capped at 128 MiB. JSONL snapshots keep complete lines. "
              "Do not select secrets. Models, caches, `.env`, and Git metadata are excluded. "
              "These are recovery copies; partial traces are not completed or scored runs."),
    ])
    return (setup_access_button, setup_backup_button, setup_config,
            setup_health_button, setup_restore_button)


@app.cell
def setup_activity(mo):
    setup_activity_refresh = mo.ui.refresh(
        options=["1m", "5m"], default_interval="1m", label="Automatic health checks"
    )
    mo.vstack([
        setup_activity_refresh,
        mo.md("**Automatic checks enabled: every minute.** Keep the Molab editor open and your computer awake. "
              "The browser schedules these checks; closing the tab, sleeping the computer, or browser throttling "
              "can stop or delay them. They do not guarantee a reset of Molab's idle timer or extend its session limit."),
    ])
    return (setup_activity_refresh,)


@app.cell
def setup_health(GH_TOKEN, HF_TOKEN, Path, datetime, mo, setup_activity_refresh, setup_health_button, timezone):
    import importlib.metadata as _metadata
    import shutil as _shutil
    import subprocess as _subprocess
    import sys as _sys

    setup_health_button
    setup_activity_refresh.value
    _disk = _shutil.disk_usage(Path.cwd())
    _packages = {}
    for _name in ("marimo", "huggingface_hub", "vllm", "torch", "transformers"):
        try:
            _packages[_name] = _metadata.version(_name)
        except _metadata.PackageNotFoundError:
            _packages[_name] = "not installed"
    _gpu = "No NVIDIA GPU detected; attach one in notebook specs if needed."
    if _shutil.which("nvidia-smi"):
        try:
            _result = _subprocess.run(
                ["nvidia-smi", "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader"],
                capture_output=True, text=True, timeout=8, check=True)
            _gpu = _result.stdout.strip()
        except (_subprocess.SubprocessError, OSError):
            _gpu = "GPU probe failed; check notebook specs."
    mo.vstack([
        mo.md("### Runtime health"),
        mo.json({"checked_at_utc": datetime.now(timezone.utc).isoformat(),
                 "python": _sys.version.split()[0], "disk_free_GiB": round(_disk.free / 2**30, 1),
                 "credentials_present": {"HF_TOKEN": bool(HF_TOKEN.strip()), "GH_TOKEN": bool(GH_TOKEN.strip())},
                 "packages": _packages, "gpu": _gpu,
                 "provider_expiry": "Unknown for this pod; no remaining-time guarantee"}),
    ])
    return


@app.cell
def setup_hub_tools(HF_TOKEN, re, setup_config):

    def setup_private_hub():
        from huggingface_hub import HfApi

        if not setup_config.value:
            raise ValueError("Apply settings first")
        repo = setup_config.value["repo"].strip()
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
            raise ValueError("Set your private repository as owner/name")
        token = HF_TOKEN.strip()
        if not token:
            raise ValueError("Set HF_TOKEN in the credentials cell")
        api = HfApi(token=token)
        info = api.repo_info(repo, repo_type="model", timeout=20)
        if info.private is not True:
            raise ValueError("Backup repository must already exist and be private")
        return api, repo

    return (setup_private_hub,)


@app.cell
def setup_access(mo, setup_access_button, setup_private_hub):
    mo.stop(not setup_access_button.value)
    try:
        _api, _repo = setup_private_hub()
        mo.output.replace(mo.callout("Authentication succeeded; repository is private. Uploads also need write permission.", kind="success"))
    except Exception as _error:
        # SDK exception text may contain request URLs or credentials.
        mo.output.replace(mo.callout(f"Access check failed ({type(_error).__name__}). Check credential variables, repo visibility, and token permissions.", kind="danger"))
    return


@app.cell
def setup_backup(Path, datetime, json, mo, setup_backup_button, setup_capture, setup_config, setup_private_hub, tempfile, timezone):
    import uuid as _uuid

    mo.stop(not setup_backup_button.value)
    try:
        _api, _repo = setup_private_hub()
        _names = [line.strip() for line in setup_config.value["files"].splitlines() if line.strip()]
        _bundle = setup_capture(setup_config.value["workspace"], _names)
        _snapshot = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + _uuid.uuid4().hex[:12]
        with tempfile.TemporaryDirectory(prefix="molab-recovery-") as _folder:
            for _name, _data in _bundle["files"].items():
                _target = Path(_folder) / "files" / _name
                _target.parent.mkdir(parents=True, exist_ok=True)
                _target.write_bytes(_data)
            (Path(_folder) / "manifest.json").write_text(json.dumps(_bundle["manifest"], indent=2))
            _commit = _api.upload_folder(repo_id=_repo, repo_type="model", folder_path=_folder,
                                         path_in_repo=f"molab-checkpoints/{_snapshot}",
                                         commit_message=f"Molab recovery {_snapshot}")
        _receipt = {"snapshot": _snapshot, "revision": _commit.oid,
                    "repo": _repo, "file_count": len(_names), "status": "upload completed"}
        mo.output.replace(mo.vstack([
            mo.callout("Private checkpoint saved. Keep this receipt outside the pod.", kind="success"),
            mo.json(_receipt),
            mo.download(json.dumps(_receipt, indent=2).encode(), filename="molab-checkpoint-receipt.json"),
        ]))
    except Exception as _error:
        mo.output.replace(mo.callout(f"Checkpoint failed ({type(_error).__name__}); no successful backup is claimed. Check settings and credentials.", kind="danger"))
    return


@app.cell
def setup_restore_action(json, mo, re, setup_config, setup_download, setup_private_hub, setup_restore, setup_restore_button, setup_safe_name):
    from huggingface_hub import hf_hub_url as _hub_url
    import time as _restore_time

    mo.stop(not setup_restore_button.value)
    try:
        _api, _repo = setup_private_hub()
        _cfg = setup_config.value
        if not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}", _cfg["snapshot"]):
            raise ValueError("Use the saved snapshot ID")
        if not re.fullmatch(r"[0-9a-f]{40}", _cfg["revision"]):
            raise ValueError("Use the exact commit from the saved receipt")
        _prefix = f"molab-checkpoints/{_cfg['snapshot']}"
        _deadline = _restore_time.monotonic() + 300
        def _fetch(_name, _cap):
            if _restore_time.monotonic() >= _deadline:
                raise TimeoutError("Restore deadline exceeded")
            _url = _hub_url(repo_id=_repo, repo_type="model", revision=_cfg["revision"],
                            filename=f"{_prefix}/{_name}")
            return setup_download(_url, _api.token, _cap, deadline=_deadline)
        _manifest = json.loads(_fetch("manifest.json", 1024 * 1024))
        _entries = _manifest["files"]
        if (_manifest.get("version") != 1 or not isinstance(_entries, dict)
                or not 1 <= len(_entries) <= 1024
                or any(type(x["size"]) is not int or x["size"] < 0 for x in _entries.values())
                or sum(x["size"] for x in _entries.values()) > 128 * 1024 * 1024):
            raise ValueError("Checkpoint exceeds the recovery limit")
        for _name in _entries:
            setup_safe_name(_name)
        _files = {_name: _fetch(f"files/{_name}", _entry["size"]) for _name, _entry in _entries.items()}
        _restored = setup_restore(_cfg["restore_to"], _manifest, _files)
        mo.output.replace(mo.callout(f"Hash-verified recovery written to {_restored}. No workload was started.", kind="success"))
    except Exception as _error:
        mo.output.replace(mo.callout(f"Restore failed ({type(_error).__name__}). Check the receipt and choose a new destination.", kind="danger"))
    return


if __name__ == "__main__":
    app.run()
