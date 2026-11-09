"""Automatically score completed pipeline files against the frozen public reference."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import public_eval
from scripts.molab_runtime import HubCheckpoint, experiment_lock

DEFAULT_OUT = Path('/marimo/zaic26/outputs/v6-newpod')
DEFAULT_QUESTIONS = Path('/marimo/zaic26/data/public_test/questions.jsonl')
BACKUP_PREFIX = 'studies/v6-newpod-5a73e154/performance'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


CODE = {'evaluator': public_eval.ROOT / 'src/evaluator.py',
        'scorer': Path(public_eval.__file__), 'watcher': Path(__file__)}
LOADED_WATCHER = sha(__file__)


def read(path):
    return public_eval.strict_json(Path(path).read_text())


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f'.tmp.{os.getpid()}')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    temporary.replace(path)


def dependencies(reference, questions, receipt, aliases):
    values = {name: sha(path) for name, path in
              {'reference': reference, 'questions': questions, 'receipt': receipt, **CODE}.items()}
    if values['watcher'] != LOADED_WATCHER:
        raise ValueError('watcher code changed; restart the watcher')
    if aliases:
        values['aliases'] = sha(aliases)
        sources = read(aliases).get('source_files')
        if not isinstance(sources, list):
            raise ValueError('invalid alias source list')
        for entry in sources:
            if not isinstance(entry, list) or len(entry) != 2 or not isinstance(entry[0], str):
                raise ValueError('invalid alias source entry')
            path = (questions.parent / entry[0]).resolve()
            if Path(entry[0]).is_absolute() or '..' in Path(entry[0]).parts or not path.is_relative_to(questions.parent.resolve()):
                raise ValueError('alias source is outside source root')
            values['alias_source:' + entry[0]] = sha(path)
    return values


def completed(out):
    baseline = out / 'reference-v5-submission.jsonl'
    if baseline.is_file():
        yield baseline, 'V5 baseline', None, False
    for path in sorted(out.glob('*-study/*/*/public/*/submission.jsonl')):
        metadata = path.with_name('info.json')
        if not metadata.is_file():
            continue
        info = read(metadata)
        if (isinstance(info, dict) and info.get('status') == 'complete'
                and info.get('complete_public') is True and info.get('preview') is False
                and 'limit' in info and info['limit'] is None):
            label = path.relative_to(out).parts[0].removesuffix('-study') + ' public'
            yield path, label, info.get('run_id'), True


def score(out, prediction, reference, questions, receipt, aliases):
    (out / 'performance').mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='scoring-', dir=out / 'performance') as folder:
        target = Path(folder) / 'report.json'
        command = [sys.executable, str(CODE['scorer']), '--pred', str(prediction), '--reference', str(reference),
                   '--questions', str(questions), '--receipt', str(receipt), '--out', str(target)]
        if aliases:
            command += ['--aliases', str(aliases)]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode:
            raise ValueError('scoring subprocess failed: ' + result.stderr.strip())
        return read(target)


def scan(out, reference, questions, receipt, aliases=None):
    out, reference, questions, receipt = map(Path, (out, reference, questions, receipt))
    aliases = Path(aliases) if aliases else out / 'evaluation-reference/source-aliases.json'
    aliases = aliases if aliases.is_file() else None
    common = dependencies(reference, questions, receipt, aliases)
    release = read(out / 'release.json') if (out / 'release.json').is_file() else {}
    results = []
    for path, label, run_id, native in completed(out):
        before = {**common, 'prediction': sha(path)}
        key = hashlib.sha256(json.dumps(before, sort_keys=True).encode()).hexdigest()
        target = out / 'performance' / (key + '.json')
        cached = read(target) if target.is_file() else None
        if cached is not None:
            if cached.get('fingerprints') != before:
                raise ValueError('cached evaluation identity differs')
            report = cached['evaluation']
        else:
            report = score(out, path, reference, questions, receipt, aliases)
        after = {**dependencies(reference, questions, receipt, aliases), 'prediction': sha(path)}
        if before != after:
            raise ValueError('inputs changed during evaluation')
        if any(before.get(name) != value for name, value in report['hashes'].items()):
            raise ValueError('scorer input hashes differ from watcher snapshot')
        if native and not report['completeness']['complete']:
            continue  # A stale completion marker must not publish partial-file metrics.
        if cached is None:
            write(target, {'fingerprints': before, 'evaluation': report})
        results.append({'label': label, 'prediction': str(path), 'prediction_sha256': before['prediction'],
                        'report': str(target), 'report_sha256': sha(target), 'hashes': report['hashes'],
                        'strict': report['strict']['all'], 'source_alias_aware': report.get('source_alias_aware', {}).get('all'),
                        'completeness': report['completeness'], 'alias_registry_sha256': before.get('aliases'),
                        'native_run_id': run_id, 'promoted': release.get('status') == 'complete'
                        and release.get('sha256') == before['prediction']})
    index = {'reference_sha256': common['reference'], 'updated_at': time.time(), 'results': results,
             'metric': 'PA_vs_reference', 'official_leaderboard_score': None}
    write(out / 'performance-index.json', index)
    return index


def backup(out, index, repo, reference, receipt, aliases=None, previous=None):
    if not repo:
        return previous
    identity = {key: value for key, value in index.items() if key != 'updated_at'}
    signature = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    if signature == previous:
        return previous
    files = {'performance-index.json': out / 'performance-index.json',
             'evaluation-reference/answers.jsonl': Path(reference),
             'evaluation-reference/receipt.json': Path(receipt)}
    files.update({'performance/' + path.name: path for path in (out / 'performance').glob('*.json')})
    files.update({'code/' + path.name: path for path in CODE.values()})
    for name in ('source-manifest.json', 'source-alignment.json', 'aliases-backup.json'):
        path = out / 'evaluation-reference' / name
        if path.is_file():
            files['evaluation-reference/' + name] = path
    aliases = Path(aliases) if aliases else out / 'evaluation-reference/source-aliases.json'
    if aliases.is_file():
        files['evaluation-reference/source-aliases.json'] = aliases
    hashes = {name: sha(path) for name, path in files.items()}
    checkpoint = HubCheckpoint(repo, BACKUP_PREFIX, files)
    checkpoint.flush(final=True)  # The shared helper rejects public repositories and retries failures.
    if not checkpoint.last_revision or hashes != {name: sha(path) for name, path in files.items()}:
        raise ValueError('backup was not acknowledged or its input files changed')
    write(out / 'performance-backup.json', {'repo': repo, 'prefix': BACKUP_PREFIX,
          'revision': checkpoint.last_revision, 'signature': signature, 'artifacts': hashes})
    return signature


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT)
    for name in ('reference', 'receipt', 'aliases'):
        parser.add_argument('--' + name, type=Path)
    parser.add_argument('--questions', type=Path, default=DEFAULT_QUESTIONS)
    parser.add_argument('--output-repo', help='optional private model repository for durable checkpoints')
    parser.add_argument('--once', action='store_true')
    args = parser.parse_args()
    reference = args.reference or args.out / 'evaluation-reference/answers.jsonl'
    receipt = args.receipt or args.out / 'evaluation-reference/receipt.json'
    with experiment_lock(args.out / 'performance-owner'):
        try:
            previous = None
            while True:
                index = scan(args.out, reference, args.questions, receipt, args.aliases)
                previous = backup(args.out, index, args.output_repo, reference, receipt, args.aliases, previous)
                state = {'status': 'complete' if args.once else 'watching',
                         'scored_files': len(index['results']), 'updated_at': time.time()}
                write(args.out / 'performance-watch-status.json', state)
                if args.once:
                    write(args.out / 'performance-watch.exit.json', {'exit_code': 0, **state})
                    return 0
                time.sleep(15)
        except Exception as error:
            state = {'status': 'failed', 'error': f'{type(error).__name__}: {error}', 'updated_at': time.time()}
            write(args.out / 'performance-watch-status.json', state)
            write(args.out / 'performance-watch.exit.json', {'exit_code': 1, **state})
            print(state['error'], file=sys.stderr)
            return 1


if __name__ == '__main__':
    raise SystemExit(main())
