"""Run one source-isolated arm with the original planner and audit-only client."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'support'))
from run_study import digest, infrastructure, load_questions, read_rows, sha, tree_hashes, write_json
from protocol import ProtocolClient


def paths(arm):
    assert arm in {'baseline', 'candidate'}
    return (ROOT / ('source' if arm == 'baseline' else 'candidate-source'),
            ROOT / ('baseline-prepared' if arm == 'baseline' else 'candidate-prepared'),
            ROOT / 'runs' / arm)


def run(arm, prepare_only=False):
    source, prepared, out = paths(arm)
    split = ROOT / 'train100/split'
    questions = load_questions(split)
    receipt = json.loads((ROOT / 'input-restore.json').read_text())
    assert len(questions) == 100 and tree_hashes(split) == receipt['split_sha256']
    freeze = source / ('research/v45-goal/source-freeze.json' if arm == 'baseline' else 'source-freeze.json')
    expected = {k.removeprefix('src/'): v for k, v in json.loads(freeze.read_text()).items() if k.startswith('src/')}
    assert len(expected) == (58 if arm == 'baseline' else 59) and tree_hashes(source / 'src') == expected
    sys.path.insert(0, str(source))
    from src.agent.llm import LLMClient
    from src.plan.examples import ExamplePool
    from src.plan.pipeline import PlanConfig, PlanPipeline
    from src.plan.submit import EXAMPLES, append_records, plan, prepare, terminal_failure
    assert all(Path(m.__file__).resolve().is_relative_to(source.resolve()) for n, m in list(sys.modules.items())
               if (n == 'src' or n.startswith('src.')) and getattr(m, '__file__', None))
    config = source / 'research/v45-goal/candidate-config.json'
    assert sha(config) == '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
    cfg = PlanConfig(**json.loads(config.read_text()))
    businesses = sorted({q['business_id'] for q in questions})
    if prepare_only:
        assert arm == 'candidate' and not prepared.exists()
        dbs, failed = prepare(split, businesses, prepared, llm=None)
        assert not failed and set(dbs) == set(businesses), failed
        write_json(ROOT / 'candidate-prepare.json', {'status': 'COMPLETE', 'source': expected,
            'split': tree_hashes(split), 'prepared': tree_hashes(prepared, exclude_locks=True)})
        return
    assert not out.exists()
    out.mkdir(parents=True)
    for name in ['records.jsonl', 'calls.jsonl']:
        (out / name).touch()
    pool = ExamplePool.load(EXAMPLES)
    assert len(pool.rows) == 238 and not (set(businesses) & {r['business_id'] for r in pool.rows})
    protected = lambda: {'source': tree_hashes(source / 'src'), 'split': tree_hashes(split),
                         'prepared': tree_hashes(prepared, exclude_locks=True)}
    before = protected()
    manifest = {'status': 'RUNNING', 'arm': arm, 'config': asdict(cfg), 'source': str(source),
        'prepared': str(prepared), 'protected_before': before, 'questions_sha256': sha(split / 'questions.jsonl'),
        'example_pool_sha256': sha(EXAMPLES), 'workers': 4, 'reference_blind': True}
    run_id = digest(manifest)
    manifest['run_id'] = run_id
    write_json(out / 'study.json', manifest)
    try:
        launch = json.loads((ROOT / 'model-launch.json').read_text())
        native = LLMClient('http://127.0.0.1:8000/v1', launch['served']['id'])
        manifest['model'] = native.check_model(str(ROOT / 'models/gemma'))
        run_id = digest({k: v for k, v in manifest.items() if k not in {'run_id', 'status'}})
        manifest['run_id'] = run_id
        write_json(out / 'study.json', manifest)
        traced = ProtocolClient(native, out / 'calls.jsonl', mode='base')
        class AuditedPipeline(PlanPipeline):
            def solve(self, q, *args, **kwargs):
                with traced.question(q['id']):
                    return super().solve(q, *args, **kwargs)
        dbs = {b: prepared / 'db' / (b + '.duckdb') for b in businesses}
        assert all(p.is_file() for p in dbs.values())
        pipe = AuditedPipeline(split, dbs, prepared / 'sem', traced, pool)
        plan(pipe, sorted(questions, key=lambda q: digest(q['id'])), cfg, out / 'records.jsonl', 4, run_id=run_id)
    except Exception as error:
        manifest['error'] = f'{type(error).__name__}: {error}'
    finally:
        records = read_rows(out / 'records.jsonl')
        missing = [q for q in questions if q['id'] not in {r['id'] for r in records}]
        if missing:
            append_records(out / 'records.jsonl', [terminal_failure(q, 'solve_failed', manifest.get('error', 'missing result'))
                for q in missing], run_id=run_id)
            records = read_rows(out / 'records.jsonl')
        assert len(records) == 100 and len({r['id'] for r in records}) == 100
        by_id = {r['id']: r for r in records}
        (out / 'submission.jsonl').write_text(''.join(json.dumps({'id': q['id'],
            **(by_id[q['id']].get('prediction') or {'type': 'abstain'})}, ensure_ascii=False) + '\n' for q in questions))
        manifest['protected_after'] = protected()
        manifest['infrastructure_ids'] = [r['id'] for r in records if infrastructure(r)]
        manifest['files_sha256'] = {n: sha(out / n) for n in ['records.jsonl', 'calls.jsonl', 'submission.jsonl']}
        manifest['status'] = 'COMPLETE' if (not manifest.get('error') and not manifest['infrastructure_ids']
            and manifest['protected_after'] == before) else 'FAILED'
        write_json(out / 'study.json', manifest)
    assert manifest['status'] == 'COMPLETE', manifest.get('error', manifest['infrastructure_ids'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arm', choices=['baseline', 'candidate'], required=True)
    parser.add_argument('--prepare-only', action='store_true')
    args = parser.parse_args()
    run(args.arm, args.prepare_only)
