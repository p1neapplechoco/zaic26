#!/usr/bin/env python3
"""Render the actual pinned PUBLIC1000 observer; no remote/auth/model activity."""
import ast,hashlib,importlib.util,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('public_snapshot_build_core',HERE/'core.py');c=importlib.util.module_from_spec(s);s.loader.exec_module(c)

def main():
 pins=c.make_identity();guards=c.load_guards(HERE.parent/'public-tools/train_guard.py');questions=c.official_questions(c.ROOT/'data/public_test/questions.jsonl',guards)
 payload={n:c.bounded_read(c.LOCAL_METADATA[n]) for n in c.META};payload['records.run.json']=c.bounded_read(HERE.parent/'public-native/initial-records.run.json');payload['frozen-artifacts.before.json']=c.bounded_read(HERE.parent/'public-native/initial-frozen-artifacts.before.json');payload.update({'attempt-records.jsonl':b'','records.jsonl':b''});c.validate(payload,pins,questions,guards,False)
 tail="""
import marimo._code_mode as cm
guards=load_guards(PINS['guard_path'])
receipt,blob=capture(PINS,guards)
async with cm.get_context() as ctx:
    checkpoint_download=ctx.globals['mo'].download(blob,
        filename='v52_public_checkpoint_'+receipt['snapshot_id']+'.tar.xz',
        mimetype='application/x-xz',label='Download pinned V52 PUBLIC1000 checkpoint')
receipt['component']=checkpoint_download.text
print('PUBLIC1000_CHECKPOINT='+json.dumps(receipt,sort_keys=True))
"""
 code=(HERE/'core.py').read_text()+'\nPINS='+repr(pins)+'\n'+tail
 compile(code,'snapshot_public.py','exec',flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
 out=HERE/'pinned-launch-v2';c.no_links(out);out.mkdir(mode=0o700,exist_ok=False)
 (out/'identity.json').write_bytes(c.canonical(pins)+b'\n');(out/'snapshot_public.py').write_text(code)
 proof={'identity_sha256':c.sha((out/'identity.json').read_bytes()),'snapshot_sha256':c.sha((out/'snapshot_public.py').read_bytes()),'core_sha256':c.sha((HERE/'core.py').read_bytes()),'generator_sha256':c.sha(Path(__file__).read_bytes()),'watch_sha256':c.sha((HERE/'watch.py').read_bytes()),'retention_sha256':c.sha((HERE/'retention.py').read_bytes()),'runner_sha256':c.RUNNER,'guard_sha256':c.GUARD,'preflight_sha256':c.PREFLIGHT,'model_calls':0,'remote_calls':0,'reference_contents_opened':False,'interval_seconds':90}
 (out/'HELPER_PINS.json').write_bytes(c.canonical(proof)+b'\n');print(json.dumps(proof,sort_keys=True))

if __name__=='__main__':main()
