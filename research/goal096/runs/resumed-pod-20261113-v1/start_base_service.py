from pathlib import Path
import os,json,subprocess,hashlib,time,importlib.metadata
HERE=Path(__file__).resolve().parent
GATE=Path('/marimo/goal096-v61-native-full-gate-v1/out/FULL_GATE.json')
gate=json.loads(GATE.read_bytes());assert gate['status']=='PASS_NATIVE_FULL_CPU_GATE' and gate['returncode']==0 and gate['source_freeze_sha256']=='348a56667a97d727a4df4a409350aa5e21ac2c1f8d3b338e8c5df10ebf2bce7d'
assert gate['selected_cases']==4190 and gate['passed']==4177 and gate['skipped']==13 and gate['failures']==gate['errors']==0
assert not (HERE/'SHARED_SERVICE.json').exists()
model=Path('/marimo/goal096-models/gemma-43c9d014b231');raw=(HERE/'MODEL_EXPECTATIONS.json').read_bytes();assert hashlib.sha256(raw).hexdigest()=='06dbe2e11b785c8e5060685c57b3b1b19ad0d2f416cba5793316e3444f009f9c'
spec=json.loads(raw);assert spec['model_revision']=='43c9d014b231474fa7212dbb48a762566c2b255d' and len(spec['model_files_sha256'])==7;pins={}
for name,pin in spec['model_files_sha256'].items():
 p=model/name
 with p.open('rb') as stream:assert hashlib.file_digest(stream,'sha256').hexdigest()==pin
 pins[name]=dict(sha256=pin,bytes=p.stat().st_size)
proof=dict(status='PINNED_BASE_VERIFIED_BEFORE_BASE_ONLY_SERVICE',model_files=pins,model_root=str(model),revision=spec['model_revision'],selected_adapter=False)
b=(json.dumps(proof,indent=2)+'\n').encode();
with (HERE/'MODEL_BEFORE_SERVICE.json').open('xb') as stream:stream.write(b)
argv=['/marimo/zaic26-evaluation-venv/bin/python','-m','vllm.entrypoints.cli.main','serve',str(model),'--served-model-name','gemma-43c9d014b231-43c9d014b231','--revision',spec['model_revision'],'--tokenizer-revision',spec['model_revision'],'--port','8000','--max-model-len','32768','--gpu-memory-utilization','0.85','--max-num-seqs','48','--enable-prefix-caching','--reasoning-parser','gemma4','--dtype','bfloat16']
controls=dict(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',PYTHONDONTWRITEBYTECODE='1',VLLM_USE_FLASHINFER_SAMPLER='0')
env={k:v for k,v in os.environ.items() if k not in ('HF_TOKEN','GH_TOKEN','HUGGING_FACE_HUB_TOKEN','HUGGINGFACE_HUB_TOKEN')};env.update(controls)
with (HERE/'base-service.log').open('xb') as log:
 p=subprocess.Popen(argv,cwd=HERE,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
f=Path('/proc',str(p.pid),'stat').read_text().rsplit(')',1)[1].split()
receipt=dict(pid=p.pid,pgid=os.getpgid(p.pid),start_ticks=int(f[19]),argv=argv,environment_controls=controls,started_at=time.time(),base_model_revision=spec['model_revision'],model_proof_sha256=hashlib.sha256(b).hexdigest())
(HERE/'SHARED_SERVICE.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(json.dumps(receipt),flush=True)
