"""The retrieval export must reject drift before admitting fictional plans."""
import importlib.util
import hashlib
import json
from pathlib import Path
import shutil

import pytest

HERE = Path(__file__).parent
PILOT = HERE / 'runs/native-pilot-v1'
BASE = PILOT / 'source/src/plan/examples.jsonl'


@pytest.fixture(scope='module')
def builder():
    path = HERE / 'build_corpus.py'
    assert path.exists(), 'The certified corpus builder is missing'
    spec = importlib.util.spec_from_file_location('build_corpus', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.build_corpus


def test_native_valid_export_preserves_base_bytes_and_only_retrieval_fields(builder, tmp_path):
    result = builder(BASE, PILOT / 'cohort', PILOT / 'source', tmp_path / 'out')
    payload = Path(result['examples']).read_bytes()
    assert payload.startswith(BASE.read_bytes())
    rows = [json.loads(line) for line in payload.splitlines()]
    assert len(rows) == 262
    assert all(set(row) == {'business_id', 'question', 'as_of_date', 'plan'} for row in rows)
    assert sum(row['plan']['type'] == 'unanswerable' for row in rows[:238]) == 4
    assert all(row['plan']['type'] != 'unanswerable' for row in rows[238:])
    manifest = json.loads(Path(result['manifest']).read_text())
    assert manifest['native_reexecution']['process_exit'] == 0
    assert manifest['native_reexecution']['certified_count'] == 24
    receipt = Path(manifest['native_reexecution']['certificate_path'])
    assert hashlib.sha256(receipt.read_bytes()).hexdigest() == manifest['native_reexecution']['certificate_sha256']
    assert manifest['legacy_unanswerable_rows_preserved'] == 4


@pytest.mark.parametrize('artifact', ['annotations', 'questions', 'certification'])
def test_tampered_labels_questions_or_certificate_cannot_enter_corpus(builder, tmp_path, artifact):
    cohort = tmp_path / 'cohort'
    shutil.copytree(PILOT / 'cohort', cohort)
    path = cohort / ('split/questions.jsonl' if artifact == 'questions' else artifact + ('.json' if artifact == 'certification' else '.jsonl'))
    if artifact == 'certification':
        value = json.loads(path.read_text())
        value['cases'][0]['id'] = 'different_cohort_case'
        path.write_text(json.dumps(value))
    else:
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        if artifact == 'annotations':
            rows[0]['correct_plan']['measure'] = 'order_count'
        else:
            rows[0]['question'] += ' thêm'
        path.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows))
    with pytest.raises(ValueError, match='certif|authored'):
        builder(BASE, cohort, PILOT / 'source', tmp_path / 'out')
    assert not (tmp_path / 'out').exists()
