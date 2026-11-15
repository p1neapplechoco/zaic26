"""Use the original private checkpoint writer with the exact matched inventory."""
import argparse
import hashlib
import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORIGINAL_SHA = '6b9e63280ddde59127ca06f5779c78384e516a295a9ac1bd5870c42691df8cc1'
PREFIX = 'experiments/v45-request-contract/2026-11-15/matched-coverage-v1/checkpoints'
CODE_PATHS = {
    'runtime/native_arm.py', 'runtime/support/protocol.py', 'runtime/support/run_study.py',
    'coverage-v1/worker.py', 'coverage-v1/launcher.py', 'build_candidate.py', 'rolling.py',
    'statistic.py', 'CANDIDATE.json', 'RESUME_PROTOCOL.md', 'resume_compare.py',
    'resume_checkpoint.py', 'compare_coverage.py',
    'runtime/matched_arm.py', 'runtime/matched_hints.py', 'context/MATCHED_HINTS.json',
    'context/VERIFIED_PARENT_AUDIT.json', 'MATCHED_PROTOCOL.md', 'matched_compare.py',
    'trace_compare.py', 'matched_checkpoint.py', 'verify_matched_archive.py',
    'matched_setup.py', 'coverage_worker.py', 'verify_resume_archive.py', 'INPUTS.json',
}


def original():
    path = HERE / 'resume_checkpoint.py'
    if hashlib.sha256(path.read_bytes()).hexdigest() != ORIGINAL_SHA:
        raise ValueError('original checkpoint helper pin differs')
    spec = importlib.util.spec_from_file_location('_matched_original_checkpoint', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.PREFIX = PREFIX
    module.CODE_PATHS = module.REQUIRED_CODE_PATHS = set(CODE_PATHS)
    return module


def payload_at(root):
    return original().payload_at(root)


def archive_bytes(payload):
    return original().archive_bytes(payload)


def main(root):
    return original().main(root)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    main(parser.parse_args().root)
