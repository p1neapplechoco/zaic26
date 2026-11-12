"""Derive only declared public identity and IO wrappers from the executed runner."""
import ast
import hashlib
from pathlib import Path
import re
PARENT='aece3321fd5087197c1ce5a6a1f0e28b892e89a1f0180a09f1be1a25e8096b17'
def replace(text,old,new,count=1):
 if text.count(old)!=count:raise ValueError('reviewed parent span differs: '+old)
 return text.replace(old,new)
def derive(parent,entry_pin,binding=None,binding_pin=None):
 if hashlib.sha256(parent.read_bytes()).hexdigest()!=PARENT:raise ValueError('executed public parent source differs')
 text=parent.read_text();b=binding or dict(source_root='/marimo/PENDING_PUBLIC_SOURCE',work='/marimo/goal096-v56-public14-cold-v1',out='/marimo/PENDING_PUBLIC_RUN/run-v1')
 text=replace(text,'V56 resumable public inference only','Fresh source candidate public inference only')
 text=re.sub(r'^BINDING = .+$','BINDING = '+repr(binding_pin),text,count=1,flags=re.M)
 text=re.sub(r"^GATE = '[0-9a-f]{64}'$",'GATE = '+repr(entry_pin),text,count=1,flags=re.M)
 for old,new in [("with_name('gate.py')","with_name('entry.py')"),("'sealed_v56_public_gate'","'sealed_public_entry'")]:text=replace(text,old,new,2 if 'with_name' in old else 1)
 for old,new in [('/marimo/zaic26-v56-grounding',b['source_root']),('/marimo/goal096-v56-public14-cold-v1',b['work']),('/marimo/goal096-v56-public/run-v1',b['out'])]:text=replace(text,old,new)
 text=replace(text,"    research = root / 'research/v56-goal'\n",'')
 for name in ('freeze','config'):
  key='source-freeze.json' if name=='freeze' else 'candidate-config.json'
  text=replace(text,f"research / '{key}'",f"Path(binding['proofs']['{key}']['path'])")
 text=replace(text,'    from src.plan.run_identity import build_run_identity, file_digest, digest\n','    from src.plan.run_identity import build_run_identity, file_digest, digest\n    gate.install_readonly()\n')
 text=replace(text,'databases = validate_prepared(split, work, businesses)','databases = gate.validate_prepared(validate_prepared, split, work, businesses)')
 text=replace(text,'artifact_snapshot(root, split, work, businesses, freeze, fixed_paths','gate.artifact_snapshot(artifact_snapshot, root, split, work, businesses, freeze, fixed_paths',3)
 text=replace(text,'    if args.check_inputs:\n',"    if args.check_inputs:\n        gate.build_identity(build_run_identity, split, questions, cfg, MODEL, examples=EXAMPLES,\n                            base_url=args.base_url, model_info=None, workers=args.workers, business_ids=businesses)\n        gate.check_preflight()\n")
 text=replace(text,"'full_cpu_gate_sha256': gate.FULL_VERIFICATION, 'model_network_calls': 0}","'full_cpu_gate_sha256': gate.FULL_VERIFICATION, 'model_network_calls': 0,\n                          'identity_hash_probe_no_generation': True}")
 text=replace(text,'llm = LLMClient(args.base_url, MODEL)','llm = gate.fenced_llm(LLMClient, args.base_url, MODEL)')
 text=replace(text,'runtime_observation(llm, service)','gate.runtime_observation(runtime_observation, llm, service)',2)
 text=replace(text,'    pipe = make_pipeline(split, databases, work, llm)\n','    pipe = make_pipeline(split, databases, work, llm)\n    pipe = gate.scope_pipeline(pipe)\n')
 text=replace(text,'    identity = build_run_identity(','    identity = gate.build_identity(build_run_identity,')
 ast.parse(text);return text
