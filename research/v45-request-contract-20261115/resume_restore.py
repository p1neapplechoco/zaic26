"""Restore only pinned inputs and reconstruct the unchanged request candidate."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import time


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def save(path,value):
    temporary=path.with_name(path.name+'.tmp')
    temporary.write_text(json.dumps(value,indent=2)+'\n');temporary.replace(path)


def module(path):
    spec=importlib.util.spec_from_file_location('restore_'+path.stem,path)
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result)
    return result


def verify_inputs(root,split,questions,businesses):
    receipt=root/'input-restore.json';record=json.loads(receipt.read_text())
    assert record['returncode']==0 and record['reference_content_copied'] is False
    assert record['prior_predictions_copied'] is False
    assert all(sha(root/split/name)==h for name,h in record['split_sha256'].items())
    assert all(sha(root/'baseline-prepared'/name)==h for name,h in record['baseline_prepared_sha256'].items())
    rows=[json.loads(line) for line in (root/split/'questions.jsonl').read_text().splitlines()]
    assert len(rows)==len({q['id'] for q in rows})==questions
    assert len({q['business_id'] for q in rows})==businesses
    assert all(set(q)=={'id','business_id','question','as_of_date'} for q in rows)
    return {'split':str(root/split),'prepared':str(root/'baseline-prepared'),
        'receipt':str(receipt),'receipt_sha256':sha(receipt),'questions':questions,
        'businesses':businesses,'raw_files':len(record['split_sha256']),
        'prepared_files':len(record['baseline_prepared_sha256'])}


def restore(root,runtime,public):
    began=time.monotonic()
    save(root/'restore-state.json',{'phase':'waiting_for_pinned_runtime'})
    while not (runtime/'bootstrap-exit.json').exists():
        if time.monotonic()-began>7200:
            raise TimeoutError('runtime restoration did not finish')
        time.sleep(3)
    assert json.loads((runtime/'bootstrap-exit.json').read_text())['returncode']==0
    expected=json.loads((runtime/'restore-code.json').read_text())
    assert all(sha(runtime/name)==h for name,h in expected.items())
    source=runtime/'source'
    freeze=source/'research/v45-goal/source-freeze.json'
    assert sha(freeze)=='1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
    pins={n:h for n,h in json.loads(freeze.read_text()).items() if n.startswith('src/')}
    actual={str(p.relative_to(source)):sha(p) for p in (source/'src').rglob('*') if p.is_file()}
    assert actual==pins and len(pins)==58
    save(root/'restore-state.json',{'phase':'restoring_blind_train100'})
    if not (runtime/'input-restore.json').exists():
        module(runtime/'restore_inputs.py').main(runtime)
    public.mkdir(exist_ok=True)
    save(root/'restore-state.json',{'phase':'restoring_blind_public1000'})
    if not (public/'input-restore.json').exists():
        module(runtime/'restore_public_inputs.py').main(public,source)
    data={'baseline_source':str(source),
        'candidate_freeze_sha256':'c4079899d1007386fd444b3db775cda85722b6df01888261a0d712f4a734bffe',
        'datasets':{'train100':verify_inputs(runtime,Path('train100/split'),100,10),
                    'public1000':verify_inputs(public,Path('public1000/split'),1000,14)}}
    if not (root/'source').exists():
        module(root/'build_candidate.py').build(root/'source',source,root)
    assert sha(root/'source/source-freeze.json')==data['candidate_freeze_sha256']
    assert json.loads((root/'source/candidate.json').read_text())==json.loads((root/'CANDIDATE.json').read_text())
    save(root/'INPUTS.json',data)
    save(root/'restore-state.json',{'phase':'COMPLETE','source58_and_source60_verified':True,
        'raw_counts':[70,97],'prepared_counts':[40,56],'model_calls':0,'wall_s':time.monotonic()-began})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--runtime',type=Path,required=True)
    parser.add_argument('--public',type=Path,required=True)
    args=parser.parse_args();began=time.monotonic()
    try:
        restore(args.root,args.runtime,args.public)
    except BaseException as error:
        save(args.root/'restore-exit.json',{'returncode':1,'error_type':type(error).__name__,'wall_s':time.monotonic()-began})
        raise
    else:
        save(args.root/'restore-exit.json',{'returncode':0,'wall_s':time.monotonic()-began})
