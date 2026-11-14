"""Measure potential retrieval exposure through the real prompt path, without HTTP."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT), str(ROOT / 'support')]
from study import ARMS, digest, snapshot, validate, write_json


class PreviewStop(RuntimeError):
    pass


class InterceptClient:
    def __init__(self):
        self.requests = []

    def chat(self, messages, **kwargs):
        self.requests.append({'message_hash': digest(messages),
                              'schema_hash': digest(kwargs.get('response_format'))})
        raise PreviewStop('retrieval preview stops before any HTTP/model request')


def preview(root):
    root = Path(root).resolve()
    checked = validate(root)
    before = snapshot(root)
    source = root / 'source'
    sys.path.insert(0, str(source))
    from src.plan.examples import ExamplePool
    from src.plan.pipeline import PlanConfig, PlanPipeline
    assert all(Path(m.__file__).resolve().is_relative_to(source.resolve())
               for n, m in sys.modules.items() if (n == 'src' or n.startswith('src.'))
               and getattr(m, '__file__', None))
    cfg = PlanConfig(**json.loads((source / 'research/v45-goal/candidate-config.json').read_text()))
    assert cfg.intent_source == 'deterministic' and cfg.retrieval == 'lexical' and cfg.n_examples == 2
    result = {'status': 'PASS_POTENTIAL_RETRIEVAL_PREVIEW', 'http_requests': 0,
              'model_calls': 0, 'questions': len(checked['questions']), 'arms': {}}
    for arm in ARMS:
        client = InterceptClient()
        pool = ExamplePool.load(source / 'src/plan/examples.jsonl' if arm == 'baseline'
                                else root / 'teachers/examples.jsonl')
        dbs = {b: root / 'prepared/db' / (b + '.duckdb') for b in checked['businesses']}
        pipe = PlanPipeline(root / 'train20/split', dbs, root / 'prepared/sem', client, pool)
        audits = []
        for q in checked['questions']:
            count = len(client.requests)
            record = pipe.run_sample(q, 0, cfg)
            assert record['status'] == 'llm_error' and len(client.requests) == count + 1
            assert 'retrieval preview stops' in record['errors'][-1]
            audits.append({'id': q['id'], 'examples': record['example_audit'], **client.requests[-1]})
        result['arms'][arm] = {'potential_requests': audits,
            'new_row_question_ids': sorted(r['id'] for r in audits if any(e['row_index'] >= 238 for e in r['examples'])),
            'stock_big_teacher_question_ids': sorted(r['id'] for r in audits if any(
                e['row_index'] >= 238 and pool.rows[e['row_index']]['plan']['measure'] == 'stock_big'
                for e in r['examples']))}
    assert snapshot(root) == before
    result['new_rows_reachable'] = bool(result['arms']['teachers']['new_row_question_ids'])
    result['limits'] = ['Potential per-sample retrieval only; solve may terminate through a source plan.',
                        'No answer predictions, reference access, or model-quality measurement.']
    write_json(root / 'retrieval-preview.json', result)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    result = preview(parser.parse_args().root)
    print(json.dumps({'status': result['status'], 'model_calls': 0,
        'new_row_questions': len(result['arms']['teachers']['new_row_question_ids']),
        'stock_big_teacher_questions': len(result['arms']['teachers']['stock_big_teacher_question_ids'])}))
