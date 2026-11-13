"""Fictional staff workdays own grouping, without choosing a result format."""
from pathlib import Path
from types import SimpleNamespace
import unicodedata

import pytest

from src.plan import intent, rules
from src.plan.engine import evaluate
from src.plan.names import NameIndex, RAW
from src.plan.pipeline import PlanConfig, PlanPipeline
from test_plan_auxiliary import aux

ASOF = '2026-07-15'
QUESTION = 'Số ngày làm việc của từng thợ tháng trước?'


def context(label=None, role='customer'):
    pairs = {r: [] for r in {*RAW, 'item', 'customer', 'job', 'payment_method'}}
    pairs['staff'] = [('An', 'An'), ('Bình', 'Bình')]
    if label: pairs[role].append((label, label))
    names = NameIndex(pairs, set(), set()); names.staff_aliases = {}
    profile = {'measures': ['active_days'], 'fields': ['staff'], 'source_errors': [],
        'unmatched_declared_sources': [], 'source_bindings': [
        {'table': 'fictional_tickets', 'roles': {'Ref': 'order_id', 'Date': 'ordered_at', 'Worker': 'staff'},
         'source_identities': [{'declared': 'fictional_tickets.csv', 'extracted': 'fictional_tickets.csv',
                                'identity': 'fictional_tickets.csv', 'transform': 'exact'}]}]}
    return names, profile


def contract(question=QUESTION, ctx=None):
    return intent.question_evidence(question, *(ctx or context()), as_of=ASOF)


def grouping_conflicts(plan, evidence):
    return [f for f in intent.check_intent(plan, evidence, as_of=ASOF)
            if f['field'] == 'grouping' and f['state'] == 'contradiction']


@pytest.mark.parametrize('question', [
    QUESTION,
    'SO NGAY LAM VIEC CUA TUNG THO THANG TRUOC?',
    'Cho biết số ngày làm việc của từng thợ tháng 5/2042?',
    'Trong tháng 5/2042, số ngày làm việc của từng thợ là bao nhiêu?',
    'Số ngày làm việc của từng nhân viên tháng trước?',
    'Số ngày đi làm của từng thợ tháng trước?',
])
def test_owned_per_staff_workdays_rejects_scalar_but_does_not_choose_output(question):
    c = contract(question); fields = c['fields']
    assert fields['grouping']['state'] == 'known' and fields['grouping']['value'] == 'staff'
    assert fields['measure']['value'] == 'active_days'
    assert fields['period']['state'] == 'known'
    assert fields['output']['state'] == fields['operation']['state'] == 'unknown'
    scalar = {'type': 'number', 'measure': 'active_days', 'period': fields['period']['value']}
    assert grouping_conflicts(scalar, c)
    assert not grouping_conflicts({**scalar, 'type': 'table', 'by': 'staff'}, c)
    assert intent.source_plan(question, context()[0], c) is None
    proof = fields['grouping']['evidence']
    assert any(e['source'] == 'semantic' for e in proof)
    for e in proof:
        if e['source'] == 'question': assert question[e['start']:e['end']] == e['text']


@pytest.mark.parametrize('origin', ['model', 'deterministic'])
def test_revalidation_recomputes_original_staff_proof_instead_of_a_wrong_group(origin):
    names, profile = context(); c = contract(); c['fields']['grouping'] = {
        'state': 'known', 'value': 'day', 'evidence': [
        {'source': 'question', 'start': 0, 'end': len(QUESTION), 'text': QUESTION}]}
    checked = intent.validate_evidence(QUESTION, c, origin=origin, names=names, profile=profile, as_of=ASOF)
    assert checked['fields']['grouping']['value'] == 'staff'
    assert checked['fields']['measure']['value'] == 'active_days'
    assert checked['fields']['period']['value'] == {'kind': 'last_month'}
    assert checked['fields']['output']['state'] == 'unknown'


NEGATIVE_QUESTIONS = [
    'Không tính số ngày làm việc của từng thợ tháng trước?',
    '"Số ngày làm việc của từng thợ" tháng trước?',
    '`Số ngày làm việc của từng thợ` tháng trước?',
    'Giải thích cụm số ngày làm việc của từng thợ tháng trước?',
    'Số ngày làm việc tháng trước; doanh thu của từng thợ?',
    'Số ngày làm việc của từng thợ và doanh thu tháng trước?',
    'Số ngày làm việc của từng thợ theo từng ngày tháng trước?',
    'Số ngày làm việc của từng thợ và số ngày làm việc của từng thợ tháng trước?',
    'Số ngày làm việc "của từng thợ" tháng trước?',
    'Số ngày làm việc của tùng thợ tháng trước?',
    unicodedata.normalize('NFD', QUESTION),
]


@pytest.mark.parametrize('question', NEGATIVE_QUESTIONS)
def test_unowned_or_competing_staff_cue_cannot_create_grouping(question):
    assert contract(question)['fields']['grouping']['state'] == 'unknown'


@pytest.mark.parametrize('origin', ['model', 'deterministic'])
@pytest.mark.parametrize('question', NEGATIVE_QUESTIONS[:4] + NEGATIVE_QUESTIONS[-1:])
def test_revalidation_does_not_restore_grouping_from_an_unowned_literal(origin, question):
    names, profile = context(); fake = intent.unknown_contract(origin)
    fake['fields']['grouping'] = {'state': 'known', 'value': 'staff', 'evidence': [
        {'source': 'question', 'start': 0, 'end': len(question), 'text': question}]}
    assert intent.validate_evidence(question, fake, origin=origin, names=names,
        profile=profile, as_of=ASOF)['fields']['grouping']['state'] == 'unknown'


@pytest.mark.parametrize('label,role', [
    ('Số ngày làm việc', 'item'), ('Thợ', 'customer'), ('Từng thợ', 'staff'),
    ('của từng thợ', 'payment_method'), ('Thợ tháng trước', 'customer'),
])
def test_source_identity_overlap_with_head_or_cue_keeps_grouping_unknown(label, role):
    names, profile = context(label, role); c = contract(ctx=(names, profile))
    assert c['fields']['grouping']['state'] == 'unknown'
    assert c['fields']['measure']['value'] == 'active_days'
    assert c['fields']['period']['value'] == {'kind': 'last_month'}
    fake = intent.unknown_contract('model'); fake['fields']['grouping'] = {
        'state': 'known', 'value': 'staff', 'evidence': [
        {'source': 'question', 'start': 0, 'end': len(QUESTION), 'text': QUESTION}]}
    assert intent.validate_evidence(QUESTION, fake, names=names, profile=profile,
        as_of=ASOF)['fields']['grouping']['state'] == 'unknown'


@pytest.mark.parametrize('missing', ['names', 'inventory', 'staff_aliases', 'source_error', 'staff_role', 'source_identity'])
def test_incomplete_source_proof_never_strengthens_staff_grouping(missing):
    names, profile = context()
    if missing == 'names': names = None
    elif missing == 'inventory': names.pairs.pop('ingredient')
    elif missing == 'staff_aliases': names.staff_aliases = None
    elif missing == 'source_error': profile['source_errors'] = ['fictional missing source']
    elif missing == 'staff_role': profile['source_bindings'][0]['roles'].pop('Worker')
    else: profile['source_bindings'][0]['source_identities'][0].pop('identity')
    assert contract(ctx=(names, profile))['fields']['grouping']['state'] == 'unknown'
    fake = intent.unknown_contract('model'); fake['fields']['grouping'] = {
        'state': 'known', 'value': 'staff', 'evidence': [
        {'source': 'question', 'start': 0, 'end': len(QUESTION), 'text': QUESTION}]}
    assert intent.validate_evidence(QUESTION, fake, names=names, profile=profile,
        as_of=ASOF)['fields']['grouping']['state'] == 'unknown'


def test_detached_quoted_note_preserves_an_independent_existing_grouping():
    q = 'Tháng 3/2044 doanh thu theo từng ngày? Ghi chú: "Số ngày làm việc của từng thợ".'
    c = contract(q)
    assert c['fields']['grouping']['value'] == 'day'
    assert c['fields']['period']['value'] == {'kind': 'month', 'month': '2044-03'}


@pytest.mark.parametrize('tail,observed', [
    ('của mặt hàng "Số ngày làm việc của từng thợ" là bao nhiêu?', True),
    ('của mặt hàng "Số ngày làm việc của từng thợ" là bao nhiêu?', False),
    ('? Dòng mô tả dùng cụm "Số ngày làm việc của từng thợ".', False),
    ('? Tiêu đề: Số ngày làm việc của từng thợ.', False),
    ('? Lưu ý: Số ngày làm việc của từng thợ.', False),
])
def test_unowned_workday_operand_preserves_original_day_grouping_in_all_origins(tail, observed):
    names, profile = context('Số ngày làm việc của từng thợ' if observed else None, 'item')
    if observed:
        profile['fields'].append('item'); profile['source_bindings'][0]['roles']['Item'] = 'item_name'
    q = 'Tháng trước doanh thu theo từng ngày ' + tail
    assert contract(q, (names, profile))['fields']['grouping']['value'] == 'day'
    for origin in ['model', 'deterministic']:
        fake = intent.unknown_contract(origin); fake['fields']['grouping'] = {
            'state': 'known', 'value': 'staff', 'evidence': [
            {'source': 'question', 'start': 0, 'end': len(q), 'text': q}]}
        checked = intent.validate_evidence(q, fake, names=names, profile=profile, origin=origin, as_of=ASOF)
        assert checked['fields']['grouping']['value'] == 'day'


@pytest.mark.parametrize('q', [
    'Số ngày làm việc của từng thợ và doanh thu theo từng ngày tháng trước?',
    'Tháng trước doanh thu theo từng ngày và số ngày làm việc của từng thợ? Ghi chú: "Số ngày làm việc của từng thợ".',
])
def test_another_active_ask_does_not_restore_a_competing_day_grouping(q):
    assert contract(q)['fields']['grouping']['state'] == 'unknown'


def test_repeated_quoted_notes_preserve_independent_day_grouping_in_all_origins():
    q = 'Tháng trước doanh thu theo từng ngày? Ghi chú: "Số ngày làm việc của từng thợ" và "Số ngày làm việc của từng thợ".'
    names, profile = context()
    assert contract(q)['fields']['grouping']['value'] == 'day'
    for origin in ['model', 'deterministic']:
        fake = intent.unknown_contract(origin); fake['fields']['grouping'] = {
            'state': 'known', 'value': 'staff', 'evidence': [
            {'source': 'question', 'start': 0, 'end': len(q), 'text': q}]}
        checked = intent.validate_evidence(q, fake, names=names, profile=profile, origin=origin, as_of=ASOF)
        assert checked['fields']['grouping']['value'] == 'day'


def test_a_quoted_staff_noun_cannot_restore_forged_grouping_in_either_origin():
    q = 'Số ngày làm việc của từng "thợ" tháng trước?'
    names, profile = context()
    assert contract(q)['fields']['grouping']['state'] == 'unknown'
    for origin in ['model', 'deterministic']:
        fake = intent.unknown_contract(origin); fake['fields']['grouping'] = {
            'state': 'known', 'value': 'staff', 'evidence': [
            {'source': 'question', 'start': 0, 'end': len(q), 'text': q}]}
        assert intent.validate_evidence(q, fake, names=names, profile=profile,
            origin=origin, as_of=ASOF)['fields']['grouping']['state'] == 'unknown'


def two_staff(tmp_path):
    rows = [dict(order_id=f'O{i}', ordered_at=f'2026-06-{day:02}', vehicle='Wave '+plate,
        plate=plate, model='Wave', job='Thay nhớt máy', warranty=warranty,
        staff=staff, order_total=0 if warranty else 100)
        for i, day, plate, staff, warranty in [
            (1, 1, '59A-10001', 'An', False), (2, 2, '59A-10001', 'An', False),
            (3, 3, '59A-10009', 'An', True), (4, 2, '59B-10002', 'Bình', False),
            (5, 4, '59B-10002', 'Bình', False)]]
    sem = aux(tmp_path, {'fictional_tickets': rows})
    # This synthetic fixture declares the exact source used to build its tables.
    sem.profile['source_bindings'] = context()[1]['source_bindings']
    sem.profile['source_bindings'][0]['roles'] = {key: key for key in ('order_id', 'ordered_at', 'staff')}
    return sem, NameIndex.from_semantic(sem)


def test_two_staff_executable_counterplan_has_a_different_grain(tmp_path):
    sem, names = two_staff(tmp_path); c = contract(ctx=(names, sem.profile))
    scalar = {'type': 'number', 'measure': 'active_days', 'period': {'kind': 'last_month'}}
    grouped = {**scalar, 'type': 'table', 'by': 'staff'}
    assert evaluate(scalar, sem, names, ASOF, None)['answer'] == 4
    assert evaluate(grouped, sem, names, ASOF, None)['answer']['rows'] == [['An', 3], ['Bình', 2]]
    assert grouping_conflicts(scalar, c) and not grouping_conflicts(grouped, c)
    count_staff = {**scalar, 'by': 'staff', 'pick': {'output': 'count'}}
    assert evaluate(count_staff, sem, names, ASOF, None)['answer'] == 2
    assert not [f for f in intent.check_intent(count_staff, c, as_of=ASOF) if f['state'] == 'contradiction']


def test_equivalent_repeat_plate_count_representations_stay_admissible(tmp_path):
    sem, names = two_staff(tmp_path)
    q = 'Có bao nhiêu biển số quay lại ít nhất 2 lần có thu tiền tháng này?'
    c = intent.question_evidence(q, names, sem.profile, as_of='2026-06-15')
    scalar = {'type': 'number', 'measure': 'repeat_plates', 'period': {'kind': 'this_month'}}
    grouped = {**scalar, 'by': 'plate', 'pick': {'output': 'count'}}
    for plan in [scalar, grouped]:
        assert evaluate(plan, sem, names, '2026-06-15', None)['answer'] == 2
        assert not [f for f in intent.check_intent(plan, c, as_of='2026-06-15') if f['state'] == 'contradiction']


def test_real_deterministic_intent_consumer_uses_staff_proof_without_a_model():
    names, profile = context(); sem = SimpleNamespace(profile=profile, status='ok')
    pipe = object.__new__(PlanPipeline); pipe._sem_names = lambda biz: (sem, names)
    pipe.rulebook = Path('data/train/rulebook.md').read_text(); pipe.comparisons = rules.enabled_comparisons(pipe.rulebook); pipe.cal = None
    class NoModel:
        def chat(self, *args, **kwargs): raise AssertionError('no model for deterministic intent')
    pipe.llm = NoModel()
    c, extraction = pipe._intent({'id': 'fictional', 'business_id': 'fictional', 'question': QUESTION,
        'as_of_date': ASOF}, PlanConfig(intent_checks=True, extended_tools=True))
    assert extraction is None and c['fields']['grouping']['value'] == 'staff'
    assert c['fields']['output']['state'] == 'unknown'
