"""Offline checks for the research protocol; never contact a model server."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import threading

from jsonschema import Draft202012Validator
import pytest


def load_protocol():
    path = Path(__file__).with_name("protocol.py")
    if not path.exists():
        pytest.fail("the protocol adapter has not been implemented")
    spec = importlib.util.spec_from_file_location("intent_protocol", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.ProtocolClient


REQUEST = {"measure": "revenue", "output": "number", "grain": None,
           "grouping": None, "target_period": "this month", "comparison_period": None}
PLAN = {"type": "number", "measure": "revenue"}
SCHEMA = {"$defs": {"plan": {"anyOf": [
    {"type": "object", "properties": {"type": {"const": "number"}, "measure": {"type": "string"}},
     "required": ["type", "measure"], "additionalProperties": False},
    {"type": "array", "items": {"$ref": "#/$defs/plan"}},
]}}, "$ref": "#/$defs/plan"}


def response(content, **extras):
    return {"content": content, "raw_content": "raw: " + content, "reasoning": "thought",
            "finish_reason": "stop", "prompt_tokens": 41, "completion_tokens": 23,
            "reasoning_tokens": 7, "latency_s": .5, "request_id": "fake-17",
            "usage": {"total_tokens": 64, "completion_tokens_details": {"reasoning_tokens": 7}},
            **extras}


class FakeClient:
    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def chat(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        return self.reply

    def context_budget(self, *args, **kwargs):
        return {"args": args, "kwargs": kwargs}

    def check_model(self, *args, **kwargs):
        return {"args": args, "kwargs": kwargs}


def setup_client(tmp_path, mode="declaration", content=None, **extras):
    reply = response(content if content is not None else json.dumps({"request": REQUEST, "plan": PLAN}), **extras)
    fake = FakeClient(reply)
    audit = tmp_path / "audit.jsonl"
    return load_protocol()(fake, audit, mode=mode), fake, audit


def inputs():
    return [{"role": "system", "content": "Use DSL and examples."}, {"role": "user", "content": "Revenue?"}], {
        "response_format": {"type": "json_schema", "json_schema": {"name": "plan_v4", "schema": deepcopy(SCHEMA)}},
        "seed": 7, "temperature": .2, "thinking": True, "max_tokens": 4096}


def test_base_keeps_request_and_reply_exact_and_audits_usage(tmp_path):
    client, fake, audit = setup_client(tmp_path, "base", json.dumps(PLAN))
    messages, kwargs = inputs()
    with client.question("base-q"):
        reply = client.chat(messages, **kwargs)
    assert reply is fake.reply
    assert fake.calls[0][0] is messages
    assert fake.calls[0][1]["response_format"] is kwargs["response_format"]
    assert fake.calls[0][1] == kwargs
    record = json.loads(audit.read_text())
    assert record["question_id"] == "base-q" and record["mode"] == "base"
    assert record["request"] == {"messages": messages, "kwargs": kwargs}
    assert record["reply"] == reply
    assert record["usage"]["usage"]["completion_tokens_details"]["reasoning_tokens"] == 7
    assert record["protocol_errors"] == [] and len(record["plan_sha256"]) == 64


def test_declaration_copies_schema_and_unwraps_without_losing_telemetry(tmp_path):
    client, fake, audit = setup_client(tmp_path)
    messages, kwargs = inputs()
    original = deepcopy((messages, kwargs, fake.reply))
    reply = client.chat(messages, **kwargs)
    assert (messages, kwargs, fake.reply) == original
    actual_messages, actual_kwargs = fake.calls[0]
    assert actual_messages is not messages and actual_kwargs["response_format"] is not kwargs["response_format"]
    assert json.loads(reply["content"]) == PLAN
    assert {k: v for k, v in reply.items() if k != "content"} == {k: v for k, v in fake.reply.items() if k != "content"}
    actual_messages[0]["content"] = "mutated by backend"
    actual_kwargs["response_format"]["json_schema"]["schema"]["properties"]["request"]["required"].clear()
    assert (messages, kwargs, fake.reply) == original
    record = json.loads(audit.read_text())
    assert record["request"]["kwargs"]["seed"] == 7 and record["declaration"] == REQUEST
    assert record["reply"] == fake.reply and record["protocol_errors"] == []
    assert len(record["plan_sha256"]) == 64


def test_nested_original_refs_remain_valid_and_declaration_is_shape_only(tmp_path):
    client, fake, _ = setup_client(tmp_path)
    messages, kwargs = inputs()
    client.chat(messages, **kwargs)
    schema = fake.calls[0][1]["response_format"]["json_schema"]["schema"]
    validator = Draft202012Validator(schema)
    assert validator.is_valid({"request": REQUEST, "plan": [PLAN, [PLAN]]})
    assert not validator.is_valid({"request": REQUEST, "plan": {"type": "number"}})
    assert not validator.is_valid({"request": {**REQUEST, "output": "sql"}, "plan": PLAN})
    assert not validator.is_valid({"request": {"output": "number"}, "plan": PLAN})
    # A semantically inconsistent declaration is still only a model hypothesis.
    fake.reply = response(json.dumps({"request": {**REQUEST, "measure": "qty"}, "plan": PLAN}))
    assert json.loads(client.chat(messages, **kwargs)["content"]) == PLAN


def test_prompt_uses_machine_comparable_decisions_in_one_generation(tmp_path):
    client, fake, _ = setup_client(tmp_path)
    messages, kwargs = inputs()
    client.chat(messages, **kwargs)
    assert len(fake.calls) == 1
    sent, options = fake.calls[0]
    instruction = sent[0]["content"]
    for required in ("request first, then plan", "exact DSL measure code", "exact DSL grouping code",
                     "aggregate/count_groups/rank_entities/compare_periods/list_values/lookup/unknown",
                     "inclusive ISO YYYY-MM-DD..YYYY-MM-DD", "nested plan"):
        assert required in instruction
    assert {k: v for k, v in options.items() if k != "response_format"} == {
        "seed": 7, "temperature": .2, "thinking": True, "max_tokens": 4096}


@pytest.mark.parametrize("content", [json.dumps(PLAN), "{", json.dumps({"request": REQUEST, "plan": PLAN, "extra": 1}),
    json.dumps({"request": {"output": "number"}, "plan": PLAN}),
    json.dumps({"request": {**REQUEST, "output": "sql"}, "plan": PLAN}),
    json.dumps({"request": REQUEST, "plan": []}),
    '{"request":' + json.dumps(REQUEST) + ',"plan":{},"plan":' + json.dumps(PLAN) + '}'])
def test_corrupt_envelope_cannot_bypass_pipeline_parsing(tmp_path, content):
    client, _, audit = setup_client(tmp_path, content=content)
    messages, kwargs = inputs()
    reply = client.chat(messages, **kwargs)
    with pytest.raises(json.JSONDecodeError):
        json.loads(reply["content"])
    record = json.loads(audit.read_text())
    assert record["protocol_errors"] and record["plan_sha256"] is None


def test_plan_first_envelope_is_rejected_as_posthoc_declaration(tmp_path):
    content = json.dumps({"plan": PLAN, "request": REQUEST})
    client, _, audit = setup_client(tmp_path, content=content)
    messages, kwargs = inputs()
    reply = client.chat(messages, **kwargs)
    with pytest.raises(json.JSONDecodeError):
        json.loads(reply["content"])
    record = json.loads(audit.read_text())
    assert record["protocol_errors"] and record["plan_sha256"] is None
    assert record["reply"]["content"] == content


def test_cutoff_keeps_real_finish_reason_and_raw_reply(tmp_path):
    client, fake, audit = setup_client(tmp_path, content='{"request":', finish_reason="length")
    messages, kwargs = inputs()
    reply = client.chat(messages, **kwargs)
    assert reply["finish_reason"] == "length" and reply["completion_tokens"] == 23
    record = json.loads(audit.read_text())
    assert record["reply"] == fake.reply and "cutoff" in record["protocol_errors"]


def test_question_scope_is_thread_local_nested_and_restored(tmp_path):
    client, _, audit = setup_client(tmp_path)
    barrier = threading.Barrier(4)
    messages, kwargs = inputs()
    def work(index):
        with client.question(f"q{index}"):
            barrier.wait()
            client.chat(messages, **kwargs)
            with client.question(f"nested{index}"):
                client.chat(messages, **kwargs)
            client.chat(messages, **kwargs)
        client.chat(messages, **kwargs)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(work, range(4)))
    records = [json.loads(line) for line in audit.read_text().splitlines()]
    assert len(records) == 16
    for index in range(4):
        assert sum(r["question_id"] == f"q{index}" for r in records) == 2
        assert sum(r["question_id"] == f"nested{index}" for r in records) == 1
    assert sum(r["question_id"] is None for r in records) == 4
    assert client.context_budget(messages, 4096, thinking=True)["args"] == (messages, 4096)
    assert client.check_model(expected_root="frozen")["kwargs"] == {"expected_root": "frozen"}


def test_failed_actual_call_is_audited_and_reraised(tmp_path):
    client, fake, audit = setup_client(tmp_path)
    def fail(*args, **kwargs):
        raise RuntimeError("endpoint down")
    fake.chat = fail
    messages, kwargs = inputs()
    with pytest.raises(RuntimeError, match="endpoint down"):
        client.chat(messages, **kwargs)
    record = json.loads(audit.read_text())
    assert record["reply"] is None and "endpoint down" in record["call_error"]
    assert record["request"]["kwargs"]["seed"] == 7
