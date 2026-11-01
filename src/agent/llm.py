"""Minimal OpenAI-compatible chat client for a vLLM server (Gemma 4, thinking switchable per request)."""

from __future__ import annotations

import re
import time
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
    ) -> Dict:
        extra = {
            "chat_template_kwargs": {"enable_thinking": thinking},
            "top_k": 64 if temperature > 0 else -1,
        }
        if thinking:
            # The gemma4 reasoning parser needs the channel delimiters, which are special tokens.
            extra["skip_special_tokens"] = False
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
        )
        msg = resp.choices[0].message
        raw = msg.content or ""
        reasoning = (
            getattr(msg, "reasoning", None)
            or getattr(msg, "reasoning_content", None)
            or ""
        )
        usage = resp.usage
        return {
            "content": strip_reasoning(raw),
            "raw_content": raw,
            "reasoning": reasoning,
            "finish_reason": resp.choices[0].finish_reason,
            "prompt_tokens": usage.prompt_tokens if usage else None,
            "completion_tokens": usage.completion_tokens if usage else None,
            "latency_s": round(time.time() - t0, 3),
        }
