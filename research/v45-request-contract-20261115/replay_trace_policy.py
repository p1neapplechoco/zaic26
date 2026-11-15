"""Compare only complete unordered sample SQL result rows as bags.

The pinned compiler records complete fetchall results. Every field outside
samples[i].sql[j].rows remains exact; this policy never executes SQL.
"""
from copy import deepcopy
import json
import math
import re

import duckdb

POLICY = ('V2: only final native record samples[i].sql[j].rows from complete unbounded '
          'unordered SELECT traces are compared as row bags, preserving values and duplicates; '
          'every other field, sample order, trace order, request and reply stays exact.')
_FORBIDDEN = re.compile(r'\b(?:ORDER|LIMIT|OFFSET|FETCH|TOP|OVER|WINDOW|TABLESAMPLE|SAMPLE|'
    r'RANDOM|RAND|UUID|UUIDV4|UUIDV7|GEN_RANDOM_UUID|NOW|TODAY|CURRENT_TIMESTAMP|CURRENT_DATE|'
    r'CURRENT_TIME|LOCALTIMESTAMP|LOCALTIME|GET_CURRENT_TIMESTAMP|GET_CURRENT_TIME|'
    r'CLOCK_TIMESTAMP|TRANSACTION_TIMESTAMP|STATEMENT_TIMESTAMP|NEXTVAL|CURRVAL|SETSEED)\b',re.I)


def unordered_select(sql):
    if (type(sql) is not str or not re.match(r'^\s*SELECT\b',sql,re.I) or
            any(marker in sql for marker in (';','--','/*','*/')) or _FORBIDDEN.search(sql)):
        return False
    try:
        statements = duckdb.extract_statements(sql)
        return len(statements)==1 and statements[0].type==duckdb.StatementType.SELECT
    except duckdb.Error:
        return False


def scalar(value):
    return type(value) in (str,int,bool,type(None)) or type(value) is float and math.isfinite(value)


def complete_trace(trace):
    return (type(trace) is dict and set(trace)=={'sql','params','rows'} and type(trace['params']) is list and
        type(trace['rows']) is list and all(type(row) is list and all(scalar(cell) for cell in row) for row in trace['rows']) and
        len({len(row) for row in trace['rows']})<=1 and unordered_select(trace['sql']))


def normalize(value):
    result = deepcopy(value)
    if not (type(result) is dict and result.get('data_version')=='8:36' and
        {'id','business_id','question','question_hash','prediction','samples'}<=set(result) and
        all(type(result[name]) is str for name in ('id','business_id','question','question_hash')) and
        result.get('status') in {'agree','all_failed','no_agreement','source_verified','source_plan'} and
        type(result['samples']) is list):
        return result
    for sample in result['samples']:
        if type(sample) is not dict or type(sample.get('sql')) is not list:continue
        for trace in sample['sql']:
            if complete_trace(trace):
                trace['rows'].sort(key=lambda row:json.dumps(row,ensure_ascii=False,allow_nan=False,separators=(',',':')))
    return result
