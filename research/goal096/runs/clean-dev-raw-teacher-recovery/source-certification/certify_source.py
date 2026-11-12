"""One authorized TRAIN source audit; no production engine, labels or API calls."""
from datetime import date, datetime
import hashlib
import importlib.util
import json
from pathlib import Path
import re

from openpyxl import load_workbook

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
RUNS = ROOT / 'research/goal096/runs'
CASE = 'q_001883280e83'
BIZ = 'biz_128'


def digest(value):
    return hashlib.sha256(value).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()


def main():
    spans_path = HERE.parent / 'json_spans.py'
    spec = importlib.util.spec_from_file_location('audit_json_spans', spans_path)
    spans = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(spans)
    question_path = RUNS / 'clean-dev-teacher-recovery/frozen-inputs-v1/questions.jsonl'
    selected = []
    for line in question_path.read_text().splitlines():
        if spans.value(line, 'id') == CASE:
            selected.append({k: spans.value(line, k) for k in ('id', 'business_id', 'question', 'as_of_date')})
    assert len(selected) == 1
    question = selected[0]
    assert question['business_id'] == BIZ
    manifest_path = question_path.with_name('MANIFEST.json')
    metadata = [r for r in json.loads(manifest_path.read_text())['rows'] if r['id'] == CASE]
    identity = digest(json.dumps(question, sort_keys=True, ensure_ascii=False, default=str).encode())
    assert len(metadata) == 1 and identity == metadata[0]['question_sha256']
    assert identity == '2c34ebf9676b84b0bb3cd424b2e84f6a72d264db74d3a80e276abdb04cb46f80'
    asof = date.fromisoformat(question['as_of_date'])
    start = asof.replace(day=1)
    raw = ROOT / 'data/train/data' / BIZ
    receipt = RUNS / 'v56-native-preparation-tools/TRAIN_PREPARATION.json'
    sdk = RUNS / 'clean-dev-raw-pilot-hf/original-live-attempt/out/live-v1/sdk-response.json'
    replay = HERE.parent / 'native-actual/out/replay-v1/replay-record.json'
    source = ROOT / 'research/goal096/candidate-v56-grounding'
    paths = [question_path, manifest_path, raw/'README.md', raw/'DanhSachNhapHang.xlsx', ROOT/'data/train/rulebook.md',
             receipt, sdk, replay, spans_path, source/'research/v56-goal/source-freeze.json',
             *(source/'src/plan'/name for name in ('periods.py', 'compiler.py', 'schema.py', 'tool_contracts.py'))]
    before = {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in paths}
    prep = json.loads(receipt.read_text())['raw_inputs_sha256']
    for p, key in [(raw/'README.md', f'data/{BIZ}/README.md'),
                   (raw/'DanhSachNhapHang.xlsx', f'data/{BIZ}/DanhSachNhapHang.xlsx'),
                   (ROOT/'data/train/rulebook.md', 'rulebook.md')]:
        assert digest(p.read_bytes()) == prep[key]
    assert before[str((source/'research/v56-goal/source-freeze.json').relative_to(ROOT))] == '20d5393ae6f9fc8fa2b61f770abecd043dda36edf44a48e4ebeee2b217f26f8c'
    freeze = json.loads((source/'research/v56-goal/source-freeze.json').read_text())
    for name in ('periods.py', 'compiler.py', 'schema.py', 'tool_contracts.py'):
        assert digest((source/'src/plan'/name).read_bytes()) == freeze['src/plan/'+name]
    # Independent header-only arithmetic is completed before inspecting the model plan.
    book = load_workbook(raw/'DanhSachNhapHang.xlsx', read_only=True, data_only=True)
    assert len(book.worksheets) == 1
    rows = book.worksheets[0].iter_rows(values_only=True)
    assert tuple(next(rows)) == ('Mã nhập hàng', 'Thời gian', 'Mã NCC', 'Cần trả NCC', 'Trạng thái', 'Ghi chú')
    seen, included, total, scanned = set(), 0, 0, 0
    for row in rows:
        if not any(value is not None for value in row):
            continue
        assert len(row) <= 6
        voucher, day, _, amount, status, _ = tuple(row) + (None,) * (6-len(row))
        assert re.fullmatch(r'PN\d+', voucher) and voucher not in seen
        seen.add(voucher)
        assert isinstance(day, str) and re.fullmatch(r'\d{2}/\d{2}/\d{4}', day)
        day = datetime.strptime(day, '%d/%m/%Y').date()
        assert status == 'Đã nhập hàng', 'Unreviewed status: do not guess cancellation semantics'
        assert isinstance(amount, str) and re.fullmatch(r'(?:0|[1-9]\d{0,2}(?:,\d{3})*)', amount)
        scanned += 1
        if start <= day <= asof:
            total += int(amount.replace(',', ''))
            included += 1
    book.close()
    expected = {'type': 'number', 'measure': 'import_total', 'period': {'kind': 'this_month'}}
    choice = next(spans.elements(spans.select(sdk.read_text(), 'choices')))
    message = spans.select(choice, 'message')
    content, reasoning = spans.value(message, 'content'), spans.value(message, 'reasoning')
    plan = json.loads(content)
    saved = replay.read_text()
    answer = spans.value(saved, 'answer')
    assert plan == expected and spans.value(saved, 'plans') == [expected]
    assert answer == {'type': 'number', 'answer': total}
    assert spans.value(saved, 'status') == 'answered' and spans.value(saved, 'errors') == []
    assert before == {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in paths}
    certificate = {
        'status': 'SELECTED_TRAIN_SOURCE_CORRECT', 'case': CASE, 'business': BIZ,
        'question_text_sha256': digest(question['question'].encode()),
        'frozen_question_identity_sha256': identity,
        'frozen_question_identity_scheme': 'sha256(json.dumps(four question-only fields, sort_keys=True, ensure_ascii=False, default=str).encode())',
        'as_of_date': asof.isoformat(),
        'inclusive_period': [start.isoformat(), asof.isoformat()],
        'independent_method': 'Sum each unique noncancelled header voucher once by voucher date; no line join or extra filter.',
        'header_rows_scanned': scanned, 'included_unique_vouchers': included,
        'independent_typed_result_sha256': digest(canonical({'type': 'number', 'answer': total})),
        'model_plan_sha256': digest(canonical(plan)), 'replay_matches_independent_result': True,
        'model_content_sha256': digest(content.encode()), 'model_reasoning_sha256': digest(reasoning.encode()),
        'reasoning_review': {
            'supported': ['this_month symbolic period', 'whole-voucher import_total by import date',
                          'no supplier/item filters', 'single scalar', 'per_day/sold_before not requested'],
            'contradictory_or_unsupported_intermediate_claims_found': [],
            'not_explicitly_narrated': ['concrete as-of cutoff', 'cancelled-voucher exclusion', 'voucher deduplication'],
            'limit': 'Missing narration is established independently by source/tool semantics, not attributed to thought.'},
        'authority': ['README.md: Nhập hàng column definitions and Quy ước',
                      'rulebook.md: today/as_of_date; §2 Tháng này; §5 Tiền nhập hàng trong kỳ',
                      'frozen periods.py this_month; compiler.py import_total; schema.py global optional args'],
        'protected_inputs_unchanged': True, 'production_engine_calls': 0, 'model_native_network_calls': 0,
        'labels_references_other_QA_or_scoring_used': False, 'targets': 0,
        'accepted_teacher': None, 'limit': 'One historical source-certified observation; final token/continuation contract remains separate.'}
    for name, value in [('CERTIFICATE.json', certificate), ('SOURCE_PINS.json', {
            'audit_script_sha256': digest(Path(__file__).read_bytes()), 'inputs_before_and_after': before,
            'source_receipt_binding': 'TRAIN_PREPARATION.json raw_inputs_sha256 exact match',
            'opaque_fields': 'Other question bodies; SDK prompt_text; replay messages; all labels/references remain unselected.'})]:
        (HERE/name).write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps({'status': certificate['status'], 'rows': scanned, 'included': included,
                      'certificate_sha256': digest((HERE/'CERTIFICATE.json').read_bytes())}))


if __name__ == '__main__':
    main()
