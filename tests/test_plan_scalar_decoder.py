"""Fictional scalar-cardinality witnesses for structural serving grammars."""
import pytest
from jsonschema import Draft202012Validator

from src.plan import json_schema, schema

ENABLED = {'revenue', 'qty', 'order_count'}


def leaf(kind='string', k=5):
    return {'type':kind,'measure':'revenue','period':{'kind':'month','month':'2030-07'},
            'by':'day' if kind=='date' else 'customer','pick':{'k':k,'output':'key'}}


def wrap(plan, depth):
    for _ in range(depth):plan={'type':'list','items':[plan]}
    return plan


@pytest.mark.parametrize('kind',['string','date'])
@pytest.mark.parametrize('depth',[0,1,2])
@pytest.mark.parametrize('extended',[False,True])
def test_decoder_rejects_multiple_keys_in_a_scalar_leaf(kind,depth,extended):
    plan=wrap(leaf(kind),depth)
    with pytest.raises(schema.PlanError,match='scalar output needs pick k=1'):
        schema.validate(plan)
    semantic=json_schema.build_plan_json_schema(ENABLED,extended_tools=extended)
    assert not Draft202012Validator(semantic).is_valid(plan)
    decoder=json_schema.build_decoder_json_schema(ENABLED,extended_tools=extended)
    assert not Draft202012Validator(decoder).is_valid(plan)


@pytest.mark.parametrize('kind',['string','date'])
@pytest.mark.parametrize('pick',['omitted',None,{}, {'k':1}, {'output':'key'},
                                {'order':'asc','k':1,'output':'value'}])
def test_valid_scalar_defaults_and_singletons_remain_available(kind,pick):
    plan=leaf(kind);plan.pop('pick')
    if pick!='omitted':plan['pick']=pick
    schema.validate(plan)
    for builder in [json_schema.build_plan_json_schema,json_schema.build_decoder_json_schema]:
        assert Draft202012Validator(builder(ENABLED,extended_tools=True)).is_valid(plan)


@pytest.mark.parametrize('kind',['string','date'])
def test_null_k_remains_invalid_in_the_existing_surface(kind):
    plan=leaf(kind,None)
    with pytest.raises(schema.PlanError):schema.validate(plan)
    assert not Draft202012Validator(json_schema.build_decoder_json_schema(ENABLED)).is_valid(plan)


@pytest.mark.parametrize('kind,output',[('list','key'),('list','value'),('table','table'),
                                     ('number','count'),('percent','share')])
@pytest.mark.parametrize('extended',[False,True])
def test_other_output_types_keep_existing_multi_group_choices(kind,output,extended):
    plan=leaf();plan.update(type=kind,pick={'k':5,'output':output})
    if output=='share':plan['having']={'op':'gte','value':1}
    schema.validate(plan)
    assert Draft202012Validator(json_schema.build_plan_json_schema(ENABLED,extended_tools=extended)).is_valid(plan)
    assert Draft202012Validator(json_schema.build_decoder_json_schema(ENABLED,extended_tools=extended)).is_valid(plan)


@pytest.mark.parametrize('kind',['string','date'])
@pytest.mark.parametrize('output',['count','share'])
def test_string_date_do_not_have_number_percent_cardinality_exceptions(kind,output):
    plan=leaf(kind,1);plan['pick']['output']=output
    if output=='share':plan['having']={'op':'gte','value':1}
    with pytest.raises(schema.PlanError):schema.validate(plan)
    assert not Draft202012Validator(json_schema.build_decoder_json_schema(ENABLED)).is_valid(plan)
