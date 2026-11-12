"""Only fictional objects and pure pinned chat-function execution; no worker/native/HTTP."""
import ast
import importlib.util
import json
from pathlib import Path
import tempfile
import time
import types
import unittest

HERE=Path(__file__).resolve().parent
SPEC=importlib.util.spec_from_file_location('capture_inputs',HERE/'capture_inputs.py')
M=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(M)


class CaptureTests(unittest.TestCase):
    def test_recording_transport_escapes_exception_handlers(self):
        recorder=M.RecordingTransport()
        with self.assertRaises(M.CaptureStop):
            try:recorder.create(messages=[{'role':'user','content':'fictional'}])
            except Exception:self.fail('BaseException barrier was swallowed')
        self.assertEqual(len(recorder.requests),1)

    def test_real_chat_function_preserves_full_request_before_reply(self):
        source=HERE.parents[3]/'research/goal096/candidate-v56-grounding/src/agent/llm.py'
        tree=ast.parse(source.read_text());cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='LLMClient')
        module=ast.Module(body=[ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0),cls],type_ignores=[])
        namespace={'time':time};exec(compile(ast.fix_missing_locations(module),str(source),'exec'),namespace)
        recorder=M.RecordingTransport();client=namespace['LLMClient'].__new__(namespace['LLMClient'])
        client.model='fictional';client.client=types.SimpleNamespace(chat=types.SimpleNamespace(completions=recorder))
        messages=[{'role':'user','content':'fictional '*2000}];schema={'type':'json_schema','fictional':'unmodified'}
        with self.assertRaises(M.CaptureStop):client.chat(messages,temperature=.6,max_tokens=4096,thinking=True,seed=7,response_format=schema)
        request=recorder.requests[0]
        self.assertEqual(request['messages'],messages);self.assertEqual(request['response_format'],schema)
        self.assertEqual(request['extra_body'],{'chat_template_kwargs':{'enable_thinking':True},'top_k':64,'skip_special_tokens':False})
        self.assertEqual(request['seed'],7);self.assertEqual(request['max_tokens'],4096)

    def test_initial_metadata_rejects_repair_or_extra_attempt(self):
        rec={'attempts':[{'attempt_index':0,'mode':'initial','sample_index':0}],'example_audit':[]}
        self.assertEqual(M.initial_metadata(rec)['attempt_index'],0)
        for changed in ({'attempt_index':1,'mode':'repair','sample_index':0},{'attempt_index':0,'mode':'initial','sample_index':1}):
            with self.assertRaises(ValueError):M.initial_metadata({'attempts':[changed]})
        with self.assertRaises(ValueError):M.initial_metadata({'attempts':rec['attempts']*2})

    def test_io_denies_network_and_child_process_events(self):
        guard=M.IOFence(Path('/fictional/out'),Path('/fictional/raw/questions.jsonl'),[])
        for event in ('socket.__new__','socket.sendto','socket.gethostbyname','subprocess.Popen','os.fork','os.forkpty','os.posix_spawn','os.system','os.exec'):
            with self.assertRaises(M.Forbidden):guard(event,())

    def test_io_only_allows_output_writes_and_hash_only_raw_questions(self):
        guard=M.IOFence(Path('/fictional/out'),Path('/fictional/raw/questions.jsonl'),[])
        guard('open',('/fictional/out/request.json','w',0))
        for args in [('/fictional/source.py','w',0),('/fictional/raw/questions.jsonl','r',0),('/fictional/reference.json','r',0)]:
            with self.assertRaises(M.Forbidden):guard('open',args)
        guard.hashing=Path('/fictional/raw/questions.jsonl');guard('open',('/fictional/raw/questions.jsonl','rb',0))

    def test_index_requires_scoped_readonly_connection(self):
        opened=[]
        gate=M.IndexGate(lambda path,**kw:opened.append((path,kw)),{Path('/fictional/db')},[])
        with self.assertRaises(M.Forbidden):gate.connect('/fictional/db',read_only=True)
        gate.active=True
        with self.assertRaises(M.Forbidden):gate.connect('/fictional/db',read_only=False)
        with self.assertRaises(M.Forbidden):gate.connect('/other/db',read_only=True)
        gate.connect('/fictional/db',read_only=True,config={'enable_external_access':False})
        self.assertEqual(len(opened),1)

    def test_index_rejects_mutation_or_outside_phase(self):
        fake=types.SimpleNamespace(execute=lambda *a:None,fetchall=lambda:[('fictional',)],close=lambda:None)
        gate=M.IndexGate(None,set(),[]);gate.active=True;connection=M.IndexConnection(gate,fake)
        connection.execute('SELECT DISTINCT name FROM fictional');self.assertEqual(connection.fetchall(),[('fictional',)])
        connection.execute('DESCRIBE fictional')
        for sql in ('COPY fictional TO x','SELECT 1; DELETE FROM fictional','INSTALL x'):
            with self.assertRaises(M.Forbidden):connection.execute(sql)
        gate.active=False
        with self.assertRaises(M.Forbidden):connection.execute('SELECT name FROM fictional')


if __name__=='__main__':unittest.main()
