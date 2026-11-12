"""Offline audit of sealed V52 residual traces; never used by inference."""
from collections import Counter
from pathlib import Path
import hashlib
import importlib
import json
import re
import sys

ROOT = Path(__file__).resolve().parents[5]
HERE = Path(__file__).resolve().parent
REVIEW = HERE.parent / 'public-terminal-review/v2'
SOURCE = ROOT / 'research/goal096/candidate-v52-test-fixed'
PROVENANCE = REVIEW / 'terminal-provenance.json'
SCORE = REVIEW / 'independent-official-score.json'
SCORE_SHA = '8361d25111a54309c91c1d3df5f26c458d3c6f50178c6838adcc85332a0c2b65'
EVALUATOR_SHA = '957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77'
WRONG = {
    'measure_or_operation': ['q_0a9819711554', 'q_60022421ae73', 'q_b4171cc74531', 'q_d76d6563e547', 'q_dbb9f4aff4c3', 'q_f3a93a869037'],
    'output_shape_or_order': ['q_59b28582f30e', 'q_78f694893432'],
    'unit_cohort_omitted': ['q_ce16270f4c20'],
    'month_omitted': ['q_cfa36137a14a'],
    'required_reason_qualifier_dropped': ['q_a897b21c864d'],
    'display_label_discrepancy': ['q_575157e63e1c', 'q_67412073e116', 'q_693e2a329c10', 'q_b0bffe2031c5', 'q_b38db1ef2bcc'],
    'identity_scope_discrepancy_unreplayed': ['q_32733a8ce625', 'q_7de8d58e315c', 'q_b6d750b9ba50'],
}
ABSTAIN = {
    'source_unanswerable_not_certified': ['q_1bd68f25b288', 'q_1d7f8fb3a5df', 'q_29efb04a938b', 'q_35b891c4eebe', 'q_408c2137f088', 'q_611bf24dd2f9', 'q_6e929cf36203', 'q_7c6452fd1c4b', 'q_b5e65648c9dc', 'q_e2e4e0639619', 'q_fa1084dc1d3f'],
    'literal_or_job_scope_resolution': ['q_3b20bc6d6427', 'q_4e280a1755de', 'q_5160c511711f', 'q_56ffb6b638d7', 'q_5971d8343cc7', 'q_9ee4a6de0ca1', 'q_c38425d8aec8', 'q_d27e2e7a44a6', 'q_f963e5fc774c', 'q_f9c2f8a2a73e'],
    'temporal_or_ordered_month_interpretation': ['q_014cdcc1da6e', 'q_052834325528', 'q_62010007db00'],
    'quantity_unit_semantics': ['q_393d0d4ee0e2'],
    'group_count_or_threshold': ['q_4d20e306e0bc', 'q_4f77d67fdf9c', 'q_b01bee67cde2'],
    'ordered_bucket_output': ['q_7ab1e13137e3'],
    'share_population_scope': ['q_7d236c308111'],
    'debt_scope_filter_or_required_period': ['q_77264ae59960', 'q_9eddae22a244'],
    'price_window_boundary_and_quorum': ['q_1a312c2f71ac'],
    'planner_cutoff_only_in_other_samples': ['q_b33016c0dd71'],
}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(name, data):
    (HERE / name).write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def selected_lines(path, ids):
    """Only decode selected JSON objects; other records are read as opaque lines."""
    selected, total = {}, 0
    with path.open() as stream:
        for line in stream:
            if not line.strip():
                continue
            total += 1
            match = re.match(r'\{"id":\s*"([^"]+)"', line)
            assert match, 'expected sealed serialization with leading question identity'
            if match[1] in ids:
                row = json.loads(line)
                assert row['id'] not in selected
                selected[row['id']] = row
    assert set(selected) == ids
    return selected, total


def main():
    p = json.loads(PROVENANCE.read_text())
    assert p['status'] == 'PASS_terminal_provenance' and p['completed_cases'] == 1000 and p['terminal_complete'] and p['process_exited']
    files = Path(p['verified_files'])
    pins = {str(PROVENANCE.relative_to(ROOT)): sha(PROVENANCE), str(SCORE.relative_to(ROOT)): SCORE_SHA}
    assert sha(SCORE) == SCORE_SHA
    for name in ['records.jsonl', 'questions.jsonl', 'records.run.json', 'metrics.json', 'source-freeze.json']:
        path = files / name
        assert sha(path) == p['terminal_file_pins'][name]
        pins[str(path.relative_to(ROOT))] = sha(path)
    for name in ['src/evaluator.py', 'src/plan/vote.py', 'src/plan/schema.py', 'src/plan/pipeline.py', 'src/plan/semantic.py', 'src/plan/source_facts.py', 'src/plan/model_intent.py']:
        path = SOURCE / name
        assert sha(path) == json.loads((files / 'source-freeze.json').read_text())[name]
        pins[str(path.relative_to(ROOT))] = sha(path)
    assert sha(SOURCE / 'src/evaluator.py') == EVALUATOR_SHA
    sys.path.insert(0, str(SOURCE))
    metric = importlib.import_module('src.evaluator').score_single_prediction
    decide = importlib.import_module('src.plan.vote').decide
    full = json.loads(SCORE.read_text())
    assert full['all'] == {'n': 1000, 'correct': 947, 'wrong': 19, 'abstain': 34, 'PA': .928}
    residual = {row['id']: row for row in full['details'] if row['score'] != 1}
    categories = {qid: ('wrong', name) for name, ids in WRONG.items() for qid in ids}
    categories.update({qid: ('abstain', name) for name, ids in ABSTAIN.items() for qid in ids})
    assert set(categories) == set(residual) and len(categories) == 53
    records, records_seen = selected_lines(files / 'records.jsonl', set(residual))
    questions, questions_seen = selected_lines(files / 'questions.jsonl', set(residual))
    cases, cutoffs, correct_saved, vote_replays = [], [], [], 0
    advice_counts = Counter()
    private = []
    for qid in questions:
        row, ref = records[qid], residual[qid]['reference']
        assert row['question'] == questions[qid]['question']
        assert row['business_id'] == questions[qid]['business_id']
        kind, mechanism = categories[qid]
        assert residual[qid]['score'] == (-1 if kind == 'wrong' else 0)
        scores = [metric(sample['answer'], ref) for sample in row['samples']]
        if row['samples']:
            prediction, reason = decide(row['samples'], 'ok')
            assert prediction == row['prediction'] and reason == row['status']
            vote_replays += 1
        else:
            assert qid == 'q_b38db1ef2bcc' and row['status'] == 'source_plan'
        cutoff_count = sum(a.get('finish_reason') == 'length' for sample in row['samples'] for a in sample['attempts'])
        if cutoff_count:
            cutoffs.append({'id': qid, 'decision': kind, 'planner_cutoffs': cutoff_count})
        if 1 in scores:
            assert kind == 'abstain' and scores.count(1) == 1
            correct_saved.append({'id': qid, 'sample_scores': scores, 'correct_sample_indices': [i for i, score in enumerate(scores) if score == 1]})
        certificate = [{'fact': c.get('fact'), 'decision': c.get('decision'), 'reason': c.get('reason')} for c in row.get('source_fact_certificates', [])]
        advice = []
        marker = '\nUNTRUSTED_INTENT_HYPOTHESES_JSON\n'
        for sample in row['samples']:
            payloads = [json.loads(message['content'].split(marker, 1)[1])
                for message in sample['messages'] if message['role'] == 'user' and marker in message['content']]
            assert len(payloads) <= 1
            if payloads:
                assert payloads[0]['trust'] == 'UNTRUSTED'
                advice.append(payloads[0])
        assert len(advice) in {0, len(row['samples'])}
        advice_counts[(kind, bool(advice))] += 1
        cases.append({'id': qid, 'business_id': row['business_id'], 'decision': kind, 'primary_mechanism': mechanism,
            'reference_type': ref['type'], 'prediction_type': row['prediction']['type'] if row['prediction'] else None,
            'final_reason': row['status'], 'sample_scores': scores, 'sample_statuses': [s['status'] for s in row['samples']],
            'planner_cutoffs': cutoff_count, 'source_certificates': certificate,
            'advice_exposed_to_all_planner_samples': bool(advice),
            'advice_field_values': {field: entry['value'] for field, entry in advice[0]['fields'].items()} if advice else {}})
        private.append({'question': questions[qid], 'score': residual[qid], 'record': row})
    assert len(correct_saved) == 8 and len(cutoffs) == 16 and sum(c['planner_cutoffs'] for c in cutoffs) == 34
    assert vote_replays == 52
    saved = records['q_78f694893432']['prediction']['answer']['rows']
    assert sum(row[1] for row in saved) == residual['q_78f694893432']['reference']['answer']
    buckets = records['q_59b28582f30e']['prediction']['answer']['rows']
    mapping = dict(buckets)
    assert [mapping[k] for k in ['[0,8)', '[8,16)', '[16,inf)']] == residual['q_59b28582f30e']['reference']['answer']
    result = {'scope': 'manual classification of sealed residual traces; not production detectors or new answers',
        'run_id': p['study_id'], 'all': full['all'], 'residual_questions': 53,
        'wrong_primary_counts': {k: len(v) for k, v in WRONG.items()}, 'abstain_primary_counts': {k: len(v) for k, v in ABSTAIN.items()},
        'abstain_reference_types': dict(Counter(c['reference_type'] for c in cases if c['decision'] == 'abstain')),
        'wrong_with_correct_saved_sample': 0, 'abstain_with_one_correct_saved_sample': correct_saved,
        'ordinary_vote_decisions_reproduced': vote_replays, 'wrong_direct_source_plan_cases': 1,
        'residual_advice_exposure': {'wrong_exposed': advice_counts['wrong', True], 'wrong_not_exposed': advice_counts['wrong', False],
            'abstain_exposed': advice_counts['abstain', True], 'abstain_not_exposed': advice_counts['abstain', False]},
        'residual_cutoff_questions': cutoffs, 'residual_planner_cutoffs': 34,
        'saved_values_checks': {'unrequested_item_table_sum_equals_scalar_reference': True, 'debt_bucket_values_in_requested_order_equal_list_reference': True},
        'cases': cases, 'limitations': ['No raw-source arithmetic, catalog lookup or native execution performed.',
            'Three identity/scope numeric discrepancies remain un-replayed; not proof of a specific source merge.',
            'Display discrepancies may involve accepted aliases unavailable in the local reference; grader unchanged.',
            'Exactly quoted model interpretations are hypotheses, not semantic proof. Model-advice causality was not tested.',
            'Correct saved minorities do not justify lowering the ordinary quorum.']}
    write('MECHANISMS.json', result)
    write('CASES.private.json', private)
    for relative, expected in pins.items():
        assert sha(ROOT / relative) == expected
    verification = {'status': 'PASS_offline_trace_audit', 'input_pins': pins, 'residuals': 53, 'wrong': 19, 'abstain': 34,
        'read_boundaries_this_reproduction': {'independent_full_score_details_decoded': 1000, 'reference_answer_contents_inspected': 53,
            'canonical_record_lines_read_opaque_or_selected': records_seen, 'canonical_record_bodies_decoded': 53,
            'official_question_lines_read_opaque_or_selected': questions_seen, 'official_question_bodies_decoded': 53,
            'nonresidual_inference_bodies_decoded': 0, 'separate_original_owner_reference_opened': False},
        'exploratory_session_read_boundary': {'official_question_JSON_rows_decoded_in_first_assembly': 1000,
            'unique_question_contents_semantically_inspected': 53, 'unique_inference_record_bodies_decoded': 53,
            'full_independent_score_details_decoded': 1000, 'unique_reference_answer_contents_inspected': 53,
            'note': 'Subsequent compact views re-read the same53 residuals. The final reproducible audit decodes only53 selected official question bodies; the initial exploratory assembler parsed all1000 question rows.'},
        'source_files_rechecked': 7, 'vote_replays': vote_replays, 'correct_saved_minority_questions': len(correct_saved),
        'manual_primary_classification_covers_exact_residual_ids': True, 'source_metric_production_files_changed': 0,
        'model_network_remote_native_execution_calls': 0, 'new_aliases_or_QA_rows': 0,
        'audit_sha256': sha(__file__), 'mechanisms_sha256': sha(HERE / 'MECHANISMS.json')}
    write('VERIFICATION.json', verification)
    print(json.dumps({k: verification[k] for k in ['status', 'residuals', 'wrong', 'abstain', 'vote_replays', 'correct_saved_minority_questions']}))


if __name__ == '__main__':
    main()
