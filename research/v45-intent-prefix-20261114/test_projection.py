"""Explicit count projection over fictional rows; no model or benchmark inputs."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest


HERE = Path(__file__).resolve().parent
FROZEN = Path('/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45')


def load_projection():
    path = HERE / 'projection.py'
    if not path.exists():
        pytest.fail('explicit projection compiler is not implemented')
    spec = importlib.util.spec_from_file_location('intent_projection', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def native(code, tmp_path):
    prefix = f'import sys\nsys.dont_write_bytecode = True\nsys.path[:0] = {[str(FROZEN), str(HERE)]!r}\n'
    result = subprocess.run([sys.executable, '-I', '-c', prefix + code, str(tmp_path)],
                            cwd=tmp_path, capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, result.stderr + result.stdout
    return json.loads(result.stdout)


def test_count_compiles_only_projection_and_deepcopies_all_inputs():
    compiler = load_projection().compile_projection
    declaration = {'grain': 'count_groups', 'grouping': 'day', 'measure': 'revenue'}
    plan = {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'month', 'month': '2054-06'},
            'by': 'day', 'where': [{'field': 'staff', 'value': 'Example'}],
            'having': {'op': 'gte', 'value': 400000}, 'args': {'per_day': False},
            'pick': {'output': 'value', 'k': 1, 'order': 'asc'}}
    original = deepcopy((declaration, plan))
    result = compiler(declaration, plan)
    assert result == {**plan, 'pick': {'output': 'count', 'k': 1, 'order': 'asc'}}
    result['where'][0]['value'] = 'changed'
    result['period']['month'] = '2054-07'
    assert (declaration, plan) == original
    assert compiler({'grain': 'count_groups'}, {'type': 'number', 'by': 'day'})['pick'] == {'output': 'count'}


@pytest.mark.parametrize('grain', [None, 'aggregate', 'rank_entities', 'compare_periods', 'unknown'])
def test_other_operations_are_unchanged_independent_copies(grain):
    plan = {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'month', 'month': '2054-06'}}
    output = load_projection().compile_projection({'grain': grain}, plan)
    assert output == plan and output is not plan and output['period'] is not plan['period']


@pytest.mark.parametrize('plan', [None, [], {'type': 'percent', 'by': 'day'}, {'type': 'number'},
    {'type': 'number', 'by': ''}, {'type': 'number', 'by': '  '}, {'type': 'number', 'by': []},
    {'type': 'number', 'by': 'day', 'items': []}, {'type': 'number', 'by': 'day', 'compare': {}},
    {'type': 'number', 'by': 'day', 'pick': None}, {'type': 'number', 'by': 'day', 'pick': []}])
def test_invalid_count_operation_raises_instead_of_falling_back(plan):
    with pytest.raises(ValueError):
        load_projection().compile_projection({'grain': 'count_groups'}, plan)


def test_frozen_executor_counts_raw_authored_groups_and_preserves_all_controls(tmp_path):
    load_projection()
    report = native('''
import json
from copy import deepcopy
from pathlib import Path
import cases
from projection import compile_projection
from src.plan.submit import prepare
from src.plan.semantic import load_semantic
from src.plan.names import NameIndex
from src.plan.engine import evaluate

root = Path(sys.argv[1])
policy = root / 'fictional-rules.md'
policy.write_text('Fictional unit-test retail rules: completed sales only; group by sold date.\\n')
worlds = cases._worlds()
for world in worlds:
    world['cases'] = cases._cases(world)
split, work = root / 'split', root / 'work'
cases._write_split(split, worlds, policy)
dbs, errors = prepare(split, [w['id'] for w in worlds], work, llm=None)
assert not errors, errors
results, controls = {}, 0
for world in worlds:
    sem = load_semantic(work / 'sem', world['id'])
    names = NameIndex.from_semantic(sem)
    for case in world['cases']:
        declaration = case['intended_declaration']
        original = deepcopy(case['correct_plan'])
        if declaration['grain'] == 'count_groups':
            original.pop('pick', None)
        plan = compile_projection(declaration, original)
        expected, witnesses = cases._reference(case, world['sales'])
        actual = evaluate(plan, sem, names, case['as_of_date'], None)
        assert actual == expected, (case['id'], actual, expected)
        if declaration['grain'] == 'count_groups':
            assert plan['pick'] == {'output': 'count'}
            results[case['id']] = actual['answer']
            # Count is after having and before k: k=1 cannot limit two qualifying groups.
            plan['pick'].update(k=1, order='asc')
            assert evaluate(plan, sem, names, case['as_of_date'], None) == expected
        else:
            assert plan == original
            controls += 1
assert evaluate({'type': 'number', 'measure': 'revenue', 'by': 'day',
                 'period': {'kind': 'month', 'month': '2056-06'}}, sem, names, '2056-06-30', None)['answer'] == 400000
assert all(Path(m.__file__).resolve().is_relative_to(Path(sys.path[0]))
           for name, m in sys.modules.items() if name.startswith('src.') and getattr(m, '__file__', None))
print(json.dumps({'counts': results, 'controls': controls, 'cases': sum(len(w['cases']) for w in worlds)}))
''', tmp_path)
    assert report == {'counts': {'groups_days_at_least': 2, 'groups_days_strict': 1,
        'groups_repeat_customers': 2, 'groups_quantity_items': 1,
        'groups_revenue_items': 2, 'groups_revenue_customers': 2}, 'controls': 18, 'cases': 24}


def test_composed_client_preserves_original_calls_and_records_every_projection(tmp_path):
    load_projection()
    report = native('''
from copy import deepcopy
import json
from pathlib import Path
from projection import CompiledProjectionClient

root = Path(sys.argv[1])
declaration = {'measure': 'revenue', 'output': 'number', 'grain': 'count_groups',
               'grouping': 'day', 'target_period': '2054-06-01..2054-06-30', 'comparison_period': None}
plan = {'type': 'number', 'measure': 'revenue', 'by': 'day',
        'period': {'kind': 'month', 'month': '2054-06'}, 'having': {'op': 'gte', 'value': 400000}}
content = json.dumps({'request': declaration, 'plan': plan})
class Fake:
    def __init__(self):
        self.reply = {'content': content, 'raw_content': '<think>private</think>' + content,
                      'finish_reason': 'stop', 'prompt_tokens': 12, 'completion_tokens': 34,
                      'reasoning_tokens': 9, 'latency_s': .2, 'request_id': 'test-request',
                      'usage': {'total_tokens': 46}}
        self.error = None
    def chat(self, messages, **kwargs):
        if self.error:
            raise self.error
        return self.reply
    def check_model(self, **kwargs):
        return kwargs
    def context_budget(self, *args, **kwargs):
        return args, kwargs
fake = Fake()
client = CompiledProjectionClient(fake, root / 'declaration' / 'calls.jsonl', mode='declaration')
messages = [{'role': 'system', 'content': 'Existing DSL'}]
options = {'seed': 19, 'response_format': {'type': 'json_schema', 'json_schema': {'name': 'plan', 'schema': {'type': 'object'}}}}
original = deepcopy(fake.reply)
with client.question('scope'):
    reply = client.chat(messages, **options)
assert json.loads(reply['content']) == {**plan, 'pick': {'output': 'count'}}
assert {k: v for k, v in reply.items() if k != 'content'} == {k: v for k, v in original.items() if k != 'content'}
assert fake.reply == original
assert client.check_model(expected_root='frozen') == {'expected_root': 'frozen'}
assert client.context_budget(messages, 4096, thinking=True) == ((messages, 4096), {'thinking': True})
# Cutoffs are untouched even if the envelope itself is valid.
fake.reply = {**original, 'finish_reason': 'length'}
assert client.chat(messages, **options)['finish_reason'] == 'length'
# Invalid explicit count operations must not execute the uncompiled maximum.
invalid = json.dumps({'request': declaration, 'plan': {**plan, 'type': 'percent'}})
fake.reply = {**original, 'content': invalid, 'raw_content': invalid}
assert client.chat(messages, **options)['content'] == ''
# A valid normalized content cannot hide a plan-first original raw envelope.
fake.reply = {**original, 'raw_content': json.dumps({'plan': plan, 'request': declaration})}
assert client.chat(messages, **options)['content'] == ''
fake.error = RuntimeError('offline transport')
try:
    client.chat(messages, **options)
except RuntimeError:
    pass
else:
    raise AssertionError('transport failure swallowed')
rows = [json.loads(line) for line in (root / 'declaration' / 'projection-calls.jsonl').read_text().splitlines()]
calls = [json.loads(line) for line in (root / 'declaration' / 'calls.jsonl').read_text().splitlines()]
assert len(rows) == len(calls) == 5
assert rows[0]['question_id'] == 'scope' and rows[0]['seed'] == 19
assert rows[0]['request_id'] == 'test-request' and rows[0]['compiled']
assert rows[0]['input_plan'] == plan and rows[0]['output_plan'] == {**plan, 'pick': {'output': 'count'}}
assert rows[0]['declaration'] == declaration and rows[0]['error'] is None
assert calls[0]['reply'] == original and calls[0]['declaration'] == declaration
assert not rows[1]['compiled'] and rows[1]['error'] == 'cutoff'
assert all(row['error'] for row in rows[2:])
fake.error = None
fake.reply = original
base = CompiledProjectionClient(fake, root / 'base' / 'calls.jsonl', mode='base')
assert base.chat(messages, seed=19) is fake.reply
assert not json.loads((root / 'base' / 'projection-calls.jsonl').read_text())['compiled']
print(json.dumps({'projection_calls': len(rows), 'original_calls': len(calls), 'base_unchanged': True}))
''', tmp_path)
    assert report == {'projection_calls': 5, 'original_calls': 5, 'base_unchanged': True}
