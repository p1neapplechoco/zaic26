"""Independent direct DEV160 grading after immutable three-arm terminal closure."""
from pathlib import Path, PurePosixPath
import collections
import hashlib
import importlib.util
import json
import sys
import tarfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[4]
RUNS = ROOT / 'research/goal096/runs'
OUT = Path(__file__).resolve().parent
ACTUAL = RUNS / 'dev160-operational-checkpoints-v1/terminal160-160-160-v1'
PACKET = RUNS / 'v66-native-full-packet-v1/actual-cold-v1'
TOOLS = RUNS / 'dev160-terminal-tools-v1'
REFERENCE = ROOT / 'data/train/answers.jsonl'
EXPECTED = {
    ACTUAL / 'pilot-bundle.tar.gz': 'c7310c65b0fdc08c86f6570c9f0ddf37c096b4976f442cfe001be62caad29398',
    ACTUAL / 'HF_UPLOAD_RECEIPT.json': '601c8f446e20112f202b14aa2c6934811d858af13f9083e27f8a458dba9b6fe5',
    PACKET / 'train30/PREPARATION.json': 'c2930a2c52b637ce8e66f2a46ec8e2456327e52ff063b819688df31bd1e6cce1',
    PACKET / 'service/MODEL_BEFORE_SERVICE.json': 'a00b3ada43390b9948460cfe5e8ae2a36596a9f3d6572ba26ce3decceb1aa2d1',
    TOOLS / 'terminal.py': '52389c12bc4f9f7542276c52e5c36a8402c573ff93069dfe69dd1285458f82e3',
    ROOT / 'scripts/score_public.py': 'dd1baae6dc1bb9d49bb48fc4507c12185bcb8886cb61254a517285a7e68674d3',
    ROOT / 'src/evaluator.py': '957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77',
    REFERENCE: '0b5fe9d13edf5fae306bda9cafaf699c06b639846c8e1d9e41c39a86d1160b3d',
}


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read(path):
    return json.loads(Path(path).read_bytes())


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def main():
    assert not (OUT / 'INDEPENDENT_SCORE.json').exists(), 'fresh independent score output'
    for path, pin in EXPECTED.items():
        assert sha(path) == pin, path.name
    terminal = module(TOOLS / 'terminal.py', 'reviewed_terminal_closure')
    checkpoint = read(ACTUAL / 'HF_UPLOAD_RECEIPT.json')
    reopened = read(ACTUAL / 'ROOT_DOWNLOAD_REOPEN.json')
    assert checkpoint['revision'] == reopened['revision'] == '31297fbcd66a94f810527bbb3bf4e1fbe92d943d'
    assert checkpoint['files'] == reopened['files'] and len(checkpoint['files']) == 3
    for name, value in checkpoint['files'].items():
        assert sha(ACTUAL / name) == value['sha256']
        assert (ACTUAL / name).stat().st_size == value['bytes']

    # Independently reopen all archive bytes; no extracted body is printed.
    with tarfile.open(ACTUAL / 'pilot-bundle.tar.gz') as archive:
        members = archive.getmembers()
        assert len(members) == len({m.name for m in members}) == 93
        assert all(m.isfile() and not PurePosixPath(m.name).is_absolute()
                   and '..' not in PurePosixPath(m.name).parts for m in members)
        mirror_pins = {}
        for member in members:
            checksum = hashlib.sha256(archive.extractfile(member).read()).hexdigest()
            path = ACTUAL / 'native-root' / member.name
            assert sha(path) == checksum
            mirror_pins[path] = checksum

    closed = terminal.close(ACTUAL / 'pilot-bundle.tar.gz', ACTUAL / 'HF_UPLOAD_RECEIPT.json',
        EXPECTED[ACTUAL / 'HF_UPLOAD_RECEIPT.json'], PACKET / 'train30/PREPARATION.json',
        PACKET / 'service/MODEL_BEFORE_SERVICE.json')
    questions = closed['questions']; assert len(questions) == 160
    arms = tuple(terminal.ARMS)
    assert set(closed['predictions']) == set(arms)
    # This is the first reference JSON decode. Unselected values remain opaque.
    spans = module(RUNS / 'dev160-source-repair-tools-v1/json_spans.py', 'held_reference_spans')
    selected_ids = {q['id'] for q in questions}
    labels = {}; seen = set(); selected_decoded = 0
    with REFERENCE.open('rb') as stream:
        for line in stream:
            text = line.decode('utf-8').strip()
            if not text:
                continue
            assert text.startswith('{') and spans.end(text, 0) == len(text)
            pairs = list(spans.members(text)); values = dict(pairs)
            assert len(pairs) == len(values) and 'id' in values
            qid = json.loads(values['id'])
            assert isinstance(qid, str) and qid and qid not in seen
            seen.add(qid)
            if qid in selected_ids:
                labels[qid] = json.loads(text); selected_decoded += 1
    assert len(seen) == 3000 and set(labels) == selected_ids and selected_decoded == 160
    scorer = module(ROOT / 'scripts/score_public.py', 'unchanged_direct_scorer')
    result = {}; signed = {}; scored_details = []
    for arm in arms:
        compared = scorer.compare(closed['predictions'][arm], list(labels.values()), questions, scope='all')
        assert compared['reference_n'] == compared['evaluated_n'] == 160
        assert compared['missing_predictions_scored_as_abstain'] == compared['missing_outside_scope_ignored'] == 0
        signed[arm] = {row['id']: row['score'] for row in compared['details']}
        assert len(signed[arm]) == 160 and set(signed[arm].values()) <= {-1, 0, 1}
        result[arm] = {key: compared[key] for key in ['all', 'by_business', 'by_type']}
        result[arm]['telemetry'] = closed['telemetry'][arm]
        for row in compared['details']:
            assert row['score'] == scorer.score_single_prediction(row['prediction'], row['reference'])
            scored_details.append({key: row[key] for key in ['id', 'business_id', 'reference_type', 'prediction_type', 'score']})
    pairs = {}
    for index, left in enumerate(arms):
        for right in arms[index + 1:]:
            delta = [signed[right][qid] - signed[left][qid] for qid in selected_ids]
            transitions = collections.Counter(f'{signed[left][qid]}->{signed[right][qid]}' for qid in selected_ids)
            pairs[left + '__' + right] = dict(n=160, transitions=dict(sorted(transitions.items())),
                signed_delta_sum=sum(delta), PA_delta=round(sum(delta) / 160, 6),
                improved=sum(v > 0 for v in delta), worsened=sum(v < 0 for v in delta), unchanged=sum(v == 0 for v in delta))
    protected = {**EXPECTED, **mirror_pins}
    for path in [ACTUAL / 'ROOT_TERMINAL_CLOSURE.json', ACTUAL / 'ROOT_DOWNLOAD_REOPEN.json',
                 ACTUAL / 'SNAPSHOT_META.json', ACTUAL / 'ARTIFACT_MANIFEST.json']:
        protected.setdefault(path, sha(path))
    assert all(sha(path) == pin for path, pin in protected.items())
    output = dict(status='PASS_INDEPENDENT_UNCHANGED_DIRECT_DEV160_GRADE', selected_per_arm=160,
        arms=result, paired=pairs, signed_scores=signed,
        reference_headers_scanned=3000, reference_selected_values_decoded=160, reference_unselected_values_decoded=0,
        scope='Frozen targeted DEV160 only; not full TRAIN/PUBLIC and not a selection result.',
        private_checkpoint_revision=checkpoint['revision'], bundle_sha256=EXPECTED[ACTUAL / 'pilot-bundle.tar.gz'],
        closure_reopened_before_reference_decoding=True, safe_unique_regular_members=93,
        primary_score_or_GRADING_read=False, unchanged_scorer_sha256=EXPECTED[ROOT / 'scripts/score_public.py'],
        unchanged_evaluator_sha256=EXPECTED[ROOT / 'src/evaluator.py'], unchanged_reference_sha256=EXPECTED[REFERENCE],
        protected_before_after={str(p.relative_to(ROOT)): pin for p, pin in sorted(protected.items())},
        protected_inputs_unchanged=True, native_model_HF_network_calls=0,
        selected_baseline_preserved=dict(V45_PUBLIC_PA=.931, V45_full_TRAIN_PA=.954))
    with (OUT / 'INDEPENDENT_SCORE.json').open('x') as stream:
        json.dump(output, stream, indent=2, allow_nan=False); stream.write('\n')
    print(json.dumps({'status': output['status'], 'arms': {arm: v['all'] for arm, v in result.items()},
                      'paired': pairs, 'receipt_sha256': sha(OUT / 'INDEPENDENT_SCORE.json')}, indent=2))


if __name__ == '__main__':
    main()
