"""One fictional control for the new source/cold-cache/run identity boundary."""
import copy,json,types
from pathlib import Path
import pytest
HERE=Path(__file__).parent

def module(path,name):
    m=types.ModuleType(name);m.__file__=str(path)
    exec(compile(path.read_bytes(),str(path),'exec'),m.__dict__)
    return m

def test_v61_uses_fresh_reviewed_core_and_rejects_old_experiment(tmp_path):
    t=module(HERE/'terminal.py','new_terminal_identity')
    assert t.CORE_PIN=='5e46b25e260f53e7d603a3842fb5e8d21267157cbbcaca6cc27439a6e15f16c2'
    assert t.EXPERIMENT=='V61' and t.SOURCE=='348a56667a97d727a4df4a409350aa5e21ac2c1f8d3b338e8c5df10ebf2bce7d'
    assert t.RUN_ID=='ccde226cde769cab0cc0e178da335c0167c48e02401f4cfd2bb5b8325b3b753e'
    assert t.NATIVE_RUN=='/marimo/goal096-v61-public-v1/run-v1'
    assert t.SUPERVISOR=='d488a13fe306cb05447ea6d9bf7adb05fa2922af1621c67be7e5cf5250bc1f5e'
    c=t.load(t.CORE,t.CORE_PIN,'new_reviewed_core')
    helpers=module(HERE.parent/'v61-public-backup-tools/test_identity.py','new_core_fictional_fixture')
    pins,binding=helpers.fixture(c,tmp_path);c.configure(pins)
    assert c.PREPARATION=='b'*64 and c.SERVICE=='c'*64
    assert {'PREPARATION_DEPENDENCIES.json','MODEL_BEFORE_SERVICE.json'}<=c.META
    assert not {'PREPARATION_COMPATIBILITY.json','MODEL_AND_ADAPTER_BEFORE_SERVICE.json'}&c.META
    with pytest.raises(ValueError):c.configure({**pins,'source_experiment':'V60'})
    upload=dict(repo_id=t.REPO,repo_type='model',status='uploaded_and_download_verified',private=True,
                all_files_redownloaded_and_sha256_verified=True,revision='a'*40,
                prefix='experiments/goal096/fictional/'+t.RUN_ID,file_count=5,bytes=5,
                files={n:dict(bytes=1,sha256='a'*64) for n in t.NAMES})
    actual=dict(status='BOUND_V61_PUBLIC_TERMINAL',run_id=t.RUN_ID,revision='a'*40,prefix=upload['prefix'])
    t.upload_contract(upload,actual)
    with pytest.raises(ValueError):t.upload_contract(upload,{**actual,'status':'BOUND_V60_PUBLIC_TERMINAL'})
    with pytest.raises(ValueError):t.upload_contract(upload,{**actual,'run_id':'d'*64})
