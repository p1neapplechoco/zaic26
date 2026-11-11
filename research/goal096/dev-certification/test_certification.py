"""Small fail-closed checks for the research-only DEV certification artifact."""
import importlib.util
from pathlib import Path
import pytest

SPEC = importlib.util.spec_from_file_location('dev_certify', Path(__file__).with_name('certify.py'))
cert = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cert)


def test_source_tamper_is_rejected(tmp_path):
    (tmp_path / 'one.py').write_text('original')
    pins = {'one.py': cert.sha(tmp_path / 'one.py')}
    cert.verify_files(tmp_path, pins)
    (tmp_path / 'one.py').write_text('tampered')
    with pytest.raises(ValueError, match='pin'):
        cert.verify_files(tmp_path, pins)


def test_validation_target_cannot_enter_training_or_retrieval():
    train = [{'question_id': 'train'}]
    val = [{'question_id': 'val'}]
    cert.check_disjoint(train, val, train)
    with pytest.raises(ValueError, match='validation'):
        cert.check_disjoint(train + val, val, train)
    with pytest.raises(ValueError, match='validation'):
        cert.check_disjoint(train, val, train + val)


def test_semantic_review_is_required_and_bound_to_original_request():
    row = {'question_id': 'q', 'question': 'Revenue?', 'as_of_date': '2025-01-01',
           'plan': {'type': 'number', 'measure': 'revenue', 'args': {}}}
    assert cert.review_gate(row, None) == 'independent_request_review_missing'
    review = {'decision': 'reviewed', 'question_id': 'q', 'question_sha256': cert.digest(row['question']),
              'as_of_date': row['as_of_date'], 'expected_plan': row['plan'],
              'request_evidence': ['Revenue'], 'semantic_notes': {k: 'explicit' for k in cert.SLOTS}}
    assert cert.review_gate(row, review) is None
    review['expected_plan'] = {'type': 'number', 'measure': 'order_count', 'args': {}}
    assert cert.review_gate(row, review) == 'independently_authored_plan_disagrees'


def test_native_source_caps_fail_closed():
    cert.check_caps(8, 36, None, 58)
    for args in [(7, 36, None, 58), (8, 35, None, 58), (8, 36, object(), 58), (8, 36, None, 57)]:
        with pytest.raises(ValueError, match='native_source_caps'):
            cert.check_caps(*args)


def test_authored_review_source_provenance_cannot_be_repointed():
    row = {'business_id': 'biz_102', 'question': 'Doanh thu tháng 6/2025 bao nhiêu?'}
    review = {'policy_path': 'data/train/rulebook.md', 'policy_sha256': cert.sha(cert.ROOT / 'data/train/rulebook.md'),
              'business_readme_path': 'data/train/data/biz_102/README.md',
              'business_readme_sha256': cert.sha(cert.ROOT / 'data/train/data/biz_102/README.md'),
              'request_evidence': ['tháng 6/2025']}
    cert.verify_review_provenance(row, review)
    review['business_readme_path'] = 'data/train/data/biz_101/README.md'
    with pytest.raises(ValueError, match='business_readme_pin'):
        cert.verify_review_provenance(row, review)


def test_evidence_must_appear_in_original_request():
    row = {'business_id': 'biz_102', 'question': 'Doanh thu tháng 6/2025 bao nhiêu?'}
    review = {'policy_path': 'data/train/rulebook.md', 'policy_sha256': cert.sha(cert.ROOT / 'data/train/rulebook.md'),
              'business_readme_path': 'data/train/data/biz_102/README.md',
              'business_readme_sha256': cert.sha(cert.ROOT / 'data/train/data/biz_102/README.md'),
              'request_evidence': ['order count yesterday']}
    with pytest.raises(ValueError, match='evidence_not_in_original_request'):
        cert.verify_review_provenance(row, review)
