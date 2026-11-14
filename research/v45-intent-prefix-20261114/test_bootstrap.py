import hashlib
import importlib.util
import io
from pathlib import Path
import tarfile

import pytest

spec = importlib.util.spec_from_file_location('intent_bootstrap', Path(__file__).with_name('bootstrap.py'))
bootstrap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bootstrap)


def make_archive(path, names, *, symlink=False):
    with tarfile.open(path, 'w:gz') as stream:
        for name in names:
            member = tarfile.TarInfo(name)
            if symlink:
                member.type, member.linkname = tarfile.SYMTYPE, '/outside'
                stream.addfile(member)
            else:
                member.size = 4
                stream.addfile(member, io.BytesIO(b'test'))
    return bootstrap.sha(path)


def test_verified_source_and_asset(tmp_path):
    archive = tmp_path / 'code.tar.gz'
    digest = make_archive(archive, ['src/example.py'])
    bootstrap.extract_source(archive, tmp_path / 'source', digest)
    target = tmp_path / 'source/src/example.py'
    bootstrap.verify_asset(target, {'bytes': 4, 'sha256': hashlib.sha256(b'test').hexdigest()})
    with pytest.raises(ValueError, match='size/hash'):
        bootstrap.verify_asset(target, {'bytes': 5, 'sha256': bootstrap.sha(target)})


@pytest.mark.parametrize('names,symlink', [(['../outside'], False), (['/outside'], False),
    (['same', 'same'], False), (['link'], True)])
def test_unsafe_archive_never_extracts(tmp_path, names, symlink):
    archive = tmp_path / 'code.tar.gz'
    digest = make_archive(archive, names, symlink=symlink)
    with pytest.raises(ValueError, match='unsafe'):
        bootstrap.extract_source(archive, tmp_path / 'source', digest)
    assert not (tmp_path / 'source').exists()


def test_wrong_archive_hash_never_extracts(tmp_path):
    archive = tmp_path / 'code.tar.gz'
    make_archive(archive, ['file'])
    with pytest.raises(ValueError, match='hash mismatch'):
        bootstrap.extract_source(archive, tmp_path / 'source', '0' * 64)
    assert not (tmp_path / 'source').exists()


def test_hub_snapshot_symlink_installs_regular_verified_file(tmp_path):
    cache = tmp_path / 'cache'
    (cache / 'blobs').mkdir(parents=True)
    (cache / 'snapshots/revision').mkdir(parents=True)
    blob = cache / 'blobs/content'
    blob.write_bytes(b'actual bytes')
    cached = cache / 'snapshots/revision/model'
    cached.symlink_to('../../blobs/content')
    destination = tmp_path / 'model'
    bootstrap.install_asset(cached, destination, {'bytes': 12, 'sha256': bootstrap.sha(blob)})
    assert not destination.is_symlink()
    assert destination.read_bytes() == blob.read_bytes()
