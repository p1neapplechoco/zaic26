"""Fresh TRAIN100 R0/R2 comparison; no reference file enters this process."""
import json
from pathlib import Path
import time

from gpu_worker import initialize, run_owned_study, save, sha


def main(root):
    initialize(root)
    split = root / 'train100/split'
    selection = json.loads((root / 'train100/selection-manifest.json').read_text())
    for name, expected in selection['split_file_sha256'].items():
        assert sha(split / name) == expected, name
    questions = [json.loads(line) for line in (split / 'questions.jsonl').read_text().splitlines() if line.strip()]
    assert len(questions) == 100 and {q['id'] for q in questions} == set(selection['selected_ids'])
    cohort = {'case_count': len(questions), 'split_dir': str(split), 'source_kind': 'provided_TRAIN',
        'scope': selection['scope'], 'selection_manifest_sha256': sha(root / 'train100/selection-manifest.json')}
    save(root, 'cohort.json', cohort)
    assert sha(root / 'examples-r2.jsonl') == json.loads((root / 'study-inputs.json').read_text())['r2_sha256']
    run_owned_study(root, cohort, study_kind='corpus', examples=root / 'examples-r2.jsonl')


if __name__ == '__main__':
    root = Path(__file__).resolve().parent
    began = time.monotonic()
    try:
        main(root)
    except BaseException as error:
        save(root, 'state.json', {'phase': 'FAILED', 'error_type': type(error).__name__, 'error': str(error)})
        raise
    finally:
        save(root, 'worker-finish.json', {'wall_s': time.monotonic() - began})
