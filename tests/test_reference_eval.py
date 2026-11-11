import pytest
from scripts.evaluate_reference import compare


def test_reference_comparison_keeps_provisional_groups_and_missing_predictions():
    refs = [{'id':'a','type':'number','answer':3}, {'id':'b','type':'number','answer':4},
            {'id':'c','type':'number','answer':5}, {'id':'d','type':'abstain'}]
    preds = [{'id':'a','type':'number','answer':3}, {'id':'b','type':'number','answer':9}]
    evidence = [{'id':r['id'],'answer':r,'evidence_class':('independent_raw' if r['id']=='a' else 'inherited_v5_unverified')} for r in refs]
    report = compare(preds, refs, evidence)
    assert report['reference_is_gold'] is False
    assert report['all'] == {'n':3,'matching':1,'differing':1,'abstained':1,'PA_vs_reference':0.0}
    assert report['by_evidence']['independent_raw']['PA_vs_reference'] == 1
    assert report['reference_abstentions_excluded'] == 1


def test_reference_comparison_uses_official_table_row_semantics():
    ref = {'id':'a','type':'table','answer':{'columns':['x'],'rows':[[1],[2]]}}
    pred = {'id':'a','type':'table','answer':{'columns':['x'],'rows':[[2],[1]]}}
    assert compare([pred],[ref])['all']['matching'] == 1


@pytest.mark.parametrize('preds,refs', [
    ([{'id':'a','type':'abstain'}]*2,[{'id':'a','type':'number','answer':1}]),
    ([{'id':'unknown','type':'abstain'}],[{'id':'a','type':'number','answer':1}]),
    ([],[{'id':'a','type':'number','answer':1}]*2),
])
def test_reference_comparison_rejects_duplicate_or_unknown_ids(preds, refs):
    with pytest.raises(ValueError): compare(preds,refs)


def test_reference_comparison_rejects_stale_evidence():
    ref={'id':'a','type':'number','answer':1}
    evidence=[{'id':'a','answer':{'id':'a','type':'number','answer':2},'evidence_class':'independent_raw'}]
    with pytest.raises(ValueError,match='provenance'): compare([], [ref], evidence)
