"""Stage the pure source58 child and configure the unchanged offline worker."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent
ORIGIN_AUDIT = '2bb32c378d6dab20b4d93049e99d933e8822f1ef4ff409e50a01569f29fa59ea'
ORIGIN_COMPARISON = '11a14cea4b1bd4a26506301677e4289461ef97f4c3ffce1ffcfca688466dfa5d'
HINTS = '27314942e221abcecbcb59c8ef929b148030abfca6bfd3dd79bb4bb1de2d5ef3'
WORKER = '51315ca83e7602e8aa9b070e092a6b3131ee5a33f411c033476225a420f368d4'
LAUNCHER = 'e1f01274643143ecc1207a72e4226d206adad3267ad7ae81e20e236687ad7c7d'


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def write(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False)+'\n')


def setup(root, parent, assets):
    root, parent, assets = (Path(p).resolve() for p in (root, parent, assets))
    require(root != parent and not (root/'source').exists() and not (root/'CODE.json').exists(),
            'fresh courtesy study required')
    audit_path = parent/'HF_MATCHED_SOURCE_AUDIT.json'
    comparison_path = parent/'COVERAGE_COMPARISON.json'
    require(sha(audit_path) == ORIGIN_AUDIT and sha(comparison_path) == ORIGIN_COMPARISON,
            'verified origin receipts differ')
    audit = json.loads(audit_path.read_text())
    require(audit['status'] == 'VERIFIED_TERMINAL_SOURCE_ARCHIVE'
            and audit['repo_private_independently_checked'] is True, 'verified private origin required')
    require(sha(parent/'CODE.json') == audit['code_receipt_sha256'], 'origin CODE receipt differs')
    for name, pin in json.loads((parent/'CODE.json').read_text()).items():
        require(audit['files_sha256'].get(name) == pin and sha(parent/name) == pin,
                'origin executed code member changed: '+name)
    hint_path = parent/'context/MATCHED_HINTS.json'
    require(sha(hint_path) == HINTS, 'complete origin hint realization differs')
    inputs = json.loads((parent/'INPUTS.json').read_text())
    source = Path(inputs['baseline_source'])
    require(sha(parent/'coverage_worker.py') == WORKER
            and sha(parent/'coverage-v1/launcher.py') == LAUNCHER, 'original worker or launcher differs')
    spec = importlib.util.spec_from_file_location('_pure_courtesy_builder', root/'build_candidate.py')
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    expected = (root/'CANDIDATE.json').read_bytes()
    builder.build(root/'source', source)
    require((root/'source/candidate.json').read_bytes() == expected, 'rebuilt pure candidate differs')
    for directory in ('runtime/support', 'context', 'coverage-v1'):
        (root/directory).mkdir(parents=True)
    copies = {
        'runtime/native_arm.py': parent/'runtime/native_arm.py',
        'runtime/matched_arm.py': parent/'runtime/matched_arm.py',
        'runtime/matched_hints.py': parent/'runtime/matched_hints.py',
        'runtime/native_control.py': root/'native_control.py',
        'runtime/support/protocol.py': parent/'runtime/support/protocol.py',
        'runtime/support/run_study.py': parent/'runtime/support/run_study.py',
        'runtime/original_compare_coverage.py': parent/'compare_coverage.py',
        'trace_compare.py': parent/'trace_compare.py',
        'coverage_worker.py': parent/'coverage_worker.py',
        'coverage-v1/launcher.py': parent/'coverage-v1/launcher.py',
        'context/MATCHED_HINTS.json': hint_path,
        'context/ORIGIN_AUDIT.json': audit_path,
        'context/ORIGIN_COMPARISON.json': comparison_path,
    }
    for target, original in copies.items():
        shutil.copyfile(original, root/target)
    inputs.update(parent_study=str(parent), candidate_source=str(root/'source'),
                  candidate_freeze_sha256=sha(root/'source/source-freeze.json'),
                  candidate_manifest_sha256=sha(root/'CANDIDATE.json'),
                  origin_audit_sha256=ORIGIN_AUDIT, origin_comparison_sha256=ORIGIN_COMPARISON,
                  matched_hints_sha256=HINTS)
    write(root/'INPUTS.json', inputs)
    text = (root/'coverage_worker.py').read_text()
    replacements = [
        ('protected=[*sources.values(),CODE]', "protected=[*sources.values(),CODE,STUDY/'context']"),
        ("str(CODE/'native_arm.py'),'--source',str(source),",
         "str(CODE/'native_control.py'),'--parent-source',str(sources['baseline']),\n"
         "                    '--candidate-manifest',str(STUDY/'CANDIDATE.json'),\n"
         "                    '--candidate-manifest-sha256',pins['CANDIDATE.json'],\n"
         "                    '--hints',str(STUDY/'context/MATCHED_HINTS.json'),\n"
         "                    '--hints-sha256',pins['context/MATCHED_HINTS.json'],'--cohort',cohort,\n"
         "                    '--source',str(source),"),
    ]
    for old, new in replacements:
        require(text.count(old) == 1, 'original worker derivation anchor differs')
        text = text.replace(old, new)
    compile(text, str(root/'coverage-v1/worker.py'), 'exec')
    (root/'coverage-v1/worker.py').write_text(text)
    for directory in (root, root/'coverage-v1'):
        for name in ('env', 'models'):
            (directory/name).symlink_to(assets/name, target_is_directory=True)
    paths = [p for p in root.rglob('*') if p.is_file() and not p.is_symlink()
             and '__pycache__' not in p.parts and p.suffix not in {'.pyc', '.pyo'}]
    pins = {str(p.relative_to(root)): sha(p) for p in sorted(paths)}
    require(all(name in pins for name in ('INPUTS.json', 'CANDIDATE.json', 'native_control.py',
        'runtime/native_arm.py', 'coverage-v1/worker.py', 'compare_coverage.py')), 'code inventory incomplete')
    write(root/'CODE.json', pins)
    shutil.copyfile(root/'CODE.json', root/'coverage-code.json')
    return {'phase': 'READY_FOR_PURE_COURTESY_COVERAGE', 'code_files': len(pins),
            'code_sha256': sha(root/'CODE.json'), 'candidate_manifest_sha256': sha(root/'CANDIDATE.json'),
            'candidate_freeze_sha256': inputs['candidate_freeze_sha256'],
            'origin_hint_sha256': HINTS, 'original_worker_sha256': WORKER,
            'exact_worker_replacements': len(replacements), 'model_calls': 0}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('root', 'parent', 'assets'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(setup(args.root, args.parent, args.assets), indent=2))
