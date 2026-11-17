"""Warm native V46 contexts while the pinned model is downloading."""
from pathlib import Path
import json
import sys
import time

ROOT = Path('/marimo/v46-synthetic-eval-20261116')
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'source'))


def main():
    from src.plan.submit import prepare
    manifest = json.loads((ROOT / 'dataset-manifest.json').read_text())
    rows = []
    for dataset in manifest['datasets']:
        start = time.monotonic()
        split = Path(dataset['input_dir'])
        questions = [json.loads(line) for line in (split / 'questions.jsonl').read_text().splitlines() if line.strip()]
        businesses = sorted({q['business_id'] for q in questions})
        databases, failures = prepare(split, businesses, ROOT / 'work' / dataset['name'], llm=None)
        result = {'suite': dataset['name'], 'prepared': len(databases), 'businesses': len(businesses),
                  'eligible_questions': sum(q['business_id'] in databases for q in questions),
                  'total_questions': len(questions), 'failures': failures, 'seconds': round(time.monotonic() - start, 2)}
        rows.append(result)
        (ROOT / 'preparation-preview.json').write_text(json.dumps(rows, indent=2, ensure_ascii=False))
        print(json.dumps(result, ensure_ascii=False), flush=True)
    print('NATIVE_PREPARATION_COMPLETE', flush=True)


if __name__ == '__main__':
    main()
