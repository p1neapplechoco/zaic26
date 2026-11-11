"""Recorded vehicle formatting identities, without model-family inference."""
import unicodedata

import pytest

from test_plan_auxiliary import answer, aux
from src.plan.names import NameIndex
from src.plan.schema import PlanError


def tickets(models, *, same_plate=False):
    return [dict(order_id=f'O{i}', ordered_at='2026-06-01',
                 vehicle=f'{model} 59A-12345', model=model,
                 plate='59A-12345' if same_plate else f'59A-{12345+i}',
                 job='Synthetic job', warranty=False, order_total=100)
            for i, model in enumerate(models)]


def test_formatting_aliases_share_filter_and_grouped_revenue(tmp_path):
    models = ['Sky Lark', 'SkyLark', 'SKY-LARK', 'Sky.Lark', 'Other']
    records = tickets(models)
    # The combined vehicle and standalone plate must describe the same ticket.
    for row in records:
        row['vehicle'] = f"{row['model']} {row['plate']}"
    sem = aux(tmp_path, {'tickets': records})
    result = answer(sem, 'revenue', type='table', by='model')
    assert result['answer']['rows'] == [['Sky Lark', 400], ['Other', 100]]
    names = NameIndex.from_semantic(sem)
    for alias in models[:-1]:
        assert names.resolve('model', alias) == ['Sky Lark']
        assert answer(sem, 'revenue', where=[dict(field='model', value=alias)])['answer'] == 400
    assert answer(sem, 'plate_count', where=[dict(field='model', value='SkyLark')])['answer'] == 4
    assert sem.profile['capabilities']['repair_tickets']['model_aliases'] == {
        'Sky Lark': 'Sky Lark', 'SkyLark': 'Sky Lark', 'SKY-LARK': 'Sky Lark',
        'Sky.Lark': 'Sky Lark', 'Other': 'Other'}


def test_model_identity_preserves_letters_digits_and_generic_bridges(tmp_path):
    models = ['Nova', 'Nova X', 'Nova 125', 'Nova 150', 'Nova FI', 'Nova α', 'Nova Alpha', 'NV']
    sem = aux(tmp_path, {'tickets': tickets(models, same_plate=True)})
    rows = answer(sem, 'revenue', type='table', by='model')['answer']['rows']
    assert {label: amount for label, amount in rows} == {label: 100 for label in models}
    names = NameIndex.from_semantic(sem)
    for model in models:
        assert names.resolve('model', model) == [model]
    with pytest.raises(PlanError, match='not found'):
        names.resolve('model', 'Invented alias')


def test_model_identity_is_unicode_normalized_and_order_independent():
    from src.plan.model_identity import canonical_models, model_key
    nfc = 'Étoile Jet'
    nfd = unicodedata.normalize('NFD', nfc)
    values = [nfc, nfd, 'ÉTOILEJET']
    forward = canonical_models(values)
    assert forward == canonical_models(reversed(values))
    assert len(set(forward.values())) == 1
    assert model_key('Nova α') != model_key('Nova Alpha')
    assert model_key('Nova 125') != model_key('Nova 150')
    assert canonical_models(['?', '!']) == {'?': '?', '!': '!'}


def test_model_alias_metadata_cannot_invent_absent_canonical_values(tmp_path):
    sem = aux(tmp_path, {'tickets': tickets(['Present'])})
    sem.profile['capabilities']['repair_tickets']['model_aliases'] = {'Bad alias': 'Absent'}
    with pytest.raises(PlanError, match='not found'):
        NameIndex.from_semantic(sem).resolve('model', 'Bad alias')


@pytest.mark.parametrize('value', [None, 125, False])
def test_nonstring_unknown_models_keep_name_resolution_error(value):
    names = NameIndex({'model': [('Sky Lark', 'Sky Lark')]}, set(), set())
    with pytest.raises(PlanError, match='not found'):
        names.resolve('model', value)


def test_model_lookup_keeps_existing_accent_insensitive_fallback():
    names = NameIndex({'model': [('Étoile Jet', 'Étoile Jet')]}, set(), set())
    assert names.resolve('model', 'Etoile Jet') == ['Étoile Jet']
