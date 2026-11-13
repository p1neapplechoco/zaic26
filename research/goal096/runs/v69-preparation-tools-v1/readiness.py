"""Offline artifact and manifest checks shared by the frozen V45 research runners."""
import json
from pathlib import Path


def validate_prepared(split, work, businesses):
    from src.agent.data_layer import CACHE_VERSION, _fingerprint
    from src.plan.semantic import SEM_VERSION, load_semantic

    if (CACHE_VERSION, SEM_VERSION) != (8, 38):
        raise RuntimeError('expected CACHE8/SEM38 production source')
    split, work = Path(split), Path(work)
    databases = {}
    for business in businesses:
        raw = work / 'db' / f'{business}.duckdb'
        raw_meta = raw.with_suffix('.meta.json')
        sem_meta = work / 'sem' / f'{business}.semantic.json'
        for path in (raw, raw_meta, sem_meta, work / 'sem' / f'{business}.sem.duckdb'):
            if not path.is_file():
                raise RuntimeError(f'missing prepared artifact (runner never prepares): {path}')
        try:
            raw_record, semantic_record = json.loads(raw_meta.read_text()), json.loads(sem_meta.read_text())
            current = _fingerprint(split / 'data' / business, split / 'calendar.csv')
            if raw_record.get('fingerprint') != current:
                raise RuntimeError('raw CACHE8 fingerprint differs from current dataset/calendar')
            if semantic_record.get('version') != 38 or semantic_record.get('fingerprint') != current:
                raise RuntimeError('SEM36 fingerprint differs from raw CACHE8 fingerprint')
            sem = load_semantic(work / 'sem', business)
            if sem.status != 'ok':
                raise RuntimeError('semantic status is not ok')
            with sem.connect() as connection:
                connection.execute('SELECT (SELECT count(*) FROM orders), (SELECT count(*) FROM lines)').fetchone()
        except Exception as error:
            raise RuntimeError(f'{business}: invalid prepared context: {error}') from error
        databases[business] = raw
    return databases


def artifact_snapshot(root, split, work, businesses, freeze, fixed_paths, *, validate=True):
    from src.plan.run_identity import file_digest

    root, split, work = Path(root), Path(split), Path(work)
    names = {str(p.relative_to(root)) for p in (root / 'src').rglob('*')
             if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'}
    source = {name: file_digest(root / name) for name in sorted(names)}
    if validate and source != {name: checksum for name, checksum in freeze.items() if name.startswith('src/')}:
        raise RuntimeError('production source differs from candidate source freeze')
    prepared = [p for folder in ('db', 'sem', 'metadata') for p in (work / folder).rglob('*') if p.is_file()]
    if validate and any(p.suffix == '.wal' or p.suffix.startswith('.tmp') for p in prepared):
        raise RuntimeError('prepared artifacts appear to be changing; finish preparation before inference')
    inputs = {split / 'rulebook.md', split / 'calendar.csv'}
    for business in businesses:
        inputs.update(p for p in (split / 'data' / business).rglob('*') if p.is_file())
    fingerprints = {}
    for business in businesses:
        fingerprints[business] = {}
        for family, path in (('raw', work / 'db' / f'{business}.meta.json'),
                             ('semantic', work / 'sem' / f'{business}.semantic.json')):
            try:
                record = json.loads(path.read_text())
                fingerprints[business][family] = record.get('fingerprint')
            except (OSError, ValueError):
                fingerprints[business][family] = None

    def checksums(paths):
        return {str(p): file_digest(p) if p.is_file() else None for p in sorted(set(map(Path, paths)))}

    if validate and any(not Path(p).is_file() for p in fixed_paths):
        raise RuntimeError('missing frozen runner/config/input artifact')
    return {'source': source, 'prepared_root': str(work),
            'prepared': {str(p.relative_to(work)): file_digest(p) for p in sorted(prepared)},
            'context_fingerprints': fingerprints, 'fixed': checksums(fixed_paths),
            'source_inputs': checksums(inputs)}


def pin_manifest(records_path, identity, *, journal=None):
    from src.plan.run_identity import save_run_identity

    identity = json.loads(json.dumps(identity, allow_nan=False))
    records_path = Path(records_path)
    manifest = records_path.with_suffix('.run.json')
    if manifest.exists():
        if json.loads(manifest.read_text()) != identity:
            raise RuntimeError('run identity changed; use a new output directory instead of mixing runs')
        return False
    if records_path.exists() or journal is not None and Path(journal).exists():
        raise RuntimeError('records without their first run manifest; refusing to adopt them')
    save_run_identity(records_path, identity)
    return True
