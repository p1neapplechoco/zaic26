"""Fictional request-prefix ownership; no benchmark question or business strings."""
import pytest

from src.plan import intent
from test_plan_mtd_comparison import QUESTION, PROFILE, index, plan, conflicts


def proof(question, names=None, asof='2052-03-14', profile=None):
    return intent.question_evidence(question,index() if names is None else names,
                                    PROFILE if profile is None else profile,as_of=asof)


@pytest.mark.parametrize('prefix',['Xem giúp ','xem giup ','  XEM GIÚP  '])
def test_anchored_prefix_retains_original_offsets_and_prior_month_prefix(prefix):
    question=prefix+QUESTION;contract=proof(question)
    assert contract['fields']['period']['value']=={'period':{'kind':'this_month'},'vs':'previous'}
    assert contract['fields']['predicates'].get('mtd_comparison') is True
    assert contract['fields']['period']['evidence'][0]=={'source':'question','start':0,'end':len(question),'text':question}
    assert not conflicts(intent,plan(),contract)
    assert conflicts(intent,plan(compare={'kind':'pct_change','vs':{'kind':'last_month'}}),contract)
    assert intent.source_plan(question,index(),contract) is None


@pytest.mark.parametrize('question',[
    'Vui lòng xem giúp '+QUESTION,
    'Xem, giúp '+QUESTION,
    'Xem giúp xem giúp '+QUESTION,
    QUESTION+' Xem giúp',
    QUESTION.replace('Doanh thu','Doanh thu xem giúp'),
    'Không xem giúp '+QUESTION,
    'Ghi chú: Xem giúp '+QUESTION,
    'Xem giúp "'+QUESTION+'"',
    'Xem giúp '+QUESTION+' Và liệt kê hàng.',
    'Xem giúp tỷ lệ '+QUESTION,
    'Xem giúp '+QUESTION.replace('cùng kỳ tháng trước','toàn bộ tháng trước'),
    'Xem giúp doanh thu cùng kỳ tháng trước thay đổi bao nhiêu phần trăm so với từ đầu tháng này đến hết hôm nay?',
])
def test_unknown_misplaced_quoted_negated_and_multitask_prefixes_stay_unproved(question):
    assert not proof(question)['fields']['predicates'].get('mtd_comparison')


@pytest.mark.parametrize('role,label',[
    ('item','Xem'),('item','Xem giúp'),('customer','Giúp'),
    ('customer','Giúp Doanh thu - 0999999999'),('model','XemGiúp'),
    ('model','XemGiup'),('model','GiúpDoanhThu'),
])
def test_prefix_and_cross_boundary_source_names_veto_whole_question_proof(role,label):
    names=index();names.pairs[role].append((label,'fictional_identity'))
    assert not proof('Xem giúp '+QUESTION,names)['fields']['predicates'].get('mtd_comparison')


@pytest.mark.parametrize('kind',['staff','payment','customer_key'])
def test_prefix_alias_payment_class_and_customer_keys_are_not_erased(kind):
    names=index()
    if kind=='staff':names.staff_aliases['Xem giúp']='fictional_staff'
    elif kind=='payment':names.pmc.add('Giúp')
    else:names.ckeys.add('xem giup')
    assert not proof('Xem giúp '+QUESTION,names)['fields']['predicates'].get('mtd_comparison')


@pytest.mark.parametrize('asof',[None,'not-a-date'])
def test_courtesy_does_not_replace_missing_calendar_context(asof):
    assert not proof('Xem giúp '+QUESTION,asof=asof)['fields']['predicates'].get('mtd_comparison')


def test_courtesy_proof_is_rederived_for_model_origin_and_never_auto_answers():
    question='Xem giúp '+QUESTION;forged=proof(question);forged['origin']='model'
    forged['fields']['period']['value']={'period':{'kind':'this_month'},'vs':{'kind':'last_month'}}
    checked=intent.validate_evidence(question,forged,names=index(),profile=PROFILE,as_of='2052-03-14')
    assert checked['fields']['period']['value']=={'period':{'kind':'this_month'},'vs':'previous'}
    assert conflicts(intent,plan(compare={'kind':'pct_change','vs':{'kind':'last_month'}}),checked)
    deterministic=proof(question);deterministic['ordered_payment_plan']=plan()
    assert intent.source_plan(question,index(),deterministic) is None


@pytest.mark.parametrize('question,want',[
    ('Chớ '+QUESTION,False),
    ('Xem giúp chớ '+QUESTION,False),
    ('CHỚ '+QUESTION,False),
    ('Xem giúp CHỚ '+QUESTION,False),
    ('Cho mình '+QUESTION,True),
    ('Xem giúp cho '+QUESTION,True),
])
def test_raw_negation_cannot_be_folded_into_positive_request_preposition(question,want):
    assert bool(proof(question)['fields']['predicates'].get('mtd_comparison')) is want
