"""Fictional controls only; no actual reference, prediction or question bodies."""
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import tarfile
import unittest

HERE=Path(__file__).resolve().parent


def module():
    path=HERE/'score_pair.py';assert path.exists(),'paired offline scorer is missing'
    spec=importlib.util.spec_from_file_location('paired_score',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


class Controls(unittest.TestCase):
    def test_relocated_actual_proofs_reuse_reviewed_checks_and_keep_native_values(self):
        m=module();d=m.load(HERE.parent/'clean-dev-val394-paired-tools/derive.py',m.DERIVER,'fictional_deriver')
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);adapter=root/'adapter';adapter.mkdir();native='/marimo/fictional/adapter'
            mapping={native:str(adapter)}
            identity=dict(model_revision=d.REVISION,worker_sha256='dec809b083954f3ea6a9a6f0a17d0457fd58bd11020298c9edeb3cadbc9a5a8d',raw_data_sha256='7647de0de37d084603b4c6b6e66714925653f6926a3feee46c70c87ccf279067',source_freeze_sha256=m.COMMON['source_freeze_sha256'],train_sha256='15506bc4c490cf63a61556f314cdcd727c01134b94ecb38b02f8f0077c6a2f25',manifest_sha256='fef55ba4724fcb10afbceaa64d4ccac72afecb05acd93141c96210af4d2eaf6a')
            (adapter/'adapter_model.safetensors').write_bytes(b'fictional weight bytes')
            (adapter/'adapter_identity.json').write_text(json.dumps(dict(identity=identity,metrics=dict(completed_groups=4),files={'adapter_model.safetensors':m.sha(adapter/'adapter_model.safetensors')})))
            for name in ('adapter_model.safetensors','adapter_identity.json'):mapping[native+'/'+name]=str(adapter/name)
            b=dict(status='ACTUAL_PAIR_BINDING',pair_root='/marimo/goal096-clean-dev-val394-pair-v1',base_alias='fictional-base',adapter_alias='fictional-adapter',service_pid=777,service_start_ticks=888,adapter_root=native)
            argv=['/marimo/zaic26-evaluation-venv/bin/python','serve',d.MODEL,'--served-model-name',b['base_alias'],'--revision',d.REVISION,'--tokenizer-revision',d.REVISION,'--port','8000','--max-model-len','32768','--max-num-seqs','48','--reasoning-parser','gemma4','--dtype','bfloat16','--max-loras','1','--max-lora-rank','8','--lora-dtype','bfloat16','--enable-prefix-caching','--enable-lora','--lora-modules',json.dumps(dict(name=b['adapter_alias'],path=native,base_model_name=b['base_alias']))]
            values={'service_receipt':dict(pid=777,pgid=777,start_ticks=888,argv=argv),'runtime_receipt':dict(python_prefix='/marimo/zaic26-evaluation-venv',packages=dict(torch='2.14.0',transformers='5.20.2',vllm='0.33.0',openai='3.49.0',duckdb='1.5.4')),'model_cards_receipt':dict(data=[dict(id=b['base_alias'],root=d.MODEL,parent=None),dict(id=b['adapter_alias'],root=native,parent=b['base_alias'])]),'training_complete':dict(status='RAW25_ONE_EPOCH_COMPLETE_QUALITY_UNMEASURED',optimizer_steps_total=4,optimizer_steps_this_invocation=4,completed_teacher_ids=['fictional-'+str(i) for i in range(25)],frozen_inputs_unchanged=True,identity=identity),'checkpoint_receipt':dict(next_group=4,identity=identity,files={n:m.sha(adapter/Path(n).name) for n in ['adapter/adapter_identity.json','adapter/adapter_model.safetensors']})}
            keys={'service_receipt':'service_sha256','runtime_receipt':'runtime_sha256','model_cards_receipt':'model_cards_sha256','training_complete':'training_complete_sha256','checkpoint_receipt':'checkpoint_sha256'}
            for name,value in values.items():
                path=root/(name+'.json');path.write_text(json.dumps(value));key='/marimo/fictional/'+path.name;mapping[key]=str(path);b[name]=key;b[keys[name]]=m.sha(path)
            proof=dict(status='PINNED_BASE_AND_FINAL_ADAPTER_VERIFIED_BEFORE_SHARED_SERVICE',model_files={n:dict(sha256=p,bytes=23919549408 if n=='model.safetensors' else 1) for n,p in m.MODEL_FILES.items()},checkpoint_sha256=b['checkpoint_sha256'],training_complete_sha256=b['training_complete_sha256'],identity=identity,adapter_files={name:m.sha(adapter/name) for name in ('adapter_identity.json','adapter_model.safetensors')})
            pp=root/'MODEL_AND_ADAPTER_BEFORE_SERVICE.json';pp.write_text(json.dumps(proof));mapping['/marimo/fictional/'+pp.name]=str(pp)
            values['service_receipt']['model_and_adapter_proof_sha256']=m.sha(pp)
            sp=root/'service_receipt.json';sp.write_text(json.dumps(values['service_receipt']));b['service_sha256']=m.sha(sp)
            binding=root/'BINDING.json';binding.write_text(json.dumps(b));mapfile=root/'MAP.json';mapfile.write_text(json.dumps(mapping))
            service=dict(pid=777,pgid=777,start_ticks=888,receipt_sha256=b['service_sha256'],argv_sha256=m.hashlib.sha256(('\0'.join(argv)+'\0').encode()).hexdigest())
            metas={arm:dict(binding_sha256=m.sha(binding),run={'identity':{'model_alias':b[arm+'_alias']}},service=service) for arm in ('base','adapter')}
            args=(binding,m.sha(binding),mapfile,m.sha(mapfile),metas,HERE.parent/'clean-dev-val394-paired-tools/derive.py',HERE.parent/'clean-dev-val394-tools')
            original,_,_,protected=m.pair_proofs(*args);self.assertEqual(original,b);self.assertIn(adapter/'adapter_model.safetensors',protected)
            self.assertIn(pp,protected)
            pp.write_text(json.dumps(proof|dict(checkpoint_sha256='wrong')))
            with self.assertRaises(ValueError):m.pair_proofs(*args)
            pp.write_text(json.dumps(proof))
            (adapter/'adapter_model.safetensors').write_bytes(b'changed')
            with self.assertRaises(ValueError):m.pair_proofs(*args)

    def test_original_pair_binding_and_proof_relocation_fail_closed(self):
        m=module();self.assertTrue(hasattr(m,'pair_proofs'),'pair proof verifier is missing')
        # No real proof file or adapter is opened by this ordering control.
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);binding=root/'BINDING.json';binding.write_text('{"status":"PENDING"}')
            mapping=root/'MAP.json';mapping.write_text('{}')
            with self.assertRaises(ValueError):m.pair_proofs(binding,m.sha(binding),mapping,m.sha(mapping),{},root/'derive.py',root)

    def test_all_metadata_must_belong_to_reopened_archive(self):
        m=module()
        with self.assertRaisesRegex(ValueError,'critical metadata'):
            m.required_members({'member_pins':{'out/inference/records.jsonl':{}}})
        m.required_members({'member_pins':dict.fromkeys(m.CRITICAL_MEMBERS,{})})

    def test_protected_source_scope_is_verified_not_just_a_claimed_boolean(self):
        m=module();v=dict(unchanged=True,before_sha256='a'*64,after_sha256='a'*64,protected_files=522,source_origins_verified=True,blocked_API_attempts=[],question_payloads_decoded=394,training_question_payloads_decoded=0,reference_payloads_decoded=0,SDK_max_retries=2)
        m.protected_closure(v,True)
        for key,value in [('after_sha256','b'*64),('protected_files',521),('source_origins_verified',False),('blocked_API_attempts',['forbidden']),('question_payloads_decoded',393),('training_question_payloads_decoded',1),('reference_payloads_decoded',1),('SDK_max_retries',0)]:
            with self.subTest(key=key),self.assertRaises(ValueError):m.protected_closure(v|{key:value},True)

    def test_actual_child_launch_and_output_receipts_must_join(self):
        m=module()
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);control=root/'control/inference';control.mkdir(parents=True);out=root/'out/inference';out.mkdir(parents=True)
            (out/'RESULT.json').write_text('{}');(control/'stdout').write_bytes(b'');(control/'stderr').write_bytes(b'')
            launch=dict(pid=731,pgid=731,start_ticks=777,parent=dict(pid=730,pgid=729,start_ticks=776),argv=['python','-B','-I','/marimo/pair/infer.py','--mode','inference','--runtime-sha256','r'*64],service_before={'pid':55})
            dispatch=dict(mode='inference',argv=launch['argv'],retry_permitted=False,pins_sha256='p'*64,preflight_sha256='f'*64)
            for name,value in [('launch.json',launch),('DISPATCH.json',dispatch)]:(control/name).write_text(json.dumps(value))
            terminal=dict(status='PASS',mode='inference',returncode=0,actual_process=launch,timed_out=False,pins_sha256='p'*64,unchanged=True,result_sha256=m.sha(out/'RESULT.json'),stdout_sha256=m.sha(control/'stdout'),stderr_sha256=m.sha(control/'stderr'),service_before={'pid':55},service_after={'pid':55})
            m.process_closure(root,'inference',terminal,'p'*64,'r'*64,launch,'f'*64)
            for key,value in [('actual_process',launch|{'pid':732}),('returncode',True),('timed_out',True),('stdout_sha256','wrong'),('mode','preflight')]:
                with self.subTest(key=key),self.assertRaises(ValueError):m.process_closure(root,'inference',terminal|{key:value},'p'*64,'r'*64,launch,'f'*64)

    def test_initial_request_parity_is_recomputed_from_frozen_metadata(self):
        import copy,zlib
        m=module();driver=m.load(HERE.parent/'clean-dev-val394-tools/infer.py',m.DRIVER,'fictional_parent_infer')
        captured=dict(id='fictional',request_sha256='a'*64,request_file='fictional.json',attempt=dict(message_hash='b'*64,schema_hash='c'*64,thinking=True,requested_max_tokens=4096,temperature=.6,output_mode='json_schema'))
        attempt=captured['attempt']|dict(mode='initial',attempt_index=0,sample_index=0,seed=zlib.crc32(b'fictional|0'))
        row=dict(id='fictional',status='agree',samples=[dict(i=0,attempts=[attempt])]);row['initial_request_parity']=driver.initial_parity(row,captured)
        m.initial_requests([row],{'fictional':captured},driver)
        for key,value in [('message_hash','drift'),('schema_hash','drift'),('seed',8),('temperature',.7)]:
            bad=copy.deepcopy(row);bad['samples'][0]['attempts'][0][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):m.initial_requests([bad],{'fictional':captured},driver)
        bad=copy.deepcopy(row);bad['initial_request_parity']['matched']=False
        with self.assertRaises(ValueError):m.initial_requests([bad],{'fictional':captured},driver)
        error=dict(id='fictional',status='inference_error',samples=[],prediction=None)
        self.assertEqual(m.initial_requests([error],{'fictional':captured},driver)['inference_errors_without_saved_initials'],1)
        source=dict(id='fictional',status='source_plan',samples=[]);source['initial_request_parity']=driver.initial_parity(source,captured)
        self.assertEqual(m.initial_requests([source],{'fictional':captured},driver)['source_paths_no_generation'],1)

    def test_dynamic_archive_count_and_extracted_member_tampering(self):
        m=module()
        with tempfile.TemporaryDirectory() as t:
            folder=Path(t);root=folder/'actual';root.mkdir();expected={}
            for name in ('out/inference/RUN.json','out/inference/records.jsonl','source/MANIFEST.json'):
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'fictional member')
                expected[name]=dict(bytes=path.stat().st_size,sha256=m.sha(path))
            archive=folder/'val394-complete-prefix.tar.gz'
            with tarfile.open(archive,'w:gz') as tar:
                for name in expected:tar.add(root/name,arcname=name)
            checkpoint=folder/'CHECKPOINT.json';checkpoint.write_text(json.dumps(dict(final_processes_ended=True,final_journal_complete=True,inference_controller_PASS=True,completed=394,selected_denominator=394,pending=0,unfinished_tail_bytes_excluded=0,member_pins=expected)))
            artifact=folder/'ARTIFACT_MANIFEST.json';artifact.write_text('{}')
            proof=dict(status='PASS_PRIVATE_FORCE_DOWNLOAD_AND_SAFE_REGULAR_MEMBER_CLOSURE',repo_private=True,completed=394,selected_denominator=394,partial_tail_bytes=0,regular_members=3,files={p.name:dict(bytes=p.stat().st_size,sha256=m.sha(p)) for p in (archive,checkpoint,artifact)})
            path=folder/'ROOT_DOWNLOAD_VERIFICATION.json';path.write_text(json.dumps(proof));_,protected=m.verified_download(root,path,m.sha(path));self.assertEqual(len(protected),7)
            (root/'out/inference/records.jsonl').write_bytes(b'drift')
            with self.assertRaises(ValueError):m.verified_download(root,path,m.sha(path))
            proof['files'].pop('CHECKPOINT.json');path.write_text(json.dumps(proof))
            with self.assertRaisesRegex(ValueError,'critical downloaded'):m.verified_download(root,path,m.sha(path))
    def test_unchanged_official_metric_is_used_without_numeric_string_repair(self):
        m=module();e=m.load(HERE.parents[1]/'candidate-v56-grounding/src/evaluator.py',m.EVALUATOR,'fictional_official')
        ref=dict(type='number',answer=4)
        self.assertEqual([e.score_single_prediction(p,ref) for p in (dict(type='number',answer=4),dict(type='number',answer='4'),None)],[1,-1,0])

    def test_scoring_output_cannot_add_files_under_frozen_helper_or_reference_directory(self):
        m=module()
        self.assertTrue(hasattr(m,'output_guard'),'protected output guard is missing')
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);source=root/'source';source.mkdir();file=source/'evaluator.py';file.write_text('fictional')
            with self.assertRaises(ValueError):m.output_guard(source/'new-score',[file])
            m.output_guard(root/'separate-score',[file])

    def test_all_nine_grade_transitions_and_full_denominator(self):
        m=module();pairs=[(a,b) for a in (1,-1,0) for b in (1,-1,0)]+[(1,1)]*385
        base={f'fictional-{i}':dict(business_id='fictional-'+str(i%4),grade=a) for i,(a,b) in enumerate(pairs)}
        adapter={f'fictional-{i}':dict(business_id='fictional-'+str(i%4),grade=b) for i,(a,b) in enumerate(pairs)}
        report=m.summarize(base,adapter)
        self.assertEqual(report['base'],dict(n=394,correct=388,wrong=3,abstain=3,PA=385/394))
        self.assertEqual(len(report['transitions']),9);self.assertEqual(sum(report['transitions'].values()),394)
        self.assertEqual(report['transitions']['C->C'],386);self.assertEqual(len(report['changed']),6)
        self.assertEqual(report['delta_PA'],0);self.assertEqual(len(report['by_business']),4)
        self.assertEqual(sum(x['base']['n'] for x in report['by_business'].values()),394)
    def test_missing_ids_business_mismatch_or_invalid_grade_is_not_dropped(self):
        m=module();base={str(i):dict(business_id='fictional',grade=1) for i in range(394)}
        for fault in ('missing','business','bool'):
            other={k:dict(v) for k,v in base.items()}
            if fault=='missing':other.pop('0')
            if fault=='business':other['0']['business_id']='other'
            if fault=='bool':other['0']['grade']=True
            with self.subTest(fault=fault),self.assertRaises(ValueError):m.summarize(base,other)
    def test_scoped_reader_never_decodes_unselected_reference_values(self):
        m=module();sp=m.load(HERE.parent/'clean-dev-raw-teacher-pilot/json_spans.py',m.SPANS,'fictional_spans')
        wanted={f'fictional-{i}' for i in range(394)}
        lines=[json.dumps(dict(id=q,type='number',answer=1))+'\n' for q in sorted(wanted)]
        lines+=['{"id":"outside-'+str(i)+'","answer":INVALID_UNSELECTED_VALUE}\n' for i in range(2606)]
        labels,scope=m.scoped_labels(lines,wanted,sp)
        self.assertEqual(set(labels),wanted);self.assertEqual(scope,dict(reference_headers=3000,selected_reference_bodies=394,outside_validation_reference_bodies=0))
        with self.assertRaises(ValueError):m.scoped_labels(lines[1:],wanted,sp)
    def test_common_inputs_and_fresh_distinct_arms_required(self):
        m=module();identity=dict(m.COMMON,arm='base',model_alias='fictional-base',runtime_sha256='a'*64,driver_sha256='b'*64)
        base=dict(run=dict(run_id='1'*64,identity=identity),service={'pid':77},binding_sha256='c'*64)
        adapter=dict(run=dict(run_id='2'*64,identity=identity|dict(arm='adapter',model_alias='fictional-adapter',runtime_sha256='d'*64,driver_sha256='e'*64)),service={'pid':77},binding_sha256='c'*64)
        m.pair_identity(base,adapter)
        for key in ('source_freeze_sha256','config_sha256','view_sha256','questions_sha256','arm','model_alias'):
            changed=dict(adapter,run=dict(adapter['run'],identity=adapter['run']['identity']|{key:identity[key] if key in ('arm','model_alias') else 'wrong'}))
            with self.subTest(key=key),self.assertRaises(ValueError):m.pair_identity(base,changed)
        with self.assertRaises(ValueError):m.pair_identity(base,adapter|dict(service={'pid':78}))
    def test_historical_terminal_marker_and_partial_download_fail_closed(self):
        m=module();valid=dict(status='PASS_PRIVATE_FORCE_DOWNLOAD_AND_SAFE_REGULAR_MEMBER_CLOSURE',repo_private=True,completed=394,selected_denominator=394,partial_tail_bytes=0,regular_members=27)
        m.download_metadata(valid)
        for key,value in [('repo_private',False),('completed',393),('partial_tail_bytes',1),('regular_members',0),('status','pending')]:
            with self.subTest(key=key),self.assertRaises(ValueError):m.download_metadata(valid|{key:value})


if __name__=='__main__':unittest.main()
