"""Export only scorecards, submitted predictions, and verification receipts."""
from pathlib import Path
import hashlib
import json
import tarfile
import marimo._code_mode as cm

root = Path('/marimo/v46-synthetic-eval-20261116')
assert json.loads((root / 'evaluation-status.json').read_text())['phase'] == 'complete'
scores = json.loads((root / 'results/results.json').read_text())
assert scores['verification']['passed']
assert scores['aggregates']['all_668']['metrics']['total_questions'] == 668
selected = [
    'results/results.json', 'results/REPORT.md', 'results/per-question-scores.jsonl',
    'results/inference-terminal.json',
]
for name in scores['suites']:
    assert name in {'synall', 'synf', 'synh', 'synth', 'synth2', 'synth3',
                    'synth3_held', 'synth4', 'synth4_held'}
    selected.extend([f'results/{name}/submission.jsonl',
                     f'results/{name}/terminal-receipt.json'])
assert all((root / name).is_file() and not (root / name).is_symlink() for name in selected)


def safe_member(member):
    if '__pycache__' in Path(member.name).parts or member.name.endswith('.pyc'):
        return None
    assert member.isfile() or member.isdir(), member.name
    assert not Path(member.name).is_absolute() and '..' not in Path(member.name).parts
    return member


export = root / 'exports/v46-synthetic-results.tar.gz'
export.parent.mkdir(exist_ok=True)
with tarfile.open(export, 'w:gz') as archive:
    for name in selected:
        archive.add(root / name, arcname=name, filter=safe_member)
checksum = hashlib.sha256(export.read_bytes()).hexdigest()

download_code = """v46_snapshot_download = mo.download(
    data=(v46_eval_root/'exports/v46-synthetic-results.tar.gz').read_bytes(),
    filename='v46-synthetic-results.tar.gz', mimetype='application/gzip',
    label='Download V46 scores and predictions')
v46_snapshot_download"""
results_code = """_v46_scores = json.loads((v46_eval_root/'results/results.json').read_text())
_v46_table = []
for _v46_name, _v46_entry in [*_v46_scores['suites'].items(), *_v46_scores['aggregates'].items()]:
    _v46_metrics = _v46_entry['metrics']
    _v46_table.append({
        'Suite': _v46_name,
        'Cases': _v46_metrics['total_questions'],
        'Correct': _v46_metrics['correct'],
        'Wrong': _v46_metrics['wrong'],
        'Abstain': _v46_metrics['abstain'],
        'PA (%)': round(100*_v46_metrics['penalized_accuracy'], 4),
        'Preparation failures': _v46_entry['infrastructure']['source_preparation_failures'],
    })
mo.vstack([
    mo.md('**V46 evaluation complete — nine suites, 668 cases.** '
          'PA = (correct − wrong) / cases. Preparation failures count as abstentions.'),
    mo.ui.table(_v46_table, selection=None),
    mo.md(_v46_scores['overlap_note']),
    mo.download(data=(v46_eval_root/'results/REPORT.md').read_bytes(),
                filename='V46-synthetic-report.md', label='Download detailed report'),
])"""

async with cm.get_context() as ctx:
    existing = {cell.name: cell for cell in ctx.cells}
    for name, code in [('v46_snapshot_download_cell', download_code),
                       ('v46_scored_results', results_code)]:
        if name in existing:
            cell = ctx.cells[name]
            previous_code = cell.code
            ctx.edit_cell(cell.id, code)
            cid = cell.id
        else:
            cid = ctx.create_cell(code, name=name)
        ctx.run_cell(cid)
print('EXPORT', json.dumps({'bytes': export.stat().st_size, 'sha256': checksum}))
print('DOWNLOAD_HTML', ctx.globals['v46_snapshot_download'].text[:1800])
