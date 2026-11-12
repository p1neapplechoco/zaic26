"""Exact per-arm rebind of the reviewed whole-line backup; no backup/native launch."""
import argparse
import ast
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
PARENT=HERE.parent/'clean-dev-val394-tools/checkpoint.py'
PARENT_SHA='f55bd894e5bd91dd833625b6d8f03a6d71211d55ea32ef4ce284f171b7e39fa1'
PAIR='/marimo/goal096-clean-dev-val394-pair-v1'
COMMON={'source_freeze_sha256':'20d5393ae6f9fc8fa2b61f770abecd043dda36edf44a48e4ebeee2b217f26f8c','config_sha256':'9ee86dbaefe04aa7e8cc28765182afb18a6ad66e7b859564d7423c708a22479c','view_sha256':'7ecbff0d1ceedf26ac76414a5b186eca5d9a8fad1211f5e3ef0519ec829e2d68','manifest_sha256':'ade3ea066a6c7f2473d477bdb90d40a2e6eae4d617c84919617c18858d56477c','capture_sha256':'14b818f28a0c33e874f80a8980cb4f3c12ca826dc42ff1531df2ee7269179f7d','questions_sha256':'355567232b5f1ead1ecfec378f27239200ba5bc2545550aa87a7bd0804fc2f0a'}

def require(value,message):
 if not value:raise ValueError(message)
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def replace(text,old,new):
 require(text.count(old)==1,'exact parent span');return text.replace(old,new)
def is_sha(value):return isinstance(value,str) and len(value)==64 and all(c in '0123456789abcdef' for c in value)
def validate_binding(b,arm=None):
 require(b.get('status')=='ACTUAL_PAIRED_BACKUP_BINDING','pending actual backup binding')
 require(set(b.get('arms',{}))=={'base','adapter'} and (arm is None or arm in b['arms']),'two declared arm slots')
 require(isinstance(b.get('uploader_path'),str) and Path(b['uploader_path']).is_absolute(),'actual standard uploader location')
 require(all(isinstance(e.get('model_alias'),str) and e['model_alias'] for e in b['arms'].values()) and b['arms']['base']['model_alias']!=b['arms']['adapter']['model_alias'],'distinct declared model aliases')
 for name in ([arm] if arm else ['base','adapter']):
  e=b['arms'][name]
  require(all(is_sha(e.get(k)) for k in ['pins_sha256','preflight_sha256','run_sha256','run_id','launch_sha256']),'actual per-arm PINS/preflight/RUN/launch pins')
  require(isinstance(e.get('prefix'),str) and e['prefix'].startswith('experiments/goal096/') and '..' not in Path(e['prefix']).parts and '/'+name+'/' in e['prefix'],'explicit per-arm private prefix')
 prefixes=[e.get('prefix') for e in b['arms'].values()]
 require(not all(prefixes) or prefixes[0]!=prefixes[1],'distinct private prefixes')

def derive(parent,b,arm):
 validate_binding(b,arm);require(sha(parent)==PARENT_SHA,'reviewed backup parent bytes');text=parent.read_text();e=b['arms'][arm]
 changes={"BASE=Path('/marimo/goal096-clean-dev-val394-base-v1')":'BASE=Path('+repr(PAIR+'/'+arm)+')',
 "CONTROL=Path('/marimo/goal096-clean-dev-val394-checkpoints-v1')":'CONTROL=Path('+repr('/marimo/goal096-clean-dev-val394-pair-'+arm+'-backups-v1')+')',
 "UPLOADER=Path('/marimo/goal096-v56-native-cache-backup-v1/hf_upload_essentials.py')":'UPLOADER=Path('+repr(b['uploader_path'])+')',
 "PINS_SHA='91118eaa5f38237d1a63d8386832eafcfc5877e9f67372576c45ec29c31aafa8'":'PINS_SHA='+repr(e['pins_sha256']),
 "PREFLIGHT_SHA='7faf03109d02ed1e2e237c548cbe27195a89739c1c8cd0c6dc83fb8a6d7436e8'":'PREFLIGHT_SHA='+repr(e['preflight_sha256']),
 "row['arm']=='base'":"row['arm']==ARM",
 "ids=ids,run_id=run_id,final_processes_ended=final":"ids=ids,run_id=run_id,arm=ARM,model_alias=MODEL_ALIAS,expected_terminal_status='TERMINAL_VAL394_PAIRED_ARM_INFERENCE',final_processes_ended=final",
 "commit_message='Preserve immutable complete-line VAL394 base inference prefix'":"commit_message='Preserve immutable complete-line VAL394 '+ARM+' inference prefix'",
 "verified_results=dict(complete_journal_records=count,selected_denominator=394,targets=0,training=False)":"verified_results=dict(arm=ARM,model_alias=MODEL_ALIAS,run_id=EXPECTED_RUN_ID,complete_journal_records=count,selected_denominator=394,targets=0,training=False)",
 "def main(prefix):\n":"def main(prefix):\n require(prefix==REMOTE_PREFIX,'bound per-arm private prefix')\n"}
 for old,new in changes.items():text=replace(text,old,new)
 declarations='\n'.join(k+'='+repr(v) for k,v in dict(ARM=arm,MODEL_ALIAS=e['model_alias'],RUN_SHA=e['run_sha256'],EXPECTED_RUN_ID=e['run_id'],LAUNCH_SHA=e['launch_sha256'],REMOTE_PREFIX=e['prefix'],COMMON_IDENTITY=COMMON).items())+'\n'
 text=replace(text,"REPO='pineapplechoco/zaic26-molab-outputs'","REPO='pineapplechoco/zaic26-molab-outputs'\n"+declarations)
 line="run=read(BASE/'out/inference/RUN.json');run_id=run['run_id'];launch=read(BASE/'control/inference/launch.json')"
 text=replace(text,line,line+"\n require(sha(BASE/'out/inference/RUN.json')==RUN_SHA and sha(BASE/'control/inference/launch.json')==LAUNCH_SHA and run_id==EXPECTED_RUN_ID and run['identity']['arm']==ARM and run['identity']['model_alias']==MODEL_ALIAS and all(run['identity'].get(k)==v for k,v in COMMON_IDENTITY.items()),'bound arm/model/RUN/common input identity')")
 text=replace(text,"terminal=read(BASE/'control/inference/terminal.json') if final and 'control/inference/terminal.json' in members else None", "terminal=read(BASE/'control/inference/terminal.json') if final and 'control/inference/terminal.json' in members else None\n result=read(BASE/'out/inference/RESULT.json') if final and 'out/inference/RESULT.json' in members else None")
 text=replace(text,"terminal is not None and terminal.get('status')=='PASS' and terminal.get('returncode')==0,", "terminal is not None and terminal.get('status')=='PASS' and terminal.get('returncode')==0 and result is not None and result.get('status')=='TERMINAL_VAL394_PAIRED_ARM_INFERENCE' and result.get('run_id')==EXPECTED_RUN_ID and result.get('completed')==394,")
 ast.parse(text);return text

def main(binding_path,binding_pin,arm,output):
 require(is_sha(binding_pin) and sha(binding_path)==binding_pin,'actual backup binding file pin');b=json.loads(binding_path.read_bytes())
 text=derive(PARENT,b,arm)
 require(output.resolve().is_relative_to(HERE/'bound-backups') and not output.exists(),'fresh separate backup source output')
 output.mkdir(parents=True);(output/'checkpoint.py').write_text(text)
 proof=dict(status='DERIVED_BACKUP_ONLY_NOT_LAUNCHED',arm=arm,model_alias=b['arms'][arm]['model_alias'],binding_sha256=binding_pin,parent_sha256=PARENT_SHA,helper_sha256=sha(output/'checkpoint.py'),native_base=PAIR+'/'+arm,private_prefix=b['arms'][arm]['prefix'],native_model_uploader_calls=0)
 (output/'BINDING_PROOF.json').write_text(json.dumps(proof,indent=2)+'\n')

if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--binding',type=Path,required=True);p.add_argument('--binding-sha256',required=True);p.add_argument('--arm',choices=('base','adapter'),required=True);p.add_argument('--output',type=Path,required=True)
 a=p.parse_args();main(a.binding,a.binding_sha256,a.arm,a.output)
