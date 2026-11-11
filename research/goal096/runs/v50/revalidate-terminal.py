"""Root acceptance step 1: independently extract the immutable terminal backup."""
from pathlib import Path
import hashlib
import importlib.util
import json
import shutil
import tarfile

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
PINS = {
    'backup-v2/watch_v50.py': 'ab6535f35d7b151e846fa2389ab3a04e11771e82aadf6efe985ee8dc177ef348',
    'backup-v2/pinned-launch/checkpoint_v50.py': '4381f47c9971f120bf4e640621660fa3be03621fe326fa155dadb2247350a259',
    'backup-v2/pinned-launch/identity.json': '96ff7d4da92b322fb6bfd7aceac47ad7893f496fa5e1e6732fa03f8f03a7841b',
}
RUN = '4b0a71db252e7306117b97339bd5e76017d63f12642561251abafdebf4edfeb9'
FREEZE = '064edd8f2f7d76ad92713e89a6c6d1bfe8d78da902f13223286dc566696567b0'
PREFLIGHT = 'f75dbeec0d22de79bb641d150916547f06523d0d55102158515481a92616fb8c'
FILES = ('records.run.json', 'records.jsonl', 'attempt-records.jsonl',
         'frozen-artifacts.before.json', 'frozen-artifacts.after.json',
         'metrics.json', 'evaluation.json', 'evaluation-oracle-freeze.json', 'submission.jsonl')


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def require(value, reason):
    if not value:
        raise RuntimeError(reason)


def write(path, value):
    with path.open('x') as stream:
        stream.write(json.dumps(value, indent=2) + '\n')


for name, pin in PINS.items():
    require(sha(HERE / name) == pin, 'pinned observer changed: ' + name)
state = json.loads((HERE / 'checkpoints-v2/WATCH_STATE.json').read_text())
require(state['status'] == 'terminal_backup_verified' and state['completed_cases'] == 1000
        and state['total_cases'] == 1000 and state['process_exited'] is True
        and state['terminal_complete'] is True and state['study_id'] == RUN,
        'verified terminal snapshot is required')
checkpoint = ROOT / state['latest_checkpoint']
require(checkpoint.resolve().parent == (HERE / 'checkpoints-v2/checkpoints').resolve(), 'checkpoint path')
receipt = json.loads((checkpoint / 'receipt.json').read_text())
archive = checkpoint / 'checkpoint.tar.xz'
require(sha(archive) == receipt['sha256'] and archive.stat().st_size == receipt['bytes'], 'archive pin')
# The observer stores a compact receipt. Recover its phase flags from the SHA-bound
# archive and compare them to the independently persisted terminal observer state.
with tarfile.open(archive, 'r:xz') as stream:
    archived_manifest = json.load(stream.extractfile('manifest.json'))
for key in ('phase', 'process_exited', 'terminal_complete'):
    receipt[key] = archived_manifest[key]
require(receipt['phase'] == 'exited' and receipt['process_exited'] is True
        and receipt['terminal_complete'] is True, 'terminal archive flags')
identity = json.loads((HERE / 'backup-v2/pinned-launch/identity.json').read_text())
require(identity['run_id'] == RUN and identity['source_freeze_sha256'] == FREEZE
        and identity['preflight_sha256'] == PREFLIGHT, 'known live run identity')
spec = importlib.util.spec_from_file_location('v50_pinned_backup_verifier', HERE / 'backup-v2/watch_v50.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
extracted = HERE / 'root-terminal-revalidation'
count = module.verify_archive(archive, receipt, extracted, identity)
require(count == 1000 and module.terminal(extracted, count, identity), 'fresh terminal revalidation')
require(sha(extracted / 'preflight.json') == PREFLIGHT, 'preflight identity')
run = HERE / 'full-public-v50'
require(not run.exists(), 'preserving existing run copy')
run.mkdir()
for name in FILES:
    shutil.copyfile(extracted / name, run / name)
preflight = HERE / 'public-preflight.json'
require(not preflight.exists(), 'preserving existing preflight')
shutil.copyfile(extracted / 'preflight.json', preflight)
terminal_pins = dict(run_id=RUN, source_freeze_sha256=FREEZE, preflight_sha256=PREFLIGHT,
                     files={name: sha(run / name) for name in FILES})
pin_path = HERE / 'public-terminal-pins.json'
write(pin_path, terminal_pins)
proof = dict(status='root_fresh_terminal_backup_verified', n=1000, run_id=RUN,
             source_freeze_sha256=FREEZE, preflight_sha256=PREFLIGHT,
             snapshot_id=receipt['snapshot_id'], terminal_archive_sha256=receipt['sha256'],
             terminal_archive_bytes=receipt['bytes'], archived_phase=receipt['phase'],
             process_exited=True, terminal_complete=True, terminal_file_pins=terminal_pins['files'],
             reviewed_terminal_pins_sha256=sha(pin_path), verifier_sha256=PINS['backup-v2/watch_v50.py'],
             identity_sha256=PINS['backup-v2/pinned-launch/identity.json'],
             root_script_sha256=sha(__file__), reference_contents_parsed=False,
             PA_computed=False, model_calls=0)
write(HERE / 'ROOT_TERMINAL_BACKUP_VERIFICATION.json', proof)
print(json.dumps({'status': proof['status'], 'pins_sha256': sha(pin_path),
                  'run_id': RUN, 'terminal_file_pins': terminal_pins['files']}, indent=2))
