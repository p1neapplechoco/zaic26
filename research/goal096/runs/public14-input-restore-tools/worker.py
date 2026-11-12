"""Restore exact PUBLIC14 raw inputs; questions stay opaque and existing roots survive."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import types
import urllib.request
import uuid
import zipfile

HERE=Path(__file__).resolve().parent
CONTROL=Path('/marimo/goal096-public14-input-restore-v1')
TARGET=Path('/marimo/zaic26-v6/data/public_test')
WORK=Path('/marimo/goal096-v56-public14-cold-v1')
SOURCE=Path('/marimo/zaic26-v56-grounding/research/v56-goal/source-freeze.json')
URL='https://dl-challenge.zalo.ai/2026/datamate_dkewxftdzo/public_test.zip'
ARCHIVE_SHA='46fb50f926ed1510b9f099a53918f45e304b256680452c93e74401b4a5442c52'
ARCHIVE_BYTES=64149714
FREEZE_SHA='15e676f2697cb236c25a3fd29ac5384f0d2f123d2211cb43f75d88e9aac896dd'
CANON_SHA='0842cfe8aa22d62976ffcbd3d97b81a3b8306b8a840489fbfa4589abcfb7d89b'
PREP_SHA='92b8449c007ce425e62c760e3b7a9440b44fa27b64407116ba9a1f5dbd841cc0'
SOURCE_SHA='20d5393ae6f9fc8fa2b61f770abecd043dda36edf44a48e4ebeee2b217f26f8c'
QUESTION_SHA='b33ae585ed5d4acdacbd6a2873d442e3a5673a8238b6e932827f40c48c158832'

def require(value,message):
 if not value:raise ValueError(message)
def sha(path):
 with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def matches(root,expected):
 if not root.is_dir() or root.is_symlink():return False
 paths=list(root.rglob('*'))
 if any(p.is_symlink() for p in paths):return False
 actual={p.relative_to(root).as_posix() for p in paths if p.is_file()}
 return actual==set(expected) and all(sha(root/name)==pin for name,pin in expected.items())
def publish(stage,target,expected):
 require(matches(stage,expected),'staged raw inventory and payload hashes')
 require(not target.parent.is_symlink() and all(not p.is_symlink() for p in target.parent.parents),'regular destination ancestors')
 saved=None
 if target.exists() or target.is_symlink():
  saved=target.with_name(target.name+'.preserved-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8])
  require(not saved.exists() and not saved.is_symlink(),'fresh preservation name');target.rename(saved)
 stage.rename(target);require(matches(target,expected),'published exact raw inputs');return str(saved) if saved else None

def main(archive_input=None):
 require(not CONTROL.exists() and not CONTROL.is_symlink(),'fresh restore control root')
 require(all(not p.is_symlink() for p in TARGET.parents),'destination ancestors must be regular')
 require(sha(HERE/'raw-input-freeze.json')==FREEZE_SHA and sha(HERE/'canonicalize_zip.py')==CANON_SHA and sha(HERE/'PREPARATION.json')==PREP_SHA,'exact restore helper/manifests')
 expected=json.loads((HERE/'raw-input-freeze.json').read_bytes())['public_test'];prep=json.loads((HERE/'PREPARATION.json').read_bytes())
 require(len(expected)==97 and expected['questions.jsonl']==QUESTION_SHA and prep['raw_inputs_sha256']==expected and len(prep['prepared_files'])==56 and len(prep['businesses'])==14,'PUBLIC14/raw97/cache56 identity')
 require(sha(WORK/'PREPARATION.json')==PREP_SHA and sha(SOURCE)==SOURCE_SHA,'restored V56 cache/source receipt')
 guarded={SOURCE:SOURCE_SHA,WORK/'PREPARATION.json':PREP_SHA,HERE/'raw-input-freeze.json':FREEZE_SHA,HERE/'canonicalize_zip.py':CANON_SHA,HERE/'PREPARATION.json':PREP_SHA,Path(__file__):sha(__file__)}
 frozen=json.loads(SOURCE.read_bytes());require(len(frozen)==232 and sum(name.startswith('src/') for name in frozen)==59,'complete frozen20d source manifest')
 guarded.update({SOURCE.parents[2]/name:pin for name,pin in frozen.items()})
 guarded.update({WORK/name:pin for name,pin in prep['prepared_files'].items()})
 require(all(sha(path)==pin for path,pin in guarded.items()),'unchanged prepared/source/tool bytes')
 CONTROL.mkdir();report=dict(status='RUNNING_RAW_RESTORE_ONLY',source_freeze_sha256=SOURCE_SHA,preparation_sha256=PREP_SHA,question_payloads_decoded=0,reference_files_opened=0,model_calls=0,preparation_calls=0,inference_calls=0,training_steps=0)
 try:
  existing_complete=matches(TARGET,expected);preserved=None;canonical=None
  if not existing_complete:
   archive=Path(archive_input) if archive_input else CONTROL/'official-public.zip'
   if archive_input is None:
    count=0
    with urllib.request.urlopen(urllib.request.Request(URL,headers={'User-Agent':'zaic26-opaque-public-restore/1.0'}),timeout=30) as response,archive.open('xb') as stream:
     while block:=response.read(1024**2):
      count+=len(block);require(count<=160*1024**2,'bounded official ZIP');stream.write(block)
   require(archive.is_file() and not archive.is_symlink() and archive.stat().st_size==ARCHIVE_BYTES and sha(archive)==ARCHIVE_SHA,'exact official public ZIP')
   module=types.ModuleType('pinned_canonicalizer');module.__file__=str(HERE/'canonicalize_zip.py')
   exec(compile((HERE/'canonicalize_zip.py').read_bytes(),module.__file__,'exec'),module.__dict__)
   canonical=module.repack(archive,HERE/'raw-input-freeze.json','public_test',CONTROL/'public_test.canonical.zip',FREEZE_SHA)
   TARGET.parent.mkdir(parents=True,exist_ok=True);staging=TARGET.parent/('.public-test-stage-'+uuid.uuid4().hex);staging.mkdir()
   with zipfile.ZipFile(CONTROL/'public_test.canonical.zip') as zipped:
    require(len(zipped.infolist())==97,'canonical regular97 files')
    for member in zipped.infolist():
     require(not member.is_dir() and not Path(member.filename).is_absolute() and '..' not in Path(member.filename).parts,'safe canonical path')
     dest=staging/member.filename;dest.parent.mkdir(parents=True,exist_ok=True)
     with zipped.open(member) as src,dest.open('xb') as dst:
      while block:=src.read(1024**2):dst.write(block)
   preserved=publish(staging/'public_test',TARGET,expected);staging.rmdir()
  require(matches(TARGET,expected),'final PUBLIC14 raw identity')
  with (TARGET/'questions.jsonl').open('rb') as stream:question_lines=sum(1 for _ in stream)
  require(question_lines==1000,'opaque1000 line count')
  require(all(sha(path)==pin for path,pin in guarded.items()),'source/cache/tools changed during raw restoration')
  report.update(status='PASS_PUBLIC14_RAW97_OPAQUE1000_RESTORED_NO_INFERENCE',target=str(TARGET),existing_complete_reused_without_mutation=existing_complete,preserved_previous_root=preserved,raw_inputs_sha256=expected,raw_files=97,raw_source_files=96,business_files=94,businesses=prep['businesses'],question_lines_hashed_not_decoded=question_lines,questions_sha256=QUESTION_SHA,official_archive_sha256=ARCHIVE_SHA,official_archive_bytes=ARCHIVE_BYTES,canonicalization=canonical,prepared_files_verified=56,frozen_source_payloads_verified=232,guarded_source_cache_tool_files=len(guarded),guarded_before_after_unchanged=True)
 except BaseException as error:
  report.update(status='FAILED_CLOSED_PRESERVING_ARTIFACTS',error_type=type(error).__name__,error=str(error));raise
 finally:
  with (CONTROL/'RESTORE.json').open('x') as stream:json.dump(report,stream,indent=2);stream.write('\n')

if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--archive',type=Path);main(p.parse_args().archive)
