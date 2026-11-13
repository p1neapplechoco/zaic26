"""Fictional V61 backup identities; no real run, data, API or upload."""
import ast,hashlib,importlib.util,json
from pathlib import Path
import pytest
HERE=Path(__file__).parent
def module(name):
 p=HERE/(name+'.py')
 if not p.exists():p=HERE.parent/'v60-public-backup-tools'/(name+'.py')
 s=importlib.util.spec_from_file_location('fake_v61_backup_'+name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def fixture(m,tmp):
 meta={n:str(tmp/'inputs'/n) for n in m.META};Path(meta['BINDING.json']).parent.mkdir()
 run=tmp/'run';b=dict(source_experiment='V61',source_freeze_sha256=getattr(m,'SOURCE','348a56667a97d727a4df4a409350aa5e21ac2c1f8d3b338e8c5df10ebf2bce7d'),source_root=str(tmp/'source'),split=str(tmp/'raw'),work=str(tmp/'cache'),out=str(run),preparation_sha256='b'*64,service_sha256='c'*64)
 Path(meta['BINDING.json']).write_text(json.dumps(b));imm={n:'a'*64 for n in m.META|{'records.run.json','frozen-artifacts.before.json','runtime-before.json'}}
 imm.update({'BINDING.json':m.sha(Path(meta['BINDING.json']).read_bytes()),'candidate-config.json':m.CONFIG,'questions.jsonl':m.QUESTIONS,'examples.jsonl':m.CORPUS,'train_guard.py':m.GUARD,'source-freeze.json':b['source_freeze_sha256'],'PREPARATION.json':b['preparation_sha256'],'SHARED_SERVICE.json':b['service_sha256']})
 p=dict(status='BOUND_PUBLIC1000_PROGRESS_IDENTITY',source_experiment='V61',expected_questions=1000,selected_model=m.MODEL,pid=77,pgid=77,start_ticks=88,argv=['fake'],run_id='d'*64,metadata=meta,immutable=imm,run=str(run),source_root=b['source_root'],split=b['split'],work=b['work'],snapshot_root=str(tmp/'snap'),control_root=str(tmp/'control'),guard_path=meta['train_guard.py'],runner_path=meta['full_public.py'],gate_path=meta['entry.py'],private_prefix='experiments/goal096/fake/'+'d'*64)
 return p,b
def test_configure_consumes_actual_newcold_service_pins(tmp_path):
 m=module('core');p,b=fixture(m,tmp_path);m.configure(p)
 assert m.PREPARATION=='b'*64 and m.SERVICE=='c'*64 and m.FREEZE==m.SOURCE
 assert 'PREPARATION_COMPATIBILITY.json' not in m.META and 'PREPARATION_DEPENDENCIES.json' in m.META
 assert 'MODEL_AND_ADAPTER_BEFORE_SERVICE.json' not in m.META and 'MODEL_BEFORE_SERVICE.json' in m.META
@pytest.mark.parametrize('change',[{'source_experiment':'V60'},{'status':'PENDING'},{'source_root':'/wrong'}])
def test_wrong_old_or_pending_binding_is_refused_before_outputs(tmp_path,change):
 m=module('core');p,b=fixture(m,tmp_path);p.update(change)
 with pytest.raises(ValueError):m.configure(p)
 assert not Path(p['snapshot_root']).exists() and not Path(p['control_root']).exists()
def test_archive_capture_and_terminal_tail_AST_are_unchanged():
 p=HERE.parent/'v60-public-backup-tools/core.py';q=HERE/'core.py';assert q.exists(),'V61 core missing'
 a={n.name:n for n in ast.parse(p.read_bytes()).body if isinstance(n,ast.FunctionDef)};b={n.name:n for n in ast.parse(q.read_bytes()).body if isinstance(n,ast.FunctionDef)}
 for name in ['require','sha','canonical','no_links','bounded_read','complete_prefix','rows','observe_process','load_guards','official_questions','stable_prefix','capture','verify_archive']:assert ast.dump(a[name])==ast.dump(b[name]),name
 def tail(n):
  i=next(i for i,x in enumerate(n.body) if isinstance(x,ast.Assign) and any(isinstance(z,ast.Name) and z.id=='history' for t in x.targets for z in ast.walk(t)))
  return ast.dump(ast.Module(body=n.body[i:],type_ignores=[]))
 assert tail(a['validate'])==tail(b['validate'])
def test_watch_uploader_and_cadence_remain_byte_exact():
 for n in ['watch.py','hf_upload_essentials.py']:
  assert (HERE/n).exists(),'V61 copy missing'
  assert (HERE/n).read_bytes()==(HERE.parent/'v60-public-backup-tools'/n).read_bytes()
def test_core_derivation_reproduces_delivered_source():
 m=module('derive');assert m.core(HERE.parent/'v60-public-backup-tools/core.py')==(HERE/'core.py').read_text()
