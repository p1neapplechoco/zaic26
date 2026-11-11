#!/usr/bin/env python3
"""Offline research-only DEV plan certification; never inference or training.

Candidate execution is necessary but insufficient: reviewed request records are
authored separately, and unreviewed rows remain pending even after exact execution.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
FROZEN = ROOT / 'research/goal096/frozen-v45'
WORK = ROOT / 'local/goal096-dev-certification'
SLOTS = ('measure', 'period', 'scope', 'unit', 'order', 'output_grain')


def require(value, reason):
    if not value:
        raise ValueError(reason)


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), default=str).encode()).hexdigest()


def write_json(name, value):
    (HERE / name).write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + '\n')


def write_jsonl(name, rows):
    (HERE / name).write_text(''.join(json.dumps(row, ensure_ascii=False, sort_keys=True, default=str) + '\n' for row in rows))


def verify_files(base, pins):
    for name, pin in pins.items():
        path = base / name
        require(not path.is_symlink() and path.is_file() and sha(path) == pin, 'source_pin:' + name)


def check_caps(cache_version, semantic_version, llm, source_count):
    require((cache_version, semantic_version, llm, source_count) == (8, 36, None, 58), 'native_source_caps')


def check_disjoint(train, validation, pool):
    forbidden = {r['question_id'] for r in validation}
    require(not forbidden & {r['question_id'] for r in train}, 'validation_in_supervised_training')
    require(not forbidden & {r['question_id'] for r in pool}, 'validation_in_serving_retrieval')


def normalized_plan(plan):
    if isinstance(plan, list):
        return [normalized_plan(x) for x in plan]
    if isinstance(plan, dict):
        return {k: normalized_plan(v) for k, v in plan.items() if not (k == 'args' and not v)}
    return plan


def review_gate(row, review):
    if review is None:
        return 'independent_request_review_missing'
    if review.get('decision') != 'reviewed':
        return 'request_review_' + review.get('decision', 'pending') + ':' + review.get('reason', '')
    text_bound = (review.get('question_sha256') == digest(row['question']) or
                  review.get('question_text_sha256') == hashlib.sha256(row['question'].encode()).hexdigest())
    if (review.get('question_id') != row['question_id'] or not text_bound
            or review.get('as_of_date') != row['as_of_date']):
        return 'request_review_original_context_mismatch'
    if not review.get('request_evidence') or any(not review.get('semantic_notes', {}).get(key) for key in SLOTS):
        return 'request_review_slots_incomplete'
    if normalized_plan(review.get('expected_plan')) != normalized_plan(row['plan']):
        return 'independently_authored_plan_disagrees'
    return None


def verify_review_provenance(row, review):
    require(review.get('policy_path') == 'data/train/rulebook.md' and
            review.get('policy_sha256') == sha(ROOT / 'data/train/rulebook.md'), 'review_policy_pin')
    readme = 'data/train/data/' + row['business_id'] + '/README.md'
    require(review.get('business_readme_path') == readme and review.get('business_readme_sha256') == sha(ROOT / readme),
            'review_business_readme_pin')
    require(all(isinstance(quote, str) and quote in row['question'] for quote in review.get('request_evidence', [])),
            'review_evidence_not_in_original_request')
    proof = review.get('source_unit_proof')
    if proof:
        name = proof.get('physical_source') or proof.get('physical_catalogue')
        require(isinstance(name, str) and Path(name).parent == Path('data/train/data') / row['business_id'], 'review_unit_source_scope')
        require(sha(ROOT / name) == proof['sha256'], 'review_unit_source_pin')
        monthly = proof.get('requested_month_sale_scope')
        if monthly:
            require(Path(monthly['source_file']).name == monthly['source_file'], 'review_month_source_scope')
            require(sha(ROOT / 'data/train/data' / row['business_id'] / monthly['source_file']) == monthly['source_sha256'], 'review_month_source_pin')
        if proof.get('conversion_source'):
            name = proof['conversion_source']
            require(Path(name).parent == Path('data/train/data') / row['business_id'], 'review_conversion_scope')
            require(sha(ROOT / name) == proof['conversion_source_sha256'], 'review_conversion_pin')


def family(plan):
    out = {k: plan[k] for k in ('type', 'measure', 'by') if k in plan}
    if plan.get('items'):
        out['items'] = [family(x) for x in plan['items']]
    if plan.get('period'):
        out['period_kind'] = plan['period']['kind']
    if plan.get('args'):
        out['argument_keys'] = sorted(plan['args'])
    if plan.get('where'):
        out['where'] = [[x['field'], x.get('op', 'eq')] for x in plan['where']]
    if plan.get('compare'):
        out['compare'] = {'kind': plan['compare']['kind']}
    if plan.get('pick'):
        out['pick_output'] = plan['pick']['output']
    if plan.get('having'):
        out['having_op'] = plan['having']['op']
    return out


def read_allowed_questions(path, allowed):
    rows = []
    for line in path.open():
        biz = re.search(r'"business_id"\s*:\s*"([^"]+)"', line)
        require(biz is not None, 'question_business_metadata_missing')
        # Filter by metadata BEFORE decoding or retaining question text.
        if biz[1] in allowed:
            rows.append(json.loads(line))
    return rows


def inputs():
    proposal_path = ROOT / 'research/goal096/finetuning/proposal-inventory.json'
    proposal = json.loads(proposal_path.read_text())
    split = json.loads((FROZEN / 'src/plan/splits.json').read_text())
    allowed = set(split['dev'])
    require(len(allowed) == 20 and not allowed & set(split['holdout']), 'frozen_DEV20')
    require(allowed == set(proposal['training_businesses'] + proposal['business_validation_businesses']), 'proposal_DEV_split')
    examples_path = FROZEN / 'src/plan/examples.jsonl'
    require(sha(examples_path) == proposal['source_pins']['src/plan/examples.jsonl'], 'candidate_pin')
    examples = [json.loads(x) for x in examples_path.read_text().splitlines()]
    require(len(examples) == 238 and all(x['business_id'] in allowed for x in examples), 'DEV_candidates_only')
    questions = read_allowed_questions(ROOT / 'data/train/questions.jsonl', allowed)
    contexts = {}
    for q in questions:
        contexts.setdefault((q['business_id'], q['question'], q['as_of_date']), []).append(q)
    rows = []
    for index, e in enumerate(examples):
        matched = contexts.get((e['business_id'], e['question'], e['as_of_date']), [])
        require(len(matched) == 1, 'exact_original_request_correspondence')
        fid = digest(family(e['plan']))
        legacy = e['plan']['type'] == 'unanswerable'
        if not legacy and e['business_id'] in proposal['training_businesses']:
            require(fid in proposal['structural_families'], 'structural_family_drift:' + str(index))
        partition = ('business_validation' if e['business_id'] in proposal['business_validation_businesses'] else
                     'template_validation' if fid in proposal['template_validation_family_ids'] else 'training')
        rows.append(dict(example_index=index, **e, question_id=matched[0]['id'], family_id=fid,
                         partition=partition, legacy=legacy, question_sha256=digest(e['question'])))
    ids = {x['question_id'] for x in rows}
    refs = {}
    for line in (ROOT / 'data/train/answers.jsonl').open():
        ident = re.search(r'"id"\s*:\s*"([^"]+)"', line)
        require(ident is not None, 'reference_id_missing')
        if ident[1] in ids:
            refs[ident[1]] = json.loads(line)
    require(len(refs) == 238, 'reference_correspondence')
    counts = Counter(x['partition'] for x in rows if not x['legacy'])
    require(dict(counts) == proposal['oracle_provisional_partition_counts'], 'frozen_provisional_partition')
    return proposal, split, rows, refs, {'proposal_sha256': sha(proposal_path), 'candidate_sha256': sha(examples_path),
        'frozen_split_sha256': sha(FROZEN / 'src/plan/splits.json')}


def build_context(biz):
    sys.path.insert(0, str(FROZEN))
    from src.agent.data_layer import CACHE_VERSION, build_business_db
    from src.plan.semantic import SEM_VERSION, build_semantic
    from src.plan.names import NameIndex
    source = ROOT / 'data/train/data' / biz
    physical = {p.name: sha(p) for p in sorted(source.iterdir()) if p.is_file()}
    raw = build_business_db(source, WORK / 'raw', ROOT / 'data/train/calendar.csv')
    sem = build_semantic(biz, raw, (source / 'README.md').read_text(), WORK / 'semantic', llm=None)
    names = NameIndex.from_semantic(sem)
    record = {'physical_source_path': str(source.relative_to(ROOT)), 'physical_file_sha256': physical,
        'raw_db_sha256': sha(raw), 'raw_meta_sha256': sha(raw.with_suffix('.meta.json')),
        'semantic_db_sha256': sha(sem.path), 'semantic_json_sha256': sha(WORK / 'semantic' / (biz + '.semantic.json')),
        'semantic_status': sem.status, 'cache_version': CACHE_VERSION, 'semantic_version': SEM_VERSION,
        'llm': None, 'source_bundle_sha256': digest(physical)}
    print('context', biz, sem.status, flush=True)
    return biz, sem, names, record


def verify_artifacts():
    summary = json.loads((HERE / 'summary.json').read_text())
    verify_files(HERE, summary['artifact_sha256'])
    source = json.loads((HERE / 'source-provenance.json').read_text())
    verify_files(FROZEN, source['source58_sha256'])
    verify_files(ROOT, {source['policy_path']: source['policy_sha256'], source['calendar_path']: source['calendar_sha256']})
    proposal, split, rows, references, _ = inputs()
    by_id = {r['question_id']: r for r in rows}
    for biz, record in source['businesses'].items():
        require(biz in split['dev'], 'non_DEV_source')
        verify_files(ROOT / record['physical_source_path'], record['physical_file_sha256'])
        require(record['source_bundle_sha256'] == digest(record['physical_file_sha256']), 'source_bundle_pin')
    read = lambda name: [json.loads(x) for x in (HERE / name).read_text().splitlines()]
    receipts = read('execution-receipts.jsonl')
    traces = {r['question_id']: r['trace'] for r in read('native-traces.jsonl')}
    reviews = {}
    for path in sorted(HERE.glob('authored-review-*.jsonl')):
        for review in read(path.name):
            require(review['example_index'] not in reviews, 'duplicate_review')
            reviews[review['example_index']] = review
    for receipt in receipts:
        row = by_id[receipt['question_id']]
        require(receipt['reference_sha256'] == digest(references[row['question_id']]), 'supplied_reference_pin')
        require(receipt['target_plan_sha256'] == digest(row['plan']), 'target_plan_pin')
        require(receipt['source_bundle_sha256'] == source['businesses'][row['business_id']]['source_bundle_sha256'], 'execution_source_pin')
        body = {k: v for k, v in receipt.items() if k != 'native_execution_sha256'}
        require(receipt['native_execution_sha256'] == digest({'receipt': body, 'trace': traces[row['question_id']]}), 'native_execution_pin')
        review = reviews.get(row['example_index'])
        if review is not None:
            verify_review_provenance(row, review)
            require(receipt['authored_review_sha256'] == digest(review), 'authored_review_pin')
        if receipt['status'] == 'accepted':
            require(review_gate(row, review) is None and receipt['supplied_reference_matches'] is True, 'acceptance_semantic_gate')
    train, val, pool = read('accepted-train.jsonl'), read('accepted-validation.jsonl'), read('serving-retrieval-pool.jsonl')
    check_disjoint(train, [r for r in rows if r['partition'] != 'training'], pool)
    require(pool == train, 'accepted_training_only_retrieval_pool')
    accepted_ids = {r['question_id'] for r in receipts if r['status'] == 'accepted'}
    require(accepted_ids == {r['question_id'] for r in train + val}, 'accepted_id_inventory')
    for row in train + val:
        require(set(row) == {'example_index', 'question_id', 'business_id', 'question', 'as_of_date', 'plan', 'partition', 'family_id'}, 'supervision_field_caps')
        require(row['plan']['type'] != 'unanswerable' and row['business_id'] in split['dev'], 'target_source_caps')
        require(all(row[key] == by_id[row['question_id']][key] for key in row), 'supervised_original_request_plan_binding')
    require({k: sum(r['status'] == k for r in receipts) for k in ('accepted', 'quarantine', 'pending')} == summary['counts'], 'receipt_count_pin')
    require(len(source['businesses']) == 20 and len(receipts) == 238, 'complete_DEV_inventory')
    check_caps(summary['cache_version'], summary['semantic_version'], None, len(source['source58_sha256']))
    result = {'status': 'passed', 'summary_sha256': sha(HERE / 'summary.json'), 'source58_pins': 58,
        'DEV_physical_source_contexts': 20, 'execution_receipts': 238, 'native_execution_hashes_verified': 238,
        'reference_pins_verified': 238, 'validation_in_supervised_train_or_retrieval': 0,
        'checks': ['artifact tamper pins', 'frozen source58 pins', 'DEV physical sources/policy/calendar pins',
            'supplied-reference and target pins', 'native execution/trace hashes', 'split isolation and supervision fields']}
    write_json('verification.json', result)
    return result


def run():
    os.environ['TMPDIR'] = '/home/pineapple/.cache/zaic26-tests'
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['TRANSFORMERS_OFFLINE'] = '1'
    os.environ['CUDA_VISIBLE_DEVICES'] = ''
    require(Path(os.environ['TMPDIR']).is_dir(), 'TMPDIR_missing')
    require(not any(k == 'src' or k.startswith('src.') for k in sys.modules), 'main_src_already_imported')
    sys.path.insert(0, str(FROZEN))
    import src
    require(Path(src.__file__).resolve().is_relative_to(FROZEN), 'frozen_import_required')
    from src.agent.data_layer import CACHE_VERSION, build_business_db
    from src.plan.semantic import SEM_VERSION, build_semantic
    from src.plan.engine import evaluate
    from src.plan.names import NameIndex
    from src.plan.periods import load_calendar
    from src.evaluator import score_single_prediction
    source58 = json.loads((ROOT / 'research/goal096/teaching/manifest.json').read_text())['source_files']
    check_caps(CACHE_VERSION, SEM_VERSION, None, len(source58))
    verify_files(FROZEN, source58)
    proposal, split, rows, refs, pins = inputs()
    WORK.mkdir(parents=True, exist_ok=True)
    calendar = ROOT / 'data/train/calendar.csv'
    contexts, source_records = {}, {}
    with ProcessPoolExecutor(max_workers=3) as executor:
        for biz, sem, names, record in executor.map(build_context, split['dev']):
            contexts[biz] = (sem, names)
            source_records[biz] = record
    cal = load_calendar(str(calendar))
    review_paths = sorted(HERE.glob('authored-review-*.jsonl'))
    reviews = {}
    for path in review_paths:
        for line in path.read_text().splitlines():
            review = json.loads(line)
            require(review['example_index'] not in reviews, 'duplicate_request_review')
            reviews[review['example_index']] = review
    for row in rows:
        if row['example_index'] in reviews:
            verify_review_provenance(row, reviews[row['example_index']])
    receipts, traces, accepted = [], [], []
    for row in rows:
        sem, names = contexts[row['business_id']]
        reference = refs[row['question_id']]
        receipt = {k: row[k] for k in ('example_index', 'question_id', 'business_id', 'partition', 'family_id', 'question_sha256')}
        receipt.update(reference_sha256=digest(reference), target_plan_sha256=digest(row['plan']),
            source_bundle_sha256=source_records[row['business_id']]['source_bundle_sha256'],
            status='pending', reason='independent_request_review_missing')
        trace = []
        if row['legacy']:
            receipt.update(status='quarantine', reason='legacy_unanswerable_reason_object_requires_independent_fact_proof')
        else:
            try:
                require(sem.status == 'ok', 'native_semantic_norm_fail')
                pred = evaluate(row['plan'], sem, names, row['as_of_date'], cal, trace=trace)
                exact = score_single_prediction(pred, reference) == 1
                receipt.update(native_prediction=pred, supplied_reference_matches=exact)
                if pred['type'] in {'unsupported', 'unanswerable', 'abstain'}:
                    receipt.update(status='quarantine', reason='native_execution_returns_' + pred['type'] + '_requires_separate_fact_review')
                elif not exact:
                    receipt.update(status='quarantine', reason='native_execution_reference_mismatch')
                else:
                    reason = review_gate(row, reviews.get(row['example_index']))
                    receipt['reason'] = reason
                    if reason is None:
                        receipt['status'] = 'accepted'
                        accepted.append({k: row[k] for k in ('example_index', 'question_id', 'business_id', 'question', 'as_of_date', 'plan', 'partition', 'family_id')})
                    elif reason != 'independent_request_review_missing':
                        receipt['status'] = 'quarantine' if not reason.startswith('request_review_pending') else 'pending'
            except Exception as exc:
                receipt.update(status='quarantine', reason='native_execution_error:' + type(exc).__name__ + ':' + str(exc))
        receipt['authored_review_sha256'] = digest(reviews[row['example_index']]) if row['example_index'] in reviews else None
        receipt['native_execution_sha256'] = digest({'receipt': receipt, 'trace': trace})
        traces.append({'question_id': row['question_id'], 'trace': trace})
        receipts.append(receipt)
    train = [x for x in accepted if x['partition'] == 'training']
    validation = [x for x in accepted if x['partition'] != 'training']
    all_validation = [x for x in rows if x['partition'] != 'training']
    check_disjoint(train, all_validation, train)
    require(not {x['business_id'] for x in train} & set(proposal['business_validation_businesses']), 'business_validation_leakage')
    require(not {x['family_id'] for x in train} & set(proposal['template_validation_family_ids']), 'template_validation_leakage')
    from src.plan.examples import mask, _entities
    train_masks = {mask(x['question'], _entities(x['plan'])) for x in train}
    require(not any(mask(x['question'], _entities(x['plan'])) in train_masks
                    for x in rows if x['partition'] == 'template_validation'), 'template_validation_mask_leakage')
    write_jsonl('accepted-train.jsonl', train)
    write_jsonl('accepted-validation.jsonl', validation)
    write_jsonl('serving-retrieval-pool.jsonl', train)
    write_jsonl('execution-receipts.jsonl', receipts)
    write_jsonl('native-traces.jsonl', traces)
    write_jsonl('partitioned-candidates.jsonl', rows)
    write_json('source-provenance.json', {'frozen_import_root': str(FROZEN.relative_to(ROOT)), 'source58_sha256': source58,
        'policy_path': 'data/train/rulebook.md', 'policy_sha256': sha(ROOT / 'data/train/rulebook.md'),
        'calendar_path': 'data/train/calendar.csv', 'calendar_sha256': sha(calendar), 'businesses': source_records, **pins})
    summary = {'status': 'research_only_partial_semantic_certification_no_training', 'original_request_exact_matches': 238,
        'eligible_candidates': 234, 'legacy_quarantine': 4, 'independently_authored_review_records': len(reviews),
        'request_review_decisions': dict(Counter(x['decision'] for x in reviews.values())),
        'counts': {k: sum(x['status'] == k for x in receipts) for k in ('accepted', 'quarantine', 'pending')},
        'quarantine_or_pending_reasons': dict(Counter(x['reason'] for x in receipts if x['status'] != 'accepted')),
        'accepted_by_partition': dict(Counter(x['partition'] for x in accepted)),
        'native_reference_matches': sum(x.get('supplied_reference_matches', False) for x in receipts),
        'native_unanswerable_results': sum(x.get('native_prediction', {}).get('type') == 'unanswerable' for x in receipts),
        'provisional_partition_counts': proposal['oracle_provisional_partition_counts'],
        'validation_excluded_from_both_train_and_retrieval': True, 'retrieval_pool_rows': len(train),
        'public_rows': 0, 'holdout_rows': 0, 'synthetic_rows': 0, 'model_calls': 0, 'optimizer_steps': 0,
        'source_contexts': len(contexts), 'cache_version': 8, 'semantic_version': 36, 'source_file_count': 58,
        'source58_manifest_sha256': digest(source58), 'artifact_sha256': {p.name: sha(p) for p in sorted(HERE.iterdir())
            if p.is_file() and p.name not in {'summary.json', 'README.md', 'verification.json'}},
        'measurement_boundary': 'No training, serving integration, or PA gain measured. Pending rows are not certified.'}
    write_json('summary.json', summary)
    verify_artifacts()
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    if sys.argv[1:] == ['--verify']:
        print(json.dumps(verify_artifacts(), indent=2))
    else:
        require(not sys.argv[1:], 'only_--verify_or_no_arguments_supported')
        run()
