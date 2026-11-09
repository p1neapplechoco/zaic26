from pathlib import Path

import pytest


def test_local_server_rejects_nonlocal_weights(tmp_path):
    from src.plan.launch import local_server

    with pytest.raises(ValueError, match="local"):
        with local_server("google/model-not-downloaded", "http://localhost:8000/v1", "gemma", tmp_path):
            pytest.fail("missing local weights cannot start")


def test_local_server_cleans_up_when_submission_raises(tmp_path, monkeypatch):
    from src.plan import launch

    weights = tmp_path / "weights"
    weights.mkdir()
    events = []

    class Process:
        pid = 12345

        def poll(self):
            return None

        def wait(self, timeout):
            events.append("wait")

    def start(cmd, **kw):
        assert cmd[cmd.index("serve") + 1] == str(weights)
        assert kw["env"]["HF_HUB_OFFLINE"] == "1"
        assert kw["env"]["TRANSFORMERS_OFFLINE"] == "1"
        events.append("start")
        return Process()

    monkeypatch.setattr(launch.subprocess, "Popen", start)
    # This test owns a synthetic launcher; a real vLLM on molab must not affect it.
    def endpoint_not_listening(*args, **kwargs):
        raise OSError("synthetic endpoint is unused")

    monkeypatch.setattr(launch.socket, "create_connection", endpoint_not_listening)
    monkeypatch.setattr(launch.LLMClient, "check_model", lambda *a, **kw: {"id": "gemma"})
    monkeypatch.setattr(launch.os, "getpgid", lambda pid: pid)
    monkeypatch.setattr(launch.os, "killpg", lambda *args: events.append("stop"))
    with pytest.raises(RuntimeError, match="submission"):
        with launch.local_server(str(weights), "http://localhost:8000/v1", "gemma", tmp_path / "logs"):
            raise RuntimeError("submission failed")
    assert events == ["start", "stop", "wait"]


def test_external_server_path_does_not_launch_process(tmp_path, monkeypatch):
    from src.plan import launch

    monkeypatch.setattr(launch.subprocess, "Popen", lambda *a, **kw: pytest.fail("external endpoint already manages serving"))
    with launch.local_server(None, "http://localhost:8000/v1", "gemma", tmp_path):
        pass


def test_remote_model_settings_pin_served_alias_to_resolved_revisions(monkeypatch):
    from types import SimpleNamespace
    import huggingface_hub
    from src.plan.launch import pinned_model_settings

    calls = []

    def info(model, revision):
        calls.append((model, revision))
        return SimpleNamespace(sha={"main": "a" * 40, "token-v2": "b" * 40}[revision])

    monkeypatch.setattr(huggingface_hub, "HfApi", lambda: SimpleNamespace(model_info=info))
    first = pinned_model_settings("owner/model")
    other = pinned_model_settings("owner/model", tokenizer_revision="token-v2")
    assert first["revision"] == first["tokenizer_revision"] == "a" * 40
    assert other["revision"] == "a" * 40 and other["tokenizer_revision"] == "b" * 40
    assert first["alias"] != other["alias"]
    assert all(model == "owner/model" for model, _ in calls)


def test_local_model_settings_need_no_repository_resolution(tmp_path, monkeypatch):
    import huggingface_hub
    from src.plan.launch import pinned_model_settings

    monkeypatch.setattr(huggingface_hub, "HfApi", lambda: pytest.fail("local weights need no network"))
    settings = pinned_model_settings(str(tmp_path))
    assert settings["root"] == str(tmp_path)
    assert settings["revision"] is None


def test_owned_server_rejects_an_already_listening_endpoint(tmp_path, monkeypatch):
    import socket
    from src.plan import launch

    monkeypatch.setattr(launch.subprocess, "Popen", lambda *a, **kw: pytest.fail("must not start on occupied port"))
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        with pytest.raises(RuntimeError, match="already"):
            with launch.local_server(str(tmp_path), f"http://127.0.0.1:{port}/v1", "gemma", tmp_path / "logs"):
                pytest.fail("existing service is not owned by this launcher")
