"""Only fictional metadata/source bytes; no preparation, imports, DB or model."""
import importlib.util
import json
from pathlib import Path
import pytest
HERE=Path(__file__).parent

def module():
 s=importlib.util.spec_from_file_location('v61_fake_worker',HERE/'worker.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def fixture(tmp_path):
 m=module();m.BASE=tmp_path/'control';m.BASE.mkdir();(m.BASE/'proofs').mkdir();root=tmp_path/'source';root.mkdir()
 def save(path,value):path.write_text(json.dumps(value));return m.sha(path)
 source={}
 for i in range(59):
  p=root/'src'/f'fictional_{i}.py';p.parent.mkdir(exist_ok=True);p.write_text(f'fictional = {i}\n');source[p.relative_to(root).as_posix()]=m.sha(p)
 freeze=root/'freeze.json';freeze_sha=save(freeze,source)
 m.EXPECTED59=save(m.BASE/'proofs/SOURCE_EXPECTED59.json',source)
 m.DEPENDENCIES=save(m.BASE/'proofs/PREPARATION_DEPENDENCIES.json',dict(list(source.items())[:27]))
 archive=tmp_path/'source.tar.gz';archive.write_bytes(b'fictional source archive')
 config=tmp_path/'config.json';m.CONFIG=save(config,{'fictional':True})
 full=tmp_path/'FULL_GATE.json';full_value=dict(status='PASS_NATIVE_FULL_CPU_GATE',candidate_name='V61',source_freeze_sha256=freeze_sha,returncode=0,native_duckdb_version='1.5.4',failures=0,errors=0,source_before_after_unchanged=True)
 save(full,full_value)
 binding=m.BASE/'BINDING.json';value=dict(status='ACTUAL_V61_COLD_BINDING_AFTER_NATIVE_FULL_GATE',source_commit='f2f12c2914129ff405a73e59c1b349904aa7429e',cache_version=8,semantic_version=38,model_calls=0,source_root=str(root),source_freeze_path=str(freeze),source_freeze_sha256=freeze_sha,archive_path=str(archive),archive_sha256=m.sha(archive),full_gate_path=str(full),full_gate_sha256=m.sha(full),config_path=str(config))
 m.BINDING=save(binding,value)
 return m,value,full_value,save

def test_complete_fictional_proof_chain_and_source_before_after(tmp_path):
 m,b,full,save=fixture(tmp_path);source,*rest=m.bind_proofs();assert len(source)==59 and len(rest[-2])==27
 next((m.ROOT/'src').iterdir()).write_text('changed')
 with pytest.raises(RuntimeError,match='source bytes'):m.bind_proofs()

@pytest.mark.parametrize('field,bad',[('status','PENDING'),('returncode',1),('returncode',True),('candidate_name','V60'),('source_before_after_unchanged',False),('native_duckdb_version','2.0.0')])
def test_actual_binding_cannot_turn_failed_or_pending_full_gate_into_ready(tmp_path,field,bad):
 m,b,full,save=fixture(tmp_path);full[field]=bad;b['full_gate_sha256']=save(Path(b['full_gate_path']),full);m.BINDING=save(m.BASE/'BINDING.json',b)
 with pytest.raises(RuntimeError,match='native full gate'):m.bind_proofs()

@pytest.mark.parametrize('version',[36,37])
def test_old_preparation_binding_never_accepted(tmp_path,version):
 m,b,_,save=fixture(tmp_path);b['semantic_version']=version;m.BINDING=save(m.BASE/'BINDING.json',b)
 with pytest.raises(RuntimeError,match='native full gate'):m.bind_proofs()

def test_body_free_source_report_only_projects_counts_and_closed_capabilities(tmp_path):
 m=module();(tmp_path/'db').mkdir();(tmp_path/'sem').mkdir();biz='fictional'
 raw={'tables':[{'name':'sales','rows':17},{'name':'calendar','rows':99}],'source_identities':[{'label':'PRIVATE_VALUE'}],'unmatched_declared_sources':['PRIVATE_VALUE']}
 sem={'version':38,'status':'ok','roles':{'PRIVATE_VALUE':{'PRIVATE_VALUE':'quantity','other':'item'}},'checks':[{'passed':True,'detail':'PRIVATE_VALUE'},{'passed':False}],'profile':{'capabilities':{'delivery_quantity':{'status':'available','rows':17,'valid_rows':15,'detail':'PRIVATE_VALUE','top_values':['PRIVATE_VALUE']}},'source_errors':[{'raw':'PRIVATE_VALUE'}],'metadata_conflicts':[],'item_aliases':{'PRIVATE_VALUE':'PRIVATE_VALUE'}}}
 for family,suffix,value in [('db','.meta.json',raw),('sem','.semantic.json',sem)]: (tmp_path/family/(biz+suffix)).write_text(json.dumps(value))
 before={p:p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()};r=m.source_report(tmp_path,[biz])[biz]
 assert r['raw_rows']==17 and r['raw_tables']==1 and r['role_counts']=={'quantity':1,'item':1}
 assert r['checks']==2 and r['passed_checks']==1 and r['capabilities']=={'delivery_quantity':{'status':'available','rows':17,'valid_rows':15}}
 assert 'PRIVATE_VALUE' not in json.dumps(r) and before=={p:p.read_bytes() for p in before}
 sem['version']=36;(tmp_path/'sem'/(biz+'.semantic.json')).write_text(json.dumps(sem))
 with pytest.raises(RuntimeError,match='SEM38'):m.source_report(tmp_path,[biz])
