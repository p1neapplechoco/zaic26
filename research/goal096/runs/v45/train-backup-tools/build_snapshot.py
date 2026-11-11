"""Render one exact future TRAIN launch's scratch backup; no remote/model calls."""
import argparse,ast,copy,hashlib,importlib.util,json
from pathlib import Path,PurePosixPath
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[4]
spec=importlib.util.spec_from_file_location('train_snapshot_core_build',HERE/'core.py');c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)
PREFLIGHT='590f87325560733a69a8776a6789cecb865e678e3928d61d5934743a9bf60511'
COMMANDS='ae6d22a445ded8e1e9ad9807d15129ec14af687cef288b0ecf1056d599528e8e'
CORPUS='5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'

def remote(path):
 path=str(path);p=PurePosixPath(path);c.require(p.is_absolute() and '..' not in p.parts and str(p)==path,'absolute_normal_remote_path');return path

def make_pins(launch_data,manifest_data,preflight_data,commands_data,*,question_hashes,launch_path,preflight_path,snapshot_root):
 c.require(c.sha(preflight_data)==PREFLIGHT and c.sha(commands_data)==COMMANDS,'reviewed_preflight_or_commands_changed')
 launch,run,pf,commands=map(json.loads,(launch_data,manifest_data,preflight_data,commands_data));argv=commands['inference_argv']
 c.require(launch.get('argv')==argv and all(type(launch.get(k)) is int and launch[k]>1 for k in ['pid','pgid','start_ticks']),'actual_launch_process')
 def flag(name):
  c.require(argv.count(name)==1 and argv.index(name)+1<len(argv),'reviewed_cli_flag');return argv[argv.index(name)+1]
 c.require(flag('--workers')=='32' and flag('--server-max-num-seqs')=='48' and flag('--infra-retries')=='2' and '--check-inputs' not in argv,'reviewed_cli_controls')
 paths={key:remote(flag(name)) for name,key in [('--root','source_root'),('--split','split'),('--work','work'),('--out','run'),('--reference','reference'),('--raw-manifest','raw_manifest')]}
 launch_path,preflight_path,snapshot_root=map(remote,(launch_path,preflight_path,snapshot_root))
 c.require(PurePosixPath(snapshot_root).parent==PurePosixPath(paths['run']).parent and snapshot_root!=paths['run'],'snapshot_root_outside_run')
 c.require(run.get('run_id')==c.sha(c.canonical({k:v for k,v in run.items() if k!='run_id'})),'actual_run_digest')
 c.require(len(question_hashes)==len(set(question_hashes))==3000 and run.get('questions')==question_hashes,'official_question_order')
 contract=run['full_train'];model=run['model'];card=model['served']
 c.require(model.get('requested')==card.get('id')==c.MODEL and card.get('root')=='google/gemma-4-12B-it' and card.get('parent') is None and model.get('revision')==model.get('tokenizer_revision')==c.REVISION,'base_model_identity')
 c.require(contract.get('runner_sha256')==c.RUNNER and contract.get('scorer_sha256')==c.SCORER and contract.get('source_freeze_sha256')==c.FREEZE and contract.get('raw_manifest_sha256')==c.RAW and contract.get('questions_sha256')==c.QUESTIONS and contract.get('reference_sha256')==c.ANSWERS and contract.get('infra_retry_passes')==2 and contract.get('official_references_used_only_after_all_3000_records') is True and contract.get('strict_journal_before_labels') is True and contract.get('preparation_llm_calls')==contract.get('optimizer_updates')==0,'sealed_train_contract')
 c.require(all(contract.get(k)==paths[v] for k,v in [('root_path','source_root'),('split_path','split'),('work_path','work'),('reference_path','reference'),('raw_manifest_path','raw_manifest')]),'reviewed_manifest_paths')
 original=copy.deepcopy(contract['frozen_artifacts']);runtime_pin=original['fixed'].pop(paths['run']+'/runtime-before.json',None)
 c.require(isinstance(runtime_pin,str) and len(runtime_pin)==64 and original==pf['frozen_artifacts'],'preflight_runtime_only_addition')
 c.require(pf.get('checked') is True and pf.get('scope')=='full_official_TRAIN' and pf.get('n')==3000 and pf.get('source_freeze_sha256')==c.FREEZE and pf.get('reference_contents_decoded') is False and pf.get('model_network_calls')==0 and pf.get('config')==run.get('config') and run.get('examples')==CORPUS,'actual_preflight_contract')
 root,work=paths['source_root'],paths['work'];metadata={'launch.json':launch_path,'preflight.json':preflight_path,'source-freeze.json':root+'/research/v45-goal/source-freeze.json','candidate-config.json':root+'/research/v45-goal/candidate-config.json','preparation.json':work+'/preparation.json','service-launch.json':remote(flag('--service-receipt')),'splits.json':root+'/src/plan/splits.json'}
 c.require(set(metadata)==c.META and paths['reference'] not in metadata.values(),'metadata_allowlist')
 return {**paths,'source_freeze_sha256':c.FREEZE,'config_sha256':c.CONFIG,'raw_manifest_sha256':c.RAW,'run_id':run['run_id'],'manifest_sha256':c.sha(manifest_data),'launch_sha256':c.sha(launch_data),'preflight_sha256':PREFLIGHT,'pid':launch['pid'],'pgid':launch['pgid'],'start_ticks':launch['start_ticks'],'argv':argv,'runner_path':remote(argv[2]),'snapshot_root':snapshot_root,'preflight_frozen_artifacts':pf['frozen_artifacts'],'metadata':metadata,'expected_questions':3000}

def render(pins):
 source=(HERE/'core.py').read_text()
 tail="""
import marimo._code_mode as cm
guards = load_guards(PINS['runner_path'])
receipt, blob = capture(PINS, guards)
async with cm.get_context() as ctx:
    checkpoint_download = ctx.globals['mo'].download(blob,
        filename='v45_train_checkpoint_' + receipt['snapshot_id'] + '.tar.xz',
        mimetype='application/x-xz', label='Download pinned V45 TRAIN checkpoint')
receipt['component'] = checkpoint_download.text
print('TRAIN3000_CHECKPOINT=' + json.dumps(receipt, sort_keys=True))
"""
 code=source+'\nPINS = '+repr(pins)+'\n'+tail
 compile(code,'snapshot_train.py','exec',flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
 return code

def main():
 parser=argparse.ArgumentParser(description=__doc__)
 for name in ['launch','manifest','preflight']:parser.add_argument('--'+name,type=Path,required=True);parser.add_argument('--'+name+'-sha256',required=True)
 for name in ['launch-remote-path','preflight-remote-path','snapshot-root']:parser.add_argument('--'+name,required=True)
 parser.add_argument('--commands',type=Path,default=HERE.parent/'train-evaluation-tools/COMMANDS.json');parser.add_argument('--questions',type=Path,default=ROOT/'data/train/questions.jsonl');parser.add_argument('--output',type=Path,required=True)
 args=parser.parse_args();inputs={}
 for name in ['launch','manifest','preflight']:
  inputs[name]=c.bounded_read(getattr(args,name));c.require(c.sha(inputs[name])==getattr(args,name+'_sha256'),'input_pin_'+name)
 question_data=c.bounded_read(args.questions,4*1024**2);c.require(c.sha(question_data)==c.QUESTIONS,'official_question_bytes')
 hashes=[c.sha(c.canonical({k:q[k] for k in ['id','business_id','question','as_of_date']})) for q in c.rows(question_data)]
 pins=make_pins(inputs['launch'],inputs['manifest'],inputs['preflight'],c.bounded_read(args.commands),question_hashes=hashes,launch_path=args.launch_remote_path,preflight_path=args.preflight_remote_path,snapshot_root=args.snapshot_root)
 out=args.output.absolute();c.no_links(out);out.mkdir(mode=0o700,parents=True,exist_ok=False)
 (out/'identity.json').write_bytes(c.canonical(pins)+b'\n');(out/'snapshot_train.py').write_text(render(pins))
 proof={'identity_sha256':c.sha((out/'identity.json').read_bytes()),'snapshot_sha256':c.sha((out/'snapshot_train.py').read_bytes()),'core_sha256':c.sha((HERE/'core.py').read_bytes()),'generator_sha256':c.sha(Path(__file__).read_bytes()),'runner_sha256':c.RUNNER,'scorer_sha256':c.SCORER,'preflight_sha256':PREFLIGHT,'commands_sha256':COMMANDS,'model_calls':0,'remote_calls':0,'reference_contents_opened':False,'interval_seconds':90}
 (out/'HELPER_PINS.json').write_bytes(c.canonical(proof)+b'\n');print(json.dumps(proof,sort_keys=True))

if __name__=='__main__':main()
