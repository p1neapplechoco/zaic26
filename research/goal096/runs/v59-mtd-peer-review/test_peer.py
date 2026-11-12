"""Independent fictional MTD adversarial controls; no real questions, labels or DB."""
from copy import deepcopy
from pathlib import Path
import pytest
from src.plan import intent
from src.plan.names import NameIndex,RAW

Q='Doanh thu từ đầu tháng này đến hết hôm nay so với cùng kỳ tháng trước tăng hay giảm bao nhiêu %?'
P={'measures':['revenue'],'source_errors':[],'unmatched_declared_sources':[],'source_bindings':[{'table':'fictional_solar_sales','roles':{'clock':'ordered_at'},'source_identities':[{'identity':'fictional-solar','declared':'solar.csv','extracted':'solar.csv','transform':'identity'}]}]}
def names():
 n=NameIndex({r:[] for r in set(RAW)|{'item','customer','job','payment_method'}},set(),set());n.staff_aliases={};return n
def proof(q,n=None,p=None):return intent.question_evidence(q,names() if n is None else n,P if p is None else p,as_of='2056-03-17')
def proved(q,n=None,p=None):return proof(q,n,p)['fields']['predicates'].get('mtd_comparison') is True

def test_target_source_tree_only():
 assert 'outputs/worktrees/v59-mtd-period-obligation/src/plan/intent.py' in str(Path(intent.__file__).resolve())

@pytest.mark.parametrize('prefix',['','Xem giúp ','Xem giúp cho '])
def test_closed_positive_courtesy_is_preserved(prefix):assert proved(prefix+Q)

@pytest.mark.parametrize('prefix',['Chớ ','Xem giúp chớ ','Xem giúp CHỚ '])
def test_raw_accented_negation_cannot_fold_to_positive_courtesy(prefix):assert not proved(prefix+Q)

@pytest.mark.parametrize('question',['Giải thích cụm từ '+Q,'Ý nghĩa của '+Q,'Ví dụ: '+Q,'Xem giúp `'+Q+'`','Xem giúp “'+Q+'”',Q+' Đồng thời liệt kê khách hàng.'])
def test_metatext_quotes_or_second_request_have_no_full_request_authority(question):assert not proved(question)

@pytest.mark.parametrize('question',[
 'Doanh thu cùng kỳ tháng trước so với từ đầu tháng này đến hết hôm nay tăng hay giảm bao nhiêu %?',
 'So với từ đầu tháng này đến hết hôm nay, doanh thu cùng kỳ tháng trước tăng hay giảm bao nhiêu %?',
 'Doanh thu cùng kỳ tháng trước tăng hay giảm bao nhiêu % so với từ đầu tháng này đến hết hôm nay?',
 Q.replace('tăng hay giảm','tăng hoặc giảm'),
])
def test_reverse_ownership_and_alternative_operations_stay_unproved(question):assert not proved(question)

@pytest.mark.parametrize('role,label',[('model','XemGiúp'),('model','HômNaySoVới'),('model','CùngKỳThángTrước'),('model','ThángTrướcTăng'),('item','Xem giúp cho'),('customer','Hôm nay - 0888888888')])
def test_compact_accented_and_cross_clause_source_identity_veto(role,label):
 n=names();n.pairs[role].append((label,'fictional-id'));assert not proved('Xem giúp cho '+Q,n)

@pytest.mark.parametrize('change',['error','unmatched','no_binding','incomplete_names'])
def test_unavailable_or_incomplete_source_does_not_supply_request_authority(change):
 p=deepcopy(P);n=names()
 if change=='error':p['source_errors']=[{'source':'fictional'}]
 elif change=='unmatched':p['unmatched_declared_sources']=['missing.csv']
 elif change=='no_binding':p['source_bindings']=[]
 else:n.pairs.pop('model')
 assert not proved(Q,n,p)

def test_model_annotation_is_removed_for_unclosed_original_request():
 bad='Giải thích cụm từ '+Q;c=proof(Q);c['origin']='model'
 for e in c['fields'].values():e['evidence']=[{'source':'question','start':0,'end':len(bad),'text':bad}]
 checked=intent.validate_evidence(bad,c,names=names(),profile=P,as_of='2056-03-17')
 assert not checked['fields']['predicates'].get('mtd_comparison')
 assert intent.source_plan(bad,names(),checked) is None

def test_closed_trusted_proof_recomputes_model_and_withholds_other_plan_annotations():
 c=proof('Xem giúp '+Q);c['origin']='model';c['fields']['period']['value']={'period':{'kind':'this_month'},'vs':{'kind':'last_month'}}
 safe=intent.validate_evidence('Xem giúp '+Q,c,names=names(),profile=P,as_of='2056-03-17')
 assert safe['fields']['period']['value']=={'period':{'kind':'this_month'},'vs':'previous'}
 safe['origin']='deterministic';safe['ordered_payment_plan']={'type':'number','measure':'revenue'}
 assert intent.source_plan('Xem giúp '+Q,names(),safe) is None


def test_absent_compact_model_does_not_create_a_collision():
 n=names();n.pairs['model'].append(('SoVớiDoanhThu','fictional-absent'));assert proved('Xem giúp cho '+Q,n)
