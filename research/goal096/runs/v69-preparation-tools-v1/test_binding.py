"""Only fictional full receipts; no preparation, generation or QA decoding."""
from pathlib import Path
import hashlib,importlib.util,json,tarfile
import pytest
HERE=Path(__file__).resolve().parent
RUNS=HERE.parent
COMMIT='4d3065b0baa075bb918c85ebcad03f44f7c7697e'
SOURCE='8d416fc18403be6c6d089053fb6178f894e24f7f7f7a6e12bd97b3625d61b7b0'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,v):p.write_text(json.dumps(v,indent=2)+'\n')
@pytest.fixture
def bound(tmp_path):
 spec=importlib.util.spec_from_file_location('cold_worker_test',HERE/'worker.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
 m.BASE=tmp_path;proofs=tmp_path/'proofs';proofs.mkdir()
 source=RUNS/'v69-thinking-budget/SOURCE60.json';(proofs/'SOURCE_EXPECTED60.json').write_bytes(source.read_bytes())
 old=RUNS/'v66-native-full-packet-v1/actual-cold-v1/proofs/PREPARATION_DEPENDENCIES.json';(proofs/'PREPARATION_DEPENDENCIES.json').write_bytes(old.read_bytes())
 archive=RUNS/'v69-native-full-packet-v1/capsule.tar.gz'
 with tarfile.open(archive) as t:config=t.extractfile('candidate/research/v45-goal/candidate-config.json').read()
 (tmp_path/'config.json').write_bytes(config)
 full=dict(status='PASS_NATIVE_FULL_CPU_GATE',candidate_name='V69-thinking-budget',candidate_commit=COMMIT,source_freeze_sha256=SOURCE,returncode=0,native_duckdb_version='1.5.4',selected_cases=4521,passed=4508,skipped=13,deselected=1,failures=0,errors=0,source_before_after_unchanged=True,_fictional_test_receipt=True)
 write(tmp_path/'FULL.json',full)
 binding=dict(status='ACTUAL_V69_COLD_BINDING_AFTER_NATIVE_FULL_GATE',source_commit=COMMIT,cache_version=8,semantic_version=38,model_calls=0,source_root=str(RUNS.parents[2]/'outputs/worktrees/v69-thinking-budget'),source_freeze_sha256=SOURCE,source_freeze_path=str(source),archive_path=str(archive),archive_sha256=sha(archive),full_gate_path=str(tmp_path/'FULL.json'),full_gate_sha256=sha(tmp_path/'FULL.json'),config_path=str(tmp_path/'config.json'))
 def seal():
  binding['full_gate_sha256']=sha(tmp_path/'FULL.json');write(tmp_path/'BINDING.json',binding);m.BINDING=sha(tmp_path/'BINDING.json')
 seal();return m,binding,full,seal,tmp_path

def test_accepts_only_exact_bound_new_source_without_preparing(bound):
 m,b,f,seal,p=bound;v=m.bind_proofs();assert len(v[0])==60 and len(v[5])==27 and m.FREEZE==SOURCE
 assert not (p/'train-status.json').exists()

@pytest.mark.parametrize('field,value',[('selected_cases',4520),('passed',4507),('candidate_commit','c86e7f798f9efa9908b4ff3621127f2a521d67de'),('source_freeze_sha256','f64c6d83696be1566576b03e14b42a88282ad65ad7abad7fec0abcd320cddbc5')])
def test_refuses_wrong_gate_even_when_its_binding_hash_matches(bound,field,value):
 m,b,f,seal,p=bound;f[field]=value;write(p/'FULL.json',f);seal()
 with pytest.raises(RuntimeError):m.bind_proofs()

def test_refuses_substitute_archive_even_when_its_binding_hash_matches(bound):
 m,b,f,seal,p=bound;(p/'other.tar.gz').write_bytes(b'fictional substitute');b['archive_path']=str(p/'other.tar.gz');b['archive_sha256']=sha(p/'other.tar.gz');seal()
 with pytest.raises(RuntimeError):m.bind_proofs()


def test_controller_rejects_changed_binding_before_launch(tmp_path):
 spec=importlib.util.spec_from_file_location('prep_controller_test',HERE/'controller.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
 m.BASE=tmp_path;m.BINDING_SHA='0'*64;(tmp_path/'BINDING.json').write_text('{}')
 with pytest.raises(AssertionError,match='bound preparation controller SHA differs'):m.run('train')
 assert not (tmp_path/'train.stdout').exists()
