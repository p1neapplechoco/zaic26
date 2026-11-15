"""Add matched-context binding to the unchanged terminal archive verifier."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile

HERE = Path(__file__).resolve().parent
ORIGINAL_SHA = '041b125f8c0d939ac53edd3310fdacb1f20eeddd3d3422aa8e4e996d5a3c498c'
CHECKPOINT_SHA = '6b9e63280ddde59127ca06f5779c78384e516a295a9ac1bd5870c42691df8cc1'
HINT_HELPER_SHA = '9cd96ac647e668d68a335dfc775f8e4d8a51e9808612cb096ec73f3297ba1924'
PREFIX = 'experiments/v45-request-contract/2026-11-15/matched-coverage-v1/checkpoints'
HINTS = 'context/MATCHED_HINTS.json'
PARENT = 'context/VERIFIED_PARENT_AUDIT.json'
CODE_PATHS = {
    'runtime/native_arm.py', 'runtime/support/protocol.py', 'runtime/support/run_study.py',
    'coverage-v1/worker.py', 'coverage-v1/launcher.py', 'build_candidate.py', 'rolling.py',
    'statistic.py', 'CANDIDATE.json', 'RESUME_PROTOCOL.md', 'resume_compare.py',
    'resume_checkpoint.py', 'compare_coverage.py',
    'runtime/matched_arm.py', 'runtime/matched_hints.py', HINTS, PARENT,
    'MATCHED_PROTOCOL.md', 'matched_compare.py', 'trace_compare.py', 'matched_checkpoint.py',
    'verify_matched_archive.py', 'matched_setup.py', 'coverage_worker.py', 'verify_resume_archive.py', 'INPUTS.json',
}
HISTORICAL_CODE_PATHS = CODE_PATHS - {'INPUTS.json'}


def pinned_module(path, expected_sha, name):
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected_sha:
        raise ValueError('original or matched helper pin differs')
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def original():
    return pinned_module(HERE / 'verify_resume_archive.py', ORIGINAL_SHA, '_matched_original_verifier')


def hint_helper():
    path = HERE / 'runtime/matched_hints.py'
    if not path.is_file():
        path = HERE / 'matched_hints.py'
    return pinned_module(path, HINT_HELPER_SHA, '_matched_archive_hints')


def verify(archive_path, pointer, expected_code_receipt):
    legacy = original()
    legacy.PREFIX = PREFIX
    legacy.CAPTURE_NAMES = legacy.CAPTURE_NAMES | {HINTS, PARENT}
    code = legacy.pin_map(legacy.json_object(legacy.bounded_file(expected_code_receipt)))
    legacy.require(set(code) in (CODE_PATHS, HISTORICAL_CODE_PATHS), 'expected code receipt inventory must be exact')
    legacy.CODE_PATHS = set(code)
    legacy.require(code['verify_resume_archive.py'] == ORIGINAL_SHA
        and code['resume_checkpoint.py'] == CHECKPOINT_SHA
        and code['runtime/matched_hints.py'] == HINT_HELPER_SHA, 'loaded helper code pins differ')
    blobs = {}
    decode = legacy.json_object

    def capture(blob):
        value = decode(blob)
        checksum = legacy.digest(blob)
        if checksum in (code[HINTS], code[PARENT]):
            blobs[checksum] = bytes(blob)
        return value

    legacy.json_object = capture
    try:
        result = legacy.verify(archive_path, pointer, expected_code_receipt)
    finally:
        legacy.json_object = decode
    legacy.require(all(code[name] in blobs for name in (HINTS, PARENT)), 'matched context bytes are missing')
    helper = hint_helper()
    legacy.require(all(code.get(name) == pin for name, pin in helper.RUNTIME.items()), 'original runtime pins differ')
    with tempfile.TemporaryDirectory(prefix='matched-hints-verify-') as directory:
        path = Path(directory) / 'hints.json'
        path.write_bytes(blobs[code[HINTS]])
        helper.load(path, code[HINTS])
    artifact, parent = (helper.parse(blobs[code[name]]) for name in (HINTS, PARENT))
    legacy.require(artifact['verified_audit_sha256'] == code[PARENT]
        and artifact['parent'] == {name: parent.get(name) for name in artifact['parent']}, 'hint parent receipt differs')
    legacy.require(parent.get('status') == 'VERIFIED_TERMINAL_SOURCE_ARCHIVE'
        and parent.get('phase') == 'COMPLETE' and parent.get('actual_worker_exit_recorded') is True
        and parent.get('code_pins_unchanged') is True and type(parent.get('model_calls')) is int
        and parent['model_calls'] == 0 and parent.get('questions_completed') == legacy.COUNTS
        and parent.get('source_file_counts') == result['source_file_counts']
        and parent.get('baseline_freeze_sha256') == legacy.BASELINE_FREEZE_SHA
        and parent.get('candidate_freeze_sha256') == legacy.CANDIDATE_FREEZE_SHA
        and parent.get('candidate_manifest_sha256') == legacy.CANDIDATE_SHA
        and parent.get('configuration_sha256') == legacy.CONFIG_SHA, 'verified original parent lineage differs')
    parent_files = legacy.pin_map(parent.get('files_sha256'))
    for arm, prefix in (('baseline', 'baseline-source/src/'), ('candidate', 'source/src/')):
        source = {name.removeprefix(prefix): pin for name, pin in result['files_sha256'].items()
                  if name.startswith(prefix)}
        old_source = {name.removeprefix(prefix): pin for name, pin in parent_files.items()
                      if name.startswith(prefix)}
        legacy.require(source == old_source == artifact['sources'][arm], 'matched source maps differ from parent')
    legacy.require(all(parent_files.get(name) == code[name] for name in helper.RUNTIME), 'parent runtime pins differ')
    for name in ('raw_sha256', 'prepared_sha256'):
        legacy.require(parent.get(name) == result[name], 'parent matched input hashes differ')
    for cohort, binding in artifact['cohorts'].items():
        legacy.require(binding['split'] == result['raw_sha256'][cohort]
            and binding['prepared'] == result['prepared_sha256'][cohort], 'hint matched input hashes differ')
        for arm, names in binding['parent_files_sha256'].items():
            legacy.require(all(parent_files.get(f'coverage-v1/runs/{cohort}-{arm}/{name}') == pin
                for name, pin in names.items()), 'hint parent journal binding differs')
    result['matched_context'] = {'hint_sha256': code[HINTS],
        'parent_audit_sha256': code[PARENT], 'parent_archive_sha256': parent['archive_sha256'],
        'matched_hints_sha256': HINT_HELPER_SHA, 'original_verifier_sha256': ORIGINAL_SHA}
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--pointer', type=Path, required=True)
    parser.add_argument('--code-receipt', type=Path, required=True)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    try:
        result = verify(args.archive, args.pointer, args.code_receipt)
    except (ValueError, OSError) as error:
        parser.exit(1, f'Matched archive verification failed: {error}\n')
    rendered = json.dumps(result, indent=2, allow_nan=False) + '\n'
    if args.output:
        args.output.write_text(rendered)
    else:
        print(rendered, end='')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
