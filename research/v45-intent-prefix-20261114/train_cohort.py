"""Prepare a deterministic, question-only original TRAIN holdout cohort."""
import argparse
from collections import defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import shutil

FIELDS = ('id', 'business_id', 'question', 'as_of_date')
SALT = 'intent-prefix-train100-v1|'
FORBIDDEN = re.compile(r'answer|gold|label|reference|annotation|expected|solution', re.I)
RAW_SUFFIXES = {'.csv', '.xlsx', '.xls', '.sqlite', '.db'}


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def selection_key(question):
    return hashlib.sha256((SALT + question['id']).encode('utf-8')).hexdigest(), question['id']


def build_train_cohort(train: Path, splits: Path, out: Path) -> dict:
    """Never open answer files or decode workbook/database source contents."""
    train, splits, out = Path(train).resolve(), Path(splits).resolve(), Path(out).resolve()
    if out.exists():
        raise ValueError('output directory must be fresh')
    if out == train or train in out.parents or out in train.parents:
        raise ValueError('output must be separate from original TRAIN inputs')
    source_questions = train / 'questions.jsonl'
    source_pins = {str(path): sha(path) for path in (source_questions, splits)}
    partition = json.loads(splits.read_text(encoding='utf-8'))
    holdout, dev = partition['holdout'], partition['dev']
    if (len(holdout) != 10 or len(set(holdout)) != 10 or set(holdout) & set(dev)
            or any(not isinstance(b, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', b) for b in holdout)):
        raise ValueError('expected ten distinct original holdout businesses disjoint from dev')
    grouped, seen, input_count = defaultdict(list), set(), 0
    with source_questions.open(encoding='utf-8') as stream:
        for line in stream:
            if not line.strip():
                continue
            question = json.loads(line)
            if set(question) != set(FIELDS) or any(not isinstance(question[k], str) or not question[k].strip() for k in FIELDS):
                raise ValueError('original questions must contain exactly four nonempty string fields')
            if question['id'] in seen:
                raise ValueError('duplicate original question identity')
            if any(not re.fullmatch(r'[A-Za-z0-9_-]+', question[k]) for k in ('id', 'business_id')):
                raise ValueError('unsafe question or business identity')
            date.fromisoformat(question['as_of_date'])
            seen.add(question['id'])
            input_count += 1
            if question['business_id'] in holdout:
                grouped[question['business_id']].append(question)
    if any(len(grouped[b]) < 10 for b in holdout):
        raise ValueError('each original holdout business must have at least ten questions')
    selected = [question for business in sorted(holdout)
                for question in sorted(grouped[business], key=selection_key)[:10]]
    files = {name: train / name for name in ('rulebook.md', 'calendar.csv')}
    for business in sorted(holdout):
        folder = train / 'data' / business
        if not folder.is_dir() or folder.is_symlink():
            raise ValueError('missing or symlinked raw business directory: ' + business)
        for path in sorted(folder.rglob('*')):
            if path.is_symlink():
                raise ValueError('symlinked raw input: ' + str(path))
            if not path.is_file():
                continue
            relative = path.relative_to(train).as_posix()
            if FORBIDDEN.search(relative):
                raise ValueError('runner filename gate rejects raw source: ' + relative)
            if path.suffix.lower() not in RAW_SUFFIXES and path.name != 'README.md':
                raise ValueError('unexpected non-raw input: ' + relative)
            files[relative] = path
        if f'data/{business}/README.md' not in files:
            raise ValueError('missing source README: ' + business)
    source_pins.update({str(path): sha(path) for path in files.values()})
    split = out / 'split'
    split.mkdir(parents=True)
    for relative, source in files.items():
        target = split / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        if sha(target) != source_pins[str(source)]:
            raise RuntimeError('raw source changed while copying: ' + str(source))
    questions_path = split / 'questions.jsonl'
    questions_path.write_text(''.join(json.dumps({key: q[key] for key in FIELDS}, ensure_ascii=False) + '\n'
                                      for q in selected), encoding='utf-8')
    if source_pins != {path: sha(path) for path in source_pins}:
        raise RuntimeError('original inputs changed during cohort creation')
    manifest = {
        'schema': 'v45-intent-prefix-train-cohort-v1',
        'scope': 'historically observed TRAIN holdout; not untouched test',
        'purpose': 'Prepare broader paired validation only; no performance evidence.',
        'selection': {'algorithm': 'ascending SHA256(salt + question_id), then question_id; first ten per original holdout business',
                      'salt': SALT, 'per_business': 10, 'question_content_used_for_selection': False,
                      'correctness_mask_used': False},
        'original_train_root': str(train), 'source_questions': str(source_questions),
        'source_splits': str(splits), 'source_input_sha256': source_pins,
        'builder_sha256': sha(Path(__file__)), 'source_question_count': input_count,
        'business_ids': sorted(holdout), 'frozen_dev_business_ids': sorted(dev),
        'disjointness_basis': 'Frozen splits.json holdout is disjoint from dev; R0 example contents were not opened.',
        'selected_count': len(selected), 'selected_ids': [q['id'] for q in selected],
        'selected_per_business': {business: [{'id': q['id'], 'selection_sha256': selection_key(q)[0]}
                                            for q in selected if q['business_id'] == business]
                                  for business in sorted(holdout)},
        'eligible_counts_per_business': {business: len(grouped[business]) for business in sorted(holdout)},
        'split_dir': str(split), 'split_file_sha256': {path.relative_to(split).as_posix(): sha(path)
                                                     for path in sorted(split.rglob('*')) if path.is_file()},
        'reference_content_opened': False, 'reference_content_copied': False,
        'semantic_labels_fabricated': False, 'model_calls': 0, 'training_runs': 0,
        'filename_gate_false_positives': []}
    (out / 'selection-manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--train', type=Path, required=True)
    parser.add_argument('--splits', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    result = build_train_cohort(args.train, args.splits, args.out)
    print(json.dumps({'split_dir': result['split_dir'], 'question_count': result['selected_count'],
                      'business_ids': result['business_ids'], 'scope': result['scope']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
