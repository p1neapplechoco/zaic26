"""Research-only, single-generation intent-prefix adapter for frozen V45.

JSONL audit rows contain question_id, mode, request {messages, kwargs}, the
untouched reply, declaration, protocol_errors, plan_sha256, usage and call_error.
Hashes use canonical UTF-8 JSON (sorted keys, compact separators). Declarations
are hypotheses: the unchanged frozen pipeline still validates every plan.
"""
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import threading
import time


_AUDIT_LOCK = threading.Lock()
_FIELDS = ("measure", "output", "grain", "grouping", "target_period", "comparison_period")
_OUTPUTS = ("number", "percent", "string", "list", "boolean", "date", "table", "unanswerable", "unknown")
_INSTRUCTION = (
    "For this response, return one JSON object with request first, then plan, in ONE generation. "
    "Before constructing the plan, give concise decision annotations in request's six fields: "
    "measure=exact DSL measure code; output=requested output type; "
    "grain=aggregate/count_groups/rank_entities/compare_periods/list_values/lookup/unknown; "
    "grouping=exact DSL grouping code (e.g. day or item); "
    "target_period/comparison_period=inclusive ISO YYYY-MM-DD..YYYY-MM-DD. "
    "Use null for inapplicable or unknown text fields and unknown for an unknown output type. "
    "These are decisions, not reasoning. All existing DSL, source, example and repair instructions "
    "apply to the nested plan. Do not add prose or a second response."
)


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _hash(value):
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _nest_refs(value):
    """Relocate document-local JSON pointers when the schema moves below plan."""
    if isinstance(value, dict):
        for key, child in value.items():
            if key in {"$ref", "$dynamicRef"} and isinstance(child, str) and (child == "#" or child.startswith("#/")):
                value[key] = "#/properties/plan" + child[1:]
            else:
                _nest_refs(child)
    elif isinstance(value, list):
        for child in value:
            _nest_refs(child)


def _wrap(messages, kwargs):
    messages, kwargs = deepcopy(messages), deepcopy(kwargs)
    response_format = kwargs.get("response_format") or {}
    if response_format.get("type") != "json_schema" or "schema" not in response_format.get("json_schema", {}):
        raise ValueError("declaration protocol requires the original json_schema response_format")
    plan = response_format["json_schema"]["schema"]
    _nest_refs(plan)
    properties = {field: {"type": ["string", "null"]} for field in _FIELDS}
    properties["output"] = {"type": "string", "enum": list(_OUTPUTS)}
    response_format["json_schema"]["schema"] = {
        "type": "object", "properties": {
            "request": {"type": "object", "properties": properties,
                        "required": list(_FIELDS), "additionalProperties": False},
            "plan": plan}, "required": ["request", "plan"], "additionalProperties": False}
    if messages and messages[0].get("role") == "system":
        messages[0]["content"] += "\n\n" + _INSTRUCTION
    else:
        messages.insert(0, {"role": "system", "content": _INSTRUCTION})
    return messages, kwargs


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _envelope(content):
    envelope = json.loads(content, object_pairs_hook=_unique_object)
    if not isinstance(envelope, dict) or set(envelope) != {"request", "plan"}:
        raise ValueError("expected exactly request and plan")
    if list(envelope) != ["request", "plan"]:
        raise ValueError("request must precede plan in the actual reply")
    declaration, plan = envelope["request"], envelope["plan"]
    if not isinstance(declaration, dict) or set(declaration) != set(_FIELDS):
        raise ValueError("request must contain exactly the six declaration fields")
    if declaration["output"] not in _OUTPUTS:
        raise ValueError("unknown declaration output enum")
    if any(value is not None and not isinstance(value, str) for field, value in declaration.items() if field != "output"):
        raise ValueError("declaration text fields must be strings or null")
    if not isinstance(plan, dict):
        raise ValueError("nested plan must be an object")
    return declaration, plan


class ProtocolClient:
    def __init__(self, client, audit_path: Path, mode="base"):
        if mode not in {"base", "declaration"}:
            raise ValueError("mode must be base or declaration")
        self.client, self.audit_path, self.mode = client, Path(audit_path), mode
        self._scope = threading.local()

    @contextmanager
    def question(self, qid):
        previous = getattr(self._scope, "question_id", None)
        self._scope.question_id = qid
        try:
            yield self
        finally:
            self._scope.question_id = previous

    def _audit(self, record):
        line = _json(record) + "\n"
        with _AUDIT_LOCK:
            self.audit_path.parent.mkdir(parents=True, exist_ok=True)
            with self.audit_path.open("a", encoding="utf-8") as stream:
                stream.write(line)

    def chat(self, messages, **kwargs):
        if self.mode == "declaration":
            messages, kwargs = _wrap(messages, kwargs)
        record = {"question_id": getattr(self._scope, "question_id", None), "mode": self.mode,
                  "started_ns": time.time_ns(), "request": deepcopy({"messages": messages, "kwargs": kwargs}),
                  "reply": None, "declaration": None, "protocol_errors": [], "plan_sha256": None,
                  "usage": {}, "call_error": None}
        try:
            reply = self.client.chat(messages, **kwargs)
        except Exception as error:
            record["call_error"] = f"{type(error).__name__}: {error}"
            self._audit(record)
            raise
        record["reply"] = deepcopy(reply)
        record["usage"] = {key: deepcopy(value) for key, value in reply.items()
                           if "token" in key or "usage" in key or key in {"latency_s", "request_id", "finish_reason"}}
        if self.mode == "declaration":
            reply = deepcopy(reply)
            if reply.get("finish_reason") == "length":
                record["protocol_errors"].append("cutoff")
            try:
                declaration, plan = _envelope(reply["content"])
                record["declaration"], record["plan_sha256"] = declaration, _hash(plan)
                reply["content"] = _json(plan)
            except (ValueError, TypeError, KeyError) as error:
                record["protocol_errors"].append(f"invalid_envelope: {error}")
                # A bare valid plan must never bypass the treatment or frozen parse repairs.
                reply["content"] = ""
        else:
            try:
                plan = json.loads(reply["content"])
                if isinstance(plan, dict):
                    record["plan_sha256"] = _hash(plan)
            except (ValueError, TypeError, KeyError):
                pass
        self._audit(record)
        return reply

    def context_budget(self, *args, **kwargs):
        return self.client.context_budget(*args, **kwargs)

    def check_model(self, *args, **kwargs):
        return self.client.check_model(*args, **kwargs)
