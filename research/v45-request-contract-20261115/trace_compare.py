"""Comparator-only normalization of complete unordered direct SQL trace rows.

The frozen compiler records every fetchall row. Only that trace row order is
ignored here; callers retain their historical latency and validation policies.
"""
from copy import deepcopy
import json
import math
import re

_FORBIDDEN = re.compile(
    r'\b(?:ORDER|LIMIT|OFFSET|FETCH|TOP|OVER|TABLESAMPLE|SAMPLE|RANDOM|RAND|UUID|'
    r'UUIDV4|UUIDV7|GEN_RANDOM_UUID|NOW|TODAY|CURRENT_TIMESTAMP|CURRENT_DATE|'
    r'CURRENT_TIME|LOCALTIMESTAMP|LOCALTIME|NEXTVAL|CURRVAL|SETSEED)\b', re.IGNORECASE)
_QUOTED = re.compile(r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"")


def _unordered_query(query):
    if type(query) is not str or any(marker in query for marker in (';', '--', '/*', '*/')):
        return False
    if _FORBIDDEN.search(query):
        return False
    unquoted = _QUOTED.sub(' quoted ', query)
    if "'" in unquoted or '"' in unquoted:
        return False
    if not re.match(r'^\s*SELECT\b', unquoted, re.IGNORECASE):
        return False
    if not re.search(r'\bFROM\b.+\bGROUP\s+BY\s+1\s*\Z', unquoted, re.IGNORECASE | re.DOTALL):
        return False
    # Refuse incomplete/nested final clauses rather than trying to parse SQL.
    depth = 0
    for char in unquoted:
        if char == '(':
            depth += 1
        elif char == ')':
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def _direct_success(record):
    if type(record) is not dict or record.get('status') != 'source_plan':
        return False
    direct = record.get('source_plan')
    return (type(direct) is dict and set(direct) == {'plan', 'sql', 'answer'}
            and type(direct['plan']) is dict and type(direct['answer']) is dict
            and type(direct['sql']) is list and type(record.get('prediction')) is dict
            and record['prediction'] == direct['answer'])


def _complete_rows(trace):
    if (type(trace) is not dict or set(trace) != {'sql', 'params', 'rows'}
            or type(trace['params']) is not list or type(trace['rows']) is not list):
        return False
    return all(type(row) is list and all(
        type(cell) in (str, int, bool, type(None))
        or type(cell) is float and math.isfinite(cell) for cell in row)
        for row in trace['rows'])


def normalize_native_result(record):
    """Deep-copy a native result, sorting only eligible source_plan SQL row bags.

    No predictions, answers, contracts, evidence, request fields, SQL text,
    parameters, trace entry order, or latency fields are normalized.
    """
    result = deepcopy(record)
    if _direct_success(result):
        for trace in result['source_plan']['sql']:
            if _complete_rows(trace) and _unordered_query(trace['sql']):
                trace['rows'].sort(key=lambda row: json.dumps(
                    row, ensure_ascii=False, allow_nan=False, separators=(',', ':')))
    return result


def verify_direct_trace_permutation(a, b):
    """Whether two direct successes are equal after only allowed row sorting."""
    return (_direct_success(a) and _direct_success(b)
            and normalize_native_result(a) == normalize_native_result(b))
