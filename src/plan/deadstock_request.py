"""Own the approved prior-sold/zero-sale item count, without inventory assumptions."""
from copy import deepcopy
import datetime as dt
import hashlib
import re
import unicodedata

from src.normalizer.vn_text import strip_accents
from src.plan import rules, schema

KEY = 'deadstock_request'
_ROW = 'Mặt hàng không bán được trong kỳ (ế)'
_ROW_SHA = 'd38f0b35fb9e5ac5e2eb8b76b6072bb4df1cd078f417463788618852d05ade57'
_REF = rules._r(rules.S5, _ROW)
_WORDS = {
    'trong': {'trong'}, 'giai': {'giai'}, 'doan': {'đoạn', 'doan'}, 'tu': {'từ', 'tu'},
    'den': {'đến', 'den'}, 'het': {'hết', 'het'}, 'co': {'có', 'co'}, 'bao': {'bao'},
    'nhieu': {'nhiêu', 'nhieu'}, 'mat': {'mặt', 'mat'}, 'hang': {'hàng', 'hang'},
    'san': {'sản', 'san'}, 'pham': {'phẩm', 'pham'}, 'so': {'số', 'so'}, 'dem': {'đếm', 'dem'},
    'bi': {'bị', 'bi'}, 'e': {'ế'}, 'khong': {'không', 'khong'}, 'ban': {'bán', 'ban'},
    'duoc': {'được', 'duoc'}, 'la': {'là', 'la'}, 'nhi': {'nhỉ', 'nhi'},
    'thang': {'tháng', 'thang'}, 'nam': {'năm', 'nam'},
}
_DAY = r'\d{1,2}/\d{1,2}/\d{4}'
_MONTH = r'thang \d{1,2}(?:/\d{4}| nam \d{4})'
_RANGE = rf'(?:giai doan (?:tu )?|tu ){_DAY} den(?: het)? {_DAY}'
_PERIOD = rf'(?P<period>{_MONTH}|{_RANGE})'
_NOUN = r'(?P<noun>mat hang|san pham)'
_CONDITION = r'(?P<condition>(?:bi )?e|khong ban duoc)'
_TAIL = r'(?: nhi)?[?.]?'
_COUNT = rf'(?:co )?bao nhieu {_NOUN} {_CONDITION}'
_LAYOUTS = (
    rf'(?:trong )?{_PERIOD},? {_COUNT}{_TAIL}',
    rf'{_COUNT} trong {_PERIOD}{_TAIL}',
    rf'so {_NOUN} {_CONDITION} trong {_PERIOD} la bao nhieu{_TAIL}',
    rf'dem (?:so )?{_NOUN} {_CONDITION} trong {_PERIOD}{_TAIL}',
)


def policy(rulebook):
    """Approve the definition separately from availability of its base measure."""
    if not isinstance(rulebook, str):
        return None
    try:
        parsed = rules.parse_rulebook(rulebook)
        row = parsed.get(rules.S5, {}).get('rows', {}).get(_ROW)
        if row is None or sum(_ROW in section['rows'] for section in parsed.values()) != 1:
            return None
        normalized = ' '.join(unicodedata.normalize('NFC', f"{_ROW} | {row['text']}").split())
        cur = rules.hashes(parsed)
        if (hashlib.sha256(normalized.encode()).hexdigest() != _ROW_SHA
                or cur.get(_REF) not in rules._accepted().get(_REF, ())
                or 'order_count' not in rules.enabled_measures(rulebook)):
            return None
        return {'source': 'rulebook', 'section': rules.S5, 'row': _ROW, 'h12': row['hash'],
                'sha256': _ROW_SHA, 'section_h12': parsed[rules.S5]['hash'],
                'rulebook_sha256': hashlib.sha256(rulebook.encode()).hexdigest(),
                'guards': {ref: cur[ref] for ref in rules.MEASURE_RULES['order_count']}}
    except (KeyError, TypeError, ValueError):
        return None


def _policy_ok(value):
    if not isinstance(value, dict) or set(value) != {
            'source', 'section', 'row', 'h12', 'sha256', 'section_h12', 'rulebook_sha256', 'guards'}:
        return False
    guards = value['guards']
    accepted = rules._accepted()
    return (value['source'] == 'rulebook' and value['section'] == rules.S5 and value['row'] == _ROW
            and value['h12'] == _ROW_SHA[:12] and value['sha256'] == _ROW_SHA
            and value['h12'] in accepted.get(_REF, ())
            and isinstance(value['section_h12'], str) and re.fullmatch(r'[0-9a-f]{12}', value['section_h12']) is not None
            and isinstance(value['rulebook_sha256'], str) and re.fullmatch(r'[0-9a-f]{64}', value['rulebook_sha256']) is not None
            and isinstance(guards, dict) and set(guards) == set(rules.MEASURE_RULES['order_count'])
            and all(isinstance(h, str) and h in accepted.get(ref, ()) for ref, h in guards.items()))


def _request(question):
    if not isinstance(question, str) or any(c in question for c in '\r\n;'):
        return None
    text = strip_accents(question).lower()
    if len(text) != len(question):
        return None
    for word in re.finditer(r'[^\W\d_]+', question, re.UNICODE):
        raw = word[0].casefold()
        if raw not in _WORDS.get(strip_accents(raw), ()):
            return None
    match = next((m for layout in _LAYOUTS if (m := re.fullmatch(
        r'[ \t]*'+layout.replace(' ', r'[ \t]+')+r'[ \t]*', text))), None)
    if match is None:
        return None
    raw_period = match['period']
    month = re.fullmatch(r'thang[ \t]+(\d{1,2})(?:/(\d{4})|[ \t]+nam[ \t]+(\d{4}))', raw_period)
    try:
        if month:
            date = dt.date(int(month[2] or month[3]), int(month[1]), 1)
            period = {'kind': 'month', 'month': f'{date.year:04}-{date.month:02}'}
        else:
            dates = re.findall(_DAY, raw_period)
            start, end = (dt.date(*map(int, day.split('/')[::-1])) for day in dates)
            if start > end:
                return None
            period = {'kind': 'range', 'from': start.isoformat(), 'to': end.isoformat()}
    except (TypeError, ValueError):
        return None
    span = lambda a, b: {'source': 'question', 'start': a, 'end': b, 'text': question[a:b]}
    return period, [span(0, len(question)), *(span(*match.span(key)) for key in ('period', 'noun', 'condition'))]


def _sources(names, profile):
    if (names is None or not getattr(names, 'pairs', {}).get('item') or not isinstance(profile, dict)
            or 'order_count' not in (profile.get('measures') or []) or 'item' not in (profile.get('fields') or [])
            or profile.get('source_errors') or profile.get('unmatched_declared_sources')):
        return None
    bindings = profile.get('source_bindings') or []
    if not isinstance(bindings, list) or not bindings:
        return None
    item, dated, evidence = False, False, []
    for i, binding in enumerate(bindings):
        if not isinstance(binding, dict) or not isinstance(binding.get('roles'), dict):
            return None
        values = binding['roles'].values()
        if any(not isinstance(role, str) for role in values):
            return None
        roles = set(values)
        identities = binding.get('source_identities')
        if not isinstance(identities, list) or not identities or any(not isinstance(identity, dict) or any(
                not isinstance(identity.get(key), str) or not identity[key]
                for key in ('identity', 'declared', 'extracted', 'transform')) for identity in identities):
            return None
        if 'order_id' in roles:
            item |= bool(roles & {'item_id', 'item_name'})
            dated |= 'ordered_at' in roles
            evidence.extend({'source': 'semantic', 'pointer': f'/source_bindings/{i}', 'source_id': deepcopy(identity)}
                            for identity in identities)
    return evidence if item and dated else None


def evidence(question, names, profile, *, as_of=None, calendar=None, policy=None, origin='deterministic'):
    """Return independently owned request meaning; numeric coverage stays with the executor."""
    if not _policy_ok(policy):
        return None
    request = _request(question)
    sources = _sources(names, profile)
    if request is None or sources is None:
        return None
    period, spans = request
    provenance = spans + sources + [deepcopy(policy)]
    from src.plan.intent import unknown_contract
    result = unknown_contract(origin)
    for field, value in {'measure': 'order_count', 'period': period, 'grouping': 'item', 'operation': 'threshold',
                         'output': {'type': 'number', 'output': 'count'}, 'predicates': []}.items():
        result['fields'][field] = {'state': 'known', 'value': deepcopy(value), 'evidence': deepcopy(provenance)}
    result[KEY] = {'version': 1, 'origin': 'deterministic', 'period': period, 'population': 'previously_sold_items',
                   'zero_sales': True, 'output': 'count', 'policy': deepcopy(policy), 'evidence': provenance}
    return result


def validate_evidence(question, contract, *, names, profile, as_of=None, calendar=None, policy=None, origin=None):
    """Discard any supplied namespace and rederive from the original request and trusted context."""
    from src.plan.intent import unknown_contract
    origin = origin or (contract.get('origin', 'model') if isinstance(contract, dict) else 'model')
    return evidence(question, names, profile, as_of=as_of, calendar=calendar, policy=policy, origin=origin) or unknown_contract(origin)


def _proof_ok(proof):
    if (not isinstance(proof, dict) or set(proof) != {'version', 'origin', 'period', 'population', 'zero_sales', 'output', 'policy', 'evidence'}
            or type(proof['version']) is not int or proof['version'] != 1 or proof['origin'] != 'deterministic'
            or proof['population'] != 'previously_sold_items' or proof['zero_sales'] is not True or proof['output'] != 'count'
            or not _policy_ok(proof['policy']) or not isinstance(proof['evidence'], list)):
        return False
    try:
        schema.validate_period(proof['period'])
        return proof['period']['kind'] in {'month', 'range'}
    except (KeyError, TypeError, ValueError):
        return False


def _plan(proof):
    return {'type': 'number', 'measure': 'order_count', 'period': deepcopy(proof['period']), 'where': [],
            'args': {'sold_before': True}, 'by': 'item', 'having': {'op': 'eq', 'value': 0}, 'pick': {'output': 'count'}}


def check(plan, contract):
    """Require the complete prior-population/zero-sale/count plan, including empty item scope."""
    if not isinstance(contract, dict) or KEY not in contract:
        return None
    proof = contract[KEY]
    valid = (_proof_ok(proof) and not any(key in contract for key in
             ('quantity_difference', 'ordered_clauses', 'ordered_payment_plan')) and isinstance(plan, dict))
    if valid:
        from src.plan.intent import _period_identity
        normalized = deepcopy(plan)
        normalized['period'] = _period_identity(plan.get('period'))
        valid = (normalized == _plan(proof) and (plan.get('args') or {}).get('sold_before') is True
                 and type((plan.get('having') or {}).get('value')) is int)
    return [{'field': KEY, 'state': 'match' if valid else 'contradiction', 'plan_path': '$',
             'expected': 'count previously sold items with zero qualifying orders in the owned period',
             'evidence': proof.get('evidence', []) if isinstance(proof, dict) else []}]


def source_plan(question, names, contract):
    if not isinstance(contract, dict) or contract.get('origin') != 'deterministic' or not _proof_ok(contract.get(KEY)):
        return None
    proof = contract[KEY]
    request = _request(question)
    if (names is None or not getattr(names, 'pairs', {}).get('item') or request is None or request[0] != proof['period']
            or not all(span in proof['evidence'] for span in request[1])):
        return None
    plan = _plan(proof)
    return plan if check(plan, contract)[0]['state'] == 'match' else None
