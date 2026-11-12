"""Fictional2041 delivery/count ownership; no benchmark questions or labels."""
import copy
import pytest
from src.plan.intent import check_intent, question_evidence
from src.plan.names import NameIndex

ASOF='2041-11-19'
IDENTITY={'extracted':'fictional_trips.csv','declared':'fictional_trips.csv','identity':'fictional_trips.csv','transform':'exact'}
PROFILE={'measures':['order_count','delivery_batches'],'ticket_ledger':True,'delivery_recorded':True,
 'deliveries_unreadable':False,'source_errors':[],'unmatched_declared_sources':[],
 'source_bindings':[{'table':'fictional_trips.csv','source_identities':[IDENTITY],
  'roles':{'ref':'order_id','on':'delivery_date','trip':'delivery_batch'}}]}

def contract(q,profile=None,names=None):
 return question_evidence(q,names,copy.deepcopy(PROFILE if profile is None else profile),as_of=ASOF)

@pytest.mark.parametrize('q',[
 'Tháng 11/2041 tiệm kiểm tra phanh cho bao nhiêu lượt xe?',
 'Tiem thay lop cho bao nhieu luot xe trong thang 11/2041?',
 'Có bao nhiêu hoá đơn cho lượt tư vấn tháng 11/2041?',
 'Có bao nhiêu hoá đơn CHO lượt tư vấn tháng 11/2041?',
])
def test_ordinary_for_preposition_does_not_erase_independent_count(q):
 c=contract(q)
 assert c['fields']['measure']['value']=='order_count'
 plain={'type':'number','measure':'order_count','period':{'kind':'month','month':'2041-11'}}
 assert not any(f['state']=='contradiction' and f['field']=='measure' for f in check_intent(plain,c,as_of=ASOF))
 assert any(f['state']=='contradiction' and f['field']=='measure' for f in check_intent(plain|{'measure':'revenue'},c,as_of=ASOF))

@pytest.mark.parametrize('q',[
 'Có bao nhiêu đơn đặt tháng 11/2041 đã được chở ít nhất 4 lượt?',
 'Có bao nhiêu đơn đặt tháng 11/2041 đã được CHỞ ít nhất 4 lượt?',
 'Bao nhieu don dat thang 11/2041 da giao it nhat 4 luot?',
 'Bao nhieu don dat thang 11/2041 da duoc van chuyen it nhat 4 luot?',
 'Cho tôi số hoá đơn lập tháng 11/2041 đã được chở ít nhất 4 lượt?',
])
def test_explicit_transport_obligation_keeps_cohort_and_minimum(q):
 c=contract(q)
 assert c['fields']['measure']['value']=='delivery_orders'
 assert c['fields']['measure']['required_args']=={'min_batches':4}
 assert c['fields']['period']['value']=={'kind':'month','month':'2041-11'}
 for e in c['fields']['measure']['evidence']:
  if e['source']=='question':assert q[e['start']:e['end']]==e['text']

@pytest.mark.parametrize('q',[
 'Co bao nhieu don dat thang 11/2041 da cho it nhat 4 luot?',
 'Có bao nhiêu đơn đặt tháng 11/2041 đã cho ít nhất 4 lượt?',
 'Co bao nhieu don dat thang 11/2041 da duoc cho it nhat 4 luot?',
 'Co bao nhieu don dat thang 11/2041 da   cho it nhat 4 luot?',
 'Có bao nhiêu đơn đặt tháng 11/2041 đã được    cho ít nhất 4 lượt?',
 'Co bao nhieu don dat thang 11/2041 da\tcho it nhat 4 luot?',
 'Có bao nhiêu đơn đặt tháng 11/2041 cho ít nhất 4 lượt?',
 'Co bao nhieu don dat thang 11/2041 cho tu 4 dot tro len?',
 'Có bao nhiêu đơn đặt tháng 11/2041 cho đúng 4 lượt?',
 'Co bao nhieu don dat thang 11/2041 cho 14 luot?',
 'Có bao nhiêu đơn đặt tháng 11/2041 cho nhiều đợt?',
 'Có bao nhiêu đơn đặt tháng 11/2041 cho tối đa 4 lượt?',
 'Có bao nhiêu đơn đặt tháng 11/2041 cho dưới 4 lượt?',
 'Co bao nhieu don dat thang 11/2041 cho den 4 dot?',
 'Co bao nhieu don dat thang 11/2041 cho toi 4 luot?',
])
def test_ambiguous_unaccented_transport_verb_does_not_prove_delivery_or_plain_count(q):
 assert contract(q)['fields']['measure']['state']=='unknown'

@pytest.mark.parametrize('q',[
 'Có bao nhiêu đơn đặt tháng 11/2041 đã chở nhiều lượt?',
 'Có bao nhiêu đơn đặt tháng 11/2041 chưa chở ít nhất 4 lượt?',
])
def test_explicit_but_unproved_transport_remains_unknown(q):
 assert contract(q)['fields']['measure']['state']=='unknown'

def test_transport_without_recorded_source_is_still_unknown():
 profile=copy.deepcopy(PROFILE);profile['delivery_recorded']=False
 q='Có bao nhiêu đơn đặt tháng 11/2041 đã được chở ít nhất 4 lượt?'
 assert contract(q,profile)['fields']['measure']['state']=='unknown'

def test_incidental_source_identity_cannot_become_transport_proof():
 name='Đã chở ít nhất bốn lượt'
 names=NameIndex({'customer':[(name,'fictional-customer')]},set(),set())
 q='Có bao nhiêu hoá đơn của khách '+name+' lập tháng 11/2041?'
 assert contract(q,names=names)['fields']['measure']['value']=='order_count'
