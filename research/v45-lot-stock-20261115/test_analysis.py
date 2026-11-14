"""Fail-closed analysis boundaries using fictional records, never references."""
import importlib.util
from copy import deepcopy
import json
from pathlib import Path
import shutil
from types import SimpleNamespace
import zlib

import pytest

HERE = Path(__file__).resolve().parent


def analyzer():
    path = HERE / 'analysis.py'
    assert path.exists(), 'the receipt-gated analyzer is not implemented'
    spec = importlib.util.spec_from_file_location('lot_analysis_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write(path, value):
    path.write_text(json.dumps(value))


def test_failed_worker_cannot_open_missing_reference(tmp_path):
    module = analyzer()
    write(tmp_path / 'worker-exit.json', {'returncode': 2})
    with pytest.raises(ValueError, match='worker exit'):
        module.analyze(SimpleNamespace(artifact_root=tmp_path, references=tmp_path / 'missing-reference'))


def test_incomplete_arm_cannot_pass_exit_gate(tmp_path):
    module = analyzer()
    write(tmp_path / 'worker-exit.json', {'returncode': 0})
    write(tmp_path / 'state.json', {'phase': 'COMPLETE', 'model_service_cleaned_up': True})
    write(tmp_path / 'arm-exits.json', {'baseline': {'returncode': 0}, 'candidate': {'returncode': 1}})
    with pytest.raises(ValueError, match='arm exit'):
        module.verify_exit(tmp_path)


def test_exit_receipt_must_belong_to_the_launched_worker(tmp_path):
    module = analyzer()
    write(tmp_path / 'worker-exit.json', {'returncode': 0, 'pid': 13})
    write(tmp_path / 'state.json', {'phase': 'COMPLETE', 'model_service_cleaned_up': True})
    write(tmp_path / 'arm-exits.json', dict.fromkeys(('baseline', 'candidate'), {'returncode': 0}))
    write(tmp_path / 'worker-launch.json', {'pid': 14, 'credential_environment_present': False})
    with pytest.raises(ValueError, match='launched worker'):
        module.verify_exit(tmp_path)


def test_verified_archive_receipt_detects_changed_extracted_trace(tmp_path):
    module = analyzer()
    trace = tmp_path / 'trace.jsonl'
    trace.write_text('{"id":"fictional"}\n')
    members = {'trace.jsonl': module.sha(trace)}
    write(tmp_path / 'checkpoint.json', {'actual_worker_exit_recorded': True,
        'questions_completed': {'baseline': 100, 'candidate': 100}, 'files_sha256': members})
    receipt = tmp_path / 'verified-archive.json'
    write(receipt, {'status': 'VERIFIED_ALL_ARCHIVE_MEMBERS', 'archive_sha256': 'a' * 64,
        'checkpoint_sha256': module.sha(tmp_path / 'checkpoint.json'), 'files_sha256': members})
    assert module.verify_archive(tmp_path, receipt) == members
    trace.write_text('{"id":"tampered"}\n')
    with pytest.raises(ValueError, match='archive member'):
        module.verify_archive(tmp_path, receipt)


def test_unsafe_archive_manifest_is_rejected_before_files_are_read(tmp_path):
    module = analyzer()
    members = {'../outside': 'a' * 64}
    write(tmp_path / 'checkpoint.json', {'actual_worker_exit_recorded': True,
        'questions_completed': {'baseline': 100, 'candidate': 100}, 'files_sha256': members})
    receipt = tmp_path / 'verified-archive.json'
    write(receipt, {'status': 'VERIFIED_ALL_ARCHIVE_MEMBERS', 'archive_sha256': 'a' * 64,
        'checkpoint_sha256': module.sha(tmp_path / 'checkpoint.json'), 'files_sha256': members})
    with pytest.raises(ValueError, match='unsafe archive'):
        module.verify_archive(tmp_path, receipt)


def test_run_identity_excludes_artifacts_added_after_generation():
    module = analyzer()
    identity = {k: k for k in module.RUN_FIELDS}
    manifest = {**identity, 'status': 'COMPLETE', 'protected_after': {}, 'files_sha256': {}, 'infrastructure_ids': []}
    manifest['run_id'] = module.pipeline_hash(identity)
    assert module.check_run_id(manifest) == manifest['run_id']
    manifest['config'] = 'changed'
    with pytest.raises(ValueError, match='run identity'):
        module.check_run_id(manifest)


def test_source_profile_strata_keep_unchanged_business_regression_in_control_group():
    module = analyzer()
    scorer_path = module.HERE.parents[1] / 'scripts/score_public.py'
    spec = importlib.util.spec_from_file_location('lot_strata_scorer', scorer_path)
    scorer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scorer)
    questions = [{'id': 'changed', 'business_id': 'changed_shop'}, {'id': 'hallucinated_stock', 'business_id': 'unchanged_shop'}]
    details = {'baseline': {'changed': {'score': 1}, 'hallucinated_stock': {'score': 1}},
               'candidate': {'changed': {'score': 0}, 'hallucinated_stock': {'score': -1}}}
    groups = module.source_profile_strata(questions, {'changed_shop': {}}, details, scorer)
    assert groups['changed_profiles']['business_ids'] == ['changed_shop']
    assert groups['changed_profiles']['scores']['candidate'] == {'n': 1, 'correct': 0, 'wrong': 0, 'abstain': 1, 'PA': 0.0}
    assert groups['changed_profiles']['score_changed_ids'] == ['changed']
    assert groups['unchanged_profiles']['business_ids'] == ['unchanged_shop']
    assert groups['unchanged_profiles']['scores']['candidate'] == {'n': 1, 'correct': 0, 'wrong': 1, 'abstain': 0, 'PA': -1.0}
    assert groups['unchanged_profiles']['score_changed_ids'] == ['hallucinated_stock']
    assert groups['unchanged_profiles']['PA_delta'] == -2.0


@pytest.fixture
def model_receipts(tmp_path):
    module = analyzer()
    prior = module.SUPPORT / 'runs/native-pilot-v1'
    pins = {}
    for name in ('release.json', 'predict.py', 'requirements.lock', 'bootstrap.py'):
        source = module.SUPPORT / name if name == 'bootstrap.py' else prior / name
        shutil.copyfile(source, tmp_path / name)
        pins[name] = module.sha(source)
    write(tmp_path / 'runtime-inputs.json', pins)
    release = module.read(tmp_path / 'release.json')
    write(tmp_path / 'assets-ready.json', {'model_revision': release['model_revision'], 'files': release['model_files']})
    write(tmp_path / 'model-launch.json', {'served': {'id': release['served_model_name']}, 'model_owner_sha256': pins['predict.py']})
    return module, tmp_path


def test_foreign_self_consistent_model_release_cannot_pass(model_receipts):
    module, root = model_receipts
    module.verify_model_identity(root)
    release = module.read(root / 'release.json')
    release['model_revision'] = 'foreign-revision'
    write(root / 'release.json', release)
    pins = module.read(root / 'runtime-inputs.json')
    pins['release.json'] = module.sha(root / 'release.json')
    write(root / 'runtime-inputs.json', pins)
    ready = module.read(root / 'assets-ready.json')
    ready['model_revision'] = 'foreign-revision'
    write(root / 'assets-ready.json', ready)
    with pytest.raises(ValueError, match='runtime release'):
        module.verify_model_identity(root)


@pytest.mark.parametrize('mutation', ['served_name', 'weight_hash'])
def test_served_model_and_verified_weight_hashes_must_match_pinned_release(model_receipts, mutation):
    module, root = model_receipts
    if mutation == 'served_name':
        launch = module.read(root / 'model-launch.json')
        launch['served']['id'] = 'foreign-served-model'
        write(root / 'model-launch.json', launch)
    else:
        ready = module.read(root / 'assets-ready.json')
        ready['files']['model.safetensors']['sha256'] = '0' * 64
        write(root / 'assets-ready.json', ready)
    with pytest.raises(ValueError, match='model release'):
        module.verify_model_identity(root)


@pytest.fixture
def audited_sample(tmp_path):
    module = analyzer()
    from src.plan.prompt import decoder_ordered_plan
    from protocol import _hash
    q = {'id': 'fictional_stock', 'business_id': 'fictional', 'question': 'Recorded stock?', 'as_of_date': '2031-03-31'}
    pool = [{'business_id': 'teacher', 'question': 'Revenue?', 'as_of_date': '2030-01-01',
             'plan': {'type': 'number', 'measure': 'revenue'}}] * 238
    path = tmp_path / 'src/plan'
    path.mkdir(parents=True)
    (path / 'examples.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in pool))
    rendered = '\n\n'.join(f"### Example {i}\nQuestion: Revenue?\nAs-of date: 2030-01-01\n```json\n"
        + json.dumps(decoder_ordered_plan(pool[0]['plan'], extended_tools=True), ensure_ascii=False, default=str)
        + '\n```' for i in (1, 2))
    messages = [{'role': 'system', 'content': 'Fictional'}, {'role': 'user',
        'content': 'Source\n\n## Examples\n\n' + rendered + '\n\n## Your task\nQuestion: Recorded stock?\nAs-of date: 2031-03-31'}]
    cfg = dict(n_samples=3, n_examples=2, max_repairs=2, extended_tools=True,
               temperature=0.6, max_tokens=4096, thinking=True, cutoff_recovery='legacy')
    seed = zlib.crc32(b'fictional_stock|0')
    plan = {'type': 'number', 'measure': 'stock'}
    reply = {'raw_content': json.dumps(plan), 'content': json.dumps(plan), 'prompt_tokens': 20,
             'completion_tokens': 8, 'finish_reason': 'stop', 'request_id': 'fictional', 'latency_s': 1.0}
    kwargs = {k: cfg[k] for k in ('temperature', 'max_tokens', 'thinking')}
    kwargs.update(seed=seed, response_format={'type': 'json_schema', 'json_schema': {'schema': {'type': 'object'}}})
    call = dict(mode='base', question_id=q['id'], call_error=None, request={'messages': messages, 'kwargs': kwargs},
                reply=reply, declaration=None, protocol_errors=[], plan_sha256=_hash(plan), usage={k: v for k, v in reply.items()
                    if k not in {'raw_content', 'content'}})
    attempt = dict(seed=seed, sample_index=0, attempt_index=0, call_error=None, cutoff_recovery='legacy', mode='initial',
        message_hash=module.pipeline_hash(messages), schema_hash=module.pipeline_hash(kwargs['response_format']),
        output_mode='json_schema', requested_max_tokens=4096, temperature=0.6, thinking=True, plan_hash=module.pipeline_hash(plan),
        **{k: reply.get(k) for k in ('finish_reason', 'prompt_tokens', 'completion_tokens', 'reasoning_tokens', 'request_id', 'latency_s')})
    sample = dict(i=0, seed=seed, status='answered', answer={'type': 'number', 'answer': 5}, plans=[plan], messages=messages,
        attempts=[attempt], example_audit=[dict(row_index=i, business_id='teacher', row_digest=module.pipeline_hash(pool[i])) for i in (0, 1)])
    record = {**q, 'question_hash': module.pipeline_hash(q, compact=True), 'samples': [sample]}
    return module, tmp_path, q, cfg, record, call


def test_actual_stock_exposure_requires_matching_reply_and_executed_plan(audited_sample):
    module, source, q, cfg, record, call = audited_sample
    result = module.audit_arm([record], [call], [q], cfg, source)
    assert result['attempted_ids'] == result['accepted_ids'] == ['fictional_stock']
    call['reply']['content'] = '{"type":"number","measure":"revenue"}'
    with pytest.raises(ValueError, match='raw reply'):
        module.audit_arm([record], [call], [q], cfg, source)


def test_repair_trace_keeps_distinct_actual_initial_and_final_messages(audited_sample):
    module, source, q, cfg, record, first = audited_sample
    second = deepcopy(first)
    second['request']['messages'].append({'role': 'user', 'content': 'Repair the prior plan.'})
    attempt = deepcopy(record['samples'][0]['attempts'][0])
    attempt.update(mode='repair', attempt_index=1, message_hash=module.pipeline_hash(second['request']['messages']))
    record['samples'][0]['attempts'].append(attempt)
    record['samples'][0]['messages'] = second['request']['messages']
    assert module.audit_arm([record], [first, second], [q], cfg, source)['accepted_ids'] == ['fictional_stock']


@pytest.mark.parametrize('mutation', ['seed', 'usage', 'plan_hash', 'kwargs', 'task'])
def test_rehashed_actual_call_tampering_is_rejected(audited_sample, mutation):
    module, source, q, cfg, record, call = audited_sample
    if mutation == 'seed': record['samples'][0]['seed'] += 1
    elif mutation == 'usage': call['usage']['prompt_tokens'] += 1
    elif mutation == 'plan_hash': record['samples'][0]['attempts'][0]['plan_hash'] = 'a' * 64
    elif mutation == 'kwargs': call['request']['kwargs']['temperature'] = 0
    else:
        call['request']['messages'][1]['content'] = call['request']['messages'][1]['content'].replace('Question: Recorded stock?', 'Question: Another task?')
        record['samples'][0]['attempts'][0]['message_hash'] = module.pipeline_hash(call['request']['messages'])
    with pytest.raises(ValueError):
        module.audit_arm([record], [call], [q], cfg, source)
