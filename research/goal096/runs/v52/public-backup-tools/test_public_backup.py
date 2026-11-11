"""Offline guard regressions; no remote process, model, credentials or labels."""
from pathlib import Path
from io import BytesIO
import ast,hashlib,importlib.util,json,tarfile
import pytest
HERE=Path(__file__).resolve().parent

def core():
    assert (HERE/'core.py').is_file(), 'public backup implementation missing'
    s=importlib.util.spec_from_file_location('public_backup_test_core',HERE/'core.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def test_commit_prefix_discards_only_uncommitted_last_row():
    c=core();assert c.complete_prefix(b'{"a":1}\n{"partial":')==(b'{"a":1}\n',11)
    with pytest.raises(ValueError):c.rows(b'{bad}\n')

def test_actual_manifest_and_questions_validate_without_invented_train_fields():
    c=core();pins=c.make_identity();q=c.official_questions(c.ROOT/'data/public_test/questions.jsonl',c.load_guards(HERE.parent/'public-tools/train_guard.py'))
    assert pins['pid']==46925 and pins['start_ticks']==3745098 and len(q)==1000
    assert pins['run_id']=='76df6424fa8a845d669a971abf727507de324e1b80527cca82a664b2345b9535'
    assert not set(pins['metadata'].values()) & set(pins['protected_paths'])
    payload={n:c.bounded_read(c.LOCAL_METADATA[n]) for n in c.META};payload['records.run.json']=c.bounded_read(HERE.parent/'public-native/initial-records.run.json');payload['frozen-artifacts.before.json']=c.bounded_read(HERE.parent/'public-native/initial-frozen-artifacts.before.json');payload.update({'records.jsonl':b'','attempt-records.jsonl':b''})
    ordered,_=c.validate(payload,pins,q,c.load_guards(HERE.parent/'public-tools/train_guard.py'),False);assert ordered==[]
    payload['metrics.json']=b'{}'
    with pytest.raises(ValueError,match='early_scored_artifact'):c.validate(payload,pins,q,c.load_guards(HERE.parent/'public-tools/train_guard.py'),False)

def test_foreign_manifest_and_denominator_rejected():
    c=core();pins=c.make_identity();q=c.official_questions(c.ROOT/'data/public_test/questions.jsonl',c.load_guards(HERE.parent/'public-tools/train_guard.py'));pins['expected_questions']=999
    with pytest.raises(ValueError):c.validate({},pins,q,c.load_guards(HERE.parent/'public-tools/train_guard.py'),False)

def test_bounded_reader_rejects_links_and_oversize(tmp_path):
    c=core();p=tmp_path/'file';p.write_bytes(b'1234');link=tmp_path/'link';link.symlink_to(p)
    with pytest.raises(ValueError):c.bounded_read(link)
    with pytest.raises(ValueError):c.bounded_read(p,3)

def test_process_identity_reuse_is_rejected():
    c=core();import os
    with pytest.raises(ValueError,match='process_identity_reused'):c.observe_process({'pid':os.getpid(),'pgid':-1,'start_ticks':-1,'argv':[]})

def test_archive_parent_traversal_rejected_before_extraction(tmp_path):
    c=core();p=tmp_path/'bad.tar.xz'
    with tarfile.open(p,'w:xz') as t:
        m=tarfile.TarInfo('../bad');m.size=1;t.addfile(m,BytesIO(b'x'))
    b=p.read_bytes();r={'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
    with pytest.raises(ValueError,match='safe_archive_member'):c.verify_archive(p,r,tmp_path/'files',c.make_identity(),[],None)
    assert not (tmp_path/'files').exists()

@pytest.mark.parametrize('mutation',['run_id','question_hash','gold','terminal_replacement'])
def test_tampered_or_reference_contaminated_journal_rejected(mutation):
    c=core();g=c.load_guards(HERE.parent/'public-tools/train_guard.py');q=c.official_questions(c.ROOT/'data/public_test/questions.jsonl',g);pins=c.make_identity()
    payload={n:c.bounded_read(c.LOCAL_METADATA[n]) for n in c.META};payload['records.run.json']=c.bounded_read(HERE.parent/'public-native/initial-records.run.json');payload['frozen-artifacts.before.json']=c.bounded_read(HERE.parent/'public-native/initial-frozen-artifacts.before.json')
    record={**q[0],'run_id':pins['run_id'],'data_version':'8:36','question_hash':g.digest(q[0]),'status':'abstain','prediction':None}
    clean=(json.dumps(record,ensure_ascii=False)+'\n').encode();payload.update({'attempt-records.jsonl':clean,'records.jsonl':clean})
    assert len(c.validate(payload,pins,q,g,False)[0])==1
    if mutation=='terminal_replacement':payload['attempt-records.jsonl']+=clean
    else:
        record[mutation]=('0'*64 if mutation in {'run_id','question_hash'} else 'prohibited')
        payload['attempt-records.jsonl']=(json.dumps(record,ensure_ascii=False)+'\n').encode()
    with pytest.raises((ValueError,RuntimeError)):c.validate(payload,pins,q,g,False)

def test_frame_rejects_out_of_population_and_duplicate_receipts():
    c=core();s=importlib.util.spec_from_file_location('public_backup_test_watch',HERE/'watch.py');w=importlib.util.module_from_spec(s);s.loader.exec_module(w);pins=c.make_identity()
    frame={'snapshot_id':'a'*32,'sha256':'b'*64,'study_id':pins['run_id'],'total_cases':1000,'pins_sha256':c.sha(c.canonical(pins)),'completed_cases':1001,'bytes':1}
    output='PUBLIC1000_CHECKPOINT='+json.dumps(frame)
    with pytest.raises(ValueError):w.parse_frame(output,pins,c)
    frame['completed_cases']=1000;output='PUBLIC1000_CHECKPOINT='+json.dumps(frame)
    assert w.parse_frame(output,pins,c)['completed_cases']==1000
    with pytest.raises(ValueError):w.parse_frame(output+'\n'+output,pins,c)
