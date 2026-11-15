"""Strict source-only coverage conditional on one frozen source-hint realization."""
import argparse
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path, PurePosixPath
import re
from types import FunctionType

HERE = Path(__file__).resolve().parent
RESUME_SHA = 'dfe44de7d26c211a25c80a7a970d2f41515d4a4616f30108f82128569903a44b'
TRACE_SHA = '32133f31f73e6e52cc708f628718f1ccb469eeb998b7fd0328709b6bd74ff239'
CONTROLS = ('runtime/matched_arm.py', 'runtime/matched_hints.py', 'context/MATCHED_HINTS.json')
REQUIRED = set(CONTROLS) | {'runtime/native_arm.py', 'runtime/support/protocol.py',
    'runtime/support/run_study.py', 'context/VERIFIED_PARENT_AUDIT.json', 'INPUTS.json', 'CANDIDATE.json'}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read(path):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            require(key not in value, 'duplicate JSON key')
            value[key] = item
        return value
    return json.loads(Path(path).read_bytes(), object_pairs_hook=unique)


def safe_name(name):
    require(isinstance(name, str) and name and '\\' not in name and '\x00' not in name,
            'unsafe receipt path name')
    relative = PurePosixPath(name)
    require(not relative.is_absolute() and relative.as_posix() == name
            and all(part not in {'', '.', '..'} for part in name.split('/')), 'unsafe receipt path name')
    return relative


def member(root, name):
    relative = safe_name(name)
    path = root
    for part in relative.parts:
        path = path / part
        require(not path.is_symlink(), 'receipt path symlink forbidden')
    require(path.resolve().is_relative_to(root), 'receipt path escapes root')
    return path


def verify_code(root):
    path = member(root, 'CODE.json')
    receipt = read(path)
    require(isinstance(receipt, dict) and REQUIRED <= set(receipt), 'required CODE bindings differ')
    for name, pin in receipt.items():
        require(isinstance(pin, str) and re.fullmatch('[0-9a-f]{64}', pin), 'invalid CODE hash pin')
        target = member(root, name)
        require(target.is_file() and sha(target) == pin, 'CODE file hash pin differs: ' + name)
    return receipt, sha(path)


def module_at(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def historical_policy(resume, trace):
    namespace, derived_sha = resume.historical_validator()
    # Isolate the original recursion before replacing its global function name.
    latency_globals = dict(namespace)
    latency = FunctionType(namespace['without_latency'].__code__, latency_globals, 'without_latency')
    latency_globals['without_latency'] = latency
    def native_policy(value):
        return latency(trace.normalize_native_result(value))
    namespace['without_latency'] = native_policy
    resume.historical_validator = lambda: (namespace, derived_sha)
    return namespace, native_policy


def compare(root, *, parent_study, config_path, baseline_freeze):
    root, parent_study = (Path(path).resolve() for path in (root, parent_study))
    receipt, code_sha = verify_code(root)
    require(sha(HERE / 'resume_compare.py') == RESUME_SHA, 'immutable resume comparator pin differs')
    require(sha(HERE / 'trace_compare.py') == TRACE_SHA, 'trace helper pin differs')
    resume = module_at(HERE / 'resume_compare.py', '_matched_strict_resume')
    trace = module_at(HERE / 'trace_compare.py', '_matched_direct_trace')
    validator, native_policy = historical_policy(resume, trace)
    result = resume.compare(root / 'coverage-v1', code_receipt=root / 'CODE.json',
                            config_path=config_path, baseline_freeze=baseline_freeze)

    hints_module = module_at(member(root, 'runtime/matched_hints.py'), '_matched_frozen_hints')
    hints_path = member(root, 'context/MATCHED_HINTS.json')
    frozen = hints_module.load(hints_path, receipt['context/MATCHED_HINTS.json'])
    artifact = hints_module.parse(hints_path.read_bytes())
    audit = hints_module.parse(member(root, 'context/VERIFIED_PARENT_AUDIT.json').read_bytes())
    audit_sha = receipt['context/VERIFIED_PARENT_AUDIT.json']
    require(artifact['verified_audit_sha256'] == audit_sha, 'matched hints parent audit hash differs')
    require(audit.get('status') == 'VERIFIED_TERMINAL_SOURCE_ARCHIVE'
            and audit.get('actual_worker_exit_recorded') is True and audit.get('phase') == 'COMPLETE'
            and type(audit.get('model_calls')) is int and audit['model_calls'] == 0
            and audit.get('code_pins_unchanged') is True
            and audit.get('source_file_counts') == {'baseline': 58, 'candidate': 60}
            and audit.get('questions_completed') == {f'{c}-{a}': n for c, n in validator['COHORTS'].items()
                for a in validator['ARMS']}, 'verified parent terminal audit differs')
    require(artifact['parent'] == {key: audit.get(key) for key in artifact['parent']},
            'matched hints parent archive locator differs')
    parent_files = hints_module.pins(audit.get('files_sha256'))
    for name in parent_files:
        safe_name(name)

    parent_payloads = {}
    def parent_member(name):
        path = member(parent_study, name)
        require(path.is_file(), 'verified parent archive member is missing: ' + name)
        payload = path.read_bytes()
        require(hashlib.sha256(payload).hexdigest() == parent_files.get(name),
                'verified parent archive member hash differs: ' + name)
        parent_payloads[name] = payload

    require(receipt['INPUTS.json'] == parent_files.get('INPUTS.json'), 'original INPUTS metadata pin differs')
    parent_member('INPUTS.json')
    for name in ('worker-launch.json', 'worker-exit.json', 'state.json', 'arm-exits.json'):
        parent_member('coverage-v1/' + name)
    reproduced = {}
    for cohort, count in validator['COHORTS'].items():
        parent_rows = {}
        for arm in validator['ARMS']:
            relative = f'coverage-v1/runs/{cohort}-{arm}/'
            for name in ('study.json', 'coverage.jsonl'):
                pin = artifact['cohorts'][cohort]['parent_files_sha256'][arm][name]
                require(pin == parent_files.get(relative + name), 'parent journal artifact binding differs')
                parent_member(relative + name)
            parent_rows[arm] = [hints_module.parse(line) for line in
                parent_payloads[relative + 'coverage.jsonl'].splitlines()]
            manifest = read(root / relative / 'study.json')
            rows = [hints_module.parse(line) for line in (root / relative / 'coverage.jsonl').read_bytes().splitlines()]
            questions = [row['question_metadata'] for row in rows]
            for key in ('protected_before', 'protected_after'):
                snapshot = deepcopy(manifest[key])
                for name in CONTROLS:
                    binding = str(root / name)
                    require(snapshot['fixed'].get(binding) == receipt[name],
                            'matched control fixed binding differs: ' + name)
                    del snapshot['fixed'][binding]
                frozen.validate(arm, snapshot, questions, cohort)
            require(all(row['candidate_hints'] == frozen.hints(row['question_metadata']) for row in rows),
                    'coverage candidate hints differ from shared realization')
            if arm == 'baseline':
                require(len(parent_rows[arm]) == len(rows) == count, 'full parent baseline cohort differs')
                for old, new in zip(parent_rows[arm], rows):
                    old, new = deepcopy(old), deepcopy(new)
                    for row in (old, new):
                        if 'native_result' in row:
                            row['native_result'] = native_policy(row['native_result'])
                    require(old == new, 'parent baseline reproduction differs: ' + new['id'])
                reproduced[cohort] = len(rows)
    require(verify_code(root) == (receipt, code_sha), 'CODE receipt changed during comparison')
    result['matched_input_control'] = {
        'matched_hints_sha256': receipt['context/MATCHED_HINTS.json'],
        'verified_parent_audit_sha256': audit_sha,
        'parent_baseline_reproduction_counts': reproduced,
        'trace_policy': 'Only full unordered direct source_plan GROUP BY 1 SQL trace row permutations; original latency policy.',
        'trace_helper_sha256': TRACE_SHA, 'code_receipt_sha256': code_sha,
        'matched_arm_sha256': receipt['runtime/matched_arm.py'],
        'matched_hints_code_sha256': receipt['runtime/matched_hints.py'],
        'matched_comparator_sha256': sha(Path(__file__)),
    }
    result['limits'].append('Conditional on one shared source-derived hint realization; source-only coverage measures no answer quality.')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--parent-study', type=Path, required=True)
    parser.add_argument('--config-path', type=Path, required=True)
    parser.add_argument('--baseline-freeze', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(compare(args.root, parent_study=args.parent_study, config_path=args.config_path,
                             baseline_freeze=args.baseline_freeze), ensure_ascii=False, indent=2, allow_nan=False))
