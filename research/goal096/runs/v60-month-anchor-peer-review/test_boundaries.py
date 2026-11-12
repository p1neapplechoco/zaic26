"""Independent fictional V60 ownership controls; no benchmark wording or data."""
from pathlib import Path
import hashlib
import pytest
from src.plan import intent
from src.plan.names import NameIndex,RAW
PIN='b097ad23152668f9f12c32e370a9f60b3dcd210847206c65d134917041316322'

def names(role=None,label=None):
 n=NameIndex({k:[] for k in set(RAW)|{'item','customer','job','payment_method'}},set(),set());n.staff_aliases={}
 if role:n.pairs[role].append((label,'fictional_identity'))
 return n

@pytest.mark.parametrize('question,names_',[
 ('Doanh thu mẫu T4/2040 so với tháng trước chênh lệch bao nhiêu?',names('model','T4/2040')),
 ('Doanh thu T4/2040 so với tháng trước chênh lệch bao nhiêu?',names('item','T4/2040')),
 ('Giải thích câu doanh thu tháng 4/2040 so với tháng trước chênh lệch bao nhiêu?',names()),
 ('Đừng tính doanh thu tháng 4/2040 so với tháng trước chênh lệch bao nhiêu?',names()),
])
def test_literal_meta_and_negative_spans_cannot_be_new_trusted_periods(question,names_):
 assert hashlib.sha256(Path(intent.__file__).read_bytes()).hexdigest()==PIN
 checked=intent.validate_evidence(question,intent.unknown_contract('model'),names=names_,profile={},as_of='2042-10-11')
 assert checked['fields']['period']['state']=='unknown'


@pytest.mark.parametrize('extended',[False,True])
def test_real_deterministic_intent_call_enforces_query_anchor_without_model_validator(extended):
    from types import SimpleNamespace
    from src.plan.pipeline import PlanPipeline,PlanConfig
    from src.plan.rules import enabled_comparisons
    pipe=PlanPipeline.__new__(PlanPipeline)
    pipe.rulebook=(Path.cwd()/'data/train/rulebook.md').read_text()
    pipe.comparisons=enabled_comparisons(pipe.rulebook);pipe.cal=None
    profile={'measures':['revenue'],'fields':[],'source_errors':[],'unmatched_declared_sources':[]}
    pipe._sem_names=lambda biz:(SimpleNamespace(status='ok',profile=profile),names())
    def forbidden(*args,**kwargs):raise AssertionError('deterministic path attempted a model call')
    pipe.llm=SimpleNamespace(chat=forbidden)
    q={'id':'fictional_anchor','business_id':'fictional','question':'Doanh thu tháng 4/2040 so với tháng trước chênh lệch bao nhiêu?','as_of_date':'2042-10-11'}
    cfg=PlanConfig(intent_source='deterministic',intent_checks=True,extended_tools=extended)
    contract,telemetry=pipe._intent(q,cfg)
    assert telemetry is None and contract['origin']=='deterministic'
    assert contract['fields']['period']['value']=={'period':{'kind':'month','month':'2040-04'},'vs':'previous'}
    correct={'type':'number','measure':'revenue','period':{'kind':'month','month':'2040-04'},'compare':{'kind':'diff','vs':'previous'}}
    wrong={**correct,'compare':{'kind':'diff','vs':{'kind':'last_month'}}}
    assert not any(x['field']=='period' and x['state']=='contradiction' for x in intent.check_intent(correct,contract,as_of=q['as_of_date']))
    assert any(x['field']=='period' and x['state']=='contradiction' for x in intent.check_intent(wrong,contract,as_of=q['as_of_date']))
