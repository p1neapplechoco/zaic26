"""Repack only manifest-proven ZIP names and bytes; preserve the source archive."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tempfile
import zipfile

MAX_FILE_BYTES = 1024**3
MAX_TOTAL_BYTES = 4 * 1024**3


class RepackError(ValueError):
    pass


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def valid_path(name, directory=False):
    if not isinstance(name, str) or not name or "\\" in name or "\x00" in name:
        return False
    body = name[:-1] if directory and name.endswith("/") else name
    return bool(body) and not body.startswith("/") and all(p not in {"", ".", ".."}
        for p in body.split("/")) and not re.match(r"^[A-Za-z]:", body)


def repack(archive, freeze, split, output, expected_freeze_sha):
    archive, freeze, output = map(Path, (archive, freeze, output))
    if not re.fullmatch(r"[0-9a-f]{64}", expected_freeze_sha) or sha(freeze) != expected_freeze_sha:
        raise RepackError("pinned raw-freeze SHA mismatch")
    if not valid_path(split) or len(PurePosixPath(split).parts) != 1:
        raise RepackError("split must be one path component")
    records = json.loads(freeze.read_text())[split]
    if not isinstance(records, dict) or not records:
        raise RepackError("empty or invalid manifest")
    expected = {}
    for relative, digest in records.items():
        if not valid_path(relative) or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise RepackError("invalid manifest file entry")
        expected[split + "/" + relative] = digest
    directories = {str(p) + "/" for name in expected for p in PurePosixPath(name).parents if str(p) != "."}
    if any(name + "/" in directories for name in expected):
        raise RepackError("manifest file/directory collision")
    if output.exists() or output.is_symlink() or archive.resolve() == output.resolve():
        raise RepackError("output must be a new path")
    original_sha, renamed, staging = sha(archive), [], None
    try:
        with zipfile.ZipFile(archive) as source:
            files, seen, total = {}, set(), 0
            for info in source.infolist():
                name, directory = info.filename, info.is_dir()
                if info.orig_filename != name or not valid_path(name, directory):
                    raise RepackError("unsafe archive path")
                mode = stat.S_IFMT(info.external_attr >> 16)
                if mode not in {0, stat.S_IFREG, stat.S_IFDIR} or mode == stat.S_IFDIR and not directory \
                        or mode == stat.S_IFREG and directory or info.flag_bits & 1:
                    raise RepackError("special, symlink or encrypted archive member")
                allowed = directories if directory else expected
                interpretations = {name}
                try:
                    decoded = name.encode("cp437").decode("utf-8")
                    if valid_path(decoded, directory):
                        interpretations.add(decoded)
                except (UnicodeEncodeError, UnicodeDecodeError):
                    pass
                candidates = interpretations & set(allowed)
                if len(candidates) != 1:
                    raise RepackError("unknown or ambiguous archive path")
                canonical = candidates.pop()
                if canonical in seen:
                    raise RepackError("duplicate canonical archive path")
                seen.add(canonical)
                if directory:
                    if info.file_size:
                        raise RepackError("directory has payload")
                    continue
                total += info.file_size
                if info.file_size > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
                    raise RepackError("archive size bound exceeded")
                files[canonical] = info
                if canonical != name:
                    renamed.append({"original": name, "canonical": canonical})
            if set(files) != set(expected):
                raise RepackError("archive does not match exact manifest file set")
            descriptor, temp = tempfile.mkstemp(prefix=".canonical-zip-", suffix=".zip", dir=output.parent)
            os.close(descriptor)
            staging = Path(temp)
            with zipfile.ZipFile(staging, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as target:
                for canonical, info in sorted(files.items()):
                    digest, count = hashlib.sha256(), 0
                    member = zipfile.ZipInfo(canonical)
                    member.create_system, member.compress_type = 3, zipfile.ZIP_DEFLATED
                    member.external_attr = (stat.S_IFREG | 0o644) << 16
                    with source.open(info) as origin, target.open(member, "w") as dest:
                        while data := origin.read(1024 * 1024):
                            count += len(data)
                            if count > info.file_size or count > MAX_FILE_BYTES:
                                raise RepackError("payload size mismatch")
                            digest.update(data)
                            dest.write(data)
                    if count != info.file_size or digest.hexdigest() != expected[canonical]:
                        raise RepackError("payload SHA mismatch")
        if sha(archive) != original_sha:
            raise RepackError("source archive changed during repack")
        with staging.open("rb") as stream:
            os.fsync(stream.fileno())
        os.link(staging, output)
        return {"source_sha256": original_sha, "output_sha256": sha(output),
                "raw_freeze_sha256": expected_freeze_sha, "files": len(expected), "renamed": renamed}
    finally:
        if staging is not None:
            staging.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "freeze", "split", "output", "freeze-sha"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    print(json.dumps(repack(args.archive, args.freeze, args.split, args.output, args.freeze_sha),
                     ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
