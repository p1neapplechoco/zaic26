"""Derive two fresh VAL394 arm copies from exact reviewed bytes; never launches anything."""
import argparse
import ast
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
PARENT=HERE.parent/'clean-dev-val394-tools'
PINS={'infer.py':'9a0ac5d0fb09b41786236bad40fe02af2cde66d8acaf2ddccecef613da30df9b','runtime.py':'b832143ed458a8f2a735ac5fba2ce86377db38bd5c7e81dd9e57966c54ce8d82','controller.py':'436d4ef29544fc3e862282e6c41307333d22d6bd8ff286b854df72f9fb5829ff','serialization.py':'c2e416d59966f19330ab6faf78844b62189241a4818da66bedaee7359cf2c62c'}
OLD='/marimo/goal096-clean-dev-val394-base-v1'
REVISION='43c9d014b231474fa7212dbb48a762566c2b255d'
MODEL='/marimo/goal096-models/gemma-43c9d014b231'

def require(value,message):
 if not value:raise ValueError(message)
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def read_pin(path,pin):
 require(isinstance(pin,str) and len(pin)==64 and sha(path)==pin,'actual pinned receipt required');return json.loads(Path(path).read_bytes())
def replace_exact(text,old,new,count=1):
 require(text.count(old)==count,'reviewed parent span count');return text.replace(old,new)
def validate_binding(b):
 require(b.get('status')=='ACTUAL_PAIR_BINDING','pending actual binding')
 require(b.get('pair_root')=='/marimo/goal096-clean-dev-val394-pair-v1','fresh paired native root')
 require(all(isinstance(b.get(k),str) and b[k] for k in ['base_alias','adapter_alias','service_receipt','service_sha256']) and len(b['service_sha256'])==64,'actual aliases/service receipt')
 require(b['base_alias']!=b['adapter_alias'],'two distinct requested aliases')
 require(type(b.get('service_pid')) is int and b['service_pid']>0 and type(b.get('service_start_ticks')) is int and b['service_start_ticks']>0,'actual service identity')
 require((b['service_pid'],b['service_start_ticks'])!=(3089,212167),'old service observation cannot bind new pod')

def derive(parent,b,arm):
 validate_binding(b);require(arm in {'base','adapter'},'two fixed arms')
 require(all(sha(parent/n)==pin for n,pin in PINS.items()),'exact reviewed parent bytes')
 files={n:(parent/n).read_text() for n in PINS};native=b['pair_root']+'/'+arm;alias=b[arm+'_alias']
 for n in ['infer.py','runtime.py','controller.py']:
  files[n]=replace_exact(files[n],"BASE=Path('"+OLD+"')",'BASE=Path('+repr(native)+')')
 files['infer.py']=replace_exact(files['infer.py'],"arm='base'",'arm='+repr(arm),3)
 files['infer.py']=replace_exact(files['infer.py'],'identity=dict(source_freeze_sha256=','identity=dict(model_alias='+repr(alias)+',source_freeze_sha256=')
 files['runtime.py']=replace_exact(files['runtime.py'],"live=load('held_pilot_helpers',PILOT/'worker.py',WORKER)","live=load('held_pilot_helpers',PILOT/'worker.py',WORKER)\n    live.MODEL="+repr(alias))
 files['controller.py']=replace_exact(files['controller.py'],"RECEIPT=Path('/marimo/goal096-v53-recovery/base-service-v53.json')",'RECEIPT=Path('+repr(b['service_receipt'])+')')
 files['controller.py']=replace_exact(files['controller.py'],"SERVICE_SHA='2833b7b5b07defbe0600d5f911eab7178264249ec01d20cfe613f511a4afdbd0'",'SERVICE_SHA='+repr(b['service_sha256']))
 files['controller.py']=replace_exact(files['controller.py'],"actual['pid']==3089 and actual['start_ticks']==212167",f"actual['pid']=={b['service_pid']} and actual['start_ticks']=={b['service_start_ticks']}")
 for n in ['infer.py','controller.py']:files[n]=replace_exact(files[n],'TERMINAL_VAL394_BASE_INFERENCE','TERMINAL_VAL394_PAIRED_ARM_INFERENCE')
 for text in files.values():ast.parse(text)
 return files

def verify_proofs(b):
 validate_binding(b)
 service=read_pin(b['service_receipt'],b['service_sha256']);runtime=read_pin(b['runtime_receipt'],b['runtime_sha256'])
 require((service['pid'],service['start_ticks'])==(b['service_pid'],b['service_start_ticks']),'same service metadata')
 packages=runtime['packages'];require(runtime['python_prefix']=='/marimo/zaic26-evaluation-venv' and all(packages.get(k,'').split('+')[0]==v for k,v in {'torch':'2.14.0','transformers':'5.20.2','vllm':'0.33.0','openai':'3.49.0','duckdb':'1.5.4'}.items()),'actual dedicated evaluation profile')
 argv=service['argv']
 require(argv[0]=='/marimo/zaic26-evaluation-venv/bin/python','service uses the pinned evaluation interpreter')
 def flag(name):return argv[argv.index(name)+1] if name in argv else None
 require(MODEL in argv and flag('--served-model-name')==b['base_alias'] and flag('--revision')==flag('--tokenizer-revision')==REVISION,'current pinned base model/alias')
 require(all(flag(k)==v for k,v in {'--port':'8000','--max-model-len':'32768','--max-num-seqs':'48','--reasoning-parser':'gemma4','--dtype':'bfloat16','--max-loras':'1','--max-lora-rank':'8','--lora-dtype':'bfloat16'}.items()) and '--enable-prefix-caching' in argv and '--enable-lora' in argv and '--quantization' not in argv,'shared base/LoRA serving controls')
 lora=json.loads(flag('--lora-modules'));require(lora==dict(name=b['adapter_alias'],path=b['adapter_root'],base_model_name=b['base_alias']),'one exact adapter/parent alias')
 cards=read_pin(b['model_cards_receipt'],b['model_cards_sha256']);models={m['id']:m for m in cards['data']}
 require(models[b['base_alias']]['root']==MODEL and models[b['base_alias']].get('parent') is None and models[b['adapter_alias']]['root']==b['adapter_root'] and models[b['adapter_alias']]['parent']==b['base_alias'],'actual base/adapter model cards')
 complete=read_pin(b['training_complete'],b['training_complete_sha256']);checkpoint=read_pin(b['checkpoint_receipt'],b['checkpoint_sha256'])
 require(complete['status']=='RAW25_ONE_EPOCH_COMPLETE_QUALITY_UNMEASURED' and complete['optimizer_steps_total']==complete['optimizer_steps_this_invocation']==4 and len(complete['completed_teacher_ids'])==25 and complete['frozen_inputs_unchanged'] is True,'actual completed four-step training')
 require(complete['identity']['train_sha256']=='15506bc4c490cf63a61556f314cdcd727c01134b94ecb38b02f8f0077c6a2f25' and complete['identity']['manifest_sha256']=='fef55ba4724fcb10afbceaa64d4ccac72afecb05acd93141c96210af4d2eaf6a','same exact25 training data')
 require(complete['identity'].get('model_revision')==REVISION and complete['identity'].get('worker_sha256')=='dec809b083954f3ea6a9a6f0a17d0457fd58bd11020298c9edeb3cadbc9a5a8d' and complete['identity'].get('raw_data_sha256')=='7647de0de37d084603b4c6b6e66714925653f6926a3feee46c70c87ccf279067','reviewed training producer and pinned base revision')
 require(checkpoint['next_group']==4 and checkpoint['identity']==complete['identity'] and complete['identity']['source_freeze_sha256']=='20d5393ae6f9fc8fa2b61f770abecd043dda36edf44a48e4ebeee2b217f26f8c','same final checkpoint/source')
 adapter=Path(b['adapter_root']);identity=json.loads((adapter/'adapter_identity.json').read_bytes())
 require(identity['identity']==complete['identity'] and identity['metrics']['completed_groups']==4 and all(sha(adapter/n)==pin for n,pin in identity['files'].items()),'actual adapter bytes/identity')
 require(sha(adapter/'adapter_identity.json')==checkpoint['files']['adapter/adapter_identity.json'] and sha(adapter/'adapter_model.safetensors')==checkpoint['files']['adapter/adapter_model.safetensors'],'checkpoint adapter hashes')
 return dict(service_sha256=b['service_sha256'],runtime_sha256=b['runtime_sha256'],training_complete_sha256=b['training_complete_sha256'],checkpoint_sha256=b['checkpoint_sha256'])

def main(binding_path,binding_pin,output):
 b=read_pin(binding_path,binding_pin);proofs=verify_proofs(b)
 require(output.resolve().is_relative_to(HERE/'bound') and not output.exists(),'fresh separate derived-output root')
 output.mkdir(parents=True)
 for arm in ['base','adapter']:
  folder=output/arm;folder.mkdir();files=derive(PARENT,b,arm)
  for name,text in files.items():(folder/name).write_text(text)
  pins=dict(status='BOUND_PAIRED_ARM_TEMPLATE_PENDING_PREFLIGHT',native_base=b['pair_root']+'/'+arm,arm=arm,files={n:sha(folder/n) for n in files},binding_sha256=binding_pin,source_freeze_sha256='20d5393ae6f9fc8fa2b61f770abecd043dda36edf44a48e4ebeee2b217f26f8c',selected=394,workers=16,targets=0)
  (folder/'PINS.json').write_text(json.dumps(pins,indent=2)+'\n')
 (output/'BINDING_PROOF.json').write_text(json.dumps(dict(status='DERIVED_ONLY_NOT_LAUNCHED',binding_sha256=binding_pin,parent_pins=PINS,proofs=proofs,HTTP_model_native_calls=0),indent=2)+'\n')

if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--binding',type=Path,required=True);p.add_argument('--binding-sha256',required=True);p.add_argument('--output',type=Path,required=True)
 a=p.parse_args();main(a.binding,a.binding_sha256,a.output)
