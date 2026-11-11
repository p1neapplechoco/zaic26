"""CPU-only release derivation and base-service controls; no notebook/model calls."""
from argparse import Namespace
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope='module')
def builder():
    path = Path(__file__).with_name('build_release.py')
    assert path.exists(), 'base candidate builder is missing'
    return load(path, 'base_candidate_builder_tests')


@pytest.fixture
def inputs(builder, tmp_path):
    source = tmp_path/'source'
    for name,text in {'src/agent/data_layer.py':'CACHE_VERSION = 8\n',
                      'src/plan/semantic.py':'SEM_VERSION = 37\n',
                      'src/plan/intent.py':'# fictional isolated source\n'}.items():
        path=source/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(text)
    (source/'src/plan/examples.jsonl').write_bytes((ROOT/'src/plan/examples.jsonl').read_bytes())
    (source/'tests/fixtures').mkdir(parents=True)
    (source/'tests/test_fictional.py').write_text('def test_fictional():\n    assert True\n')
    (source/'tests/fixtures/fictional.json').write_text('{"fictional":true}\n')
    (source/'pytest.ini').write_text('[pytest]\ntestpaths = tests\n')
    junit=tmp_path/'full-tests.xml'
    junit.write_text('<testsuites><testsuite tests="1" failures="0" errors="0" skipped="0"><testcase name="test_fictional"/></testsuite></testsuites>')
    log=tmp_path/'full-tests.log';log.write_text('1 passed\n')
    launch=tmp_path/'FULL_TEST_LAUNCH.json'
    testfiles=builder.inventory(source/'tests','tests')
    tests={k:v for k,v in testfiles.items() if k.endswith('.py')}
    fixtures={k:v for k,v in testfiles.items() if not k.endswith('.py')}
    argv=['python','-m','pytest','-q','--junitxml='+str(junit)]
    launch.write_text(json.dumps({'source':builder.inventory(source/'src','src'),'tests':tests,
                                 'fixtures':fixtures,'argv':argv,'expected_minimum_passed':1}))
    receipt=tmp_path/'test-receipt.json'
    receipt.write_text(json.dumps({'source':builder.inventory(source/'src','src'),
        'status':'full_suite_passed','scope':'full_pytest_suite','tests':tests,'fixtures':fixtures,
        'test_config':{'pytest.ini':builder.sha(source/'pytest.ini')},'argv':argv,
        'launch_sha256':builder.sha(launch),'junit_sha256':builder.sha(junit),'log_sha256':builder.sha(log),
        'passed':1,'skipped':0,'failures':0,'errors':0}))
    service=tmp_path/'service.json'
    argv=['python','-m','vllm.entrypoints.cli.main','serve','google/gemma-4-12B-it',
          '--served-model-name','gemma-43c9d014b231-43c9d014b231','--revision',builder.REVISION,
          '--tokenizer-revision',builder.REVISION,'--dtype','bfloat16','--max-model-len','32768',
          '--max-num-seqs','48','--reasoning-parser','gemma4','--enable-lora']
    service.write_text(json.dumps({'pid':42,'pgid':42,'start_ticks':12345,'argv':argv}))
    raw=tmp_path/'raw.json';raw.write_text(json.dumps({'public_test':{'rulebook.md':'a'*64},'train':{}}))
    return Namespace(source_root=source,template_root=ROOT/'research/goal096/frozen-v48',
                     test_receipt=receipt,service_receipt=service,raw_freeze=raw,
                     label='candidate-test',remote_root='/marimo/zaic26-candidate-test',
                     remote_parent='/marimo/zaic26-v48',destination=tmp_path/'frozen',
                     output=tmp_path/'artifacts',prepare_only=False,preparation_receipt=None,
                     test_launch=launch,test_junit=junit,test_log=log)


def test_derivation_keeps_existing_runner_and_gates_sem37(builder, inputs):
    before=builder.inventory(inputs.template_root/'research/v48-goal','research/v48-goal')
    result=builder.build(inputs)
    directory=inputs.destination/'research/candidate-test'
    guard=load(directory/'candidate_guard.py','derived_base_guard')
    guard.verify_candidate(inputs.destination,check_engine=False)
    assert result['configuration_sha256']==builder.CONFIG
    assert result['corpus_rows']==238 and result['semantic_version']==37
    assert before==builder.inventory(inputs.template_root/'research/v48-goal','research/v48-goal')
    for name in ('prepare_candidate.py','runner_readiness.py','full_public.py','independent_public_score.py'):
        text=(directory/name).read_text()
        compile(text,str(directory/name),'exec')
        assert 'SEM36' not in text and 'research/v48-goal' not in text
    full=(directory/'full_public.py').read_text()
    assert 'gold=None' in full and 'reference_used_only_after_all_terminal' in full
    assert 'check_base_card(served)' in full and '8:37' in (directory/'independent_public_score.py').read_text()


def test_stale_source_tests_rejected_before_any_output(builder, inputs):
    (inputs.source_root/'src/plan/intent.py').write_text('# changed after tests\n')
    with pytest.raises(ValueError,match='source_tests_stale'):
        builder.build(inputs)
    assert not inputs.destination.exists() and not inputs.output.exists()


def test_sft_pool_cannot_replace_R0_even_with_same_row_count(builder, inputs):
    pool=inputs.source_root/'src/plan/examples.jsonl'
    pool.write_text(pool.read_text()+'\n')
    with pytest.raises(ValueError,match='R0_238'):
        builder.build(inputs)


def test_existing_destination_is_preserved(builder, inputs):
    inputs.destination.mkdir();(inputs.destination/'sentinel').write_text('preserve')
    with pytest.raises(ValueError,match='fresh_destination'):
        builder.build(inputs)
    assert (inputs.destination/'sentinel').read_text()=='preserve'


def test_guard_rejects_adapter_card_and_changed_config(builder, inputs):
    builder.build(inputs)
    directory=inputs.destination/'research/candidate-test'
    guard=load(directory/'candidate_guard.py','base_guard_rejection_tests')
    guard.check_base_card({'id':builder.MODEL,'root':'google/gemma-4-12B-it','parent':None})
    for card in ({'id':'goal096-v48-sft20','root':'/adapter','parent':builder.MODEL},
                 {'id':builder.MODEL,'root':'google/another-model','parent':None}):
        with pytest.raises(ValueError,match='base_model_card'):
            guard.check_base_card(card)
    (directory/'candidate-config.json').write_text('{}\n')
    with pytest.raises(ValueError,match='configuration_or_R0_corpus'):
        guard.verify_candidate(inputs.destination,check_engine=False)


def test_service_profile_revision_or_alias_substitution_rejected(builder, inputs):
    value=json.loads(inputs.service_receipt.read_text())
    builder.base_service(value)
    for flag in ('--revision','--tokenizer-revision','--served-model-name'):
        changed=dict(value,argv=value['argv'][:]);changed['argv'][changed['argv'].index(flag)+1]='foreign'
        with pytest.raises(ValueError,match='pinned_base_service'):
            builder.base_service(changed)


def test_preparation_only_capsule_cannot_enter_model_preflight(builder, inputs):
    launch={'source':builder.inventory(inputs.source_root/'src','src'),'status':'full_tests_running'}
    inputs.test_receipt.write_text(json.dumps(launch));inputs.prepare_only=True
    result=builder.build(inputs)
    assert result['source_test_gate']=='pending_no_model_calls'
    guard=load(inputs.destination/'research/candidate-test/candidate_guard.py','pending_source_guard')
    guard.verify_candidate(inputs.destination,check_engine=False)
    with pytest.raises(ValueError,match='full_source_tests_pending'):
        guard.verify_candidate(inputs.destination,check_engine=True)


def test_final_builder_rejects_preparation_under_different_source(builder, inputs, tmp_path):
    receipt=tmp_path/'native-preparation.json'
    receipt.write_text(json.dumps({'candidate_source':{'src/plan/intent.py':'foreign'},'semantic_version':37,
                                   'cache_version':8,'llm_calls':0,'question_or_answer_values_parsed':0}))
    inputs.preparation_receipt=receipt
    with pytest.raises(ValueError,match='prepared_candidate_source_mismatch'):
        builder.build(inputs)
    assert not inputs.destination.exists()


def test_focused_green_receipt_cannot_authorize_full_release(builder, inputs):
    receipt=json.loads(inputs.test_receipt.read_text())
    receipt.update(status='focused_suite_passed',scope='focused48',passed=48)
    inputs.test_receipt.write_text(json.dumps(receipt))
    with pytest.raises(ValueError,match='full_pytest_suite'):
        builder.build(inputs)
    assert not inputs.destination.exists()


def test_test_or_fixture_changes_after_full_launch_rejected(builder, inputs):
    for relative in ('tests/test_fictional.py','tests/fixtures/fictional.json'):
        path=inputs.source_root/relative;before=path.read_bytes();path.write_bytes(before+b'\n')
        with pytest.raises(ValueError,match='full_test_inventory'):
            builder.build(inputs)
        path.write_bytes(before)


def test_selected_test_paths_or_k_cannot_masquerade_as_full_suite(builder, inputs):
    original=json.loads(inputs.test_receipt.read_text())
    for added in (['-k','some_case'],['tests/test_fictional.py']):
        launch=json.loads(inputs.test_launch.read_text());launch['argv']=original['argv']+added
        inputs.test_launch.write_text(json.dumps(launch))
        receipt=dict(original,argv=launch['argv'],launch_sha256=builder.sha(inputs.test_launch))
        inputs.test_receipt.write_text(json.dumps(receipt))
        with pytest.raises(ValueError,match='full_suite_argv'):
            builder.build(inputs)


def test_cli_config_or_freeze_override_cannot_escape_candidate_pins(builder, inputs, tmp_path):
    builder.build(inputs)
    directory=inputs.destination/'research/candidate-test'
    guard=load(directory/'candidate_guard.py','actual_cli_pin_guard')
    guard.check_inference_inputs(inputs.destination,directory/'candidate-config.json',directory/'source-freeze.json')
    foreign=tmp_path/'foreign.json';foreign.write_text('{}\n')
    with pytest.raises(ValueError,match='actual_candidate_config_or_freeze'):
        guard.check_inference_inputs(inputs.destination,foreign,directory/'source-freeze.json')
    with pytest.raises(ValueError,match='actual_candidate_config_or_freeze'):
        guard.check_inference_inputs(inputs.destination,directory/'candidate-config.json',foreign)
