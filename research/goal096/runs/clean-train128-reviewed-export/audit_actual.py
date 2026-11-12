"""Independent exported-ID/mask/context audit; never decodes record answers or references."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import statistics
import types
import zlib

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
GATES = HERE/'gates-v1'
DATA = HERE/'targets-v1'
TRAIN_SHA = '15506bc4c490cf63a61556f314cdcd727c01134b94ecb38b02f8f0077c6a2f25'
RAW = 'independent_raw_recalculation'
REF = 'semantic_source_binding_plus_TRAIN_reference'
REF_SHA = '0b5fe9d13edf5fae306bda9cafaf699c06b639846c8e1d9e41c39a86d1160b3d'


def require(value, message):
    if not value:
        raise ValueError(message)


def sha(path):
    require(path.is_file() and not path.is_symlink(), 'regular evidence file')
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(value).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def ids(value, vocab):
    require(type(value) is list and value and all(type(x) is int and 0 <= x < vocab for x in value), 'typed vocabulary IDs')
    return value


def main():
    spans_path = ROOT/'research/goal096/runs/clean-dev-raw-teacher-recovery/json_spans.py'
    require(sha(spans_path) == '2ec42dea7b4486c4cb341d39da2291f046d776aec811387a01b53ca0ccdefa05', 'span parser pin')
    spans = types.ModuleType('audit_spans')
    exec(compile(spans_path.read_bytes(), str(spans_path), 'exec'), spans.__dict__)
    require(sha(DATA/'train.jsonl') == TRAIN_SHA, 'actual exported train SHA')
    prep, expected = read(GATES/'PREPARATION.json'), read(GATES/'EXPECTED.json')
    manifest, registry, descriptors = read(DATA/'manifest.json'), read(GATES/'REGISTRY.json'), read(GATES/'SAMPLES.json')
    require(all(sha(ROOT/path) == pin for path, pin in prep['input_pins'].items()), 'all322 original inputs rehashed')
    require(all(sha(GATES/name) == pin for name, pin in prep['files'].items()), 'all prepared gate/proof bytes')
    require(all(sha(DATA/name) == pin for name, pin in manifest['files'].items()), 'actual dataset member hashes')
    require(set(p.name for p in DATA.iterdir()) == {'train.jsonl', 'quarantine.json', 'manifest.json'}, 'exact3 output files')
    require(manifest['identity'] == registry['identity'] and all(expected[k] == v for k, v in registry['identity'].items()), 'full pinned runtime/model identity')
    require(sha(GATES/'REGISTRY.json') == expected['registry_sha256'] == manifest['registry_sha256'], 'registry external identity')
    cohort_path, eligibility_path = ROOT/prep['cohort_path'], ROOT/prep['eligibility_path']
    require(sha(cohort_path) == expected['cohort_sha256'] == manifest['cohort_sha256'], 'cohort pin')
    require(sha(eligibility_path) == expected['eligibility_sha256'] == manifest['eligibility_sha256'], 'eligibility pin')
    cohort = read(cohort_path)['selected_rows']; cases = {r['id']: r for r in cohort}
    eligibility = {r['id']: r for r in read(eligibility_path)['rows']}
    rows = [json.loads(line) for line in (DATA/'train.jsonl').read_text().splitlines()]
    quarantine = read(DATA/'quarantine.json')
    require(len(cases) == 128 and len(rows) == 25 and len(quarantine) == 103, 'fixed128 denominator')
    accepted_ids = {r['teacher_id'] for r in rows}; quarantined_ids = {r['id'] for r in quarantine}
    require(len(accepted_ids) == 25 and len(quarantined_ids) == 103 and not accepted_ids & quarantined_ids
            and accepted_ids | quarantined_ids == set(cases), 'unique disjoint complete IDs')
    require(accepted_ids == set(descriptors) == {k for k, v in registry['entries'].items() if v['decision'] == 'certified'}, 'only approved registry cases exported')
    require([r['teacher_id'] for r in rows] == [r['id'] for r in cohort if r['id'] in accepted_ids], 'fixed cohort row order')
    vocab = expected['vocab_size']; stats = []; token_hist = Counter(); tier_counts = Counter(); businesses = Counter(); tags = Counter(); measures = Counter(); compositions = Counter()
    acquisitions = set(); file_pins = {}; special = Counter(); historical = []
    for row in rows:
        qid = row['teacher_id']; case, clean, entry = cases[qid], eligibility[qid], registry['entries'][qid]
        require(row['split'] == case['fold'] == clean['fold'] == 'train' and row['business_id'] == case['business_id'] == clean['business_id'], 'same eligible TRAIN business')
        require(clean['training_allowed'] is True and clean['protected_ID'] is False and clean['protected_context_copy'] is False, 'explicit clean eligibility')
        require(all(clean[k] == case[k] == entry[k] == row['provenance'][k] for k in ('question_sha256', 'context_sha256')), 'full question/context equality')
        desc = descriptors[qid]; artifact = {}
        for name, path in desc['artifacts'].items():
            path = ROOT/path; pin = sha(path)
            require(pin == entry[name+'_sha256'] == row['provenance'][name+'_sha256'], 'original artifact '+name)
            file_pins[str(path.relative_to(ROOT))] = pin; artifact[name] = path.read_text()
        cert_path = GATES/'proofs'/(entry['certificate_sha256']+'.json')
        proof_path = GATES/'proofs'/(entry['source_proof_sha256']+'.json')
        require(sha(cert_path) == entry['certificate_sha256'] == row['provenance']['certificate_sha256'], 'provider certificate bytes')
        require(sha(proof_path) == entry['source_proof_sha256'] == row['provenance']['source_proof_sha256'], 'semantic proof bytes')
        cert = read(cert_path)
        require(cert['case'] == qid and cert['business'] == case['business_id'] and cert['frozen_question_identity_sha256'] == case['question_sha256'], 'certificate selected question')
        require(entry['full_scope_reviewed'] is True and cert['reasoning_review']['contradictory_or_unsupported_intermediate_claims_found'] == [], 'approved complete thought')
        require(entry['certifier_sha256'] == row['provenance']['certifier_sha256'], 'provider source fingerprint')
        original = artifact['original_request']; pre = artifact['premeasure_response']
        sdk, wire, record = artifact['sdk_response'], artifact['wire_response'], artifact['sample_record']
        P = ids(spans.value(pre, 'tokens'), vocab)
        sdkP = spans.value(sdk, 'prompt_token_ids'); wireP = spans.value(wire, 'prompt_token_ids')
        require(P == sdkP == wireP and spans.value(pre, 'count') == len(P), 'entire premeasured P identity')
        sdk_choices, wire_choices = list(spans.elements(spans.select(sdk, 'choices'))), list(spans.elements(spans.select(wire, 'choices')))
        require(len(sdk_choices) == len(wire_choices) == 1, 'one actual completion')
        T = ids(spans.value(sdk_choices[0], 'token_ids'), vocab)
        require(T == spans.value(wire_choices[0], 'token_ids'), 'entire original T identity')
        require(spans.value(sdk_choices[0], 'finish_reason') == spans.value(wire_choices[0], 'finish_reason') == 'stop'
                and type(spans.value(sdk_choices[0], 'stop_reason')) is int and spans.value(sdk_choices[0], 'stop_reason') == spans.value(wire_choices[0], 'stop_reason') == 106,
                'complete original finish metadata')
        require(T[-1] == 106 and T.count(106) == 1, 'single original terminal106')
        budget, seed = spans.value(original, 'max_tokens'), spans.value(original, 'seed')
        require(type(budget) is int and len(T) <= budget and len(P)+budget <= spans.value(pre, 'max_model_len'), 'served original completion/context budget')
        require(seed == zlib.crc32(f'{qid}|0'.encode()), 'original fixed sample0 seed')
        require(spans.value(original, 'model') == spans.value(sdk, 'model') == spans.value(wire, 'model') == expected['model_alias'], 'model alias')
        message = spans.select(sdk_choices[0], 'message'); wire_message = spans.select(wire_choices[0], 'message')
        content, reasoning = spans.value(message, 'content'), spans.value(message, 'reasoning') or spans.value(message, 'reasoning_content') or ''
        require(content == spans.value(wire_message, 'content') and reasoning == (spans.value(wire_message, 'reasoning') or spans.value(wire_message, 'reasoning_content') or ''), 'raw SDK text parity')
        require(digest(content.encode()) == cert['model_content_sha256'] and digest(reasoning.encode()) == cert['model_reasoning_sha256'], 'approved exact generated text hashes')
        plans = spans.value(record, 'plans')
        require(plans == [desc['plan']] and digest(canonical(desc['plan'])) == cert['model_plan_sha256'], 'approved exact plan binding')
        require(spans.value(record, 'status') == 'answered' and spans.value(record, 'errors') == [] and spans.value(record, 'scope_findings') == []
                and spans.value(record, 'token_accounting_complete') is True, 'complete supported initial record')
        findings = spans.select(record, 'intent_findings')
        require(findings is not None and not any(spans.value(f, 'state') == 'contradiction' for f in spans.elements(findings)), 'no recorded intent contradiction')
        attempts = list(spans.elements(spans.select(record, 'attempts')))
        require(len(attempts) == 1 and spans.value(attempts[0], 'mode') == 'initial'
                and spans.value(attempts[0], 'attempt_index') == spans.value(attempts[0], 'sample_index') == spans.value(record, 'i') == 0,
                'one initial sample only')
        require(spans.value(record, 'seed') == spans.value(attempts[0], 'seed') == seed, 'record attempt seed')
        require(spans.value(record, 'completion_tokens') == spans.value(attempts[0], 'completion_tokens') == len(T)
                and spans.value(attempts[0], 'prompt_tokens') == len(P), 'record complete raw usage')
        for response in (sdk, wire):
            usage = spans.value(response, 'usage')
            require(type(usage['prompt_tokens']) is type(usage['completion_tokens']) is int
                    and usage['prompt_tokens'] == len(P) and usage['completion_tokens'] == len(T), 'SDK/wire usage counts')
        require(row['input_ids'] == P+T and row['labels'] == [-100]*len(P)+T, 'exact P+T and full-P-only mask')
        require(all(type(value) is int for field in ('labels', 'attention_mask', 'loss_positions') for value in row[field]), 'integer labels/masks/positions')
        require(row['attention_mask'] == [1]*(len(P)+len(T)) and row['loss_positions'] == list(range(len(P), len(P)+len(T))), 'full-T contiguous supervision')
        require(row['prompt_tokens'] == len(P) and row['target_tokens'] == len(T) and len(row['input_ids']) <= 16384, 'actual lengths no truncation')
        require(ids(row['input_ids'], vocab) == P+T, 'entire exported ID type/range')
        provenance = row['provenance']['acquisition']
        require(provenance == entry['provenance'] == desc['provenance'], 'unchanged acquisition provenance')
        acquisition = provenance['original_acquisition_receipt_sha256']
        require(acquisition not in acquisitions, 'one original acquisition cannot count twice'); acquisitions.add(acquisition)
        require(provenance['usage_origin'] == 'original_live_response', 'actual usage provenance')
        if case['already_run_historical_context']:
            require(provenance['record_representation'] == 'cached_response_replay' and provenance['original_acquisition_returncode'] == 1
                    and provenance['new_generation_calls'] == provenance['quorum_contribution'] == 0 and provenance['replay_returncode'] == 0
                    and provenance['original_python_SDK_instance_restored'] is False and provenance['timing_origin'] == 'fresh_offline_replay', 'cached history is not new acquisition')
            require(entry['certificate_sha256'] == 'c1fb3387e1254eefa108d982ab387b6fb727c941fe554ccb015335cd231c1c3d', 'original historical certificate preserved exactly')
            historical.append(qid)
        else:
            require(provenance['record_representation'] == 'original_live' and provenance['original_acquisition_returncode'] == 0
                    and provenance['new_generation_calls'] == 1 and provenance['timing_origin'] == 'original_live', 'complete original acquisition')
        tier = row['provenance']['evidence_tier']
        if tier == REF:
            require(cert['evidence_tier'] == tier and cert['labels_used'] is True and cert['independent_raw_recalculation'] is False
                    and cert['full_scope_reviewed'] is cert['full_thought_supported'] is cert['source_pins_unchanged'] is True
                    and cert['comparison_after_all_acquisition_terminal'] is cert['typed_reference_match'] is True
                    and cert['reference_scope'] == 'selected_TRAIN_cohort_only' and cert['reference_sha256'] == expected['training_reference_sha256'] == REF_SHA
                    and cert['context_sha256'] == case['context_sha256'] and row['provenance']['labels_used'] is True, 'honest TRAIN-reference evidence tier')
        else:
            require(tier == RAW and row['provenance']['labels_used'] is False and cert['protected_inputs_unchanged'] is True
                    and cert['labels_references_other_QA_or_scoring_used'] is False and cert['replay_matches_independent_result'] is True, 'independent source evidence tier retained')
        tier_counts[tier] += 1; businesses[case['business_id']] += 1; tags.update(case['tags'])
        plan = desc['plan']; measures[plan['measure']] += 1
        compositions[(plan['measure'], (plan.get('period') or {}).get('kind', 'event_args'), (plan.get('compare') or {}).get('kind', 'none'), plan.get('by', 'scalar'))] += 1
        token_hist.update(T); special.update({str(token): T.count(token) for token in (1, 100, 101, 106)})
        stats.append({'id': qid, 'P': len(P), 'T': len(T), 'total': len(P)+len(T), 'first_T_ID': T[0],
                      'T_has_single_close101': T.count(101) == 1, 'T_close101_position': T.index(101) if 101 in T else None,
                      'T_token_histogram': dict(sorted(Counter(T).items()))})
    business_counts = {b: businesses[b] for b in sorted({r['business_id'] for r in cohort})}
    require(business_counts == manifest['accepted_per_business'] and dict(tier_counts) == manifest['accepted_by_evidence_tier'] == {RAW: 5, REF: 20}, 'actual tier/business totals including zeros')
    require(manifest['max_length'] == 16384 and manifest['training_steps'] == 0 and manifest['truncation'] is manifest['retokenization'] is False
            and manifest['full_prompt_masked'] is True and manifest['appended_terminal_tokens'] == 0, 'actual export policy')
    require(registry['selection_labels_used'] is True and registry['selection_reference_sha256'] == REF_SHA and len(historical) == 1, 'overall supervised selection and historical once')
    lengths = lambda key: {'min': min(r[key] for r in stats), 'max': max(r[key] for r in stats), 'median': statistics.median(r[key] for r in stats), 'sum': sum(r[key] for r in stats)}
    shortest = min(stats, key=lambda r: (r['T'], r['id'])); longestT = max(stats, key=lambda r: r['T']); longestTotal = max(stats, key=lambda r: r['total'])
    public_stats = lambda r: {k: v for k, v in r.items() if k != 'T_token_histogram'}
    report = {'status': 'PASS_INDEPENDENT_ACTUAL25_EXPORTED_TOKEN_MASK_CONTEXT_PROVENANCE_CLOSURE',
        'train_sha256': TRAIN_SHA, 'manifest_sha256': sha(DATA/'manifest.json'), 'preparation_sha256': sha(GATES/'PREPARATION.json'),
        'expected_sha256': sha(GATES/'EXPECTED.json'), 'all_original_input_pins_rehashed': len(prep['input_pins']),
        'exported': 25, 'quarantined': 103, 'fixed_cohort': 128, 'exact_P_plus_T_full_P_mask_full_T_supervised': 25,
        'single_original_terminal106_no_append': 25, 'no_truncation_or_retokenization': 25, 'complete_initial_usage_seed_plan_content_proofs': 25,
        'eligible_context_and_original_artifact_bindings': 25, 'distinct_original_acquisitions': len(acquisitions), 'historical_cached_once': historical,
        'by_evidence_tier': dict(tier_counts), 'overall_selection_used_TRAIN_reference': True,
        'by_business_including_zeros': business_counts, 'nonzero_businesses': sum(n > 0 for n in business_counts.values()),
        'by_overlapping_family_tag': dict(sorted(tags.items())), 'by_measure': dict(measures),
        'by_measure_period_comparison_grouping': [{'measure': k[0], 'period': k[1], 'comparison': k[2], 'grouping': k[3], 'n': v} for k, v in sorted(compositions.items())],
        'sequence_stats': {'P': lengths('P'), 'T': lengths('T'), 'total': lengths('total'),
            'longest_total': public_stats(longestTotal), 'longest_T': public_stats(longestT), 'shortest_T': public_stats(shortest),
            'T_length_bins': {label: sum(lo <= r['T'] <= hi for r in stats) for label, lo, hi in [('1..128', 1, 128), ('129..256', 129, 256), ('257..512', 257, 512), ('513..1024', 513, 1024), ('1025..2048', 1025, 2048), ('2049..4096', 2049, 4096)]},
            'whole_T_special_ID_counts': dict(special), 'all_T_begin100': all(r['first_T_ID'] == 100 for r in stats),
            'all_T_single_close101': all(r['T_has_single_close101'] for r in stats),
            'T_all_token_count': sum(token_hist.values()), 'T_distinct_IDs': len(token_hist),
            'shortest_T_ID_histogram': shortest['T_token_histogram']},
        'no_new_grading_or_semantic_judgment': True, 'record_answer_values_or_reference_bodies_decoded': 0,
        'SDK_prompt_text_or_other_QA_fields_decoded': 0, 'model_native_network_or_training_calls': 0,
        'audit_script_sha256': sha(Path(__file__)), 'limits': ['Mechanical export/proof closure, not a new semantic certification or quality estimate.', 'Twenty cases use reviewed TRAIN-reference supervision; five retain independent source-semantic evidence. Overall selection also uses TRAIN grades.']}
    require(all(sha(ROOT/path) == pin for path, pin in prep['input_pins'].items()), 'all original inputs still unchanged')
    require(sha(DATA/'train.jsonl') == TRAIN_SHA and all(sha(ROOT/path) == pin for path, pin in file_pins.items()), 'dataset and selected originals unchanged')
    (HERE/'ACTUAL_EXPORT_AUDIT_A.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps({'status': report['status'], 'report_sha256': sha(HERE/'ACTUAL_EXPORT_AUDIT_A.json'),
                      'P': lengths('P'), 'T': lengths('T'), 'total': lengths('total'),
                      'longest_total': public_stats(longestTotal), 'longest_T': public_stats(longestT), 'shortest_T': public_stats(shortest)}, indent=2))


if __name__ == '__main__':
    main()
