"""Fictional repair-message/tokenizer transport smoke; never generation or QA repair."""
import argparse
from collections import Counter
import importlib.util
import json
import os
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit

HELPER_SHA = 'b1c4647237a0420188024b0dfc2b8317d1c92ee182cb77f493fb39e2ab84707d'
FULL_SHA = '915b399d4ad08af423cb43ba3e3fa7ed1b560e13714924753cb56f437366f55c'
MODEL = 'gemma-43c9d014b231-43c9d014b231'
PLAN = {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'this_month'}, 'where': [{'field': 'item', 'value': 'Ống bạc'}]}

def main(a):
    import hashlib
    if hashlib.sha256(a.capacity_helper.read_bytes()).hexdigest() != HELPER_SHA: raise ValueError('capacity helper pin')
    spec = importlib.util.spec_from_file_location('capacity', a.capacity_helper); h = importlib.util.module_from_spec(spec); spec.loader.exec_module(h)
    h.require(not a.out.exists() and a.new_full_sha256 == FULL_SHA, 'fresh output/actual NEWFULL')
    h.require(all(not a.out.resolve().is_relative_to(p.resolve()) for p in [a.source_root, *[Path(s[k]) for s in h.SPECS.values() for k in ['split', 'work']]]), 'output outside protected inputs')
    def audit(event, args):
        if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
            path = Path(os.fsdecode(args[0]))
            if path.name in {'questions.jsonl', 'answers.jsonl', 'examples.jsonl'} and h.HASHING != path.resolve(): raise RuntimeError('QA/demo body forbidden')
    sys.addaudithook(audit)
    source, deps = h.validate_source(a.source_root, a.source_map, a.new_full, a.new_full_sha256, a.dependencies)
    pins = {p: h.sha(p) for p in [a.capacity_helper, a.source_map, a.new_full, a.dependencies, a.public_preparation, a.train_preparation]}
    preps = {}
    for name, s in h.SPECS.items():
        path = getattr(a, name + '_preparation'); h.require(h.sha(path) == s['preparation_sha256'], 'old PREP pin'); preps[name] = h.read(path)
        h.require(preps[name]['preparation_dependencies'] == deps and len(preps[name]['businesses']) == s['businesses'], 'proven cache/dependency population')
    h.require(not any(n == 'src' or n.startswith('src.') for n in sys.modules), 'fresh production imports')
    sys.path.insert(0, str(a.source_root)); sys.dont_write_bytecode = True
    from src.agent.llm import LLMClient
    from src.plan.pipeline import _bounded_source_message
    from src.plan.prompt import repair_diagnostic, repair_context_message as legacy_repair_context_message
    renderer_path = Path(__file__).with_name('prompt_candidate.py')
    h.require(h.sha(renderer_path) == '56b5db71370861dd008aaddcb30077b517a83e1144f591722fa7ed1b89e01746', 'reviewed candidate renderer')
    renderer_spec = importlib.util.spec_from_file_location('src.plan.prompt_wire_candidate', renderer_path)
    renderer = importlib.util.module_from_spec(renderer_spec); renderer_spec.loader.exec_module(renderer)
    repair_context_message = renderer.repair_context_message
    from src.plan.source_inspection import QuestionInspection
    for name in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'http_proxy', 'https_proxy', 'all_proxy'): os.environ.pop(name, None)
    llm = LLMClient('http://127.0.0.1:8000/v1', MODEL); wire = Counter(); budgets = []; statuses = Counter(); refusals = Counter(); added = []; all_deltas = []
    def forbidden(*args, **kwargs):
        wire['generation_attempts'] += 1; raise RuntimeError('generation forbidden')
    llm.generate = llm.chat = forbidden
    def request_hook(request):
        u = urlsplit(str(request.url)); route = (request.method, u.path)
        if not (u.scheme == 'http' and u.netloc == '127.0.0.1:8000' and not u.query and not u.fragment and route in {('GET', '/v1/models'), ('POST', '/tokenize')}):
            wire['blocked'] += 1; raise RuntimeError('unsupported transport request')
        h.require(request.extensions['timeout']['read'] == 2, 'bounded transport timeout'); wire[u.path] += 1
    llm.client._client.event_hooks['request'] = [request_hook]
    original_counter = llm.context_budget
    def count(*args, **kwargs):
        value = original_counter(*args, **kwargs); budgets.append(value); return value
    llm.context_budget = count
    started = time.monotonic(); total = available = 0
    try:
        models = llm.client.with_options(timeout=2, max_retries=0).models.list().data
        h.require(any(m.id == MODEL and getattr(m, 'root', None) == '/marimo/goal096-models/gemma-43c9d014b231' and getattr(m, 'parent', None) is None for m in models), 'served model identity')
        for name, s in h.SPECS.items():
            for i, business in enumerate(sorted(preps[name]['businesses'])):
                total += 1; q = dict(id='fictional-capacity-' + str(i), business_id=business, question='FICTIONAL CAPACITY DIAGNOSTIC. Preview declared sources only.', as_of_date='2048-02-01')
                diag = repair_diagnostic('execute', 'fictional failure', PLAN, attempt_index=0)
                origin = dict(sample_index=0, attempt_index=0, stage=diag['stage'], candidate_sha256=diag['candidate_sha256'])
                paths = dict(business_root=s['split']/'data'/business, db_meta_path=s['work']/'db'/(business+'.meta.json'), semantic_meta_path=s['work']/'sem'/(business+'.semantic.json'))
                state = QuestionInspection(q, **paths); h.require(state.bound_to(q, **paths), 'registered inspector context')
                batch = state.collect(q, deterministic_intent={}, origin=origin)
                if batch is None: refusals[state.report['reason']] += 1; continue
                available += 1; legacy = repair_context_message([diag], PLAN, candidate_attempt=0)
                h.require(legacy == legacy_repair_context_message([diag], PLAN, candidate_attempt=0), 'legacy bytes unchanged')
                proposed = repair_context_message([diag], PLAN, candidate_attempt=0, source_observations=batch, question=q, sample_index=0)
                detail = {'token_counter_calls': 0}; before = len(budgets)
                result = _bounded_source_message(llm, [{'role': 'user', 'content': q['question']}], legacy, proposed, 4096, True, detail)
                h.require(detail['status'] in {'attached', 'token_limit', 'payload_omitted'} and wire['blocked'] == wire['generation_attempts'] == 0, 'bounded tokenizer success only')
                h.require(all(v['max_model_len'] == 32768 for v in budgets[before:]), 'served context remains 32768')
                if len(budgets) - before == 2: all_deltas.append(budgets[before+1]['input_tokens'] - budgets[before]['input_tokens'])
                statuses[detail['status']] += 1
                if detail['status'] == 'attached':
                    h.require(result == proposed and detail['token_counter_calls'] == 2 and 0 <= detail['added_tokens'] <= 512, 'production attachment contract'); added.append(detail['added_tokens'])
        h.require(total == 44 and wire['/tokenize'] == len(budgets) and wire['/v1/models'] == 1, 'complete population/exact observed wire counts')
    finally: llm.client.close()
    h.require(all(h.sha(p) == value for p, value in pins.items()), 'proof inputs unchanged')
    h.validate_source(a.source_root, a.source_map, a.new_full, a.new_full_sha256, a.dependencies)
    receipt = dict(status='PRE_NATIVE_CANDIDATE_RENDERER_TOKENIZER_PREVIEW_COMPLETE', candidate_renderer_sha256='56b5db71370861dd008aaddcb30077b517a83e1144f591722fa7ed1b89e01746', candidate_native_full_measured=False, observed_token_delta=dict(known=len(all_deltas), minimum=min(all_deltas,default=0), maximum=max(all_deltas,default=0), total=sum(all_deltas), over_limit=sum(v>512 for v in all_deltas)), source60_sha256=h.SOURCE_SHA, source_commit=h.COMMIT, new_full_gate_sha256=FULL_SHA,
        businesses=total, collection_available=available, attached=statuses['attached'], token_limit=statuses['token_limit'], payload_omitted=statuses['payload_omitted'], refusals=dict(refusals),
        added_tokens=dict(known=len(added), total=sum(added), maximum=max(added, default=0)), context_fit=sum(v['max_tokens'] == 4096 and v['input_tokens'] + 4096 <= 32768 for v in budgets), tokenizer_counts=len(budgets),
        tokenizer_RPCs=wire['/tokenize'], models_RPCs=wire['/v1/models'], context_limit=32768, max_output_tokens=4096, added_token_limit=512, thinking=True, generation_calls=0, blocked_requests=wire['blocked'], SQL_answer_queries=0, benchmark_question_payloads_decoded=0,
        cache_reuse_by_prior_exact_dependency_proof=True, new_preparation_performed=False, raw_prepared_maps_rehashed=False, actual_QA_repair=False, quality_measured=False, wall_s=round(time.monotonic()-started, 6))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with a.out.open('x') as stream: json.dump(receipt, stream, sort_keys=True, indent=2); stream.write('\n')
    print(json.dumps(receipt, sort_keys=True))

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ['capacity-helper', 'source-root', 'source-map', 'new-full', 'dependencies', 'public-preparation', 'train-preparation', 'out']: p.add_argument('--'+name, type=Path, required=True)
    p.add_argument('--new-full-sha256', required=True); main(p.parse_args())
