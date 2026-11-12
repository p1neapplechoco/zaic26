"""Pure cached-response controls; no SDK/library/network/DB/native calls."""
import ast
import importlib.util
import json
from pathlib import Path
import re
import time
import types
import unittest
S=importlib.util.spec_from_file_location('recovery',Path(__file__).with_name('recover.py'))
M=importlib.util.module_from_spec(S);S.loader.exec_module(M)


class ReplayTests(unittest.TestCase):
    def response(self):return {'id':'fictional-request','choices':[{'message':{'content':'{"fictional":true}','reasoning':'fictional thought'},'finish_reason':'stop','token_ids':[100,101,106],'stop_reason':106}],
        'prompt_token_ids':[2,3],'prompt_text':'fictional prompt','usage':{'prompt_tokens':2,'completion_tokens':3,'completion_tokens_details':{'reasoning_tokens':2}}}
    def test_actual_LLM_chat_uses_cached_object_without_constructor(self):
        source=Path(__file__).resolve().parents[4]/'research/goal096/candidate-v56-grounding/src/agent/llm.py'
        tree=ast.parse(source.read_text());tree.body=[n for n in tree.body if isinstance(n,(ast.ClassDef,ast.FunctionDef,ast.Assign)) or isinstance(n,ast.ImportFrom) and n.module=='__future__']
        namespace={'re':re,'time':time};exec(compile(tree,str(source),'exec'),namespace)
        client=namespace['LLMClient'].__new__(namespace['LLMClient']);client.model='fictional'
        original={'model':'fictional','messages':[{'role':'user','content':'fictional'}], 'temperature':.6,'top_p':.95,'max_tokens':4096,'seed':7,'stop':None,
            'extra_body':{'chat_template_kwargs':{'enable_thinking':True},'top_k':64,'skip_special_tokens':False}}
        replay=M.ReplayTransport(original,self.response());client.client=types.SimpleNamespace(chat=types.SimpleNamespace(completions=replay))
        reply=client.chat(original['messages'],temperature=.6,max_tokens=4096,thinking=True,seed=7)
        self.assertEqual(replay.calls,1);self.assertEqual(reply['request_id'],'fictional-request')
        self.assertEqual(reply['raw_content'],'{"fictional":true}');self.assertEqual(reply['reasoning'],'fictional thought')
        self.assertEqual((reply['prompt_tokens'],reply['completion_tokens'],reply['reasoning_tokens']),(2,3,2))
        self.assertGreaterEqual(reply['latency_s'],0)
        with self.assertRaises(M.ReplayAbort):replay.create(**original)
    def test_request_mismatch_aborts_instead_of_being_LLM_exception(self):
        replay=M.ReplayTransport({'model':'fictional'},self.response())
        with self.assertRaises(M.ReplayAbort):
            try:replay.create(model='other')
            except Exception:self.fail('cache identity barrier swallowed')
    def test_cached_wire_and_SDK_critical_fields_must_agree(self):
        sdk=self.response();wire=json.loads(json.dumps(sdk));M.validate_response(sdk,wire,[2,3])
        wire['choices'][0]['message']['reasoning']='changed'
        with self.assertRaises(M.ReplayAbort):M.validate_response(sdk,wire,[2,3])
        with self.assertRaises(M.ReplayAbort):M.validate_response(sdk,sdk,[3,2])
    def test_closed_prefix_comparison_never_repairs_truncated_record(self):
        partial='{"i":0,"answer":{"type":"number","answer":7},"plans":[{"type":"fictional"}],"sql":[{"params":['
        with self.assertRaises(ValueError):json.loads(partial)
        values=M.closed_prefix_fields(partial)
        self.assertEqual(values['answer']['answer'],7);self.assertEqual(values['plans'],[{'type':'fictional'}])
        self.assertEqual(partial[-1],'[')
    def test_every_offline_network_event_and_SDK_constructor_aborts(self):
        for event in ['socket.__new__','socket.connect','socket.sendto','socket.getaddrinfo']:
            with self.assertRaises(M.ReplayAbort):M.deny_network(event,())
        with self.assertRaises(M.ReplayAbort):M.forbidden_constructor()
    def test_cached_usage_never_becomes_new_generation_or_quorum(self):
        original={'completion_tokens':3,'attempts':[{'latency_s':0.001}],'answer':None,'plans':[],'sql':[]}
        record=M.annotate_record(original,'fictional-original-receipt',1)
        self.assertNotIn('replay_provenance',original)
        self.assertEqual(record['completion_tokens'],3)
        self.assertEqual(record['replay_provenance']['usage_origin'],'original_live_response')
        self.assertEqual(record['replay_provenance']['quorum_contribution'],0)
        self.assertEqual(record['replay_provenance']['new_generation_calls'],0)
        self.assertEqual(record['replay_provenance']['original_acquisition_returncode'],1)


if __name__=='__main__':unittest.main()
