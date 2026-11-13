"""Bind fresh V61 preparation/service identity; preserve archive/journal code."""
import ast,hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent;NATIVE=HERE.parent/'v61-public-native-tools'
PARENT='9b6c9d41fbc70b0cbe7b7451b4b4befc9d161a919affa635e86bc37557521bc9'
def change(text,old,new,count=1):
 if text.count(old)!=count:raise ValueError('pinned backup derivation span '+old)
 return text.replace(old,new)
def core(parent):
 raw=Path(parent).read_bytes()
 if hashlib.sha256(raw).hexdigest()!=PARENT:raise ValueError('reviewed backup parent differs')
 text=raw.decode();g=hashlib.sha256((NATIVE/'train_guard.py').read_bytes()).hexdigest()
 text=change(text,"GUARD='37771a8566bade4910d1964a6aebc624c37521c0bf41bc6e6e255f4525d4fc67'",f'GUARD={g!r}')
 text=change(text,"PREPARATION='92b8449c007ce425e62c760e3b7a9440b44fa27b64407116ba9a1f5dbd841cc0'",'PREPARATION=None')
 text=change(text,"SERVICE='bef9822e35b5d099e53764026dffd231fa026c77db62527d3b06e71669b85031'","SERVICE=None\nSOURCE='348a56667a97d727a4df4a409350aa5e21ac2c1f8d3b338e8c5df10ebf2bce7d'\nCAPSULE='5dddd672fe9d3f5718e7591864b87d0499dec882ff8fa14d54e3a62b3ffe5be5'\nDEPENDENCIES='4e722d6c47f88a720ad067c2b88b79cc04d749cdfbad5438cd47225d778f4893'")
 native=(NATIVE/'entry.py').read_text();model=next(n for n in ast.parse(native).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='MODEL_FILES' for t in n.targets));text=change(text,'IDENTITY=RUN_ID=',ast.get_source_segment(native,model)+'\nIDENTITY=RUN_ID=')
 text=text.replace('PREPARATION_COMPATIBILITY.json','PREPARATION_DEPENDENCIES.json').replace('MODEL_AND_ADAPTER_BEFORE_SERVICE.json','MODEL_BEFORE_SERVICE.json')
 text=change(text,"pins.get('source_experiment') in {'V59','V60'}","pins.get('source_experiment')=='V61'")
 text=change(text,'global IDENTITY,RUN_ID,RUNNER,FREEZE,BINDING,GATE,MANIFEST,RUNTIME','global IDENTITY,RUN_ID,RUNNER,FREEZE,BINDING,GATE,MANIFEST,RUNTIME,PREPARATION,SERVICE')
 needle="binding=json.loads(binding_bytes);require(all(binding[field]==pins[key] for field,key in [('source_root','source_root'),('split','split'),('work','work'),('out','run')]),'executed binding roots before writable setup')"
 text=change(text,needle,needle+"\n require(binding['source_experiment']=='V61' and binding['source_freeze_sha256']==pins['immutable']['source-freeze.json']==SOURCE,'exact V61 binding source before writable setup')\n PREPARATION=binding['preparation_sha256'];SERVICE=binding['service_sha256']\n require(all(isinstance(v,str) and re.fullmatch('[0-9a-f]{64}',v) for v in [PREPARATION,SERVICE]),'actual fresh preparation/service pins')")
 text=change(text,"pf['semantic_version']==36","pf['semantic_version']==38")
 text=change(text,"prep=json.loads(payload['PREPARATION.json']);compat=", "check_model(json.loads(payload['MODEL_BEFORE_SERVICE.json']))\n prep=json.loads(payload['PREPARATION.json']);compat=")
 text=change(text,"prep=json.loads(payload['PREPARATION.json']);compat=json.loads(payload['PREPARATION_DEPENDENCIES.json']);full=json.loads(payload['FULL_GATE.json'])","prep=json.loads(payload['PREPARATION.json']);deps=json.loads(payload['PREPARATION_DEPENDENCIES.json']);full=json.loads(payload['FULL_GATE.json'])")
 old="require(compat['status']=='EXACT_27_PREPARATION_DEPENDENCY_COMPATIBILITY' and compat['candidate_source_freeze_sha256']==FREEZE and compat['preparation_sha256']==PREPARATION and compat['preparation_relabelled'] is False and compat['dependencies']==prep['preparation_dependencies'],'honest existing-context compatibility')"
 text=change(text,old,"require(sha(payload['PREPARATION_DEPENDENCIES.json'])==DEPENDENCIES,'reviewed new27 dependency bytes')\n check_preparation(FREEZE,prep['preparation_dependencies'],prep,deps,sha(payload['FULL_GATE.json']))")
 source=(NATIVE/'identity.py').read_text()
 for name in ['check_preparation','check_model']:
  node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name==name);text+='\n'+ast.get_source_segment(source,node)+'\n'
 ast.parse(text);return text
