"""Independent CPU checks of the exact objective and prompt channel boundary."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import os

os.environ['CUDA_VISIBLE_DEVICES'] = ''
os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['TRANSFORMERS_OFFLINE'] = '1'

import pytest


@pytest.fixture(scope='module')
def setup():
    path = Path(__file__).resolve().parents[1] / 'pilot_runner/runner.py'
    spec = importlib.util.spec_from_file_location('sft_review_runner', path)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    import torch
    from transformers import AutoTokenizer
    torch.set_num_threads(2)
    tokenizer = AutoTokenizer.from_pretrained(runner.TOKENIZER, local_files_only=True)
    return runner, tokenizer


def full_loss(model, row):
    import torch
    import torch.nn.functional as F
    tokens = torch.tensor([row['input_ids']], dtype=torch.long)
    output = model(input_ids=tokens, attention_mask=torch.ones_like(tokens), use_cache=False)
    labels = torch.tensor(row['labels'], dtype=torch.long)[1:]
    return F.cross_entropy(output.logits[0, :-1].float(), labels, ignore_index=-100)


def trainable_gradients(model):
    return {name: p.grad.detach().clone() for name, p in model.named_parameters()
            if p.requires_grad and p.grad is not None}


def test_selective_objective_and_gradients_equal_full_causal_loss(setup):
    import torch
    runner, tokenizer = setup
    model = runner.tiny_model().eval()
    row = runner.synthetic_row(tokenizer, 0, 'train')
    selective = runner.masked_loss(model, row)
    selective.backward()
    expected = trainable_gradients(model)
    model.zero_grad(set_to_none=True)
    ordinary = full_loss(model, row)
    ordinary.backward()
    actual = trainable_gradients(model)
    torch.testing.assert_close(selective, ordinary, rtol=1e-6, atol=1e-6)
    assert expected.keys() == actual.keys()
    for name in expected:
        torch.testing.assert_close(expected[name], actual[name], rtol=2e-5, atol=2e-7)
    assert all(p.grad is None for p in model.parameters() if not p.requires_grad)


def test_partial_group_update_equals_full_objective_example_mean(setup):
    import torch
    runner, tokenizer = setup
    rows = [runner.synthetic_row(tokenizer, i, 'train') for i in range(3)]
    actual, expected = runner.tiny_model(), runner.tiny_model()
    opt_actual = torch.optim.SGD((p for p in actual.parameters() if p.requires_grad), lr=.02)
    opt_expected = torch.optim.SGD((p for p in expected.parameters() if p.requires_grad), lr=.02)
    report = runner.train_epoch(actual, opt_actual, rows, accumulation=8, seed=17, clip=None)
    opt_expected.zero_grad(set_to_none=True)
    for row in rows:
        (full_loss(expected, row) / len(rows)).backward()
    opt_expected.step()
    assert report['group_sizes'] == [3] and report['optimizer_steps'] == 1
    for left, right in zip(actual.parameters(), expected.parameters()):
        torch.testing.assert_close(left, right, rtol=2e-5, atol=2e-7)


def test_thinking_true_does_not_force_a_thought_channel(setup):
    runner, tokenizer = setup
    row = runner.synthetic_row(tokenizer, 0, 'train')
    prefix = tokenizer.apply_chat_template(row['messages'], tokenize=False,
        add_generation_prompt=True, enable_thinking=True)
    assert prefix.endswith('<|turn>model\n')
    assert '<|channel>thought' not in prefix
    start = row['loss_positions'][0]
    continuation = tokenizer.decode(row['input_ids'][start:])
    assert continuation == row['target_json'] + '<turn|>'
    assert all(x == -100 for x in row['labels'][:start])


def test_changed_forced_thought_prefix_cannot_reuse_json_only_tokens(setup):
    runner, tokenizer = setup
    row = runner.synthetic_row(tokenizer, 0, 'train')
    alternate = tokenizer.apply_chat_template(row['messages'], tokenize=True,
        add_generation_prompt=True, enable_thinking=False)
    assert list(alternate) != row['input_ids'][:row['loss_positions'][0]]


def native_gemma_methods():
    """Execute only pure methods extracted unchanged from the captured installation."""
    import ast
    from enum import Enum
    from types import SimpleNamespace
    from typing import Sequence
    base = Path(__file__).parent / 'native-vllm033-parser'
    import hashlib, json
    pins = json.loads((base / 'CAPTURE.json').read_text())
    for name, pin in pins['files'].items():
        assert hashlib.sha256((base / name).read_bytes()).hexdigest() == pin
    path = base / 'parser/gemma4.py'
    tree = ast.parse(path.read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'Gemma4Parser')
    selected = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in
                {'_prompt_ends_in_open_reasoning', 'adjust_initial_state_from_prompt', '_preprocess_feed'}]
    assert len(selected) == 3
    class State(Enum):
        CONTENT = 'content'
        REASONING = 'reasoning'
    namespace = dict(Sequence=Sequence, ParserState=State, CHANNEL_START='<|channel>',
                     CHANNEL_END='<channel|>', _GEMMA4_THOUGHT_PREFIX='thought\n',
                     _GEMMA4_THOUGHT_TOKEN='thought')
    for node in selected:
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), namespace)
    model = type('CapturedGemmaMethods', (), {node.name: namespace[node.name] for node in selected})()
    model._engine = SimpleNamespace(state=State.CONTENT)
    def reset(*, initial_state):
        model._engine.state = initial_state
    model._engine.reset = reset
    model._is_first_feed = True
    model._streaming_initialized = False
    return model, State


def test_actual_vllm_methods_keep_direct_json_in_content(setup):
    _, tokenizer = setup
    model, state = native_gemma_methods()
    vocab = tokenizer.get_vocab()
    model._reasoning_start_token_id = vocab['<|channel>']
    model._reasoning_end_token_id = vocab['<channel|>']
    model._tool_call_token_id = vocab['<|tool_call>']
    model._new_turn_token_id = vocab['<|turn>']
    model._tool_response_token_id = vocab['<|tool_response>']
    tokens = tokenizer.apply_chat_template([{'role': 'user', 'content': 'hello'}],
        tokenize=True, add_generation_prompt=True, enable_thinking=True)
    tokens = list(tokens['input_ids']) if hasattr(tokens, 'keys') else list(tokens)
    assert not model._prompt_ends_in_open_reasoning(tokens)
    model.adjust_initial_state_from_prompt(tokens)
    assert model._engine.state == state.CONTENT
    text = '{"type":"number","measure":"revenue"}'
    ids = tokenizer(text, add_special_tokens=False)['input_ids']
    assert model._preprocess_feed(text, ids) == (text, ids)


def test_actual_vllm_methods_detect_an_open_thought_prefix(setup):
    _, tokenizer = setup
    model, state = native_gemma_methods()
    vocab = tokenizer.get_vocab()
    for attribute, token in [('_reasoning_start_token_id', '<|channel>'),
                             ('_reasoning_end_token_id', '<channel|>'),
                             ('_tool_call_token_id', '<|tool_call>'),
                             ('_new_turn_token_id', '<|turn>'),
                             ('_tool_response_token_id', '<|tool_response>')]:
        setattr(model, attribute, vocab[token])
    tokens = tokenizer('<|turn>model\n<|channel>thought\n', add_special_tokens=False)['input_ids']
    assert model._prompt_ends_in_open_reasoning(tokens)
    model.adjust_initial_state_from_prompt(tokens)
    assert model._engine.state == state.REASONING and model._streaming_initialized


def test_actual_offline_parser_accepts_json_only_content():
    path = Path(__file__).parent / 'native-vllm033-parser/reasoning/gemma4_utils.py'
    spec = importlib.util.spec_from_file_location('captured_gemma4_utils', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    target = '{"type":"number","measure":"revenue"}'
    assert module.parse_thinking_output(target + '<turn|>') == {'thinking': None, 'answer': target}
    assert module.parse_thinking_output('<|channel>thought\nreason<channel|>' + target + '<turn|>') == {'thinking': 'reason', 'answer': target}
