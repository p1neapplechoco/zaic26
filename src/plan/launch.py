"""Optional offline vLLM lifecycle for the official entrypoint."""
import os
import signal
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlparse

from src.agent.llm import LLMClient
from src.plan import submit


def pinned_model_settings(model: str, revision: str | None = None, tokenizer_revision: str | None = None) -> dict:
    """Resolve immutable repository commits; encode both in the served alias. No weight downloads."""
    if Path(model).is_dir():
        return {"root": str(Path(model).resolve()), "alias": "gemma", "revision": None, "tokenizer_revision": None}
    from huggingface_hub import HfApi

    api = HfApi()
    weights = api.model_info(model, revision=revision or "main").sha
    tokenizer = api.model_info(model, revision=tokenizer_revision).sha if tokenizer_revision else weights
    return {"root": model, "alias": f"gemma-{weights[:12]}-{tokenizer[:12]}",
            "revision": weights, "tokenizer_revision": tokenizer}


@contextmanager
def local_server(model_path: str | None, base_url: str, model: str, log_dir: Path):
    if not model_path:
        yield
        return
    path, endpoint = Path(model_path), urlparse(base_url)
    if not path.is_dir() or endpoint.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("MODEL_PATH must contain local weights and VLLM_BASE_URL must be local")
    try:
        connection = socket.create_connection((endpoint.hostname, endpoint.port or 8000), timeout=1)
    except OSError:
        pass
    else:
        connection.close()
        raise RuntimeError("model endpoint is already in use; omit MODEL_PATH to use an externally managed service")
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "vllm.entrypoints.cli.main", "serve", str(path),
           "--served-model-name", model, "--port", str(endpoint.port or 8000),
           "--tensor-parallel-size", os.environ.get("TENSOR_PARALLEL_SIZE", "2"),
           "--max-model-len", os.environ.get("MAX_MODEL_LEN", "32768"),
           "--reasoning-parser", "gemma4", "--enable-prefix-caching"]
    env = {**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
    with (log_dir / "vllm.log").open("a") as log:
        proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, env=env, start_new_session=True)
        try:
            client = LLMClient(base_url, model)
            deadline = time.monotonic() + float(os.environ.get("MODEL_LOAD_TIMEOUT", "2400"))
            while True:
                if proc.poll() is not None:
                    raise RuntimeError(f"vLLM exited with code {proc.returncode}; see {log_dir / 'vllm.log'}")
                try:
                    client.check_model(str(path))
                    break
                except Exception:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("local vLLM did not become ready before MODEL_LOAD_TIMEOUT")
                    time.sleep(2)
            yield
        finally:
            if proc.poll() is None:
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                    proc.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                    proc.wait(timeout=10)
                except ProcessLookupError:
                    pass


def main(argv=None):
    args = submit._parse(argv)
    try:
        with local_server(None if args.stub else os.environ.get("MODEL_PATH"), args.base_url, args.model,
                          Path(args.log_dir)):
            return submit.main(argv)
    except (OSError, ValueError, RuntimeError, TimeoutError) as error:
        print(f"[launch] {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
