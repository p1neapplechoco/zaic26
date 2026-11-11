"""Build independent CACHE8/SEM36 contexts without model calls or label parsing."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))


def checksum(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tree_snapshot(root):
    root = Path(root)
    files = {}
    for path in sorted(root.rglob('*')):
        if path.is_symlink():
            raise RuntimeError('symlink in prepared seed: ' + str(path))
        if path.is_file():
            if path.suffix == '.wal' or path.suffix.startswith('.tmp'):
                raise RuntimeError('seed is being modified: ' + str(path))
            files[str(path.relative_to(root))] = checksum(path)
    return files


def clone_seed(seed, work):
    """Copy raw/metadata only, preserving the original semantic and raw artifacts."""
    seed, work = Path(seed).resolve(), Path(work).resolve()
    if work == seed or work.is_relative_to(seed) or seed.is_relative_to(work):
        raise RuntimeError('prepared seed and destination must not overlap')
    if work.exists():
        raise RuntimeError('new preparation requires a fresh work directory')
    if not (seed / 'db').is_dir():
        raise RuntimeError('prepared seed has no raw database directory')
    before = tree_snapshot(seed)
    work.mkdir(parents=True)
    for family in ('db', 'metadata'):
        if (seed / family).exists():
            shutil.copytree(seed / family, work / family)
    if tree_snapshot(seed) != before:
        raise RuntimeError('original seed changed during copying')
    for name, digest in before.items():
        if Path(name).parts[0] in {'db', 'metadata'}:
            copied = work / name
            if checksum(copied) != digest or copied.stat().st_ino == (seed / name).stat().st_ino:
                raise RuntimeError('seed copy must be identical and independently writable')
    return before


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--parent', type=Path, required=True)
    parser.add_argument('--split', choices=['public', 'dev', 'holdout'], required=True)
    parser.add_argument('--seed-work', type=Path, required=True)
    parser.add_argument('--work', type=Path)
    parser.add_argument('--raw-freeze', type=Path)
    args = parser.parse_args(argv)
    root, parent = args.root.resolve(), args.parent.resolve()
    sys.path.insert(0, str(root))
    import src
    from src.agent.data_layer import CACHE_VERSION
    from src.plan.semantic import SEM_VERSION, load_semantic
    from src.plan.submit import prepare
    from runner_readiness import validate_prepared

    if Path(src.__file__).resolve().parent != root / 'src' or (CACHE_VERSION, SEM_VERSION) != (8, 36):
        raise RuntimeError('expected isolated CACHE8/SEM36 source')
    research = root / 'research/v45-goal'
    receipt = research / f'prepared-{args.split}.json'
    if receipt.exists():
        raise RuntimeError('preparation receipt already exists; choose a new candidate research root')
    freeze_path = research / 'source-freeze.json'
    freeze = json.loads(freeze_path.read_text())
    raw_freeze_path = (args.raw_freeze or parent / 'research/v8-goal/raw-input-freeze.json').resolve()
    family = 'public_test' if args.split == 'public' else 'train'
    raw_freeze = json.loads(raw_freeze_path.read_text())[family]
    split = parent / 'data' / ('public_test' if args.split == 'public' else 'train')
    forbidden = split / 'answers.jsonl'
    if args.split == 'public' and (forbidden.exists() or forbidden.is_symlink()):
        raise RuntimeError('public runtime split contains answers.jsonl')
    work = (args.work or parent / 'local/v45-goal' / args.split).resolve()

    def verify_inputs():
        names = {str(p.relative_to(root)) for p in (root / 'src').rglob('*')
                 if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'}
        actual = {name: checksum(root / name) for name in sorted(names)}
        if actual != {k:v for k,v in freeze.items() if k.startswith('src/')}:
            raise RuntimeError('production source differs from V45 freeze')
        for name, expected in raw_freeze.items():
            if checksum(split / name) != expected:
                raise RuntimeError('raw input changed: ' + name)

    verify_inputs()
    if args.split == 'public':
        businesses = sorted(p.name for p in (split / 'data').iterdir() if p.is_dir())
        if len(businesses) != 14:
            raise RuntimeError('expected all14 public businesses')
    else:
        businesses = sorted(json.loads((root / 'src/plan/splits.json').read_text())[args.split])
        if len(businesses) != (20 if args.split == 'dev' else 10):
            raise RuntimeError('unexpected TRAIN business split')
    started = time.monotonic()
    seed = args.seed_work.resolve()
    original = clone_seed(seed, work)
    try:
        databases, failed = prepare(split, businesses, work, llm=None)
        if failed or set(databases) != set(businesses):
            raise RuntimeError('context preparation failed: ' + repr(failed))
        validate_prepared(split, work, businesses)
        summaries = {}
        for business in businesses:
            sem = load_semantic(work / 'sem', business)
            with sem.connect() as connection:
                orders, lines = connection.execute('SELECT (SELECT count(*) FROM orders), (SELECT count(*) FROM lines)').fetchone()
            summaries[business] = dict(status=sem.status, orders=orders, lines=lines,
                source_errors=sem.profile.get('source_errors', []),
                capabilities={k:v.get('status') for k,v in sem.profile.get('capabilities', {}).items()})
        verify_inputs()
    finally:
        if tree_snapshot(seed) != original:
            raise RuntimeError('original prepared seed changed during V45 preparation')
    result = dict(cache_version=CACHE_VERSION, semantic_version=SEM_VERSION, work=str(work),
        seed_work=str(seed), original_seed_unchanged=True, original_seed=original,
        businesses=summaries, llm_calls=0, question_or_answer_values_parsed=0,
        source_freeze_sha256=checksum(freeze_path), raw_freeze_sha256=checksum(raw_freeze_path),
        wall_s=round(time.monotonic()-started,3))
    receipt.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print('PREPARATION_COMPLETE', args.split, len(businesses), result['wall_s'], flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
