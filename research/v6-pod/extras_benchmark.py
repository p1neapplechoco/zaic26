"""Run a frozen extras candidate on public questions for evaluation only."""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.molab_runtime import HubCheckpoint, experiment_lock
from scripts.molab_study import _public, _provenance, _read, _snapshot, _write
from src.agent.answers import coerce_answer
from src.agent.llm import LLMClient
from src.agent.runner import read_jsonl
from src.plan import submit
from src.plan.experiments import preset_config
from src.plan.run_identity import build_run_identity, digest, file_digest, question_digest

REVISION = '43c9d014b231474fa7212dbb48a762566c2b255d'
MODEL = 'gemma-43c9d014b231-43c9d014b231'
BASE_URL = 'http://localhost:8000/v1'
REPO = 'pineapplechoco/zaic26-molab-plan-v4-tools'
WORKERS = 64
HELPERS = ('scripts/molab_study.py', 'scripts/molab_runtime.py', 'research/v6-pod/extras_benchmark.py')
SUFFIXES = {'.py', '.md', '.json', '.jsonl'}


def require(value, message):
    if not value:
        raise ValueError(message)


def check_source(frozen):
    require(set(frozen.get('helpers', {})) == set(HELPERS), 'source freeze needs all native helpers and this runner')
    actual = {str(p.relative_to(ROOT)): file_digest(p) for p in (ROOT / 'src').rglob('*')
              if p.is_file() and p.suffix in SUFFIXES}
    require(actual == frozen.get('source'), 'source changed after freeze')
    require(all(file_digest(ROOT / name) == sha for name, sha in frozen['helpers'].items()),
            'helper changed after freeze')


def validate_public(info, identity, questions):
    require(info.get('status') == 'complete' and info.get('complete_public') is True
            and info.get('preview') is False and info.get('limit', 'missing') is None
            and not info.get('absent_source_businesses'), 'public benchmark is incomplete')
    work = Path(info['work_dir'])
    require(_read(work / 'records.run.json') == identity, 'public run identity differs')
    current = submit.current_records(work / 'records.jsonl', identity['run_id'])
    require(set(current) == {q['id'] for q in questions}, 'public records missing or stale')
    for q in questions:
        record = current[q['id']]
        require(record.get('question_hash') == question_digest(q)
                and record.get('business_id') == q['business_id']
                and not record.get('retryable')
                and record.get('status') not in {'prepare_failed', 'solve_failed'},
                'public record identity changed or infrastructure failed')
    rows = [json.loads(line) for line in Path(info['submission']).read_text().splitlines()]
    require([row.get('id') for row in rows] == [q['id'] for q in questions], 'public IDs/count/order differ')
    json.dumps(rows, allow_nan=False)
    for row in rows:
        if row.get('type') == 'abstain':
            require(row == {'id': row['id'], 'type': 'abstain'}, 'invalid typed abstention')
        else:
            answer, error = coerce_answer(row.get('type'), row.get('reason') if row.get('type') == 'unanswerable' else row.get('answer'))
            require(error is None and row == {'id': row['id'], **(answer or {})}, 'invalid typed public answer')
    return {'questions': len(rows), 'answered': sum(r['type'] != 'abstain' for r in rows),
            'prepare_failed': 0, 'solve_failed': 0, 'retryable': 0,
            'prediction_sha256': file_digest(Path(info['submission'])),
            'records_sha256': file_digest(work / 'records.jsonl')}


def run(out, public_dir, examples, source_freeze):
    out, public_dir, examples, source_freeze = map(Path, (out, public_dir, examples, source_freeze))
    frozen, freeze_sha = _read(source_freeze), file_digest(source_freeze)
    check_source(frozen)
    require(all(os.environ.get(k) == REVISION for k in ('MODEL_REVISION', 'TOKENIZER_REVISION')),
            'model/tokenizer revisions must match the frozen B benchmark')
    require(os.environ.get('MAX_MODEL_LEN') == '32768', 'model context must remain 32768')
    require(_read(out / 'advance.exit.json').get('exit_code') == 0, 'wait for the frozen B benchmark to finish')
    questions = read_jsonl(public_dir / 'questions.jsonl')
    require(len(questions) == len({q['id'] for q in questions}) == 1000, 'benchmark requires all 1000 unique public questions')
    businesses = {q['business_id'] for q in questions}
    require(len(businesses) == 14 and all((public_dir / 'data' / b).is_dir() for b in businesses),
            'benchmark requires source data for all 14 public businesses')
    cfg = preset_config('tools')
    llm = LLMClient(BASE_URL, MODEL)
    served = llm.check_model(os.environ.get('MODEL_PATH') or os.environ.get('MODEL_ID'))

    def identity_for(folder, planned, config):
        return build_run_identity(folder, planned, config, MODEL, examples=examples, base_url=BASE_URL,
                                  model_info=served, workers=WORKERS)

    identity = identity_for(public_dir, questions, cfg)
    arm = out / 'extras-study' / 'extras' / identity['run_id']
    prefix = f"studies/v6-newpod-5a73e154-extras/extras/{identity['run_id']}"
    with experiment_lock(out / 'extras-study'):
        provenance = _provenance()
        arm.mkdir(parents=True, exist_ok=True)
        _write(arm / 'public.run.json', identity)
        _write(arm / 'source-freeze.json', frozen)
        _write(arm / 'provenance.json', provenance)
        _write(arm / 'protocol.json', {'evaluation_only': True, 'promoted': False,
               'dev_gate': 'not rerun; this is a public benchmark of the source-correctness fix',
               'reference_policy': 'Reference answers and aliases are excluded from generation inputs.',
               'raw_cache_policy': 'No raw or semantic cache copied from other studies.',
               'source_freeze_sha256': freeze_sha, 'identity_run_id': identity['run_id']})
        _snapshot(arm / 'code_snapshot.zip', identity, provenance, examples)
        files = {name: arm / name for name in ('public.run.json', 'source-freeze.json', 'protocol.json',
                 'provenance.json', 'code_snapshot.zip', 'benchmark.json')}
        files['extras_benchmark.py'] = Path(__file__)
        checkpoint = HubCheckpoint(REPO, prefix + '/benchmark', files)
        checkpoint.flush(final=True)
        result = None
        try:
            result = _public(public_dir, arm, out / 'cache' / 'extras', prefix, cfg, identity_for,
                             llm=llm, base_url=BASE_URL, model=MODEL, workers=WORKERS,
                             examples_path=examples, output_repo=REPO, limit=None, checkpoint_seconds=180)
            check_source(frozen)
            require(file_digest(source_freeze) == freeze_sha, 'source freeze changed during run')
            require(identity_for(public_dir, read_jsonl(public_dir / 'questions.jsonl'), cfg) == identity,
                    'public data/examples/model/runtime identity changed during run')
            metrics = validate_public(result, identity, questions)
            report = {'status': 'complete', 'evaluation_only': True, 'promoted': False,
                      'identity_run_id': identity['run_id'], 'public': result, **metrics}
            _write(arm / 'benchmark.json', report)
            checkpoint.flush(final=True)
            _write(out / 'extras-benchmark-backup.json', {'revision': checkpoint.last_revision,
                   'repo': REPO, 'prefix': prefix + '/benchmark', 'report': str(arm / 'benchmark.json'),
                   'report_sha256': file_digest(arm / 'benchmark.json'), 'public_revision': result['hf_revision']})
            return report
        except Exception as exc:
            if result:
                info_path = Path(result['submission']).with_name('info.json')
                _write(info_path, {**_read(info_path), 'status': 'failed', 'error': f'{type(exc).__name__}: {exc}'})
            _write(arm / 'benchmark.json', {'status': 'failed', 'evaluation_only': True,
                   'error': f'{type(exc).__name__}: {exc}'})
            checkpoint.flush(final=True)
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=Path('/marimo/zaic26/outputs/v6-newpod'))
    parser.add_argument('--public-dir', type=Path, default=Path('/marimo/zaic26/data/public_test'))
    parser.add_argument('--examples', type=Path, default=Path('/marimo/zaic26/src/plan/examples.jsonl'))
    parser.add_argument('--source-freeze', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.out, args.public_dir, args.examples, args.source_freeze), indent=2))


if __name__ == '__main__':
    main()
