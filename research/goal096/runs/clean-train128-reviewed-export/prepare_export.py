"""Pinned reviewed TRAIN registry; prepare writes gates only, export is a separate action."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import types

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
GATES = HERE/'gates-v1'
TARGETS = HERE/'targets-v1'
REFERENCE = '0b5fe9d13edf5fae306bda9cafaf699c06b639846c8e1d9e41c39a86d1160b3d'
ADAPTER = '6c532e3a9c122efc8554ddae04d6ab2e6487bda37ef51c0bc8ce1aa157ba1c5f'
RAW_TIER = 'independent_raw_recalculation'
REF_TIER = 'semantic_source_binding_plus_TRAIN_reference'


def require(value, message):
    if not value:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(value).hexdigest()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def choose(rows, eligibility, scope, priority, historical_id, grades):
    selected, quarantine = {}, {}
    for row in rows:
        identity = row['id']
        meta, grade = eligibility[identity], grades[identity]
        reason = None
        if (row['fold'] != 'train' or meta.get('fold') != 'train' or meta.get('training_allowed') is not True
                or meta.get('protected_ID') is not False or meta.get('protected_context_copy') is not False):
            reason = 'ineligible_or_unknown_TRAIN_context'
        elif any(meta.get(k) != row[k] for k in ('business_id', 'question_sha256', 'context_sha256')):
            reason = 'eligibility_context_mismatch'
        elif grade['business_id'] != row['business_id']:
            raise ValueError('diagnostic business mismatch')
        elif grade['sample_status'] != 'answered' or type(grade['initial_sample_score']) is not int or grade['initial_sample_score'] != 1:
            reason = 'not_postterminal_grade1_answered'
        elif identity in scope and scope[identity]['decision'] != 'SCOPE_AND_THOUGHT_SUPPORTED':
            reason = 'sealed_scope_quarantine'
        elif identity in priority and not (priority[identity]['source_answer_alignment'] == 'matches'
                and priority[identity]['reasoning_semantics'] == 'supported_no_contradiction_found'
                and priority[identity]['source_quarantine_preserved'] is False):
            reason = 'sealed_priority_source_or_thought_quarantine'
        elif identity == historical_id:
            require(scope.get(identity, {}).get('decision') == 'SCOPE_AND_THOUGHT_SUPPORTED', 'historical full-scope approval')
            selected[identity] = 'historical_raw'
        elif identity in priority:
            selected[identity] = 'priority_raw'
        elif scope.get(identity, {}).get('decision') == 'SCOPE_AND_THOUGHT_SUPPORTED':
            selected[identity] = 'TRAIN_reference'
        else:
            reason = 'no_full_source_and_thought_review'
        if reason:
            quarantine[identity] = reason
    return {'selected': selected, 'quarantine': quarantine}


class Inputs:
    def __init__(self, expected_pin):
        path = HERE/'INPUTS.json'
        require(sha(path) == expected_pin, 'externally approved INPUTS.json pin')
        self.config = json.loads(path.read_bytes())
        self.pins = {str(path.relative_to(ROOT)): expected_pin}
        for item in self.config['files'].values():
            self.track(ROOT/item['path'], item['sha256'])

    def track(self, path, pin=None):
        require(not path.is_symlink(), 'no input symlink')
        path = path.resolve()
        require(path.is_relative_to(ROOT) and path.is_file() and not path.is_symlink(), 'regular local approved input')
        require(path.name not in {'answers.jsonl', 'reference.json', 'reference.jsonl', 'gold.jsonl'}, 'no reference-body input')
        actual = sha(path)
        require(pin is None or actual == pin, 'input hash: '+str(path))
        self.pins[str(path.relative_to(ROOT))] = actual
        return path

    def path(self, name):
        return ROOT/self.config['files'][name]['path']

    def read(self, name):
        return json.loads(self.path(name).read_bytes())

    def verify(self):
        require(all(sha(ROOT/path) == pin for path, pin in self.pins.items()), 'all prepared inputs unchanged')


def load_module(path, pin, name):
    require(sha(path) == pin, 'held module bytes')
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(path.read_bytes(), str(path), 'exec'), module.__dict__)
    return module


def prepare(inputs_pin):
    require(not GATES.exists() and not TARGETS.exists(), 'fresh gates; no targets or resume')
    inp = Inputs(inputs_pin)
    spans = load_module(inp.path('spans'), inp.config['files']['spans']['sha256'], 'export_spans')
    cohort, eligibility = inp.read('cohort'), inp.read('eligibility')
    binding, diagnostic, batch = inp.read('binding'), inp.read('diagnostic'), inp.read('batch')
    rows = cohort['selected_rows']; meta = {r['id']: r for r in rows}
    require(len(rows) == len(meta) == 128 and len({r['business_id'] for r in rows}) == 16, 'fixed128 cohort')
    require(batch['status'] == 'TERMINAL_TRAIN128_RAW_RESEARCH_NOT_TEACHERS' and batch['selected'] == 128
            and batch['historical_skipped'] == 1 and batch['known_new_forwards'] == 127
            and batch['unknown_forward_receipts'] == 0 and batch['unchanged'] is True, 'all acquisitions terminal first')
    require(diagnostic['selected'] == diagnostic['label_bodies_decoded'] == 128 and diagnostic['label_bodies_outside_selected_decoded'] == 0
            and diagnostic['input_pins']['data/train/answers.jsonl'] == REFERENCE, 'selected postterminal TRAIN diagnostic')
    require(diagnostic['input_pins'][inp.config['files']['binding']['path']] == sha(inp.path('binding'))
            and batch['binding_sha256'] == sha(inp.path('binding')), 'diagnostic/terminal same binding')
    grades = {r['id']: r for r in diagnostic['details']}
    require(set(grades) == set(meta), 'all128 grade denominator')
    scope, scope_paths = {}, {}
    for name in ('scope_root', 'scope_a'):
        seal = inp.read(name)
        for item in seal['cases']:
            require(item['id'] not in scope, 'duplicate semantic review')
            path = inp.track(inp.path(name).parent/(item['id']+'.json'), item['sha256'])
            review = json.loads(path.read_bytes())
            require(review['decision'] == item['decision'], 'sealed semantic decision')
            scope[item['id']] = review; scope_paths[item['id']] = path
    priority = {r['case']: r for r in inp.read('priority')['cases']}
    chosen = choose(rows, {r['id']: r for r in eligibility['rows']}, scope, priority, cohort['historical_context_id'], grades)
    # Check source pins carried by sealed reviews, without interpreting or recomputing their values.
    for path, pin in inp.read('root_source_pins').items():
        inp.track(ROOT/path, pin)
    for review in scope.values():
        for path, pin in review.get('source_binding_authority', {}).get('raw_receipt_matched_file_pins', {}).items():
            inp.track(ROOT/path, pin)
    historical_pins = inp.read('historical_source_pins')['inputs_before_and_after']
    for path, pin in historical_pins.items():
        inp.track(ROOT/path, pin)
    identity_proof = inp.read('model_identity')
    identity = {key: identity_proof[key] for key in ('pipeline_source_sha256', 'source_preparation_sha256',
        'collection_config_sha256', 'retrieval_view_sha256', 'model_alias', 'model_revision', 'vocab_size')}
    identity['model_identity_receipt_sha256'] = sha(inp.path('model_identity'))
    require(identity['model_alias'] == binding['model'] and identity['model_revision'] == '43c9d014b231474fa7212dbb48a762566c2b255d'
            and identity['vocab_size'] == 262144 and identity_proof['service_identity_receipt_sha256'] == '2833b7b5b07defbe0600d5f911eab7178264249ec01d20cfe613f511a4afdbd0', 'root-attested model/service identity')
    require(identity['pipeline_source_sha256'] == binding['source_freeze_sha256']
            and identity['collection_config_sha256'] == binding['config_sha256'] and identity['retrieval_view_sha256'] == binding['view_sha256'], 'same source/config/view')
    require(identity['source_preparation_sha256'] == sha(inp.path('source_preparation'))
            and inp.read('source_preparation')['source_freeze_sha256'] == identity['pipeline_source_sha256'], 'actual cold preparation identity')
    require(batch['service_before'] == batch['service_after'] == identity_proof['service'], 'same attested original service throughout acquisition')
    full_inputs = inp.read('lengths')
    lengths = {r['id']: r for r in full_inputs['measured']}
    bound = {r['id']: r for r in binding['cases']}
    require(set(bound) == set(meta), 'same acquisition cohort')
    files, proof_blobs, sample_paths, entries = {}, {}, {}, {}
    def proof(value):
        blob = canonical(value); pin = digest(blob)
        proof_blobs[pin] = blob
        return pin
    private_plans = {}
    for raw in spans.elements(inp.path('scope_inputs').read_text()):
        qid = spans.value(raw, 'id')
        if qid in chosen['selected']:
            private_plans[qid] = spans.value(raw, 'plans')
    source_first = {r['case']: r for r in inp.read('priority_first')['cases']}
    for case in rows:
        qid = case['id']
        if qid not in chosen['selected']:
            entries[qid] = {'decision': 'unresolved', 'reason': chosen['quarantine'][qid]}
            continue
        method = chosen['selected'][qid]; current = bound[qid]
        require(all(current[k] == case[k] for k in ('business_id', 'question_sha256', 'context_sha256')), 'full question/context binding')
        request = inp.track(ROOT/inp.config['capture_root']/current['request_file'], current['request_sha256'])
        token = inp.track(ROOT/inp.config['token_root']/current['token_file'], current['token_file_sha256'])
        require(lengths[qid]['original_request_sha256'] == current['request_sha256'] and lengths[qid]['fold'] == 'train', 'same premeasured TRAIN request')
        historical = method == 'historical_raw'
        directory = ROOT/inp.config['historical_live_root'] if historical else ROOT/inp.config['actual_root']/'out/cases'/f"{current['index']:03d}"
        record = inp.path('historical_replay') if historical else directory/'sample-record.json'
        artifacts = {'original_request': request, 'premeasure_response': token, 'wire_response': directory/'wire-response.json',
                     'sdk_response': directory/'sdk-response.json', 'sample_record': record}
        for path in artifacts.values():
            inp.track(path)
        require(sha(directory/'original-create-kwargs.json') == current['request_sha256'], 'saved original request parity')
        acquisition = inp.path('historical_child') if historical else ROOT/inp.config['actual_root']/'out/control'/f"{current['index']:03d}"/'terminal.json'
        inp.track(acquisition)
        receipt = json.loads(acquisition.read_bytes())
        if historical:
            replay = inp.read('historical_replay_result')
            require(receipt['returncode'] == 1 and receipt['service_before_after_unchanged'] is True
                    and receipt['service'] == identity_proof['service'] and inp.read('historical_replay_child')['returncode'] == 0
                    and replay['new_generation_calls'] == replay['quorum_contribution'] == 0 and replay['sample_status'] == 'answered', 'historical cached replay only')
            provenance = dict(original_acquisition_receipt_sha256=sha(acquisition), record_representation='cached_response_replay',
                original_acquisition_returncode=1, usage_origin='original_live_response', timing_origin='fresh_offline_replay',
                new_generation_calls=0, quorum_contribution=0, original_python_SDK_instance_restored=False, replay_returncode=0)
        else:
            result_path = inp.track(directory/'RESULT.json', receipt['result_sha256'])
            result = json.loads(result_path.read_bytes())
            require(receipt['id'] == qid and receipt['returncode'] == 0 and receipt['physical_forwarded'] == 1
                    and result['unchanged'] is True and result['sample_record_sha256'] == sha(record)
                    and result['protected_before_sha256'] == result['protected_after_sha256'], 'complete immutable original acquisition')
            provenance = dict(original_acquisition_receipt_sha256=sha(acquisition), record_representation='original_live',
                original_acquisition_returncode=0, usage_origin='original_live_response', timing_origin='original_live', new_generation_calls=1)
        sdk_raw = artifacts['sdk_response'].read_text()
        choice = next(spans.elements(spans.select(sdk_raw, 'choices')))
        message = spans.select(choice, 'message')
        content = spans.value(message, 'content'); reasoning = spans.value(message, 'reasoning') or spans.value(message, 'reasoning_content') or ''
        plans = spans.value(record.read_text(), 'plans'); require(len(plans) == 1, 'one initial plan')
        plan = plans[0]
        common = dict(case=qid, business=case['business_id'], frozen_question_identity_sha256=case['question_sha256'],
            context_sha256=case['context_sha256'], reasoning_review={'contradictory_or_unsupported_intermediate_claims_found': []},
            model_content_sha256=digest(content.encode()), model_reasoning_sha256=digest(reasoning.encode()), model_plan_sha256=digest(canonical(plan)))
        if method == 'TRAIN_reference':
            review = scope[qid]
            require(private_plans[qid] == plans and sha(artifacts['sdk_response']) == review.get('SDK_sha256', review.get('input_pins', {}).get('SDK_sha256')), 'reviewed exact plan/whole thought')
            cert = common | dict(evidence_tier=REF_TIER, labels_used=True, independent_raw_recalculation=False,
                full_scope_reviewed=True, full_thought_supported=True, source_pins_unchanged=True,
                reference_scope='selected_TRAIN_cohort_only', reference_sha256=REFERENCE,
                comparison_after_all_acquisition_terminal=True, typed_reference_match=True)
            source_proof = {'sealed_review_path': str(scope_paths[qid].relative_to(ROOT)), 'sealed_review_sha256': sha(scope_paths[qid]),
                'postterminal_diagnostic_sha256': sha(inp.path('diagnostic')), 'selected_TRAIN_reference_sha256': REFERENCE,
                'selected_case_grade': 1, 'all_acquisition_terminal_sha256': sha(inp.path('batch'))}
        elif historical:
            cert = inp.read('historical_certificate')
            require(all(cert[k] == common[k] for k in ('case', 'business', 'frozen_question_identity_sha256', 'model_content_sha256', 'model_reasoning_sha256', 'model_plan_sha256')), 'exact original historical raw certificate')
            source_proof = {'original_source_pins_sha256': sha(inp.path('historical_source_pins')), 'source_certificate_sha256': sha(inp.path('historical_certificate'))}
        else:
            prior = priority[qid]
            source_path = inp.track(inp.path('priority_first').parent/(qid+'.CERTIFICATE.json'), source_first[qid]['certificate_sha256'])
            source_cert = json.loads(source_path.read_bytes())
            for path, pin in source_cert['source_inputs_sha256'].items():
                inp.track(ROOT/path, pin)
            require(prior['final_plan_sha256'] == common['model_plan_sha256'] and prior['reasoning_sha256'] == common['model_reasoning_sha256']
                    and prior['content_sha256'] == common['model_content_sha256'], 'independent priority exact model binding')
            cert = common | dict(protected_inputs_unchanged=True, labels_references_other_QA_or_scoring_used=False,
                replay_matches_independent_result=True, correct_source_typed_result_sha256=prior['correct_source_typed_result_sha256'])
            source_proof = {'pre_reply_source_certificate_sha256': sha(source_path), 'first_seal_sha256': sha(inp.path('priority_first')),
                'postseal_source_model_comparison_sha256': sha(inp.path('priority')), 'transparent_type_correction_sha256': sha(inp.path('priority_type')),
                'placement_clock_addendum_sha256': sha(inp.path('priority_clock'))}
        if historical:
            cert_pin = sha(inp.path('historical_certificate'))
            proof_blobs[cert_pin] = inp.path('historical_certificate').read_bytes()
        else:
            cert_pin = proof(cert)
        proof_pin = proof(source_proof)
        entries[qid] = dict(decision='certified', full_scope_reviewed=True, business_id=case['business_id'],
            question_sha256=case['question_sha256'], context_sha256=case['context_sha256'], certificate_sha256=cert_pin,
            source_proof_sha256=proof_pin, certifier_sha256=sha(Path(__file__)), provenance=provenance,
            **{name+'_sha256': sha(path) for name, path in artifacts.items()})
        sample_paths[qid] = {'artifacts': {name: str(path.relative_to(ROOT)) for name, path in artifacts.items()}, 'plan': plan, 'provenance': provenance}
    registry = {'version': 1, 'identity': identity, 'entries': entries, 'selection_labels_used': True,
        'selection_reference_scope': 'selected_TRAIN_cohort_only', 'selection_reference_sha256': REFERENCE,
        'limit': 'Raw-tier semantic proofs remain independently source-derived; the overall selection also passes a postterminal TRAIN grade gate.'}
    expected = identity | dict(cohort_sha256=sha(inp.path('cohort')), eligibility_sha256=sha(inp.path('eligibility')),
        registry_sha256=digest(canonical(registry)), training_reference_sha256=REFERENCE)
    files.update({'REGISTRY.json': canonical(registry), 'EXPECTED.json': canonical(expected), 'SAMPLES.json': canonical(sample_paths)})
    files.update({'proofs/'+pin+'.json': value for pin, value in proof_blobs.items()})
    counts = Counter(meta[qid]['business_id'] for qid in chosen['selected'])
    tiers = Counter(RAW_TIER if method != 'TRAIN_reference' else REF_TIER for method in chosen['selected'].values())
    families = Counter(tag for qid in chosen['selected'] for tag in meta[qid]['tags'])
    inp.verify()
    receipt = {'status': 'GATES_ONLY_PENDING_ROOT_REVIEW_NO_TARGETS', 'input_pins': inp.pins,
        'input_manifest_sha256': inputs_pin, 'files': {name: digest(value) for name, value in files.items()},
        'pre_format_upperbound': len(chosen['selected']), 'unresolved_before_format': len(chosen['quarantine']),
        'by_business': {business: counts[business] for business in sorted({r['business_id'] for r in rows})},
        'by_evidence_tier': dict(tiers), 'by_overlapping_family_tag': dict(families), 'quarantine_reasons': dict(Counter(chosen['quarantine'].values())),
        'cohort_path': str(inp.path('cohort').relative_to(ROOT)), 'eligibility_path': str(inp.path('eligibility').relative_to(ROOT)),
        'exporter_path': str(inp.path('exporter').relative_to(ROOT)), 'actual_targets': 0, 'reference_body_reads': 0,
        'limit': 'No token-sequence assembly or format validation has run. Actual accepted N may be smaller; --export requires separately pinned root-reviewed gates.'}
    require(not any(parent.is_symlink() for parent in [GATES, *GATES.parents]), 'no output symlink')
    GATES.mkdir()
    for name, value in files.items():
        path = GATES/name; path.parent.mkdir(exist_ok=True)
        with path.open('xb') as stream:
            stream.write(value)
    (GATES/'PREPARATION.json').write_bytes(canonical(receipt))
    print(json.dumps({'status': receipt['status'], 'upperbound': receipt['pre_format_upperbound'], 'preparation_sha256': sha(GATES/'PREPARATION.json')}))


def export(preparation_pin, expected_pin):
    require(sha(GATES/'PREPARATION.json') == preparation_pin and sha(GATES/'EXPECTED.json') == expected_pin, 'separately approved prepared gates')
    prep = json.loads((GATES/'PREPARATION.json').read_bytes())
    for path, pin in prep['input_pins'].items():
        require(sha(ROOT/path) == pin, 'prepared original input unchanged')
    require(all(sha(GATES/name) == pin for name, pin in prep['files'].items()), 'prepared gate/proof bytes unchanged')
    module = load_module(ROOT/prep['exporter_path'], ADAPTER, 'reviewed_reference_adapter')
    descriptors = json.loads((GATES/'SAMPLES.json').read_bytes())
    samples = {qid: {name: (ROOT/path).read_bytes() for name, path in value['artifacts'].items()} | {'plan': value['plan'], 'provenance': value['provenance']}
               for qid, value in descriptors.items()}
    proofs = {path.stem: path.read_bytes() for path in (GATES/'proofs').iterdir()}
    protected = [GATES, *(ROOT/path for path in prep['input_pins'])]
    result = module.export_dataset(TARGETS, (ROOT/prep['cohort_path']).read_bytes(), (ROOT/prep['eligibility_path']).read_bytes(),
        (GATES/'REGISTRY.json').read_bytes(), samples, proofs, json.loads((GATES/'EXPECTED.json').read_bytes()), protected_paths=protected)
    print(json.dumps({'actual_export_manifest': result, 'overall_selection_used_TRAIN_reference': True}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--prepare', action='store_true'); action.add_argument('--export', action='store_true')
    parser.add_argument('--inputs-sha256'); parser.add_argument('--preparation-sha256'); parser.add_argument('--expected-sha256')
    args = parser.parse_args()
    if args.prepare:
        prepare(args.inputs_sha256)
    else:
        export(args.preparation_sha256, args.expected_sha256)
