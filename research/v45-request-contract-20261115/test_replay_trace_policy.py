"""Fictional SQL metadata bags preserve every substantive native record field."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path

import pytest

HERE=Path(__file__).resolve().parent


def load():
    path=HERE/'replay_trace_policy.py'
    assert path.is_file(),'sample SQL replay policy is not implemented'
    spec=importlib.util.spec_from_file_location('sample_trace_policy_test',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def record(sql='SELECT DISTINCT unit FROM lines WHERE unit IS NOT NULL',rows=None):
    return {'id':'fictional','business_id':'fictional','question':'Invented ordinary request?',
        'as_of_date':'2038-02-04','data_version':'8:36','question_hash':'a'*64,'status':'agree',
        'prediction':{'type':'number','answer':17},'samples':[{'i':0,'status':'ok','answer':{'type':'number','answer':17},
        'plans':[{'type':'number','measure':'revenue'}],'errors':[],
        'messages':[{'role':'user','content':'Invented'}],
        'sql':[{'sql':sql,'params':[],'rows':rows or [['zeta'],['zeta'],['alpha']]}]}],
        'findings':['zeta','alpha'],'latency_s':1.25}


def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)


@pytest.mark.parametrize('query',[
    'SELECT DISTINCT unit FROM lines WHERE unit IS NOT NULL',
    'SELECT ckey AS k, count(DISTINCT order_id) AS v FROM orders WHERE d<=? AND d>=? AND counted AND ckey IS NOT NULL GROUP BY 1',
    'SELECT k, v FROM fictional',
])
def test_complete_unbounded_select_bags_ignore_only_entire_row_permutations(query):
    policy=load();a=record(query,[['zeta',5],['zeta',5],['alpha',12]])
    b=deepcopy(a);b['samples'][0]['sql'][0]['rows'].reverse()
    assert policy.normalize(a)==policy.normalize(b)
    assert policy.normalize(a)['samples'][0]['sql'][0]['rows']==[['alpha',12],['zeta',5],['zeta',5]]
    assert a['samples'][0]['sql'][0]['rows']==[['zeta',5],['zeta',5],['alpha',12]]


@pytest.mark.parametrize('mutation',['prediction','answer','plan','error','messages','params','membership','duplicates','findings','sample_order','trace_order'])
def test_every_answer_plan_call_and_row_membership_difference_stays_strict(mutation):
    policy=load();a=record();b=deepcopy(a)
    sample=b['samples'][0]
    if mutation=='prediction':b['prediction']['answer']=18
    elif mutation=='answer':sample['answer']['answer']=18
    elif mutation=='plan':sample['plans'][0]['measure']='cost'
    elif mutation=='error':sample['errors']=['Invented changed error']
    elif mutation=='messages':sample['messages'][0]['content']='Changed'
    elif mutation=='params':sample['sql'][0]['params']=[17]
    elif mutation=='membership':sample['sql'][0]['rows'][0]=['different']
    elif mutation=='duplicates':sample['sql'][0]['rows'].pop(0)
    elif mutation=='findings':b['findings'].reverse()
    elif mutation=='sample_order':
        a['samples'].append({**deepcopy(a['samples'][0]),'i':1});b=deepcopy(a);b['samples'].reverse()
    else:
        a['samples'][0]['sql'].append({'sql':'SELECT other FROM fictional','params':[],'rows':[['other']]})
        b=deepcopy(a);b['samples'][0]['sql'].reverse()
    assert canonical(policy.normalize(a))!=canonical(policy.normalize(b))


@pytest.mark.parametrize('query',[
    'SELECT k FROM fictional ORDER BY k','SELECT k FROM fictional LIMIT 3',
    'SELECT k FROM fictional OFFSET 1','SELECT k FROM fictional FETCH FIRST 3 ROWS ONLY',
    'SELECT TOP 3 k FROM fictional','SELECT row_number() OVER () FROM fictional',
    'SELECT k FROM fictional WINDOW x AS ()','SELECT k FROM fictional USING SAMPLE 10%',
    'SELECT random() FROM fictional','SELECT uuid() FROM fictional','SELECT current_timestamp FROM fictional',
    'SELECT get_current_timestamp() FROM fictional','SELECT nextval(\'seq\') FROM fictional',
    'SELECT k FROM fictional;','SELECT k FROM fictional -- ignored','SELECT k /* ignored */ FROM fictional',
    'SELECT broken FROM','DELETE FROM fictional','WITH x AS (SELECT 1) SELECT * FROM x',
])
def test_ordered_bounded_volatile_commented_or_malformed_queries_remain_order_sensitive(query):
    policy=load();a=record(query);b=deepcopy(a);b['samples'][0]['sql'][0]['rows'].reverse()
    assert policy.normalize(a)==a
    assert canonical(policy.normalize(a))!=canonical(policy.normalize(b))


@pytest.mark.parametrize('mutation',['truncated','nonscalar','nonfinite','ragged','extra_trace_key'])
def test_incomplete_or_non_scalar_trace_shapes_are_not_normalized(mutation):
    policy=load();a=record();trace=a['samples'][0]['sql'][0]
    if mutation=='truncated':trace['truncated']=True
    elif mutation=='nonscalar':trace['rows'][0]=[{'invented':'object'}]
    elif mutation=='nonfinite':trace['rows'][0]=[float('inf')]
    elif mutation=='ragged':trace['rows'][0]=['zeta',5]
    else:trace['row_count']=3
    value=policy.normalize(a)
    assert value['samples'][0]['sql'][0]['rows']==trace['rows']


def test_only_final_native_record_sample_traces_are_eligible():
    policy=load();inner=record();other=deepcopy(inner);other['samples'][0]['sql'][0]['rows'].reverse()
    for a,b in [({'messages':[],'kwargs':inner},{'messages':[],'kwargs':other}),
                ({'content':inner},{'content':other}),({'unrelated':inner},{'unrelated':other})]:
        assert policy.normalize(a)==a and policy.normalize(a)!=policy.normalize(b)
    invalid=record();invalid.pop('question_hash')
    assert policy.normalize(invalid)==invalid
