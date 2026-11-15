"""Freeze only the approved courtesy delta; never import parent production code."""
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil

import pytest

HERE=Path(__file__).resolve().parent
BASE=next(parent/'research/goal096/frozen-v45' for parent in HERE.parents
          if (parent/'research/goal096/frozen-v45').is_dir())


def load():
    path=HERE/'build_candidate.py'
    assert path.is_file(),'courtesy-only candidate builder is not implemented'
    spec=importlib.util.spec_from_file_location('courtesy_candidate_test',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def hashes(root):
    return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file() and '__pycache__' not in p.parts}


def helper(text):
    node=next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef) and n.name=='_debt_snapshot_count_evidence')
    return ast.get_source_segment(text,node)


@pytest.fixture
def parent(tmp_path):
    output=tmp_path/'parent'
    freeze=json.loads((BASE/'research/v45-goal/source-freeze.json').read_text())
    for name in [n for n in freeze if n.startswith('src/')]+['research/v45-goal/source-freeze.json','research/v45-goal/candidate-config.json']:
        path=output/name;path.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(BASE/name,path)
    return output


def test_real_frozen_build_changes_only_approved_helper_and_retains_all58_pins(tmp_path):
    builder=load();before=hashes(BASE);target=tmp_path/'candidate'
    manifest=builder.build(target,BASE)
    baseline=json.loads((BASE/'research/v45-goal/source-freeze.json').read_text())
    expected={name:pin for name,pin in baseline.items() if name.startswith('src/')}
    actual=hashes(target/'src');actual={'src/'+name:pin for name,pin in actual.items()}
    assert len(actual)==manifest['production_files']==58
    assert manifest['files_sha256']==actual
    assert [name for name in expected if expected[name]!=actual[name]]==['src/plan/intent.py']
    assert manifest['modified']==['src/plan/intent.py'] and manifest['added']==[]
    assert manifest['configuration_sha256']==builder.CONFIG_SHA and manifest['corpus_sha256']==builder.POOL_SHA
    assert actual['src/plan/examples.jsonl']==expected['src/plan/examples.jsonl']
    assert (target/'research/v45-goal/source-freeze.json').read_bytes()==(BASE/'research/v45-goal/source-freeze.json').read_bytes()
    assert (target/'research/v45-goal/candidate-config.json').read_bytes()==(BASE/'research/v45-goal/candidate-config.json').read_bytes()
    assert json.loads((target/'source-freeze.json').read_text())==actual
    assert json.loads((target/'candidate.json').read_text())==manifest
    assert hashes(BASE)==before
    old=(BASE/'src/plan/intent.py').read_text();new=(target/'src/plan/intent.py').read_text()
    assert hashlib.sha256(helper(new).encode()).hexdigest()==builder.APPROVED_HELPER_SHA
    assert old.replace(helper(old),helper(new),1)==new
    assert not list(target.rglob('*.pyc'))


def test_build_is_reproducible_and_matches_checked_manifest(tmp_path):
    builder=load();first=tmp_path/'first';second=tmp_path/'second'
    assert builder.build(first,BASE)==builder.build(second,BASE)
    assert (first/'candidate.json').read_bytes()==(second/'candidate.json').read_bytes()
    assert (first/'candidate.json').read_bytes()==(HERE/'CANDIDATE.json').read_bytes()


@pytest.mark.parametrize('damage',['freeze','configuration','payload','extra','missing','symlink'])
def test_parent_closure_drift_fails_before_output_is_created(parent,tmp_path,damage):
    builder=load();target=tmp_path/'out'
    if damage=='freeze':(parent/'research/v45-goal/source-freeze.json').write_text('{malformed')
    elif damage=='configuration':(parent/'research/v45-goal/candidate-config.json').write_text('{}')
    elif damage=='payload':(parent/'src/plan/intent.py').write_text('raise AssertionError("not imported")\n')
    elif damage=='extra':(parent/'src/fictional_extra.py').write_text('raise AssertionError("not imported")\n')
    elif damage=='missing':(parent/'src/plan/intent.py').unlink()
    else:
        file=parent/'src/plan/intent.py';data=file.read_bytes();file.unlink();outside=tmp_path/'outside.py';outside.write_bytes(data);file.symlink_to(outside)
    with pytest.raises(ValueError):builder.build(target,parent)
    assert not target.exists()


@pytest.mark.parametrize('damage',['missing','duplicated','wrong_function','duplicate_function'])
def test_patch_rejects_missing_multiple_or_out_of_scope_anchor(damage):
    builder=load();original=(BASE/'src/plan/intent.py').read_text();block=helper(original)
    if damage=='missing':text=original.replace(builder.OLD_MATCH,'    request = None')
    elif damage=='duplicated':text=original.replace(builder.OLD_MATCH,builder.OLD_MATCH+'\n'+builder.OLD_MATCH)
    elif damage=='wrong_function':text=original.replace('def _debt_snapshot_count_evidence(', 'def _fictional_other_request(')
    else:text=original+'\n\n'+block+'\n'
    with pytest.raises(ValueError):builder.patch_intent(text)


def test_existing_or_overlapping_output_cannot_modify_parent(parent,tmp_path):
    builder=load();before=hashes(parent);existing=tmp_path/'existing';existing.mkdir();marker=existing/'keep';marker.write_text('untouched')
    for target in (existing,parent/'nested',parent):
        with pytest.raises(ValueError):builder.build(target,parent)
    assert marker.read_text()=='untouched' and hashes(parent)==before
