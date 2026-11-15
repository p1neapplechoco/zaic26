"""Add sample SQL row-bag metadata equivalence to immutable matched replay V1."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
V1_SHA='c4a57213a14b8107381f30c1288ef4e99d3ee40214e042d8c7e359f3c40c59fb'
POLICY_SHA='b16df7595b70965b08b97c9c22b952be3acc98fe509b60d470268840e2e7271e'


def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def pinned_module(path,pin,name):
    blob=Path(path).read_bytes()
    if hashlib.sha256(blob).hexdigest()!=pin:raise ValueError('replay V2 helper pin differs: '+Path(path).name)
    spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec)
    exec(compile(blob,str(path),'exec'),module.__dict__)
    return module


def configured(args,*,runtime=HERE):
    runtime=Path(runtime).resolve();self_sha=sha(Path(__file__))
    if sha(runtime/'matched_replay_v2.py')!=self_sha:raise ValueError('replay V2 code pin differs')
    v1=pinned_module(runtime/'matched_replay.py',V1_SHA,'_sample_trace_original_v1')
    policy=pinned_module(runtime/'replay_trace_policy.py',POLICY_SHA,'_sample_trace_policy')
    replay=v1.configured(args,runtime=runtime)
    previous_canonical,previous_run=replay.canonical,replay.run
    def canonical(value):
        # Preserve V1's default=str semantics before inspecting JSON scalar cells.
        plain=json.loads(previous_canonical(value))
        return json.dumps(policy.normalize(plain),sort_keys=True,ensure_ascii=False,
                          separators=(',',':'),default=str,allow_nan=False)
    def run(current):
        result=previous_run(current)
        try:
            unchanged=(sha(runtime/'matched_replay.py')==V1_SHA and
                sha(runtime/'replay_trace_policy.py')==POLICY_SHA and sha(runtime/'matched_replay_v2.py')==self_sha)
        except OSError:unchanged=False
        if not unchanged:result.update(status='FAILED',error='replay V2 code or policy changed')
        result['replay_trace_policy']={'version':2,'v1_helper_sha256':V1_SHA,
            'v2_helper_sha256':self_sha,'policy_sha256':POLICY_SHA,'policy':policy.POLICY,
            'code_pins_unchanged':unchanged,
            'source_code_receipt_sha256':result['matched_context']['source_code_receipt_sha256']}
        (Path(current.out)/'REPLAY.json').write_text(canonical(result)+'\n')
        return result
    replay.canonical,replay.run=canonical,run
    return replay


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('source','split','prepared','run','out'):parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--helper-dir',type=Path,default=HERE/'support')
    parser.add_argument('--hints',type=Path,required=True);parser.add_argument('--hints-sha256',required=True)
    parser.add_argument('--cohort',choices=('train100','public1000'),required=True)
    args=parser.parse_args(argv);replay=configured(args);result=replay.run(args)
    print(replay.canonical(result));return 0 if result['status']=='COMPLETE' else 1


if __name__=='__main__':sys.exit(main())
