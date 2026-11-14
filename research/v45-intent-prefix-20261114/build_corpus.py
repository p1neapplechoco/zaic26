"""R2 retrieval: immutable R0 bytes plus 24 independently recertified fictions."""
import argparse
from collections import Counter
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

BASE_SHA256 = '5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
CASES_SHA256 = '62e0a9cbb31b5210ff0dab812b5cd0769e7b93a80b9f3934f5780a2064b8a5cf'
FREEZE_SHA256 = '1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
FIELDS = ('business_id', 'question', 'as_of_date', 'plan')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines() if line.strip()]


def tree(root):
    files = list(Path(root).rglob('*'))
    if any(path.is_symlink() for path in files):
        raise ValueError('symlink in certified input tree')
    return {path.relative_to(root).as_posix(): sha(path) for path in sorted(files)
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc'}


def build_corpus(base_examples, cohort_dir, frozen_source, outputdir):
    base_examples, cohort, source, output = (Path(path).resolve() for path in
                                           (base_examples, cohort_dir, frozen_source, outputdir))
    if output.exists():
        raise ValueError('corpus output must be fresh')
    if any(output == path or output in path.parents or path in output.parents for path in (base_examples, cohort, source)):
        raise ValueError('corpus output must be separate from certified inputs')
    base_bytes = base_examples.read_bytes()
    if sha(base_examples) != BASE_SHA256 or not base_bytes.endswith(b'\n'):
        raise ValueError('original R0 byte hash or terminal newline mismatch')
    base = rows(base_examples)
    if len(base) != 238 or any(set(row) != set(FIELDS) for row in base):
        raise ValueError('expected original 238 four-field retrieval rows')
    cases_path = Path(__file__).with_name('cases.py')
    if sha(cases_path) != CASES_SHA256:
        raise ValueError('authored cases.py code changed')
    freeze_path = source / 'research/v45-goal/source-freeze.json'
    if sha(freeze_path) != FREEZE_SHA256:
        raise ValueError('frozen source manifest changed')
    freeze = json.loads(freeze_path.read_text())
    expected_source = {name: pin for name, pin in freeze.items() if name.startswith('src/')}
    source_pins = {'src/' + name: pin for name, pin in tree(source / 'src').items()}
    if len(source_pins) != 58 or source_pins != expected_source:
        raise ValueError('frozen 58-file source mismatch')
    certificate_path = cohort / 'certification.json'
    certificate = json.loads(certificate_path.read_text())
    if (certificate.get('native_process_exit') != 0 or certificate.get('case_count') != 24
            or certificate.get('certified_count') != 24 or certificate.get('model_calls') != 0):
        raise ValueError('native certification is incomplete or failed')
    if certificate.get('frozen_source_sha256') != source_pins:
        raise ValueError('certificate source differs from frozen executor')
    if tree(cohort / 'split') != certificate.get('input_sha256'):
        raise ValueError('certified split input hash mismatch')
    module_spec = importlib.util.spec_from_file_location('authored_intent_cases', cases_path)
    authored = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(authored)
    worlds = authored._worlds()
    for world in worlds:
        world['cases'] = authored._cases(world)
    authored_cases = [case for world in worlds for case in world['cases']]
    if rows(cohort / 'annotations.jsonl') != authored_cases:
        raise ValueError('annotations differ from independently regenerated authored cases')
    expected_references = [{'id':case['id'], **authored._reference(case, world['sales'])[0]}
                           for world in worlds for case in world['cases']]
    if rows(cohort / 'references.jsonl') != expected_references:
        raise ValueError('references differ from independently regenerated raw-row oracle')
    expected_ids = {case['id'] for case in authored_cases}
    checks = certificate.get('cases', [])
    if len(checks) != 24 or {check['id'] for check in checks} != expected_ids:
        raise ValueError('certification case coverage differs from authored cohort')
    raw_references = {row['id']: {key:value for key,value in row.items() if key != 'id'} for row in expected_references}
    if any(check.get('reference_matches') is not True or check.get('alternative_differs') is not True
           or check.get('target_result') != raw_references[check['id']] for check in checks):
        raise ValueError('certification case evidence does not match independent raw oracle')
    teachers = [{**{key:case[key] for key in FIELDS if key != 'plan'}, 'plan':case['correct_plan']} for case in authored_cases]
    holdout = set(json.loads((source / 'src/plan/splits.json').read_text())['holdout'])
    base_businesses, teacher_businesses = ({row['business_id'] for row in group} for group in (base, teachers))
    if len(teachers) != 24 or len(holdout) != 10 or teacher_businesses & (base_businesses | holdout):
        raise ValueError('fictional teachers overlap R0 or original TRAIN100 holdout businesses')
    if any(not row['business_id'].startswith('fictional_') or row['plan']['type'] in {'unanswerable', 'unsupported'} for row in teachers):
        raise ValueError('new teachers must be executable fictional cases')
    protected = {str(path):sha(path) for path in (base_examples,cases_path,freeze_path,certificate_path,
                 cohort/'annotations.jsonl',cohort/'references.jsonl',cohort/'split/questions.jsonl',cohort/'split/rulebook.md')}
    with tempfile.TemporaryDirectory(prefix='v45-corpus-recert-') as temporary:
        temporary = Path(temporary)
        regenerated = temporary / 'cohort'
        authored._write_split(regenerated / 'split', worlds, cohort / 'split/rulebook.md')
        if tree(regenerated / 'split') != certificate['input_sha256']:
            raise ValueError('certified raw source/questions differ from regenerated authored sources')
        payload = temporary / 'worlds.json'
        authored._json(payload, worlds)
        command = [sys.executable, '-I', str(cases_path), '--certify', str(regenerated), str(source), str(payload), str(temporary/'work')]
        process = subprocess.run(command, cwd=source, capture_output=True, text=True, timeout=240)
        if process.returncode != 0:
            raise RuntimeError('native corpus recertification failed: ' + process.stderr[-6000:])
        recert_path = regenerated / 'certification.json'
        recert_bytes = recert_path.read_bytes()
        recert = json.loads(recert_path.read_text())
        if recert.get('certified_count') != 24 or recert.get('frozen_source_sha256') != source_pins:
            raise ValueError('native corpus recertification evidence mismatch')
        reexecution = {'process_exit':process.returncode, 'certified_count':24, 'certificate_sha256':sha(recert_path),
                       'raw_reference_matches':24, 'distinct_executable_alternatives':24,
                       'source_perturbations_checked':sum(len(row['perturbations']) for row in recert['cases'])}
    if protected != {path:sha(path) for path in protected} or source_pins != {'src/'+name:pin for name,pin in tree(source/'src').items()} or tree(cohort/'split') != certificate['input_sha256']:
        raise ValueError('protected input changed during corpus construction')
    lines = [encoded(row) + b'\n' for row in teachers]
    combined = base_bytes + b''.join(lines)
    if not combined.startswith(base_bytes) or len(combined.splitlines()) != 262:
        raise ValueError('corpus count or unchanged R0 prefix mismatch')
    output.mkdir(parents=True)
    examples_path, manifest_path = output/'examples.jsonl', output/'manifest.json'
    examples_path.write_bytes(combined)
    (output/'native-reexecution-certification.json').write_bytes(recert_bytes)
    reexecution['certificate_path'] = str(output/'native-reexecution-certification.json')
    manifest = {'corpus_id':'R2-R0-238-plus-intent-fictional-24', 'row_count':262, 'base_count':238, 'new_count':24,
        'examples_sha256':sha(examples_path), 'base_sha256':BASE_SHA256, 'base_prefix_bytes':len(base_bytes),
        'base_bytes_unchanged':True, 'legacy_unanswerable_rows_preserved':sum(row['plan']['type']=='unanswerable' for row in base),
        'new_teacher_families':dict(Counter(case['family'] for case in authored_cases)),
        'new_teacher_business_ids':sorted(teacher_businesses), 'TRAIN100_holdout_business_ids':sorted(holdout),
        'disjoint_from_R0_and_TRAIN100':True, 'protected_input_sha256':protected, 'frozen_source_sha256':source_pins,
        'certified_split_sha256':certificate['input_sha256'], 'builder_sha256':sha(Path(__file__)),
        'native_reexecution':reexecution,
        'teacher_rows':[{'case_id':case['id'], 'business_id':case['business_id'], 'family':case['family'],
                         'jsonl_line_sha256':hashlib.sha256(line).hexdigest(),
                         'plan_sha256':hashlib.sha256(encoded(case['correct_plan'])).hexdigest()}
                        for case,line in zip(authored_cases,lines)],
        'model_calls':0, 'training_runs':0,
        'scope':'Original R0 plus new authored group-count, quantity/order ranking and period cases; distinct from old R1-18/V46.',
        'limitation':'Executable synthetic retrieval curriculum; no claim of improved TRAIN or public performance.'}
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return {'examples':str(examples_path), 'manifest':str(manifest_path)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('base-examples','cohort-dir','frozen-source','out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build_corpus(args.base_examples,args.cohort_dir,args.frozen_source,args.out)))


if __name__ == '__main__':
    main()
