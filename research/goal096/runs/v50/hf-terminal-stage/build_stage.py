#!/usr/bin/env python3
"""Build one offline immutable V50 terminal stage after all acceptance gates pass."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
import math
import os
from pathlib import Path,PurePosixPath
import shutil
import tarfile


HERE=Path(__file__).resolve().parent
RUN='4b0a71db252e7306117b97339bd5e76017d63f12642561251abafdebf4edfeb9'
FREEZE='064edd8f2f7d76ad92713e89a6c6d1bfe8d78da902f13223286dc566696567b0'
CONFIG='29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'


def require(value,reason):
    if not value:raise ValueError(reason)


def sha(path):
    path=Path(path);require(path.is_file() and not path.is_symlink(),'regular_file_required')
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def read(path):return json.loads(Path(path).read_text())
def write(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n')


def selection(counts):
    require(counts.get('n')==1000 and all(type(counts.get(k)) is int and counts[k]>=0 for k in ('correct','wrong','abstain'))
            and sum(counts[k] for k in ('correct','wrong','abstain'))==1000,'score_denominator')
    points=counts['correct']-counts['wrong'];pa=counts.get('PA')
    require(isinstance(pa,(int,float)) and not isinstance(pa,bool) and math.isfinite(pa)
            and abs(pa-points/1000)<1e-12,'score_PA')
    return dict(V50=counts,selected_candidate='V50' if points>931 else 'V45',prior_selected_V45_PA=.931,
                goal_achieved=points>=960,goal_target=.96,TRAIN_PA_measured=False)


def scan(path,needles):
    def stream_scan(stream):
        if not needles:return
        tail=b'';extent=max(map(len,needles))
        while block:=stream.read(1024**2):
            joined=tail+block;require(not any(n in joined for n in needles),'credential_material')
            tail=joined[-extent:]
    if str(path).endswith(('.tar.xz','.tar.gz')):
        seen=set();total=0
        with tarfile.open(path,'r:*') as archive:
            for member in archive:
                parts=PurePosixPath(member.name).parts
                require(member.isfile() and member.name not in seen and not member.name.startswith('/')
                    and '..' not in parts and not {'.env','.git','credentials'} & set(parts),'archive_member')
                seen.add(member.name);total+=member.size
                require(0<=member.size<=128*1024**2 and total<=256*1024**2,'archive_bounds')
                with archive.extractfile(member) as stream:stream_scan(stream)
    else:
        with path.open('rb') as stream:stream_scan(stream)


def support_files(root):
    s=root/'research/goal096';v=s/'runs/v50';source=root/'local/goal096-base-candidate/final-v50/research/v50-goal'
    files={'ops/hf_upload_essentials.py':s/'hf_upload_essentials.py',
        'provenance/prior-source-launch-upload.json':s/'HF_V50_SOURCE_LAUNCH_UPLOAD_RECEIPT.json',
        'provenance/public-preflight.json':v/'public-preflight.json',
        'provenance/public-launch.json':v/'public-start/public-launch.json',
        'provenance/revalidate-terminal.py':v/'revalidate-terminal.py'}
    for name in ['source-freeze.json','candidate-config.json','base-service-receipt.json','candidate-control.json','source-test-receipt.json','independent_public_score.py']:
        files['source/'+name]=source/name
    checker=s/'base_candidate'
    for name in ['strict_terminal.py','test_strict_terminal.py','STRICT_TERMINAL.md','STRICT_TERMINAL_VERIFICATION.json']:
        files['external-checker/'+name]=checker/name
    backup=v/'backup-v2'
    for p in sorted(backup.iterdir()):
        if p.is_file() and p.suffix in {'.py','.md','.json'}:files['observer-v2/'+p.name]=p
    for p in sorted((backup/'pinned-launch').iterdir()):
        if p.is_file() and p.suffix in {'.py','.json'}:files['observer-v2/pinned-launch/'+p.name]=p
    train=v/'train-prep-review'
    if train.exists():
        for p in sorted(train.iterdir()):
            if p.is_file() and p.suffix in {'.py','.md','.json'} and not p.name.startswith(('deploy','inspect','capture','launch')):
                files['source-only-TRAIN-preparation/'+p.name]=p
        for name in ['raw30-manifest.json','restore_train_sources.py','EXPOSURE.json','HELPER_PINS.json']:
            p=train/'artifacts'/name
            if p.is_file():files['source-only-TRAIN-preparation/artifacts/'+name]=p
    for name in ['build_stage.py','test_stage.py','PLAN.md','README.md','VERIFICATION.json']:
        if (HERE/name).is_file():files['staging/'+name]=HERE/name
    return files


def build(root,checkpoint,strict_path,stage,controls):
    root,checkpoint,strict_path,stage,controls=map(Path,(root,checkpoint,strict_path,stage,controls))
    require(not stage.exists() and not controls.exists() and not stage.is_symlink() and not controls.is_symlink(),'fresh_stage_required')
    require(not controls.resolve().is_relative_to(stage.resolve()) and not stage.resolve().is_relative_to(controls.resolve()),'controls_outside_payload')
    s=root/'research/goal096';v=s/'runs/v50';run=v/'full-public-v50';pins_path=v/'public-terminal-pins.json'
    fresh_path=v/'ROOT_TERMINAL_BACKUP_VERIFICATION.json';fresh=read(fresh_path);pins=read(pins_path)
    require(fresh.get('status')=='root_fresh_terminal_backup_verified' and fresh.get('n')==1000
        and fresh.get('run_id')==pins.get('run_id')==RUN and fresh.get('source_freeze_sha256')==pins.get('source_freeze_sha256')==FREEZE
        and fresh.get('process_exited') is True and fresh.get('terminal_complete') is True,'fresh_terminal_backup_required')
    pinsha=sha(pins_path)
    require(fresh['terminal_file_pins']==pins['files'] and fresh['reviewed_terminal_pins_sha256']==pinsha
        and fresh['preflight_sha256']==pins['preflight_sha256'],'fresh_backup_pin_identity')
    archive=checkpoint/'checkpoint.tar.xz';receipt=read(checkpoint/'receipt.json');observer=read(checkpoint/'verification.json')
    require(checkpoint.name==fresh['snapshot_id']==receipt['snapshot_id']
        and receipt['study_id']==observer['study_id']==RUN and receipt['completed_cases']==receipt['total_cases']==1000
        and observer.get('status')=='terminal_backup_verified' and observer.get('completed_cases')==1000
        and sha(archive)==receipt['sha256']==fresh['terminal_archive_sha256']
        and archive.stat().st_size==receipt['bytes']==fresh['terminal_archive_bytes'],'terminal_archive_identity')
    require(fresh['verifier_sha256']==sha(v/'backup-v2/watch_v50.py')
        and fresh['identity_sha256']==sha(v/'backup-v2/pinned-launch/identity.json')
        and fresh['root_script_sha256']==sha(v/'revalidate-terminal.py'),'fresh_verifier_code_identity')
    strict=read(strict_path)
    require(strict.get('status')=='strict_terminal_journal_verified' and strict.get('n')==1000
        and strict.get('run_id')==RUN and strict.get('source_freeze_sha256')==FREEZE and strict.get('config_sha256')==CONFIG
        and strict.get('canonical_matches_unique_terminal_journal') is True and strict.get('official_order_verified') is True
        and strict['terminal_file_pins']==pins['files'] and strict['reviewed_terminal_pins_sha256']==pinsha
        and strict['checker_sha256']==sha(s/'base_candidate/strict_terminal.py'),'strict_acceptance_required')
    # First score-content read: both terminal/journal proofs above have passed.
    original_score=run/'independent-score.json';score=read(original_score);verification=score['verification']
    require(verification.get('passed') is True and verification.get('run_id')==RUN
        and verification.get('source_freeze_sha256')==FREEZE and verification.get('config_sha256')==CONFIG
        and verification['terminal_file_pins']==pins['files'] and verification['reviewed_pins_sha256']==pinsha
        and verification['manifest_sha256']==pins['files']['records.run.json']
        and verification['preflight_sha256']==pins['preflight_sha256'],'frozen_independent_grader_required')
    results=selection(score['all']);source=root/'local/goal096-base-candidate/final-v50/research/v50-goal'
    require(sha(source/'source-freeze.json')==FREEZE and sha(source/'candidate-config.json')==CONFIG,'source_config_identity')
    compact={k:value for k,value in score.items() if k!='details'}
    compact.update(omitted_fields=['details'],original_report_sha256=sha(original_score),
        compact_summary_scope='All1000 aggregate/by-business/by-type metrics and unchanged verification metadata; per-question details omitted.')
    files={'terminal/checkpoint.tar.xz':archive,'terminal/receipt.json':checkpoint/'receipt.json',
        'terminal/watcher-verification.json':checkpoint/'verification.json','acceptance/ROOT_TERMINAL_BACKUP_VERIFICATION.json':fresh_path,
        'acceptance/STRICT_TERMINAL_VERIFICATION.json':strict_path,'acceptance/public-terminal-pins.json':pins_path,
        'provenance/V50_VERIFICATION.json':s/'V50_VERIFICATION.json',**support_files(root)}
    for name in ['submission.jsonl','metrics.json','evaluation.json']:
        require(sha(run/name)==pins['files'][name],'terminal_access_copy_pin')
        files['terminal/'+name]=run/name
    # Inputs are selected explicitly; no notebook execution captures are included.
    needles=[value.encode() for key in ['HF_TOKEN','ZAIC26_SCAN_GH_TOKEN','MARIMO_TOKEN'] if len(value:=os.environ.get(key,''))>=8]
    expected={name:{'bytes':p.stat().st_size,'sha256':sha(p)} for name,p in files.items()}
    for p in files.values():scan(p,needles)
    for value in [compact,results]:
        blob=json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False).encode()
        require(not any(needle in blob for needle in needles),'credential_material')
    stage.mkdir(parents=True,exist_ok=False)
    for name,p in files.items():
        target=stage/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,target)
        require(sha(target)==expected[name]['sha256']==sha(p) and target.stat().st_size==expected[name]['bytes'],'staged_copy_changed')
    write(stage/'terminal/independent-score-compact.json',compact)
    write(stage/'SCORE_SUMMARY.json',results)
    (stage/'README.md').write_text('''# Verified V50 base terminal essentials

All1000 cases passed fresh backup, strict journal and frozen independent-grader
acceptance. SCORE_SUMMARY.json records selection (>0.931) and goal (>=0.96)
separately. TRAIN PA remains unmeasured; source-only TRAIN preparation is not a
training or evaluation result. The rejected adapter is not used.

One immutable archive retains complete terminal traces. Direct access copies
omit duplicate extracted records/journals; compact independent scores omit
per-question details and pin the untouched original report. Evaluation artifacts
must never become training examples. Raw workbooks, databases, model/optimizer
weights, original owner-reference files and notebook execution captures are not
selected. Prior source-launch HF receipt supplies exact source/test lineage.
Upload config and subsequent upload status/receipt stay outside this payload.
''')
    inventory={p.relative_to(stage).as_posix():{'bytes':p.stat().st_size,'sha256':sha(p)} for p in sorted(stage.rglob('*')) if p.is_file()}
    now=datetime.now(timezone.utc).isoformat()
    write(stage/'ARTIFACT_MANIFEST.json',dict(kind='verified_V50_base_terminal_essentials',created_utc=now,run_id=RUN,
        source_freeze_sha256=FREEZE,candidate_fresh_accuracy_measured=True,verified_results=results,files=inventory))
    for name in ['terminal/independent-score-compact.json','SCORE_SUMMARY.json','README.md','ARTIFACT_MANIFEST.json']:
        scan(stage/name,needles)
    manifest_sha=sha(stage/'ARTIFACT_MANIFEST.json');controls.mkdir(parents=True,exist_ok=False)
    config=dict(stage=str(stage.resolve()),repo_id='pineapplechoco/zaic26-molab-outputs',
        prefix='experiments/goal096/'+now[:10]+'/verified-v50-base-terminal-'+manifest_sha[:12],manifest_sha256=manifest_sha,
        commit_message='Preserve independently verified V50 base terminal essentials',candidate_fresh_accuracy_measured=True,
        evaluation_checkpoint_status='V50_terminal_all_three_acceptance_gates_passed',verified_results=results)
    write(controls/'hf-upload-config.json',config)
    return dict(status='offline_terminal_stage_built_no_upload',stage=str(stage),config=str(controls/'hf-upload-config.json'),
        files=len(inventory)+1,manifest_sha256=manifest_sha,bytes=sum(p['bytes'] for p in inventory.values()))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True)
    for name in ['checkpoint','strict-proof','stage','controls']:parser.add_argument('--'+name,type=Path,required=True)
    a=parser.parse_args();print(json.dumps(build(a.root,a.checkpoint,a.strict_proof,a.stage,a.controls),indent=2))
