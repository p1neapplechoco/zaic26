"""Fresh fictional ownership witnesses; revision247ec605 is preserved in Git."""
import copy
import pytest
from src.plan.intent import check_intent
from src.plan.names import NameIndex, RAW
from test_plan_delivery_hint_ownership import ASOF, PROFILE, contract


def complete_names():
 names=NameIndex({role:[] for role in set(RAW)|{'item','customer','job','payment_method'}},set(),set())
 names.staff_aliases={}
 return names


@pytest.mark.parametrize('q',[
 'Tháng 11/2041 cho bao nhiêu lượt xe?',
 'Có bao nhiêu đơn đặt tháng 11/2041 cho bao nhiêu lượt?',
 'Có bao nhiêu đơn đặt tháng 11/2041 cho khách Minh ít nhất 3 lượt?',
 'Có bao nhiêu đơn đặt tháng 11/2041 cho khách Minh hai lượt?',
])
def test_unowned_bare_cho_does_not_restore_plain_count(q):
 assert contract(q,names=complete_names())['fields']['measure']['state']=='unknown'


@pytest.mark.parametrize('q',[
 'Cho tôi biết tháng 11/2041 có bao nhiêu lượt xe?',
 '  CHO TÔI BIẾT tháng 11/2041 có bao nhiêu lượt xe?',
 'Cho\ttôi  biết tháng 11/2041 có bao nhiêu lượt xe?',
])
def test_explicit_courtesy_ownership_does_not_erase_count(q):
 c=contract(q,names=complete_names())
 assert c['fields']['measure']['value']=='order_count'
 wrong={'type':'number','measure':'revenue','period':{'kind':'month','month':'2041-11'}}
 assert any(f['field']=='measure' and f['state']=='contradiction' for f in check_intent(wrong,c,as_of=ASOF))
 for e in c['fields']['measure']['evidence']:
  if e['source']=='question':assert q[e['start']:e['end']]==e['text']


@pytest.mark.parametrize('names',[None,NameIndex({},set(),set())])
def test_missing_identity_inventory_cannot_grant_courtesy_exemption(names):
 q='Cho tôi biết tháng 11/2041 có bao nhiêu lượt xe?'
 assert contract(q,names=names)['fields']['measure']['state']=='unknown'


@pytest.mark.parametrize('role,label',[
 ('customer','Cho Tôi Biết'),('item','Cho-tôi-biết'),('job','Tôi Biết Tháng'),
 ('model','Chotôibiết'),('model','Tôibiếttháng'),
])
def test_source_identity_inside_or_crossing_prefix_keeps_ambiguity(role,label):
 names=complete_names();names.pairs[role]=[(label,'fictional-identity')]
 q='Cho tôi biết tháng 11/2041 có bao nhiêu lượt xe?'
 assert contract(q,names=names)['fields']['measure']['state']=='unknown'


def test_source_identity_entirely_in_body_does_not_disable_owned_prefix():
 names=complete_names();names.pairs['job']=[('kiểm tra phanh','fictional-job')]
 q='Cho tôi biết tháng 11/2041 kiểm tra phanh có bao nhiêu lượt xe?'
 assert contract(q,names=names)['fields']['measure']['value']=='order_count'


@pytest.mark.parametrize('q',[
 'Trong tháng 11/2041 cho tôi biết có bao nhiêu lượt xe?',
 'Cho toi biet tháng 11/2041 có bao nhiêu lượt xe?',
 'Cho tôi tháng 11/2041 có bao nhiêu lượt xe?',
])
def test_unproved_courtesy_position_or_spelling_stays_unknown(q):
 assert contract(q,names=complete_names())['fields']['measure']['state']=='unknown'


def test_source_errors_cannot_grant_courtesy_exemption():
 profile=copy.deepcopy(PROFILE);profile['source_errors']=[{'source':'fictional'}]
 q='Cho tôi biết tháng 11/2041 có bao nhiêu lượt xe?'
 assert contract(q,profile,names=complete_names())['fields']['measure']['state']=='unknown'


@pytest.mark.parametrize('storage',['ckeys','pmc','staff_aliases'])
def test_nonpair_identity_inventory_protects_courtesy_prefix(storage):
 names=complete_names()
 if storage=='staff_aliases':names.staff_aliases={'Cho Tôi Biết':['fictional-staff']}
 else:setattr(names,storage,{'Cho Tôi Biết'})
 assert contract('Cho tôi biết tháng 11/2041 có bao nhiêu lượt xe?',names=names)['fields']['measure']['state']=='unknown'


@pytest.mark.parametrize('missing',['model','staff_aliases','pmc'])
def test_incomplete_identity_inventory_withholds_exemption(missing):
 names=complete_names()
 if missing=='model':del names.pairs['model']
 else:delattr(names,missing)
 assert contract('Cho tôi biết tháng 11/2041 có bao nhiêu lượt xe?',names=names)['fields']['measure']['state']=='unknown'


def test_owned_prefix_does_not_erase_unresolved_cho_in_body():
 q='Cho tôi biết có bao nhiêu đơn đặt tháng 11/2041 cho khách Minh hai lượt?'
 assert contract(q,names=complete_names())['fields']['measure']['state']=='unknown'
