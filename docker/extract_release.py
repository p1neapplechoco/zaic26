"""Unpack only the checked, frozen V45 inference payload."""
import hashlib
import json
from pathlib import Path
import sys
import tarfile


def extract(archive, destination):
    archive, destination = Path(archive), Path(destination)
    release = json.loads(Path(__file__).with_name("release.json").read_text())
    if hashlib.sha256(archive.read_bytes()).hexdigest() != release["archive_sha256"]:
        raise ValueError("V45 source archive checksum mismatch")
    with tarfile.open(archive) as bundle:
        manifest = json.load(bundle.extractfile("RELEASE.json"))
        names = {entry.name for entry in bundle.getmembers()}
        if names != set(manifest["files"]) | {"RELEASE.json"}:
            raise ValueError("unexpected file in V45 release")
        for entry in bundle.getmembers():
            if (not entry.isfile() or Path(entry.name).is_absolute()
                    or ".." in Path(entry.name).parts
                    or not (entry.name.startswith("src/") or entry.name in
                            {"candidate-config.json", "RELEASE.json"})):
                raise ValueError("unsafe V45 release entry")
            raw = bundle.extractfile(entry).read()
            if entry.name != "RELEASE.json" and hashlib.sha256(raw).hexdigest() != manifest["files"][entry.name]:
                raise ValueError("V45 source checksum mismatch: " + entry.name)
            path = destination / entry.name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)


if __name__ == "__main__":
    extract(*sys.argv[1:])
