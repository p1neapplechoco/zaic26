"""Original-question scope stays authoritative when a failed plan is repaired."""
import json
from pathlib import Path
import unicodedata
import pytest

from src.plan.names import NameIndex
from src.plan.scope import check_scope
from src.plan.pipeline import PlanConfig, PlanPipeline
from src.plan.examples import ExamplePool
from src.plan.prompt import repair_message
from test_plan_auxiliary import aux, sale

ROOT = Path(__file__).resolve().parents[1]


def names():
    return NameIndex({'job': [('vá ruột', 'patch'), ('ruột', 'replace'), ('thay ruột', 'replace'),
                             ('thay nhớt láp', 'oil'), ('thay dầu láp', 'oil')],
                      'table': [('Bàn 9', 'Bàn 9'), ('Bàn 10', 'Bàn 10')],
                      'item': [('Cà phê sữa', 'coffee'), ('cafe sua', 'coffee')]}, set(), set())


def plan(field=None, value=None, **kw):
    p = {'type':'number', 'measure':'order_count', 'period':{'kind':'month','month':'2026-06'}}
    if field:p['where']=[{'field':field,'value':value}]
    return {**p, **kw}


def test_shared_invented_table_is_rejected_on_initial_and_repair():
    assert check_scope(plan('table','Bàn 10'), 'Doanh thu tháng 6/2026 là bao nhiêu?', names())
    assert check_scope(plan('table','Bàn 10'), 'Doanh thu tháng 6/2026 là bao nhiêu?', names(), previous=plan())


@pytest.mark.parametrize('question',['Tháng này bán được bao nhiêu đơn?','thang nay ban duoc bao nhieu don?'])
def test_sale_verb_does_not_authorize_an_invented_table(question):
    assert check_scope(plan('table','Bàn 10'),question,names())


def test_inclusive_job_mention_is_not_a_requested_job_filter():
    question='Tổng doanh thu tháng này của tất cả dịch vụ, kể cả vá ruột, là bao nhiêu?'
    assert not check_scope(plan(measure='revenue'),question,names())
    assert not check_scope(plan(measure='revenue'),question,names(),previous=plan('job','vá ruột',measure='revenue'))


def test_longest_job_mention_prevents_replacement_for_patching():
    question='Tháng 6/2026 có bao nhiêu lượt vá ruột xe?'
    assert check_scope(plan('job','ruột'),question,names())
    assert not check_scope(plan('job','vá ruột'),question,names())
    assert check_scope(plan(),question,names())


def test_visits_word_cannot_be_repaired_into_a_job():
    assert check_scope(plan('job','ruột'),'Trung bình mỗi ngày thứ Tư có bao nhiêu lượt?',names())
    assert not check_scope(plan(),'Trung bình mỗi ngày thứ Tư có bao nhiêu lượt?',names())


def test_recorded_alias_and_actual_table_remain_valid():
    assert not check_scope(plan('job','thay nhớt láp'),'Có bao nhiêu lượt thay dầu láp?',names())
    assert not check_scope(plan('table','Bàn 10'),'Doanh thu bàn 10 là bao nhiêu?',names())
    assert check_scope(plan('table','Bàn 10'),'Doanh thu bàn 9 là bao nhiêu?',names())


def test_repair_cannot_add_or_drop_grounded_item_scope():
    assert check_scope(plan('item','Cà phê sữa'),'Có bao nhiêu đơn?',names(),previous=plan())
    previous=plan('item','cafe sua')
    assert check_scope(plan(),'Có bao nhiêu đơn cà phê sữa?',names(),previous=previous)
    assert not check_scope(plan('item','Cà phê sữa'),'Có bao nhiêu đơn cà phê sữa?',names(),previous=previous)


def test_legitimate_measure_correction_and_global_share_denominator_are_allowed():
    assert not check_scope(plan(),'Có bao nhiêu đơn?',names(),previous=plan(measure='revenue'))
    assert not check_scope(plan('job','vá ruột',type='percent',compare={'kind':'share','denom_where':[]}),
                           'Lượt vá ruột chiếm bao nhiêu phần trăm tổng lượt?',names())
    assert not check_scope({'type':'unsupported','reason':'unsupported exclusion'},'Không tính vá ruột',names())


def test_repair_prompt_restates_original_request_without_model_reasoning():
    msg=repair_message('table invented',question='Doanh thu tháng 6/2026?',as_of='2026-06-15')
    assert 'Doanh thu tháng 6/2026?' in msg['content'] and '2026-06-15' in msg['content']
    assert 'original question' in msg['content'].lower()


def test_pipeline_rejects_invented_table_before_answering(tmp_path, FakeLLM):
    sem=aux(tmp_path,{'sales':[sale('O1','A',100,table='Bàn 9'),sale('O2','B',900,table='Bàn 10')]})
    wrong=plan('table','Bàn 10',measure='revenue')
    correct=plan(measure='revenue')
    reply=lambda p:'```json\n'+json.dumps(p,ensure_ascii=False)+'\n```'
    llm=FakeLLM([reply(wrong),reply(correct)])
    pipe=PlanPipeline(ROOT/'data/public_test',{},tmp_path,llm,ExamplePool.load(ROOT/'src/plan/examples.jsonl'))
    pipe._sems[sem.biz]=(sem,NameIndex.from_semantic(sem))
    q={'id':'scope_fixture','business_id':sem.biz,'question':'Doanh thu tháng 6/2026 là bao nhiêu?','as_of_date':'2026-06-15'}
    rec=pipe.run_sample(q,0,PlanConfig(intent_checks=True,extended_tools=True))
    assert rec['answer']=={'type':'number','answer':1000} and llm.calls==2
    assert 'scope' in rec['errors'][0]
    assert 'Established intent evidence' in rec['messages'][1]['content']
    assert 'Original question' in rec['messages'][-1]['content']


def test_invalid_nested_plan_cannot_crash_the_next_repair(tmp_path,FakeLLM):
    sem=aux(tmp_path,{'sales':[sale('O1','A',100)]})
    wrong={'type':'list','items':[1]}
    correct=plan(measure='revenue')
    reply=lambda p:'```json\n'+json.dumps(p,ensure_ascii=False)+'\n```'
    llm=FakeLLM([reply(wrong),reply(correct)])
    pipe=PlanPipeline(ROOT/'data/public_test',{},tmp_path,llm,ExamplePool.load(ROOT/'src/plan/examples.jsonl'))
    pipe._sems[sem.biz]=(sem,NameIndex.from_semantic(sem))
    q={'id':'bad_tree_fixture','business_id':sem.biz,'question':'Doanh thu tháng 6/2026?','as_of_date':'2026-06-15'}
    rec=pipe.run_sample(q,0,PlanConfig(intent_checks=True,extended_tools=True))
    assert rec['answer']=={'type':'number','answer':100} and len(rec['errors'])==1


def test_inclusion_of_payment_methods_does_not_remove_requested_item():
    q='Có bao nhiêu đơn cà phê sữa tháng này, bao gồm đơn tiền mặt và chuyển khoản?'
    assert check_scope(plan(),q,names(),previous=plan('item','Cà phê sữa'))


def test_inclusion_of_ticket_money_does_not_remove_requested_job():
    q='Doanh thu vá ruột tháng này bao gồm cả tiền công và phụ tùng là bao nhiêu?'
    assert check_scope(plan(measure='revenue'),q,names(),previous=plan('job','vá ruột',measure='revenue'))
    assert check_scope(plan(measure='revenue'),q,names())


def test_worded_table_identity_remains_unknown_without_literal_binding():
    assert not check_scope(plan('table','Bàn 10'),'Doanh thu bàn mười tháng này?',names())
    assert check_scope(plan('table','Bàn 10'),'Doanh thu bàn 9 tháng này?',names())


def test_share_filters_keep_the_original_numerator_and_total_denominator(tmp_path):
    q='Số lượt vá ruột tháng này chiếm bao nhiêu phần trăm tổng lượt?'
    good=plan('job','vá ruột',type='percent',compare={'kind':'share','denom_where':[]})
    wrong=plan(type='percent',compare={'kind':'share','denom_where':[{'field':'job','value':'vá ruột'}]})
    both=plan('job','vá ruột',type='percent',compare={'kind':'share','denom_where':[{'field':'job','value':'vá ruột'}]})
    assert not check_scope(good,q,names())
    assert check_scope(wrong,q,names())
    assert check_scope(wrong,q,names(),previous=good)
    assert check_scope(both,q,names(),previous=good)
    # A named denominator is a valid separately requested population.
    named='Lượt vá ruột chiếm bao nhiêu phần trăm tổng lượt thay nhớt láp?'
    denom=plan('job','vá ruột',type='percent',compare={'kind':'share','denom_where':[{'field':'job','value':'thay nhớt láp'}]})
    assert not check_scope(denom,named,names())
    from src.plan.engine import evaluate
    sem=aux(tmp_path,{'tickets':[
        {'order_id':'A','ordered_at':'2026-06-01','plate':'59A-12345','model':'Synthetic',
         'job':'vá ruột','warranty':False,'order_total':100},
        {'order_id':'B','ordered_at':'2026-06-01','plate':'59A-12346','model':'Synthetic',
         'job':'thay nhớt láp','warranty':False,'order_total':100}]})
    index=NameIndex.from_semantic(sem)
    assert evaluate(good,sem,index,'2026-06-15',None)['answer']==50
    assert evaluate(wrong,sem,index,'2026-06-15',None)['answer']==200


def test_average_words_are_not_a_literal_source_job_scope():
    index=names()
    index.pairs['job'].append(('bình','battery_part'))
    q='Trung bình mỗi thứ Sáu có bao nhiêu lượt xe?'
    assert not check_scope(plan(),q,index)
    assert check_scope(plan('job','bình'),q,index)
    assert not check_scope(plan('job','bình'),'Có bao nhiêu phiếu thay bình?',index)


def test_failed_alias_repair_receives_the_original_question_source_identity():
    findings=check_scope(plan('job','vá ruột xe'),'Có bao nhiêu lượt vá ruột xe?',names())
    assert findings[0]['expected_source_identities']==['patch']


@pytest.mark.parametrize('query,source,key', [('rứa','rửa','rua'),('mã','má','ma')])
@pytest.mark.parametrize('form',['NFC','NFD'])
def test_conflicting_accents_do_not_establish_a_job_even_with_an_unaccented_key(query,source,key,form):
    index=NameIndex({'job':[(source,key),(key,key)]},set(),set())
    question=unicodedata.normalize(form,f'Tổng doanh thu bao nhiêu {query}?')
    assert not check_scope(plan(measure='revenue'),question,index)
    assert check_scope(plan('job',source,measure='revenue'),question,index)


@pytest.mark.parametrize('query',['rửa','rua',unicodedata.normalize('NFD','rửa')])
def test_matching_or_unaccented_job_words_keep_their_scope(query):
    index=NameIndex({'job':[('rửa','rua'),('rua','rua')]},set(),set())
    question=f'Tháng này có bao nhiêu lượt {query}?'
    assert not check_scope(plan('job','rửa'),question,index)
    assert check_scope(plan(),question,index)


def test_unaccented_source_alias_can_ground_an_accented_query():
    index=NameIndex({'job':[('thay dau lap','oil')]},set(),set())
    assert not check_scope(plan('job','thay dau lap'),'Có bao nhiêu lượt thay dầu láp?',index)


@pytest.mark.parametrize('question',[
    'Rứa, doanh thu cà phê sữa chiếm bao nhiêu phần trăm tổng doanh thu?',
    'Doanh thu cà phê sữa chiếm bao nhiêu phần trăm tổng doanh thu rứa?',
])
def test_share_scope_keeps_original_accents_when_locating_the_numerator(question):
    index=NameIndex({'job':[('rửa','rua'),('rua','rua')],
                     'item':[('Cà phê sữa','coffee')]},set(),set())
    good=plan('item','Cà phê sữa',type='percent',measure='revenue',
              compare={'kind':'share','denom_where':[]})
    assert not check_scope(good,question,index)
