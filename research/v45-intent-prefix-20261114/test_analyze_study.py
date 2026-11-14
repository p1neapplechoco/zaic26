"""Offline analyzer trust tests. Fake exit evidence belongs only to this fixture."""
from argparse import Namespace
import hashlib
import json
from pathlib import Path
import shutil

import pytest

import analyze_study as analyzer
import cases
import run_study as runner


ROOT = Path('/home/pineapple/Desktop/projects/zaic26')
DECLARATION = {'measure': 'revenue', 'output': 'number', 'grain': 'aggregate',
               'grouping': None, 'target_period': '2054-06-01..2054-06-30', 'comparison_period': None}


def write_rows(path, values):
    path.write_text(''.join(json.dumps(value, ensure_ascii=False) + '\n' for value in values))


@pytest.fixture(scope='module')
def native_study(tmp_path_factory):
    root = tmp_path_factory.mktemp('analyzer-offline-native')
    split = root / 'split'
    world = cases._worlds()[0]
    question = {'id': 'offline_revenue', 'business_id': world['id'],
                'question': 'Tổng doanh thu tháng 6/2054 là bao nhiêu?', 'as_of_date': '2054-06-30'}
    world['cases'] = [question]
    cases._write_split(split, [world], ROOT / 'data/public_test/rulebook.md')

    class FakeClient:
        def check_model(self, expected_root=None):
            return {'id': 'offline-fake', 'root': 'offline-fake', 'parent': None}

        def chat(self, messages, **kwargs):
            plan = {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'month', 'month': '2054-06'}}
            if 'plan' in kwargs['response_format']['json_schema']['schema'].get('properties', {}):
                plan = {'request': DECLARATION, 'plan': plan}
            content = json.dumps(plan)
            return {'content': content, 'raw_content': content, 'finish_reason': 'stop',
                    'prompt_tokens': 10, 'completion_tokens': 10, 'request_id': 'offline-fake'}

    args = Namespace(source=ROOT / 'research/goal096/frozen-v45', split=split,
                     prepared=root / 'prepared', out=root / 'study', config=None,
                     model='offline-fake', base_url='offline://fake', expected_model_root=None, workers=2)
    assert runner.run_pair(args, client=FakeClient())['status'] == 'COMPLETE'
    reference = sum(row['amount'] for row in world['sales']
                    if row['status_raw'] == 'hoàn thành' and '2054-06-01' <= row['ordered_at'] <= '2054-06-30')
    write_rows(root / 'references.jsonl', [{'id': question['id'], 'type': 'number', 'answer': reference}])
    write_rows(root / 'annotations.jsonl', [{**question, 'family': 'groups', 'intended_declaration': DECLARATION}])
    # This is synthetic local evidence for the fake client, never a native model process receipt.
    (root / 'fake-process-exit.json').write_text(json.dumps({'returncode': 0, 'test_only': True}))
    return root


@pytest.fixture
def analysis_args(native_study, tmp_path):
    study = tmp_path / 'study'
    shutil.copytree(native_study / 'study', study)
    process_exit = tmp_path / 'fake-process-exit.json'
    shutil.copyfile(native_study / 'fake-process-exit.json', process_exit)
    return Namespace(source=ROOT / 'research/goal096/frozen-v45', study=study,
                     split=native_study / 'split', references=native_study / 'references.jsonl',
                     annotations=native_study / 'annotations.jsonl', process_exit=process_exit,
                     out=tmp_path / 'analysis')


def mutate_artifact(args, arm, filename, change):
    """Rehash the changed artifact so rejection cannot rely on its outer hash."""
    path = args.study / arm / filename
    values = runner.read_rows(path)
    change(values)
    write_rows(path, values)
    manifest = json.loads((args.study / 'study.json').read_text())
    manifest['arms'][arm][filename.removesuffix('.jsonl') + '_sha256'] = runner.sha(path)
    if filename == 'records.jsonl':
        manifest['arms'][arm]['raw_record_sha256_by_id'] = {
            row['id']: hashlib.sha256(line).hexdigest()
            for row, line in zip(values, path.read_bytes().splitlines())}
    runner.write_json(args.study / 'study.json', manifest)


def forbid_labels(monkeypatch, args):
    original = Path.read_text
    labels = {args.references.resolve(), args.annotations.resolve()}
    def guarded(path, *positional, **kwargs):
        assert path.resolve() not in labels, 'labels decoded before trust gates passed'
        return original(path, *positional, **kwargs)
    monkeypatch.setattr(Path, 'read_text', guarded)


def test_valid_native_pipeline_fake_client_can_be_analyzed(analysis_args):
    result = analyzer.analyze(analysis_args)
    assert result['status'] == 'PASS_OFFLINE_MATCHED_ANALYSIS'
    assert result['PA_delta'] == 0
    assert result['scores']['base']['all']['PA'] == result['scores']['declaration']['all']['PA'] == 1
    assert result['declaration_precision']['all_six_match'] == 1


@pytest.mark.parametrize('mutation', ['question', 'sample_seed', 'example_count', 'audit_messages', 'audit_kwargs', 'declaration', 'reply_content', 'raw_content', 'plan_first'])
def test_rehashed_foreign_record_or_audit_rejected_before_labels(analysis_args, monkeypatch, mutation):
    args = analysis_args
    if mutation in {'question', 'sample_seed', 'example_count'}:
        def change(records):
            record = records[0]
            if mutation == 'question':
                from src.plan.run_identity import question_digest
                record['question'] = 'Tháng 6/2054 có bao nhiêu đơn?'
                record['question_hash'] = question_digest(record)
            elif mutation == 'sample_seed':
                record['samples'][0]['seed'] += 1
            else:
                record['samples'][0]['example_audit'].pop()
        mutate_artifact(args, 'base', 'records.jsonl', change)
    else:
        def change(calls):
            call = calls[0]
            if mutation == 'audit_messages':
                call['request']['messages'][0]['content'] += '\nForeign instruction.'
            elif mutation == 'audit_kwargs':
                call['request']['kwargs']['temperature'] = 0
            elif mutation == 'declaration':
                call['declaration']['measure'] = 'qty'
            elif mutation == 'plan_first':
                envelope = json.loads(call['reply']['content'])
                content = json.dumps({'plan': envelope['plan'], 'request': envelope['request']})
                call['reply']['content'] = call['reply']['raw_content'] = content
            else:
                field = 'content' if mutation == 'reply_content' else 'raw_content'
                envelope = json.loads(call['reply'][field])
                envelope['plan']['measure'] = 'qty'
                call['reply'][field] = json.dumps(envelope)
        mutate_artifact(args, 'declaration', 'calls.jsonl', change)
    forbid_labels(monkeypatch, args)
    with pytest.raises(ValueError):
        analyzer.analyze(args)
    assert not args.out.exists()


@pytest.mark.parametrize('mutation', ['missing_config', 'changed_config', 'missing_config_sha', 'changed_config_sha', 'missing_protected_after', 'incomplete', 'nonzero_exit'])
def test_manifest_and_process_gates_precede_label_decoding(analysis_args, monkeypatch, mutation):
    args = analysis_args
    manifest = json.loads((args.study / 'study.json').read_text())
    if mutation == 'missing_config':
        manifest.pop('config')
    elif mutation == 'changed_config':
        manifest['config']['n_examples'] = 0
    elif mutation == 'missing_config_sha':
        manifest.pop('config_sha256')
    elif mutation == 'changed_config_sha':
        manifest['config_sha256'] = '0' * 64
    elif mutation == 'missing_protected_after':
        manifest.pop('protected_after')
    elif mutation == 'incomplete':
        manifest['status'] = 'RUNNING'
    else:
        args.process_exit.write_text(json.dumps({'returncode': 1, 'test_only': True}))
    runner.write_json(args.study / 'study.json', manifest)
    forbid_labels(monkeypatch, args)
    with pytest.raises(ValueError):
        analyzer.analyze(args)
    assert not args.out.exists()


def test_raw_record_hash_mismatch_rejected_even_with_current_outer_hash(analysis_args, monkeypatch):
    args = analysis_args
    path = args.study / 'base/records.jsonl'
    records = runner.read_rows(path)
    records[0]['latency_s'] += 1
    write_rows(path, records)
    manifest = json.loads((args.study / 'study.json').read_text())
    manifest['arms']['base']['records_sha256'] = runner.sha(path)
    runner.write_json(args.study / 'study.json', manifest)
    forbid_labels(monkeypatch, args)
    with pytest.raises(ValueError, match='raw record hashes'):
        analyzer.analyze(args)
    assert not args.out.exists()
