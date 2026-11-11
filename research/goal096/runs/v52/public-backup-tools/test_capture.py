"""Offline capture transitions with synthetic answerless records; no reference reads."""
from pathlib import Path
import copy,importlib.util,json
import pytest
HERE=Path(__file__).resolve().parent

def load_core():
    spec=importlib.util.spec_from_file_location('public_capture_transition_test_core',HERE/'core.py')
    c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c);return c

@pytest.fixture
def case(tmp_path,monkeypatch):
    c=load_core();g=c.load_guards(HERE.parent/'public-tools/train_guard.py');pins=c.make_identity()
    questions=c.official_questions(c.ROOT/'data/public_test/questions.jsonl',g)
    original_read=c.bounded_read
    translated={pins['metadata'][name]:c.LOCAL_METADATA[name] for name in c.META}
    translated[pins['runner_path']]=HERE.parent/'public-tools/full_public.py'
    translated[pins['guard_path']]=HERE.parent/'public-tools/train_guard.py'
    def local_read(path,*args,**kwargs):
        return original_read(translated.get(str(path),path),*args,**kwargs)
    monkeypatch.setattr(c,'bounded_read',local_read)
    run=tmp_path/'run';run.mkdir();pins['run']=str(run);pins['snapshot_root']=str(tmp_path/'snapshots')
    (run/'records.run.json').write_bytes(original_read(HERE.parent/'public-native/initial-records.run.json'))
    before=original_read(HERE.parent/'public-native/initial-frozen-artifacts.before.json')
    (run/'frozen-artifacts.before.json').write_bytes(before)
    records=[{**q,'run_id':c.RUN_ID,'data_version':'8:36','question_hash':g.digest(q),'status':'semantic_abstention','prediction':None} for q in questions]
    def encoded(rows):return b''.join((json.dumps(row,ensure_ascii=False,allow_nan=False)+'\n').encode() for row in rows)
    journal=run/'attempt-records.jsonl';journal.write_bytes(encoded(records[:1])+b'{"unfinished":')
    before_obj=json.loads(before)
    def finish():
        body=encoded(records);journal.write_bytes(body);(run/'records.jsonl').write_bytes(body)
        submission=encoded([{'id':q['id'],'type':'abstain'} for q in questions]);(run/'submission.jsonl').write_bytes(submission)
        evaluation={'all':{'n':1000,'correct':0,'wrong':0,'abstain':1000,'PA':0},'scope':'all','reference_n':1000,'evaluated_n':1000}
        metrics={'run_id':c.RUN_ID,'n':1000,'expected_questions':1000,'strict_terminal_journal_verified':True,'inference_reference_blind':True,'all_terminal_noninfra':True,'frozen_artifacts_unchanged':True,'manifest_sha256':c.MANIFEST,'records_sha256':c.sha(body),'submission_sha256':c.sha(submission),'record_attempts':1000,'statuses':{'semantic_abstention':1000},'historical_infrastructure_records':0,'evaluation':evaluation}
        for name,value in [('metrics.json',metrics),('evaluation.json',evaluation),('evaluation-oracle-freeze.json',{'unchanged':True,'before':pins['protected_paths'],'after':pins['protected_paths']}),('frozen-artifacts.after.json',{'unchanged':True,**before_obj})]:
            (run/name).write_text(json.dumps(value)+'\n')
        # Deliberately invalid JSON proves this file is never decoded by the observer.
        (run/'per-question-evaluation.jsonl').write_bytes(b'opaque final evaluation receipt\n')
    def process(exited):return {'pid':46925,'pgid':46925,'start_ticks':3745098,'state':'absent' if exited else 'S','exited':exited}
    return c,g,pins,questions,run,records,finish,process

def test_exit_during_copy_resnapshots_complete_terminal_journal(case,monkeypatch,tmp_path):
    c,g,pins,q,run,records,finish,process=case;observations=[]
    def observed(_):
        observations.append(None)
        if len(observations)==1:return process(False)
        if len(observations)==2:finish()
        return process(True)
    monkeypatch.setattr(c,'observe_process',observed)
    receipt,blob=c.capture(pins,g)
    assert len(observations)==3
    assert receipt['completed_cases']==receipt['total_cases']==1000
    assert receipt['terminal_complete'] is True and receipt['process_exited'] is True
    result=c.verify_archive(Path(receipt['archive']),receipt,tmp_path/'verified',pins,q,g)
    assert result['status']=='terminal_backup_verified'
    assert (tmp_path/'verified/per-question-evaluation.jsonl').read_bytes()==b'opaque final evaluation receipt\n'
    assert len(c.rows((tmp_path/'verified/records.jsonl').read_bytes()))==1000

def test_live_capture_excludes_final_files_and_trims_only_last_uncommitted_row(case,monkeypatch,tmp_path):
    c,g,pins,q,run,records,finish,process=case
    # Existing scoring files cannot be included while the exact process is live.
    for name in c.TERMINAL:(run/name).write_bytes(b'do not read this while live')
    monkeypatch.setattr(c,'observe_process',lambda _:process(False))
    receipt,blob=c.capture(pins,g)
    assert receipt['completed_cases']==1 and receipt['total_cases']==1000
    assert receipt['terminal_complete'] is False and receipt['process_exited'] is False
    result=c.verify_archive(Path(receipt['archive']),receipt,tmp_path/'verified',pins,q,g)
    assert result['status']=='checkpoint_verified'
    assert not any((tmp_path/'verified'/name).exists() for name in c.TERMINAL)
    assert c.rows((tmp_path/'verified/records.jsonl').read_bytes())==records[:1]
    manifest=json.loads((tmp_path/'verified/manifest.json').read_bytes())
    assert manifest['trimmed_tail_bytes']==14


def test_exited_1000_without_all_final_files_remains_incomplete(case,monkeypatch,tmp_path):
    c,g,pins,q,run,records,finish,process=case;finish();(run/'evaluation.json').unlink()
    monkeypatch.setattr(c,'observe_process',lambda _:process(True))
    receipt,blob=c.capture(pins,g)
    assert receipt['completed_cases']==1000 and receipt['process_exited'] is True
    assert receipt['terminal_complete'] is False
    result=c.verify_archive(Path(receipt['archive']),receipt,tmp_path/'verified',pins,q,g)
    assert result['status']=='checkpoint_verified'
    assert not any((tmp_path/'verified'/name).exists() for name in c.TERMINAL)
