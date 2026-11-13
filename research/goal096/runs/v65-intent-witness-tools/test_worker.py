"""Fictional controls only; no actual data, DB, model or network."""
import ast,copy,hashlib,importlib.util,json,pathlib,types,unittest
HERE=pathlib.Path(__file__).resolve().parent
ROOT=HERE.parents[3]
def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
w=module('witness',HERE/'worker.py');spans=module('spans',HERE/'json_spans.py')
Q={'id':'fictional-q','business_id':'fictional-dev','question':'Số ngày làm việc của từng thợ?','as_of_date':'2049-05-16'}
class Controls(unittest.TestCase):
    def test_DEV_header_selection_keeps_HOLDOUT_values_opaque(self):
        opaque='{"question":INVALID,"as_of_date":INVALID,"id":"held","business_id":"fictional-holdout"}'
        rows,meta=w.select_dev([opaque,json.dumps(Q)],{'fictional-dev'},{'fictional-holdout'},spans)
        self.assertEqual(rows,[Q]);self.assertEqual(meta['holdout_headers'],1)
        for bad in [json.dumps(Q),'{"id":"dup","id":"other","business_id":"fictional-dev","question":"x","as_of_date":"x"}']:
            with self.assertRaises(Exception):w.select_dev([json.dumps(Q),bad],{'fictional-dev'},{'fictional-holdout'},spans)
        with self.assertRaises(Exception):w.select_dev([json.dumps({**Q,'answer':'forbidden'})],{'fictional-dev'},{'fictional-holdout'},spans)
        with self.assertRaises(Exception):w.select_dev([opaque+' trailing',json.dumps(Q)],{'fictional-dev'},{'fictional-holdout'},spans)
    def test_exact_held_intent_AST_and_original_arguments(self):
        paths=[ROOT/'outputs/worktrees'/n/'src/plan/pipeline.py' for n in ['v64-modifier-ownership','v65-workday-grouping']]
        methods=[w.intent_method(p) for p in paths]
        self.assertEqual(ast.dump(methods[0],include_attributes=False),ast.dump(methods[1],include_attributes=False))
        seen=[];contract={'fields':{}};profile={};names=object()
        def capture(*a,**k):seen.append((a,k));return contract
        ns=dict(question_evidence=capture,enabled_measures=lambda *a:['active_days'],surface_measures=lambda m,*a:m,approved_ranking_criteria=lambda *a:{})
        f=w.compile_intent(methods[0],paths[0],ns)
        fake=types.SimpleNamespace(_sem_names=lambda b:(types.SimpleNamespace(profile=profile,status='ok'),names),rulebook='fictional',cal=None,comparisons={'pct_vs'},llm=w.NoModel())
        cfg=types.SimpleNamespace(intent_checks=True,retrieval='lexical',extended_tools=True,intent_source='deterministic')
        self.assertEqual(f(fake,Q,cfg),(contract,None));self.assertEqual(fake.llm.attempts,0)
        self.assertEqual(seen,[((Q['question'],names,profile),dict(as_of=Q['as_of_date'],calendar=None,shift_policy=True,ranking_criteria={}))])
    def test_full_field_signature_detects_proof_change_without_literals(self):
        c={'fields':{'grouping':{'state':'known','value':'staff','evidence':[{'source':'question','text':'fictional phrase','start':0,'end':17}]}}}
        d=copy.deepcopy(c);d['fields']['grouping']['evidence'][0]['end']=18
        a=w.field_signatures(c);b=w.field_signatures(d)
        self.assertEqual(a['grouping']['value_sha256'],b['grouping']['value_sha256'])
        self.assertNotEqual(a['grouping']['entry_sha256'],b['grouping']['entry_sha256'])
        self.assertNotIn('fictional phrase',json.dumps(a));self.assertNotIn('staff',json.dumps(a))
        row=dict(id_sha256=w.digest(Q['id']),business_id_sha256=w.digest(Q['business_id']),question_identity_sha256=w.digest(Q),fields=a)
        left=dict(status=w.STATUS,version='V64',source=w.SOURCES['V64'],binding_sha256='f'*64,context_identity_sha256='a'*64,method_AST_sha256='b'*64,rows=[row],
            counts={'DEV_bodies_decoded':1},protected_snapshot={'unchanged':True,'before_sha256':'c'*64,'after_sha256':'c'*64},
            blocked_calls=[],model_calls=0,PUBLIC_HOLDOUT_or_reference_bodies_decoded=0,V65_preparation_or_full_gate_claimed=False,accuracy_claimed=False)
        right={**left,'version':'V65','source':w.SOURCES['V65'],'rows':[{**row,'fields':b}]}
        result=w.compare(left,right)
        self.assertEqual(result['changed_contracts'],1);self.assertEqual(result['changed_fields'],{'grouping':1})
        self.assertNotIn(Q['question'],json.dumps(result))
        with self.assertRaises(Exception):w.compare(left,{**right,'rows':[]})
        with self.assertRaises(Exception):w.compare(left,{**right,'status':'failed'})
        with self.assertRaises(Exception):w.compare(left,{**right,'model_calls':1})
    def test_pending_binding_refusal_and_existing_guard_boundaries(self):
        with self.assertRaises(Exception):w.check_binding({'status':'PENDING_ROOT_BINDING'})
        stage={'status':'EXACT_V65_SOURCE_STAGED_ONLY_NOT_NATIVE_FULL_GATE','source_commit':w.SOURCES['V65']['commit'],
            'source59_sha256':w.SOURCES['V65']['source_freeze_sha256'],'archive_sha256':w.SOURCES['V65']['capsule_sha256'],
            'regular_members':312,'manifest_entries_verified':311,'source_files_verified':59,'native_full_gate_started':False,
            'model_calls':0,'question_or_reference_bodies_read':0,'source_only_compatibility_diagnostic_may_bind_separately':True}
        w.check_stage(stage)
        with self.assertRaises(Exception):w.check_stage({**stage,'native_full_gate_started':True})
        with self.assertRaises(Exception):w.check_stage({**stage,'source59_sha256':'0'*64})
        g=module('guards',HERE/'guards.py');hits=[]
        with self.assertRaises(Exception):g.ImportFence(hits).find_spec('openai',None)
        with self.assertRaises(Exception):g.IOFence(HERE/'out',HERE/'questions.jsonl',hits)('open',(str(HERE/'answers.jsonl'),'r',0))
        with self.assertRaises(Exception):g.IndexFence(lambda *a,**k:None,{HERE/'fictional.sem.duckdb'},hits).connect(HERE/'fictional.sem.duckdb',read_only=True)
        n=w.NoModel()
        with self.assertRaises(BaseException):n.chat([])
        self.assertEqual(n.attempts,1)
if __name__=='__main__':unittest.main()
