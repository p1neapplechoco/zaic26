"""Public adapter evaluation boundaries; all import-time work is CPU and offline."""
import hashlib
import importlib.util
import json
from pathlib import Path

FREEZE = '5f18c66a37389e85495748a8e4248b517cdb638dc962b5c2008e6ede2a0eaa5a'
CONFIG = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
POOL = 'cc4e271727e78cfb529a7e13a6914aaf5f1cbf15804923d78bdbcdbb3a988a7a'
REVISION = '43c9d014b231474fa7212dbb48a762566c2b255d'
NATIVE_DATASET = '4801dd9eda4bfdf3744eaa2dfd83f199a897b49280296f9a22ffbba66268af32'
NATIVE_RECEIPT = 'a883795aa3d6c7ab65d16c836e0c84f99c69c16644c357c85fdf9f9ca371677d'
COMPLETE = '1ad5f0c3df05b4017aa3662d750018115a276a240ff3a2d769c13dc039972361'
ADAPTER_WEIGHTS = 'eb671529eb4a98167b5e2ccd6522fd86dc1cad53643c0be7a4a18e5917916146'
REFERENCE = '39928db3bf8961406e01b7cd24f6ffccad582bcf8a4376ebf2366ce86ce5a1c3'
QUESTIONS = 'b33ae585ed5d4acdacbd6a2873d442e3a5673a8238b6e932827f40c48c158832'
PUBLIC_CONTEXT = 'aa10649b6af43c0c442c86595e71b9f7fe8a6fbe6098df16707f0f7ba6bcadcc'
BASE = 'gemma-43c9d014b231-43c9d014b231'
BASE_ROOT = 'google/gemma-4-12B-it'
ADAPTER = 'goal096-v48-sft20'
HELPERS = {
    'full_public.py': '4ff1054c29a2b04f0c7d61d3b0359f3859348fa6f64b800ac92c1cd80907aa52',
    'runner_readiness.py': '85f48a0770d41ee6e049fe6f555ad8a957dc4e63e3799946e7c1397f2c3ed172',
    'evaluate.py': '5a262d74f72d09ff06a4d857da956722b12d42238f7b9b316bc1596d0f56bafb',
    'score_public.py': 'dd1baae6dc1bb9d49bb48fc4507c12185bcb8886cb61254a517285a7e68674d3',
}
FORBIDDEN = {'gold', 'correct', 'score', 'reference', 'expected_answer'}


def require(value, reason):
    if not value:
        raise ValueError(reason)


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                   separators=(',', ':'), default=str).encode()).hexdigest()


def question_digest(q):
    return digest({k: q.get(k) for k in ('id', 'business_id', 'question', 'as_of_date')})


def read(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def pinned(path, expected):
    require(sha(path) == expected, 'artifact_pin:' + str(path))
    return json.loads(Path(path).read_text())


def load_helper(path, expected, name):
    require(sha(path) == expected, 'helper_pin:' + str(path))
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_package(directory, expected):
    package = pinned(directory / 'PACKAGE_MANIFEST.json', expected)
    for name, checksum in package['files'].items():
        require(Path(name).name == name and not (directory/name).is_symlink()
                and sha(directory/name) == checksum, 'controller_package_pin')
    return package


def blind_questions(rows):
    questions = [{k: q[k] for k in ('id', 'business_id', 'question', 'as_of_date')} for q in rows]
    require(len(questions) == len({q['id'] for q in questions}) == 1000
            and len({q['business_id'] for q in questions}) == 14, 'official1000_questions_14_businesses')
    return questions


def check_pool(path):
    require(sha(path) == POOL, 'pool_pin')
    rows = read(path)
    require(len(rows) == 153, 'exact153_train_only_pool')
    return rows


def check_native(native):
    require(native.get('status') == 'native_context_export_verified'
            and native.get('source_freeze_sha256') == FREEZE
            and native.get('dataset_manifest_sha256') == NATIVE_DATASET
            and native.get('model_revision') == REVISION
            and native.get('retrieval_pool_sha256') == POOL
            and native.get('source_typed_execution_matches') == 247
            and native.get('teacher_loss_counts') == {'train': 153, 'validation': 93}
            and native.get('pipeline_validation_denominator') == 94
            and native.get('quarantine_unchanged') is True
            and native.get('derivation') == 'explicit_native_reexport', 'native_provenance')


def check_cards(base, adapter, control, alias):
    require(base.get('id') == control.get('base_alias') == BASE
            and base.get('root') == control.get('expected_base_root') == BASE_ROOT,
            'exact12B_base_card')
    require(alias == adapter.get('id') == ADAPTER and alias != BASE
            and adapter.get('parent') == BASE
            and Path(adapter.get('root', '')).resolve() == Path(control['adapter']['root']).resolve(),
            'exact_final20_adapter_card')


def check_gain(pair):
    gain = pair.get('signed_points_gain', 0)
    require(pair.get('status') == 'both94_arms_independently_source_scored'
            and pair.get('pipeline_validation_denominator') == 94
            and pair.get('actual_initial_request_controls', {}).get('matched') is True
            and pair.get('base', {}).get('n') == pair.get('adapter', {}).get('n') == 94
            and isinstance(gain, int) and gain > 0
            and abs(pair.get('PA_delta', -1) - gain / 94) < 1e-12
            and pair['adapter']['PA'] > pair['base']['PA'], 'paired94_positive_control')


def check_public_context(current, original):
    require(all(current.get(k) == original[k] for k in
                ('source', 'prepared', 'source_inputs', 'context_fingerprints', 'prepared_root')),
            'original_V48_public_context_changed')


def terminal_records(questions, records, run_id):
    blind_questions(questions)
    require(len(records) == 1000 and len({r.get('id') for r in records}) == 1000,
            'exact1000_terminal_records')
    require([r.get('id') for r in records] == [q['id'] for q in questions], 'canonical_question_order')
    for q, r in zip(questions, records):
        require(r.get('run_id') == run_id and r.get('data_version') == '8:36'
                and r.get('question_hash') == question_digest(q) == question_digest(r), 'foreign_terminal_record')
        require(not FORBIDDEN & r.keys() and not r.get('retryable')
                and r.get('status') not in {'prepare_failed', 'solve_failed', 'llm_error'}
                and all(s.get('status') != 'llm_error' for s in r.get('samples', [])),
                'nonterminal_or_reference_contaminated_record')
        pred = r.get('prediction')
        require(pred is None or isinstance(pred, dict) and 'id' not in pred, 'prediction_overrides_identity')
    return [{'id': r['id'], **(r.get('prediction') or {'type': 'abstain'})} for r in records]


def score_after_terminal(questions, records, run_id, reference_loader, compare):
    predictions = terminal_records(questions, records, run_id)
    return compare(predictions, reference_loader(), questions)


def gate_pair(path, expected, ev, control_sha):
    pair = pinned(path, expected)
    check_gain(pair)
    parent = Path(path).parent
    base, _, _ = ev.verify_terminal(parent / 'base')
    adapter, _, _ = ev.verify_terminal(parent / 'adapter')
    require(base['run_id'] == pair['base_run_id'] and adapter['run_id'] == pair['adapter_run_id']
            and base['common_id'] == adapter['common_id'] == pair['common_id']
            and base['all'] == pair['base'] and adapter['all'] == pair['adapter'], 'paired_terminal_identity')
    for arm in ('base', 'adapter'):
        manifest = json.loads((parent / arm / 'records.run.json').read_text())
        require(manifest['serving_controls_sha256'] == control_sha
                and manifest['common']['retrieval_pool_sha256'] == POOL
                and manifest['common']['dataset_manifest_sha256'] == NATIVE_DATASET
                and manifest['common']['native_receipt_sha256'] == NATIVE_RECEIPT,
                'paired_candidate_identity')
    require(ev.compare_initial_requests(read(parent / 'base/records.jsonl'),
                                       read(parent / 'adapter/records.jsonl'))['matched'], 'paired_actual_requests')
    return {str(p): sha(p) for arm in ('base', 'adapter')
            for p in (parent / arm).iterdir() if p.is_file() and p.suffix in {'.json', '.jsonl'}} | {str(path): expected}
