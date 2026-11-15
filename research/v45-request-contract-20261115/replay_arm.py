"""Replay a COMPLETE native inference arm with audited replies and no transport.

Run once per selected source in a fresh Python process. This verifies inference
reproducibility, never answer quality, and never constructs a model client.
"""
import argparse
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import asdict
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent


def require(ok,message):
    if not ok:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),default=str,allow_nan=False)


def _unique(pairs):
    value={}
    for key,item in pairs:
        require(key not in value,'duplicate JSON key: '+key)
        value[key]=item
    return value


def parse(data):
    def invalid(value):
        raise ValueError('nonfinite JSON value: '+value)
    return json.loads(data,object_pairs_hook=_unique,parse_constant=invalid)


class ReplayMismatch(BaseException):
    """Escape the original Exception-based model repair/error paths."""


class RecordedClient:
    def __init__(self,calls,question_ids):
        require(len(set(question_ids))==len(question_ids),'duplicate replay question ID')
        self.calls={qid:[] for qid in question_ids}
        self.offsets={qid:0 for qid in question_ids}
        self.current=None
        self.consumed=0
        for call in calls:
            require(call.get('question_id') in self.calls,'audited call has foreign question ID')
            require(call.get('mode')=='base','replay requires ProtocolClient mode base')
            require(call.get('call_error') is None and call.get('protocol_errors')==[],
                    'audited call has an error')
            request,reply=call.get('request'),call.get('reply')
            require(isinstance(request,dict) and set(request)=={'messages','kwargs'} and
                    isinstance(request['messages'],list) and isinstance(request['kwargs'],dict),
                    'audited request is incomplete')
            require(isinstance(reply,dict) and isinstance(reply.get('content'),str) and
                    not any(key in reply for key in ('error','call_error')),'audited reply has an error or is missing')
            self.calls[call['question_id']].append(deepcopy(call))

    @contextmanager
    def question(self,qid):
        if self.current is not None or qid not in self.calls:
            raise ReplayMismatch('invalid replay question scope')
        self.current=qid
        try:
            yield self
        finally:
            self.current=None

    def chat(self,messages,**kwargs):
        if self.current is None:
            raise ReplayMismatch('chat outside replay question scope')
        offset=self.offsets[self.current]
        if offset>=len(self.calls[self.current]):
            raise ReplayMismatch('extra replay request for '+self.current)
        call=self.calls[self.current][offset]
        if canonical({'messages':messages,'kwargs':kwargs})!=canonical(call['request']):
            raise ReplayMismatch(f'audited request differs for {self.current} call {offset}')
        self.offsets[self.current]+=1
        self.consumed+=1
        return deepcopy(call['reply'])

    def assert_consumed(self):
        if any(self.offsets[qid]!=len(calls) for qid,calls in self.calls.items()):
            raise ReplayMismatch('unconsumed audited calls')

    def context_budget(self,*args,**kwargs):
        raise ReplayMismatch('unrecorded context-budget request')

    def check_model(self,*args,**kwargs):
        raise ReplayMismatch('model identity call forbidden during replay')


def native_helper():
    spec=importlib.util.spec_from_file_location('_replay_native_arm',HERE/'native_arm.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def fixed_bindings(fixed,source_root):
    """Bind relocated fixed inputs by their original role, without losing bytes."""
    result={}
    source_root=Path(source_root)
    for name,pin in fixed.items():
        path=Path(name)
        if path.is_relative_to(source_root):
            key='source/'+path.relative_to(source_root).as_posix()
        else:
            require(path.name in {'native_arm.py','run_study.py','protocol.py'},'unknown fixed replay input')
            key='runtime/'+path.name
        require(key not in result,'duplicate fixed replay input')
        result[key]=pin
    return result


def normalized_snapshot(value,source_root):
    require(set(value)=={'source','split','prepared','fixed'},'protected snapshot shape differs')
    return {**value,'fixed':fixed_bindings(value['fixed'],source_root)}


def raw_rows(path):
    lines=Path(path).read_bytes().splitlines()
    require(all(line.strip() for line in lines),'blank audited row')
    rows=[parse(line) for line in lines]
    require(all(isinstance(row,dict) for row in rows),'audited row must be an object')
    return rows,lines


def run(args):
    source,split,prepared,run_root,out=(Path(getattr(args,n)).resolve() for n in ('source','split','prepared','run','out'))
    require(not out.exists(),'replay output must be fresh')
    helpers=Path(getattr(args,'helper_dir',HERE.parent/'v45-model-rerank-public-20261115/support')).resolve()
    require(all(out!=p and out not in p.parents and p not in out.parents for p in (source,split,prepared,run_root,helpers)),
            'replay output must be separate from protected inputs')
    out.mkdir(parents=True)
    receipt={'format':1,'status':'FAILED','question_count':0,'records_matched':0,
             'recorded_calls':0,'consumed_calls':0,'zero_chat_questions':0,'model_calls':0,
             'network_calls':0,'inputs_unchanged':False,'replay_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    native=None;before=None;run_before=None;counts=None;client=None
    try:
        require(not any(name=='src' or name.startswith('src.') for name in sys.modules),
                'fresh process required: src already imported')
        sys.dont_write_bytecode=True
        native=native_helper()
        with native.no_network() as counts:
            support=native.load_helpers(helpers);study=support['run_study']
            checked=native.validate_source(source)
            questions=study.load_questions(split)
            ids=[q['id'] for q in questions]
            businesses=sorted({q['business_id'] for q in questions})
            require(not set(businesses)&{r['business_id'] for r in checked['pool_rows']},'receiving businesses overlap R0')
            metadata=native.prepared_inputs(prepared,businesses)
            before=normalized_snapshot(native.snapshot(source,split,prepared,helpers),source)
            manifest=parse((run_root/'study.json').read_bytes())
            admission=parse((run_root/'admission.json').read_bytes())
            require(manifest.get('status')=='COMPLETE' and manifest.get('mode')=='infer',
                    'replay requires a COMPLETE native inference study')
            require(manifest.get('inputs_unchanged') is True and manifest.get('cohort_complete') is True and
                    not manifest.get('error') and manifest.get('infrastructure_ids')==[],
                    'native inference is incomplete or contains infrastructure failures')
            require(manifest.get('reference_blind') is True and manifest.get('preparation_performed') is False,
                    'native inference input policy differs')
            require(manifest.get('question_ids')==ids and manifest.get('question_count')==len(ids) and
                    manifest.get('questions_sha256')==native.sha(split/'questions.jsonl') and
                    manifest.get('business_ids')==businesses,'native full original cohort differs')
            require(manifest.get('source_kind')==checked['kind'] and
                    manifest.get('source_file_count')==checked['source_file_count'] and
                    manifest.get('source_freeze_sha256')==native.FREEZE_SHA and
                    manifest.get('config_sha256')==native.CONFIG_SHA and
                    manifest.get('example_pool_sha256')==native.POOL_SHA and manifest.get('example_pool_rows')==238,
                    'native source/config/pool bindings differ')
            require(manifest.get('prepared_metadata')==metadata,'native CACHE8/SEM36 prepared binding differs')
            original=normalized_snapshot(manifest['protected_before'],manifest['source_root'])
            require(original==normalized_snapshot(manifest['protected_after'],manifest['source_root'])==before,
                    'native protected source/config/input snapshot differs')
            require(admission.get('status')=='ADMITTED' and admission.get('run_id')==manifest.get('run_id') and
                    admission.get('question_ids')==ids and admission.get('question_count')==len(ids) and
                    admission.get('protected_inputs')==manifest['protected_before'] and
                    admission.get('config_sha256')==native.CONFIG_SHA and admission.get('example_pool_sha256')==native.POOL_SHA,
                    'native admission bindings differ')
            require(isinstance(manifest.get('run_id'),str) and len(manifest['run_id'])==64,'native run ID is missing')
            require(set(manifest.get('files_sha256',{}))=={'records.jsonl','calls.jsonl','submission.jsonl'},
                    'native audited file inventory differs')
            for name,pin in manifest['files_sha256'].items():
                require(native.sha(run_root/name)==pin,'native audited file hash differs: '+name)
            run_before={name:native.sha(run_root/name) for name in ('study.json','admission.json',*manifest['files_sha256'])}
            records,raw=raw_rows(run_root/'records.jsonl')
            require(len(records)==len(ids) and len({r.get('id') for r in records})==len(ids) and
                    {r.get('id') for r in records}==set(ids),'native records differ from full original cohort')
            indexed={r['id']:r for r in records}
            raw_hashes={r['id']:hashlib.sha256(line).hexdigest() for r,line in zip(records,raw)}
            require(manifest.get('raw_record_sha256_by_id')==raw_hashes,'native raw record hash binding differs')
            require(all(r.get('run_id')==manifest['run_id'] and r.get('status') in native.TERMINAL and
                        not study.infrastructure(r) and not {'gold','correct'}&set(r) for r in records),
                    'native record wrapper or terminal/error policy differs')
            submissions,_=raw_rows(run_root/'submission.jsonl')
            require(submissions==[{'id':qid,**(indexed[qid].get('prediction') or {'type':'abstain'})} for qid in ids],
                    'native submission differs from records or original cohort')
            calls,_=raw_rows(run_root/'calls.jsonl')
            require(manifest.get('model_calls')==manifest.get('logical_chat_calls')==len(calls),
                    'native model call count differs')
            client=RecordedClient(calls,ids)
            receipt.update(question_count=len(ids),recorded_calls=len(calls),source_kind=checked['kind'],
                           source_file_count=checked['source_file_count'],run_id=manifest['run_id'],
                           source_sha256=native.digest(checked['source_files']),config_sha256=native.CONFIG_SHA,
                           example_pool_sha256=native.POOL_SHA,inputs_sha256=native.digest(before),
                           study_sha256=run_before['study.json'],files_sha256=manifest['files_sha256'],
                           raw_records_sha256=native.digest(raw_hashes),
                           zero_chat_questions=sum(not rows for rows in client.calls.values()))
            sys.path.insert(0,str(source))
            from src.agent.data_layer import CACHE_VERSION
            from src.plan.semantic import SEM_VERSION
            from src.plan.examples import ExamplePool
            from src.plan.pipeline import PlanConfig,PlanPipeline
            from src.plan.run_identity import question_digest
            native.source_imports(source)
            require(CACHE_VERSION==8 and SEM_VERSION==36,'native replay requires CACHE8/SEM36')
            cfg=PlanConfig(**checked['config'])
            require(manifest.get('config')==asdict(cfg) and cfg.retrieval=='lexical' and cfg.intent_source=='deterministic',
                    'native original configuration differs')
            pool=ExamplePool.load(source/'src/plan/examples.jsonl')
            require(len(pool.rows)==238,'native original lexical pool differs')
            dbs={b:prepared/'db'/(b+'.duckdb') for b in businesses}
            pipe=PlanPipeline(split,dbs,prepared/'sem',client,pool)
            for q in questions:
                with client.question(q['id']):
                    record=pipe.solve(q,cfg,{},cfg.n_samples,cfg.temperature)
                require(not study.infrastructure(record) and record.get('status') in native.TERMINAL,
                        'replayed native solve produced an error')
                actual={**q,**record,'data_version':f'{CACHE_VERSION}:{SEM_VERSION}',
                        'question_hash':question_digest(record)}
                saved=deepcopy(indexed[q['id']]);saved.pop('run_id')
                require('latency_s' in actual and 'latency_s' in saved,'native solve latency field missing')
                del actual['latency_s'];del saved['latency_s']
                require(canonical(actual)==canonical(saved),'deterministic native record differs: '+q['id'])
                receipt['records_matched']+=1
            client.assert_consumed()
            receipt['consumed_calls']=client.consumed
            receipt['imported_source_sha256']=native.digest(native.source_imports(source))
            require(counts['network_calls']==0,'network attempted during replay')
            receipt['status']='COMPLETE'
    except BaseException as error:
        receipt['error']=f'{type(error).__name__}: {error}'
    finally:
        if client is not None:
            receipt['consumed_calls']=client.consumed
        if counts is not None:
            receipt['network_calls']=counts['network_calls']
        if native is not None and before is not None:
            try:
                after=normalized_snapshot(native.snapshot(source,split,prepared,helpers),source)
                unchanged=after==before and run_before is not None and all(native.sha(run_root/n)==h for n,h in run_before.items())
                receipt['inputs_unchanged']=unchanged
                require(unchanged,'protected inputs or native audit changed during replay')
            except BaseException as error:
                receipt.update(status='FAILED',error=f'{type(error).__name__}: {error}')
        if receipt['network_calls']:
            receipt['status']='FAILED'
        (out/'REPLAY.json').write_text(canonical(receipt)+'\n')
    return receipt


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('source','split','prepared','run','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--helper-dir',type=Path,default=HERE.parent/'v45-model-rerank-public-20261115/support')
    result=run(parser.parse_args(argv))
    print(canonical(result))
    return 0 if result['status']=='COMPLETE' else 1


if __name__=='__main__':
    sys.exit(main())
