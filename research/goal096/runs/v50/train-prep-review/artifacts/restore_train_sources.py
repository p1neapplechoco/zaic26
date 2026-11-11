"""Restore only pinned TRAIN raw sources; no QA, caches, imports, model or GPU use."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time
from urllib.request import Request, HTTPRedirectHandler, build_opener
import zipfile

OFFICIAL_URL = 'https://dl-challenge.zalo.ai/2026/datamate_dkewxftdzo/train.zip'
MAX_ARCHIVE_BYTES = 1024**3
MAX_MEMBER_BYTES = 1024**3
MAX_ZIP_TOTAL_BYTES = 4 * 1024**3
MAX_SELECTED_BYTES = 256 * 1024**2


def require(value, message):
    if not value:
        raise ValueError(message)


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def safe_name(name, directory=False):
    body = name[:-1] if directory and name.endswith('/') else name
    return bool(body) and '\\' not in body and '\x00' not in body and not body.startswith('/') \
        and all(p not in {'', '.', '..'} for p in body.split('/')) \
        and re.match(r'^[A-Za-z]:', body) is None


def fresh(path):
    path = Path(path).absolute()
    require(not path.exists() and not path.is_symlink(), 'preserving existing destination')
    require(not any(p.is_symlink() for p in path.parents), 'destination parent symlink')
    require(path.parent.is_dir(), 'destination parent must already exist')
    return path


def load_manifest(path, expected):
    require(re.fullmatch('[0-9a-f]{64}', expected or '') and sha(path) == expected, 'manifest pin mismatch')
    value = json.loads(Path(path).read_text())
    businesses = value['businesses']
    require(value['format'] == 1 and value['split'] == 'train' and businesses
            and len(businesses) == len(set(businesses))
            and all(re.fullmatch(r'biz_\d{3}', b) for b in businesses), 'manifest split or business allowlist')
    require(value['files'] and {'calendar.csv', 'rulebook.md'} <= set(value['files']), 'manifest source inventory')
    for name, pin in value['files'].items():
        require(safe_name(name), 'unsafe manifest path')
        pieces = name.split('/')
        require(name in {'calendar.csv', 'rulebook.md'} or
                len(pieces) == 3 and pieces[0] == 'data' and pieces[1] in businesses, 'non-TRAIN source in manifest')
        require(type(pin['bytes']) is int and 0 <= pin['bytes'] <= MAX_MEMBER_BYTES
                and re.fullmatch('[0-9a-f]{64}', pin['sha256'] or ''), 'invalid file pin')
    require(sum(p['bytes'] for p in value['files'].values()) <= MAX_SELECTED_BYTES, 'selected source size bound')
    return value


def restore(archive, manifest_path, manifest_sha, destination):
    destination = fresh(destination)
    manifest = load_manifest(manifest_path, manifest_sha)
    require(Path(archive).is_file() and Path(archive).stat().st_size <= MAX_ARCHIVE_BYTES, 'archive bound')
    archive_before = sha(archive)
    require(archive_before == manifest['official_archive_sha256'], 'official archive SHA mismatch')
    expected = {'train/' + name: pin for name, pin in manifest['files'].items()}
    with zipfile.ZipFile(archive) as source:
        require(len(source.infolist()) <= 50000, 'archive member count bound')
        selected, canonicalized, names, total = {}, [], set(), 0
        for info in source.infolist():
            name, directory = info.filename, info.is_dir()
            require(info.orig_filename == name and safe_name(name, directory), 'unsafe archive path')
            require(name not in names, 'duplicate archive path'); names.add(name)
            mode = stat.S_IFMT(info.external_attr >> 16)
            require(mode in {0, stat.S_IFREG, stat.S_IFDIR}
                    and not (mode == stat.S_IFREG and directory or mode == stat.S_IFDIR and not directory)
                    and not info.flag_bits & 1, 'special, linked or encrypted ZIP member')
            total += info.file_size
            require(0 <= info.file_size <= MAX_MEMBER_BYTES and total <= MAX_ZIP_TOTAL_BYTES, 'ZIP size bound')
            if directory:
                require(info.file_size == 0, 'nonempty ZIP directory')
                continue
            interpretations = {name}
            try:
                decoded = name.encode('cp437').decode('utf-8')
                if safe_name(decoded): interpretations.add(decoded)
            except (UnicodeEncodeError, UnicodeDecodeError):
                pass
            allowed = interpretations & expected.keys()
            require(len(allowed) <= 1, 'ambiguous canonical source path')
            if not allowed:
                continue  # Never open or parse excluded QA payloads; selected HOLDOUT raw sources are allowed.
            canonical = allowed.pop()
            require(canonical not in selected, 'duplicate canonical source path')
            require(info.file_size == expected[canonical]['bytes'], 'source size mismatch')
            selected[canonical] = info
            if canonical != name: canonicalized.append({'original': name, 'canonical': canonical})
        require(selected.keys() == expected.keys(), 'missing TRAIN source payload')
        # All names/sizes are checked before creating staging or destination files.
        with tempfile.TemporaryDirectory(prefix='.dev-source-', dir=destination.parent) as temporary:
            staging = Path(temporary) / 'ready'; staging.mkdir(mode=0o700)
            for canonical, info in sorted(selected.items()):
                relative = canonical.removeprefix('train/')
                target = staging / 'data/train' / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                digest, count = hashlib.sha256(), 0
                with source.open(info) as origin, target.open('xb') as output:
                    while block := origin.read(1024**2):
                        count += len(block)
                        require(count <= expected[canonical]['bytes'], 'source stream size bound')
                        digest.update(block); output.write(block)
                require(count == expected[canonical]['bytes'] and digest.hexdigest() == expected[canonical]['sha256'], 'source SHA mismatch')
            require(sha(archive) == archive_before and sha(manifest_path) == manifest_sha, 'restore input changed')
            for name, pin in manifest['files'].items():
                require(sha(staging / 'data/train' / name) == pin['sha256'], 'staged source changed')
            receipt = {'status': 'TRAIN_raw_sources_restored_verified_no_contexts_or_inference',
                'manifest_sha256': manifest_sha, 'source_archive_sha256': archive_before,
                'source_files_verified': len(expected), 'source_bytes': sum(p['bytes'] for p in expected.values()),
                'businesses': manifest['businesses'], 'canonicalized_names': canonicalized,
                'business_roles': manifest['business_roles'],
                'QA_payloads_opened': 0, 'cache_files_loaded': 0, 'model_calls': 0,
                'files': manifest['files']}
            (staging / 'RESTORE_RECEIPT.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
            fresh(destination)
            # Claim the root exclusively; directory rename alone could replace an empty rival root.
            destination.mkdir(mode=0o700)
            (staging / 'data').rename(destination / 'data')
            # The terminal receipt appears only after the complete verified data tree.
            (staging / 'RESTORE_RECEIPT.json').rename(destination / 'RESTORE_RECEIPT.json')
    return receipt


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('official archive redirect requires separate review')


def download_official(path):
    path = fresh(path)
    deadline = time.monotonic() + 300
    with tempfile.NamedTemporaryFile(prefix='.official-train-', dir=path.parent) as temporary:
        opener = build_opener(NoRedirect())
        with opener.open(Request(OFFICIAL_URL, headers={'Accept-Encoding': 'identity'}), timeout=30) as response:
            require(response.status == 200 and response.headers.get('Content-Encoding', 'identity') == 'identity', 'official archive response')
            size = response.headers.get('Content-Length')
            require(size is None or 0 < int(size) <= MAX_ARCHIVE_BYTES, 'official archive size bound')
            count = 0
            while block := response.read(1024**2):
                count += len(block)
                require(count <= MAX_ARCHIVE_BYTES and time.monotonic() <= deadline, 'official archive download bound')
                temporary.write(block)
            require(count > 0 and (size is None or count == int(size)), 'official archive length mismatch')
        temporary.flush(); os.fsync(temporary.fileno())
        os.link(temporary.name, path)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--manifest-sha256', required=True)
    parser.add_argument('--archive', required=True, type=Path)
    parser.add_argument('--destination', required=True, type=Path)
    parser.add_argument('--download-official', action='store_true')
    args = parser.parse_args()
    load_manifest(args.manifest, args.manifest_sha256); fresh(args.destination)
    if args.download_official: download_official(args.archive)
    result = restore(args.archive, args.manifest, args.manifest_sha256, args.destination)
    print(json.dumps({k: v for k, v in result.items() if k != 'files'}, ensure_ascii=False))


if __name__ == '__main__': main()
