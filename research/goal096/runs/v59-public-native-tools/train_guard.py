"""Blind full TRAIN evaluation of selected frozen V45, ported from the reviewed V38 runner.

No preparation occurs here. References remain outside the question/raw runtime split.
"""
import argparse
from collections import Counter
from dataclasses import asdict
import fcntl
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import re
import sys
import time

FREEZE_SHA = '1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
CONFIG_SHA = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
RAW_MANIFEST_SHA = 'a6eb229786881cd1e78299d7950d7fd0407c686e46e827b8acb7f55f150e17b7'
CORPUS_SHA = '5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
QUESTIONS_SHA = 'b258ebd978a6d51b3b0b431b26926f958e56522beeb7da2984fea8333e21cec1'
ANSWERS_SHA = '0b5fe9d13edf5fae306bda9cafaf699c06b639846c8e1d9e41c39a86d1160b3d'
HELPERS = {'full_public.py': '9c05350096cfef215061ca3117801d8da0a1148c81f9486a0eb99b6be441af1e',
           'runner_readiness.py': 'd035f09b76131d042408547ed9662706f331d96404cbd4e316f5df5f484fcfcd'}
MODEL = 'gemma-43c9d014b231-43c9d014b231'
MODEL_ROOT = 'google/gemma-4-12B-it'
REVISION = '43c9d014b231474fa7212dbb48a762566c2b255d'
QUESTION_KEYS = ('id', 'business_id', 'question', 'as_of_date')
FORBIDDEN = {'gold', 'correct', 'score', 'reference', 'expected_answer'}
DATA_VERSION = '8:36'
TERMINAL_FILES = {'records.run.json', 'records.jsonl', 'attempt-records.jsonl', 'metrics.json', 'scored.jsonl',
                 'submission.jsonl', 'evaluation-oracle-freeze.json', 'frozen-artifacts.before.json',
                 'frozen-artifacts.after.json', 'runtime-before.json', 'runtime-after.json'}
sys.dont_write_bytecode = True


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(), 'regular pinned file required: ' + str(path))
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                                     default=str).encode()).hexdigest()


def read(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def recover_tail(path):
    """A journal row commits with its newline; preserve every uncommitted tail."""
    path = Path(path)
    if not path.exists(): return
    content = path.read_bytes()
    if not content or content.endswith(b'\n'): return
    end = content.rfind(b'\n') + 1
    with path.with_name('truncated-tails.log').open('ab') as backup:
        backup.write(content[end:] + b'\n')
        backup.flush(); os.fsync(backup.fileno())
    with path.open('r+b') as stream:
        stream.truncate(end); stream.flush(); os.fsync(stream.fileno())


def project_questions(rows):
    return [{key: row[key] for key in QUESTION_KEYS} for row in rows]


def check_cohort(questions, splits):
    dev, held = set(splits['dev']), set(splits['holdout'])
    ids = [q['id'] for q in questions]
    require(len(dev) == 20 and len(held) == 10 and not dev & held, 'invalid frozen TRAIN business partitions')
    require(len(ids) == len(set(ids)) == 3000, 'full TRAIN requires exactly 3000 unique questions')
    require({q['business_id'] for q in questions} == dev | held, 'full TRAIN must include all 30 businesses')
    require(all(all(isinstance(q.get(k), str) and q[k] for k in QUESTION_KEYS) for q in questions),
            'invalid TRAIN question identity')
    counts = {'all': len(questions), 'dev': sum(q['business_id'] in dev for q in questions),
              'holdout': sum(q['business_id'] in held for q in questions)}
    require(counts == {'all': 3000, 'dev': 1897, 'holdout': 1103}, 'TRAIN partition population changed')
    return counts


def reference_isolation(split, reference):
    split, reference = Path(split).resolve(), Path(reference).resolve()
    require(not reference.is_relative_to(split), 'reference must be outside runtime split')
    runtime_gold = split / 'answers.jsonl'
    require(not runtime_gold.exists() and not runtime_gold.is_symlink(), 'runtime split must not contain gold')


def is_transient(record):
    # A valid answer or an ordinary semantic abstention is already terminal, even if
    # another sample had a service failure. Only unanswered, recognized infra retries.
    if record.get('prediction') is not None or record.get('status') not in {'solve_failed', 'llm_error', 'all_failed'}:
        return False
    if record.get('status') == 'all_failed':
        samples = record.get('samples', [])
        return bool(samples) and not any(s.get('answer') is not None for s in samples) and any(
            sample.get('status') == 'llm_error' and is_transient({
                'status': 'llm_error', 'prediction': None, 'samples': [sample]}) for sample in samples)
    errors = [record.get('error', '')] + [error for sample in record.get('samples', [])
        if sample.get('status') == 'llm_error' for error in sample.get('errors', [])]
    return any(isinstance(error, str) and bool(re.match(
        r'(?:TimeoutError|ConnectionError|ConnectionResetError|APIConnectionError|APITimeoutError|'
        r'RateLimitError|InternalServerError|ServiceUnavailableError):', error)) for error in errors)


def infrastructure_failure(record):
    return record.get('status') in {'solve_failed', 'llm_error'} or record.get('prediction') is None and \
        record.get('status') == 'all_failed' and (is_transient(record) or bool(record.get('samples')) and \
        all(sample.get('status') == 'llm_error' for sample in record['samples']))


def needs_attempt(record, completed_attempts, infra_retries):
    return record is None or is_transient(record) and completed_attempts < infra_retries + 1


def strict_records(history, questions, run_id, infra_retries):
    require(type(infra_retries) is int and 0 <= infra_retries <= 2, 'invalid retry budget')
    expected = {q['id']: q for q in questions}
    records, attempts = {}, Counter()
    for row in history:
        require(isinstance(row, dict), 'journal row must be an object')
        qid = row.get('id')
        require(qid in expected and all(row.get(k) == expected[qid][k] for k in QUESTION_KEYS), 'foreign question record')
        require(row.get('run_id') == run_id and row.get('data_version') == DATA_VERSION
                and row.get('question_hash') == digest(expected[qid]), 'foreign record identity')
        require(not FORBIDDEN & row.keys(), 'reference-contaminated inference record')
        require(isinstance(row.get('status'), str) and row['status'], 'missing record status')
        require(row.get('prediction') is None or isinstance(row['prediction'], dict) and 'id' not in row['prediction'],
                'invalid or ID-overriding prediction')
        require(row['status'] not in {'prepare_failed', 'solve_failed', 'llm_error'} or row.get('prediction') is None,
                'failure must remain a visible abstention')
        require(qid not in records or is_transient(records[qid]), 'terminal question cannot be replaced')
        attempts[qid] += 1
        require(attempts[qid] <= infra_retries + 1, 'infrastructure retry budget exceeded')
        records[qid] = row
    return records, attempts


def check_canonical(rows, questions, records):
    require(len(rows) == len(questions) and [digest(row) for row in rows] ==
            [digest(records[q['id']]) for q in questions], 'canonical must equal unique ordered terminal journal')


def check_preparation_records(records, attempts, failed):
    for qid, row in records.items():
        failure = failed.get(row['business_id'])
        require((row['status'] == 'prepare_failed') == (failure is not None), 'preparation failure provenance differs')
        if failure is not None:
            require(row.get('prediction') is None and row.get('error') == failure and attempts[qid] == 1
                    and not row.get('retryable'), 'preparation failure altered or retried')


def blind_plan(plan, pipe, questions, cfg, journal, workers, run_id):
    return plan(pipe, questions, cfg, journal, workers, gold=None, run_id=run_id)


def stats(scores):
    values = list(scores); counts = Counter(values); n = len(values)
    return {'n': n, 'correct': counts[1], 'wrong': counts[-1], 'abstain': counts[0],
            'PA': round(sum(values) / n, 6) if n else None,
            'coverage': round((counts[1] + counts[-1]) / n, 6) if n else None}


def selected_exposure(question, record, examples):
    chosen = [audit for sample in record.get('samples', []) for audit in sample.get('example_audit', [])]
    selected = []
    for audit in chosen:
        index = audit.get('row_index')
        require(type(index) is int and 0 <= index < len(examples), 'foreign demonstration index')
        row = examples[index]
        require(audit.get('business_id') == row['business_id'] != question['business_id'], 'foreign or self demonstration')
        if 'row_digest' in audit:
            expected = hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            require(audit['row_digest'] == expected, 'demonstration content digest changed')
        selected.append(row)
    return {'selected_demo_occurrences': len(chosen),
            'selected_demo_row_indices': [a['row_index'] for a in chosen],
            'selected_exact_text': any(row['question'] == question['question'] for row in selected)}


def evaluate_complete(questions, splits, records, examples, attempts, infra_retries, read_labels, score_one):
    check_cohort(questions, splits)
    require(set(records) == {q['id'] for q in questions}, 'labels stay closed until all 3000 records exist')
    for q in questions:
        row = records[q['id']]
        require(all(row.get(k) == q[k] for k in QUESTION_KEYS) and not FORBIDDEN & row.keys(),
                'foreign or labeled inference record')
        require(1 <= attempts.get(q['id'], 0) <= infra_retries + 1, 'invalid terminal attempt count')
        require(not needs_attempt(row, attempts[q['id']], infra_retries), 'transient retry budget remains')
        require(row.get('prediction') is None or isinstance(row['prediction'], dict), 'invalid prediction')
    exposure = {q['id']: selected_exposure(q, records[q['id']], examples) for q in questions}
    # First reference JSON decoding: all 3000 identities and attempt budgets passed.
    labels = read_labels()
    require(set(labels) == set(records), 'official TRAIN reference IDs differ')
    context = lambda row: tuple(row[k] for k in ('business_id', 'question', 'as_of_date'))
    contexts, texts = {context(e) for e in examples}, {e['question'] for e in examples}
    details = [{'id': q['id'], 'business_id': q['business_id'], 'status': records[q['id']]['status'],
                'reference_type': labels[q['id']]['type'],
                'prediction_type': (records[q['id']].get('prediction') or {}).get('type', 'abstain'),
                'score': score_one(records[q['id']].get('prediction'), labels[q['id']]),
                'exact_example_context': context(q) in contexts, 'exact_example_text': q['question'] in texts,
                **exposure[q['id']]} for q in questions]
    group = lambda rows: stats(row['score'] for row in rows)
    unanswerable = [row for row in details if row['reference_type'] == 'unanswerable']
    return {'scope': 'full_official_TRAIN', 'all': group(details),
        'partitions': {name: group(r for r in details if r['business_id'] in set(splits[name])) for name in ('dev', 'holdout')},
        'by_business': {b: group(r for r in details if r['business_id'] == b) for b in sorted({q['business_id'] for q in questions})},
        'by_type': {kind: group(r for r in details if r['reference_type'] == kind) for kind in sorted({r['reference_type'] for r in details})},
        'overlap': {(field if matched else 'not_' + field): group(r for r in details if r[field] == matched)
            for field in ('exact_example_context', 'exact_example_text', 'selected_exact_text') for matched in (True, False)},
        'actual_retrieval': {'selected_demo_occurrences': sum(row['selected_demo_occurrences'] for row in details),
            'questions_with_selected_demos': sum(bool(row['selected_demo_occurrences']) for row in details),
            'questions_with_selected_exact_text': sum(row['selected_exact_text'] for row in details)},
        'unanswerable': {'official': group(unanswerable),
            'predicted_count': sum(row['prediction_type'] == 'unanswerable' for row in details),
            'type_detection_recall': sum(row['prediction_type'] == 'unanswerable' for row in unanswerable) / len(unanswerable)
                                     if unanswerable else None},
        'details': details,
        'preparation_failure_questions': sum(r['status'] == 'prepare_failed' for r in details),
        'infrastructure_failure_questions': sum(infrastructure_failure(records[q['id']]) for q in questions)}


def read_labels(path, ids):
    rows = read(path); indexed = {row['id']: row for row in rows}
    require(len(rows) == len(indexed) and set(indexed) == ids, 'duplicate or foreign official reference IDs')
    return indexed


def check_base_card(card):
    require(card.get('id') == MODEL and card.get('root') == MODEL_ROOT and card.get('parent') is None,
            'selected base alias/root/parent identity differs')


def process_observation(receipt):
    pid = receipt.get('pid'); require(type(pid) is int and pid > 1, 'invalid serving PID')
    proc = Path('/proc') / str(pid)
    state = (proc / 'stat').read_text().rsplit(')', 1)[1].split()
    argv = [part.decode() for part in (proc / 'cmdline').read_bytes().split(b'\0') if part]
    require(state[0] != 'Z' and int(state[19]) == receipt.get('start_ticks')
            and argv == receipt.get('argv') and os.getpgid(pid) == receipt.get('pgid'), 'serving process identity changed')
    def flag(name):
        require(argv.count(name) == 1 and argv.index(name) + 1 < len(argv), 'serving flag missing or duplicated')
        return argv[argv.index(name) + 1]
    require('serve' in argv and argv[argv.index('serve') + 1] == MODEL_ROOT
            and flag('--served-model-name') == MODEL and flag('--revision') == flag('--tokenizer-revision') == REVISION
            and flag('--dtype') == 'bfloat16' and flag('--max-model-len') == '32768', 'serving model/revision differs')
    return {'pid': pid, 'pgid': receipt['pgid'], 'start_ticks': receipt['start_ticks'], 'argv_sha256': digest(argv),
            'max_num_seqs': int(flag('--max-num-seqs'))}


def runtime_observation(client, receipt):
    versions = {}
    for name in ('vllm', 'torch', 'transformers', 'xgrammar', 'duckdb', 'numpy', 'pandas', 'openpyxl', 'openai'):
        try: versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError: versions[name] = None
    served = client.check_model(MODEL_ROOT); check_base_card(served)
    page = client.client.models.list().model_dump(mode='json')
    selected = [m for m in page['data'] if m['id'] == MODEL]
    require(len(selected) == 1 and selected[0].get('max_model_len') == 32768, 'base context/model card differs')
    return {'model_response': page, 'stable': {'served': served, 'max_model_len': 32768,
        'revision': REVISION, 'tokenizer_revision': REVISION, 'python': sys.version, 'packages': versions,
        'process': process_observation(receipt), 'environment': {k: os.environ.get(k) for k in
            ('TENSOR_PARALLEL_SIZE', 'MAX_MODEL_LEN', 'VLLM_ATTENTION_BACKEND')}}}


def prepared_files(work):
    return {p.relative_to(work).as_posix(): sha(p) for family in ('db', 'sem', 'metadata')
            for p in sorted((work / family).rglob('*')) if p.is_file()}


def verify_source(root):
    research = root / 'research/v45-goal'
    require(sha(research / 'source-freeze.json') == FREEZE_SHA, 'V45 freeze pin changed')
    freeze = json.loads((research / 'source-freeze.json').read_bytes())
    require(all(sha(root / n) == pin for n, pin in freeze.items()), 'frozen V45 payload differs')
    source = {p.relative_to(root).as_posix() for p in (root / 'src').rglob('*')
              if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'}
    require(source == {n for n in freeze if n.startswith('src/')} and len(source) == 58, 'production file inventory differs')
    require(sha(research / 'candidate-config.json') == CONFIG_SHA and sha(root / 'src/plan/examples.jsonl') == CORPUS_SHA,
            'selected config or R0-238 corpus differs')
    for name, pin in HELPERS.items(): require(sha(research / name) == pin, 'selected frozen helper differs')
    return freeze


def verify_raw(split, manifest_path, reference):
    reference_isolation(split, reference)
    require(sha(manifest_path) == RAW_MANIFEST_SHA, 'raw-only manifest differs')
    raw = json.loads(manifest_path.read_bytes())
    require(len(raw['files']) == 160 and len(raw['businesses']) == 30, 'raw30 population differs')
    actual = {p.relative_to(split).as_posix(): sha(p) for p in split.rglob('*') if p.is_file()}
    require(actual == {**{n: row['sha256'] for n, row in raw['files'].items()}, 'questions.jsonl': QUESTIONS_SHA},
            'runtime raw/question inventory differs')
    require(sha(reference) == ANSWERS_SHA, 'external official references bytes differ')
    return raw


def load_preparation(work, businesses, ready, split):
    path = work / 'preparation.json'; prep = json.loads(path.read_bytes())
    seed = {'source': FREEZE_SHA, 'config': CONFIG_SHA, 'raw_freeze': RAW_MANIFEST_SHA,
            'businesses': businesses, 'preparation_llm_calls': 0, 'metadata_cards_supplied': False}
    require(all(prep.get(k) == value for k, value in seed.items()), 'preparation receipt belongs to different inputs')
    require(prep['prepared_files'] == prepared_files(work), 'prepared bytes changed after preparation')
    databases, failed = {b: Path(p) for b, p in prep['databases'].items()}, prep['failed']
    require(set(databases).isdisjoint(failed) and set(databases) | set(failed) == set(businesses), 'preparation omitted a business')
    expected = {f'{folder}/{b}{suffix}' for b in businesses for folder, suffix in
                (('db', '.duckdb'), ('db', '.meta.json'), ('sem', '.sem.duckdb'), ('sem', '.semantic.json'))}
    require(set(prep['prepared_files']) <= expected, 'unexpected metadata/prepared artifacts')
    require(all(p.resolve() == work / 'db' / (b + '.duckdb') and not p.is_symlink() for b, p in databases.items()),
            'foreign prepared database path')
    ready.validate_prepared(split, work, sorted(databases))
    return prep, databases, failed


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('root', 'split', 'work', 'out', 'reference', 'raw-manifest', 'service-receipt'):
        p.add_argument('--' + name, type=Path, required=True)
    p.add_argument('--service-receipt-sha256', required=True)
    p.add_argument('--base-url', default='http://localhost:8000/v1')
    p.add_argument('--workers', type=int, default=32)
    p.add_argument('--server-max-num-seqs', type=int, default=48)
    p.add_argument('--infra-retries', type=int, default=2)
    p.add_argument('--check-inputs', action='store_true', help='offline raw/source/prepared checks only')
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    require(1 <= args.workers <= args.server_max_num_seqs and 0 <= args.infra_retries <= 2, 'invalid worker or retry bound')
    root, split, work, out, reference = map(lambda p: p.resolve(), (args.root, args.split, args.work, args.out, args.reference))
    raw_manifest, service_path = args.raw_manifest.resolve(), args.service_receipt.resolve()
    freeze = verify_source(root); raw = verify_raw(split, raw_manifest, reference)
    require(sha(service_path) == args.service_receipt_sha256, 'serving receipt pin differs')
    service = json.loads(service_path.read_bytes())
    research = root / 'research/v45-goal'
    sys.path.insert(0, str(root)); sys.path.insert(0, str(research))
    import src
    import full_public as public
    import runner_readiness as ready
    from src.agent.llm import LLMClient
    from src.evaluator import score_single_prediction
    from src.plan.pipeline import PlanConfig
    from src.plan.run_identity import build_run_identity
    from src.plan.submit import DATA_VERSION as source_version, EXAMPLES, append_records, make_pipeline, plan, terminal_failure
    require(Path(src.__file__).resolve().parent == root / 'src' and source_version == DATA_VERSION, 'wrong V45 source imported')
    require(all(Path(m.__file__).resolve() == research / n for m, n in
                ((public, 'full_public.py'), (ready, 'runner_readiness.py'))), 'wrong selected research helper imported')
    cfg = PlanConfig(**json.loads((research / 'candidate-config.json').read_bytes()))
    questions = project_questions(read(split / 'questions.jsonl'))
    splits = json.loads((root / 'src/plan/splits.json').read_bytes()); check_cohort(questions, splits)
    businesses = sorted({q['business_id'] for q in questions})
    require(raw['businesses'] == businesses, 'raw and question businesses differ')
    prep, databases, failed = load_preparation(work, businesses, ready, split)
    examples = read(EXAMPLES); require(len(examples) == 238, 'R0 population differs')
    prep_path = work / 'preparation.json'
    fixed = [Path(__file__).resolve(), Path(__file__).with_name('score_train.py').resolve(),
             research / 'full_public.py', research / 'runner_readiness.py', research / 'source-freeze.json',
             research / 'candidate-config.json', root / 'src/plan/splits.json', raw_manifest, service_path,
             prep_path, split / 'questions.jsonl', reference, EXAMPLES]
    before = ready.artifact_snapshot(root, split, work, businesses, freeze, fixed)
    if args.check_inputs:
        print(json.dumps({'checked': True, 'scope': 'full_official_TRAIN', 'n': 3000, 'businesses': businesses,
            'ready_businesses': sorted(databases), 'preparation_failures': failed, 'config': asdict(cfg),
            'source_freeze_sha256': FREEZE_SHA, 'preparation_receipt_sha256': sha(prep_path),
            'frozen_artifacts': before, 'reference_contents_decoded': False, 'model_network_calls': 0}, ensure_ascii=False))
        return 0
    out.mkdir(parents=True, exist_ok=True)
    lock = (out / '.runner.lock').open('a'); fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    os.environ['MODEL_REVISION'] = os.environ['TOKENIZER_REVISION'] = REVISION
    client = LLMClient(args.base_url, MODEL); observed = runtime_observation(client, service)
    require(observed['stable']['process']['max_num_seqs'] == args.server_max_num_seqs, 'declared serving capacity differs')
    runtime_path = out / 'runtime-before.json'
    if runtime_path.exists(): require(json.loads(runtime_path.read_bytes())['stable'] == observed['stable'], 'serving runtime changed')
    else: public.write_json(runtime_path, observed)
    fixed.append(runtime_path); before = ready.artifact_snapshot(root, split, work, businesses, freeze, fixed)
    identity = build_run_identity(split, questions, cfg, MODEL, examples=EXAMPLES, base_url=args.base_url,
        model_info=observed['stable']['served'], workers=args.workers, business_ids=businesses)
    identity.pop('run_id')
    identity['full_train'] = {'runner_sha256': sha(__file__), 'scorer_sha256': sha(Path(__file__).with_name('score_train.py')),
        'frozen_artifacts': before, 'source_freeze_sha256': FREEZE_SHA, 'raw_manifest_sha256': RAW_MANIFEST_SHA,
        'questions_sha256': QUESTIONS_SHA, 'reference_sha256': ANSWERS_SHA, 'reference_path': str(reference),
        'split_path': str(split), 'work_path': str(work), 'root_path': str(root), 'raw_manifest_path': str(raw_manifest),
        'server_max_num_seqs_declared': args.server_max_num_seqs, 'infra_retry_passes': args.infra_retries,
        'preparation_failures_terminal': True, 'preparation_llm_calls': 0, 'optimizer_updates': 0,
        'official_references_used_only_after_all_3000_records': True, 'strict_journal_before_labels': True,
        'runtime': observed['stable'], 'service_receipt_path': str(service_path),
        'service_receipt_sha256': args.service_receipt_sha256,
        'comparability_limits': 'Selected V45 source/config/R0-238; fresh TRAIN contexts and serving batches. DEV/example exposure reported; HOLDOUT is business-separated, not untouched by all historical development.'}
    identity['run_id'] = digest(identity)
    canonical, journal = out / 'records.jsonl', out / 'attempt-records.jsonl'
    if ready.pin_manifest(canonical, identity, journal=journal): public.write_json(out / 'frozen-artifacts.before.json', before)
    recover_tail(journal)
    history = read(journal) if journal.exists() else []
    records, attempts = strict_records(history, questions, identity['run_id'], args.infra_retries)
    check_preparation_records(records, attempts, failed)
    failures = [{**terminal_failure(q, 'prepare_failed', failed[q['business_id']]), 'retryable': False}
                for q in questions if q['business_id'] in failed and q['id'] not in records]
    append_records(journal, failures, run_id=identity['run_id'], gold=None)
    pipe = make_pipeline(split, databases, work, client); started = time.monotonic()
    try:
        for _ in range(args.infra_retries + 1):
            history = read(journal); records, attempts = strict_records(history, questions, identity['run_id'], args.infra_retries)
            todo = [q for q in questions if q['business_id'] in databases and needs_attempt(records.get(q['id']), attempts[q['id']], args.infra_retries)]
            if not todo: break
            print(f'FULL_TRAIN pending={len(todo)} completed={len(records)} run_id={identity["run_id"]}', flush=True)
            blind_plan(plan, pipe, todo, cfg, journal, args.workers, identity['run_id'])
            records, attempts = strict_records(read(journal), questions, identity['run_id'], args.infra_retries)
            public.write_rows(canonical, [records[q['id']] for q in questions if q['id'] in records])
    finally:
        after = ready.artifact_snapshot(root, split, work, businesses, freeze, fixed, validate=False)
        public.write_json(out / 'frozen-artifacts.after.json', {'unchanged': before == after, **after})
        require(before == after, 'frozen source/config/raw/prepared inputs changed during inference')
    verify_source(root); verify_raw(split, raw_manifest, reference)
    runtime_after = runtime_observation(client, service); public.write_json(out / 'runtime-after.json', runtime_after)
    require(observed['stable'] == runtime_after['stable'], 'serving runtime changed during inference')
    history = read(journal); records, attempts = strict_records(history, questions, identity['run_id'], args.infra_retries)
    public.write_rows(canonical, [records[q['id']] for q in questions if q['id'] in records])
    require(set(records) == {q['id'] for q in questions}, 'inference incomplete; references stay closed')
    check_canonical(read(canonical), questions, records)
    check_preparation_records(records, attempts, failed)
    labels_sha = sha(reference)
    result = evaluate_complete(questions, splits, records, examples, attempts, args.infra_retries,
        lambda: read_labels(reference, set(records)), score_single_prediction)
    require(sha(reference) == labels_sha == ANSWERS_SHA, 'official labels changed')
    public.write_rows(out / 'submission.jsonl', [{'id': q['id'], **records[q['id']]['prediction']}
        if records[q['id']].get('prediction') else {'id': q['id'], 'type': 'abstain'} for q in questions])
    public.write_rows(out / 'scored.jsonl', result.pop('details'))
    public.write_json(out / 'evaluation-oracle-freeze.json', {'unchanged': True,
        'before': {str(reference): labels_sha}, 'after': {str(reference): sha(reference)}})
    telemetry = [a for row in history for sample in row.get('samples', []) for a in sample.get('attempts', [])]
    telemetry += [r['intent_extraction'] for r in history if isinstance(r.get('intent_extraction'), dict)]
    result.update(run_id=identity['run_id'], source_freeze_sha256=FREEZE_SHA, config=asdict(cfg),
        manifest_sha256=sha(canonical.with_suffix('.run.json')), records_sha256=sha(canonical),
        submission_sha256=sha(out / 'submission.jsonl'), inference_reference_blind=True,
        frozen_artifacts_unchanged=True, strict_terminal_journal_verified=True, expected_questions=3000,
        preparation_failures=failed, record_attempts=len(history), maximum_records_per_question=max(attempts.values()),
        historical_infrastructure_records=sum(is_transient(row) for row in history),
        statuses=dict(Counter(r['status'] for r in records.values())), calls=len(telemetry),
        cutoffs=sum(a.get('finish_reason') == 'length' for a in telemetry),
        call_errors=sum(bool(a.get('call_error')) for a in telemetry),
        prompt_tokens=sum(a.get('prompt_tokens') or 0 for a in telemetry),
        completion_tokens=sum(a.get('completion_tokens') or 0 for a in telemetry),
        missing_completion_token_counts=sum(a.get('completion_tokens') is None for a in telemetry),
        wall_s_this_invocation=round(time.monotonic() - started, 3), optimizer_updates=0,
        all_terminal_noninfra=not result['preparation_failure_questions'] and not result['infrastructure_failure_questions'])
    public.write_json(out / 'metrics.json', result)
    public.write_json(out / 'terminal-pins.json', {name: sha(out / name) for name in sorted(TERMINAL_FILES)})
    print('FULL_TRAIN_COMPLETE ' + json.dumps({**result['all'], 'run_id': identity['run_id'],
        'preparation_failure_questions': result['preparation_failure_questions'],
        'infrastructure_failure_questions': result['infrastructure_failure_questions']}), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
