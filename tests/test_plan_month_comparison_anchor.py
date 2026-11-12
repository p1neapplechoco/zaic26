"""Adjacent explicit-month comparisons own their previous month; fictional dates only."""
import pytest
from src.plan import intent,periods

ASOF='2042-10-11'
def request(month):return f'Doanh thu tháng {month} so với tháng trước chênh lệch bao nhiêu?'
def evidence(q):return intent.question_evidence(q,None,{},as_of=ASOF)
def spec(month,vs):return {'type':'number','measure':'revenue','period':{'kind':'month','month':month},'compare':{'kind':'diff','vs':vs}}
def conflicts(p,c):return [f for f in intent.check_intent(p,c,as_of=ASOF) if f['state']=='contradiction']

@pytest.mark.parametrize('month,current,prior',[
 ('2040-04',('2040-04-01','2040-04-30'),('2040-03-01','2040-03-31')),
 ('2040-01',('2040-01-01','2040-01-31'),('2039-12-01','2039-12-31')),
 ('2040-03',('2040-03-01','2040-03-31'),('2040-02-01','2040-02-29')),
 ('2041-03',('2041-03-01','2041-03-31'),('2041-02-01','2041-02-28')),
])
def test_previous_is_relative_to_requested_month_not_execution_asof(month,current,prior):
 q=request(month[5:]+'/'+month[:4]);c=evidence(q)
 assert c['fields']['period']['value']=={'period':{'kind':'month','month':month},'vs':'previous'}
 assert tuple(map(str,periods.resolve({'kind':'month','month':month},ASOF)))==current
 assert tuple(map(str,periods.previous({'kind':'month','month':month},ASOF)))==prior
 assert not conflicts(spec(month,'previous'),c)
 assert not conflicts(spec(month,{'kind':'range','from':prior[0],'to':prior[1]}),c)
 assert any(f['field']=='period' for f in conflicts(spec(month,{'kind':'last_month'}),c))

@pytest.mark.parametrize('phrase',['th 4/40','th4/2040','T4/2040','tháng 4 năm 2040'])
def test_existing_explicit_month_forms_share_one_anchor(phrase):
 c=evidence(f'Doanh thu {phrase} so với tháng trước chênh lệch bao nhiêu?')
 assert c['fields']['period']['value']=={'period':{'kind':'month','month':'2040-04'},'vs':'previous'}

@pytest.mark.parametrize('question,expected',[
 ('Doanh thu tháng này so với tháng trước chênh lệch bao nhiêu?',{'period':{'kind':'this_month'},'vs':{'kind':'last_month'}}),
 ('Doanh thu tháng trước so với tháng 4/2040 chênh lệch bao nhiêu?',{'period':{'kind':'last_month'},'vs':{'kind':'month','month':'2040-04'}}),
 ('Doanh thu tháng 4/2040 so với tháng 2/2040 chênh lệch bao nhiêu?',{'period':{'kind':'month','month':'2040-04'},'vs':{'kind':'month','month':'2040-02'}}),
 ('Doanh thu quý 2/2040 so với tháng trước chênh lệch bao nhiêu?',{'period':{'kind':'quarter','q':2,'year':2040},'vs':{'kind':'last_month'}}),
 ('Doanh thu ngày 02/04/2040 so với tháng trước chênh lệch bao nhiêu?',{'period':{'kind':'day','date':'2040-04-02'},'vs':{'kind':'last_month'}}),
 ('Doanh thu tháng 4/2040 so với tuần trước chênh lệch bao nhiêu?',{'period':{'kind':'month','month':'2040-04'},'vs':{'kind':'last_week'}}),
])
def test_deictic_reverse_explicit_and_other_period_kinds_remain_native(question,expected):assert evidence(question)['fields']['period']['value']==expected

@pytest.mark.parametrize('question',[
 'Doanh thu tháng 4/2040 tăng hay giảm bao nhiêu phần trăm so với tháng trước?',
 'Doanh thu tháng 4/2040 so với tháng trước tính theo thời điểm hiện tại chênh lệch bao nhiêu?',
 'Doanh thu tháng 4/2040 so với tháng trước tính theo ngày hiện tại chênh lệch bao nhiêu?',
 'Doanh thu tháng 4/2040 so với tháng trước chênh lệch bao nhiêu? Đồng thời liệt kê khách.',
 'Doanh thu tháng 4/2040 so với tháng trước; đồng thời liệt kê khách.',
 'Doanh thu tháng 4/2040 so với tháng trước rồi sau đó liệt kê khách.',
])
def test_nonadjacent_asof_or_other_clause_does_not_gain_an_anchor(question):assert evidence(question)['fields']['period']['state']=='unknown'


def test_deterministic_fix_does_not_promote_an_unknown_model_contract():
 q=request('4/2040')
 checked=intent.validate_evidence(q,intent.unknown_contract('model'),names=None,profile={},as_of=ASOF)
 assert checked['fields']['period']['state']=='unknown'
 assert checked['origin']=='model'
 assert intent.source_plan(q,None,checked) is None


@pytest.mark.parametrize('question,role,label',[
 ('Doanh thu mẫu T4/2040 so với tháng trước chênh lệch bao nhiêu?','model','T4/2040'),
 ('Doanh thu T4/2040 so với tháng trước chênh lệch bao nhiêu?','item','T4/2040'),
 ('Giải thích câu doanh thu tháng 4/2040 so với tháng trước chênh lệch bao nhiêu?',None,None),
 ('Đừng tính doanh thu tháng 4/2040 so với tháng trước chênh lệch bao nhiêu?',None,None),
])
def test_peer_literal_meta_and_negative_cases_cannot_promote_unknown_model_period(question,role,label):
 from src.plan.names import NameIndex,RAW
 names=NameIndex({key:[] for key in set(RAW)|{'item','customer','job','payment_method'}},set(),set());names.staff_aliases={}
 if role:names.pairs[role].append((label,'fictional_identity'))
 checked=intent.validate_evidence(question,intent.unknown_contract('model'),names=names,profile={},as_of=ASOF)
 assert checked['fields']['period']['state']=='unknown'
 assert checked['origin']=='model'
