"""Compile an explicit model-selected count_groups operation into existing DSL.

This is a new execution protocol, not independent evidence of question intent.
The frozen executor applies having before counting; count ignores pick k/order.
"""
from contextlib import contextmanager
from copy import deepcopy
import json
from pathlib import Path
import threading

from protocol import ProtocolClient, _envelope, _json


_LOCK = threading.Lock()


def compile_projection(declaration: dict, plan: dict) -> dict:
    result = deepcopy(plan)
    if declaration.get('grain') != 'count_groups':
        return result
    if (not isinstance(result, dict) or result.get('type') != 'number'
            or not isinstance(result.get('by'), str) or not result['by'].strip()
            or 'items' in result or 'compare' in result
            or not isinstance(result.get('pick', {}), dict)):
        raise ValueError('count_groups requires a number plan with nonempty by, no items/compare, and object pick')
    result.setdefault('pick', {})['output'] = 'count'
    return result


class CompiledProjectionClient:
    def __init__(self, client, audit_path: Path, mode='base'):
        self.protocol = ProtocolClient(client, audit_path, mode=mode)
        self.audit_path = Path(audit_path).with_name('projection-calls.jsonl')
        self.mode = mode

    @contextmanager
    def question(self, qid):
        with self.protocol.question(qid):
            yield self

    def check_model(self, *args, **kwargs):
        return self.protocol.check_model(*args, **kwargs)

    def context_budget(self, *args, **kwargs):
        return self.protocol.context_budget(*args, **kwargs)

    def _audit(self, record):
        with _LOCK:
            self.audit_path.parent.mkdir(parents=True, exist_ok=True)
            with self.audit_path.open('a', encoding='utf-8') as stream:
                stream.write(_json(record) + '\n')

    def chat(self, messages, **kwargs):
        record = {'question_id': getattr(self.protocol._scope, 'question_id', None),
                  'seed': kwargs.get('seed'), 'request_id': None, 'input_plan': None,
                  'output_plan': None, 'declaration': None, 'compiled': False, 'error': None}
        try:
            reply = self.protocol.chat(messages, **kwargs)
        except Exception as error:
            record['error'] = f'{type(error).__name__}: {error}'
            self._audit(record)
            raise
        record['request_id'] = reply.get('request_id')
        if self.mode == 'base':
            try:
                record['input_plan'] = json.loads(reply['content'])
                record['output_plan'] = deepcopy(record['input_plan'])
            except (ValueError, TypeError, KeyError):
                record['error'] = 'invalid_base_plan'
        elif reply.get('finish_reason') == 'length':
            record['error'] = 'cutoff'
        elif not reply.get('content'):
            record['error'] = 'invalid_protocol_envelope'
        else:
            try:
                # Imported only after the harness selects the frozen source root.
                from src.agent.llm import strip_reasoning
                declaration, plan = _envelope(strip_reasoning(reply['raw_content']))
                record['declaration'], record['input_plan'] = declaration, plan
                output = compile_projection(declaration, plan)
                record['output_plan'] = output
                record['compiled'] = declaration.get('grain') == 'count_groups'
                reply = deepcopy(reply)
                reply['content'] = _json(output)
            except (ValueError, TypeError, KeyError) as error:
                record['error'] = f'{type(error).__name__}: {error}'
                reply = deepcopy(reply)
                # Invalid operations enter frozen parse/repair handling, never fallback execution.
                reply['content'] = ''
        self._audit(record)
        return reply
