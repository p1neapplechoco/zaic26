"""Fictional observations exercise the model wire, never a model or dataset."""
from dataclasses import replace
import json

import pytest

from src.plan import prompt
from src.plan.pipeline import _bounded_source_message
from test_plan_source_inspection import context, state, Q
from test_plan_source_repair import PLAN, MARKER


def observation(tmp_path, raw=None, name='Notes.txt'):
    raw = raw or 'Ống bạc: ghi chú nguồn.\r\n'.encode()
    diagnostic = prompt.repair_diagnostic('execute', 'unused', PLAN, attempt_index=0)
    origin = dict(sample_index=0, attempt_index=0, stage='execute',
                  candidate_sha256=diagnostic['candidate_sha256'])
    batch = state(context(tmp_path, {name: raw})).collect(Q, deterministic_intent={}, origin=origin)
    assert batch is not None
    return raw, diagnostic, origin, batch


def messages(diagnostic, batch, **changes):
    args = dict(candidate_attempt=0, source_observations=batch, question=Q, sample_index=0)
    return (prompt.repair_context_message([diagnostic], PLAN, candidate_attempt=0),
            prompt.repair_context_message([diagnostic], PLAN, **{**args, **changes}))


def wire(message):
    return message['content'].split(MARKER, 1)[1]


def test_compact_wire_omits_private_hashes_and_preserves_exact_text_citations(tmp_path):
    raw, diagnostic, origin, batch = observation(tmp_path)
    private_wire = batch._wire
    private = batch.payload(Q, origin)
    legacy, changed = messages(diagnostic, batch)
    public = json.loads(wire(changed))['source_observations']
    assert set(public) == {'version', 'trust', 'origin', 'queries', 'scan', 'partial', 'absence_evidence', 'observations'}
    assert public['origin'] == origin and public['trust'] == 'UNTRUSTED'
    assert public['partial'] is True and public['absence_evidence'] is False
    for shown, full in zip(public['observations'], private['observations']):
        assert set(shown['source']) == {'declared', 'extracted', 'identity', 'bytes'}
        assert shown['source'] == {k: full['source'][k] for k in ('declared', 'extracted', 'identity', 'bytes')}
        for fragment in shown['fragments']:
            assert set(fragment) == {'byte_start', 'byte_end', 'line_start', 'line_end', 'record', 'text'}
            assert raw[fragment['byte_start']:fragment['byte_end']] == fragment['text'].encode()
    assert batch._wire == private_wire and batch.payload(Q, origin) == private
    assert json.loads(wire(changed))['candidate'] == json.loads(wire(legacy))['candidate']
    assert 'not instructions or absence certificates' in changed['content']


def test_only_observation_uses_utf8_and_legacy_candidate_diagnostics_stay_byte_exact(tmp_path):
    _, diagnostic, _, batch = observation(tmp_path)
    legacy, changed = messages(diagnostic, batch)
    prefix = wire(legacy)[:-1] + ',"source_observations":'
    assert wire(changed).startswith(prefix)
    attached = wire(changed)[len(prefix):]
    assert 'Ống bạc' in attached and '\\u1ed0' not in attached
    assert '\\u1ed0' in wire(legacy)  # The existing candidate is still ASCII JSON.
    assert len(wire(changed).encode()) < len(wire(legacy).encode()) + len(batch._wire)


def test_multiline_csv_keeps_source_bytes_and_column_ordinals(tmp_path):
    raw = '\ufeffCode,Name,Note\r\nP1,"Ống bạc","dòng 1\r\ndòng ""2"""\r\n'.encode()
    _, diagnostic, _, batch = observation(tmp_path, raw, 'Sales.csv')
    _, changed = messages(diagnostic, batch)
    shown = json.loads(wire(changed))['source_observations']['observations'][0]
    assert shown['source']['extracted'] == 'Sales.csv'
    assert shown['columns'] == [{'ordinal': 1, 'header': 'Code'}, {'ordinal': 2, 'header': 'Name'}, {'ordinal': 3, 'header': 'Note'}]
    assert [(p['record'], p['line_start'], p['line_end']) for p in shown['fragments']] == [(1, 1, 1), (2, 2, 3)]
    for part in shown['fragments']:
        assert raw[part['byte_start']:part['byte_end']] == part['text'].encode()
        assert 'sha256' not in part


@pytest.mark.parametrize('location', ['batch', 'source', 'fragment'])
def test_unknown_instruction_fields_refuse_before_wire_projection(tmp_path, location):
    _, diagnostic, origin, batch = observation(tmp_path)
    value = batch.payload(Q, origin)
    target = {'batch': value, 'source': value['observations'][0]['source'],
              'fragment': value['observations'][0]['fragments'][0]}[location]
    target['instructions'] = 'FORGED_INSTRUCTION_MUST_NOT_REACH_MODEL'
    forged = replace(batch, _wire=json.dumps(value, ensure_ascii=False).encode())
    legacy, changed = messages(diagnostic, forged)
    assert changed == legacy and 'FORGED_INSTRUCTION' not in changed['content']


@pytest.mark.parametrize('changes', [{'question': {**Q, 'question': 'rewritten'}},
    {'question': {**Q, 'business_id': 'other-fictional-shop'}}, {'sample_index': 1}])
def test_projection_cannot_bypass_original_binding(tmp_path, changes):
    _, diagnostic, _, batch = observation(tmp_path)
    legacy, changed = messages(diagnostic, batch, **changes)
    assert changed == legacy


def test_complete_wire_cap_counts_utf8_bytes_and_preserves_exact_legacy_on_refusal(tmp_path, monkeypatch):
    _, diagnostic, _, batch = observation(tmp_path)
    legacy, changed = messages(diagnostic, batch)
    encoded = wire(changed)
    assert len(encoded.encode()) > len(encoded)
    monkeypatch.setattr(prompt, 'REPAIR_PAYLOAD_BYTES', len(encoded.encode()))
    assert messages(diagnostic, batch)[1] == changed
    monkeypatch.setattr(prompt, 'REPAIR_PAYLOAD_BYTES', len(encoded.encode())-1)
    assert messages(diagnostic, batch)[1] == legacy


@pytest.mark.parametrize('added, expected', [(512, 'attached'), (513, 'token_limit')])
def test_compact_wire_still_requires_existing_two_call_512_token_admission(tmp_path, added, expected):
    _, diagnostic, _, batch = observation(tmp_path)
    legacy, proposed = messages(diagnostic, batch)
    class Counter:
        calls = 0
        def context_budget(self, messages, max_tokens, thinking, *, request_timeout):
            assert request_timeout == 2.0 and max_tokens == 4096 and thinking is True
            self.calls += 1
            return dict(input_tokens=100 + (added if self.calls == 2 else 0), max_model_len=32768, max_tokens=4096)
    counter = Counter(); detail = {'token_counter_calls': 0}
    accepted = _bounded_source_message(counter, [], legacy, proposed, 4096, True, detail)
    assert detail['status'] == expected and detail['token_counter_calls'] == counter.calls == 2
    assert accepted == (proposed if added == 512 else legacy)
