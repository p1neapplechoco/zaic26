"""Model abbreviations need both lexical compatibility and repeated source evidence."""
import pytest

from src.plan.model_identity import canonical_models
from src.plan.names import NameIndex
from test_plan_auxiliary import answer, aux


def observed(pairs):
    from src.plan.model_identity import observed_model_aliases
    return observed_model_aliases(pairs)


@pytest.mark.parametrize('short,full', [('SL', 'Sky Lark'), ('SK', 'Sky Kite')])
def test_unique_abbreviation_needs_two_distinct_shared_plates(short, full):
    pairs = [(short, 'P1'), (full, 'P1'), (short, 'P2'), (full, 'P2')]
    aliases, evidence = observed(pairs)
    assert aliases[short] == aliases[full] == full
    assert evidence == [{'alias': short, 'canonical': full, 'shared_plates': ['P1', 'P2'],
                         'shared_plate_spellings': {'P1': ['P1'], 'P2': ['P2']},
                         'basis': 'compatible_observed_abbreviation_and_repeated_plate_identity'}]
    assert observed(reversed(pairs)) == (aliases, evidence)


@pytest.mark.parametrize('short,full', [('SL', 'Sky Lark'), ('SK', 'Skybird'), ('Lark', 'Sky Lark')])
def test_one_plate_repeated_many_times_does_not_establish_alias(short, full):
    aliases, evidence = observed([(short, 'P1'), (full, 'P1')] * 10)
    assert aliases == canonical_models([short, full])
    assert not evidence


@pytest.mark.parametrize('left,right', [('Nova', 'Nova X'), ('Nova', 'Nova 125'),
                                       ('Nova', 'Nova FI'), ('Nova', 'X Nova'), ('Nova', 'Sport Nova'),
                                       ('SL', 'Sky Lark X'), ('A', 'Sky A'),
                                       ('SK', 'Skybird'), ('Lark', 'Sky Lark')])
def test_shared_plates_never_erase_model_qualifiers(left, right):
    aliases, evidence = observed([(left, p) for p in ['P1', 'P2']] +
                                 [(right, p) for p in ['P1', 'P2']])
    assert aliases[left] != aliases[right]
    assert not evidence


def test_competing_expansions_and_conflicting_plate_identities_remain_unresolved():
    pairs = [(label, p) for p in ['P1', 'P2'] for label in ['SL', 'Sky Lark', 'Sea Lark']]
    aliases, evidence = observed(pairs)
    assert len(set(aliases.values())) == 3 and not evidence
    aliases, evidence = observed([(label, p) for p in ['P1', 'P2'] for label in ['SL', 'Sky Lark']] +
                                [('Other', 'P1')])
    assert len(set(aliases.values())) == 3 and not evidence


def test_unrelated_models_and_missing_plates_cannot_establish_alias():
    aliases, evidence = observed([(label, p) for p in ['P1', 'P2'] for label in ['Cloud', 'River']] +
                                [('SL', None), ('Sky Lark', None)])
    assert len(set(aliases.values())) == 4 and not evidence


def test_plate_formatting_cannot_multiply_identity_witnesses():
    aliases, evidence = observed([(label, p) for p in ['59A-12345', '59a 12345']
                                  for label in ['SL', 'Sky Lark']])
    assert aliases['SL'] != aliases['Sky Lark'] and not evidence


def test_plate_formatting_does_not_hide_conflicting_model_identity():
    pairs = [(label, p) for p in ['59A-12345', '59B-56789'] for label in ['SL', 'Sky Lark']]
    aliases, evidence = observed(pairs + [('Other', '59a 12345')])
    assert aliases['SL'] != aliases['Sky Lark'] and not evidence


def test_source_aliases_bind_both_query_filters_and_grouped_values(tmp_path):
    plates = ['59A-12345', '59B-56789']
    pairs = [(label, p) for p in plates for label in ['SL', 'Sky Lark']]
    records = [dict(order_id=f'O{i}', ordered_at='2026-06-01', model=model, plate=plate,
                    vehicle=f'{model} {plate}', job='Synthetic job', warranty=False, order_total=100)
               for i, (model, plate) in enumerate(pairs)]
    sem = aux(tmp_path, {'tickets': records})
    assert answer(sem, 'revenue', type='table', by='model')['answer']['rows'] == [['Sky Lark', 400]]
    assert answer(sem, 'revenue', where=[dict(field='model', value='SL')])['answer'] == 400
    assert NameIndex.from_semantic(sem).resolve('model', 'SL') == ['Sky Lark']
    assert sem.profile['capabilities']['repair_tickets']['model_alias_evidence'][0]['shared_plates'] == ['59A12345', '59B56789']
