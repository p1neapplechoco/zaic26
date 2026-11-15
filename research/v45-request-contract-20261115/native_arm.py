"""Reference-blind, source-isolated V45 coverage or one existing-model native arm.

No preparation or model-server launch occurs here. Coverage stops the original
planner immediately before its first transport call; inference uses the original
PlanPipeline.solve and submit.plan with an unchanged lexical R0 pool.
"""
import argparse
from collections import Counter
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import socket
import sys
import time

HERE = Path(__file__).resolve().parent
DEFAULT_HELPERS = HERE.parent/'v45-model-rerank-public-20261115/support'
FREEZE_SHA = '1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
CONFIG_SHA = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
POOL_SHA = '5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
HELPER_PINS = {'run_study.py':'2b064282288c8c7598e8c5f1844aeb0ebe1a6fd9bf0d3c7f32c74e7d71c45466',
               'protocol.py':'d770450cc1671e805586bc74bcf23aa1621921777ccd4c44edea2cc7d93501c1'}
TERMINAL = {'agree','all_failed','no_agreement','source_verified','source_plan'}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    path = Path(path)
    before = path.stat()
    with path.open('rb') as stream:
        value = hashlib.file_digest(stream,'sha256').hexdigest()
    after = path.stat()
    require((before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns) ==
            (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns), 'input changed while hashing')
    return value


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text())


def input_tree(root, *, source=False, exclude_locks=False):
    """Follow shared input links by content, rejecting cycles and live DB files."""
    result = {}
    def visit(directory, prefix, ancestors):
        real = directory.resolve(strict=True)
        require(real not in ancestors,'input directory link cycle')
        for path in sorted(directory.iterdir()):
            if source:
                require(path.suffix not in {'.pyc','.pyo'},'source bytecode cache forbidden')
            if exclude_locks and path.name.endswith('.lock'):
                continue
            require(path.suffix!='.wal' and '.tmp' not in path.suffixes,'live input artifact')
            if source:
                require(not path.is_symlink(),'source symlink forbidden')
            relative = prefix/path.name
            if path.is_dir():
                visit(path,relative,ancestors|{real})
            else:
                require(path.is_file(),'input must be a regular file')
                result[relative.as_posix()] = sha(path)
    visit(Path(root),Path(),set())
    return result


def load_helpers(directory):
    directory = Path(directory).resolve()
    for name,pin in HELPER_PINS.items():
        require(sha(directory/name)==pin,'research helper pin differs: '+name)
    modules = {}
    for name in HELPER_PINS:
        key = Path(name).stem
        spec = importlib.util.spec_from_file_location('_request_contract_pinned_'+key,directory/name)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        modules[key] = module
    return modules


def prepared_inputs(prepared, businesses):
    prepared = Path(prepared)
    result = {}
    for business in businesses:
        paths = {kind:prepared/directory/(business+suffix) for kind,directory,suffix in (
            ('db','db','.duckdb'),('cache_metadata','db','.meta.json'),
            ('semantic_db','sem','.sem.duckdb'),('semantic_metadata','sem','.semantic.json'))}
        require(all(path.is_file() for path in paths.values()),'existing prepared business closure is incomplete')
        meta,sem = read(paths['cache_metadata']),read(paths['semantic_metadata'])
        require(isinstance(meta.get('fingerprint'),list) and meta['fingerprint'] and
                meta['fingerprint'][0]==8,'existing prepared inputs require CACHE8')
        require(sem.get('version')==36,'existing prepared inputs require SEM36')
        require(sem.get('status')=='ok','existing semantics must be ready')
        result[business] = {'cache_metadata':meta,'semantic_metadata':sem,
                            'files_sha256':{kind:sha(path) for kind,path in paths.items()}}
    return {'cache_version':8,'semantic_version':36,'businesses':result}


def validate_source(source):
    source = Path(source)
    freeze_path = source/'research/v45-goal/source-freeze.json'
    config_path = source/'research/v45-goal/candidate-config.json'
    pool_path = source/'src/plan/examples.jsonl'
    require(sha(freeze_path)==FREEZE_SHA,'original V45 source freeze differs')
    require(sha(config_path)==CONFIG_SHA,'original config29 differs')
    require(sha(pool_path)==POOL_SHA,'original R0-238 pool differs')
    original = {n.removeprefix('src/'):h for n,h in read(freeze_path).items() if n.startswith('src/')}
    actual = input_tree(source/'src',source=True)
    require(len(original)==58,'original source58 inventory differs')
    if len(actual)==58:
        require(actual==original,'baseline source58 differs')
        kind = 'baseline'
    else:
        require(len(actual)==60,'expected baseline source58 or candidate source60')
        additions = {'plan/request_statistic.py','plan/rolling_request.py'}
        require(set(actual)==set(original)|additions,'candidate source file scope differs')
        changed = {n for n in original if actual[n]!=original[n]}
        require(changed=={'plan/intent.py','plan/scope.py'},'candidate modifications differ')
        expected = {n.removeprefix('src/'):h for n,h in read(source/'source-freeze.json').items()}
        require(actual==expected,'candidate source60 freeze differs')
        candidate = read(source/'candidate.json')
        require(candidate.get('baseline_freeze_sha256')==FREEZE_SHA and
                candidate.get('configuration_sha256')==CONFIG_SHA and candidate.get('corpus_sha256')==POOL_SHA and
                candidate.get('files_sha256')=={'src/'+n:h for n,h in actual.items()} and
                candidate.get('production_files')==60 and candidate.get('cache_version')==8 and
                candidate.get('semantic_version')==36,'candidate lineage differs')
        kind = 'candidate'
    rows = [json.loads(line) for line in pool_path.read_text().splitlines() if line.strip()]
    require(len(rows)==238,'original R0 must contain 238 examples')
    return {'kind':kind,'source_files':actual,'source_file_count':len(actual),
            'config':read(config_path),'pool_rows':rows}


def source_imports(source):
    paths = {name:str(Path(module.__file__).resolve()) for name,module in list(sys.modules.items())
             if (name=='src' or name.startswith('src.')) and getattr(module,'__file__',None)}
    require(all(Path(path).is_relative_to(source) for path in paths.values()),
            'fresh process required: src imported outside selected source')
    return paths


def snapshot(source,split,prepared,helpers):
    fixed = [source/'research/v45-goal/source-freeze.json',source/'research/v45-goal/candidate-config.json',
             Path(__file__).resolve(),*[Path(helpers)/n for n in HELPER_PINS]]
    fixed += [source/n for n in ('source-freeze.json','candidate.json') if (source/n).is_file()]
    return {'source':input_tree(source/'src',source=True),'split':input_tree(split),
            'prepared':input_tree(prepared,exclude_locks=True),'fixed':{str(p):sha(p) for p in fixed}}


class RequestCaptured(BaseException):
    """Escape the original Exception-based LLM repair path without a reply."""


class CaptureClient:
    def __init__(self):
        self.request = None

    def chat(self,messages,**kwargs):
        require(self.request is None,'coverage attempted more than its first planner request')
        self.request = deepcopy({'messages':messages,'kwargs':kwargs})
        raise RequestCaptured()


@contextmanager
def no_network():
    counts = {'network_calls':0}
    def blocked(*args,**kwargs):
        counts['network_calls'] += 1
        raise RuntimeError('network forbidden during native coverage')
    originals = [(socket,'create_connection',socket.create_connection),
                 (socket.socket,'connect',socket.socket.connect),(socket.socket,'connect_ex',socket.socket.connect_ex)]
    for owner,name,_ in originals:
        setattr(owner,name,blocked)
    try:
        yield counts
    finally:
        for owner,name,original in originals:
            setattr(owner,name,original)


class AuditedExamples:
    """Delegate the untouched lexical pool; save its chosen rows and native audit."""
    def __init__(self,pool):
        self.pool,self.rows = pool,pool.rows
        self.selected,self.audit = [],[]

    def pick(self,*args,**kwargs):
        selected = self.pool.pick(*args,**kwargs)
        self.selected = deepcopy(selected)
        self.audit = deepcopy(kwargs.get('audit') or [])
        return selected


def coverage_case(pipe,q,cfg,client,pool):
    client.request = None
    pool.selected,pool.audit = [],[]
    intent,extraction = pipe._intent(q,cfg)
    require(extraction is None,'coverage must use original deterministic intent')
    candidates = pipe.candidates(q)
    row = {'id':q['id'],'business_id':q['business_id'],'question_metadata':deepcopy(q),
           'question_sha256':digest(q),'contract':intent,'contract_sha256':digest(intent),
           'candidate_hints':candidates,'new_proof_names':[],'request':None,
           'messages_sha256':None,'schema_sha256':None,'request_sha256':None}
    fields = (intent or {}).get('fields',{})
    if fields.get('statistic',{}).get('state')=='known' and fields['statistic'].get('value')=='period_total':
        row['new_proof_names'].append('statistic.period_total')
    if fields.get('period',{}).get('rolling_request') is True:
        row['new_proof_names'].append('period.inclusive_rolling_days')
    try:
        record = pipe.solve(q,cfg,{},cfg.n_samples,cfg.temperature)
        row['native_result'] = record
        if record['status'] in {'source_verified','source_plan'}:
            row['outcome'] = record['status']
        elif record.get('samples') and all(s.get('status')=='guarded' for s in record['samples']):
            row['outcome'] = 'guarded'
        else:
            row['outcome'] = 'native_no_request'
    except RequestCaptured:
        require(client.request is not None,'planner capture lost request')
        row.update(outcome='planner_request',request=client.request)
        row['messages_sha256'] = digest(client.request['messages'])
        row['schema_sha256'] = digest(client.request['kwargs'].get('response_format'))
        row['request_sha256'] = digest(client.request)
    row.update(example_audit=pool.audit,selected_examples=pool.selected)
    return row


def run(args,client=None):
    source,split,prepared,out = (Path(getattr(args,n)).resolve() for n in ('source','split','prepared','out'))
    helpers = Path(getattr(args,'helper_dir',DEFAULT_HELPERS)).resolve()
    coverage = bool(getattr(args,'coverage_only',False))
    require(coverage != bool(getattr(args,'infer',False)),'select exactly one of --coverage-only or --infer')
    require(not out.exists(),'arm output must be fresh')
    require(all(out!=p and out not in p.parents and p not in out.parents for p in (source,split,prepared,helpers)),
            'output must be separate from protected inputs')
    require(args.workers>=1,'workers must be positive')
    require(not coverage or client is None,'coverage cannot receive a model client')
    support = load_helpers(helpers)
    study = support['run_study']
    checked = validate_source(source)
    questions = study.load_questions(split)
    businesses = sorted({q['business_id'] for q in questions})
    require(not set(businesses)&{r['business_id'] for r in checked['pool_rows']},'receiving businesses overlap R0')
    prepared_metadata = prepared_inputs(prepared,businesses)
    before = snapshot(source,split,prepared,helpers)
    source_imports(source)
    sys.dont_write_bytecode = True
    sys.path.insert(0,str(source))
    from src.agent.data_layer import CACHE_VERSION
    from src.plan.semantic import SEM_VERSION
    from src.plan.examples import ExamplePool
    from src.plan.pipeline import PlanConfig,PlanPipeline
    from src.plan.submit import append_records,plan,terminal_failure
    require(CACHE_VERSION==8 and SEM_VERSION==36,'native CACHE8/SEM36 differs')
    source_imports(source)
    cfg = PlanConfig(**checked['config'])
    require(cfg.retrieval=='lexical' and cfg.intent_source=='deterministic','original lexical deterministic planner required')
    pool = ExamplePool.load(source/'src/plan/examples.jsonl')
    require(len(pool.rows)==238,'native R0 must have 238 examples')
    dbs = {b:prepared/'db'/(b+'.duckdb') for b in businesses}
    out.mkdir(parents=True)
    manifest = {'format':1,'status':'RUNNING','mode':'coverage' if coverage else 'infer',
        'source_root':str(source),'source_kind':checked['kind'],'source_file_count':checked['source_file_count'],
        'split_root':str(split),'prepared_root':str(prepared),'source_freeze_sha256':FREEZE_SHA,
        'config_sha256':CONFIG_SHA,'config':asdict(cfg),'example_pool_sha256':POOL_SHA,'example_pool_rows':238,
        'question_count':len(questions),'question_ids':[q['id'] for q in questions],
        'questions_sha256':sha(split/'questions.jsonl'),'business_ids':businesses,'workers':args.workers,
        'prepared_metadata':prepared_metadata,'protected_before':before,'reference_blind':True,
        'preparation_performed':False,'model_calls':0,'logical_chat_calls':0,
        'network_calls':0 if coverage else None,'http_attempts':0 if coverage else None}
    manifest['run_id'] = digest({k:v for k,v in manifest.items() if k!='status'})
    study.write_json(out/'admission.json',{'status':'ADMITTED','run_id':manifest['run_id'],
        'question_count':len(questions),'question_ids':manifest['question_ids'],'protected_inputs':before,
        'config_sha256':CONFIG_SHA,'example_pool_sha256':POOL_SHA,'reference_blind':True})
    study.write_json(out/'study.json',manifest)
    started = time.monotonic()
    try:
        if coverage:
            capture,pool = CaptureClient(),AuditedExamples(pool)
            pipe = PlanPipeline(split,dbs,prepared/'sem',capture,pool)
            rows = []
            with no_network() as counts:
                with (out/'coverage.jsonl').open('x') as stream:
                    for q in questions:
                        row = coverage_case(pipe,q,cfg,capture,pool)
                        stream.write(json.dumps(row,ensure_ascii=False,default=str,allow_nan=False)+'\n')
                        stream.flush()
                        rows.append(row)
            manifest.update(counts)
            manifest['outcome_counts'] = dict(Counter(r['outcome'] for r in rows))
            manifest['new_proof_counts'] = dict(Counter(p for r in rows for p in r['new_proof_names']))
            manifest['cohort_complete'] = len(rows)==len(questions) and [r['id'] for r in rows]==manifest['question_ids']
            manifest['infrastructure_ids'] = [r['id'] for r in rows if r['outcome']=='native_no_request' and
                                             study.infrastructure(r.get('native_result',{}))]
            manifest['files_sha256'] = {'coverage.jsonl':sha(out/'coverage.jsonl')}
        else:
            require(getattr(args,'model_root',None) and getattr(args,'model_id',None),'inference requires --model-root and --model-id')
            for name in ('records.jsonl','calls.jsonl'):
                (out/name).touch()
            try:
                from src.agent.llm import LLMClient
                native = client if client is not None else LLMClient('http://127.0.0.1:8000/v1',args.model_id)
                manifest['model'] = {'requested':args.model_id,'expected_root':str(Path(args.model_root).resolve()),
                                     'base_url':'http://127.0.0.1:8000/v1',**native.check_model(str(Path(args.model_root).resolve()))}
                manifest['run_id'] = digest({'admission':manifest['run_id'],'model':manifest['model']})
                admission = read(out/'admission.json')
                study.write_json(out/'admission.json',{**admission,'run_id':manifest['run_id'],'model':manifest['model']})
                study.write_json(out/'study.json',manifest)
                traced = support['protocol'].ProtocolClient(native,out/'calls.jsonl',mode='base')
                class ScopedPipeline(PlanPipeline):
                    def solve(self,q,*positional,**kwargs):
                        with traced.question(q['id']):
                            return super().solve(q,*positional,**kwargs)
                pipe = ScopedPipeline(split,dbs,prepared/'sem',traced,pool)
                plan(pipe,sorted(questions,key=digest),cfg,out/'records.jsonl',args.workers,run_id=manifest['run_id'])
            except Exception as error:
                manifest['error'] = f'{type(error).__name__}: {error}'
            finally:
                rows = study.read_rows(out/'records.jsonl')
                indexed = {r['id']:r for r in rows}
                missing = [terminal_failure(q,'solve_failed',manifest.get('error','native planner did not finish'))
                           for q in questions if q['id'] not in indexed]
                if missing:
                    append_records(out/'records.jsonl',missing,run_id=manifest['run_id'])
                    rows = study.read_rows(out/'records.jsonl');indexed = {r['id']:r for r in rows}
                with (out/'submission.jsonl').open('x') as stream:
                    for q in questions:
                        stream.write(json.dumps({'id':q['id'],**(indexed[q['id']].get('prediction') or {'type':'abstain'})},
                                                ensure_ascii=False,allow_nan=False)+'\n')
                manifest['infrastructure_ids'] = [r['id'] for r in rows if study.infrastructure(r) or r.get('status') not in TERMINAL]
                manifest['status_counts'] = dict(Counter(r['status'] for r in rows))
                manifest['cohort_complete'] = len(rows)==len(indexed)==len(questions) and set(indexed)==set(manifest['question_ids'])
                calls = study.read_rows(out/'calls.jsonl')
                manifest['model_calls'] = manifest['logical_chat_calls'] = len(calls)
                manifest['files_sha256'] = {n:sha(out/n) for n in ('records.jsonl','calls.jsonl','submission.jsonl')}
                manifest['raw_record_sha256_by_id'] = {json.loads(line)['id']:hashlib.sha256(line).hexdigest()
                    for line in (out/'records.jsonl').read_bytes().splitlines()}
    except BaseException as error:
        manifest['error'] = f'{type(error).__name__}: {error}'
    finally:
        try:
            manifest['protected_after'] = snapshot(source,split,prepared,helpers)
            manifest['inputs_unchanged'] = manifest['protected_after']==before
            manifest['imported_source_paths'] = source_imports(source)
        except Exception as error:
            manifest['inputs_unchanged'] = False
            manifest['snapshot_error'] = f'{type(error).__name__}: {error}'
        complete = (not manifest.get('error') and manifest.get('cohort_complete',False) and
                    not manifest.get('infrastructure_ids') and manifest['inputs_unchanged'] and
                    (not coverage or manifest['network_calls']==manifest['model_calls']==0))
        manifest['status'] = 'COMPLETE' if complete else 'FAILED'
        manifest['finished'] = {'utc':datetime.now(timezone.utc).isoformat(),'wall_s':round(time.monotonic()-started,3)}
        study.write_json(out/'study.json',manifest)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source','split','prepared','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--helper-dir',type=Path,default=DEFAULT_HELPERS)
    parser.add_argument('--model-root',type=Path)
    parser.add_argument('--model-id')
    parser.add_argument('--workers',type=int,default=8)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--coverage-only',action='store_true')
    mode.add_argument('--infer',action='store_true')
    return 0 if run(parser.parse_args(argv))['status']=='COMPLETE' else 1


if __name__=='__main__':
    sys.exit(main())
