"""The reference audit preserves the94 frozen targets; it never creates labels."""
import importlib.util
from pathlib import Path

import pytest


@pytest.fixture(scope='module')
def replay():
    p=Path(__file__).with_name('reference_replay.py')
    assert p.exists(),'source-only replay helper missing'
    spec=importlib.util.spec_from_file_location('candidate_reference_replay_tests',p)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    return m


def fixture(replay):
    refs={f'fictional-{i}':{'type':'number','answer':i} for i in range(94)}
    targets=[{'teacher_id':tid,'split':'validation','plan':{'type':'number','measure':'revenue'},
              'cpu_status':'quarantined' if i==93 else 'accepted',
              'expected_execution_sha256':replay.digest(refs[tid])} for i,tid in enumerate(refs)]
    return targets,refs


def test_preserves_all94_including_quarantined_reference(replay):
    targets,refs=fixture(replay)
    assert replay.certified_population(targets,refs)==[t['teacher_id'] for t in targets]
    assert targets[-1]['cpu_status']=='quarantined'


@pytest.mark.parametrize('fault',['missing','duplicate','changed_reference','training_target'])
def test_no_missing_repaired_or_foreign_targets(replay,fault):
    targets,refs=fixture(replay)
    if fault=='missing':targets.pop()
    elif fault=='duplicate':targets[-1]=targets[0]
    elif fault=='changed_reference':refs[targets[-1]['teacher_id']]['answer']=999
    else:targets[-1]['split']='train'
    with pytest.raises(ValueError):replay.certified_population(targets,refs)
