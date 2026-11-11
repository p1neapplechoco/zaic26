import importlib.util
from io import BytesIO
import json
from pathlib import Path
import tarfile

import pytest


@pytest.fixture(scope='module')
def core():
    path=Path(__file__).with_name('core.py')
    assert path.exists(), 'checkpoint snapshot core is missing'
    spec=importlib.util.spec_from_file_location('checkpoint_backup_core',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def test_checkpoint_payload_allowlist_rejects_paths_and_base_weights(core):
    assert core.allowed_checkpoint_name('adapter/adapter_model.safetensors')
    for value in ['../state.pt','/state.pt','adapter/../../state.pt','model.safetensors','adapter/.env']:
        assert not core.allowed_checkpoint_name(value)


def test_completed_group_path_must_be_bound_to_training_root(core,tmp_path):
    root=tmp_path/'training';root.mkdir()
    assert core.group_path(root,{'checkpoint':str(root/'group-0003'),'next_group':3})==root/'group-0003'
    with pytest.raises(ValueError):
        core.group_path(root,{'checkpoint':str(tmp_path/'foreign/group-0003'),'next_group':3})


@pytest.fixture
def sealed(core,tmp_path):
    import torch
    encode=lambda x:core.canonical(x)+b'\n'
    ids=[f'teacher-{i}' for i in range(153)]
    control={'source_freeze_sha256':'source','dataset_manifest_sha256':'dataset'}
    native={'status':'native_context_export_verified','dataset_manifest_sha256':'dataset'}
    identity={'source_freeze_sha256':'source','dataset_manifest_sha256':'dataset'}
    launch={'pid':1,'pgid':1,'start_ticks':1,'argv':['worker','--train']}
    pre={'status':'gpu_preflight_verified','optimizer_steps':0,'identity':identity,'experiment_id':core.sha(core.canonical(identity))}
    pins={'root':str(tmp_path/'train'),'launch':launch,'identity':identity,'train_teacher_ids':ids,
          'launch_sha256':core.sha(encode(launch)),'controls_sha256':core.sha(encode(control)),
          'preflight_sha256':core.sha(encode(pre)),'native_sha256':core.sha(encode(native))}
    expected=core.expected_prefix(ids,1)
    state={'next_group':1,'completed_teacher_ids':expected,'history':[{'group':1,'size':8,'seed':20261111,'mean_loss':.5}],
           'optimizer':{'state':{},'param_groups':[]},'rng':{'python':None,'numpy':None,'torch':torch.zeros(2,dtype=torch.uint8),'cuda':[]}}
    stream=BytesIO();torch.save(state,stream)
    adapter_files={'adapter_config.json':b'{}','adapter_model.safetensors':b'adapter'}
    adapter={'identity':identity,'metrics':{'completed_groups':1},'files':{n:core.sha(b) for n,b in adapter_files.items()}}
    checkpoint_payload={'state.pt':stream.getvalue(),'adapter/adapter_identity.json':encode(adapter),
                        **{'adapter/'+n:b for n,b in adapter_files.items()}}
    checkpoint={'identity':identity,'next_group':1,'files':{n:core.sha(b) for n,b in checkpoint_payload.items()}}
    payload={'launch.json':encode(launch),'START.json':encode({'mode':'train','identity':identity,'experiment_id':core.sha(core.canonical(identity))}),
             'controls.json':encode(control),'preflight.json':encode(pre),'native-summary.json':encode(native),
             'latest.json':encode({'checkpoint':str(Path(pins['root'])/'training/group-0001'),'next_group':1,'checkpoint_sha256':core.sha(encode(checkpoint))}),
             'training-prefix.json':encode({'completed_groups':1,'completed_teacher_ids':expected,'completed_teacher_ids_sha256':core.sha(core.canonical(expected)),
                  'dataset_manifest_sha256':'dataset','seed':20261111,'accumulation':8}),
             'checkpoint/checkpoint.json':encode(checkpoint),**{'checkpoint/'+n:b for n,b in checkpoint_payload.items()}}
    return pins,payload,state


def archive(core,tmp_path,pins,payload,extra=None):
    manifest={'snapshot_id':'a'*32,'experiment_id':core.sha(core.canonical(pins['identity'])),
        'completed_updates':1,'total_updates':20,'terminal_complete':False,'pins_sha256':core.sha(core.canonical(pins)),
        'identity':pins['identity'],'files':{n:{'bytes':len(b),'sha256':core.sha(b)} for n,b in payload.items()}}
    path=tmp_path/'snapshot.tar.xz'
    with tarfile.open(path,'w:xz') as tar:
        for name,data in {**payload,'manifest.json':core.canonical(manifest),**(extra or {})}.items():
            member=tarfile.TarInfo(name);member.size=len(data);tar.addfile(member,BytesIO(data))
    receipt={k:manifest[k] for k in ('snapshot_id','experiment_id','completed_updates','total_updates','terminal_complete','pins_sha256')}
    receipt.update(bytes=path.stat().st_size,sha256=core.sha(path.read_bytes()))
    return path,receipt


def test_verified_archive_checks_CPU_state_prefix_before_extract(core,tmp_path,sealed):
    pins,payload,_=sealed
    path,receipt=archive(core,tmp_path,pins,payload)
    result=core.verify_archive(path,receipt,tmp_path/'fresh',pins)
    assert result['CPU_state_prefix_verified'] and result['completed_updates']==1
    assert not result['model_or_pretrained_weights_loaded'] and not result['GPU_used']


@pytest.mark.parametrize('fault',['path','foreign','torn','corrupt'])
def test_bad_archive_is_rejected_before_any_extraction(core,tmp_path,sealed,fault):
    pins,payload,_=sealed
    extra=None
    if fault=='path':extra={'../escape':b'bad'}
    if fault=='foreign':
        d=json.loads(payload['checkpoint/checkpoint.json']);d['identity']={'foreign':True};payload['checkpoint/checkpoint.json']=core.canonical(d)
    if fault=='torn':
        d=json.loads(payload['latest.json']);d['next_group']=2;payload['latest.json']=core.canonical(d)
    if fault=='corrupt':payload['checkpoint/state.pt']+=b'bad'
    path,receipt=archive(core,tmp_path,pins,payload,extra)
    with pytest.raises(ValueError):core.verify_archive(path,receipt,tmp_path/'fresh',pins)
    assert not (tmp_path/'fresh').exists()


def test_semantically_wrong_state_prefix_is_rejected_even_with_coherent_checksums(core,tmp_path,sealed):
    import torch
    pins,payload,state=sealed
    state['completed_teacher_ids'][0]='foreign-teacher'
    stream=BytesIO();torch.save(state,stream);payload['checkpoint/state.pt']=stream.getvalue()
    cp=json.loads(payload['checkpoint/checkpoint.json']);cp['files']['state.pt']=core.sha(stream.getvalue())
    payload['checkpoint/checkpoint.json']=core.canonical(cp)
    latest=json.loads(payload['latest.json']);latest['checkpoint_sha256']=core.sha(payload['checkpoint/checkpoint.json']);payload['latest.json']=core.canonical(latest)
    path,receipt=archive(core,tmp_path,pins,payload)
    with pytest.raises(ValueError,match='CPU_state_training_prefix'):
        core.verify_archive(path,receipt,tmp_path/'fresh',pins)
    assert not (tmp_path/'fresh').exists()
