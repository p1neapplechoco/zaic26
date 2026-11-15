"""Freeze the approved courtesy-count delta on selected V45 source58 only."""
import argparse
import ast
import hashlib
import json
from pathlib import Path

BASE_FREEZE_SHA='1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
CONFIG_SHA='29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
POOL_SHA='5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
APPROVED_HELPER_SHA='30229a99802ff0dfbc17d779a52948b24a01f12f6490dedc02be9d8019240aa8'
FUNCTION='_debt_snapshot_count_evidence'
OLD_MATCH=r'''    request = re.fullmatch(rf"{date_prefix} {date_value},? (?:{'|'.join(frames)})(?: (?:a|nhi|ha|z|nhe))?\??", text)'''
NEW_MATCH=OLD_MATCH.replace('rf"{date_prefix}', 'rf"(?:(?P<courtesy>cho hoi) )?{date_prefix}')
OLD_GUARD='''    if not request or (request['command'] and question[slice(*request.span('command'))].lower() not in {"đếm", "dem"}):
        return None'''
NEW_GUARD=OLD_GUARD+'''
    if request["courtesy"] and question[slice(*request.span("courtesy"))].casefold() != "cho hỏi":
        return None'''


def require(ok,message):
    if not ok:raise ValueError(message)


def sha(data):return hashlib.sha256(data).hexdigest()


def helper(text):
    nodes=[node for node in ast.parse(text).body if isinstance(node,ast.FunctionDef) and node.name==FUNCTION]
    require(len(nodes)==1,'original debt helper must occur exactly once')
    return ast.get_source_segment(text,nodes[0])


def patch_intent(text):
    before=helper(text);after=before
    for old,new in ((OLD_MATCH,NEW_MATCH),(OLD_GUARD,NEW_GUARD)):
        require(after.count(old)==1,'approved courtesy replacement anchor differs')
        after=after.replace(old,new,1)
    require(sha(after.encode())==APPROVED_HELPER_SHA,'patched helper differs from approved courtesy-only body')
    require(text.count(before)==1,'original helper source occurs more than once')
    result=text.replace(before,after,1);ast.parse(result)
    return result


def read_parent(parent):
    freeze_path=parent/'research/v45-goal/source-freeze.json'
    config_path=parent/'research/v45-goal/candidate-config.json'
    require(freeze_path.is_file() and not freeze_path.is_symlink(),'parent freeze must be a regular file')
    require(config_path.is_file() and not config_path.is_symlink(),'parent config must be a regular file')
    freeze,config=freeze_path.read_bytes(),config_path.read_bytes()
    require(sha(freeze)==BASE_FREEZE_SHA,'selected V45 freeze differs')
    require(sha(config)==CONFIG_SHA,'original config29 differs')
    expected={name:pin for name,pin in json.loads(freeze).items() if name.startswith('src/')}
    require((parent/'src').is_dir() and not (parent/'src').is_symlink(),'parent source directory differs')
    actual={}
    for path in sorted((parent/'src').rglob('*')):
        require(not path.is_symlink(),'parent source symlink forbidden')
        if path.is_dir():continue
        # Workspace bytecode is neither imported nor copied into the candidate.
        if '__pycache__' in path.parts and path.suffix in {'.pyc','.pyo'}:continue
        require(path.is_file(),'parent source must contain regular payloads')
        actual[path.relative_to(parent).as_posix()]=path.read_bytes()
    require(len(expected)==58 and {n:sha(b) for n,b in actual.items()}==expected,'original source58 closure differs')
    require(sha(actual['src/plan/examples.jsonl'])==POOL_SHA,'original R0-238 pool differs')
    return actual,freeze,config


def build(target,parent):
    target,parent=Path(target),Path(parent).resolve()
    require(not target.exists() and not target.is_symlink(),'candidate output must be fresh')
    target=target.resolve()
    require(target!=parent and parent not in target.parents and target not in parent.parents,'candidate must be separate from parent')
    original,freeze,config=read_parent(parent)
    changed=dict(original);before=original['src/plan/intent.py'].decode()
    changed['src/plan/intent.py']=patch_intent(before).encode()
    pins={name:sha(data) for name,data in sorted(changed.items())}
    require([n for n in original if original[n]!=changed[n]]==['src/plan/intent.py'],'courtesy patch production scope differs')
    manifest={'baseline_freeze_sha256':BASE_FREEZE_SHA,'configuration_sha256':CONFIG_SHA,'corpus_sha256':POOL_SHA,
        'files_sha256':pins,'production_files':58,'modified':['src/plan/intent.py'],'added':[],
        'cache_version':8,'semantic_version':36,'intent_sha256':pins['src/plan/intent.py'],
        'patch_scope':{'function':FUNCTION,'approved_commit':'540ee3611fbf6012aa3d904cd3adb1b7a899ff84',
            'helper_before_sha256':sha(helper(before).encode()),'helper_after_sha256':APPROVED_HELPER_SHA,
            'lines_added':3,'lines_removed':1,'new_debt_aliases':False,
            'description':'Own only exact raw leading Cho hỏi before the existing whole positive debt-count frame; retain original evidence spans and all source/name/cutoff vetoes.'}}
    for name,data in changed.items():
        path=target/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
    for name,data in [('research/v45-goal/source-freeze.json',freeze),('research/v45-goal/candidate-config.json',config)]:
        path=target/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
    require(read_parent(parent)==(original,freeze,config),'parent changed during candidate build')
    (target/'source-freeze.json').write_text(json.dumps(pins,indent=2)+'\n')
    (target/'candidate.json').write_text(json.dumps(manifest,indent=2)+'\n')
    return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--parent',type=Path,required=True);parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args();result=build(args.out,args.parent)
    print(json.dumps({'production_files':result['production_files'],'modified':result['modified'],
        'intent_sha256':result['intent_sha256'],'candidate_sha256':sha((args.out/'candidate.json').read_bytes()),
        'source_freeze_sha256':sha((args.out/'source-freeze.json').read_bytes())}))
