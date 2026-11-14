"""Offline corpus-analysis gates; fake process evidence exists only in pytesttmp."""
from argparse import Namespace
from collections import defaultdict
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil

import pytest

import cases
import run_study as runner


ROOT = Path('/home/pineapple/Desktop/projects/zaic26')
HERE = Path(__file__).resolve().parent


def load_analyzer():
    path = HERE / 'analyze_corpus.py'
    if not path.exists():
        pytest.fail('corpus analyzer is not implemented')
    spec = importlib.util.spec_from_file_location('intent_analyze_corpus', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_rows(path, values):
    path.write_text(''.join(json.dumps(value, ensure_ascii=False) + '\n' for value in values))


@pytest.fixture(scope='module')
def native_study(tmp_path_factory):
    load_analyzer()
    root = tmp_path_factory.mktemp('corpus-analysis-native')
    split = root / 'split'
    world = cases._worlds()[0]
    world['id'] = 'fictional_corpus_holdout'
    authored = cases._cases(world)[0]
    question = {'id': 'offline_corpus_revenue', 'business_id': world['id'],
                'question': authored['question'], 'as_of_date': '2054-06-30'}
    world['cases'] = [question]
    cases._write_split(split, [world], ROOT / 'data/public_test/rulebook.md')
    teachers = []
    for teacher_world in cases._worlds():
        for case in cases._cases(teacher_world):
            teachers.append({**{k: case[k] for k in ('business_id', 'question', 'as_of_date')}, 'plan': case['correct_plan']})
    original = ROOT / 'research/goal096/frozen-v45/src/plan/examples.jsonl'
    examples = root / 'r2-examples.jsonl'
    examples.write_bytes(original.read_bytes() + ''.join(json.dumps(t, ensure_ascii=False) + '\n' for t in teachers).encode())

    class FakeClient:
        def check_model(self, expected_root=None):
            return {'id': 'offline-corpus-fake', 'root': 'offline-corpus-fake', 'parent': None}

        def chat(self, messages, **kwargs):
            content = json.dumps({'type': 'number', 'measure': 'revenue', 'period': {'kind': 'month', 'month': '2054-06'},
                                  'by': 'day', 'having': {'op': 'gte', 'value': 400000}, 'pick': {'output': 'count'}})
            return {'content': content, 'raw_content': content, 'finish_reason': 'stop',
                    'prompt_tokens': 13, 'completion_tokens': 11, 'reasoning_tokens': 3,
                    'latency_s': .2, 'request_id': 'offline-corpus-fake'}

    args = Namespace(source=ROOT / 'research/goal096/frozen-v45', split=split,
                     prepared=root / 'prepared', out=root / 'study', config=None,
                     model='offline-corpus-fake', base_url='offline://fake', expected_model_root=None,
                     workers=2, study_kind='corpus', examples=examples)
    assert runner.run_pair(args, client=FakeClient())['status'] == 'COMPLETE'
    daily = defaultdict(int)
    for row in world['sales']:
        if row['status_raw'] == 'hoàn thành' and '2054-06-01' <= row['ordered_at'] <= '2054-06-30':
            daily[row['ordered_at']] += row['amount']
    reference = sum(value >= 400000 for value in daily.values())
    assert reference == 2
    write_rows(root / 'references.jsonl', [{'id': question['id'], 'type': 'number', 'answer': reference}])
    (root / 'fake-process-exit.json').write_text(json.dumps({'returncode': 0, 'test_only': True}))
    return root


@pytest.fixture
def analysis_args(native_study, tmp_path):
    study = tmp_path / 'study'
    shutil.copytree(native_study / 'study', study)
    exit_path = tmp_path / 'fake-process-exit.json'
    shutil.copyfile(native_study / 'fake-process-exit.json', exit_path)
    return Namespace(source=ROOT / 'research/goal096/frozen-v45', study=study,
                     split=native_study / 'split', references=native_study / 'references.jsonl',
                     examples=native_study / 'r2-examples.jsonl', process_exit=exit_path, out=tmp_path / 'analysis')


def mutate(args, arm, filename, change):
    path = args.study / arm / filename
    values = runner.read_rows(path)
    change(values)
    write_rows(path, values)
    manifest = json.loads((args.study / 'study.json').read_text())
    identity = manifest['arms'][arm]
    identity[filename.removesuffix('.jsonl') + '_sha256'] = runner.sha(path)
    if filename == 'records.jsonl':
        identity['raw_record_sha256_by_id'] = {v['id']: hashlib.sha256(line).hexdigest()
                                               for v, line in zip(values, path.read_bytes().splitlines())}
    runner.write_json(args.study / 'study.json', manifest)


def forbid_labels(monkeypatch, args):
    original = Path.read_text
    def guarded(path, *positional, **kwargs):
        assert path.resolve() != args.references.resolve(), 'TRAIN references opened before gates passed'
        return original(path, *positional, **kwargs)
    monkeypatch.setattr(Path, 'read_text', guarded)


def test_valid_corpus_analysis_scores_native_records_and_audits_new_retrieval(analysis_args):
    result = load_analyzer().analyze(analysis_args)
    assert result['status'] == 'PASS_OFFLINE_MATCHED_ANALYSIS' and result['PA_delta'] == 0
    assert result['scores']['base']['all']['PA'] == result['scores']['augmented']['all']['PA'] == 1
    assert result['retrieval_new_rows']['base']['row_retrievals'] == 0
    assert result['retrieval_new_rows']['augmented']['questions'] == 1
    assert result['retrieval_new_rows']['augmented']['by_question']['offline_corpus_revenue'] > 0


def test_local_pool_override_supports_restored_remote_runtime_paths(analysis_args):
    args = analysis_args
    manifest = json.loads((args.study / 'study.json').read_text())
    old = manifest['arms']['augmented']['examples_path']
    remote = '/offline-restored-remote/r2-examples.jsonl'
    manifest['arms']['augmented']['examples_path'] = remote
    for name in ('protected_before', 'protected_after'):
        manifest[name]['fixed'][remote] = manifest[name]['fixed'].pop(old)
    for arm in ('base', 'augmented'):
        manifest['arms'][arm]['run_id'] = runner.digest({'inputs': manifest['protected_before'], 'config': manifest['config'],
                                                       'model': manifest['model'], 'mode': arm})
    runner.write_json(args.study / 'study.json', manifest)
    for arm in ('base', 'augmented'):
        def change(values):
            for row in values:
                row['run_id'] = manifest['arms'][arm]['run_id']
        mutate(args, arm, 'records.jsonl', change)
    result = load_analyzer().analyze(args)
    assert str(args.examples.resolve()) in result['files_sha256']
    assert result['PA_delta'] == 0


def test_raw_record_hash_rejects_outer_rehash_before_references(analysis_args, monkeypatch):
    args = analysis_args
    path = args.study / 'base' / 'records.jsonl'
    records = runner.read_rows(path)
    records[0]['latency_s'] += 1
    write_rows(path, records)
    manifest = json.loads((args.study / 'study.json').read_text())
    manifest['arms']['base']['records_sha256'] = runner.sha(path)
    runner.write_json(args.study / 'study.json', manifest)
    forbid_labels(monkeypatch, args)
    with pytest.raises(ValueError, match='raw record hashes'):
        load_analyzer().analyze(args)


@pytest.mark.parametrize('mutation', ['incomplete', 'nonzero_exit', 'config', 'wrapper_mode', 'pool_hash', 'prefix',
                                    'schema', 'kwargs', 'usage', 'raw_reply', 'sample_seed', 'example_digest', 'extra_prompt'])
def test_rehashed_tampering_is_rejected_before_references(analysis_args, monkeypatch, mutation, tmp_path):
    args = analysis_args
    manifest = json.loads((args.study / 'study.json').read_text())
    if mutation in {'incomplete', 'config', 'wrapper_mode', 'pool_hash'}:
        if mutation == 'incomplete':
            manifest['status'] = 'RUNNING'
        elif mutation == 'config':
            manifest['config']['n_examples'] = 1
        elif mutation == 'wrapper_mode':
            manifest['arms']['augmented']['wrapper_mode'] = 'declaration'
        else:
            manifest['arms']['augmented']['pool_sha256'] = '0' * 64
        runner.write_json(args.study / 'study.json', manifest)
    elif mutation == 'nonzero_exit':
        args.process_exit.write_text(json.dumps({'returncode': 2, 'test_only': True}))
    elif mutation == 'prefix':
        pool = tmp_path / 'changed-pool.jsonl'
        values = runner.read_rows(args.examples)
        values[0]['question'] = 'foreign original row'
        write_rows(pool, values)
        args.examples = pool
        runtime_path = manifest['arms']['augmented']['examples_path']
        manifest['arms']['augmented']['pool_sha256'] = runner.sha(pool)
        for snap in ('protected_before', 'protected_after'):
            manifest[snap]['fixed'][runtime_path] = runner.sha(pool)
        for arm in ('base', 'augmented'):
            manifest['arms'][arm]['run_id'] = runner.digest({'inputs': manifest['protected_before'], 'config': manifest['config'],
                                                           'model': manifest['model'], 'mode': arm})
        runner.write_json(args.study / 'study.json', manifest)
    elif mutation in {'sample_seed', 'example_digest'}:
        def change(values):
            sample = values[0]['samples'][0]
            if mutation == 'sample_seed':
                sample['seed'] += 1
            else:
                sample['example_audit'][0]['row_digest'] = '0' * 64
        mutate(args, 'augmented', 'records.jsonl', change)
    else:
        def change(values):
            call = values[0]
            if mutation == 'schema':
                call['request']['kwargs']['response_format']['json_schema']['schema'] = {'type': 'object'}
            elif mutation == 'kwargs':
                call['request']['kwargs']['temperature'] = 0
            elif mutation == 'usage':
                call['usage']['completion_tokens'] += 1
            elif mutation == 'raw_reply':
                call['reply']['raw_content'] = '{}'
            else:
                call['request']['messages'][0]['content'] += '\nforeign instruction'
        mutate(args, 'augmented', 'calls.jsonl', change)
    forbid_labels(monkeypatch, args)
    with pytest.raises(ValueError):
        load_analyzer().analyze(args)
    assert not args.out.exists()
