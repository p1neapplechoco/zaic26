"""Keep the failed source gate and successful new-pod recovery reproducible."""
from pathlib import Path
from datetime import datetime,timezone
import gzip,hashlib,json,shutil,tarfile
ROOT=Path(__file__).resolve().parents[5]
BASE=ROOT/'research/goal096'
STAGE=BASE/'staging/hf-v53-r1-source-failure-v1'
CONTROL=Path(__file__).parent

def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def main():
    assert not STAGE.exists()
    failed=json.loads((BASE/'V53_R1_SOURCE_FAILURE.json').read_text())
    assert failed['failed']==1 and failed['quality_measured'] is False and failed['model_generation_calls']==0
    sources={
      'source/candidate-v53-r1.tar.xz':BASE/'candidate-v53-structural.tar.xz',
      'V53_R1_SOURCE_FAILURE.json':BASE/'V53_R1_SOURCE_FAILURE.json',
      'lineage/HF_V45_TRAIN_VERIFIED_UPLOAD_RECEIPT.json':BASE/'HF_V45_TRAIN_VERIFIED_UPLOAD_RECEIPT.json',
    }
    # Use existing available receipt names, without discovering extra artifacts.
    if not sources['lineage/HF_V45_TRAIN_VERIFIED_UPLOAD_RECEIPT.json'].exists():
        del sources['lineage/HF_V45_TRAIN_VERIFIED_UPLOAD_RECEIPT.json']
        sources['lineage/V45_TRAIN_VERIFICATION.json']=BASE/'V45_TRAIN_VERIFICATION.json'
    for name in ['full-launch.json','full-result.json','focused-result.json','environment.json','SOURCE_PARITY.json','pre-full-parity.json','post-focused-parity.json','TEST_SUPPORT.json','REVIEW.md','build_candidate.py','add_test_support.py','verify_capsule.py']:
        sources['source-gate/'+name]=BASE/'runs/v53-structural'/name
    for name in ['base-service-v53.json','base-service-v53-ready.json','preparation.json','prepared-train30-v45.json','RESTORE_RECEIPT.json','TOOLS_PINS.json','TRAIN30_SOURCE_RECOVERY.json','TRAIN30_SOURCE_RECOVERY.md','restore-train30-worker.py','resume-train30-worker.py','start-explicit-bf16-worker.py','launch-train30-recovery.out','launch-train30-retry1.out','launch-explicit-bf16.out']:
        sources['new-pod-recovery/'+name]=BASE/'runs/v53-recovery'/name
    sources['source-gate/BUILD.json']=BASE/'candidate-v53-structural.BUILD.json'
    assert all(p.is_file() and not p.is_symlink() for p in sources.values())
    source=sources['source/candidate-v53-r1.tar.xz'];assert sha(source)==failed['archive_sha256']
    with tarfile.open(source,'r:xz') as t:
        names=t.getnames();assert len(names)==len(set(names))==223
        assert all(m.isfile() and not Path(m.name).is_absolute() and '..' not in Path(m.name).parts for m in t.getmembers())
        f=t.extractfile('research/v53-goal/source-freeze.json').read();assert hashlib.sha256(f).hexdigest()==failed['source_freeze_sha256']
        pins=json.loads(f);assert len(pins)==222 and all(hashlib.sha256(t.extractfile(n).read()).hexdigest()==v for n,v in pins.items())
    STAGE.mkdir(parents=True)
    for name,p in sources.items():
        target=STAGE/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,target)
    for name in ['full.log','full.xml','focused.log','focused.xml']:
        p=BASE/'runs/v53-structural'/name;target=STAGE/'source-gate'/(name+'.gz')
        target.write_bytes(gzip.compress(p.read_bytes(),mtime=0))
    files={p.relative_to(STAGE).as_posix():{'bytes':p.stat().st_size,'sha256':sha(p)} for p in sorted(STAGE.rglob('*')) if p.is_file()}
    manifest={'status':'failed_source_gate_successful_native_recovery_no_inference','created_utc':datetime.now(timezone.utc).isoformat(),'source_freeze_sha256':failed['source_freeze_sha256'],'quality_measured':False,'selected_best_public':{'candidate':'V45','PA':0.931},'files':files}
    path=STAGE/'ARTIFACT_MANIFEST.json';path.write_text(json.dumps(manifest,indent=2)+'\n')
    prefix='experiments/goal096/2026-11-12/v53-r1-source-failure-'+sha(path)[:12]
    cfg={'stage':str(STAGE),'repo_id':'pineapplechoco/zaic26-molab-outputs','prefix':prefix,'manifest_sha256':sha(path),'commit_message':'Record V53 first source gate failure and verified native recovery','candidate_fresh_accuracy_measured':False,'evaluation_checkpoint_status':'source_gate_failed_no_inference','verified_results':{'V53_source_gate':{'passed':3837,'failed':1,'skipped':13,'deselected':1},'native_TRAIN_contexts':30,'raw_TRAIN_source_files':160,'model_calls':0,'new_QA_rows':0,'optimizer_updates':0,'selected_best_public_PA':0.931}}
    (CONTROL/'upload-config.json').write_text(json.dumps(cfg,indent=2)+'\n')
    print(json.dumps({'stage':str(STAGE),'files':len(files)+1,'manifest_sha256':sha(path),'prefix':prefix}))
if __name__=='__main__':main()
