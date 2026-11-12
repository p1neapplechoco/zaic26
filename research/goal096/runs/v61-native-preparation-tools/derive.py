"""Small derivation from the executed no-LLM cold worker; never runs preparation."""
import ast
import hashlib
from pathlib import Path
PARENT='bfe85f20b5e20255b1eb466d1b398b5a97fe76eff4b54db233d9b48ee2300525'
READINESS_PARENT='readiness-parent.py'
READY_PIN='d035f09b76131d042408547ed9662706f331d96404cbd4e316f5df5f484fcfcd'
EXPECTED59='348a56667a97d727a4df4a409350aa5e21ac2c1f8d3b338e8c5df10ebf2bce7d'
DEPS='4e722d6c47f88a720ad067c2b88b79cc04d749cdfbad5438cd47225d778f4893'
CONTROLLER_PARENT='a7181c8da983b74ea27824b6249807ad7ce252058ff9076f8f411051da4e8b50'
def change(text,old,new,count=1):
 if text.count(old)!=count:raise ValueError('executed parent span differs: '+old)
 return text.replace(old,new)
def readiness(parent):
 text=parent.read_text()
 if hashlib.sha256(text.encode()).hexdigest()!=READY_PIN:raise ValueError('readiness parent differs')
 text=change(text,'(8, 36)','(8, 38)');text=change(text,'CACHE8/SEM36','CACHE8/SEM38');text=change(text,'get(\'version\') != 36',"get('version') != 38")
 ast.parse(text);return text
def controller(parent):
 text=parent.read_text()
 if hashlib.sha256(text.encode()).hexdigest()!=CONTROLLER_PARENT:raise ValueError('executed controller parent differs')
 text=change(text,"'/marimo/goal096-v56-'","'/marimo/goal096-v61-'")
 text=change(text,"env=os.environ.copy();env.update(","env=os.environ.copy()\n for key in ('HF_TOKEN','GH_TOKEN','GITHUB_TOKEN','MARIMO_TOKEN','HUGGING_FACE_HUB_TOKEN'):env.pop(key,None)\n env.update(")
 ast.parse(text);return text
def worker(parent,binding_pin=None):
 text=parent.read_text()
 if hashlib.sha256(text.encode()).hexdigest()!=PARENT:raise ValueError('executed cold parent differs')
 text=change(text,'Cold V56 source preparation','Cold V61 source preparation');text=text.replace('/marimo/goal096-v56-','/marimo/goal096-v61-')
 text=change(text,'/marimo/goal096-v53-recovery/raw-input-freeze.json','/marimo/goal096-v61-preparation-control-v1/proofs/PUBLIC_RAW.json')
 text=change(text,'/marimo/goal096-v54-dev24-bank/proofs/raw30-manifest.json','/marimo/goal096-v61-preparation-control-v1/proofs/TRAIN_RAW.json')
 text=change(text,"ROOT = Path('/marimo/zaic26-v56-grounding')","ROOT = Path('/marimo/PENDING_V61_SOURCE')")
 for name in ('FREEZE','ARCHIVE','FULL'):
  line=next(s for s in text.splitlines() if s.startswith(name+' = '));text=change(text,line,name+' = None')
 text=change(text,'HASHING = None',f"BINDING = {binding_pin!r}\nEXPECTED59 = {EXPECTED59!r}\nDEPENDENCIES = {DEPS!r}\nHASHING = None")
 adapter=Path(__file__).with_name('proof_adapter.py').read_text();text=change(text,'def main(dataset):',adapter+'\n\ndef main(dataset):')
 text=change(text,"    sys.addaudithook(no_question_bodies)","    require(BINDING is not None, 'native full gate before cold preparation; binding pending')\n    sys.addaudithook(no_question_bodies)")
 start=text.index("    freeze_path = ROOT/'research/v56-goal/source-freeze.json'");end=text.index("    raw_path = Path(spec['raw'])",start)
 text=text[:start]+"    source,freeze_path,full_path,archive_path,deps_path,deps,proof_pins = bind_proofs()\n"+text[end:]
 text=change(text,"DATA_VERSION == '8:36'","DATA_VERSION == '8:38'");text=change(text,'selected CACHE8 SEM36 source','selected CACHE8 SEM38 source')
 text=change(text,"ready_path = ROOT/'research/v45-goal/runner_readiness.py'","ready_path = BASE/'readiness.py'\n    require(sha(ready_path) == "+repr(hashlib.sha256(readiness(Path(__file__).with_name(READINESS_PARENT)).encode()).hexdigest())+", 'SEM38 readonly readiness helper')")
 text=change(text,"and sha(raw_path) == spec['raw_sha256'] and sha(deps_path) == '2ad2e7734396794236974c0e9e9efcb63177630b1aa21d63f87f15d46fcbec42'","and sha(raw_path) == spec['raw_sha256'] and sha(deps_path) == DEPENDENCIES and all(sha(p)==pin for p,pin in proof_pins.items())")
 text=change(text,"    receipt = dict(status=", "    report_path = work/'SOURCE_REPORT.json'; dump(report_path, source_report(work,businesses))\n    require(prepared_snapshot(work) == prepared, 'source report must not mutate prepared artifacts')\n    receipt = dict(status=")
 text=change(text,"semantic_version=36, duckdb_version=", "semantic_version=38, source_report_sha256=sha(report_path), duckdb_version=")
 ast.parse(text);return text
