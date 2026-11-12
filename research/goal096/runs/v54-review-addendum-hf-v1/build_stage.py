"""Bounded local staging of review negatives and V54 CPU evidence; no upload."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib, importlib.util, json, tarfile
from io import BytesIO

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
PARENT = ROOT / 'research/goal096/runs/v53-structural-r2/hf-essential-control-v1/build_stage.py'
spec = importlib.util.spec_from_file_location('previous_stage_helpers', PARENT)
helpers = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helpers)


def pin(data):
    return {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}


def main():
    inputs, payload, groups = {}, {}, {}

    def read(name):
        helpers.safe_name(name)
        path = ROOT / name
        assert path.is_file() and not path.is_symlink()
        assert path.name not in {'answers.jsonl', 'questions.jsonl', 'OFFICIAL_SCORE.private.json'}
        assert not path.name.endswith('.private.jsonl')
        # The sole private-named file is arm metadata, never original IDs or answers.
        if path.name.endswith('.private.json'):
            assert path.name == 'ORIGIN_MAP.private.json'
            value = json.loads(path.read_bytes())
            assert len(value) == 97 and all(set(row) == {'case', 'arm', 'requirement_index'}
                and row['arm'] in {'B', 'C'} for rows in value.values() for row in rows)
        data = path.read_bytes()
        inputs[name] = pin(data)
        return data

    def bundle(target, base, names):
        members = {name: read(str(Path(base) / name)) for name in names}
        assert 0 < len(members) <= 100
        payload[target] = helpers.packed(members)
        groups[target] = {name: pin(data) for name, data in members.items()}

    run = 'research/goal096/runs/v53-structural-r2'
    research = 'research/goal096/runs/v53-research'
    payload['v54/source-capsule.tar.xz'] = read('research/goal096/candidate-v54-debt-alias.tar.xz')
    assert pin(payload['v54/source-capsule.tar.xz'])['sha256'] == '96f55aa589054009cdf7ae7d6d1bcf73d7c5cbae750f43772b833327a557d658'
    bundle('v54/full-CPU-proof.tar.gz', 'research/goal096/runs/v54-debt-alias-full', [
        'VERIFICATION.json', 'REPORT.md', 'REVIEW.md', 'SOURCE_PARITY.json', 'TEST_SUPPORT.json',
        'PARENT_PROTECTION.json', 'EXPORT_RECEIPT.json', 'environment.json',
        'focused-launch.json', 'focused-result.json', 'focused.log', 'focused.xml',
        'full-launch.json', 'full-result.json', 'full.log', 'full.xml',
        'post-focused-parity.json', 'pre-full-parity.json', 'post-full-parity.json',
        'build_candidate.py', 'verify_capsule.py', 'seal_verification.py', 'add_test_support.py'])
    bundle('v54/curated-metadata.tar.gz', 'research/v54-goal', [
        'BUILD.json', 'DERIVATION.json', 'FULL_SUITE_VERIFICATION.json', 'PARENT_PRESERVATION.json',
        'README.md', 'SOURCE_REVIEW.md', 'candidate-config.json', 'source-freeze.json'])
    bundle('analysis/historical-paired-no-causal-credit.tar.gz', run + '/historical-paired-analysis', [
        'REPORT.md', 'COUNTS.json', 'VERIFICATION.json', 'PROJECTION.json', 'RUNTIME_COMPARISON.json', 'analyze.py'])
    bundle('recognition/protocol-v4-source-controls.tar.gz', research + '/dev24-recognition-tools-v4', [
        'recognition_protocol_v4.py', 'recognition_core.py', 'recognition_renderer.py',
        'schema-v4.json', 'test_protocol_v4.py', 'red.xml', 'green.xml', 'green.log',
        'PROPOSAL.json', 'PROTOCOL.md', 'SOURCE_PINS.json', 'VERIFICATION.json'])
    bundle('recognition/decoder-diagnosis.tar.gz', research + '/decoder-canary-v1', [
        'FREEZE.json', 'RESULT.json', 'launch.json', 'worker.py', 'worker.log', 'native_llm.py',
        'request-canary_pattern_v1-direct.json', 'response-canary_pattern_v1-direct.json',
        'request-canary_enum_v1-direct.json', 'response-canary_enum_v1-direct.json',
        'offline-compile.out', 'wire-pattern-probe.out'])
    smoke = ROOT / research / 'recognition-native-smoke-v4'
    smoke_names = ['FREEZE.json', 'RESULT.json', 'launch.json', 'worker.py', 'worker.log',
                   'native_llm.py', 'schema.json', 'CASES.json', 'EXPECTED.offline.json', 'OFFLINE_CHECK.json']
    smoke_names += sorted(p.name for p in smoke.glob('request-*.json'))
    smoke_names += sorted(p.name for p in smoke.glob('response-*.json'))
    bundle('recognition/fictional-calibration-v4.tar.gz', research + '/recognition-native-smoke-v4', smoke_names)
    payload['recognition/matched48-terminal.tar.gz'] = read(run + '/recognition-run-v4/terminal-v1.tar.gz')
    assert pin(payload['recognition/matched48-terminal.tar.gz'])['sha256'] == '77df50757c643df4dbe4f3733512e7ec43fe24688bea9ba28707c8eea2d5547f'
    bundle('recognition/context-freeze.tar.gz', run + '/review-contexts', ['CASES.json.gz', 'FREEZE.json', 'freeze_contexts.py'])
    bundle('recognition/blind-judgments.tar.gz', run + '/blind-adjudication', [
        'a.json', 'b.json', 'a-claims.json', 'b-claims.json', 'a-secondary-audit.json',
        'b-secondary-audit.json', 'a-review.md', 'b-review.md', 'a-claims-review.md',
        'b-claims-review.md', 'b-secondary-audit.md'])
    bundle('recognition/sealed-analysis.tar.gz', run + '/recognition-run-v4', [
        'FREEZE.json', 'EXPORT.json', 'BLINDING_VERIFICATION.json', 'BLINDED_REQUIREMENTS.json',
        'ORIGIN_MAP.private.json', 'analysis/aggregate.py', 'analysis/RESULT.json'])
    bundle('native/public-source-preparation.tar.gz', 'research/goal096/runs/public-native-preparation-v1', [
        'worker.py', 'publish-receipt-v2.py', 'PREPARATION.json', 'public-preparation-v1.log',
        'public-preparation-status-v1-failed.json', 'public-preparation-receipt-v2-launch.json',
        'public-preparation-receipt-v2.log', 'public-preparation-status.json'])
    bundle('release/summary.tar.gz', 'research/goal096', [
        'V53_RECOGNITION_RESULT.json', 'V54_FULL_SUITE_VERIFICATION.json', 'V54_SOURCE_FIXES.md',
        'STATE.json', 'HF_NATIVE_TRAIN_CACHE_UPLOAD_RECEIPT.json', 'HF_V53_R2_DEV24_UPLOAD_RECEIPT.json'])
    payload['control/build_stage.py'] = Path(__file__).read_bytes()
    payload['control/prior-stage-helpers.py'] = PARENT.read_bytes()
    scope = {'status': 'staged_no_upload', 'input_files': inputs, 'compressed_groups': groups,
             'selected_public': {'candidate': 'V45', 'PA': 0.931}, 'V54_native_accuracy_measured': False,
             'recognition_requests': 48, 'recognition_formal_gate_passed': True,
             'critic_enabled': False, 'replan_calls': 0, 'new_QA_rows': 0, 'optimizer_updates': 0,
             'reference_values_or_raw_business_rows_included': False,
             'exceptional_private_named_file': 'arm-only ORIGIN_MAP.private.json; validated metadata keys',
             'model_network_auth_calls': 0}
    payload['STAGING_SCOPE.json'] = helpers.encoded(scope)
    manifest = helpers.encoded({'kind': 'V54_CPU_and_negative_critic_addendum',
                               'files': {n: pin(b) for n, b in sorted(payload.items())}})
    manifest_pin = pin(manifest)['sha256']
    payload['ARTIFACT_MANIFEST.json'] = manifest
    assert len(payload) <= 30 and sum(map(len, payload.values())) < 5 * 1024**2
    for name, data in payload.items():
        if name.endswith(('.tar.gz', '.tar.xz')):
            with tarfile.open(fileobj=BytesIO(data), mode='r:*') as archive:
                seen = set()
                for member in archive:
                    helpers.safe_name(member.name)
                    assert member.isfile() and member.name not in seen
                    seen.add(member.name)
    stage = HERE / ('stage-' + manifest_pin[:12])
    assert not stage.exists() and not (HERE / 'hf-upload-config.json').exists()
    stage.mkdir()
    for name, data in payload.items():
        path = stage / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        assert path.read_bytes() == data
    config = {'stage': str(stage), 'repo_id': 'pineapplechoco/zaic26-molab-outputs',
              'prefix': 'experiments/goal096/2026-11-12/v54-cpu-negative-critic-' + manifest_pin[:12],
              'manifest_sha256': manifest_pin, 'commit_message': 'Preserve V54 CPU gate and matched negative critic experiment',
              'candidate_fresh_accuracy_measured': False,
              'evaluation_checkpoint_status': 'V54_CPU_PASS_no_native_PA_critic_disabled_V45_public0p931_selected',
              'verified_results': {k: v for k, v in scope.items() if k not in {'input_files', 'compressed_groups'}}}
    (HERE / 'hf-upload-config.json').write_bytes(helpers.encoded(config))
    (HERE / 'PROOF.json').write_bytes(helpers.encoded({'status': 'staged_no_upload',
        'files': len(payload), 'input_files': len(inputs), 'bytes': sum(map(len, payload.values())),
        'stage': str(stage), 'manifest_sha256': manifest_pin, 'created_utc': datetime.now(timezone.utc).isoformat()}))
    print(json.dumps({'files': len(payload), 'input_files': len(inputs), 'bytes': sum(map(len, payload.values())),
                      'manifest_sha256': manifest_pin}))


if __name__ == '__main__':
    main()
