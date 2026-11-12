"""Strict record JSON; normalize typed SQL trace values without changing answers."""
from datetime import date,datetime
from decimal import Decimal
import json


def _trace_values(value):
    if isinstance(value,(date,datetime,Decimal)):
        return str(value)
    if isinstance(value,(list,tuple)):
        return [_trace_values(item) for item in value]
    if isinstance(value,dict):
        return {key:_trace_values(item) for key,item in value.items()}
    return value


def serialize_record(record)->str:
    if not isinstance(record,dict):
        raise TypeError('record must be a dictionary')
    value=dict(record)
    if 'sql' in value:
        value['sql']=_trace_values(value['sql'])
    return json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n'
