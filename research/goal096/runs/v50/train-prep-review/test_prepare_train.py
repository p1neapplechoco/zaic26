"""Offline role/exposure and existing-restorer derivation controls."""
import importlib.util
import json
from pathlib import Path
import struct
import zipfile

import pytest


@pytest.fixture(scope='module')
def helper():
    p=Path(__file__).with_name('prepare_train.py')
    assert p.exists(),'TRAIN raw-only preparation helper is missing'
    s=importlib.util.spec_from_file_location('train_prep_review_tests',p)
    m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
    return m


def test_bank_membership_is_not_optimizer_training_or_actual_selection(helper):
    splits={'dev':['d'],'holdout':['h']}
    questions=[{'id':'a','business_id':'d','question':'same','as_of_date':'2052-01-01'},
               {'id':'b','business_id':'h','question':'same','as_of_date':'2052-01-01'},
               {'id':'c','business_id':'h','question':'different','as_of_date':'2052-01-01'}]
    bank=[{k:questions[0][k] for k in ('business_id','question','as_of_date')}]
    result=helper.exposure(questions,bank,splits)
    assert result['all']=={'questions':3,'exact_context':1,'exact_text':2,'other_business_exact_text_available':1}
    assert result['holdout']['exact_context']==0 and result['holdout']['exact_text']==1
    assert result['optimizer_updates']==0 and result['actual_selected_demonstrations_measured'] is False


def test_raw_manifest_projection_never_reads_QA_content(helper,tmp_path):
    data=tmp_path/'train';(data/'data/biz_101').mkdir(parents=True)
    for name,text in {'calendar.csv':'date\n','rulebook.md':'rules','data/biz_101/Sales.csv':'amount\n1\n'}.items():
        p=data/name;p.write_text(text)
    raw={n:helper.sha(data/n) for n in ('calendar.csv','rulebook.md','data/biz_101/Sales.csv')}
    raw.update({'questions.jsonl':'a'*64,'answers.jsonl':'b'*64})
    # QA files deliberately do not exist. A content/stat read would fail.
    result=helper.project_raw(data,raw,{'dev':['biz_101'],'holdout':[]})
    assert set(result['files'])==set(raw)-{'questions.jsonl','answers.jsonl'}
    assert result['QA_payloads_selected']==0 and result['business_roles']['DEV']==['biz_101']


def test_derived_existing_restorer_has_accurate_roles_and_archive_pin(helper):
    root=Path(__file__).resolve().parents[5]
    template=root/'research/goal096/finetuning/review/native-replay-prep/restore_dev_sources.py'
    derived=helper.derive_restorer(template)
    compile(derived,'restore_train_sources.py','exec')
    assert 'QA_or_holdout_payloads_opened' not in derived
    assert "'QA_payloads_opened': 0" in derived
    assert 'business_roles' in derived and "manifest['official_archive_sha256']" in derived


def test_restore_ignores_corrupt_QA_payload_and_preserves_raw_roles(helper,tmp_path):
    root=Path(__file__).resolve().parents[5]
    text=helper.derive_restorer(root/'research/goal096/finetuning/review/native-replay-prep/restore_dev_sources.py')
    module={'__name__':'derived_restore_CPU_fixture','__file__':str(tmp_path/'restore.py')}
    exec(compile(text,'restore.py','exec'),module)
    payload={'calendar.csv':b'date\n','rulebook.md':b'rules',
             'data/biz_101/Sales.csv':b'amount\n1\n','data/biz_130/Sales.csv':b'amount\n2\n'}
    archive=tmp_path/'fixture.zip'
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_STORED) as z:
        for n,data in payload.items():z.writestr('train/'+n,data)
        z.writestr('train/answers.jsonl',b'never parse this gold payload')
    with zipfile.ZipFile(archive) as z:info=z.getinfo('train/answers.jsonl')
    data=bytearray(archive.read_bytes());offset=info.header_offset+30+len(info.filename.encode())+len(info.extra);data[offset]^=1;archive.write_bytes(data)
    manifest={'format':1,'split':'train','businesses':['biz_101','biz_130'],
              'business_roles':{'DEV':['biz_101'],'HOLDOUT':['biz_130']},
              'official_archive_sha256':helper.sha(archive),
              'files':{n:{'bytes':len(value),'sha256':module['hashlib'].sha256(value).hexdigest()} for n,value in payload.items()}}
    path=tmp_path/'manifest.json';path.write_text(json.dumps(manifest))
    destination=tmp_path/'raw'
    receipt=module['restore'](archive,path,helper.sha(path),destination)
    assert receipt['QA_payloads_opened']==0 and 'QA_or_holdout_payloads_opened' not in receipt
    assert receipt['business_roles']==manifest['business_roles'] and receipt['source_files_verified']==4
    assert not (destination/'data/train/answers.jsonl').exists()


def test_derived_restorer_rejects_wrong_official_archive_pin_before_writes(helper,tmp_path):
    root=Path(__file__).resolve().parents[5]
    text=helper.derive_restorer(root/'research/goal096/finetuning/review/native-replay-prep/restore_dev_sources.py')
    module={'__name__':'derived_wrong_archive_CPU_fixture','__file__':str(tmp_path/'restore.py')};exec(compile(text,'restore.py','exec'),module)
    archive=tmp_path/'fixture.zip'
    with zipfile.ZipFile(archive,'w') as z:z.writestr('train/calendar.csv','date\n')
    manifest={'format':1,'split':'train','businesses':['biz_101'],'business_roles':{'DEV':['biz_101'],'HOLDOUT':[]},
              'official_archive_sha256':'0'*64,'files':{'calendar.csv':{'bytes':5,'sha256':'1'*64},'rulebook.md':{'bytes':5,'sha256':'2'*64}}}
    path=tmp_path/'manifest.json';path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError,match='official archive SHA'):
        module['restore'](archive,path,helper.sha(path),tmp_path/'raw')
    assert not (tmp_path/'raw').exists()
