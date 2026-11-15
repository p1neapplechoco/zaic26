"""Run frozen V45 conditional on one shared source-derived hint realization.

This is an explicit experimental input control, not a production grounding fix.
The original native runner and source58/source60 remain byte-for-byte unchanged.
"""
import argparse
from contextlib import contextmanager
import hashlib
import importlib
import importlib.util
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
NATIVE_SHA = 'be75f5ee7467b301a25ac90069bd3de995af48230b31efa5a696870abe724d9c'


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_hints(path, pin):
    return load_module('_controlled_source_hints', HERE / 'matched_hints.py').load(path, pin)


@contextmanager
def controlled(native, hints_path, hint_sha, *, source, split, prepared, helpers, cohort):
    source, split, prepared, helpers, hints_path = (
        Path(p).resolve() for p in (source, split, prepared, helpers, hints_path))
    checked = native.validate_source(source)
    questions = native.load_helpers(helpers)['run_study'].load_questions(split)
    frozen = load_hints(hints_path, hint_sha)
    original_snapshot = native.snapshot
    frozen.validate(checked['kind'], original_snapshot(source, split, prepared, helpers), questions, cohort)
    native.source_imports(source)
    sys.path.insert(0, str(source))
    try:
        pipeline = importlib.import_module('src.plan.pipeline').PlanPipeline
        native.source_imports(source)
        original_candidates = pipeline.candidates
        def candidates(self, question):
            return frozen.hints(question)
        def snapshot(*args, **kwargs):
            if native.sha(hints_path) != hint_sha:
                raise ValueError('matched hint artifact hash differs')
            value = original_snapshot(*args, **kwargs)
            value['fixed'].update({str(path): native.sha(path) for path in (
                Path(__file__).resolve(), HERE / 'matched_hints.py', hints_path)})
            return value
        pipeline.candidates, native.snapshot = candidates, snapshot
        try:
            yield
        finally:
            pipeline.candidates, native.snapshot = original_candidates, original_snapshot
    finally:
        sys.path.remove(str(source))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    parser.add_argument('--hints', type=Path, required=True)
    parser.add_argument('--hints-sha256', required=True)
    parser.add_argument('--cohort', choices=('train100', 'public1000'), required=True)
    controls, rest = parser.parse_known_args(argv)
    inputs = argparse.ArgumentParser(add_help=False)
    for name in ('source', 'split', 'prepared', 'helper-dir'):
        inputs.add_argument('--' + name, type=Path, required=True)
    paths, _ = inputs.parse_known_args(rest)
    native_path = HERE / 'native_arm.py'
    if hashlib.sha256(native_path.read_bytes()).hexdigest() != NATIVE_SHA:
        raise ValueError('original native runner pin differs')
    native = load_module('_controlled_original_native', native_path)
    with controlled(native, controls.hints, controls.hints_sha256, source=paths.source,
                    split=paths.split, prepared=paths.prepared, helpers=paths.helper_dir,
                    cohort=controls.cohort):
        return native.main(rest)


if __name__ == '__main__':
    sys.exit(main())
