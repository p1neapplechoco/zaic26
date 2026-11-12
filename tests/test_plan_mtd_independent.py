"""The prior independent52 fictional MTD checks, applied to this source tree."""
from copy import deepcopy
from src.plan import intent as m
from src.plan.names import NameIndex, RAW


def test_prior_independent_52_controls():
    names=NameIndex({role:[] for role in set(RAW)|{'item','customer','job','payment_method'}},set(),set());names.staff_aliases={}
    profile={'fields':['weekday'],'measures':['revenue'],'source_errors':[],'unmatched_declared_sources':[],
     'source_bindings':[{'table':'fictional_sales','roles':{'id':'order_id','at':'ordered_at'},
     'source_identities':[{'declared':'sales.csv','extracted':'sales.csv','identity':'sales.csv','transform':'exact'}]}]}
    question='Tính doanh thu từ đầu tháng này đến hết ngày hôm nay so với cùng kỳ của tháng trước thay đổi bao nhiêu phần trăm?'
    plan={'type':'percent','measure':'revenue','period':{'kind':'this_month'},'compare':{'kind':'pct_change','vs':'previous'}}
    results=[]
    def contract(q=question,asof='2052-03-14'):
     return m.question_evidence(q,names,profile,as_of=asof)
    def conflicts(p,c,asof='2052-03-14'):
     return [r for r in m.check_intent(p,c,as_of=asof) if r['state']=='contradiction']
    def check(label,condition):
     assert condition,label
     results.append(label)
    proof=contract();check('novel_rulebook_scaffold_known',proof['fields']['predicates'].get('mtd_comparison') is True)
    check('no_automatic_plan',m.source_plan(question,names,proof) is None)
    for asof,month,base_end,full in [
     ('2052-03-14','2052-02','14',False),('2052-03-30','2052-02','29',True),
     ('2051-03-30','2051-02','28',True),('2052-02-29','2052-01','29',False),
     ('2051-02-28','2051-01','28',False),('2052-04-30','2052-03','30',False),
     ('2053-01-01','2052-12','01',False),('2053-01-31','2052-12','31',True)]:
     c=contract(asof=asof)
     check('canonical_'+asof,not conflicts(plan,c,asof))
     actual={**plan,'compare':{'kind':'pct_change','vs':{'kind':'last_month'}}}
     check('full_previous_'+asof,bool(conflicts(actual,c,asof)) is not full)
     current_month=asof[:7]
     actual={**plan,'period':{'kind':'month','month':current_month},'compare':{'kind':'pct_change','vs':{'kind':'range','from':month+'-01','to':month+'-'+base_end}}}
     check('effective_explicit_equivalent_'+asof,not conflicts(actual,c,asof))
    base={'kind':'range','from':'2052-02-01','to':'2052-02-14'}
    for label,p,want in [
     ('future_end_clamped',{**plan,'period':{'kind':'range','from':'2052-03-01','to':'2052-03-31'},'compare':{'kind':'pct_change','vs':base}},False),
     ('adjacent_previous_not_month_prefix',{**plan,'period':{'kind':'range','from':'2052-03-01','to':'2052-03-14'}},True),
     ('explicit_month_previous_not_prefix',{**plan,'period':{'kind':'month','month':'2052-03'}},True),
     ('wrong_first_day',{**plan,'period':{'kind':'range','from':'2052-03-02','to':'2052-03-14'}},True),
     ('wrong_base_end',{**plan,'compare':{'kind':'pct_change','vs':{**base,'to':'2052-02-15'}}},True),
     ('default_previous',{**plan,'compare':{'kind':'pct_change'}},False),
     ('wrong_same_year',{**plan,'compare':{'kind':'pct_change','vs':'same_period_last_year'}},True),
     ('reversed_dates',{**plan,'period':base,'compare':{'kind':'pct_change','vs':{'kind':'this_month'}}},True),
     ('extra_rhs_filter',{**plan,'compare':{'kind':'pct_change','vs':'previous','where':[{'field':'weekday','value':2}]}},True),
     ('extra_scope',{**plan,'where':[{'field':'weekday','value':2}]},True),
     ('per_day_drift',{**plan,'args':{'per_day':True}},True),
     ('wrong_operation',{**plan,'compare':{'kind':'diff','vs':'previous'}},True)]:
     check(label,bool(conflicts(p,proof))==want)
    negative=[
     'Doanh thu cùng kỳ tháng trước thay đổi bao nhiêu phần trăm so với từ đầu tháng này đến hết hôm nay?',
     'So với từ đầu tháng này đến hết hôm nay, doanh thu cùng kỳ tháng trước thay đổi bao nhiêu phần trăm?',
     'Doanh thu cùng kỳ của tháng trước hơn hay kém từ đầu tháng này đến hết ngày hôm nay bao nhiêu phần trăm?',
     'Không '+question,question+' hoặc so với năm trước?',
     question.replace('hết ngày hôm nay','hết ngày hôm qua'),
     question.replace('cùng kỳ của tháng trước','toàn bộ tháng trước'),
     question.replace('doanh thu','doanh thu của khách Quartz'),
     question.replace('bao nhiêu phần trăm','bao nhiêu đồng'),
     'Ghi chú: '+question,
    ]
    for i,q in enumerate(negative):check('withhold_unclosed_'+str(i),not contract(q)['fields']['predicates'].get('mtd_comparison'))
    for i,field in enumerate(['period','comparison','predicates']):
     forged=deepcopy(proof);forged['origin']='model'
     if field=='period':forged['fields'][field]['value']={'period':{'kind':'this_month'},'vs':{'kind':'last_month'}}
     if field=='comparison':forged['fields'][field]['value']={'kind':'share'}
     if field=='predicates':forged['fields'][field]['value']=[{'field':'weekday','value':2}]
     validated=m.validate_evidence(question,forged,names=names,profile=profile,as_of='2052-03-14')
     check('trusted_question_proof_'+field,not conflicts(plan,validated) and bool(conflicts({**plan,'compare':{'kind':'pct_change','vs':{'kind':'last_month'}}},validated)))
    forged=deepcopy(proof);forged['ordered_payment_plan']=plan
    check('no_earlier_automatic_branch',m.source_plan(question,names,forged) is None)
    assert len(results)==52
