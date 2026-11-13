"""Minimal pinned identity/SEM38 derivation; never runs inference or preparation."""
import ast,hashlib,json,re
from pathlib import Path
HERE=Path(__file__).resolve().parent
ENTRY='8943b1768b4ecd2de4a2750c52a861269193d5c236bb531d665e8c8de909b1ce'
DRIVER='0a8953b4bd5b3ef5ec0a7009c9dfe646191b46402b5d2766d523b7351e705a18'
GUARD='37771a8566bade4910d1964a6aebc624c37521c0bf41bc6e6e255f4525d4fc67'
READY='b2acd3fdf0728f2821b14d3f823140ddaef702efa5a715c09966e8536da31366'
SOURCE='348a56667a97d727a4df4a409350aa5e21ac2c1f8d3b338e8c5df10ebf2bce7d'
DEPS='4e722d6c47f88a720ad067c2b88b79cc04d749cdfbad5438cd47225d778f4893'
CAPSULE='5dddd672fe9d3f5718e7591864b87d0499dec882ff8fa14d54e3a62b3ffe5be5'
MODEL_EXPECTATIONS='06dbe2e11b785c8e5060685c57b3b1b19ad0d2f416cba5793316e3444f009f9c'
def change(text,old,new,count=1):
 if text.count(old)!=count:raise ValueError('pinned derivation span '+old)
 return text.replace(old,new)
def held(path,pin):
 b=Path(path).read_bytes()
 if hashlib.sha256(b).hexdigest()!=pin:raise ValueError('pinned parent changed')
 return b.decode()
def guard(parent):return change(held(parent,GUARD),"DATA_VERSION = '8:36'","DATA_VERSION = '8:38'")
def entry(parent):
 text=held(parent,ENTRY);guard_pin=hashlib.sha256(guard(HERE.parent/'v59-public-native-tools/train_guard.py').encode()).hexdigest()
 model=json.loads(held(HERE.parent/'clean-train25-gpu-tools/RESTORE_EXPECTATIONS.json',MODEL_EXPECTATIONS));assert model['model_revision']=='43c9d014b231474fa7212dbb48a762566c2b255d' and len(model['model_files_sha256'])==7
 text=change(text,"ACTIVE=None",'MODEL_FILES='+repr(model['model_files_sha256'])+'\nACTIVE=None')
 replacements=ast.parse((HERE/'identity.py').read_text());functions={n.name:ast.get_source_segment((HERE/'identity.py').read_text(),n) for n in replacements.body if isinstance(n,ast.FunctionDef)}
 original=ast.parse(held(parent,ENTRY))
 for n in original.body:
  name=n.name if isinstance(n,ast.FunctionDef) else None;target='check_preparation' if name=='check_compatibility' else name
  if target in functions:text=change(text,ast.get_source_segment(held(parent,ENTRY),n),functions[target])
 text+='\n'+functions['check_model']+'\n'
 text=change(text,"OLD_SOURCE='20d5393ae6f9fc8fa2b61f770abecd043dda36edf44a48e4ebeee2b217f26f8c'",f'SOURCE={SOURCE!r}\nCAPSULE={CAPSULE!r}\nDEPENDENCIES={DEPS!r}')
 text=change(text,"PREPARATION='92b8449c007ce425e62c760e3b7a9440b44fa27b64407116ba9a1f5dbd841cc0'",'PREPARATION=None')
 text=change(text,"SERVICE='bef9822e35b5d099e53764026dffd231fa026c77db62527d3b06e71669b85031'",'SERVICE=None')
 text=change(text,"REJECTED='goal096-raw25-4step'\n",'');text=change(text,f'GUARD={GUARD!r}',f'GUARD={guard_pin!r}')
 text=change(text,'len(cases)>=4010','len(cases)==4190')
 text=change(text,"check_service(service,value['model_response'],BOUND['adapter_root'])","check_service(service,value['model_response'])")
 text=change(text,'global ACTIVE,BOUND,FIXED,FREEZE,FULL_VERIFICATION','global ACTIVE,BOUND,FIXED,FREEZE,FULL_VERIFICATION,PREPARATION,SERVICE')
 text=change(text,"FREEZE=b['source_freeze_sha256'];FULL_VERIFICATION=b['full_gate_sha256']","FREEZE=b['source_freeze_sha256'];FULL_VERIFICATION=b['full_gate_sha256'];PREPARATION=b['preparation_sha256'];SERVICE=b['service_sha256']")
 text=text.replace('PREPARATION_COMPATIBILITY.json','PREPARATION_DEPENDENCIES.json').replace('MODEL_AND_ADAPTER_BEFORE_SERVICE.json','MODEL_BEFORE_SERVICE.json')
 text=change(text,"check_compatibility(b['source_freeze_sha256'],{n:sha(source/n) for n in p['preparation_dependencies']},p,read(proofs['PREPARATION_DEPENDENCIES.json']))","require(sha(proofs['PREPARATION_DEPENDENCIES.json'])==DEPENDENCIES,'reviewed V61 dependencies')\n check_preparation(b['source_freeze_sha256'],{n:sha(source/n) for n in p['preparation_dependencies']},p,read(proofs['PREPARATION_DEPENDENCIES.json']),FULL_VERIFICATION)")
 text=change(text,"check_service(service,read(proofs['MODEL_CARDS.json']),b['adapter_root'])","check_service(service,read(proofs['MODEL_CARDS.json']))")
 text=change(text,"service['model_and_adapter_proof_sha256']","service['model_proof_sha256']")
 text=change(text,"'original model/adapter-before-service proof'","'actual base model-before-service proof'")
 text=change(text,"FIXED.update({Path(b['adapter_root'])/n:v for n,v in model['adapter_files'].items()})",'check_model(model)')
 ast.parse(text);return text
def driver(parent,entry_pin,binding=None,binding_pin=None):
 text=held(parent,DRIVER);gp=hashlib.sha256(guard(HERE.parent/'v59-public-native-tools/train_guard.py').encode()).hexdigest()
 for old,new in [('CACHE8/SEM36','CACHE8/SEM38'),("SEM_VERSION != 36","SEM_VERSION != 38"),('expected final SEM36 source','expected final SEM38 source'),("/marimo/goal096-v56-public14-cold-v1","/marimo/goal096-v61-public14-cold-v1"),("d035f09b76131d042408547ed9662706f331d96404cbd4e316f5df5f484fcfcd",READY),(GUARD,gp),(ENTRY,entry_pin)]:text=change(text,old,new)
 if binding:
  for key,old in [('source_root','/marimo/PENDING_PUBLIC_SOURCE'),('out','/marimo/PENDING_PUBLIC_RUN/run-v1'),('work','/marimo/goal096-v61-public14-cold-v1')]:text=change(text,old,binding[key])
 text=change(text,'BINDING = None','BINDING = '+repr(binding_pin));ast.parse(text);return text
