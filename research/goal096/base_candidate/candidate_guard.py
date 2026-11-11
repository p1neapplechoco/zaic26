"""Small shared guard copied beside the derived V48 research runners."""
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

CONFIG = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
CORPUS = '5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
REVISION = '43c9d014b231474fa7212dbb48a762566c2b255d'
MODEL = 'gemma-43c9d014b231-43c9d014b231'
MODEL_ROOT = 'google/gemma-4-12B-it'


def require(value, reason):
    if not value:
        raise ValueError(reason)


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def source_inventory(root):
    return {p.relative_to(root).as_posix():sha(p) for p in sorted((root/'src').rglob('*'))
            if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'}


def test_inventory(root):
    paths=[p for p in sorted((root/'tests').rglob('*'))
           if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc']
    require(not any(p.is_symlink() for p in paths),'full_test_inventory_symlink')
    files={p.relative_to(root).as_posix():sha(p) for p in paths}
    return ({k:v for k,v in files.items() if k.endswith('.py')},
            {k:v for k,v in files.items() if not k.endswith('.py')})


def validate_full_tests(root, receipt, launch_path, junit_path, log_path):
    require(receipt.get('scope')=='full_pytest_suite'
            and str(receipt.get('status','')).startswith('full_suite_passed'), 'full_pytest_suite_receipt_required')
    require(all(p is not None and Path(p).is_file() for p in (launch_path,junit_path,log_path)),
            'full_pytest_suite_proof_files_required')
    for path,key in ((launch_path,'launch_sha256'),(junit_path,'junit_sha256'),(log_path,'log_sha256')):
        require(sha(path)==receipt.get(key),'full_pytest_suite_proof_pin')
    launch=json.loads(Path(launch_path).read_text())
    tests,fixtures=test_inventory(root)
    require(tests and receipt.get('tests')==launch.get('tests')==tests
            and receipt.get('fixtures')==launch.get('fixtures')==fixtures, 'full_test_inventory_changed')
    require(receipt.get('test_config')=={'pytest.ini':sha(root/'pytest.ini')}, 'full_test_configuration_changed')
    require(receipt['source']==launch['source']==source_inventory(root), 'full_test_source_inventory_changed')
    argv=launch['argv']
    require(receipt.get('argv')==argv and len(argv)>=4 and argv[1:3]==['-m','pytest']
            and all(a in {'-q','--quiet','-ra','-rA','--disable-warnings'}
                    or a.startswith(('--basetemp=','--junitxml=')) for a in argv[3:]), 'full_suite_argv_selector_or_path')
    require(any(a.startswith('--junitxml=') for a in argv), 'full_suite_argv_missing_junit')
    tree=ET.parse(junit_path).getroot()
    suites=[tree] if tree.tag=='testsuite' else tree.findall('.//testsuite')
    counts={k:sum(int(s.attrib.get(k,0)) for s in suites) for k in ('tests','failures','errors','skipped')}
    passed=counts['tests']-counts['failures']-counts['errors']-counts['skipped']
    require(counts['tests']==len(tree.findall('.//testcase')) and passed==receipt.get('passed')
            and counts['skipped']==receipt.get('skipped')
            and counts['failures']==receipt.get('failures')==0 and counts['errors']==receipt.get('errors')==0
            and passed>=launch.get('expected_minimum_passed',1), 'full_pytest_suite_JUnit_counts')


def base_service(value):
    argv = value['argv']
    def option(name):
        return argv[argv.index(name)+1] if name in argv else None
    require('serve' in argv and argv[argv.index('serve')+1] == MODEL_ROOT
            and option('--served-model-name') == MODEL
            and option('--revision') == option('--tokenizer-revision') == REVISION
            and option('--dtype') == 'bfloat16' and '--quantization' not in argv
            and option('--max-model-len') == '32768' and option('--max-num-seqs') == '48'
            and option('--reasoning-parser') == 'gemma4', 'pinned_base_service')
    require(all(type(value[k]) is int and value[k] > 0 for k in ('pid','pgid','start_ticks')),
            'pinned_base_service_process')
    return {k:value[k] for k in ('pid','pgid','start_ticks','argv')}


def check_service(value, proc_root=Path('/proc')):
    process = base_service(value)
    folder = proc_root / str(process['pid'])
    fields = (folder/'stat').read_text().rsplit(')',1)[1].split()
    argv = [x.decode() for x in (folder/'cmdline').read_bytes().split(b'\0') if x]
    require(fields[0] not in {'Z','X'} and int(fields[19]) == process['start_ticks']
            and int(fields[2]) == process['pgid'] and argv == process['argv'], 'base_service_process_changed')


def check_base_card(card):
    require(card.get('id') == MODEL and card.get('root') == MODEL_ROOT and card.get('parent') is None,
            'base_model_card_required_no_adapter')


def control_paths(root):
    directory = Path(__file__).resolve().parent
    require(directory.parent.parent == Path(root).resolve(), 'candidate_guard_source_root')
    names=['candidate_guard.py','candidate-control.json','base-service-receipt.json',
           'source-test-receipt.json','raw-input-freeze.json']
    protocol=json.loads((directory/'candidate-control.json').read_text())
    if not protocol['preparation_only']:
        names+=['test-launch.json','test-junit.xml','test-output.log']
    return tuple(directory/name for name in names)


def check_inference_inputs(root, config_path, freeze_path):
    directory=control_paths(root)[0].parent
    require(sha(config_path)==CONFIG and sha(freeze_path)==sha(directory/'source-freeze.json'),
            'actual_candidate_config_or_freeze_changed')


def verify_candidate(root, *, check_engine):
    root = Path(root).resolve()
    paths = control_paths(root)
    directory = paths[0].parent
    protocol = json.loads((directory/'candidate-control.json').read_text())
    require(source_inventory(root) == protocol['source'], 'candidate_source_changed')
    require(sha(directory/'candidate-config.json') == CONFIG
            and sha(root/'src/plan/examples.jsonl') == CORPUS
            and len([x for x in (root/'src/plan/examples.jsonl').read_text().splitlines() if x.strip()]) == 238,
            'configuration_or_R0_corpus_changed')
    receipt = json.loads((directory/'source-test-receipt.json').read_text())
    require(sha(directory/'source-test-receipt.json') == protocol['source_test_receipt_sha256']
            and receipt['source'] == protocol['source'], 'candidate_source_tests_stale')
    require(not check_engine or not protocol['preparation_only'], 'full_source_tests_pending_no_model_calls')
    if not protocol['preparation_only']:
        validate_full_tests(root,receipt,directory/'test-launch.json',directory/'test-junit.xml',directory/'test-output.log')
    require(sha(directory/'raw-input-freeze.json') == protocol['raw_freeze_sha256'], 'raw_source_manifest_changed')
    service = json.loads((directory/'base-service-receipt.json').read_text())
    require(sha(directory/'base-service-receipt.json') == protocol['service_receipt_sha256']
            and base_service(service) == protocol['base_service'], 'base_service_receipt_changed')
    if check_engine:
        check_service(service)
    return paths
