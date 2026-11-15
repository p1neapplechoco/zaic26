"""Offline replay of unchanged V45 under its matched source-hint context.

Stage in STUDY/runtime beside the immutable replay/native/matched helpers. The
source epoch CODE.json stays unchanged; record replay code pins separately.
"""
import argparse
from contextlib import ExitStack
import hashlib
import importlib.util
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
REPLAY_SHA = '5de2bbfa9bc34337f152fc0a029930aaedd07e454d32f0c9d8275456dd324746'
NATIVE_SHA = 'be75f5ee7467b301a25ac90069bd3de995af48230b31efa5a696870abe724d9c'
ARM_SHA = 'd36739b9e73458f56a2a687ad1f368946b30355796af8d129726a18fabffc73e'
HINTS_SHA = '9cd96ac647e668d68a335dfc775f8e4d8a51e9808612cb096ec73f3297ba1924'
TRACE_SHA = '32133f31f73e6e52cc708f628718f1ccb469eeb998b7fd0328709b6bd74ff239'
SOURCE_PINS = {'runtime/native_arm.py':NATIVE_SHA,'runtime/matched_arm.py':ARM_SHA,
               'runtime/matched_hints.py':HINTS_SHA,'trace_compare.py':TRACE_SHA}


def require(ok,message):
    if not ok:raise ValueError(message)


def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def pinned_module(path,pin,name):
    blob = Path(path).read_bytes()
    require(hashlib.sha256(blob).hexdigest()==pin,'replay helper code pin differs: '+Path(path).name)
    spec = importlib.util.spec_from_file_location(name,path)
    module = importlib.util.module_from_spec(spec)
    exec(compile(blob,str(path),'exec'),module.__dict__)
    return module


def configured(args,*,runtime=HERE):
    runtime = Path(runtime).resolve();study = runtime.parent
    require(sha(runtime/'matched_replay.py')==sha(Path(__file__)),'matched replay code pin differs')
    # Validate every executable dependency before loading either context helper.
    replay = pinned_module(runtime/'replay_arm.py',REPLAY_SHA,'_matched_original_replay')
    for name,pin in SOURCE_PINS.items():
        require(sha(study/name)==pin,'matched replay control code pin differs: '+name)
    receipt = replay.parse((study/'CODE.json').read_bytes())
    require(all(receipt.get(name)==pin for name,pin in SOURCE_PINS.items()),'source CODE control pin differs')
    hints = Path(args.hints).resolve()
    require(hints==(study/'context/MATCHED_HINTS.json').resolve(),'same-pod matched hint path differs')
    require(sha(hints)==args.hints_sha256==receipt.get('context/MATCHED_HINTS.json'),
            'matched hint artifact hash pin differs')
    require(args.cohort in {'train100','public1000'},'matched replay cohort differs')
    matched = pinned_module(runtime/'matched_arm.py',ARM_SHA,'_matched_replay_context')
    trace = pinned_module(study/'trace_compare.py',TRACE_SHA,'_matched_replay_trace')
    def load_hints(path,pin):
        return pinned_module(runtime/'matched_hints.py',HINTS_SHA,'_matched_replay_hint_bytes').load(path,pin)
    matched.load_hints = load_hints
    self_sha = sha(runtime/'matched_replay.py')
    code_sha = sha(study/'CODE.json')
    code_pins = {**SOURCE_PINS,'runtime/replay_arm.py':REPLAY_SHA,'runtime/matched_replay.py':self_sha}
    original_fixed,original_canonical,original_run = replay.fixed_bindings,replay.canonical,replay.run
    controls = {str(runtime/'matched_arm.py'):'runtime/matched_arm.py',
        str(runtime/'matched_hints.py'):'runtime/matched_hints.py',str(hints):'context/MATCHED_HINTS.json'}
    stack = None

    def native_helper():
        require(stack is not None,'matched replay context has no owner')
        native = pinned_module(runtime/'native_arm.py',NATIVE_SHA,'_matched_replay_original_native')
        stack.enter_context(matched.controlled(native,hints,args.hints_sha256,source=args.source,
            split=args.split,prepared=args.prepared,helpers=args.helper_dir,cohort=args.cohort))
        return native

    def fixed_bindings(fixed,source_root):
        ordinary = {name:pin for name,pin in fixed.items() if name not in controls}
        result = original_fixed(ordinary,source_root)
        for name,role in controls.items():
            if name in fixed:
                require(role not in result,'duplicate matched replay fixed role')
                result[role] = fixed[name]
        return result

    def run(current_args):
        nonlocal stack
        result = None
        try:
            with ExitStack() as active:
                stack = active
                # Original run checks source-import freshness before native_helper.
                result = original_run(current_args)
        except BaseException as error:
            if result is None:raise
            result.update(status='FAILED',error=f'{type(error).__name__}: {error}')
        finally:
            stack = None
        try:
            unchanged = (all(sha(study/name)==pin for name,pin in code_pins.items()) and
                         sha(study/'CODE.json')==code_sha and sha(hints)==args.hints_sha256)
        except OSError:
            unchanged = False
        if not unchanged:result.update(status='FAILED',error='matched replay code or context inputs changed')
        result['matched_context'] = {'matched_hints_sha256':args.hints_sha256,
            'original_replay_sha256':REPLAY_SHA,'matched_replay_sha256':self_sha,
            'code_pins':code_pins,'code_pins_unchanged':unchanged,'source_code_receipt_sha256':code_sha,
            'cohort':args.cohort,'trace_policy':'Only complete unordered direct source_plan SQL trace row permutations.'}
        (Path(current_args.out)/'REPLAY.json').write_text(original_canonical(result)+'\n')
        return result

    replay.native_helper = native_helper
    replay.fixed_bindings = fixed_bindings
    replay.canonical = lambda value:original_canonical(trace.normalize_native_result(value))
    replay.run = run
    return replay


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source','split','prepared','run','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--helper-dir',type=Path,default=HERE/'support')
    parser.add_argument('--hints',type=Path,required=True)
    parser.add_argument('--hints-sha256',required=True)
    parser.add_argument('--cohort',choices=('train100','public1000'),required=True)
    args = parser.parse_args(argv);replay = configured(args)
    result = replay.run(args);print(replay.canonical(result))
    return 0 if result['status']=='COMPLETE' else 1


if __name__=='__main__':
    sys.exit(main())
