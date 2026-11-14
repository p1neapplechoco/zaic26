"""Fictional runner boundaries; no model service, credentials, or receiving labels."""
import importlib.util
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from types import ModuleType,SimpleNamespace

import pytest


HERE = Path(__file__).resolve().parent


def load(name):
    path = HERE/(name+'.py')
    assert path.exists(), 'native stock-teacher runner is not implemented'
    spec = importlib.util.spec_from_file_location('stock_teacher_test_'+name,path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_complete_lines_preserve_journal_without_partial_tail():
    module = load('checkpoint')
    assert module.complete_lines(b'{"id":"one"}\n{"id":') == b'{"id":"one"}\n'
    assert module.completed_count({'runs/teachers/records.jsonl':b'{"id":"one"}\n{"id":"one"}\n'},'teachers') == 1


@pytest.fixture(scope='module')
def source_and_teachers(tmp_path_factory):
    root=tmp_path_factory.mktemp('teacher-runner-source')
    original=HERE.parent/'v45-lot-stock-20261115'
    for name in ('build_candidate','stock_arg_contract'):
        spec=importlib.util.spec_from_file_location('runner_fixture_'+name,original/(name+'.py'))
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        if name=='build_candidate': module.build_candidate(root/'source')
        else: module.apply_stock_arg_contract(root/'source')
    shutil.copytree(HERE/'certified',root/'teachers')
    return root


@pytest.fixture
def runtime(tmp_path,monkeypatch,source_and_teachers):
    module=load('study')
    (tmp_path/'source').symlink_to(source_and_teachers/'source',target_is_directory=True)
    shutil.copytree(source_and_teachers/'teachers',tmp_path/'teachers')
    parent=tmp_path/'parent';parent.mkdir()
    rows=[dict(id=f'fictional_{i}',business_id=module.BUSINESSES[i//10],question='Invented receiving question.',as_of_date='2041-01-01') for i in range(20)]
    rows += [dict(id=f'other_{i}',business_id='other_business',question='Other invented input.',as_of_date='2041-01-01') for i in range(80)]
    questions=parent/'questions.jsonl';questions.write_text(''.join(json.dumps(r)+'\n' for r in rows))
    split=tmp_path/'train20/split';split.mkdir(parents=True)
    (split/'questions.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows[:20]))
    (split/'calendar.csv').write_text('date\n2041-01-01\n');(split/'rulebook.md').write_text('Invented rules.')
    for business in module.BUSINESSES:
        folder=parent/'data'/business;folder.mkdir(parents=True)
        (folder/'README.md').write_text('Invented raw source.')
        (split/'data').mkdir(exist_ok=True)
        (split/'data'/business).symlink_to(folder,target_is_directory=True)
    proof=parent/'preparation-parity.json'
    proof.write_text(json.dumps({'profile_changes':{b:{'certificate':{'status':'available'}} for b in module.BUSINESSES}}))
    prepared={}
    for business in [*module.BUSINESSES,*[f'other_{i}' for i in range(8)]]:
        for folder,suffix in [('db','.duckdb'),('db','.meta.json'),('sem','.sem.duckdb'),('sem','.semantic.json')]:
            relative=f'{folder}/{business}{suffix}'
            if business in module.BUSINESSES:
                p=parent/'prepared'/relative;p.parent.mkdir(parents=True,exist_ok=True)
                p.write_text(json.dumps({'fingerprint':[8]}) if suffix=='.meta.json' else
                    json.dumps({'version':37,'status':'ok','profile':{'capabilities':{'lot_stock':{'status':'available'}}}}) if suffix=='.semantic.json' else 'fictional database')
                link=tmp_path/'prepared'/relative;link.parent.mkdir(parents=True,exist_ok=True);link.symlink_to(p)
                prepared[relative]=module.sha(p)
            else: prepared[relative]='f'*64
    receipt=parent/'candidate-prepare.json';receipt.write_text(json.dumps({'status':'COMPLETE','prepared':prepared,'split':module.linked_tree(split)}))
    monkeypatch.setattr(module,'PARENT_QUESTIONS_SHA',module.sha(questions))
    monkeypatch.setattr(module,'SELECTION_PROOF_SHA',module.sha(proof))
    monkeypatch.setattr(module,'PARENT_PREPARATION_SHA',module.sha(receipt))
    module.write_input_manifest(tmp_path,questions,proof,receipt)
    return module,tmp_path


def test_full_preflight_accepts_exact_business_only_cohort_and_linked_prepared_subset(runtime):
    module,root=runtime
    result=module.validate(root)
    assert len(result['questions'])==20 and result['businesses']==list(module.BUSINESSES)
    assert len(result['snapshot']['prepared'])==8
    assert result['teacher_manifest']['row_count']==242


@pytest.mark.parametrize('change',['question','prepared','pool','certificate','source','raw_rehashed'])
def test_changed_cohort_cache_or_certificate_stops_preflight(runtime,change):
    module,root=runtime
    if change=='question':
        p=root/'train20/split/questions.jsonl';rows=[json.loads(s) for s in p.read_text().splitlines()];rows[0]['question']='Changed';p.write_text(''.join(json.dumps(r)+'\n' for r in rows))
    elif change=='prepared': (root/'prepared/db'/f'{module.BUSINESSES[0]}.duckdb').write_text('changed')
    elif change=='pool': (root/'teachers/examples.jsonl').write_text('foreign pool')
    elif change=='certificate': (root/'teachers/certification.json').write_text('{}')
    elif change=='raw_rehashed':
        (root/'train20/split/data'/module.BUSINESSES[0]/'README.md').write_text('Changed raw source.')
        p=root/'input-manifest.json';value=json.loads(p.read_text());value['split_sha256']=module.linked_tree(root/'train20/split');p.write_text(json.dumps(value))
    else:
        (root/'source').unlink();shutil.copytree(HERE.parent/'v45-lot-stock-20261115/runs/native-v2/candidate-source',root/'source')
        (root/'source/src/plan/extra.py').write_text('foreign = True')
    with pytest.raises((ValueError,AssertionError,KeyError)):
        module.validate(root)


def test_launcher_environment_excludes_credentials_and_uses_one_gpu(tmp_path,monkeypatch):
    module=load('launcher')
    monkeypatch.setenv('HF_TOKEN','fictional-secret');monkeypatch.setenv('OPENAI_API_KEY','fictional-secret')
    argv,env=module.command(tmp_path)
    assert argv[:8]==['unshare','--user','--map-root-user','--mount','--net','--pid','--fork','--mount-proc']
    assert 'HF_TOKEN' not in env and 'OPENAI_API_KEY' not in env
    assert env['TENSOR_PARALLEL_SIZE']=='1' and env['HF_HUB_OFFLINE']=='1'


def test_worker_preflight_precedes_model_runtime_initialization(tmp_path,monkeypatch):
    module=load('worker')
    monkeypatch.setattr(module,'ROOT',tmp_path)
    def reject(root): raise ValueError('teacher certificate rejected')
    monkeypatch.setattr(module,'validate',reject)
    monkeypatch.setattr(module,'initialize',lambda root:pytest.fail('GPU initialized'))
    with pytest.raises(ValueError,match='teacher certificate rejected'): module.main()


def test_native_runtime_recertifies_all_four_teachers_before_model(source_and_teachers):
    module=load('study')
    result=module.recertify(source_and_teachers,Path('/home/pineapple/Desktop/projects/zaic26/.venv/bin/python'))
    assert result['status']=='VERIFIED' and result['native_process_exit']==0
    assert result['cache_version']==8 and result['semantic_version']==37
    assert result['certification']['certified_count']==4
    assert result['certification']['base_input_sha256']==module.tree_hashes(source_and_teachers/'teachers/split')


def test_isolated_arm_loads_local_modules_before_input_gate():
    process=subprocess.run([str(Path('/home/pineapple/Desktop/projects/zaic26/.venv/bin/python')),
        '-I','-B',str(HERE/'run_arm.py'),'--arm','baseline'],capture_output=True,text=True)
    assert process.returncode!=0
    assert 'input-manifest.json' in process.stderr
    assert 'ModuleNotFoundError' not in process.stderr


def test_terminal_checkpoint_keeps_exit_and_parent_binding_without_database_copy(tmp_path,monkeypatch):
    module=load('checkpoint');uploaded=[]
    class Api:
        def __init__(self,token): assert token=='fictional-credential'
        def repo_info(self,repo): return SimpleNamespace(private=True)
        def upload_file(self,**kwargs): uploaded.append(kwargs);return SimpleNamespace(oid='fictional-revision')
    hub=ModuleType('huggingface_hub');hub.HfApi=Api
    monkeypatch.setitem(sys.modules,'huggingface_hub',hub)
    monkeypatch.setenv('HF_TOKEN','fictional-credential')
    monkeypatch.setattr(module,'__file__',str(tmp_path/'checkpoint.py'))
    (tmp_path/'worker-exit.json').write_text('{"returncode":7}')
    (tmp_path/'state.json').write_text('{"phase":"FAILED"}')
    binding={'prepared_sha256':{'db/fictional.duckdb':'a'*64},'parent_prepared_checkpoint':{'archive_sha256':'b'*64}}
    (tmp_path/'input-manifest.json').write_text(json.dumps(binding))
    raw=tmp_path/'train20/split';raw.mkdir(parents=True);(raw/'questions.jsonl').write_text('{"id":"invented"}\n')
    prepared=tmp_path/'prepared/db';prepared.mkdir(parents=True);(prepared/'fictional.duckdb').write_bytes(b'never archive this database')
    out=tmp_path/'runs/baseline';out.mkdir(parents=True);(out/'records.jsonl').write_bytes(b'{"id":"one"}\n{"id":')
    module.main()
    assert len(uploaded)==1 and '/v45-stock-teachers/' in uploaded[0]['path_in_repo']
    assert '/train20-v1/checkpoints/001-000-FAILED-1.tar.gz' in uploaded[0]['path_in_repo']
    with tarfile.open(fileobj=io.BytesIO(uploaded[0]['path_or_fileobj']),mode='r:gz') as archive:
        names=archive.getnames();receipt=json.load(archive.extractfile('checkpoint.json'))
        assert json.load(archive.extractfile('worker-exit.json'))['returncode']==7
    assert 'train20/split/questions.jsonl' in names and not any(n.startswith('prepared/') for n in names)
    assert receipt['prepared_sha256']==binding['prepared_sha256'] and receipt['parent_prepared_checkpoint']==binding['parent_prepared_checkpoint']

