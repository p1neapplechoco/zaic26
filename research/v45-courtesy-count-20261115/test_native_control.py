"""Independent fictional source maps and original matched-context lifecycle."""
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / 'v45-request-contract-20261115'


def load(name, path):
    assert path.is_file(), 'native courtesy control is missing'
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value if isinstance(value, bytes) else (json.dumps(value)+'\n').encode())
    return sha(path)


@pytest.fixture
def trees(tmp_path):
    parent, child = tmp_path/'parent', tmp_path/'child'
    for root in (parent, child):
        for i in range(56): put(root/f'src/fictional_{i}.py', b'# same\n')
        put(root/'src/plan/intent.py', b'# old intent\n')
        put(root/'src/plan/examples.jsonl', b'{}\n')
    original = {p.relative_to(parent/'src').as_posix(): sha(p) for p in (parent/'src').rglob('*') if p.is_file()}
    freeze = {'src/'+n: p for n,p in original.items()}
    for root in (parent, child):
        put(root/'research/v45-goal/source-freeze.json', freeze)
        put(root/'research/v45-goal/candidate-config.json', {'fictional': True})
    put(child/'src/plan/intent.py', b'# approved courtesy intent\n')
    changed = {p.relative_to(child/'src').as_posix(): sha(p) for p in (child/'src').rglob('*') if p.is_file()}
    manifest = {'baseline_freeze_sha256': sha(parent/'research/v45-goal/source-freeze.json'),
        'configuration_sha256': sha(parent/'research/v45-goal/candidate-config.json'),
        'corpus_sha256': sha(parent/'src/plan/examples.jsonl'), 'production_files':58,
        'modified':['src/plan/intent.py'], 'added':[], 'cache_version':8, 'semantic_version':36,
        'files_sha256':{'src/'+n:p for n,p in changed.items()}}
    path = child/'candidate.json';put(path,manifest);put(child/'source-freeze.json',manifest['files_sha256'])
    def input_tree(root, **kwargs):
        return {p.relative_to(root).as_posix(): sha(p) for p in Path(root).rglob('*') if p.is_file()}
    def validate(source):
        assert Path(source)==parent
        if input_tree(parent/'src')!=original:raise ValueError('parent changed')
        return {'kind':'baseline','source_files':original,'source_file_count':58,'config':{'fictional':True},'pool_rows':[]}
    native = SimpleNamespace(__file__=str(OLD/'native_arm.py'),validate_source=validate,
        input_tree=input_tree,sha=sha,read=lambda p:json.loads(Path(p).read_bytes()),
        FREEZE_SHA=manifest['baseline_freeze_sha256'],CONFIG_SHA=manifest['configuration_sha256'],POOL_SHA=manifest['corpus_sha256'])
    return native,parent,child,path


def test_candidate_has_its_actual_58_map_and_does_not_impersonate_parent(trees):
    module=load('courtesy_control',HERE/'native_control.py');native,parent,child,path=trees
    checked=module.validate_source(native,parent,path,sha(path),child)
    assert checked['kind']=='candidate' and checked['source_file_count']==58
    assert checked['source_files']==native.input_tree(child/'src')
    assert checked['source_files']!=native.input_tree(parent/'src')
    assert module.validate_source(native,parent,path,sha(path),parent)['kind']=='baseline'


@pytest.mark.parametrize('damage',['manifest_pin','intent','other_source','freeze','configuration','pool','parent'])
def test_unapproved_source_or_manifest_change_is_rejected(trees,damage):
    module=load('courtesy_control',HERE/'native_control.py');native,parent,child,path=trees;pin=sha(path)
    if damage=='manifest_pin':pin='0'*64
    elif damage=='intent':put(child/'src/plan/intent.py',b'# unapproved\n')
    elif damage=='other_source':put(child/'src/fictional_0.py',b'# changed\n')
    elif damage=='freeze':put(child/'source-freeze.json',{})
    elif damage=='configuration':put(child/'research/v45-goal/candidate-config.json',{})
    elif damage=='pool':put(child/'src/plan/examples.jsonl',b'{"changed":true}\n')
    else:put(parent/'src/fictional_0.py',b'# changed\n')
    with pytest.raises((ValueError,AssertionError)):module.validate_source(native,parent,path,pin,child)


def test_shared_hints_validate_parent_origin_while_actual_snapshot_keeps_child_and_restores_hooks(trees,tmp_path,monkeypatch):
    module=load('courtesy_control',HERE/'native_control.py');native,parent,child,path=trees
    matched=load('original_matched_context',OLD/'matched_arm.py')
    q={'id':'fictional_question','business_id':'fictional_shop','question':'Cho hỏi fictional body','as_of_date':'2038-06-09'}
    events=[]
    class Cache:
        def validate(self,kind,snapshot,questions,cohort):
            assert kind=='baseline' and snapshot['source']==native.input_tree(parent/'src')
            assert set(snapshot['fixed'])=={'original'} and questions==[q] and cohort=='train100'
            events.append('origin')
        def hints(self,question):
            if question!=q:raise ValueError('foreign question')
            return [{'value':'Cedar','score':1.0,'where':[]}]
    cache=Cache();monkeypatch.setattr(matched,'load_hints',lambda *args:cache)
    class Pipeline:
        def candidates(self,q):raise AssertionError('live hints must not run')
    monkeypatch.setitem(sys.modules,'src.plan.pipeline',SimpleNamespace(PlanPipeline=Pipeline))
    native.snapshot=lambda source,*args:{'source':native.input_tree(Path(source)/'src'),'split':{'questions':'a'},'prepared':{'db':'b'},'fixed':{'original':'c'}}
    native.source_imports=lambda source:{}
    native.load_helpers=lambda helpers:{'run_study':SimpleNamespace(load_questions=lambda split:[q])}
    native.coverage_case=lambda *args:{'new_proof_names':[],'contract':{}}
    hints=tmp_path/'hints.json';put(hints,{})
    hooks=(native.validate_source,native.snapshot,native.coverage_case,matched.load_hints,Pipeline.candidates)
    with pytest.raises(RuntimeError,match='exit context'):
        with module.controlled(native,matched,parent_source=parent,candidate_manifest=path,
            candidate_manifest_sha256=sha(path),hints=hints,hints_sha256=sha(hints),cohort='train100',
            source=child,split=tmp_path,prepared=tmp_path,helpers=tmp_path):
            assert events==['origin'] and Pipeline().candidates(q)[0]['value']=='Cedar'
            actual=native.snapshot(child,tmp_path,tmp_path,tmp_path)
            assert actual['source']==native.input_tree(child/'src')
            assert str(path.resolve()) in actual['fixed'] and str((HERE/'native_control.py').resolve()) in actual['fixed']
            with pytest.raises(ValueError):Pipeline().candidates({**q,'as_of_date':'2038-06-10'})
            put(hints,{'changed':True})
            with pytest.raises(ValueError):native.snapshot(child,tmp_path,tmp_path,tmp_path)
            raise RuntimeError('exit context')
    assert hooks==(native.validate_source,native.snapshot,native.coverage_case,matched.load_hints,Pipeline.candidates)


def test_only_owned_complete_current_debtor_count_is_annotated():
    module=load('courtesy_control',HERE/'native_control.py')
    q={'question':'Cho hỏi fictional full request','as_of_date':'2038-06-09'}
    known=lambda value:{'state':'known','value':value}
    fields={'measure':known('debt_left'),'period':known({'kind':'until','date':q['as_of_date']}),
        'grouping':known('customer'),'output':known({'type':'number','output':'count'}),
        'predicates':{**known([]),'exact':True,'debt_snapshot_cutoff':q['as_of_date']}}
    row={'new_proof_names':[],'contract':{'origin':'deterministic','fields':fields}}
    module.annotate(row,q,'candidate');assert row['new_proof_names']==['courtesy.debt_count']
    for question in ['Cho hoi fictional full request','Không Cho hỏi fictional full request','“Cho hỏi fictional full request”']:
        other={'new_proof_names':[],'contract':row['contract']};module.annotate(other,{**q,'question':question},'candidate');assert other['new_proof_names']==[]
    for key in fields:
        other={'new_proof_names':[],'contract':deepcopy(row['contract'])};other['contract']['fields'][key]['state']='unknown'
        module.annotate(other,q,'candidate');assert other['new_proof_names']==[]
    other={'new_proof_names':[],'contract':row['contract']};module.annotate(other,q,'baseline');assert other['new_proof_names']==[]
