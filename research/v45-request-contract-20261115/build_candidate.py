"""Build a V45 derivative; baseline bytes, model and prepared data stay untouched."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import textwrap

HERE = Path(__file__).resolve().parent
BASE_FREEZE_SHA = '1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
CONFIG_SHA = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
POOL_SHA = '5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError('original V45 integration marker differs: ' + old[:80])
    return text.replace(old, new, 1)


def intent_source(text):
    text = replace_once(text, 'from src.plan import periods, schema\n',
        'from src.plan import periods, schema\n'
        'from src.plan.request_statistic import total_evidence\n'
        'from src.plan.rolling_request import rolling_evidence\n')
    text = replace_once(text, '    result["fields"].update(trusted)\n', textwrap.indent(textwrap.dedent('''\
        operator_base = question_evidence(question, names, profile or {}, as_of=as_of,
            calendar=calendar, shift_policy=shift_policy, ranking_criteria=ranking_criteria) if isinstance(question, str) else None
        if operator_base:
            operator_fields = operator_base['fields']
            if operator_fields['period'].get('rolling_request') is True:
                trusted['period'] = operator_fields['period']
            if 'statistic' in operator_fields:
                trusted['statistic'] = operator_fields['statistic']
        result["fields"].update(trusted)
    '''), '    '))
    text = replace_once(text, '        result["fields"][field].pop("required_args", None)\n',
        '        result["fields"][field].pop("owned_span", None)\n'
        '        result["fields"][field].pop("rolling_request", None)\n'
        '        result["fields"][field].pop("required_args", None)\n')
    text = replace_once(text,
        'def question_evidence(question, names, profile, *, as_of=None, calendar=None, shift_policy=False, ranking_criteria=None):\n'
        '    result = _question_semantics(question, profile, names=names)\n',
        'def _base_question_evidence(question, names, profile, *, as_of=None, calendar=None, shift_policy=False, ranking_criteria=None):\n'
        '    result = _question_semantics(question, profile, names=names)\n'
        '    rolling = rolling_evidence(question, names, profile, as_of, calendar)\n'
        '    if rolling:\n'
        '        result["fields"]["period"] = {**rolling, "rolling_request": True}\n')
    text = replace_once(text,
        '                entry = mentioned.setdefault((match.start(), match.end()), {"roles": set(), "keys": set()})\n',
        '                if rolling and rolling["owned_span"]["start"] <= match.start() and match.end() <= rolling["owned_span"]["end"]:\n'
        '                    continue\n'
        '                entry = mentioned.setdefault((match.start(), match.end()), {"roles": set(), "keys": set()})\n')
    wrapper = textwrap.dedent('''\
    def question_evidence(question, names, profile, *, as_of=None, calendar=None, shift_policy=False, ranking_criteria=None):
        result = _base_question_evidence(question, names, profile, as_of=as_of, calendar=calendar,
            shift_policy=shift_policy, ranking_criteria=ranking_criteria)
        statistic = total_evidence(question, names, profile, result)
        if statistic:
            result['fields']['statistic'] = statistic
        return result


    def _rolling_scope_question(question, contract):
        period = (contract or {}).get('fields', {}).get('period', {})
        owned = period.get('owned_span') or {}
        proof = period.get('evidence') or []
        start, end = owned.get('start'), owned.get('end')
        if (period.get('state') == 'known' and period.get('rolling_request') is True
                and (period.get('value') or {}).get('kind') == 'last_n_days'
                and type(start) is int and type(end) is int and 0 <= start < end <= len(question)
                and proof == [{'source': 'question', 'start': start, 'end': end, 'text': question[start:end]}]):
            return question[:start] + ' ' * (end - start) + question[end:]
        return question


    ''')
    text = replace_once(text, 'def _entity_comparison(question, entities, evidence, result):\n',
                         wrapper + 'def _entity_comparison(question, entities, evidence, result):\n')
    text = replace_once(text, '            if field == "entities":\n', textwrap.indent(textwrap.dedent('''\
        if field == 'statistic':
            per_day = (leaf.get('args') or {}).get('per_day', False)
            findings.append({'field': field, 'state': 'match' if expected == 'period_total' and per_day is False else 'contradiction',
                'expected': expected, 'actual': 'calendar_day_mean' if per_day else 'period_total',
                'evidence': entry['evidence'], 'plan_path': path})
            continue
        if field == "entities":
    '''), '            '))
    ast.parse(text)
    return text


def scope_source(text):
    text = replace_once(text,
        'from src.plan.intent import PAYMENT_PAIR_METHODS, _period_identity, counter_revenue_share_month, plan_operation, walk_plans\n',
        'from src.plan.intent import PAYMENT_PAIR_METHODS, _period_identity, counter_revenue_share_month, plan_operation, walk_plans, _rolling_scope_question\n')
    text = replace_once(text,
        "    if names is None or plan.get('type') in {'unsupported','unanswerable'}:return []\n",
        "    if names is None or plan.get('type') in {'unsupported','unanswerable'}:return []\n"
        '    question = _rolling_scope_question(question, deterministic_intent)\n')
    ast.parse(text)
    return text


def build(target, parent, helpers=HERE):
    target, parent, helpers = Path(target), Path(parent), Path(helpers)
    freeze_path = parent/'research/v45-goal/source-freeze.json'
    freeze_bytes = freeze_path.read_bytes()
    if sha(freeze_bytes) != BASE_FREEZE_SHA:
        raise ValueError('selected V45 freeze differs')
    original = {n: h for n, h in json.loads(freeze_bytes).items() if n.startswith('src/')}
    actual = {str(p.relative_to(parent)): p.read_bytes() for p in (parent/'src').rglob('*')
              if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'}
    if len(original) != 58 or {n: sha(b) for n,b in actual.items()} != original:
        raise ValueError('original source58 differs')
    config = (parent/'research/v45-goal/candidate-config.json').read_bytes()
    if sha(config) != CONFIG_SHA or sha(actual['src/plan/examples.jsonl']) != POOL_SHA:
        raise ValueError('original configuration or R0 differs')
    changed = dict(actual)
    changed['src/plan/intent.py'] = intent_source(actual['src/plan/intent.py'].decode()).encode()
    changed['src/plan/scope.py'] = scope_source(actual['src/plan/scope.py'].decode()).encode()
    for old, new in [('statistic.py','request_statistic.py'), ('rolling.py','rolling_request.py')]:
        data = (helpers/old).read_bytes()
        ast.parse(data)
        changed['src/plan/'+new] = data
    if target.exists():
        raise ValueError('candidate output must be fresh')
    for name, data in changed.items():
        path = target/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    for name,data in [('research/v45-goal/source-freeze.json',freeze_bytes),
                      ('research/v45-goal/candidate-config.json',config)]:
        p=target/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
    pins = {n: sha(b) for n,b in sorted(changed.items())}
    (target/'source-freeze.json').write_text(json.dumps(pins,indent=2)+'\n')
    manifest = dict(baseline_freeze_sha256=BASE_FREEZE_SHA, configuration_sha256=CONFIG_SHA,
        corpus_sha256=POOL_SHA, files_sha256=pins, production_files=60,
        modified=[n for n in original if original[n] != pins[n]],
        added=sorted(set(pins)-set(original)), cache_version=8,semantic_version=36,
        helper_files_sha256={n:sha((helpers/n).read_bytes()) for n in ('statistic.py','rolling.py')})
    (target/'candidate.json').write_text(json.dumps(manifest,indent=2)+'\n')
    assert {n:sha((parent/n).read_bytes()) for n in original} == original
    return manifest


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--parent',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    result=build(args.out,args.parent)
    print(json.dumps({k:result[k] for k in ('production_files','modified','added')}))
