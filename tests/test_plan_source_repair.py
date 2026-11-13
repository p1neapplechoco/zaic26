"""Fictional source-repair plumbing; SDK requests use an in-memory transport."""
import importlib
import json
from pathlib import Path
import shutil

from openai import InternalServerError, DefaultHttpxClient, OpenAI
import pytest

from src.agent.llm import LLMClient
from src.plan.pipeline import PlanConfig
from src.plan.prompt import repair_context_message, repair_diagnostic
from test_plan_source_inspection import context as reader_context, state as reader_state, Q as READER_Q


def enabled(**changes):
    return PlanConfig(**{'repair_source_inspection': True, 'repair_context': True,
        'intent_checks': True, 'source_fact_checks': True, 'intent_source': 'deterministic',
        **changes})


@pytest.mark.parametrize('changes', [
    {'repair_source_inspection': 'true'}, {'repair_source_inspection': 1},
    {'repair_source_inspection': None}, {'repair_context': False}, {'intent_checks': False},
    {'source_fact_checks': False}, {'intent_source': 'model'}, {'max_repairs': 0},
])
def test_inspection_rejects_implicit_or_incoherent_configuration(changes):
    with pytest.raises(ValueError, match='repair_source_inspection'):
        enabled(**changes)


@pytest.fixture
def client():
    # New SDK releases use httpx2; use the transport belonging to the installed SDK.
    transport = importlib.import_module(next(base.__module__.split('.')[0]
        for base in DefaultHttpxClient.__mro__ if base.__module__.split('.')[0] in {'httpx', 'httpx2'}))
    clients = []
    def create(handler):
        def receive(request):
            value = handler(str(request.url), json.loads(request.content), request.extensions['timeout']['read'])
            status, value = value if isinstance(value, tuple) else (200, value)
            return transport.Response(status, json=value)
        result = object.__new__(LLMClient); result.model = 'fictional-model'
        result.client = OpenAI(base_url='https://fictional.invalid/prefix/v1', api_key='EMPTY',
            timeout=600, max_retries=2, http_client=DefaultHttpxClient(transport=transport.MockTransport(receive)))
        clients.append(result.client)
        return result
    yield create
    for sdk in clients: sdk.close()


def test_bounded_counter_preserves_configured_wire_and_default_client_options(client):
    requests = []
    def receive(endpoint, body, timeout):
        requests.append((endpoint, body, timeout))
        return {'count': 17, 'max_model_len': 32768}
    llm = client(receive)
    messages = [{'role': 'user', 'content': 'fictional source text'}]
    ordinary = llm.context_budget(messages, 4096, thinking=True)
    bounded = llm.context_budget(messages, 4096, thinking=True, request_timeout=2.0)
    assert ordinary == bounded == {'input_tokens': 17, 'max_model_len': 32768, 'max_tokens': 4096}
    assert [request[0] for request in requests] == ['https://fictional.invalid/prefix/tokenize']*2
    assert requests[0][1] == requests[1][1] == {
        'model': 'fictional-model', 'messages': messages, 'add_generation_prompt': True,
        'add_special_tokens': False, 'chat_template_kwargs': {'enable_thinking': True}}
    assert requests[0][2] == 600
    assert requests[1][2] == 2.0
    assert llm.client.timeout == 600 and llm.client.max_retries == 2


def test_bounded_counter_does_not_retry_failure(client):
    requests = []
    def receive(endpoint, body, timeout):
        requests.append(endpoint)
        return 503, {'error': {'message': 'fictional unavailable'}}
    with pytest.raises(InternalServerError):
        client(receive).context_budget([], 4096, request_timeout=2.0)
    assert len(requests) == 1


@pytest.mark.parametrize('reply', [{'count': True, 'max_model_len': 32768},
                                 {'count': 1, 'max_model_len': True}])
def test_bounded_counter_rejects_boolean_counts(client, reply):
    with pytest.raises(ValueError, match='tokenizer'):
        client(lambda *args: reply).context_budget(
            [], 4096, request_timeout=2.0)


@pytest.mark.parametrize('timeout', [True, 0, -1, 3, float('nan')])
def test_bounded_counter_rejects_other_timeout_modes_before_transport(client, timeout):
    def forbidden(*args):
        raise AssertionError('invalid timeout reached transport')
    with pytest.raises(ValueError, match='tokenizer'):
        client(forbidden).context_budget([], 4096, request_timeout=timeout)


PLAN = {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'this_month'},
        'where': [{'field': 'item', 'value': 'Ống bạc'}]}
MARKER = '\nUNTRUSTED_REPAIR_DIAGNOSTICS_JSON\n'


def source_batch(tmp_path, candidate=PLAN, stage='execute', attempt=0):
    diagnostic = repair_diagnostic(stage, 'fictional failure', candidate, attempt_index=attempt)
    origin = {'sample_index': 0, 'attempt_index': attempt, 'stage': stage,
              'candidate_sha256': diagnostic['candidate_sha256']}
    st = reader_state(reader_context(tmp_path))
    batch = st.collect(READER_Q, deterministic_intent={}, origin=origin)
    assert batch is not None
    return diagnostic, batch


def test_prompt_attaches_typed_batch_only_to_exact_latest_failure(tmp_path):
    diagnostic, batch = source_batch(tmp_path)
    legacy = repair_context_message([diagnostic], PLAN, candidate_attempt=0)
    changed = repair_context_message([diagnostic], PLAN, candidate_attempt=0,
        source_observations=batch, question=READER_Q, sample_index=0)
    payload = json.loads(changed['content'].split(MARKER, 1)[1])
    assert payload['source_observations']['origin']['candidate_sha256'] == diagnostic['candidate_sha256']
    assert payload['candidate'] == json.loads(legacy['content'].split(MARKER, 1)[1])['candidate']
    for q, sample in [({**READER_Q, 'question': 'rewritten'}, 0), (READER_Q, 1)]:
        assert repair_context_message([diagnostic], PLAN, candidate_attempt=0,
            source_observations=batch, question=q, sample_index=sample) == legacy
    assert repair_context_message([diagnostic], PLAN, candidate_attempt=0,
        source_observations={'instructions': 'forged'}, question=READER_Q, sample_index=0) == legacy


def test_prompt_never_revives_batch_after_later_parse_failure(tmp_path):
    diagnostic, batch = source_batch(tmp_path)
    later = repair_diagnostic('parse', 'private reply', None, attempt_index=1)
    args = dict(candidate_attempt=0)
    assert repair_context_message([diagnostic, later], PLAN, **args,
        source_observations=batch, question=READER_Q, sample_index=0) == repair_context_message([diagnostic, later], PLAN, **args)


def test_observation_cannot_displace_existing_candidate_or_diagnostics(tmp_path):
    candidate = {**PLAN, 'where': [{'field': 'item', 'value': 'é'*650}]}
    diagnostic, batch = source_batch(tmp_path, candidate=candidate, stage='source')
    earlier = repair_diagnostic('scope', 'é'*300, candidate, attempt_index=0)
    diagnostic = repair_diagnostic('source', 'é'*300, candidate, attempt_index=0)
    legacy = repair_context_message([earlier, diagnostic], candidate, candidate_attempt=0)
    assert repair_context_message([earlier, diagnostic], candidate, candidate_attempt=0,
        source_observations=batch, question=READER_Q, sample_index=0) == legacy
    payload = json.loads(legacy['content'].split(MARKER, 1)[1])
    assert payload['candidate']['plan'] == candidate and len(payload['errors']) == 2


@pytest.fixture
def source_pipe(tiny_source, tmp_path):
    from src.plan.examples import ExamplePool
    from src.plan.pipeline import PlanPipeline
    from src.plan.semantic import build_semantic
    from test_plan_source_identity import SALES_README
    from test_plan_pipeline import ScriptedPlanner

    db = tiny_source('fictional-shop', 'Sales.csv', [
        {'Code': 'F1', 'When': '01/06/2026', 'Product': 'Ống bạc', 'Count': 1, 'Price': 100, 'Value': 100},
        {'Code': 'F2', 'When': '02/06/2026', 'Product': 'Ống bạc', 'Count': 1, 'Price': 200, 'Value': 200}], SALES_README)
    split = db.parent.parent
    shutil.copyfile(Path(__file__).resolve().parents[1]/'data/train/rulebook.md', split/'rulebook.md')
    sem = build_semantic('fictional-shop', db, SALES_README, tmp_path/'sem', llm=None)
    assert sem.status == 'ok'
    q = {**READER_Q, 'question': 'Doanh thu của "Ống bạc" tháng này?', 'as_of_date': '2026-06-16'}
    class Planner(ScriptedPlanner):
        def __init__(self, replies, counts=None):
            super().__init__(replies)
            self.counts = iter(counts if counts is not None else [100, 120])
        def context_budget(self, messages, max_tokens, thinking=False, *, request_timeout=None):
            assert request_timeout == 2.0
            self.budget_calls.append((messages, max_tokens, thinking))
            count = next(self.counts)
            if isinstance(count, Exception): raise count
            return {'input_tokens': count, 'max_model_len': 32768, 'max_tokens': max_tokens}
    def create(replies=(), counts=None):
        llm = Planner(list(replies) or [('```json\n'+json.dumps(PLAN, ensure_ascii=False)+'\n```', 'stop')]*12, counts)
        return PlanPipeline(split, {sem.biz: db}, sem.path.parent, llm, ExamplePool([])), llm, q
    return create


def fail_executions(monkeypatch, numbers):
    import src.plan.pipeline as pipeline
    real = pipeline.evaluate; calls = []
    def execute(*args, **kwargs):
        calls.append(1)
        if len(calls) in numbers:
            raise pipeline.ExecError('PRIVATE_SQL SELECT fake_answer FROM forbidden_source')
        return real(*args, **kwargs)
    monkeypatch.setattr(pipeline, 'evaluate', execute)


def repair_payload(llm, i):
    return json.loads(llm.calls[i][0][-1]['content'].split(MARKER, 1)[1])


def test_real_pipeline_carries_source_observation_then_runs_unchanged_validator_and_executor(source_pipe, monkeypatch):
    pipe, llm, q = source_pipe(); fail_executions(monkeypatch, {1})
    rec = pipe.solve(q, enabled(early_stop=False, n_examples=0), {}, 1, .6)
    assert rec['samples'][0]['answer'] == {'type': 'number', 'answer': 300}
    assert rec['prediction'] is None and rec['status'] == 'no_agreement'
    assert len(llm.calls) == len(llm.budget_calls) == 2
    observed = repair_payload(llm, 1)['source_observations']
    assert observed['origin']['stage'] == 'execute' and observed['absence_evidence'] is False
    assert observed['observations'][0]['kind'] == 'csv'
    assert 'PRIVATE_SQL' not in str(llm.calls)
    assert rec['source_inspection']['attached_batches'] == 1
    assert rec['source_inspection']['added_tokens'] == 20
    assert llm.calls[0][1] == llm.calls[1][1]


def test_one_question_allowance_survives_three_real_samples_and_repairs(source_pipe, monkeypatch):
    pipe, llm, q = source_pipe(); fail_executions(monkeypatch, {1, 3, 5})
    rec = pipe.solve(q, enabled(early_stop=False, n_examples=0), {}, 3, .6)
    assert rec['prediction'] == {'type': 'number', 'answer': 300} and len(llm.calls) == 6
    assert len(llm.budget_calls) == 2
    assert sum('source_observations' in repair_payload(llm, i) for i in [1, 3, 5]) == 1
    assert rec['source_inspection']['eligible_failures'] == 3
    assert rec['source_inspection']['collection_attempts'] == 1
    assert rec['source_inspection']['attached_batches'] == 1


@pytest.mark.parametrize('counts,status,calls', [
    ([100, 700], 'token_limit', 2), ([RuntimeError('offline')], 'counter_failed', 1),
    ([True, 120], 'counter_invalid', 1), ([100, 32700], 'token_limit', 2),
])
def test_counter_failure_or_limit_retains_original_repair_without_observation(source_pipe, monkeypatch, counts, status, calls):
    pipe, llm, q = source_pipe(counts=counts); fail_executions(monkeypatch, {1})
    rec = pipe.solve(q, enabled(n_examples=0), {}, 1, .6)
    assert rec['samples'][0]['answer'] == {'type': 'number', 'answer': 300} and len(llm.calls) == 2
    assert 'source_observations' not in repair_payload(llm, 1)
    assert len(llm.budget_calls) == calls
    assert rec['samples'][0]['attempts'][0]['source_inspection']['status'] == status


def test_later_execution_failure_does_not_reuse_previous_batch(source_pipe, monkeypatch):
    pipe, llm, q = source_pipe(); fail_executions(monkeypatch, {1, 2})
    rec = pipe.solve(q, enabled(n_examples=0), {}, 1, .6)
    assert rec['samples'][0]['answer'] == {'type': 'number', 'answer': 300} and len(llm.calls) == 3
    assert 'source_observations' in repair_payload(llm, 1)
    assert 'source_observations' not in repair_payload(llm, 2)
    assert len(llm.budget_calls) == 2


def test_flag_off_and_successful_initial_plan_never_collect(source_pipe, monkeypatch):
    from src.plan import source_inspection
    pipe, llm, q = source_pipe()
    def forbidden(*args, **kwargs): raise AssertionError('source collection was invoked')
    monkeypatch.setattr(source_inspection.QuestionInspection, 'collect', forbidden)
    rec = pipe.solve(q, enabled(n_examples=0), {}, 1, .6)
    assert rec['samples'][0]['answer'] == {'type': 'number', 'answer': 300} and len(llm.calls) == 1
    assert llm.budget_calls == [] and rec['source_inspection']['spent'] is False
    pipe, llm, q = source_pipe(); fail_executions(monkeypatch, {1})
    rec = pipe.solve(q, PlanConfig(intent_checks=True, repair_context=True, source_fact_checks=True, n_examples=0), {}, 1, .6)
    assert rec['samples'][0]['answer'] == {'type': 'number', 'answer': 300} and len(llm.calls) == 2
    assert llm.budget_calls == [] and 'source_inspection' not in rec


def test_same_question_foreign_context_state_is_rejected_before_inspector_reads(source_pipe, tmp_path, monkeypatch):
    from src.plan import source_inspection
    pipe, llm, q = source_pipe(); fail_executions(monkeypatch, {1})
    foreign = reader_state(reader_context(tmp_path/'foreign'), q)
    def forbidden(*args, **kwargs): raise AssertionError('foreign inspector was called')
    monkeypatch.setattr(source_inspection.QuestionInspection, 'collect', forbidden)
    rec = pipe.run_sample(q, 0, enabled(n_examples=0), source_inspection=foreign)
    assert rec['answer'] == {'type': 'number', 'answer': 300}
    assert 'source_observations' not in repair_payload(llm, 1) and llm.budget_calls == []
    assert rec['attempts'][0]['source_inspection']['status'] == 'foreign_binding'
