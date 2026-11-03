"""Self-training: correct agent trajectories -> LoRA SFT of the backbone -> merged weights for vLLM."""

from __future__ import annotations

import json
import random
import shutil
from pathlib import Path
from typing import Callable, Dict, List, Optional

from src.evaluator import score_single_prediction

# Language-model projections only; multimodal towers (if any) stay frozen.
TARGET_MODULES = r"^(?!.*(vision|audio|image)).*\.(q_proj|k_proj|v_proj|o_proj|gate_proj|up_proj|down_proj)$"


def sft_examples(records: List[Dict], prompt_dir: Path, per_question: int = 1) -> List[Dict]:
    """Chats of samples whose final answer matches gold; shortest first, system prompt restored."""
    out = []
    for rec in records:
        if "gold" not in rec:
            continue
        good = [s for s in rec["samples"] if s["answer"] and score_single_prediction(s["answer"], rec["gold"]) == 1]
        for s in sorted(good, key=lambda s: s["n_turns"])[:per_question]:
            msgs = [dict(m) for m in s["messages"]]
            ref = msgs[0].pop("content_ref", None)
            if ref:
                msgs[0]["content"] = (Path(prompt_dir) / ref).read_text(encoding="utf-8")
            out.append({"id": rec["id"], "business_id": rec["business_id"], "messages": msgs})
    return out


def _ids(tok, messages, **kw) -> List[int]:
    ids = tok.apply_chat_template(messages, tokenize=True, **kw)
    if isinstance(ids, dict) or hasattr(ids, "keys"):
        ids = ids["input_ids"]
    return list(ids)


def _turn_end(tok, kw) -> str:
    """Text the chat template writes right after an assistant reply, e.g. Gemma's `<turn|>`."""
    marker = "\u2063END\u2063"
    text = tok.apply_chat_template([{"role": "user", "content": "u"}, {"role": "assistant", "content": marker}],
                                   tokenize=False, **kw)
    return text.split(marker, 1)[1].strip()


def tokenize_turns(tok, messages: List[Dict], max_len: int, template_kwargs: Optional[Dict] = None) -> List[Dict]:
    """One example per assistant turn: the exact inference prompt, then the reply + end-of-turn (the trained part)."""
    kw = template_kwargs or {}
    end = _turn_end(tok, kw)
    out = []
    for i, m in enumerate(messages):
        if m["role"] != "assistant":
            continue
        # Gemma 4 with thinking off ends the generation prompt in an empty thought block that history turns lack.
        prompt = _ids(tok, messages[:i], add_generation_prompt=True, **kw)
        target = tok.encode(m["content"] + end, add_special_tokens=False)
        if len(prompt) + len(target) > max_len:
            break  # later turns are longer still
        out.append({"input_ids": prompt + target, "positions": list(range(len(prompt), len(prompt) + len(target)))})
    return out


def _model_class(model_id: str):
    import transformers

    cfg = transformers.AutoConfig.from_pretrained(model_id)
    for arch in cfg.architectures or []:
        if hasattr(transformers, arch):
            return getattr(transformers, arch)
    return transformers.AutoModelForCausalLM


def _loss(model, input_ids, positions):
    import torch
    import torch.nn.functional as F

    pos = torch.tensor(positions, device=input_ids.device)
    target = input_ids[0, pos]
    keep = pos - 1  # logits at t predict token t+1
    try:
        logits = model(input_ids=input_ids, logits_to_keep=keep, use_cache=False).logits[0]
    except TypeError:
        out = model(input_ids=input_ids, output_hidden_states=True, use_cache=False)
        logits = out.logits[0, keep]
    return F.cross_entropy(logits.float(), target)


def train_lora(
    model_id: str,
    examples: List[Dict],
    out_dir: Path,
    *,
    epochs: int = 1,
    lr: float = 1e-4,
    rank: int = 16,
    alpha: int = 32,
    grad_accum: int = 8,
    max_len: int = 24576,
    save_every: int = 20,
    seed: int = 42,
    template_kwargs: Optional[Dict] = None,
    on_checkpoint: Optional[Callable[[], None]] = None,
    log: Callable[[str], None] = print,
) -> Path:
    """LoRA SFT, resumable from out_dir/checkpoint. Returns the final adapter directory."""
    import torch
    from peft import LoraConfig, PeftModel, get_peft_model
    from transformers import AutoTokenizer, get_cosine_schedule_with_warmup

    out_dir = Path(out_dir)
    final = out_dir / "adapter"
    if (final / "adapter_config.json").exists():
        log(f"adapter already trained: {final}")
        return final
    ckpt = out_dir / "checkpoint"
    tok = AutoTokenizer.from_pretrained(model_id)
    turns = [tokenize_turns(tok, ex["messages"], max_len, template_kwargs) for ex in examples]
    dropped = sum(not t for t in turns)
    data = [d for t in turns for d in t]
    log(f"SFT: {len(data)} turn examples from {len(examples) - dropped} trajectories, {dropped} dropped (too long)")
    if not data:
        raise ValueError("no usable SFT examples")

    model = _model_class(model_id).from_pretrained(
        model_id, torch_dtype=torch.bfloat16, device_map={"": 0}, attn_implementation="sdpa"
    )
    model.config.use_cache = False
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model.enable_input_require_grads()
    state = None
    if (ckpt / "adapter_config.json").exists():
        model = PeftModel.from_pretrained(model, str(ckpt), is_trainable=True)
        state = torch.load(ckpt / "trainer_state.pt", weights_only=False)
        log(f"resuming from micro-step {state['micro_step']}")
    else:
        model = get_peft_model(model, LoraConfig(r=rank, lora_alpha=alpha, lora_dropout=0.05,
                                                 target_modules=TARGET_MODULES, task_type="CAUSAL_LM"))
    model.print_trainable_parameters()

    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=lr, weight_decay=0.0)
    total_micro = epochs * len(data)
    total_steps = max(1, total_micro // grad_accum)
    sched = get_cosine_schedule_with_warmup(opt, max(1, total_steps // 20), total_steps)
    start = 0
    if state:
        opt.load_state_dict(state["optimizer"])
        sched.load_state_dict(state["scheduler"])
        start = state["micro_step"]
    order = []
    for e in range(epochs):
        perm = list(range(len(data)))
        random.Random(seed + e).shuffle(perm)
        order += perm

    def save(path: Path, micro_step: int):
        path.mkdir(parents=True, exist_ok=True)
        model.save_pretrained(str(path))
        torch.save({"optimizer": opt.state_dict(), "scheduler": sched.state_dict(), "micro_step": micro_step},
                   path / "trainer_state.pt")

    model.train()
    running = 0.0
    for i in range(start, total_micro):
        ex = data[order[i]]
        ids = torch.tensor([ex["input_ids"]], device=model.device)
        loss = _loss(model, ids, ex["positions"]) / grad_accum
        loss.backward()
        running += loss.item()
        if (i + 1) % grad_accum == 0 or i + 1 == total_micro:
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            opt.step()
            sched.step()
            opt.zero_grad(set_to_none=True)
            step = (i + 1) // grad_accum
            log(f"step {step}/{total_steps} loss {running:.4f} lr {sched.get_last_lr()[0]:.2e}")
            running = 0.0
            if step % save_every == 0:
                save(ckpt, i + 1)
                if on_checkpoint:
                    on_checkpoint()
    model.save_pretrained(str(final))
    (out_dir / "train_info.json").write_text(json.dumps({
        "base_model": model_id, "examples": len(data), "trajectories": len(examples) - dropped, "dropped": dropped,
        "labels": "per_turn_inference_prompt", "epochs": epochs, "lr": lr,
        "rank": rank, "alpha": alpha, "grad_accum": grad_accum, "max_len": max_len}, indent=1))
    del model, opt
    torch.cuda.empty_cache()
    return final


def merge_lora(model_id: str, adapter_dir: Path, out_dir: Path, log: Callable[[str], None] = print) -> Path:
    """Base + adapter merged into plain weights that vLLM can serve, with the base's tokenizer/processor files."""
    import torch
    from huggingface_hub import snapshot_download
    from peft import PeftModel

    out_dir = Path(out_dir)
    if (out_dir / "config.json").exists():
        return out_dir
    model = _model_class(model_id).from_pretrained(model_id, torch_dtype=torch.bfloat16, device_map={"": 0})
    model = PeftModel.from_pretrained(model, str(adapter_dir)).merge_and_unload()
    tmp = out_dir.with_name(out_dir.name + ".tmp")
    model.save_pretrained(str(tmp), safe_serialization=True, max_shard_size="5GB")
    base = Path(model_id) if Path(model_id).exists() else Path(snapshot_download(model_id, ignore_patterns=["*.safetensors", "*.bin"]))
    for p in base.iterdir():
        if p.is_file() and not p.name.startswith(("model", "config.json", "generation_config")) and not (tmp / p.name).exists():
            shutil.copy2(p, tmp / p.name)
    del model
    torch.cuda.empty_cache()
    tmp.rename(out_dir)
    log(f"merged model saved to {out_dir}")
    return out_dir
