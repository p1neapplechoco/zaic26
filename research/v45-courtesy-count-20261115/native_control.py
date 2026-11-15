"""Admit a pure courtesy source58 while retaining original baseline hint provenance."""
import argparse
from contextlib import contextmanager
import hashlib
import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
NATIVE_SHA = 'be75f5ee7467b301a25ac90069bd3de995af48230b31efa5a696870abe724d9c'
MATCHED_SHA = 'd36739b9e73458f56a2a687ad1f368946b30355796af8d129726a18fabffc73e'
HINT_HELPER_SHA = '9cd96ac647e668d68a335dfc775f8e4d8a51e9808612cb096ec73f3297ba1924'


def require(ok, message):
    if not ok: raise ValueError(message)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_source(native, parent_source, candidate_manifest, candidate_manifest_sha256, source, *, original_validate=None):
    """The parent authenticates only itself; the approved manifest admits the child."""
    parent, source, manifest = map(lambda p: Path(p).resolve(), (parent_source, source, candidate_manifest))
    require(sha(manifest) == candidate_manifest_sha256, 'approved candidate manifest pin differs')
    checked = (original_validate or native.validate_source)(parent)
    require(checked['kind'] == 'baseline' and checked['source_file_count'] == 58, 'original parent source58 required')
    declared = native.read(manifest)
    original = checked['source_files']
    files = declared.get('files_sha256')
    expected = {'baseline_freeze_sha256': native.FREEZE_SHA, 'configuration_sha256': native.CONFIG_SHA,
        'corpus_sha256': native.POOL_SHA, 'production_files': 58, 'modified': ['src/plan/intent.py'],
        'added': [], 'cache_version': 8, 'semantic_version': 36}
    require(isinstance(files, dict) and set(files) == {'src/'+n for n in original}
        and all(declared.get(k) == v for k,v in expected.items())
        and {n for n in original if files['src/'+n] != original[n]} == {'plan/intent.py'},
        'candidate must change only approved intent in original source58')
    if source == parent: return checked
    actual = native.input_tree(source/'src', source=True)
    require(actual == {n.removeprefix('src/'): pin for n,pin in files.items()}
        and native.read(source/'source-freeze.json') == files
        and sha(source/'candidate.json') == candidate_manifest_sha256, 'actual candidate source58 or freeze differs')
    require(native.sha(source/'research/v45-goal/source-freeze.json') == native.FREEZE_SHA
        and native.sha(source/'research/v45-goal/candidate-config.json') == native.CONFIG_SHA
        and native.sha(source/'src/plan/examples.jsonl') == native.POOL_SHA, 'original candidate config/R0 lineage differs')
    return {**checked, 'kind': 'candidate', 'source_files': actual, 'source_file_count': len(actual)}


def annotate(row, q, kind):
    contract = row.get('contract') or {}; fields = contract.get('fields') or {}
    values = {'measure': 'debt_left', 'period': {'kind': 'until', 'date': q['as_of_date']},
        'grouping': 'customer', 'output': {'type': 'number', 'output': 'count'}, 'predicates': []}
    predicates = fields.get('predicates') or {}
    if (kind == 'candidate' and q['question'].casefold().startswith('cho hỏi ')
            and contract.get('origin') == 'deterministic'
            and all(fields.get(k, {}).get('state') == 'known' and fields[k].get('value') == v for k,v in values.items())
            and predicates.get('exact') is True and predicates.get('debt_snapshot_cutoff') == q['as_of_date']):
        row['new_proof_names'].append('courtesy.debt_count')
    return row


@contextmanager
def controlled(native, matched, *, parent_source, candidate_manifest, candidate_manifest_sha256,
               hints, hints_sha256, cohort, source, split, prepared, helpers):
    parent, manifest, hints, source, split, prepared, helpers = map(lambda p: Path(p).resolve(),
        (parent_source, candidate_manifest, hints, source, split, prepared, helpers))
    require(sha(native.__file__) == NATIVE_SHA and sha(matched.__file__) == MATCHED_SHA
        and sha(Path(matched.__file__).with_name('matched_hints.py')) == HINT_HELPER_SHA, 'immutable native/matched helpers differ')
    old_validate, old_snapshot, old_case, old_hints = native.validate_source, native.snapshot, native.coverage_case, matched.load_hints

    def admit(selected):
        return validate_source(native, parent, manifest, candidate_manifest_sha256, selected, original_validate=old_validate)

    checked = admit(source)
    require(sha(hints) == hints_sha256, 'shared hint artifact pin differs')
    control_pins = {Path(__file__).resolve(): sha(__file__), manifest: candidate_manifest_sha256,
                    hints: hints_sha256, parent/'research/v45-goal/source-freeze.json': native.FREEZE_SHA}

    class ChildHints:
        def __init__(self, cache): self.cache = cache

        def validate(self, kind, actual, questions, selected_cohort):
            admitted = admit(source)
            require(kind == admitted['kind'] and actual['source'] == admitted['source_files'], 'actual execution source map differs')
            origin = old_snapshot(parent, split, prepared, helpers)
            require(actual['split'] == origin['split'] and actual['prepared'] == origin['prepared'], 'hint origin inputs differ')
            # This is an origin-only validation. The actual child map stays in its own snapshot.
            self.cache.validate('baseline', origin, questions, selected_cohort)

        def hints(self, q): return self.cache.hints(q)

    def snapshot(selected, *args, **kwargs):
        admit(selected)
        require(all(sha(path) == pin for path,pin in control_pins.items()), 'courtesy controls or shared hints changed')
        value = old_snapshot(selected, *args, **kwargs)
        value['fixed'].update({str(path): pin for path,pin in control_pins.items()})
        return value

    def coverage_case(pipe, q, *args, **kwargs):
        return annotate(old_case(pipe, q, *args, **kwargs), q, checked['kind'])

    native.validate_source, native.snapshot, native.coverage_case = admit, snapshot, coverage_case
    matched.load_hints = lambda path,pin: ChildHints(old_hints(path,pin))
    try:
        with matched.controlled(native, hints, hints_sha256, source=source, split=split,
                prepared=prepared, helpers=helpers, cohort=cohort):
            yield native
    finally:
        native.validate_source, native.snapshot, native.coverage_case = old_validate, old_snapshot, old_case
        matched.load_hints = old_hints


def pinned_module(name, path, pin):
    require(sha(path) == pin, 'immutable runtime helper pin differs')
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    for name in ('parent-source', 'candidate-manifest', 'hints'): parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--candidate-manifest-sha256', required=True)
    parser.add_argument('--hints-sha256', required=True)
    parser.add_argument('--cohort', choices=('train100','public1000'), required=True)
    controls, rest = parser.parse_known_args(argv)
    inputs = argparse.ArgumentParser(add_help=False)
    for name in ('source','split','prepared','helper-dir'): inputs.add_argument('--'+name, type=Path, required=True)
    paths, _ = inputs.parse_known_args(rest)
    native = pinned_module('_courtesy_original_native', HERE/'native_arm.py', NATIVE_SHA)
    matched = pinned_module('_courtesy_original_matched', HERE/'matched_arm.py', MATCHED_SHA)
    with controlled(native, matched, **vars(controls), source=paths.source, split=paths.split,
            prepared=paths.prepared, helpers=paths.helper_dir):
        return native.main(rest)


if __name__ == '__main__': raise SystemExit(main())
