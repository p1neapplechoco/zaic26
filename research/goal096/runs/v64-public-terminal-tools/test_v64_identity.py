"""One fictional control for the new source/cold-cache/run identity boundary."""
import copy,json,types
from pathlib import Path
import pytest
HERE=Path(__file__).parent

def module(path,name):
    m=types.ModuleType(name);m.__file__=str(path)
    exec(compile(path.read_bytes(),str(path),'exec'),m.__dict__)
    return m

def test_v64_uses_fresh_reviewed_core_and_rejects_old_experiment(tmp_path):
    t=module(HERE/'terminal.py','new_terminal_identity')
    assert t.CORE_PIN=='837304345776a88d82bcd42b0962e53f7ae3f3155269d887bf14bd2a8f8fa53e'
    assert t.EXPERIMENT=='V64' and t.SOURCE=='a9e4e7058f84a7966fd220a884fc7e6f11573eec2046754e3abd49cd6ee81ec5'
    assert t.RUN_ID=='9db2f8012ae9133fb39423a0d4a092be35aef98f90c1b88f00d83ec8a85835c5'
    assert t.NATIVE_RUN=='/marimo/goal096-v64-public-v1/run-v1'
    assert t.SUPERVISOR=='b45cf68a7d691664a9d34ef14d63e6f2d7b618fcf43d5a2a36c6a8b7435dd03a'
    c=t.load(t.CORE,t.CORE_PIN,'new_reviewed_core')
    helpers=module(HERE.parent/'v61-public-backup-tools/test_identity.py','new_core_fictional_fixture')
    pins,binding=helpers.fixture(c,tmp_path)
    pins['source_experiment']=binding['source_experiment']='V64'
    path=Path(pins['metadata']['BINDING.json']);path.write_text(json.dumps(binding))
    pins['immutable']['BINDING.json']=c.sha(path.read_bytes());c.configure(pins)
    assert c.PREPARATION=='b'*64 and c.SERVICE=='c'*64
    assert {'PREPARATION_DEPENDENCIES.json','MODEL_BEFORE_SERVICE.json'}<=c.META
    assert not {'PREPARATION_COMPATIBILITY.json','MODEL_AND_ADAPTER_BEFORE_SERVICE.json'}&c.META
    with pytest.raises(ValueError):c.configure({**pins,'source_experiment':'V62'})
    upload=dict(repo_id=t.REPO,repo_type='model',status='uploaded_and_download_verified',private=True,
                all_files_redownloaded_and_sha256_verified=True,revision='a'*40,
                prefix='experiments/goal096/fictional/'+t.RUN_ID,file_count=5,bytes=5,
                files={n:dict(bytes=1,sha256='a'*64) for n in t.NAMES})
    actual=dict(status='BOUND_V64_PUBLIC_TERMINAL',run_id=t.RUN_ID,revision='a'*40,prefix=upload['prefix'])
    t.upload_contract(upload,actual)
    with pytest.raises(ValueError):t.upload_contract(upload,{**actual,'status':'BOUND_V62_PUBLIC_TERMINAL'})
    with pytest.raises(ValueError):t.upload_contract(upload,{**actual,'run_id':'d'*64})
