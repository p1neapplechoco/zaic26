"""Back up only completed suite artifacts while the evaluation continues."""
from pathlib import Path
import hashlib
import json
import tarfile
import marimo._code_mode as cm

root = Path('/marimo/v46-synthetic-eval-20261116')
selected = ['archive-manifest.json', 'dataset-manifest.json', 'runtime-packages.json',
            'model-service.json', 'results/run-manifest.json']
for path in sorted((root / 'results').glob('*/terminal-receipt.json')):
    if json.loads(path.read_text()).get('complete'):
        selected.append(path.parent.relative_to(root).as_posix())
export = root / 'exports/completed-suites.tar.gz'
export.parent.mkdir(exist_ok=True)
with tarfile.open(export, 'w:gz') as archive:
    for name in selected:
        archive.add(root / name, arcname=name)
async with cm.get_context() as ctx:
    cell = ctx.cells['v46_snapshot_download_cell']
    previous_code = cell.code
    assert 'exports/completed-suites.tar.gz' in previous_code
    ctx.run_cell(cell.id)
print('EXPORT', json.dumps({'bytes': export.stat().st_size,
                           'sha256': hashlib.sha256(export.read_bytes()).hexdigest(),
                           'suites': [name for name in selected if name.startswith('results/') and not name.endswith('.json')]}))
print('DOWNLOAD_HTML', ctx.globals['v46_snapshot_download'].text[:1800])
