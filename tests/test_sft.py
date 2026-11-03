"""Self-training plumbing: trajectory extraction, assistant-only labels, LoRA train/resume/merge, calibrated gate."""

import json

import pytest

from src.agent.runner import calib_features, fit_calibrator, gate
from src.agent.sft import sft_examples, tokenize_turns

TINY = "trl-internal-testing/tiny-Qwen2ForCausalLM-2.5"
GEMMA = "google/gemma-4-12B-it"


def _record(qid, biz, correct, prompt_ref="system_x.txt", answer=7):
    msgs = [{"role": "system", "content_ref": prompt_ref}, {"role": "user", "content": "q"},
            {"role": "assistant", "content": "ACTION: final_answer\nTYPE: number\nVALUE: %d" % answer}]
    sample = {"answer": {"type": "number", "answer": answer}, "n_turns": 1, "messages": msgs, "steps": [],
              "completion_tokens": 10}
    return {"id": qid, "business_id": biz, "category": "revenue", "prediction": sample["answer"],
            "gold": {"type": "number", "answer": 7 if correct else 8, "alias": []}, "correct": 1 if correct else -1,
            "samples": [sample], "features": {"exec_failure": False, "invalid": False, "empty_result": False,
                                               "disagree": not correct, "enc_min_conf": 1.0}}


def test_sft_examples_keep_only_correct_and_restore_system(tmp_path):
    (tmp_path / "system_x.txt").write_text("SYSTEM PROMPT")
    ex = sft_examples([_record("a", "b1", True), _record("b", "b1", False)], tmp_path)
    assert [e["id"] for e in ex] == ["a"]
    assert ex[0]["messages"][0] == {"role": "system", "content": "SYSTEM PROMPT"}


def test_calibrator_learns_disagreement_and_gates():
    recs = [_record(f"q{i}", f"b{i % 3}", i % 4 != 0) for i in range(60)]
    cal = fit_calibrator(recs)
    assert len(cal["calibrator"]["weights"]) == len(calib_features(recs[0]))
    wrong = next(r for r in recs if r["correct"] == -1)
    right = next(r for r in recs if r["correct"] == 1)
    assert gate(wrong, cal)["type"] == "abstain"
    assert gate(right, cal)["type"] == "number"
    assert cal["oof_pa"] > 0


_CHAT = [{"role": "system", "content": "sys"}, {"role": "user", "content": "hello"},
         {"role": "assistant", "content": "ACTION: run_sql\n```sql\nSELECT 1\n```"},
         {"role": "user", "content": "OBSERVATION:\n1"},
         {"role": "assistant", "content": "ACTION: final_answer\nTYPE: number\nVALUE: 1"}]


def _check_turns(tok, kw):
    out = tokenize_turns(tok, _CHAT, 4096, kw)
    assert len(out) == 2
    for ex, i in zip(out, (2, 4)):
        prompt = tok.apply_chat_template(_CHAT[:i], tokenize=False, add_generation_prompt=True, **kw)
        n = ex["positions"][0]
        assert ex["positions"] == list(range(n, len(ex["input_ids"])))
        assert tok.decode(ex["input_ids"][:n]) == prompt  # exactly what vLLM renders for this turn
        labelled = tok.decode(ex["input_ids"][n:])
        assert labelled.startswith("ACTION: ") and _CHAT[i]["content"] in labelled
        assert ex["input_ids"][-1] in tok.all_special_ids  # learns to end the turn
    assert tokenize_turns(tok, _CHAT, len(out[0]["input_ids"]), kw) == out[:1]


def test_tokenize_turns_labels_whole_reply():
    transformers = pytest.importorskip("transformers")
    _check_turns(transformers.AutoTokenizer.from_pretrained(TINY), {})


def test_tokenize_turns_gemma4_empty_thought_block():
    transformers = pytest.importorskip("transformers")
    try:
        tok = transformers.AutoTokenizer.from_pretrained(GEMMA, local_files_only=True)
    except OSError:
        pytest.skip("Gemma 4 tokenizer not cached")
    kw = {"enable_thinking": False}
    assert tok.apply_chat_template(_CHAT[:2], tokenize=False, add_generation_prompt=True, **kw).endswith(
        "<|channel>thought\n<channel|>")
    _check_turns(tok, kw)


def test_lora_train_resume_merge(tmp_path):
    pytest.importorskip("peft")
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("needs a GPU")
    from src.agent.sft import merge_lora, train_lora

    ex = [{"messages": [{"role": "user", "content": f"q{i}"}, {"role": "assistant", "content": f"ACTION: final_answer {i}"}]}
          for i in range(12)]
    calls = []
    train_lora(TINY, ex[:6], tmp_path, grad_accum=2, save_every=1, max_len=512, on_checkpoint=lambda: calls.append(1))
    assert (tmp_path / "adapter" / "adapter_config.json").exists() and calls
    info = json.loads((tmp_path / "train_info.json").read_text())
    assert info["examples"] == 6
    # Simulate a timeout after the last checkpoint: the final adapter is gone, training resumes and finishes.
    import shutil

    shutil.rmtree(tmp_path / "adapter")
    logs = []
    train_lora(TINY, ex[:6], tmp_path, grad_accum=2, save_every=1, max_len=512, log=logs.append)
    assert any("resuming from micro-step" in m for m in logs)
    assert (tmp_path / "adapter" / "adapter_config.json").exists()
    merged = merge_lora(TINY, tmp_path / "adapter", tmp_path / "merged")
    assert (merged / "config.json").exists() and (merged / "tokenizer_config.json").exists()
