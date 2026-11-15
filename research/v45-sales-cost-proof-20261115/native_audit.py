"""CPU capability audit of the exact TRAIN100 inputs; never a submission or score."""
import argparse
from collections import Counter
from dataclasses import asdict
import hashlib
import importlib.metadata
import json
from pathlib import Path
import socket
import subprocess
import sys
import time

sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parent
ORIGINAL_FREEZE_SHA='1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
CONFIG_SHA='29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
REQUIRED_CODE={'native_audit.py','sales_cost_proof.py','build_candidate.py','PROTOCOL.md'}


def require(ok,message):
    if not ok:raise ValueError(message)
def read(path):return json.loads(Path(path).read_text())
def sha(path):
    path=Path(path);before=path.stat()
    with path.open('rb') as stream:value=hashlib.file_digest(stream,'sha256').hexdigest()
    after=path.stat()
    require((before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)==
        (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns),'file changed while hashing')
    return value
def save(path,value):
    path=Path(path);temporary=path.with_name(path.name+'.tmp')
    temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False,default=str)+'\n');temporary.replace(path)


def tree(root,*,locks=False,code=False):
    """Hash approved shared links by bytes, rejecting cycles and live cache artifacts."""
    result={};root=Path(root)
    def visit(directory,prefix,ancestors):
        resolved=directory.resolve(strict=True)
        require(resolved not in ancestors,'directory link cycle')
        for path in sorted(directory.iterdir()):
            if code and (path.name=='__pycache__' or path.suffix=='.pyc'):continue
            if locks and path.name.endswith('.lock'):continue
            require(path.suffix not in {'.wal','.tmp'},'live input artifact')
            relative=prefix/path.name
            if path.is_dir():visit(path,relative,ancestors|{resolved})
            else:
                require(path.is_file(),'unreadable input entry');result[relative.as_posix()]=sha(path)
    visit(root,Path(),set());return result


def validate(root,binding_pin):
    root=Path(root);binding_path=root/'input-binding.json'
    require(sha(binding_path)==binding_pin,'input binding pin differs');binding=read(binding_path)
    require(binding.get('format')==1 and binding['original_source_freeze_sha256']==ORIGINAL_FREEZE_SHA
        and binding['configuration_sha256']==CONFIG_SHA,'input binding source/configuration differs')
    code_path=root/'code-inputs.json';require(sha(code_path)==binding['code_inputs_sha256'],'code inventory pin differs')
    code=read(code_path);require(REQUIRED_CODE<=set(code),'audit code inventory incomplete')
    for name,pin in code.items():
        p=Path(name);require(not p.is_absolute() and '..' not in p.parts and sha(root/p)==pin,'audit code pin differs: '+name)
    require(sha(root/'native_audit.py')==sha(__file__),'executing audit code differs')
    original,source=root/'original-source',root/'source'
    old_freeze=original/'research/v45-goal/source-freeze.json';new_freeze=source/'source-freeze.json'
    require(sha(old_freeze)==ORIGINAL_FREEZE_SHA and sha(new_freeze)==binding['source_freeze_sha256'],'source freeze pin differs')
    old_expected={n.removeprefix('src/'):h for n,h in read(old_freeze).items() if n.startswith('src/')}
    new_expected={n.removeprefix('src/'):h for n,h in read(new_freeze).items() if n.startswith('src/')}
    old_actual,new_actual=tree(original/'src',code=True),tree(source/'src',code=True)
    require(len(old_actual)==58 and old_actual==old_expected and len(new_actual)==59 and new_actual==new_expected,'actual source closure differs')
    require(set(new_actual)==set(old_actual)|{'plan/sales_cost_proof.py'} and sorted(n for n,h in new_actual.items() if old_actual.get(n)!=h)
        ==['plan/pipeline.py','plan/sales_cost_proof.py','plan/source_facts.py'],'derived source scope differs')
    require(sha(source/'research/v45-goal/source-freeze.json')==ORIGINAL_FREEZE_SHA,'parent source lineage differs')
    require(sha(original/'research/v45-goal/candidate-config.json')==sha(source/'research/v45-goal/candidate-config.json')==CONFIG_SHA,'configuration bytes differ')
    require(sha(root/'sales_cost_proof.py')==new_actual['plan/sales_cost_proof.py'],'derived proof helper differs from approved code')
    split=root/'train100/split';raw=tree(split);prepared=tree(root/'prepared',locks=True)
    require(raw==binding['split_sha256'] and prepared==binding['prepared_sha256'],'raw/prepared input closure differs')
    require({p.name for p in split.iterdir()}=={'data','questions.jsonl','calendar.csv','rulebook.md'},'non-input split content is forbidden')
    questions=[json.loads(line) for line in (split/'questions.jsonl').read_text().splitlines() if line.strip()]
    require(len(questions)==100 and all(set(q)=={'id','business_id','question','as_of_date'} and all(isinstance(v,str) for v in q.values())
        for q in questions) and len({q['id'] for q in questions})==100,'exactly100 unique four-field inputs required')
    businesses=sorted({q['business_id'] for q in questions})
    require(len(businesses)==10 and all('/' not in b and b not in {'.','..'} for b in businesses)
        and {p.name for p in (split/'data').iterdir()}==set(businesses),'exactly10 complete businesses required')
    names={f'{directory}/{business}{suffix}' for business in businesses for directory,suffix in
        [('db','.duckdb'),('db','.meta.json'),('sem','.sem.duckdb'),('sem','.semantic.json')]}
    require(len(prepared)==40 and set(prepared)==names,'exactly40 original prepared files required')
    protected=dict(original_source=old_actual,source=new_actual,original_freeze_sha256=sha(old_freeze),source_freeze_sha256=sha(new_freeze),
        configuration_sha256=CONFIG_SHA,split=raw,prepared=prepared,input_binding_sha256=binding_pin,code_inputs_sha256=sha(code_path),code=code)
    return dict(questions=questions,businesses=businesses,protected=protected,binding=binding)


def child(root,binding_pin,out):
    checked=validate(root,binding_pin);source=(root/'source').resolve();model_calls=0;network_calls=0
    def offline(*args,**kwargs):
        nonlocal network_calls
        network_calls+=1;raise RuntimeError('network is forbidden in the CPU capability audit')
    socket.create_connection=offline;socket.socket.connect=offline;socket.socket.connect_ex=offline
    require(not any(n=='src' or n.startswith('src.') for n in sys.modules),'fresh source process required')
    sys.path.insert(0,str(source))
    from src.plan.pipeline import PlanConfig,PlanPipeline
    from src.plan.examples import ExamplePool
    from src.plan.source_facts import requested_source_facts
    cfg=PlanConfig(**read(source/'research/v45-goal/candidate-config.json'))
    require(cfg.n_samples==3 and cfg.temperature==.6 and cfg.n_examples==2,'original sampling configuration required')
    class Spy:
        def chat(self,*args,**kwargs):
            nonlocal model_calls
            model_calls+=1;raise AssertionError('planner is forbidden in the CPU capability audit')
    pipe=PlanPipeline(root/'train100/split',{b:root/'prepared/db'/f'{b}.duckdb' for b in checked['businesses']},
        root/'prepared/sem',Spy(),ExamplePool.load(source/'src/plan/examples.jsonl'))
    result=dict(status='RUNNING',questions=100,businesses=10,config=asdict(cfg),cases=[],protected_before=checked['protected'],
        input_binding=checked['binding'],scope='CPU source capability only; no complete inference or accuracy claim',
        versions={n:importlib.metadata.version(n) for n in ('duckdb','pandas','openpyxl')})
    failure=None
    try:
        for q in checked['questions']:
            if 'sales_line_cost' not in requested_source_facts(q['question']):continue
            certificates=pipe._source_preflight(q)
            cost=[c for c in certificates if c.get('fact')=='sales_line_cost']
            decision=cost[0]['decision'] if len(cost)==1 else 'not_reached'
            case=dict(id=q['id'],business_id=q['business_id'],decision=decision,certificates=certificates)
            result['cases'].append(case)
            if decision=='absent':
                record=pipe.solve(q,cfg,{},cfg.n_samples,cfg.temperature);case['solve_record']=record
                require(record['status']=='source_verified' and record['prediction']=={'type':'unanswerable'} and record['samples']==[]
                    and any(c.get('fact')=='sales_line_cost' and c.get('decision')=='absent' for c in record['source_fact_certificates'])
                    and model_calls==network_calls==0,'actual direct solve did not remain source-verified and model-free')
        result['protected_after']=validate(root,binding_pin)['protected']
        require(result['protected_after']==result['protected_before'],'protected input/source/code drift')
        paths={n:str(Path(m.__file__).resolve()) for n,m in sys.modules.items() if (n=='src' or n.startswith('src.')) and getattr(m,'__file__',None)}
        require(paths and all(Path(p).is_relative_to(source) for p in paths.values()),'derived source module origin differs')
        result['imported_source_paths']=paths
        require(model_calls==network_calls==0,'CPU audit attempted a model/network call');result['status']='COMPLETE'
    except BaseException as error:
        failure=error;result.update(status='FAILED',error_type=type(error).__name__,error=str(error))
    finally:
        result.update(model_calls=model_calls,network_calls=network_calls,direct_branches=sum('solve_record' in c for c in result['cases']),
            decisions=dict(Counter(c['decision'] for c in result['cases'])),cost_matching_queries=len(result['cases']))
        save(out/'audit.json',result)
    if failure:raise failure


def main(root,binding_pin,out=None):
    root=Path(root).resolve();out=Path(out).resolve() if out else root/'runs/native-audit'
    require(not out.exists(),'CPU audit output must be fresh');out.mkdir(parents=True)
    argv=[sys.executable,'-I','-B',str(Path(__file__).resolve()),'--root',str(root),'--binding-sha256',binding_pin,'--out',str(out),'--_child']
    started=time.monotonic()
    with (out/'worker.log').open('x') as stream:
        process=subprocess.Popen(argv,stdout=stream,stderr=subprocess.STDOUT,cwd=root);code=process.wait()
    save(out/'exit.json',dict(returncode=code,pid=process.pid,argv=argv,wall_s=time.monotonic()-started,
        python=sys.version,executable=sys.executable))
    complete=code==0 and (out/'audit.json').is_file() and read(out/'audit.json').get('status')=='COMPLETE'
    save(out/'summary.json',dict(status='COMPLETE' if complete else 'FAILED',actual_child_exit=code,
        files_sha256={n:sha(out/n) for n in ('audit.json','exit.json','worker.log') if (out/n).is_file()},
        scope='CPU capability validation only; no submission or accuracy claim'))
    return code if code else (0 if complete else 1)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--binding-sha256',required=True);parser.add_argument('--out',type=Path)
    parser.add_argument('--_child',action='store_true',help=argparse.SUPPRESS);args=parser.parse_args()
    if args._child:child(args.root.resolve(),args.binding_sha256,args.out.resolve())
    else:raise SystemExit(main(args.root,args.binding_sha256,args.out))
