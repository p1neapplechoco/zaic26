"""Shared, source-only preflight for the fixed native TRAIN20 teacher comparison."""
import argparse
from datetime import date
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'support'))
from run_study import digest, infrastructure, read_rows, sha, tree_hashes, write_json

BUSINESSES = ('biz_121','biz_122')
ARMS = ('baseline','teachers')
WORKERS = 4
SOURCE_FREEZE_SHA = '50a8df66ea5931ca21f6709aed5a0c6f82461fe78495bba451a67884b16a21fe'
CONFIG_SHA = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
BASE_SHA = '5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
TEACHER_POOL_SHA = 'd5008da8f634bb798268a59d9e82dce9be3beb90ce32db425d0be94755b4f237'
PARENT_QUESTIONS_SHA = '01d841b13ce46b797100448bf7a6326c6ef16887c73b1e568993102c7c722a0a'
SELECTION_PROOF_SHA = '4b722a7532d0d6be422feb749145cc5be49ab393da40269d745e2db0b9068650'
PARENT_PREPARATION_SHA = '70aed21f2fe91e993ecae8a86fa8dd37f09b51e7424a9d48a482e970ce651180'
MODEL_OWNER_SHA = 'bfe65a57a5be7d6c1c097d55b7474625ea8218eec6fc605b2ea1814052ff9aaa'
PARENT_CHECKPOINT = {
    'revision':'0196ab4b056aedb1b6b2ddc1bd0897a5dab4d483',
    'archive_sha256':'cb2754b005ee7ef6ba11143cde462ef5ab06daa2a41a4bcbdbf3bbd9da5fb1fa',
    'path_in_repo':'experiments/v45-lot-stock/2026-11-15/train100-v2/checkpoints/100-100-COMPLETE-1.tar.gz',
}
FIELDS = {'id','business_id','question','as_of_date'}


def require(ok,message):
    if not ok: raise ValueError(message)


def linked_tree(root, *, exclude_locks=False):
    """Hash approved shared input links by their bytes; reject cycles and changing files."""
    root=Path(root)
    result,seen={},set()
    for directory,dirs,files in os.walk(root,followlinks=True):
        real=Path(directory).resolve()
        require(real not in seen,'cyclic or repeated shared input directory')
        seen.add(real)
        dirs[:]=sorted(d for d in dirs if d!='__pycache__')
        for name in sorted(files):
            p=Path(directory)/name
            if p.suffix=='.pyc' or exclude_locks and name.endswith('.lock'): continue
            require(p.is_file() and p.suffix!='.wal' and '.tmp' not in p.suffixes,'changing or missing input file')
            result[p.relative_to(root).as_posix()]=sha(p)
    return dict(sorted(result.items()))


def question_rows(path,count):
    rows=read_rows(path)
    require(len(rows)==count and len({r['id'] for r in rows})==count,'question count or identities differ')
    for row in rows:
        require(set(row)==FIELDS and all(isinstance(v,str) and v.strip() for v in row.values()),'questions must contain exactly four input fields')
        require(all(re.fullmatch(r'[A-Za-z0-9_-]+',row[k]) for k in ('id','business_id')),'unsafe question identity')
        date.fromisoformat(row['as_of_date'])
    return rows


def prepared_names():
    return {f'{folder}/{b}{suffix}' for b in BUSINESSES for folder,suffix in
            [('db','.duckdb'),('db','.meta.json'),('sem','.sem.duckdb'),('sem','.semantic.json')]}


def verify_raw_subset(actual,parent):
    expected={n:h for n,h in parent['split'].items() if n in {'calendar.csv','rulebook.md'}
        or any(n.startswith('data/'+b+'/') for b in BUSINESSES)}
    require({n:h for n,h in actual.items() if n!='questions.jsonl'}==expected,
        'raw/calendar/rulebook subset differs from pinned parent inputs')


def snapshot(root):
    root=Path(root)
    return {'source':tree_hashes(root/'source/src'),
        'source_freeze':sha(root/'source/source-freeze.json'),
        'configuration':sha(root/'source/research/v45-goal/candidate-config.json'),
        'split':linked_tree(root/'train20/split'),
        'prepared':linked_tree(root/'prepared',exclude_locks=True),
        'teachers':tree_hashes(root/'teachers'),
        'input_manifest':sha(root/'input-manifest.json'),
        'input_parent':tree_hashes(root/'input-parent')}


def write_input_manifest(root,parent_questions,selection_proof,parent_preparation):
    """Bind an already-created cohort to the independently recovered parent inputs."""
    root=Path(root).resolve()
    require(not (root/'input-manifest.json').exists(),'input manifest must be fresh')
    evidence=[('questions.jsonl',Path(parent_questions),PARENT_QUESTIONS_SHA),
              ('preparation-parity.json',Path(selection_proof),SELECTION_PROOF_SHA),
              ('candidate-prepare.json',Path(parent_preparation),PARENT_PREPARATION_SHA)]
    for _,p,pin in evidence: require(sha(p)==pin,'parent evidence pin differs: '+p.name)
    target=root/'input-parent'
    require(not target.exists(),'input parent evidence directory must be fresh')
    target.mkdir()
    for name,p,_ in evidence: shutil.copyfile(p,target/name)
    parent=json.loads((target/'candidate-prepare.json').read_text())
    require(parent['status']=='COMPLETE' and len(parent['prepared'])==40,'parent preparation coverage differs')
    split=linked_tree(root/'train20/split')
    verify_raw_subset(split,parent)
    expected={n:parent['prepared'][n] for n in sorted(prepared_names())}
    require(linked_tree(root/'prepared',exclude_locks=True)==expected,'prepared subset differs from recovered V2 parent')
    value={'source_freeze_sha256':SOURCE_FREEZE_SHA,'configuration_sha256':CONFIG_SHA,
        'selection':'all parent TRAIN100 input rows for the two preinference profile-changed businesses',
        'businesses':list(BUSINESSES),'question_count':20,
        'parent_questions_sha256':PARENT_QUESTIONS_SHA,'selection_proof_sha256':SELECTION_PROOF_SHA,
        'parent_preparation_sha256':PARENT_PREPARATION_SHA,'parent_prepared_checkpoint':PARENT_CHECKPOINT,
        'split_sha256':split,'prepared_sha256':expected}
    write_json(root/'input-manifest.json',value)
    return value


def validate(root):
    root=Path(root).resolve()
    manifest=json.loads((root/'input-manifest.json').read_text())
    source=root/'source'
    require(sha(source/'source-freeze.json')==SOURCE_FREEZE_SHA,'V2 source freeze differs')
    frozen=json.loads((source/'source-freeze.json').read_text())
    require(len(frozen)==59 and tree_hashes(source/'src')=={n.removeprefix('src/'):v for n,v in frozen.items()},'actual V2 source differs')
    require(sha(source/'research/v45-goal/candidate-config.json')==CONFIG_SHA,'configuration differs')
    require(manifest['source_freeze_sha256']==SOURCE_FREEZE_SHA and manifest['configuration_sha256']==CONFIG_SHA,'input manifest source pins differ')
    require(manifest['parent_prepared_checkpoint']==PARENT_CHECKPOINT,'parent checkpoint binding differs')
    require(manifest['businesses']==list(BUSINESSES) and manifest['question_count']==20,'fixed stratum differs')
    parent=root/'input-parent'
    for name,pin,key in [('questions.jsonl',PARENT_QUESTIONS_SHA,'parent_questions_sha256'),
                         ('preparation-parity.json',SELECTION_PROOF_SHA,'selection_proof_sha256'),
                         ('candidate-prepare.json',PARENT_PREPARATION_SHA,'parent_preparation_sha256')]:
        require(sha(parent/name)==pin==manifest[key],'parent evidence differs: '+name)
    prior=question_rows(parent/'questions.jsonl',100)
    proof=json.loads((parent/'preparation-parity.json').read_text())
    require(set(proof['profile_changes'])==set(BUSINESSES) and all(
        proof['profile_changes'][b]['certificate']['status']=='available' for b in BUSINESSES),'preinference profile stratum differs')
    questions=question_rows(root/'train20/split/questions.jsonl',20)
    selected=[q for q in prior if q['business_id'] in BUSINESSES]
    require(len(selected)==20 and {q['id']:q for q in selected}=={q['id']:q for q in questions},'cohort is not the complete business-only parent subset')
    split=linked_tree(root/'train20/split')
    require(split==manifest['split_sha256'],'cohort input bytes differ')
    require({p.name for p in (root/'train20/split/data').iterdir()}==set(BUSINESSES),'raw source businesses differ')
    for name in split:
        require(not re.search(r'answer|gold|label|reference|annotation|expected|solution',name,re.I),'forbidden receiving input')
        require(name in {'questions.jsonl','calendar.csv','rulebook.md'} or any(name.startswith('data/'+b+'/') for b in BUSINESSES),'unexpected receiving input')
    parent_prepared=json.loads((parent/'candidate-prepare.json').read_text())
    require(parent_prepared['status']=='COMPLETE' and len(parent_prepared['prepared'])==40,'parent prepared inventory differs')
    verify_raw_subset(split,parent_prepared)
    expected={n:parent_prepared['prepared'][n] for n in sorted(prepared_names())}
    require(manifest['prepared_sha256']==expected==linked_tree(root/'prepared',exclude_locks=True),'prepared subset differs')
    for business in BUSINESSES:
        raw=json.loads((root/'prepared/db'/f'{business}.meta.json').read_text())
        sem=json.loads((root/'prepared/sem'/f'{business}.semantic.json').read_text())
        require(raw['fingerprint'][0]==8 and sem['version']==37 and sem['status']=='ok','prepared CACHE8/SEM37 status differs')
        require(sem['profile']['capabilities']['lot_stock']['status']=='available','receiving lot capability unavailable')
    base=source/'src/plan/examples.jsonl'
    require(sha(base)==BASE_SHA and len(read_rows(base))==238,'original R0 pool differs')
    sys.path.insert(0,str(HERE))
    from build_teachers import verify
    teacher_manifest=verify(root/'teachers',base_examples=base,source=source)
    require(teacher_manifest['new_pool_sha256']==TEACHER_POOL_SHA,'frozen teacher pool differs')
    receiving=set(BUSINESSES)
    require(not receiving & {r['business_id'] for r in read_rows(root/'teachers/examples.jsonl')},'retrieval pool overlaps receiving businesses')
    return {'questions':questions,'businesses':list(BUSINESSES),'teacher_manifest':teacher_manifest,'snapshot':snapshot(root)}


NATIVE_CERTIFICATION = r'''
import importlib.metadata
import importlib.util
import json
from pathlib import Path
import platform
import sys
builder,source,teachers,work,result=map(Path,sys.argv[1:6])
spec=importlib.util.spec_from_file_location('native_stock_teacher_builder',builder)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
module.POLICY=teachers/'split/rulebook.md'
manifest=module.verify(teachers,source=source)
assert module.sha(module.POLICY)==manifest['files_sha256']['split/rulebook.md']
certificate=module.certify(module.worlds(),source,work)
from src.agent.data_layer import CACHE_VERSION
from src.plan.semantic import SEM_VERSION
assert (CACHE_VERSION,SEM_VERSION)==(8,37)
module.write(result,{'certification':certificate,'cache_version':CACHE_VERSION,'semantic_version':SEM_VERSION,
    'runtime_versions':{'python':platform.python_version(),**{n:importlib.metadata.version(n) for n in ('duckdb','pandas','numpy','jsonschema')}}})
'''


def recertify(root,python=None):
    root=Path(root).resolve()
    receipt={'status':'FAILED','native_process_exit':None}
    with tempfile.TemporaryDirectory(prefix='native-stock-teachers-') as temporary:
        work=Path(temporary);result=work/'result.json'
        process=subprocess.run([str(python or root/'env/bin/python'),'-I','-B','-c',NATIVE_CERTIFICATION,
            str(HERE/'build_teachers.py'),str(root/'source'),str(root/'teachers'),str(work/'native'),str(result)],
            capture_output=True,text=True,timeout=300)
        receipt['native_process_exit']=process.returncode
        (root/'native-teacher-certification.log').write_text(process.stdout+process.stderr)
        if process.returncode==0:
            receipt.update(json.loads(result.read_text()))
            actual=receipt['certification']
            archived=json.loads((root/'teachers/certification.json').read_text())
            comparable={k:v for k,v in actual.items() if k!='imported_source_paths'}
            expected={k:archived[k] for k in comparable}
            receipt['archived_certification_sha256']=sha(root/'teachers/certification.json')
            receipt['comparable_sha256']=digest(comparable)
            receipt['archived_comparable_sha256']=digest(expected)
            if comparable==expected and actual['certified_count']==4:
                receipt['status']='VERIFIED'
        write_json(root/'native-teacher-certification.json',receipt)
    require(receipt['status']=='VERIFIED','native teacher recertification failed')
    return receipt


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--parent-questions',type=Path)
    parser.add_argument('--selection-proof',type=Path)
    parser.add_argument('--parent-preparation',type=Path)
    parser.add_argument('--native-certify',action='store_true')
    args=parser.parse_args()
    if args.parent_questions:
        write_input_manifest(args.root,args.parent_questions,args.selection_proof,args.parent_preparation)
    result=validate(args.root)
    if args.native_certify: recertify(args.root)
    print(json.dumps({'status':'VERIFIED','questions':len(result['questions']),'teachers':result['teacher_manifest']['new_count'],'model_calls':0}))

