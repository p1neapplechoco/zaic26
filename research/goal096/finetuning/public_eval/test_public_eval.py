"""Offline trust-boundary controls; fictional records only, no model calls."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import sys

import pytest


@pytest.fixture(scope='module')
def mod():
    path = Path(__file__).with_name('controls.py')
    assert path.exists(), 'public adapter controls are missing'
    spec = importlib.util.spec_from_file_location('public_adapter_controls', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cards(mod):
    return ({'id': mod.BASE, 'root': mod.BASE_ROOT, 'parent': None},
            {'id': mod.ADAPTER, 'root': '/adapter/final20', 'parent': mod.BASE},
            {'base_alias': mod.BASE, 'expected_base_root': mod.BASE_ROOT,
             'adapter': {'root': '/adapter/final20'}})


@pytest.mark.parametrize('change', ['base_alias', 'base_root', 'alias', 'parent', 'adapter_root'])
def test_base_or_foreign_model_cannot_substitute_for_adapter(mod, change):
    base, adapter, control = cards(mod)
    mod.check_cards(base, adapter, control, mod.ADAPTER)
    if change == 'base_alias':
        base['id'] = 'foreign'
    elif change == 'base_root':
        base['root'] = 'google/another-model'
    elif change == 'alias':
        adapter = base.copy()
    elif change == 'parent':
        adapter['parent'] = 'foreign'
    else:
        adapter['root'] = '/adapter/foreign'
    with pytest.raises(ValueError):
        mod.check_cards(base, adapter, control, mod.ADAPTER)


def test_pool_requires_exact153_pinned_bytes(mod, tmp_path, monkeypatch):
    path = tmp_path / 'retrieval.train.jsonl'
    path.write_text(''.join(json.dumps({'id': f'fictional-{i}'}) + '\n' for i in range(153)))
    monkeypatch.setattr(mod, 'POOL', mod.sha(path))
    mod.check_pool(path)
    path.write_text(path.read_text() + '\n')
    with pytest.raises(ValueError, match='pool_pin'):
        mod.check_pool(path)
    monkeypatch.setattr(mod, 'POOL', mod.sha(path))
    path.write_text(''.join(json.dumps({'id': f'fictional-{i}'}) + '\n' for i in range(152)))
    monkeypatch.setattr(mod, 'POOL', mod.sha(path))
    with pytest.raises(ValueError, match='exact153'):
        mod.check_pool(path)


def provenance(mod):
    return dict(status='native_context_export_verified', source_freeze_sha256=mod.FREEZE,
                dataset_manifest_sha256=mod.NATIVE_DATASET, model_revision=mod.REVISION,
                retrieval_pool_sha256=mod.POOL, source_typed_execution_matches=247,
                teacher_loss_counts={'train': 153, 'validation': 93},
                pipeline_validation_denominator=94, quarantine_unchanged=True,
                derivation='explicit_native_reexport')


@pytest.mark.parametrize('key', ['source_freeze_sha256', 'dataset_manifest_sha256', 'model_revision',
                                 'retrieval_pool_sha256', 'pipeline_validation_denominator',
                                 'quarantine_unchanged'])
def test_foreign_source_native_or_model_provenance_rejected(mod, key):
    native = provenance(mod)
    mod.check_native(native)
    native[key] = False if key == 'quarantine_unchanged' else 'foreign'
    with pytest.raises(ValueError, match='native_provenance'):
        mod.check_native(native)


def test_positive_pair_gate_requires94_and_matching_actual_requests(mod):
    pair = dict(status='both94_arms_independently_source_scored',
                pipeline_validation_denominator=94, signed_points_gain=2, PA_delta=2/94,
                base={'n': 94, 'PA': .5}, adapter={'n': 94, 'PA': .5+2/94},
                actual_initial_request_controls={'matched': True})
    mod.check_gain(pair)
    for changed in [dict(pair, signed_points_gain=0), dict(pair, pipeline_validation_denominator=93),
                    dict(pair, actual_initial_request_controls={'matched': False})]:
        with pytest.raises(ValueError, match='paired94_positive_control'):
            mod.check_gain(changed)


def population(mod):
    questions = [{'id': f'fictional-{i}', 'business_id': f'fictional-biz-{i%14}',
                  'question': 'Fictional controlled question?', 'as_of_date': '2026-01-01'}
                 for i in range(1000)]
    records = [{**q, 'run_id': 'controlled-run', 'data_version': '8:36',
                'question_hash': mod.question_digest(q), 'status': 'source_verified',
                'prediction': {'type': 'number', 'value': 1}, 'samples': []} for q in questions]
    return questions, records


@pytest.mark.parametrize('damage', ['missing', 'foreign', 'gold', 'infra', 'duplicate', 'overriding_id'])
def test_no_reference_open_before_exact1000_terminal_records(mod, damage):
    questions, records = population(mod)
    if damage == 'missing': records.pop()
    elif damage == 'foreign': records[-1]['run_id'] = 'foreign'
    elif damage == 'gold': records[-1]['gold'] = {'type': 'number', 'value': 1}
    elif damage == 'infra': records[-1]['retryable'] = True
    elif damage == 'duplicate': records[-1] = deepcopy(records[0])
    else: records[-1]['prediction']['id'] = 'foreign'
    opened = []
    with pytest.raises(ValueError):
        mod.score_after_terminal(questions, records, 'controlled-run',
                                 lambda: opened.append(True), lambda *args: None)
    assert opened == []


def test_reference_loader_first_called_after_terminal_validation(mod):
    questions, records = population(mod)
    opened = []
    def references():
        opened.append(True)
        return [{'id': q['id'], 'type': 'number', 'value': 1} for q in questions]
    def compare(predictions, refs, qs):
        assert opened == [True]
        assert len(predictions) == len(refs) == len(qs) == 1000
        return 'scored'
    assert mod.score_after_terminal(questions, records, 'controlled-run', references, compare) == 'scored'


def test_question_fields_strip_labels_and_preserve_all1000_ids(mod):
    questions, _ = population(mod)
    contaminated = [dict(q, gold='never enter prompts') for q in questions]
    assert mod.blind_questions(contaminated) == questions
    with pytest.raises(ValueError, match='official1000'):
        mod.blind_questions(contaminated[:-1])


def test_public_contexts_must_equal_original_V48_receipt(mod):
    before = {k: {'controlled': 'original'} for k in
              ('source', 'prepared', 'source_inputs', 'context_fingerprints')}
    before['prepared_root'] = '/controlled/native-public'
    mod.check_public_context(before, deepcopy(before))
    for key in ('source', 'prepared', 'source_inputs', 'context_fingerprints', 'prepared_root'):
        changed = deepcopy(before)
        changed[key] = 'changed'
        with pytest.raises(ValueError, match='original_V48_public_context'):
            mod.check_public_context(changed, before)


def test_existing_saved_adapter_guard_rejects_foreign_identity(mod, tmp_path):
    helper = Path(__file__).parents[1] / 'validation_eval/evaluate.py'
    ev = mod.load_helper(helper, mod.HELPERS['evaluate.py'], 'public_test_adapter_helpers')
    root = tmp_path / 'adapter'
    root.mkdir()
    write = lambda p,v: p.write_text(json.dumps(v)+'\n')
    config = {'r': 8, 'lora_alpha': 16, 'lora_dropout': 0,
              'target_modules': r'^model\.language_model\.layers\.\d+\.self_attn\.(q_proj|v_proj)$'}
    write(root/'adapter_config.json', config)
    (root/'adapter_model.safetensors').write_bytes(b'fictional CPU fixture; no tensor load')
    identity = {'source_freeze_sha256': mod.FREEZE, 'model_revision': mod.REVISION,
                'dataset_manifest_sha256': mod.NATIVE_DATASET, 'native_receipt_sha256': mod.NATIVE_RECEIPT}
    def seal(value):
        write(root/'adapter_identity.json', {'identity': value, 'metrics': {'completed_groups': 20},
              'files': {n:mod.sha(root/n) for n in ('adapter_config.json','adapter_model.safetensors')}})
        complete = tmp_path/'TRAINING_COMPLETE.json'
        write(complete, {'status': 'one_epoch_adapter_saved_pipeline_accuracy_unmeasured',
                        'identity': value, 'optimizer_steps_total': 20,
                        'completed_teacher_ids': [f'fictional-{i}' for i in range(153)]})
        return {'adapter': {'root': str(root), 'files': {p.name:mod.sha(p) for p in root.iterdir()},
                            'training_complete': str(complete), 'training_complete_sha256': mod.sha(complete)}}
    inputs = {'dataset_manifest_sha256': mod.NATIVE_DATASET, 'native_receipt_sha256': mod.NATIVE_RECEIPT}
    ev.check_adapter(seal(identity), inputs)
    for key in identity:
        changed = dict(identity, **{key: 'foreign'})
        with pytest.raises(ValueError, match='adapter_source_data_identity'):
            ev.check_adapter(seal(changed), inputs)


@pytest.fixture
def terminal_fixture(mod, tmp_path):
    sys.path.insert(0, str(Path(__file__).parent))
    spec = importlib.util.spec_from_file_location('public_test_terminal', Path(__file__).with_name('terminal_score.py'))
    terminal = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(terminal)
    base, adapter, _ = cards(mod)
    questions, records = population(mod)
    before = {k: {} for k in ('source','prepared','source_inputs','context_fingerprints','fixed')}
    before['prepared_root'] = '/fictional/public'
    ready = dict(source_freeze_sha256=mod.FREEZE, config_sha256=mod.CONFIG, retrieval_pool_sha256=mod.POOL,
                 dataset_manifest_sha256=mod.NATIVE_DATASET, native_receipt_sha256=mod.NATIVE_RECEIPT,
                 requested_model=mod.ADAPTER, config={}, frozen_artifacts=before)
    manifest = dict(examples=mod.POOL, config={}, questions=[mod.question_digest(q) for q in questions],
                    model={'requested':mod.ADAPTER,'served':adapter,'revision':mod.REVISION,'tokenizer_revision':mod.REVISION},
                    adapter_public={'controller_preflight':ready,'base_card':base,'adapter_card':adapter,
                                    'controller_manifest_sha256':'c'*64})
    manifest['run_id'] = mod.digest(manifest)
    for record in records:
        record['run_id'] = manifest['run_id']
    write = lambda n,v: (tmp_path/n).write_text(json.dumps(v)+'\n')
    rows = lambda n,v: (tmp_path/n).write_text(''.join(json.dumps(row)+'\n' for row in v))
    write('records.run.json', manifest)
    rows('records.jsonl', records)
    rows('attempt-records.jsonl', records)
    rows('submission.jsonl', mod.terminal_records(questions,records,manifest['run_id']))
    write('frozen-artifacts.before.json', before)
    write('frozen-artifacts.after.json', dict(before, unchanged=True))
    write('metrics.json', dict(run_id=manifest['run_id'], n=1000, expected_questions=1000,
          all_terminal_noninfra=True, reference_contents_read=False, inference_reference_blind=True,
          frozen_artifacts_unchanged=True, config={}, manifest_sha256=mod.sha(tmp_path/'records.run.json'),
          records_sha256=mod.sha(tmp_path/'records.jsonl'),submission_sha256=mod.sha(tmp_path/'submission.jsonl')))
    stamp = dict(run_id=manifest['run_id'],n=1000,all_terminal_noninfra=True,reference_contents_read=False,
                 files={n:mod.sha(tmp_path/n) for n in terminal.TERMINAL-{'INFERENCE_COMPLETE.json'}})
    write('INFERENCE_COMPLETE.json',stamp)
    return terminal, tmp_path, records, stamp, write, rows


def test_terminal_seal_cannot_hide_changed_historical_question(terminal_fixture, mod):
    terminal, path, records, stamp, write, rows = terminal_fixture
    terminal.validate_terminal(path)
    bad = dict(records[0], status='llm_error', retryable=True, question='Changed historical question')
    rows('attempt-records.jsonl', [bad]+records)
    stamp['files']['attempt-records.jsonl'] = mod.sha(path/'attempt-records.jsonl')
    write('INFERENCE_COMPLETE.json', stamp)
    with pytest.raises(ValueError, match='journal_question'):
        terminal.validate_terminal(path)


def test_terminal_pin_seals_valid1000_and_rejects_torn_or_changed_artifacts(terminal_fixture, mod):
    terminal, path, records, stamp, write, rows = terminal_fixture
    pins = terminal.pin(path, path/'terminal-pins.json')
    assert pins['files'].keys() == terminal.TERMINAL
    with pytest.raises(FileExistsError):
        terminal.pin(path, path/'terminal-pins.json')
    (path/'records.jsonl').write_text((path/'records.jsonl').read_text()+' ')
    with pytest.raises(ValueError, match='terminal_file_pin'):
        terminal.validate_terminal(path)


def test_production1000_journal_with_scripted_client_is_reference_blind(mod, tmp_path):
    root = Path(__file__).resolve().parents[4]
    frozen = root/'research/goal096/frozen-v48'
    sys.path.insert(0,str(frozen))
    from src.plan.submit import plan
    from src.plan.pipeline import PlanConfig
    questions, _ = population(mod)
    cfg = PlanConfig(**json.loads((frozen/'research/v48-goal/candidate-config.json').read_text()))
    class ScriptedLLM:
        calls = 0
        references_open = False
        def chat(self, messages):
            assert not self.references_open
            assert all(set(m) == {'role','content'} for m in messages)
            self.calls += 1
            return {'type':'number','value':1}
    client = ScriptedLLM()
    class ScriptedPipe:
        def solve(self, q, *_):
            return {'status':'answered','prediction':client.chat([{'role':'user','content':q['question']}]),
                    'samples':[]}
    journal = tmp_path/'journal.jsonl'
    plan(ScriptedPipe(), questions, cfg, journal, workers=1, gold=None, run_id='scripted-public')
    indexed = {r['id']:r for r in mod.read(journal)}
    records = [indexed[q['id']] for q in questions]
    def references():
        assert client.calls == 1000
        client.references_open = True
        return [{'id':q['id'],'type':'number','value':1} for q in questions]
    result = mod.score_after_terminal(questions,records,'scripted-public',references,
                                      lambda predictions,refs,qs:len(predictions))
    assert result == 1000 and client.references_open


def test_controller_package_rejects_changed_or_escaping_members(mod, tmp_path):
    (tmp_path/'controls.py').write_text('fictional source')
    path = tmp_path/'PACKAGE_MANIFEST.json'
    path.write_text(json.dumps({'files':{'controls.py':mod.sha(tmp_path/'controls.py')}}))
    mod.check_package(tmp_path, mod.sha(path))
    (tmp_path/'controls.py').write_text('changed source')
    with pytest.raises(ValueError, match='controller_package_pin'):
        mod.check_package(tmp_path,mod.sha(path))
    path.write_text(json.dumps({'files':{'../controls.py':'a'*64}}))
    with pytest.raises(ValueError, match='controller_package_pin'):
        mod.check_package(tmp_path,mod.sha(path))


def test_current_negative_final20_pair_is_rejected(mod):
    report = json.loads(Path(__file__).with_name('REJECTED_CURRENT_PAIR.json').read_text())
    assert report['base'] == {'n':94,'correct':83,'wrong':9,'abstain':2,'PA':74/94}
    assert report['adapter'] == {'n':94,'correct':79,'wrong':15,'abstain':0,'PA':64/94}
    assert report['signed_points_gain'] == -10
    with pytest.raises(ValueError, match='paired94_positive_control'):
        mod.check_gain(report)
