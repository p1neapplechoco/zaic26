import hashlib
import importlib.util
import json
import os
from pathlib import Path
import pytest

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('public_retention',HERE/'retention.py')
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)

def write(path,value):path.write_text(json.dumps(value))
def verified(root,n,mtime=None):
 s=root/'checkpoints'/f'{n:032x}';s.mkdir(parents=True);(s/'files').mkdir();(s/'files'/'records.jsonl').write_text('fictional\n')
 data=f'compressed-fictional-{n}'.encode();(s/'checkpoint.tar.xz').write_bytes(data);h=hashlib.sha256(data).hexdigest()
 receipt={'snapshot_id':s.name,'study_id':'a'*64,'completed_cases':n,'total_cases':1000,'bytes':len(data),'sha256':h}
 write(s/'receipt.json',receipt);write(s/'pins.json',{'bytes':len(data),'sha256':h,'relative_url':'./@file/example.xz'})
 write(s/'verification.json',{'status':'checkpoint_verified','snapshot_id':s.name,'study_id':'a'*64,'completed_cases':n,'total_cases':1000,'terminal_complete':False,'process_exited':False,'archive_sha256':h,'archive_bytes':len(data),'verified_unix':float(n)})
 os.utime(s/'verification.json',ns=(mtime or n,mtime or n));return s

def proofs(root):
 return {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*') if p.is_file() and 'files' not in p.relative_to(root).parts}

def test_four_verified_keep_two_extracts_all_archives_and_proofs(tmp_path):
 snaps=[verified(tmp_path,n) for n in range(1,5)];before=proofs(tmp_path)
 assert r.prune_verified_extracts(tmp_path)==[s.name for s in snaps[:2]]
 assert [(s/'files').exists() for s in snaps]==[False,False,True,True]
 assert proofs(tmp_path)==before
 assert r.prune_verified_extracts(tmp_path)==[]

def test_pending_and_invalid_status_are_untouched(tmp_path):
 snaps=[verified(tmp_path,n) for n in range(1,5)]
 (snaps[0]/'verification.json').unlink();v=json.loads((snaps[1]/'verification.json').read_text());v['status']='pending';write(snaps[1]/'verification.json',v)
 assert r.prune_verified_extracts(tmp_path)==[]
 assert all((s/'files').exists() for s in snaps)

def test_equal_mtime_ties_use_snapshot_name(tmp_path):
 snaps=[verified(tmp_path,n,100) for n in range(1,5)]
 assert r.prune_verified_extracts(tmp_path)==[s.name for s in snaps[:2]]

@pytest.mark.parametrize('place',['root','checkpoints','snapshot','files','nested_file','nested_dir','proof'])
def test_unsafe_symlink_refuses_before_any_pruning(tmp_path,place):
 root=tmp_path/'root';root.mkdir();snaps=[verified(root,n) for n in range(1,5)];external=tmp_path/'external';external.mkdir();(external/'keep').write_text('precious')
 if place=='root':
  link=tmp_path/'link';link.symlink_to(root,target_is_directory=True);target=link
 elif place=='checkpoints':
  actual=root/'checkpoints';actual.rename(root/'moved');actual.symlink_to(root/'moved',target_is_directory=True);target=root
 elif place=='snapshot':
  old=snaps[0];old.rename(root/'moved');old.symlink_to(root/'moved',target_is_directory=True);target=root
 elif place=='files':
  (snaps[0]/'files').rename(snaps[0]/'oldfiles');(snaps[0]/'files').symlink_to(external,target_is_directory=True);target=root
 elif place=='nested_file':(snaps[0]/'files'/'bad').symlink_to(external/'keep');target=root
 elif place=='nested_dir':(snaps[0]/'files'/'bad').symlink_to(external,target_is_directory=True);target=root
 else:
  old=snaps[0]/'verification.json';old.rename(snaps[0]/'proof-real');old.symlink_to(snaps[0]/'proof-real');target=root
 with pytest.raises(ValueError):r.prune_verified_extracts(target)
 assert (external/'keep').read_text()=='precious'
 assert (snaps[1]/'files').exists()

@pytest.mark.parametrize('corruption',['archive','receipt','pins','verification'])
def test_verified_proof_mismatch_prevents_deletion(tmp_path,corruption):
 snaps=[verified(tmp_path,n) for n in range(1,5)];s=snaps[0]
 if corruption=='archive':(s/'checkpoint.tar.xz').write_bytes(b'bad')
 else:
  path=s/({'receipt':'receipt.json','pins':'pins.json','verification':'verification.json'}[corruption]);x=json.loads(path.read_text());x['sha256' if corruption!='verification' else 'archive_sha256']='b'*64;write(path,x);os.utime(s/'verification.json',ns=(1,1))
 with pytest.raises(ValueError):r.prune_verified_extracts(tmp_path)
 assert all((s/'files').exists() for s in snaps)

@pytest.mark.parametrize('keep',[0,1,True,-2])
def test_keep_cannot_weaken_two_extract_policy(tmp_path,keep):
 with pytest.raises(ValueError):r.prune_verified_extracts(tmp_path,keep)

def test_non_uuid_and_lexical_parent_path_not_pruned(tmp_path):
 root=tmp_path/'root';root.mkdir();snaps=[verified(root,n) for n in range(1,4)];pending=root/'checkpoints'/'pending';(pending/'files').mkdir(parents=True);(pending/'files'/'keep').write_text('keep')
 assert r.prune_verified_extracts(root)==[snaps[0].name]
 assert (pending/'files'/'keep').read_text()=='keep'
 with pytest.raises(ValueError):r.prune_verified_extracts(root/'child'/'..')

def test_same_size_archive_corruption_rejects_whole_prune_batch(tmp_path):
 snaps=[verified(tmp_path,n) for n in range(1,5)]
 archive=snaps[1]/'checkpoint.tar.xz';data=archive.read_bytes();archive.write_bytes(b'X'+data[1:])
 with pytest.raises(ValueError,match='archive bytes changed'):r.prune_verified_extracts(tmp_path)
 assert all((s/'files').exists() for s in snaps)
