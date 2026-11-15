"""The matched context changes only candidate lookup and binds its inputs."""
from copy import deepcopy
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

HERE = Path(__file__).resolve().parent


def load():
    path = HERE / 'matched_arm.py'
    assert path.is_file(), 'matched input context is missing'
    spec = importlib.util.spec_from_file_location('matched_arm_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def setup_context(tmp_path, monkeypatch, *, reject=False):
    module = load()
    q = dict(id='fictional', business_id='fictional', question='Amber tea?', as_of_date='2038-02-04')
    hints = tmp_path / 'hints.json'; hints.write_text('{}')
    base = {'source': {}, 'split': {}, 'prepared': {}, 'fixed': {}}
    class Pipeline:
        def candidates(self, question): return ['live lookup must not run']
    pipeline_module = SimpleNamespace(PlanPipeline=Pipeline)
    monkeypatch.setitem(sys.modules, 'src.plan.pipeline', pipeline_module)
    events = []
    class Frozen:
        def validate(self, kind, snapshot, questions, cohort):
            events.append((kind, deepcopy(snapshot), questions, cohort))
            if reject: raise ValueError('fictional changed binding')
        def hints(self, question):
            assert question == q
            return [{'value': 'AMBER TEA', 'locations': []}]
    native = SimpleNamespace(
        validate_source=lambda source: {'kind': 'baseline'},
        load_helpers=lambda helper: {'run_study': SimpleNamespace(load_questions=lambda split: [q])},
        snapshot=lambda *a: deepcopy(base), source_imports=lambda source: {},
        sha=lambda p: __import__('hashlib').sha256(Path(p).read_bytes()).hexdigest(),
    )
    monkeypatch.setattr(module, 'load_hints', lambda *a: Frozen())
    return module, native, Pipeline, q, hints, events, base


def test_context_validates_then_replaces_lookup_and_restores_every_hook(tmp_path, monkeypatch):
    m, native, cls, q, hints, events, base = setup_context(tmp_path, monkeypatch)
    original_snapshot, original_lookup = native.snapshot, cls.candidates
    with m.controlled(native, hints, native.sha(hints), source=tmp_path, split=tmp_path,
                      prepared=tmp_path, helpers=tmp_path, cohort='train100'):
        assert len(events) == 1 and events[0] == ('baseline', base, [q], 'train100')
        assert cls().candidates(q) == [{'value': 'AMBER TEA', 'locations': []}]
        protected = native.snapshot(tmp_path, tmp_path, tmp_path, tmp_path)
        assert len(protected['fixed']) == 3
        assert str(hints.resolve()) in protected['fixed']
    assert native.snapshot is original_snapshot and cls.candidates is original_lookup
    assert base == {'source': {}, 'split': {}, 'prepared': {}, 'fixed': {}}


def test_changed_binding_fails_before_installation(tmp_path, monkeypatch):
    m, native, cls, q, hints, events, base = setup_context(tmp_path, monkeypatch, reject=True)
    original_snapshot, original_lookup = native.snapshot, cls.candidates
    with pytest.raises(ValueError, match='changed binding'):
        with m.controlled(native, hints, native.sha(hints), source=tmp_path, split=tmp_path,
                          prepared=tmp_path, helpers=tmp_path, cohort='train100'):
            pytest.fail('invalid inputs admitted')
    assert native.snapshot is original_snapshot and cls.candidates is original_lookup


def test_exception_restores_lookup_and_snapshot(tmp_path, monkeypatch):
    m, native, cls, q, hints, events, base = setup_context(tmp_path, monkeypatch)
    original_snapshot, original_lookup = native.snapshot, cls.candidates
    with pytest.raises(RuntimeError, match='fictional failure'):
        with m.controlled(native, hints, native.sha(hints), source=tmp_path, split=tmp_path,
                          prepared=tmp_path, helpers=tmp_path, cohort='train100'):
            raise RuntimeError('fictional failure')
    assert native.snapshot is original_snapshot and cls.candidates is original_lookup


def test_snapshot_rejects_an_artifact_changed_after_lookup_installation(tmp_path, monkeypatch):
    m, native, cls, q, hints, events, base = setup_context(tmp_path, monkeypatch)
    with m.controlled(native, hints, native.sha(hints), source=tmp_path, split=tmp_path,
                      prepared=tmp_path, helpers=tmp_path, cohort='train100'):
        hints.write_text('{"changed": true}')
        with pytest.raises(ValueError, match='artifact hash'):
            native.snapshot(tmp_path, tmp_path, tmp_path, tmp_path)
