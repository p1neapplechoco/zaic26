"""Read-only scratchpad progress view for the running notebook evaluation."""
from pathlib import Path
from datetime import datetime, timezone
import json

root = Path('/marimo/v46-synthetic-eval-20261116')
state = json.loads((root / 'evaluation-status.json').read_text())
statuses = {p.parent.name: json.loads(p.read_text())
            for p in (root / 'results').glob('*/status.json')}
progress = {
    'utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
    'phase': state['phase'],
    'finished_suites': [name for name, value in statuses.items() if value['complete']],
    'recorded': sum(s['recorded'] for s in statuses.values()),
    'answered': sum(s['answered'] for s in statuses.values()),
    'abstained': sum(s['abstained'] for s in statuses.values()),
    'active': [],
}
for path in sorted((root / 'results').glob('*/preparation-progress.json')):
    value = json.loads(path.read_text())
    name = value['suite']
    if statuses.get(name, {}).get('complete'):
        continue
    item = {'suite': name, 'prepared_done': value['completed_businesses'],
            'businesses': value['expected_businesses'],
            'prepared_ok': value['prepared_businesses'],
            'prepared_failed': value['failed_businesses']}
    if name in statuses:
        item['question_status'] = {k: statuses[name][k] for k in
                                  ('recorded', 'expected_questions', 'answered', 'abstained',
                                   'statuses', 'infrastructure_ids')}
    progress['active'].append(item)
for path in sorted((root / 'results').glob('*/records.run.json')):
    name = path.parent.name
    if statuses.get(name, {}).get('complete') or any(s['suite'] == name for s in progress['active']):
        continue
    spec = json.loads(path.read_text())['suite']
    progress['active'].append({'suite': name, 'prepared_done': 0,
                               'businesses': spec['n_businesses'],
                               'prepared_ok': 0, 'prepared_failed': 0,
                               'stage': 'preparation in progress; no business finished yet'})
print(json.dumps(progress, ensure_ascii=False))
if state['phase'] == 'failed':
    print('FAILURE', json.dumps(state))
    for name in ('inference.log', 'scoring.log'):
        path = root / name
        if path.exists():
            print(name, path.read_text()[-2500:])
elif state['phase'] == 'complete':
    result = json.loads((root / 'results/results.json').read_text())
    print('SCORES', json.dumps({k: v['metrics'] for k, v in result['aggregates'].items()}))
