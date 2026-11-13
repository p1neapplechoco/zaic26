"""Minimal OpenAI-compatible chat client for a vLLM server (Gemma 4, thinking switchable per request)."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Dict, List, Optional

from openai import OpenAI

_THOUGHT_RE = re.compile(r"<\|channel\>thought.*?<channel\|>|<think>.*?</think>", re.S)
_SPECIAL_RE = re.compile(r"<\|[^<>\s]*>|<[^<>\s|]*\|>")


def strip_reasoning(text: str) -> str:
    return _SPECIAL_RE.sub("", _THOUGHT_RE.sub("", text or "")).strip()


class LLMClient:
    def __init__(
        self, base_url: str, model: str, api_key: str = "EMPTY", timeout: float = 600
    ):
        self.model = model
        self.client = OpenAI(
            base_url=base_url, api_key=api_key, timeout=timeout, max_retries=2
        )

    def chat(
        self,
        messages: List[Dict],
        temperature: float = 0.0,
        max_tokens: int = 1024,
        thinking: bool = False,
        seed: Optional[int] = None,
        stop: Optional[List[str]] = None,
        response_format: Optional[Dict] = None,
        thinking_token_budget: Optional[int] = None,
    ) -> Dict:
        extra = {
            "chat_template_kwargs": {"enable_thinking": thinking},
            "top_k": 64 if temperature > 0 else -1,
        }
        if thinking:
            # The gemma4 reasoning parser needs the channel delimiters, which are special tokens.
            extra["skip_special_tokens"] = False
        if thinking_token_budget is not None:
            if (type(thinking_token_budget) is not int or thinking_token_budget < 0 or thinking is not True
                    or type(max_tokens) is not int or thinking_token_budget >= max_tokens):
                raise ValueError("thinking_token_budget requires thinking=True and an integer between zero and max_tokens-1")
            extra["thinking_token_budget"] = thinking_token_budget
        options = {"response_format": response_format} if response_format is not None else {}
        t0 = time.time()
        resp = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=temperature,
            top_p=0.95 if temperature > 0 else 1.0,
            max_tokens=max_tokens,
            seed=seed,
            stop=stop,
            extra_body=extra,
            **options,
        )
        msg = resp.choices[0].message
        raw = msg.content or ""
        reasoning = (
            getattr(msg, "reasoning", None)
            or getattr(msg, "reasoning_content", None)
            or ""
        )
        usage = resp.usage
        details = getattr(usage, "completion_tokens_details", None)
        return {
            "content": strip_reasoning(raw),
            "raw_content": raw,
            "reasoning": reasoning,
            "finish_reason": resp.choices[0].finish_reason,
            "prompt_tokens": usage.prompt_tokens if usage else None,
            "completion_tokens": usage.completion_tokens if usage else None,
            "latency_s": round(time.time() - t0, 3),
            "reasoning_tokens": getattr(details, "reasoning_tokens", None),
            "request_id": getattr(resp, "id", None),
        }

    def context_budget(self, messages: List[Dict], max_tokens: int, thinking: bool = False, *,
                       request_timeout: Optional[float] = None) -> Dict:
        """Count the served chat template, including the generation prefix, without inference."""
        from urllib.parse import urlsplit, urlunsplit

        base = urlsplit(str(self.client.base_url))
        # vLLM serves /tokenize alongside /v1, including deployments under a URL prefix.
        prefix = base.path.rstrip("/").removesuffix("/v1")
        endpoint = urlunsplit((base.scheme, base.netloc, prefix + "/tokenize", "", ""))
        counter = self.client
        if request_timeout is not None:
            if type(request_timeout) not in (int, float) or request_timeout != 2:
                raise ValueError("invalid tokenizer timeout")
            counter = counter.with_options(timeout=2.0, max_retries=0)
        result = counter.post(endpoint, cast_to=dict, body={
            "model": self.model, "messages": messages, "add_generation_prompt": True,
            "add_special_tokens": False, "chat_template_kwargs": {"enable_thinking": thinking},
        })
        count, context = result["count"], result["max_model_len"]
        if request_timeout is not None and (type(count) is not int or type(context) is not int):
            raise ValueError("invalid tokenizer context budget")
        if not isinstance(count, int) or not isinstance(context, int) or count < 0 or context <= 0:
            raise ValueError("invalid tokenizer context budget")
        return {"input_tokens": count, "max_model_len": context,
                "max_tokens": min(max_tokens, max(0, context - count))}

    def check_model(self, expected_root: Optional[str] = None) -> Dict:
        """Fail before a batch if its model alias is unavailable or serves a different artifact."""
        models = self.client.with_options(timeout=10, max_retries=0).models.list().data
        match = next((m for m in models if m.id == self.model), None)
        if match is None:
            raise RuntimeError(f"model {self.model!r} is not served by this endpoint")
        root = getattr(match, "root", None)
        same_path = bool(expected_root and root and Path(expected_root).is_dir()
                         and Path(root).is_dir() and Path(root).resolve() == Path(expected_root).resolve())
        if expected_root and root != expected_root and match.id != expected_root and not same_path:
            raise RuntimeError(f"model {self.model!r} serves {root!r}, expected {expected_root!r}")
        return {"id": match.id, "root": root, "parent": getattr(match, "parent", None)}
