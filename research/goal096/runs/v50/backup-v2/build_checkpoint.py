"""Render the existing V48 scratch checkpoint for one reviewed V50 launch; no remote calls."""
import argparse,ast,hashlib,importlib.util,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[4]
spec=importlib.util.spec_from_file_location('v50_watch_build',HERE/'watch_v50.py')
w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)

def render(identity):
    w.check_identity(identity)
    w.require(identity.get('source_freeze_sha256')==w.FREEZE and identity.get('control_config_sha256')==w.CONFIG
        and identity.get('data_version')=='8:37' and identity.get('questions_sha256')==w.QUESTIONS
        and identity.get('base_alias')==w.MODEL and identity.get('source_root')=='/marimo/zaic26-v50'
        and identity['expected_questions']==1000 and identity.get('workers')==32)
    w.require(all(type(identity.get(k)) is int and identity[k]>0 for k in ['pid','pgid','start_ticks']))
    w.require(isinstance(identity.get('argv'),list) and all(isinstance(x,str) for x in identity['argv']))
    run=Path(identity['run']);w.require(run.is_absolute() and run.name=='full-public-v50')
    w.require(len(identity['question_hashes'])==len(set(identity['question_hashes']))==1000)
    previous=ROOT/'research/goal096/runs/v48/checkpoint_v48.py'
    text=previous.read_text()
    text=text.replace("import marimo._code_mode as cm\n",'')
    start=text.index('OUTPUT_ROOT = ');end=text.index('EXITED = ',start)
    settings=(f'IDENTITY = {identity!r}\nOUTPUT_ROOT = Path({str(run.parent)!r})\nRUN = Path({str(run)!r})\n'
        f'RUN_ID = {identity["run_id"]!r}\nRUN_MANIFEST_SHA256 = {identity["manifest_sha256"]!r}\n'
        f'PREFLIGHT_SHA256 = {identity["preflight_sha256"]!r}\nEXPECTED = 1000\n'
        f'PIN_PID, PIN_PGID, PIN_START_TICKS = {identity["pid"]}, {identity["pgid"]}, {identity["start_ticks"]}\n'
        f'PIN_ARGV = {identity["argv"]!r}\nMAX_FILE = {w.MAX_FILE}\nMAX_TOTAL = {w.MAX_TOTAL}\n')
    text=text[:start]+settings+text[end:]
    text=text.replace('def require(condition, message):',"def require(condition, message='V50 checkpoint validation failed'):")
    text=text.replace("RUN.with_name('full-public-v48-start.json')",f"Path({identity['launch_path']!r})")
    text=text.replace("OUTPUT_ROOT / 'public-preflight.json'",f"Path({identity['preflight_path']!r})")
    old_launch = """require(launch.get('argv') == PIN_ARGV and launch.get('expected_questions') == EXPECTED
        and launch.get('workers') == 32 and launch.get('preflight_sha256') == PREFLIGHT_SHA256,
        'launch argv or preflight differs from pins')"""
    new_launch = """require(sha(launch_data) == IDENTITY['launch_sha256'] and launch.get('argv') == PIN_ARGV
        and launch.get('preflight_sha256') == PREFLIGHT_SHA256, 'launch bytes, argv or preflight differs from pins')
required_flags = {'--root':'/marimo/zaic26-v50', '--parent':'/marimo/zaic26-v48',
    '--work':'/marimo/zaic26-v50/local/v50-goal/public', '--out':str(RUN),
    '--workers':'32', '--server-max-num-seqs':'48', '--infra-retries':'2'}
require(all(PIN_ARGV.count(flag) == 1 and PIN_ARGV.index(flag)+1 < len(PIN_ARGV)
            and PIN_ARGV[PIN_ARGV.index(flag)+1] == value for flag,value in required_flags.items()),
        'actual launch CLI controls differ from V50 pins')"""
    w.require(old_launch in text)
    text=text.replace(old_launch,new_launch)
    text=text.replace("preflight.get('semantic_version') == 36","preflight.get('semantic_version') == 37")
    text=text.replace("and preflight.get('semantic_version') == 37,", "and preflight.get('semantic_version') == 37 and preflight.get('workers') == 32\n        and preflight.get('server_max_num_seqs_declared') == 48,")
    text=text.replace("journal = bounded_read(RUN / 'attempt-records.jsonl', append_only=True)", "journal = bounded_read(RUN / 'attempt-records.jsonl', append_only=True) if (RUN / 'attempt-records.jsonl').exists() else b''")
    text=text.replace('8:36','8:37').replace('SEM34','SEM37').replace('V48','V50').replace('v48_public_checkpoint','v50_public_checkpoint')
    # Reuse the local verifier's pure guard verbatim in the self-contained producer.
    module=ast.parse((HERE/'watch_v50.py').read_text());names={'digest','rows','complete_prefix','validate_v50_payload'}
    functions='\n\n'.join(ast.get_source_segment((HERE/'watch_v50.py').read_text(),node) for node in module.body if isinstance(node,ast.FunctionDef) and node.name in names)
    constants='\n'.join(f'{name} = {getattr(w,name)!r}' for name in ['FREEZE','CONFIG','QUESTIONS','MODEL','REVISION','SCORED'])
    anchor='launch_data = bounded_read('
    index=text.index(anchor);text=text[:index]+constants+'\n\n'+functions+'\n\n'+text[index:]
    text=text.replace("journal = journal[:complete_bytes]", "journal, checked_trimmed = complete_prefix(journal)\nrequire(checked_trimmed == trimmed_bytes, 'journal prefix framing mismatch')")
    anchor="for name in ('frozen-artifacts.before.json'"
    index=text.index(anchor)
    metadata=("files['source-freeze.json'] = bounded_read(Path('/marimo/zaic26-v50/research/v50-goal/source-freeze.json'))\n"
        "files['candidate-config.json'] = bounded_read(Path('/marimo/zaic26-v50/research/v50-goal/candidate-config.json'))\n")
    text=text[:index]+metadata+text[index:]
    anchor='require(sum(map(len, files.values()))'
    index=text.index(anchor)
    guard="validate_v50_payload(files, IDENTITY, {'terminal_complete': terminal_complete, 'phase': 'exited' if process['process_exited'] else 'running', 'process_exited': process['process_exited'], 'process':process, 'reference_opened': False, 'score_computed': False})\n"
    text=text[:index]+guard+text[index:]
    text=text.replace("<= 272 * 1024**2",f'<= {w.MAX_ARCHIVE}')
    text=text.replace('async with cm.get_context() as ctx:', 'import marimo._code_mode as cm\nasync with cm.get_context() as ctx:')
    # Bound all ancestor traversals as well as final regular-file descriptors.
    text=text.replace('    path = Path(path)\n    with os.fdopen', "    path = Path(path)\n    require(not any(p.is_symlink() for p in (path, *path.parents)), 'symlink input')\n    with os.fdopen")
    ast.parse(text)
    return text


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--identity',type=Path,required=True);p.add_argument('--identity-sha256',required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();w.require(w.sha(a.identity)==a.identity_sha256)
    identity=json.loads(a.identity.read_bytes())
    questions=ROOT/'data/public_test/questions.jsonl';w.require(w.sha(questions)==w.QUESTIONS)
    identity['question_hashes']=[w.digest({k:q[k] for k in ('id','business_id','question','as_of_date')}) for q in w.rows(questions.read_bytes())]
    # Keep the reviewed runtime receipt unchanged; materialize stronger local pins separately.
    a.output.mkdir(parents=True,exist_ok=False,mode=0o700)
    w.write(a.output/'identity.json',identity)
    checkpoint=a.output/'checkpoint_v50.py'
    checkpoint.write_text(render(identity))
    receipt={'identity_sha256':w.sha(a.output/'identity.json'),'checkpoint_sha256':w.sha(checkpoint),
        'watch_sha256':w.sha(HERE/'watch_v50.py'),'generator_sha256':w.sha(Path(__file__)),
        'prior_v48_producer_sha256':w.sha(ROOT/'research/goal096/runs/v48/checkpoint_v48.py'),
        'transport_sha256':w.TRANSPORT_SHA,'downloader_sha256':w.DOWNLOADER_SHA,'policy_sha256':w.transport.POLICY_SHA,
        'interval_seconds':90,'raw_questions_archived':False,'credentials':'environment only'}
    w.write(a.output/'HELPER_PINS.json',receipt)
    print(json.dumps(receipt,sort_keys=True))


if __name__=='__main__':main()
