"""Pure fake controls, including actual inherited accumulation code; no torch/model load."""
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import py_compile
import sys
import tarfile
import tempfile
import types
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('worker',HERE/'worker.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)


def baseline_fixture(base):
    def write(name,value):
        p=base/name;p.write_text(json.dumps(value));return dict(path=str(p),sha256=m.sha(p))
    records=base/'records.jsonl';records.write_text(''.join(json.dumps({'id':f'fictional-{i}'})+'\n' for i in range(394)))
    run=write('RUN.json',dict(run_id='fictional-run',identity=dict(source_freeze_sha256='20d5393ae6f9fc8fa2b61f770abecd043dda36edf44a48e4ebeee2b217f26f8c',config_sha256='9ee86dbaefe04aa7e8cc28765182afb18a6ad66e7b859564d7423c708a22479c',view_sha256='7ecbff0d1ceedf26ac76414a5b186eca5d9a8fad1211f5e3ef0519ec829e2d68')))
    result=write('RESULT.json',dict(status='TERMINAL_VAL394_BASE_INFERENCE',run_id='fictional-run',completed=394,selected=394,protected_closure={'unchanged':True},records_sha256=m.sha(records)))
    controller=write('terminal.json',dict(status='PASS',returncode=0,result_sha256=result['sha256'],unchanged=True))
    archive=base/'baseline.tar.gz'
    with tarfile.open(archive,'w:gz') as tar:
        for p in (records,Path(run['path']),Path(result['path']),Path(controller['path'])):tar.add(p,arcname=p.name)
    hf=write('HF.json',dict(status='uploaded_and_download_verified',private=True,all_files_redownloaded_and_sha256_verified=True,revision='fictional-revision',files={'baseline.tar.gz':{'sha256':m.sha(archive)}}))
    return dict(run=run,result=result,controller=controller,hf_receipt=hf,archive=dict(path=str(archive),sha256=m.sha(archive),hf_member='baseline.tar.gz',members=dict(run='RUN.json',result='RESULT.json',controller='terminal.json',records='records.jsonl')))


class Controls(unittest.TestCase):
    def test_default_no_controls_cannot_create_output_or_import_torch(self):
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)/'fresh';a=m.parse(['--output',str(out),'--raw-data-sha256',m.sha(HERE/'raw_data.py')])
            self.assertEqual(a.mode,'preflight')
            with self.assertRaisesRegex(ValueError,'actual runtime controls'):m.run(a)
            self.assertFalse(out.exists());self.assertNotIn('torch',sys.modules)
    def test_pinned_source_loader_does_not_execute_matching_timestamp_stale_pyc(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'fixture.py';p.write_text("VALUE='evil'\n");stat=p.stat();py_compile.compile(str(p),doraise=True)
            p.write_text("VALUE='good'\n");os.utime(p,ns=(stat.st_atime_ns,stat.st_mtime_ns))
            self.assertEqual(m.load('fictional_loader',p,m.sha(p)).VALUE,'good')
    def test_baseline_durable_bytes_and_source_identity_both_bound(self):
        with tempfile.TemporaryDirectory() as t:
            gate=baseline_fixture(Path(t));self.assertEqual(m.check_baseline(gate)['completed'],394)
            p=Path(gate['run']['path']);d=json.loads(p.read_bytes());d['identity']['source_freeze_sha256']='wrong';p.write_text(json.dumps(d));gate['run']['sha256']=m.sha(p)
            with self.assertRaises(ValueError):m.check_baseline(gate)
    def test_missing_or_stale_gpu_preflight_cannot_enable_training(self):
        good=dict(status='RAW25_GPU_PREFLIGHT_PASS',experiment_id='fictional',runtime={},gpu_uuid='fictional',optimizer_steps=0,tested_teacher_ids=['a','b'],frozen_inputs_unchanged=True,finite_loss=True,nonzero_adapter_gradients=True,base_gradients=False,peak_allocated_bytes=1,peak_reserved_bytes=1)
        m.preflight_gate(good,'fictional',{},'fictional',['a','b'])
        for key,value in [('optimizer_steps',1),('finite_loss',False),('tested_teacher_ids',['a']),('gpu_uuid','other')]:
            with self.subTest(key=key),self.assertRaises(ValueError):m.preflight_gate(good|{key:value},'fictional',{},'fictional',['a','b'])
    def test_inherited_25_example_accumulation_normalizes_last_one_by_actual_group(self):
        runner=m.legacy().primitives();parameter=types.SimpleNamespace(requires_grad=True,grad=0)
        model=types.SimpleNamespace(train=lambda:None,named_parameters=lambda:[('x.lora_A.weight',parameter)])
        gradients=[]
        class Loss(float):
            def __truediv__(self,n):return Loss(float(self)/n)
            def backward(self):parameter.grad+=float(self)
            def item(self):return float(self)
        optimizer=types.SimpleNamespace(zero_grad=lambda **kw:setattr(parameter,'grad',0),step=lambda:gradients.append(parameter.grad))
        runner.masked_loss=lambda model,row:Loss(1);runner.check_gradients=lambda model:None
        with patch.dict(sys.modules,{'torch':types.SimpleNamespace(isfinite=math.isfinite)}):
            result=runner.train_epoch(model,optimizer,[{'split':'train'} for _ in range(25)],accumulation=8,seed=20261111,clip=None)
        self.assertEqual(result['group_sizes'],[8,8,8,1]);self.assertEqual(gradients,[1,1,1,1])


if __name__=='__main__':unittest.main()
