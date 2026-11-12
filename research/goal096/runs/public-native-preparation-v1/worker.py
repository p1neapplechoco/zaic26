"""Cold public-source preparation only; no question/reference decode or model calls."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,importlib.util,json,sys
ROOT=Path('/marimo/zaic26-v45')
BASE=Path('/marimo/goal096-v53-recovery')
SPLIT=Path('/marimo/zaic26-v6/data/public_test')
WORK=Path('/marimo/goal096-public-semantic-v45-v1')
sys.path.insert(0,str(ROOT));sys.dont_write_bytecode=True

def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def state(phase,**extra):
    p=BASE/'public-preparation-status.json';tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps({'phase':phase,'updated_utc':datetime.now(timezone.utc).isoformat(),**extra},indent=2));tmp.replace(p)
def main():
    assert not WORK.exists() and not (SPLIT/'answers.jsonl').exists()
    f=ROOT/'research/v45-goal/source-freeze.json';assert sha(f)=='1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d';source=json.loads(f.read_text());assert len(source)==216 and all(sha(ROOT/n)==h for n,h in source.items())
    expected=json.loads((BASE/'raw-input-freeze.json').read_text())['public_test'];assert len(expected)==97 and expected['questions.jsonl']=='b33ae585ed5d4acdacbd6a2873d442e3a5673a8238b6e932827f40c48c158832'
    assert {p.relative_to(SPLIT).as_posix() for p in SPLIT.rglob('*') if p.is_file()}==set(expected) and all(sha(SPLIT/n)==h for n,h in expected.items())
    businesses=sorted(p.name for p in (SPLIT/'data').iterdir() if p.is_dir());assert len(businesses)==14
    from importlib.metadata import version
    assert version('duckdb')=='1.5.4'
    from src.plan.submit import prepare,DATA_VERSION
    from src.plan.semantic import load_semantic
    assert DATA_VERSION=='8:36'
    state('cold_preparing_public_sources',businesses=14,source_files=96,question_file_hashed_not_decoded=True,model_calls=0)
    databases,failed=prepare(SPLIT,businesses,WORK,llm=None)
    prepared={p.relative_to(WORK).as_posix():sha(p) for folder in ['db','sem','metadata'] for p in (WORK/folder).rglob('*') if p.is_file()}
    assert len(databases)==14 and not failed and len(prepared)==56 and not any((WORK/'metadata').rglob('*.json'))
    spec=importlib.util.spec_from_file_location('public_source_readiness',ROOT/'research/v45-goal/runner_readiness.py');ready=importlib.util.module_from_spec(spec);spec.loader.exec_module(ready)
    readiness=ready.validate_prepared(SPLIT,WORK,businesses)
    assert all(sha(SPLIT/n)==h for n,h in expected.items()) and all(sha(ROOT/n)==h for n,h in source.items())
    receipt={'status':'native_public14_sources_prepared_no_inference','source_freeze_sha256':sha(f),'config_sha256':'29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8','raw_inputs_sha256':expected,'businesses':businesses,'databases':{b:str(p) for b,p in databases.items()},'failed':failed,'prepared_files':prepared,'readiness':readiness,'source_files':96,'question_payloads_decoded':0,'reference_files_opened':0,'model_calls':0,'cache_version':8,'semantic_version':36,'worker_sha256':sha(__file__)}
    (WORK/'PREPARATION.json').write_text(json.dumps(receipt,indent=2));state('complete',businesses=14,source_files=96,prepared_artifacts=56,model_calls=0,preparation_receipt_sha256=sha(WORK/'PREPARATION.json'))
if __name__=='__main__':
    try:main()
    except Exception as error:
        state('failed',error_type=type(error).__name__);raise
