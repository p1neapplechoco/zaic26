"""Receipt-bound V56 cache backup only; uploader is a separate root action."""
import gzip
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import tarfile

SOURCE = '20d5393ae6f9fc8fa2b61f770abecd043dda36edf44a48e4ebeee2b217f26f8c'
FULL = '92d2ffabeb6317d0f13691e4bec666a0d7937717f8dfa0a776030b3e042be5a0'


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def pin(path):
    path = Path(path)
    require(not any(p.is_symlink() for p in (path, *path.parents)), 'symlink input')
    require(stat.S_ISREG(path.stat().st_mode), 'regular input required')
    with path.open('rb') as stream:
        before = os.fstat(stream.fileno())
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        after = os.fstat(stream.fileno())
    require((before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)
            == (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns), 'input changed while hashing')
    return dict(bytes=after.st_size, sha256=digest)


def safe(name):
    path = PurePosixPath(name)
    require(str(path) == name and not path.is_absolute() and '..' not in path.parts
            and '\\' not in name and not any(ord(c)<32 for c in name), 'unsafe member name')


def inventory(root, expected):
    root = Path(root)
    require(not any(p.is_symlink() for p in (root,*root.parents)), 'symlink WORK')
    paths = list(root.rglob('*'))
    require(not any(p.is_symlink() for p in paths), 'symlink in WORK')
    files = {p.relative_to(root).as_posix() for p in paths if p.is_file()}
    require(files == set(expected), 'WORK inventory differs; no WAL/extra file adoption')


def write(path, obj):
    with Path(path).open('x') as stream:
        json.dump(obj, stream, sort_keys=True, indent=2); stream.write('\n')


def archive(path, inputs):
    records = {}
    for name, spec in inputs.items():
        safe(name)
        records[name] = pin(Path(spec['path']))
        require(records[name]['sha256'] == spec['sha256'], 'input pin mismatch')
    with path.open('xb') as target:
        with gzip.GzipFile(filename='', fileobj=target, mode='wb', compresslevel=1, mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode='w|', format=tarfile.PAX_FORMAT) as packed:
                for name, record in sorted(records.items()):
                    entry = tarfile.TarInfo(name)
                    entry.size, entry.mode = record['bytes'], 0o644
                    with Path(inputs[name]['path']).open('rb') as stream:
                        packed.addfile(entry, stream)
        target.flush()
        os.fsync(target.fileno())
    seen = set()
    with tarfile.open(path,'r:gz') as packed:
        for member in packed:
            require(member.name in records and member.name not in seen and member.isreg(), 'archive inventory')
            record = records[member.name]
            require(member.size == record['bytes'], 'archive member size')
            with packed.extractfile(member) as stream:
                require(hashlib.file_digest(stream,'sha256').hexdigest() == record['sha256'], 'archive member hash')
            seen.add(member.name)
    require(seen == set(inputs), 'missing archive member')
    require(all(pin(spec['path']) == records[name] for name,spec in inputs.items()), 'input changed during archive')
    return dict(archive=path.name, **pin(path), member_count=len(records), members=records,
                all_members_reopened_verified=True, inputs_before_after_unchanged=True)


def build(config_path):
    config_path = Path(config_path).resolve()
    config_pin = pin(config_path)
    config = json.loads(config_path.read_text())
    base = Path(config['base']).resolve()
    require(base == config_path.parent, 'config must be staged in exact backup BASE')
    stage = base/'upload-stage'
    require(not stage.exists() and not stage.is_symlink(), 'fresh output stage required')
    inputs, works, receipts = {}, {}, {}
    for label, case in config['caches'].items():
        work = Path(case['work']).resolve()
        require(base != work and not base.is_relative_to(work) and not work.is_relative_to(base), 'output overlaps WORK')
        receipt_path = work/'PREPARATION.json'
        require(pin(receipt_path)['sha256'] == case['receipt_sha256'], 'actual preparation receipt pin')
        doc = json.loads(receipt_path.read_text())
        require(doc['source_freeze_sha256'] == SOURCE and doc['full_gate_sha256'] == FULL
                and doc['source_archive_sha256'] == config['source_archive_sha256'], 'current V56 identity required')
        require(doc['cold'] is True and doc['old_cache_adopted'] is False and not doc['failed']
                and doc['source_before_after_unchanged'] is True and doc['raw_before_after_unchanged'] is True,
                'successful fresh preparation required')
        require(doc['cache_version']==8 and doc['semantic_version']==36 and doc['duckdb_version']=='1.5.4'
                and doc['model_calls']==doc['preparation_llm_calls']==doc['question_payloads_decoded']==0,
                'source-only preparation scope')
        require(doc['prepared_files'] == case['prepared_files']
                and len(doc['prepared_files']) == case['prepared_count'], 'exact receipt artifact inventory')
        for name, digest in doc['prepared_files'].items():
            safe(name)
            require(PurePosixPath(name).parts[0] in {'db','sem'}, 'cache family only')
            inputs[label+'/'+name] = dict(path=str(work/name),sha256=digest)
        inputs[label+'/PREPARATION.json'] = dict(path=str(receipt_path),sha256=case['receipt_sha256'])
        works[work] = set(doc['prepared_files']) | {'PREPARATION.json'}
        receipts[label] = case['receipt_sha256']
    require(len(inputs)==config['cache_archive_members']==178, 'exact 176 artifacts plus two receipts')
    for work, expected in works.items():
        inventory(work, expected)
    proof = config['proof_files'].copy()
    require(all(not base.is_relative_to(Path(s['path']).resolve()) for s in proof.values()), 'proof/output overlap')
    for name in ['backup.py','hf_upload_essentials.py']:
        proof['tools/'+name] = dict(path=str(base/name),sha256=config['tool_pins'][name])
    proof['tools/BACKUP_INPUTS.json'] = dict(path=str(config_path),sha256=config_pin['sha256'])
    stage.mkdir()
    cache_receipt = archive(stage/'v56-source-caches.tar.gz', inputs)
    require(cache_receipt['member_count']==178, 'cache archive must have 178 members')
    cache_receipt.update(status='VERIFIED_FRESH_V56_CACHE_BACKUP',source_freeze_sha256=SOURCE,
                         source_archive_sha256=config['source_archive_sha256'],full_gate_sha256=FULL,
                         preparation_receipt_pins=receipts,raw_QA_weights_included=False,
                         network_model_auth_calls=0,old_V45_cache_relabelled=False)
    write(stage/'CACHE_BACKUP_RECEIPT.json',cache_receipt)
    proof_receipt = archive(stage/'v56-source-proofs.tar.gz',proof)
    write(stage/'PROOF_BACKUP_RECEIPT.json',proof_receipt)
    for work, expected in works.items():
        inventory(work,expected)
    require(pin(config_path)==config_pin,'input config changed')
    for spec in inputs.values():
        require(pin(spec['path'])['sha256']==spec['sha256'],'cache changed before publication')
    shutil.copyfile(config_path,stage/'BACKUP_INPUTS.json')
    files={p.name:pin(p) for p in stage.iterdir() if p.is_file()}
    write(stage/'ARTIFACT_MANIFEST.json',dict(source_freeze_sha256=SOURCE,
          archive_scope='176 exact current-source cache artifacts plus two receipts; separate proof pack',
          files=files,model_calls=0,raw_QA_weights_included=False))
    upload={**config['upload'],'stage':str(stage),'manifest_sha256':sha(stage/'ARTIFACT_MANIFEST.json')}
    write(base/'hf-upload-config.json',upload)
    print(json.dumps(dict(status='READY_FOR_SEPARATE_ROOT_UPLOAD',stage=str(stage),
          manifest_sha256=upload['manifest_sha256'],cache_archive_sha256=cache_receipt['sha256'],
          cache_members=178,proof_members=proof_receipt['member_count'],model_network_auth_calls=0)))


if __name__=='__main__':
    build(Path(__file__).with_name('BACKUP_INPUTS.json'))
