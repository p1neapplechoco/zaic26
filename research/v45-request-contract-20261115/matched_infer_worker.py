"""Add matched source hints to the immutable paired TRAIN100 owner/worker.

Stage as train100-v1/worker.py beside original infer_worker.py (7f1c8645...).
INFER_INPUTS.json retains its original schema; source_audit and comparison must
name the independently verified matched epoch, not the original parent epoch.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORIGINAL_SHA = '7f1c8645ba850ec61a87b4834ee0a77fd9d1e4a876de4bca2e2479253f060cf2'
VERIFIER_SHA = '041b125f8c0d939ac53edd3310fdacb1f20eeddd3d3422aa8e4e996d5a3c498c'
CONTROLS = ('runtime/matched_arm.py','runtime/matched_hints.py','context/MATCHED_HINTS.json')
PARENT = 'context/VERIFIED_PARENT_AUDIT.json'
REQUIRED = {*CONTROLS,PARENT,'matched_compare.py','trace_compare.py'}


def require(ok,message):
    if not ok:raise ValueError(message)


def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def read(path):
    return json.loads(Path(path).read_text())


def source_receipt(base,root):
    """Bind every source-epoch code file before executing the matched helper."""
    study = Path(root).parent;receipt = read(study/'CODE.json')
    require(isinstance(receipt,dict) and REQUIRED<=set(receipt),'matched source CODE inventory incomplete')
    for name,pin in receipt.items():
        relative = Path(name)
        require(isinstance(name,str) and not relative.is_absolute() and
                all(part not in {'','.','..'} for part in name.split('/')) and '\\' not in name,
                'unsafe matched source CODE path')
        path = study/relative
        require(not any(p.is_symlink() for p in (path,*path.parents) if p!=study.parent) and
                path.resolve().is_relative_to(study.resolve()),'matched source CODE symlink forbidden')
        require(base.sha(path)==pin,'matched source CODE pin differs: '+name)
    return receipt


def coverage_gate(base,original,root,gate):
    checked = original(root,gate);study = Path(root).parent
    archive,comparison = checked['archive'],checked['comparison']
    require(isinstance(archive.get('path_in_repo'),str) and archive['path_in_repo'].startswith(
        'experiments/v45-request-contract/2026-11-15/matched-coverage-v1/checkpoints/'),
        'verified matched archive epoch required')
    receipt = source_receipt(base,root);files = archive['files_sha256']
    require(all(files.get(name)==pin for name,pin in receipt.items()),'matched archive/source CODE binding differs')
    hints = read(study/'context/MATCHED_HINTS.json');parent = read(study/PARENT)
    context = archive.get('matched_context')
    expected_context = {'hint_sha256':receipt['context/MATCHED_HINTS.json'],
        'parent_audit_sha256':receipt[PARENT],'parent_archive_sha256':hints['parent']['archive_sha256'],
        'matched_hints_sha256':receipt['runtime/matched_hints.py'],'original_verifier_sha256':VERIFIER_SHA}
    require(context==expected_context,'verified matched archive context differs')
    require(hints['verified_audit_sha256']==receipt[PARENT] and
            hints['parent']=={key:parent.get(key) for key in hints['parent']} and
            parent.get('status')=='VERIFIED_TERMINAL_SOURCE_ARCHIVE' and
            parent.get('actual_worker_exit_recorded') is True and parent.get('phase')=='COMPLETE' and
            parent.get('model_calls')==0 and parent.get('code_pins_unchanged') is True and
            parent.get('questions_completed')=={f'{cohort}-{arm}':count for cohort,count in
                (('train100',100),('public1000',1000)) for arm in base.ARMS},'matched parent receipt/locator differs')
    control = comparison.get('matched_input_control',{})
    expected = {'matched_hints_sha256':receipt['context/MATCHED_HINTS.json'],
        'verified_parent_audit_sha256':receipt[PARENT],
        'parent_baseline_reproduction_counts':{'train100':100,'public1000':1000},
        'matched_arm_sha256':receipt['runtime/matched_arm.py'],
        'matched_hints_code_sha256':receipt['runtime/matched_hints.py'],
        'trace_helper_sha256':receipt['trace_compare.py'],'code_receipt_sha256':base.sha(study/'CODE.json'),
        'matched_comparator_sha256':receipt['matched_compare.py']}
    require(all(control.get(key)==value for key,value in expected.items()),'matched comparison input control differs')
    for cohort in ('train100','public1000'):
        for arm in base.ARMS:
            for name,pin in hints['cohorts'][cohort]['parent_files_sha256'][arm].items():
                require(parent['files_sha256'].get(f'coverage-v1/runs/{cohort}-{arm}/{name}')==pin,
                        'matched hints parent journal pins differ')
    checked['matched_control'] = control
    return checked


def configured(root=HERE):
    """Install narrow hooks on a private load; the original file is never edited."""
    root = Path(root).resolve();original_path = root/'infer_worker.py'
    require(sha(original_path)==ORIGINAL_SHA,'immutable original inference worker differs')
    source = original_path.read_text()
    spec = importlib.util.spec_from_file_location('_matched_original_infer_worker',original_path)
    base = importlib.util.module_from_spec(spec)
    exec(compile(source,str(original_path),'exec'),base.__dict__)
    original_code,original_gate = base.validate_code,base.coverage_gate
    original_snapshot,original_validate = base.snapshot,base.validate

    def validate_code(directory):
        pins = original_code(directory)
        required = {Path(directory).name+'/infer_worker.py',*REQUIRED}
        require(required<=set(pins),'matched inference CODE inventory incomplete')
        require(pins[Path(directory).name+'/infer_worker.py']==ORIGINAL_SHA,'original inference code pin differs')
        receipt = source_receipt(base,directory)
        require(all(pins[name]==receipt[name] for name in REQUIRED),'matched inference/source CODE control pins differ')
        return pins

    def snapshot(directory,checked):
        value = original_snapshot(directory,checked);study = Path(directory).parent
        controls = {str(study/name):base.sha(study/name) for name in CONTROLS}
        for arm in base.ARMS:value['arms'][arm]['fixed'].update(controls)
        value['matched_context'] = checked['native'].input_tree(study/'context',source=True)
        return value

    def validate(directory):
        checked = original_validate(directory);study = Path(directory).parent
        control = checked['gate']['matched_control']
        hints_module = base.module(study/'runtime/matched_hints.py','_matched_inference_hints')
        frozen = hints_module.load(study/'context/MATCHED_HINTS.json',control['matched_hints_sha256'])
        questions = [json.loads(line) for line in (checked['split']/'questions.jsonl').read_text().splitlines() if line.strip()]
        for arm,path in checked['sources'].items():
            raw = checked['native'].snapshot(path,checked['split'],checked['prepared'],checked['runtime']/'support')
            frozen.validate(arm,raw,questions,'train100')
            for key in ('protected_before','protected_after'):
                require(checked['coverage'][arm][key]==checked['snapshot']['arms'][arm],
                        'matched coverage/native snapshot differs')
        checked['matched_control'] = control
        return checked

    def protect_inputs(directory,checked):
        paths = base.readonly_directories([*checked['sources'].values(),checked['split'],checked['prepared'],
            checked['runtime'],checked['weights'],Path(directory).parent/'context'])
        base.save(directory,'read-only-inputs.json',{'paths':paths,
            'mountinfo':Path('/proc/self/mountinfo').read_text(),
            'network_interfaces':[name for _,name in base.socket.if_nameindex()],'file_binds':0})

    # Keep the original child lifecycle and all100 output checks byte-for-byte.
    execute_source = source[source.index('\ndef execute('):source.index('\ndef run(')]
    old = "str(checked['runtime']/'native_arm.py'),"
    new = ("str(checked['runtime']/'matched_arm.py'),'--hints',str(root.parent/'context/MATCHED_HINTS.json'),"
           "\n                '--hints-sha256',checked['matched_control']['matched_hints_sha256'],'--cohort','train100',")
    require(execute_source.count(old)==1,'original inference argv derivation differs')
    execute_source = execute_source.replace(old,new)
    exec(compile(execute_source,str(Path(__file__).resolve())+':derived_execute','exec'),base.__dict__)
    original_execute = base.execute
    def execute(directory,checked):
        result = original_execute(directory,checked)
        for arm in base.ARMS:
            row = read(Path(directory)/'runs'/arm/'study.json')
            for key in ('protected_before','protected_after'):
                require(row[key]==checked['snapshot']['arms'][arm],'actual matched inference input snapshot differs')
        return result

    base.validate_code = validate_code
    base.coverage_gate = lambda directory,gate:coverage_gate(base,original_gate,directory,gate)
    base.snapshot,base.validate,base.protect_inputs,base.execute = snapshot,validate,protect_inputs,execute
    return base


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=HERE)
    parser.add_argument('--preflight-only',action='store_true')
    args = parser.parse_args();configured(args.root).run(args.root,args.preflight_only)
