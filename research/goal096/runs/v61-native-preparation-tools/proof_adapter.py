"""Read-only startup checks and value-free source report for cold SEM38 builds."""

def bind_proofs():
 global ROOT,FREEZE,ARCHIVE,FULL
 binding_path=BASE/'BINDING.json';require(sha(binding_path)==BINDING,'actual cold preparation binding pin');b=json.loads(binding_path.read_bytes())
 require(b['status']=='ACTUAL_V61_COLD_BINDING_AFTER_NATIVE_FULL_GATE' and b['source_commit']=='f2f12c2914129ff405a73e59c1b349904aa7429e'
  and b['cache_version']==8 and b['semantic_version']==38 and b['model_calls']==0,'native full gate before cold preparation')
 ROOT=Path(b['source_root']);FREEZE=b['source_freeze_sha256'];ARCHIVE=b['archive_sha256'];FULL=b['full_gate_sha256']
 freeze_path=Path(b['source_freeze_path']);require(sha(freeze_path)==FREEZE,'actual V61 source freeze')
 source=json.loads(freeze_path.read_bytes());expected_path=BASE/'proofs/SOURCE_EXPECTED59.json';require(sha(expected_path)==EXPECTED59,'reviewed exact V61 source59 proof')
 require(source==json.loads(expected_path.read_bytes()) and len(source)==59 and all(sha(ROOT/n)==pin for n,pin in source.items()),'exact reviewed V61 source bytes')
 actual={p.relative_to(ROOT).as_posix() for p in (ROOT/'src').rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc'}
 require(actual==set(source),'complete59 source inventory')
 full_path=Path(b['full_gate_path']);require(sha(full_path)==FULL,'actual native V61 full gate pin');full=json.loads(full_path.read_bytes())
 require(full['status']=='PASS_NATIVE_FULL_CPU_GATE' and full['candidate_name']=='V61' and full['source_freeze_sha256']==FREEZE
  and type(full['returncode']) is int and full['returncode']==0 and full['native_duckdb_version']=='1.5.4'
  and full['failures']==full['errors']==0 and full['source_before_after_unchanged'] is True,'native full gate before cold preparation')
 archive_path=Path(b['archive_path']);require(sha(archive_path)==ARCHIVE,'actual V61 source/archive pin')
 config_path=Path(b['config_path']);require(sha(config_path)==CONFIG,'unchanged public config')
 deps_path=BASE/'proofs/PREPARATION_DEPENDENCIES.json';require(sha(deps_path)==DEPENDENCIES,'reviewed new27 dependencies')
 deps=json.loads(deps_path.read_bytes());require(len(deps)==27 and all(source[n]==pin for n,pin in deps.items()),'new preparation dependency closure')
 return source,freeze_path,full_path,archive_path,deps_path,deps,{binding_path:BINDING,expected_path:EXPECTED59,config_path:CONFIG}

def source_report(work,businesses):
 report={}
 for business in businesses:
  raw=json.loads((work/'db'/(business+'.meta.json')).read_bytes());sem=json.loads((work/'sem'/(business+'.semantic.json')).read_bytes())
  require(sem['version']==38 and sem['status']=='ok','fresh successful SEM38 profile required')
  roles={}
  for table in sem['roles'].values():
   for role in table.values():roles[role]=roles.get(role,0)+1
  tables=[t for t in raw['tables'] if t['name']!='calendar'];profile=sem['profile'];capabilities={}
  for name,value in profile.get('capabilities',{}).items():
   capabilities[name]={'status':value.get('status')}
   for key in ('rows','valid_rows'):
    if type(value.get(key)) is int:capabilities[name][key]=value[key]
  report[business]=dict(raw_tables=len(tables),raw_rows=sum(t['rows'] for t in tables),source_identities=len(raw.get('source_identities',[])),unmatched_declared_sources=len(raw.get('unmatched_declared_sources',[])),semantic_version=38,semantic_status=sem['status'],checks=len(sem['checks']),passed_checks=sum(c['passed'] is True for c in sem['checks']),role_counts=roles,capabilities=capabilities,source_errors=len(profile.get('source_errors',[])),metadata_conflicts=len(profile.get('metadata_conflicts',[])))
 return report
