from copy import deepcopy
from argparse import Namespace
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import threading
import zlib

import pytest

ROOT = Path(__file__).resolve().parents[4]
FROZEN = ROOT / 'research/goal096/frozen-v48'


@pytest.fixture(scope='module')
def evaluator():
    path = Path(__file__).with_name('evaluate.py')
    assert path.exists(), 'paired validation evaluator is missing'
    spec = importlib.util.spec_from_file_location('validation_evaluator', path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    sys.path.insert(0, str(FROZEN))
    return value


@pytest.fixture(scope='module')
def native_pipe(evaluator, tmp_path_factory):
    import pandas as pd
    from src.agent.data_layer import build_business_db
    from src.plan.semantic import build_semantic
    from src.plan.pipeline import PlanPipeline
    from src.plan.examples import ExamplePool
    work = tmp_path_factory.mktemp('validation_native')
    source = work / 'split/data/biz_toy'
    source.mkdir(parents=True)
    pd.DataFrame([{'Mã đơn': 'A', 'Ngày bán': '02/06/2026', 'Tên hàng': 'Bánh mì', 'Số lượng': 2, 'Thành tiền': 100},
                  {'Mã đơn': 'B', 'Ngày bán': '03/06/2026', 'Tên hàng': 'Bánh mì', 'Số lượng': 1, 'Thành tiền': 200}]).to_csv(source / 'Sales.csv', index=False)
    readme = ('# Shop\n\n## Cột trong `Sales.csv`\n- **Mã đơn**: mã đơn\n- **Ngày bán**: ngày bán\n'
              '- **Tên hàng**: tên hàng\n- **Số lượng**: số lượng\n- **Thành tiền**: thành tiền sau giảm\n'
              '\n## Quy ước\n- Dữ liệu có đến hết 30/06/2026.\n')
    (source / 'README.md').write_text(readme)
    (work / 'split/calendar.csv').write_bytes((ROOT / 'data/train/calendar.csv').read_bytes())
    (work / 'split/rulebook.md').write_bytes((ROOT / 'data/train/rulebook.md').read_bytes())
    raw = build_business_db(source, work / 'raw', work / 'split/calendar.csv')
    sem = build_semantic('biz_toy', raw, readme, work / 'sem', llm=None)
    assert sem.status == 'ok'
    return PlanPipeline(work / 'split', {'biz_toy': raw}, work / 'sem', None, ExamplePool([]))


def questions():
    return [{'id': f'v{i:02}', 'business_id': 'biz_toy', 'question': 'Cho biết doanh thu trong sổ?', 'as_of_date': '2026-06-30'} for i in range(94)]


def test_production94_run_is_reference_blind_until_every_terminal(evaluator, native_pipe, tmp_path):
    from src.plan.pipeline import PlanConfig
    cfg = PlanConfig(**json.loads((FROZEN / 'research/v48-goal/candidate-config.json').read_text()))
    class ScriptedLLM:
        def __init__(self):
            self.calls = 0
            self.reference_open = False
            self.lock = threading.Lock()
        def chat(self, messages, **kwargs):
            assert not self.reference_open
            assert kwargs['temperature'] == .6 and kwargs['max_tokens'] == 4096 and kwargs['thinking'] is True
            assert kwargs['response_format']['type'] == 'json_schema'
            assert all('gold' not in m for m in messages)
            with self.lock:
                self.calls += 1
            return {'content': '{"type":"number","measure":"revenue","period":{"kind":"all"}}',
                    'finish_reason': 'stop', 'prompt_tokens': 10, 'completion_tokens': 10, 'reasoning_tokens': 0}
    client = ScriptedLLM()
    native_pipe.llm = client
    def references():
        assert client.calls == 188
        client.reference_open = True
        return {q['id']: {'type': 'number', 'answer': 300} for q in questions()}
    result = evaluator.run_blind(native_pipe, questions(), cfg, tmp_path, 'toy-run', workers=4,
        reference_loader=references, unchanged=lambda: True, infra_retries=0)
    assert result['all'] == {'n': 94, 'correct': 94, 'wrong': 0, 'abstain': 0, 'PA': 1.0}
    assert result['reference_first_opened_after_all_terminal'] is True


def test_missing_teacher_loss_case_still_counts_as_wrong_in94(evaluator):
    predictions = {q['id']: {'type': 'number', 'answer': 300} for q in questions()}
    predictions['v93'] = {'type': 'unanswerable'}
    references = {q['id']: {'type': 'number', 'answer': 300} for q in questions()}
    result = evaluator.score_predictions(predictions, references)
    assert result['all'] == {'n': 94, 'correct': 93, 'wrong': 1, 'abstain': 0, 'PA': 92/94}


def test_foreign_run_changed_question_and_reference_stamps_are_rejected(evaluator, tmp_path):
    from src.plan.run_identity import question_digest
    q = questions()[0]
    row = {**q, 'run_id': 'run', 'data_version': '8:36', 'question_hash': question_digest(q), 'status': 'answered'}
    path = tmp_path / 'journal.jsonl'
    for fault in ('run', 'question', 'gold'):
        changed = deepcopy(row)
        if fault == 'run':
            changed['run_id'] = 'foreign'
        if fault == 'question':
            changed['question'] += ' changed'
        if fault == 'gold':
            changed['gold'] = {'type': 'number', 'answer': 300}
        path.write_text(json.dumps(changed) + '\n')
        with pytest.raises(ValueError):
            evaluator.latest(path, questions(), 'run')


def test_terminal_question_cannot_be_retried(evaluator, tmp_path):
    from src.plan.run_identity import question_digest
    q = questions()[0]
    row = {**q, 'run_id': 'run', 'data_version': '8:36', 'question_hash': question_digest(q), 'status': 'answered'}
    path = tmp_path / 'journal.jsonl'
    path.write_text((json.dumps(row) + '\n') * 2)
    with pytest.raises(ValueError, match='terminal_question_retried'):
        evaluator.latest(path, questions(), 'run')


def test_adapter_model_card_must_bind_the_verified_base(evaluator):
    base = {'id': 'base', 'root': 'google/gemma-4-12B-it', 'parent': None}
    control = {'base_alias': 'base', 'expected_base_root': 'google/gemma-4-12B-it', 'adapter': {'root': '/adapter'}}
    with pytest.raises(ValueError, match='adapter_parent'):
        evaluator.validate_served(base, {'id': 'adapter', 'root': '/adapter', 'parent': 'other-base'}, control, 'adapter', 'adapter')


def test_paired_analysis_refuses_incomplete_or_changed_controls(evaluator):
    base = {'all_terminal_noninfra': True, 'common_id': 'same', 'question_ids': ['q'], 'arm': 'base'}
    adapter = {**base, 'arm': 'adapter'}
    evaluator.require_pair(base, adapter)
    for changes in ({'all_terminal_noninfra': False}, {'common_id': 'different'}, {'question_ids': []}):
        with pytest.raises(ValueError):
            evaluator.require_pair(base, {**adapter, **changes})


def request_record(message_hash='a'*64, schema_hash='b'*64, third=False):
    samples=[]
    for i in range(3 if third else 2):
        samples.append({'i':i,'attempts':[{'attempt_index':0,'mode':'initial',
            'seed':zlib.crc32(f'q|{i}'.encode()),'thinking':True,'requested_max_tokens':4096,
            'temperature':.6,'output_mode':'json_schema','message_hash':message_hash,'schema_hash':schema_hash}]})
    return {'id':'q','samples':samples}


def test_actual_initial_request_drift_is_rejected_despite_equal_file_controls(evaluator):
    result=evaluator.compare_initial_requests([request_record()],[request_record(message_hash='c'*64)])
    assert not result['matched']
    assert len(result['prompt_or_schema_or_settings_drift'])==2


def test_adaptive_third_sample_is_an_outcome_not_a_prompt_control_failure(evaluator):
    result=evaluator.compare_initial_requests([request_record()],[request_record(third=True)])
    assert result['matched'] and result['adaptive_third_sample_only_in_adapter']==[['q',2]]


def test_deterministic_bypass_changes_cannot_be_attributed_to_adapter(evaluator):
    base={'id':'q','samples':[],'status':'source_plan','prediction':{'type':'number','answer':1}}
    adapter={**base,'prediction':{'type':'number','answer':2}}
    result=evaluator.compare_initial_requests([base],[adapter])
    assert not result['matched'] and result['deterministic_bypass_mismatches']==['q']


@pytest.mark.parametrize('entry', ['prepare', 'arm', 'paired'])
@pytest.mark.parametrize('fault', ['no_demonstrations', 'fewer_samples', 'changed_source_freeze'])
def test_config_or_source_freeze_drift_is_rejected_before_external_access(evaluator, tmp_path, monkeypatch, entry, fault):
    # These break the old contract: a self-declared 29f header plus a snapshot of
    # changed bytes must not certify the original V48 experiment configuration.
    ev = evaluator
    if entry == 'prepare':
        spec = importlib.util.spec_from_file_location('validation_prepare_test', Path(__file__).with_name('prepare.py'))
        prepare = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(prepare)
        ev = prepare.ev
    source = tmp_path / 'source'
    destination = source / 'research/v48-goal'
    destination.mkdir(parents=True)
    for name in ('candidate-config.json', 'source-freeze.json'):
        shutil.copy2(FROZEN / 'research/v48-goal' / name, destination / name)
    if fault == 'changed_source_freeze':
        path = destination / 'source-freeze.json'
        changed = json.loads(path.read_text())
        changed['research/v48-goal/candidate-config.json'] = '0' * 64
    else:
        path = destination / 'candidate-config.json'
        changed = json.loads(path.read_text())
        changed['n_examples' if fault == 'no_demonstrations' else 'n_samples'] = 0 if fault == 'no_demonstrations' else 2
    path.write_text(json.dumps(changed) + '\n')
    receipt = ROOT / 'research/goal096/runs/v48/native-training/replay/summary.json'
    native = json.loads(receipt.read_text())
    inputs = dict(source_root=str(source), source_freeze_sha256=ev.FREEZE,
        config_sha256=ev.CONFIG, retrieval_pool_sha256=ev.POOL, model_revision=ev.REVISION,
        native_receipt=str(receipt), native_receipt_sha256=ev.sha(receipt),
        dataset_manifest_sha256=native['dataset_manifest_sha256'], model_root=str(tmp_path / 'model'),
        fixed_files={str(p):ev.sha(p) for p in destination.iterdir()})
    inputs_path, control_path = tmp_path / 'inputs.json', tmp_path / 'serving.json'
    ev.write(inputs_path, inputs)
    ev.write(control_path, {})
    args = Namespace(source_root=source, native_bundle=ROOT / 'local/goal096-native-parity/bundle-v1',
        native_work=tmp_path / 'work', native_dataset=ROOT / 'research/goal096/runs/v48/native-training/dataset',
        dev_split=tmp_path / 'dev', native_receipt=receipt, native_receipt_sha256=ev.sha(receipt),
        model_root=tmp_path / 'model', output=tmp_path / 'out',
        inputs=inputs_path, inputs_sha256=ev.sha(inputs_path),
        serving_controls=control_path, serving_controls_sha256=ev.sha(control_path))
    def external_access(*args, **kwargs):
        raise RuntimeError('config drift reached model/adapter artifact access')
    monkeypatch.setattr(ev, 'import_source', lambda root: None)
    monkeypatch.setattr(ev, 'check_model_files', external_access)
    monkeypatch.setattr(ev, 'check_adapter', external_access)
    reason = 'artifact_pin:.*' + path.name
    if fault == 'changed_source_freeze':
        reason += '|source_freeze_pin'
    with pytest.raises(ValueError, match=reason):
        if entry == 'prepare':
            prepare.build(args)
        elif entry == 'arm':
            ev.run_arm(args)
        else:
            ev.run_paired(args)
    assert not args.output.exists()


def test_frozen_config_accepts_the_original_sample_and_demonstration_controls(evaluator):
    cfg = evaluator.frozen_config(FROZEN)
    assert cfg['n_samples'] == 3 and cfg['n_examples'] == 2


def test_even_a_pinned_source_manifest_must_bind_the_expected_config(evaluator, tmp_path, monkeypatch):
    destination = tmp_path / 'research/v48-goal'
    destination.mkdir(parents=True)
    manifest = destination / 'source-freeze.json'
    manifest.write_text(json.dumps({'research/v48-goal/candidate-config.json':'0' * 64}) + '\n')
    shutil.copy2(FROZEN / 'research/v48-goal/candidate-config.json', destination / 'candidate-config.json')
    # Isolate the entry-consistency guard after the independent manifest hash
    # guard. A correctly hashed but incompatible manifest cannot redefine 29f.
    monkeypatch.setattr(evaluator, 'FREEZE', evaluator.sha(manifest))
    with pytest.raises(ValueError, match='frozen_config_manifest_entry'):
        evaluator.frozen_config(tmp_path)
