"""Wholly fictional cache metadata; no actual tables, questions or models."""
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
import weakref

import pytest

from src.plan import source_inspection as api

Q=dict(id='fictional-meta-q',business_id='fictional-meta',question='Doanh thu của "Ống thiếc" tháng trước?',as_of_date='2048-02-01')
ORIGIN=dict(sample_index=0,attempt_index=0,stage='execute',candidate_sha256='a'*64)
RAW_LIMIT=256*1024
SEM_LIMIT=16*1024*1024


def sha(raw):return hashlib.sha256(raw).hexdigest()


def context(tmp_path,large=True):
    split=tmp_path/'split';root=split/'data'/Q['business_id'];root.mkdir(parents=True)
    (root/'README.md').write_text('# Fictional\n## File\n- `Notes.txt`\n')
    (root/'Notes.txt').write_text('Ống thiếc: ghi chú hoàn toàn giả định.\n')
    calendar=split/'calendar.csv';calendar.write_bytes(b'fictional calendar')
    fp=[8]+[[p.name,p.stat().st_size,sha(p.read_bytes())] for p in sorted(root.iterdir())]
    fp.append(['calendar.csv',calendar.stat().st_size,sha(calendar.read_bytes())])
    cache=tmp_path/'cache';cache.mkdir();meta=cache/(Q['business_id']+'.meta.json');sem=cache/(Q['business_id']+'.semantic.json')
    meta.write_text(json.dumps(dict(business_id=Q['business_id'],fingerprint=fp,tables=[])))
    value=dict(biz=Q['business_id'],status='ok',version=38,fingerprint=fp,profile={'bulk':'fictional'*(40000 if large else 1)})
    sem.write_text(json.dumps(value))
    state=api.QuestionInspection(Q,business_root=root,db_meta_path=meta,semantic_meta_path=sem)
    return SimpleNamespace(root=root,meta=meta,sem=sem,state=state,value=value)


def collect(ctx):return ctx.state.collect(Q,deterministic_intent={},origin=ORIGIN)


def padded(path,size):
    raw=path.read_bytes();assert len(raw)<=size;path.write_bytes(raw+b' '*(size-len(raw)))


def test_large_valid_semantic_metadata_has_exact_separate_read_counters(tmp_path):
    ctx=context(tmp_path);assert RAW_LIMIT<ctx.sem.stat().st_size<SEM_LIMIT
    assert collect(ctx) is not None
    report=ctx.state.report
    assert report['metadata_files_read']==2 and report['metadata_read_operations']==4
    assert report['metadata_bytes_read']==2*(ctx.meta.stat().st_size+ctx.sem.stat().st_size)
    assert report['source_bytes_read']==2*sum(p.stat().st_size for p in ctx.root.iterdir())


def test_exact_semantic_cap_is_supported(tmp_path):
    ctx=context(tmp_path,False);padded(ctx.sem,SEM_LIMIT)
    assert collect(ctx) is not None
    assert ctx.state.report['metadata_bytes_read']==2*(ctx.meta.stat().st_size+SEM_LIMIT)


def test_semantic_cap_plus_one_refuses_before_semantic_open(tmp_path,monkeypatch):
    ctx=context(tmp_path,False);padded(ctx.sem,SEM_LIMIT+1);original=os.open
    def checked(path,flags,*a,**kw):
        assert str(path)!=ctx.sem.name,'oversize metadata reached open'
        return original(path,flags,*a,**kw)
    monkeypatch.setattr(os,'open',checked)
    assert collect(ctx) is None
    report=ctx.state.report
    assert report['reason']=='unsupported_limit' and report['metadata_read_operations']==1
    assert report['metadata_bytes_read']==ctx.meta.stat().st_size and report['source_bytes_read']==0


@pytest.mark.parametrize('over',[False,True])
def test_raw_metadata_keeps_its_original_cap(tmp_path,over):
    ctx=context(tmp_path,False);padded(ctx.meta,RAW_LIMIT+int(over))
    assert (collect(ctx) is None)==over
    report=ctx.state.report
    if over:
        assert report['reason']=='unsupported_limit' and report['metadata_read_operations']==report['metadata_bytes_read']==0
    else:assert report['metadata_bytes_read']==2*(RAW_LIMIT+ctx.sem.stat().st_size)


def test_malformed_large_ignored_bulk_is_still_fully_validated(tmp_path):
    ctx=context(tmp_path);raw=ctx.sem.read_bytes();assert raw.endswith(b'}');ctx.sem.write_bytes(raw[:-1])
    assert collect(ctx) is None
    report=ctx.state.report
    assert report['status']=='refused' and report['metadata_read_operations']==2
    assert report['metadata_bytes_read']==ctx.meta.stat().st_size+ctx.sem.stat().st_size and report['source_bytes_read']==0


def test_projected_fingerprint_mismatch_still_refuses(tmp_path):
    ctx=context(tmp_path);ctx.value['fingerprint'][1][2]='0'*64;ctx.sem.write_text(json.dumps(ctx.value))
    assert collect(ctx) is None
    assert ctx.state.report['reason']=='inventory_mismatch'


def test_ignored_bulk_mutation_between_reads_refuses(tmp_path,monkeypatch):
    ctx=context(tmp_path);original=os.stat;checks=[];before=ctx.sem.stat()
    def changing(path,*a,**kw):
        if str(path)==ctx.sem.name:
            checks.append(True)
            if len(checks)==2:
                raw=ctx.sem.read_bytes();changed=raw.replace(b'"bulk": "fictional',b'"bulk": "changedxx',1)
                assert changed!=raw and len(changed)==len(raw);ctx.sem.write_bytes(changed)
                os.utime(ctx.sem,ns=(before.st_atime_ns,before.st_mtime_ns))
        return original(path,*a,**kw)
    monkeypatch.setattr(os,'stat',changing)
    assert collect(ctx) is None and ctx.state.report['reason']=='fingerprint_mismatch'
    assert len(checks)==2 and ctx.state.report['metadata_read_operations']==4


def test_semantic_bulk_is_released_before_sources_and_not_reparsed(tmp_path,monkeypatch):
    ctx=context(tmp_path,False);loads=json.loads;opening=os.open;bulk_refs=[];parses=[]
    class Bulk(dict):pass
    def decoding(raw,*a,**kw):
        value=loads(raw,*a,**kw)
        if isinstance(value,dict) and value.get('biz')==Q['business_id'] and 'profile' in value:
            parses.append(True);bulk=Bulk(value['profile']);bulk_refs.append(weakref.ref(bulk));value['profile']=bulk
        return value
    def checked(path,flags,*a,**kw):
        if str(path)=='README.md':assert bulk_refs and all(ref() is None for ref in bulk_refs),'bulk metadata retained during source scan'
        return opening(path,flags,*a,**kw)
    monkeypatch.setattr(json,'loads',decoding);monkeypatch.setattr(os,'open',checked)
    assert collect(ctx) is not None and len(parses)==1
    assert ctx.state.report['metadata_read_operations']==4


def test_one_question_allowance_does_not_repeat_metadata_reads(tmp_path):
    ctx=context(tmp_path);assert collect(ctx) is not None;before=ctx.state.report
    assert collect(ctx) is None and ctx.state.report==before
