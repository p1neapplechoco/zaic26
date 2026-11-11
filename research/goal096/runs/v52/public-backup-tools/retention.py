"""Prune old verified extraction trees; archives and proof files remain immutable."""
import hashlib
import json
from pathlib import Path
import re
import shutil


def _require(condition,message):
    if not condition:raise ValueError(message)


def _safe(path):
    _require('..' not in path.parts,'parent traversal is not allowed')
    _require(not any(p.is_symlink() for p in (path,*path.parents)),'symlink path is not allowed')


def _safe_tree(path):
    _safe(path)
    _require(path.is_dir(),'extraction must be a directory')
    for child in path.rglob('*'):
        _require(not child.is_symlink(),'symlink extraction member is not allowed')
        _require(child.is_dir() or child.is_file(),'nonregular extraction member is not allowed')


def prune_verified_extracts(evidence_root,keep=2):
    """Keep at least two newest verified files/ trees, ordered by proof mtime/name."""
    _require(type(keep) is int and keep>=2,'keep must preserve at least two verified extracts')
    root=Path(evidence_root).absolute();_safe(root)
    checkpoints=root/'checkpoints';_safe(checkpoints)
    if not checkpoints.exists():return []
    _require(checkpoints.is_dir(),'checkpoints must be a directory')
    candidates=[]
    for snapshot in sorted(checkpoints.iterdir()):
        if not re.fullmatch(r'[0-9a-f]{32}',snapshot.name):continue
        _safe(snapshot)
        if not snapshot.is_dir():continue
        files=snapshot/'files';_safe(files)
        if not files.exists():continue
        proof_paths=[snapshot/name for name in ('checkpoint.tar.xz','receipt.json','pins.json','verification.json')]
        for path in proof_paths:_safe(path)
        if not all(path.is_file() for path in proof_paths):continue
        archive,receipt_path,pins_path,verified_path=proof_paths
        try:
            verified=json.loads(verified_path.read_bytes());receipt=json.loads(receipt_path.read_bytes());pins=json.loads(pins_path.read_bytes())
        except (ValueError,UnicodeDecodeError):continue
        if not isinstance(verified,dict) or verified.get('status') not in {'checkpoint_verified','terminal_backup_verified'}:continue
        _require(isinstance(receipt,dict) and isinstance(pins,dict),'invalid verified proof metadata')
        _require(verified.get('snapshot_id')==receipt.get('snapshot_id')==snapshot.name,'snapshot proof differs')
        study=verified.get('study_id');_require(isinstance(study,str) and re.fullmatch(r'[0-9a-f]{64}',study) and receipt.get('study_id')==study,'study proof differs')
        count=verified.get('completed_cases');_require(type(count) is int and 0<=count<=1000 and receipt.get('completed_cases')==count and verified.get('total_cases')==receipt.get('total_cases')==1000,'count proof differs')
        size=verified.get('archive_bytes');checksum=verified.get('archive_sha256')
        _require(type(size) is int and size>0 and archive.stat().st_size==size==receipt.get('bytes')==pins.get('bytes'),'archive size proof differs')
        _require(isinstance(checksum,str) and re.fullmatch(r'[0-9a-f]{64}',checksum) and checksum==receipt.get('sha256')==pins.get('sha256'),'archive hash proof differs')
        _safe_tree(files)
        candidates.append((verified_path.stat().st_mtime_ns,snapshot.name,files,archive,checksum))
    targets=sorted(candidates)[:-keep]
    # Check every target before any mutation; rehash only extracts about to be pruned.
    for _,_,files,archive,checksum in targets:
        _safe_tree(files);_safe(archive)
        with archive.open('rb') as stream:_require(hashlib.file_digest(stream,'sha256').hexdigest()==checksum,'archive bytes changed after verification')
    for _,_,files,_,_ in targets:
        _safe(files);shutil.rmtree(files)
    return [name for _,name,_,_,_ in targets]
