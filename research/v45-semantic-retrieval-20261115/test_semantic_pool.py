"""Fictional retrieval and offline CPU pooling checks; no model assets or target data."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

HERE=Path(__file__).resolve().parent
FROZEN=Path('/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45')
sys.path.insert(0,str(FROZEN))
from src.plan.examples import ExamplePool,mask,_entities


def module():
    path=HERE/'semantic_pool.py'
    assert path.exists(), 'the semantic pool prototype is not implemented'
    spec=importlib.util.spec_from_file_location('semantic_pool_test',path)
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result)
    return result


def row(business,question,measure='revenue',**plan):
    return dict(business_id=business,question=question,as_of_date='2031-04-30',
                plan=dict(type='number',measure=measure,**plan))


def vector(x,y=0):
    return [x,y]+[0]*382


class Encoder:
    def __init__(self,values): self.values,self.calls=values,[]
    def encode(self,texts):
        self.calls.append(list(texts))
        return [self.values[t] for t in texts]


def test_semantics_reorders_only_original_eligible_rows_and_preserves_audits():
    implementation=module()
    rows=[row('own','own'),row('allowed','lexical query'),row('allowed','different wording'),
          row('blocked','blocked'),row('allowed','disabled','qty'),row('allowed','bad args',args={'bogus':True}),
          dict(business_id='allowed',question='unsupported',as_of_date='2031-04-30',plan={'type':'unsupported'})]
    base=ExamplePool(rows)
    values={'query':vector(1),'lexical query':vector(0,1),'different wording':vector(3)}
    encoder=Encoder(values);pool=implementation.SemanticExamplePool(base,encoder)
    original=[]
    base.pick('query','own',len(rows),{'revenue'},comparisons=set(),allowed_businesses={'allowed'},
              extended_tools=True,audit=original)
    audit=[]
    selected=pool.pick('query','own',2,{'revenue'},comparisons=set(),allowed_businesses={'allowed'},
                       extended_tools=True,audit=audit)
    assert selected==[rows[2],rows[1]]
    assert {a['row_index'] for a in audit}=={a['row_index'] for a in original}=={1,2}
    for actual in audit:
        expected=next(a for a in original if a['row_index']==actual['row_index'])
        assert all(actual[k]==v for k,v in expected.items())
    assert audit[0]['semantic_cosine']==pytest.approx(1)
    assert {t for batch in encoder.calls for t in batch}==set(values)


def test_known_intent_bonus_survives_without_lexical_score_and_ties_use_original_text_index():
    implementation=module()
    rows=[row('a','z wording'),row('b','a wording','qty'),row('c','a wording','qty')]
    encoder=Encoder({'query':vector(1),'z wording':vector(1),'a wording':vector(4,3)})
    pool=implementation.SemanticExamplePool(ExamplePool(rows),encoder)
    intent={'fields':{'measure':{'state':'known','value':'qty'},'operation':{'state':'unknown'}}}
    assert pool.pick('query','own',1,policy='lexical')==[rows[0]]
    audit=[]
    assert pool.pick('query','own',3,policy='intent',intent=intent,audit=audit)==[rows[1],rows[2],rows[0]]
    assert [a['row_index'] for a in audit[:2]]==[1,2]
    assert audit[0]['semantic_score']==pytest.approx(1.05)


def test_exact_frozen_masks_candidate_generator_and_text_cache_exclude_plans():
    implementation=module()
    rows=[row('a','Doanh thu Mặt A 2031',where=[{'field':'item','value':'Mặt A'}])]
    source_mask=mask(rows[0]['question'],_entities(rows[0]['plan']))
    query_mask=mask('Doanh thu Mặt B 2042',['Mặt B'])
    assert source_mask==query_mask
    encoder=Encoder({query_mask:vector(2)})
    pool=implementation.SemanticExamplePool(ExamplePool(rows),encoder)
    for name,year in [('Mặt B','2042'),('Mặt C','2053')]:
        assert pool.pick('Doanh thu '+name+' '+year,'own',candidates=iter([{'value':name}]))==rows
    assert encoder.calls==[[query_mask]]


@pytest.mark.parametrize('bad',[[],[0]*384,[float('nan')]+[0]*383,[1]*383])
def test_invalid_embeddings_fail_closed(bad):
    implementation=module()
    pool=implementation.SemanticExamplePool(ExamplePool([row('a','example')]),Encoder({'q':bad,'example':vector(1)}))
    with pytest.raises(ValueError): pool.pick('q','own')


def test_local_encoder_is_lazy_offline_cpu_mask_pooled_and_normalized(tmp_path,monkeypatch):
    implementation=module()
    import torch
    seen=[]
    class Tokenizer:
        def __call__(self,texts,**kwargs):
            assert kwargs==dict(max_length=512,padding=True,truncation=True,return_tensors='pt')
            seen.extend(texts)
            return {'attention_mask':torch.tensor([[1,1,0],[1,0,0]])}
    class Model:
        def to(self,device): assert device=='cpu';return self
        def eval(self): return self
        def __call__(self,**kwargs):
            assert torch.is_inference_mode_enabled() and kwargs['attention_mask'].device.type=='cpu'
            hidden=torch.zeros(2,3,384)
            hidden[0,0,:2]=torch.tensor([2.,0.]);hidden[0,1,:2]=torch.tensor([0.,4.])
            hidden[1,0,:2]=torch.tensor([3.,4.]);hidden[:,2,:]=999
            return SimpleNamespace(last_hidden_state=hidden)
    def loader(value):
        def load(path,**kwargs):
            assert Path(path)==tmp_path and kwargs==dict(local_files_only=True,trust_remote_code=False)
            return value
        return SimpleNamespace(from_pretrained=load)
    monkeypatch.setitem(sys.modules,'transformers',SimpleNamespace(AutoTokenizer=loader(Tokenizer()),AutoModel=loader(Model())))
    encoder=implementation.LocalE5Encoder(tmp_path)
    assert not seen
    result=encoder.encode(['first','second'])
    assert seen==['query: first','query: second']
    assert len(result)==2 and all(len(v)==384 for v in result)
    assert result[0][:2]==pytest.approx([1/(5**.5),2/(5**.5)])
    assert result[1][:2]==pytest.approx([.6,.8])


def test_cpu_batches_preserve_order_and_empty_input_does_not_load_model(tmp_path,monkeypatch):
    implementation=module()
    import torch
    loads,batches=[],[]
    class Tokenizer:
        def __call__(self,texts,**kwargs):
            batches.append(texts)
            return {'input_ids':torch.tensor([[int(t.removeprefix('query: '))] for t in texts]),
                    'attention_mask':torch.ones(len(texts),1,dtype=torch.long)}
    class Model:
        def to(self,device): assert device=='cpu';return self
        def eval(self): return self
        def __call__(self,**batch):
            assert torch.is_inference_mode_enabled()
            hidden=torch.zeros(len(batch['input_ids']),1,384)
            hidden[:,:,0]=1;hidden[:,:,1]=batch['input_ids']
            return SimpleNamespace(last_hidden_state=hidden)
    def loader(value):
        def load(path,**kwargs):
            assert kwargs==dict(local_files_only=True,trust_remote_code=False)
            loads.append(str(path));return value
        return SimpleNamespace(from_pretrained=load)
    monkeypatch.setitem(sys.modules,'transformers',SimpleNamespace(AutoTokenizer=loader(Tokenizer()),AutoModel=loader(Model())))
    encoder=implementation.LocalE5Encoder(tmp_path,batch_size=2)
    assert encoder.encode([])==[] and loads==[]
    result=encoder.encode(['1','2','3','4','5'])
    assert batches==[['query: 1','query: 2'],['query: 3','query: 4'],['query: 5']]
    assert [v[1]/v[0] for v in result]==pytest.approx([1,2,3,4,5])


@pytest.mark.parametrize('batch_size',[0,-1,True,1.5])
def test_cpu_batch_size_must_be_a_positive_integer(tmp_path,batch_size):
    with pytest.raises(ValueError,match='batch size'):
        module().LocalE5Encoder(tmp_path,batch_size=batch_size)
