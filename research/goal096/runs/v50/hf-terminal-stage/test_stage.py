"""Fictional acceptance metadata; never touch a live result or uploader."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile

import pytest


HERE=Path(__file__).parent
RUN='4b0a71db252e7306117b97339bd5e76017d63f12642561251abafdebf4edfeb9'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v)+'\n')


@pytest.fixture
def case(tmp_path,monkeypatch):
    root=tmp_path/'repo';v=root/'research/goal096/runs/v50';run=v/'full-public-v50'
    cp=v/'checkpoints-v2/checkpoints'/('c'*32);cp.mkdir(parents=True);run.mkdir()
    with tarfile.open(cp/'checkpoint.tar.xz','w:xz') as tf:
        blob=b'{}\n';item=tarfile.TarInfo('records.run.json');item.size=len(blob);tf.addfile(item,io.BytesIO(blob))
    for p in [v/'backup-v2/watch_v50.py',v/'backup-v2/pinned-launch/identity.json',v/'revalidate-terminal.py',root/'research/goal096/base_candidate/strict_terminal.py']:
        p.parent.mkdir(parents=True,exist_ok=True);p.write_text('# fictional tool\n')
    source=root/'local/goal096-base-candidate/final-v50/research/v50-goal';write(source/'source-freeze.json',{});write(source/'candidate-config.json',{})
    freeze,config=sha(source/'source-freeze.json'),sha(source/'candidate-config.json')
    names=['records.run.json','records.jsonl','attempt-records.jsonl','metrics.json','evaluation.json','evaluation-oracle-freeze.json','submission.jsonl','frozen-artifacts.before.json','frozen-artifacts.after.json']
    for n in names:write(run/n,{'fictional':n})
    pins=dict(run_id=RUN,source_freeze_sha256=freeze,preflight_sha256='f'*64,files={n:sha(run/n) for n in names})
    write(v/'public-terminal-pins.json',pins);pinsha=sha(v/'public-terminal-pins.json')
    fresh=dict(status='root_fresh_terminal_backup_verified',n=1000,run_id=RUN,source_freeze_sha256=freeze,
        preflight_sha256='f'*64,snapshot_id=cp.name,terminal_archive_sha256=sha(cp/'checkpoint.tar.xz'),
        terminal_archive_bytes=(cp/'checkpoint.tar.xz').stat().st_size,process_exited=True,terminal_complete=True,
        terminal_file_pins=pins['files'],reviewed_terminal_pins_sha256=pinsha,
        verifier_sha256=sha(v/'backup-v2/watch_v50.py'),identity_sha256=sha(v/'backup-v2/pinned-launch/identity.json'),
        root_script_sha256=sha(v/'revalidate-terminal.py'))
    write(v/'ROOT_TERMINAL_BACKUP_VERIFICATION.json',fresh)
    write(cp/'receipt.json',dict(study_id=RUN,completed_cases=1000,total_cases=1000,snapshot_id=cp.name,
        sha256=fresh['terminal_archive_sha256'],bytes=fresh['terminal_archive_bytes']))
    write(cp/'verification.json',dict(status='terminal_backup_verified',completed_cases=1000,study_id=RUN))
    strict=dict(status='strict_terminal_journal_verified',n=1000,run_id=RUN,source_freeze_sha256=freeze,config_sha256=config,
        canonical_matches_unique_terminal_journal=True,official_order_verified=True,
        reviewed_terminal_pins_sha256=pinsha,terminal_file_pins=pins['files'],checker_sha256=sha(root/'research/goal096/base_candidate/strict_terminal.py'))
    strictpath=v/'STRICT_TERMINAL_VERIFICATION.json';write(strictpath,strict)
    score=dict(all=dict(n=1000,correct=948,wrong=17,abstain=35,PA=.931),by_business={'fictional':{'n':1000}},by_type={},
        verification=dict(passed=True,run_id=RUN,source_freeze_sha256=freeze,config_sha256=config,manifest_sha256=pins['files']['records.run.json'],
            preflight_sha256='f'*64,reviewed_pins_sha256=pinsha,terminal_file_pins=pins['files']),details=[{'reference':'DO_NOT_DUPLICATE'}])
    write(run/'independent-score.json',score);write(root/'research/goal096/V50_VERIFICATION.json',{'provenance':True})
    spec=importlib.util.spec_from_file_location('terminal_stage_test',HERE/'build_stage.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    monkeypatch.setattr(m,'FREEZE',freeze);monkeypatch.setattr(m,'CONFIG',config);monkeypatch.setattr(m,'support_files',lambda r:{})
    return m,root,v,run,cp,strictpath,tmp_path/'stage',tmp_path/'controls'


def test_compact_stage_has_exact_manifest_and_offline_upload_config(case):
    m,root,v,run,cp,strict,stage,control=case
    result=m.build(root,cp,strict,stage,control)
    manifest=json.loads((stage/'ARTIFACT_MANIFEST.json').read_text())
    assert set(manifest['files'])=={p.relative_to(stage).as_posix() for p in stage.rglob('*') if p.is_file()}-{'ARTIFACT_MANIFEST.json'}
    for name,pin in manifest['files'].items():assert sha(stage/name)==pin['sha256']
    compact=json.loads((stage/'terminal/independent-score-compact.json').read_text())
    assert compact['omitted_fields']==['details'] and 'details' not in compact and 'DO_NOT_DUPLICATE' not in json.dumps(compact)
    assert compact['original_report_sha256']==sha(run/'independent-score.json')
    config=json.loads(Path(result['config']).read_text())
    assert config['candidate_fresh_accuracy_measured'] is True
    assert config['verified_results']['selected_candidate']=='V45' and config['verified_results']['goal_achieved'] is False
    assert config['manifest_sha256']==sha(stage/'ARTIFACT_MANIFEST.json') and not control.is_relative_to(stage)
    assert not list(stage.rglob('records.jsonl')) and not list(stage.rglob('attempt-records.jsonl'))


@pytest.mark.parametrize('signed,selected,goal',[(931,False,False),(932,True,False),(960,True,True)])
def test_selection_thresholds_are_strict_and_goal_is_separate(case,signed,selected,goal):
    m,*_=case
    # An even difference permits zero abstentions for these fictional totals.
    abstain=(1000-signed)%2;wrong=(1000-abstain-signed)//2;correct=1000-abstain-wrong
    result=m.selection(dict(n=1000,correct=correct,wrong=wrong,abstain=abstain,PA=signed/1000))
    assert (result['selected_candidate']=='V50') is selected and result['goal_achieved'] is goal


@pytest.mark.parametrize('fault',['not_terminal','strict_mismatch','archive_changed','credential','existing_stage',
    'existing_controls','grader_failure','strict_code_drift','watcher_code_drift',
    'generated_metadata_credential','generated_counts_credential'])
def test_failed_gates_never_build_or_read_score_early(case,monkeypatch,fault):
    m,root,v,run,cp,strict,stage,control=case
    if fault=='not_terminal':
        p=v/'ROOT_TERMINAL_BACKUP_VERIFICATION.json';x=json.loads(p.read_text());x['n']=999;write(p,x)
        (run/'independent-score.json').write_text('not valid JSON; must not be parsed')
    elif fault=='strict_mismatch':
        x=json.loads(strict.read_text());x['terminal_file_pins']={};write(strict,x)
        (run/'independent-score.json').write_text('not valid JSON; must not be parsed')
    elif fault=='archive_changed':
        with (cp/'checkpoint.tar.xz').open('ab') as f:f.write(b'changed')
    elif fault=='credential':
        monkeypatch.setenv('MARIMO_TOKEN','fictional_token_not_to_upload');write(root/'research/goal096/V50_VERIFICATION.json',{'oops':'fictional_token_not_to_upload'})
    elif fault=='existing_controls':control.mkdir()
    elif fault=='grader_failure':
        p=run/'independent-score.json';x=json.loads(p.read_text());x['verification']['passed']=False;write(p,x)
    elif fault in {'strict_code_drift','watcher_code_drift'}:
        p=root/'research/goal096/base_candidate/strict_terminal.py' if fault=='strict_code_drift' else v/'backup-v2/watch_v50.py'
        p.write_text('# changed tool\n');(run/'independent-score.json').write_text('must not parse before code pin check')
    elif fault.startswith('generated_'):
        token='fictional_token_generated_in_score';monkeypatch.setenv('MARIMO_TOKEN',token)
        p=run/'independent-score.json';x=json.loads(p.read_text())
        if fault=='generated_metadata_credential':x['metadata']={'capture':token}
        else:x['all']['unexpected_capture']=token
        write(p,x)
    else:stage.mkdir()
    with pytest.raises(ValueError):m.build(root,cp,strict,stage,control)
    assert control.exists() is (fault=='existing_controls')
    if fault!='existing_stage':assert not stage.exists()


def test_archive_member_credential_is_scanned(case,tmp_path):
    m,*_=case;path=tmp_path/'fictional.tar.xz';token=b'fictional_molab_token_in_member'
    with tarfile.open(path,'w:xz') as archive:
        member=tarfile.TarInfo('fictional.json');member.size=len(token);archive.addfile(member,io.BytesIO(token))
    with pytest.raises(ValueError,match='credential_material'):m.scan(path,[token])
