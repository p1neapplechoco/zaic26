"""Fictional serialization controls; no DB, SDK, model, native or reference calls."""
import ast
from datetime import date,datetime,timezone
from decimal import Decimal
import importlib.util
import json
from pathlib import Path
import types
import unittest

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('recovery_serialization',HERE/'serialization.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
serialize_record=module.serialize_record

class SerializationTests(unittest.TestCase):
    def test_actual_compiler_trace_roundtrips_recognized_types_without_mutation(self):
        source=HERE.parents[3]/'research/goal096/candidate-v56-grounding/src/plan/compiler.py'
        tree=ast.parse(source.read_text());run=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='run')
        function=ast.Module(body=[ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0),run],type_ignores=[])
        dates=[date(2042,2,9),datetime(2042,2,9,3,4,5,123456,tzinfo=timezone.utc)]
        exact=Decimal('9007199254740993.125');params=[*dates,exact];rows=[(dates[0],dates[1],exact,7)]
        events=[]
        class Timer:
            def __init__(self,seconds,callback):self.callback=callback;events.append(('timer',seconds))
            def start(self):events.append('start');self.callback()
            def cancel(self):events.append('cancel')
        connection=types.SimpleNamespace(execute=lambda *args:connection,fetchall=lambda:rows,
            interrupt=lambda:events.append('interrupt'),close=lambda:events.append('close'))
        namespace={'threading':types.SimpleNamespace(Timer=Timer)}
        exec(compile(ast.fix_missing_locations(function),str(source),'exec'),namespace)
        trace=[];answer_rows=namespace['run'](types.SimpleNamespace(connect=lambda:connection),types.SimpleNamespace(sql='SELECT value FROM fictional',params=params),trace=trace)
        record={'answer':{'type':'number','answer':7},'plans':[{'type':'number','measure':'revenue','period':{'kind':'day','date':'2042-02-09'}}],'sql':trace}
        decoded=json.loads(serialize_record(record))
        self.assertEqual(answer_rows,rows);self.assertEqual(decoded,json.loads(json.dumps(record,default=str)))
        self.assertEqual(decoded['sql'][0]['params'],[str(v) for v in params])
        self.assertEqual(decoded['sql'][0]['rows'][0][-1],7)
        self.assertIs(record['sql'][0]['params'][0],dates[0]);self.assertIs(record['sql'][0]['rows'][0][2],exact)
        self.assertIn('interrupt',events);self.assertIn('cancel',events);self.assertIn('close',events)

    def test_nested_trace_values_only_and_unicode_preserved(self):
        record={'answer':{'type':'string','answer':'Khách thử'},'plans':[],'sql':[{'params':{'nested':(date(2042,2,9),Decimal('1E+4'))}}]}
        value=json.loads(serialize_record(record));self.assertEqual(value['sql'][0]['params']['nested'],['2042-02-09','1E+4'])
        self.assertEqual(value['answer'],record['answer'])

    def test_typed_values_outside_sql_are_not_silently_stringified(self):
        for key,value in [('answer',Decimal('1.125')),('plans',[{'value':Decimal('2.5')}]),('metadata',date(2042,2,9))]:
            with self.subTest(key=key),self.assertRaises(TypeError):serialize_record({key:value,'sql':[]})

    def test_unexpected_objects_rejected_in_every_scope(self):
        for record in [{'answer':object(),'sql':[]},{'sql':[{'params':[object()]}]}]:
            with self.subTest(record=type(record).__name__),self.assertRaises(TypeError):serialize_record(record)

    def test_nonfinite_json_numbers_rejected(self):
        for value in [float('nan'),float('inf'),float('-inf')]:
            for record in [{'answer':value,'sql':[]},{'sql':[{'rows':[[value]]}]}]:
                with self.subTest(value=str(value)),self.assertRaises(ValueError):serialize_record(record)

    def test_record_without_trace_is_unchanged(self):
        record={'answer':{'type':'boolean','answer':False},'plans':[]}
        self.assertEqual(json.loads(serialize_record(record)),record)
        self.assertNotIn('sql',record)

if __name__=='__main__':unittest.main()
