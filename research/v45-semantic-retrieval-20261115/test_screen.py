"""Hand-computed retrieval aggregation and fail-closed asset boundaries."""
import importlib.util
import hashlib
import json
from pathlib import Path
import shutil

import pytest


HERE=Path(__file__).resolve().parent


def screen():
    path=HERE/'screen.py'
    assert path.exists(), 'CPU semantic retrieval screen is not implemented'
    spec=importlib.util.spec_from_file_location('semantic_proxy_screen_test',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def cases(values):
    return [dict(row_index=i,operation='number' if i<2 else 'list',matches={'all_dimensions':pair}) for i,pair in enumerate(values)]


def test_query_micro_and_equal_operation_macro_have_different_weighting():
    module=screen();legacy=module.legacy_helpers()
    baseline=cases([[True,False],[False,False],[True,True]])
    semantic=cases([[True,True],[False,True],[False,False]])
    base,new=legacy.summarize(baseline),legacy.summarize(semantic)
    assert base['micro']['all_dimensions']['neighbor_agreement_at2']==new['micro']['all_dimensions']['neighbor_agreement_at2']==0.5
    assert base['macro_by_operation']['all_dimensions']['neighbor_agreement_at2']==0.625
    assert new['macro_by_operation']['all_dimensions']['neighbor_agreement_at2']==0.375
    assert base['by_operation']['number']['count']==2 and base['by_operation']['list']['count']==1


def test_paired_gains_losses_use_each_query_and_report_operation_macro():
    result=screen().paired(cases([[True,False],[False,False],[True,True]]),cases([[True,True],[False,True],[False,False]]))
    metrics=result['micro']['all_dimensions']
    assert metrics['neighbor_agreement_at2']==dict(gains=2,losses=1,ties=0,mean_delta=0.0)
    assert metrics['hit_at2']==dict(gains=1,losses=1,ties=1,mean_delta=0.0)
    assert metrics['top1_agreement']==dict(gains=0,losses=1,ties=2,mean_delta=-1/3)
    assert result['macro_by_operation']['all_dimensions']['neighbor_agreement_at2']==-0.25
    assert result['by_operation']['number']['count']==2
    assert result['by_operation']['list']['changes']['all_dimensions']['neighbor_agreement_at2']['losses']==1


@pytest.mark.parametrize('bad',['missing','duplicate','operation'])
def test_incomplete_or_misaligned_query_pairs_are_rejected(bad):
    baseline=cases([[True,False],[False,False],[True,True]])
    semantic=cases([[True,True],[False,True],[False,False]])
    if bad=='missing': semantic.pop()
    elif bad=='duplicate': semantic[1]['row_index']=0
    else: semantic[0]['operation']='foreign'
    with pytest.raises(ValueError): screen().paired(baseline,semantic)


def test_rewritten_encoder_manifest_cannot_authorize_weights(tmp_path):
    manifest=tmp_path/'manifest.json';manifest.write_text('{"revision":"614241f622f53c4eeff9890bdc4f31cfecc418b3","files":{}}')
    with pytest.raises(ValueError,match='manifest pin'): screen().verify_encoder(tmp_path,manifest)


def test_pinned_manifest_with_missing_asset_fails_before_encoder_load(tmp_path):
    manifest=tmp_path/'manifest.json';shutil.copyfile(HERE/'ENCODER_ASSETS.json',manifest)
    with pytest.raises(ValueError,match='encoder asset'): screen().verify_encoder(tmp_path,manifest)


@pytest.mark.parametrize('change',['extra','symlink'])
def test_additional_loader_file_or_asset_symlink_cannot_escape_manifest(tmp_path,monkeypatch,change):
    module=screen();directory=tmp_path/'encoder';directory.mkdir()
    files={}
    for name in json.loads((HERE/'ENCODER_ASSETS.json').read_text())['files']:
        data=('fictional '+name).encode();(directory/name).write_bytes(data)
        files[name]={'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)}
    manifest=tmp_path/'manifest.json';manifest.write_text(json.dumps({'revision':'614241f622f53c4eeff9890bdc4f31cfecc418b3','files':files}))
    monkeypatch.setattr(module,'ENCODER_MANIFEST_SHA',hashlib.sha256(manifest.read_bytes()).hexdigest())
    if change=='extra': (directory/'added_tokens.json').write_text('{}')
    else:
        p=directory/'config.json';target=tmp_path/'shared-config.json';p.rename(target);p.symlink_to(target)
    with pytest.raises(ValueError,match='encoder asset inventory'): module.verify_encoder(directory,manifest)
