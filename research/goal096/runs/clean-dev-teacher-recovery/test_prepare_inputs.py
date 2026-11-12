"""Fictional structural/filter controls; no real bodies or native calls."""
import importlib.util
import json
from pathlib import Path
import unittest

P=Path(__file__).with_name('prepare_inputs.py')
S=importlib.util.spec_from_file_location('prepare_inputs',P)
M=importlib.util.module_from_spec(S);S.loader.exec_module(M)


class PrepareInputTests(unittest.TestCase):
    def question(self,qid='t',biz='train',text='fictional input'):
        return dict(id=qid,business_id=biz,question=text,as_of_date='2031-03-07')

    def test_skipped_body_and_DEV_answer_stay_opaque(self):
        rows=['{"id":"h","business_id":"hold","question":"\\q","prediction":"\\q"}\n',
            json.dumps(self.question())[:-1]+',"prediction":"\\q"}\n']
        selected,counters=M.project_questions(rows,{'train'},{'hold'})
        self.assertEqual(selected,[self.question()])
        self.assertEqual(counters,{'DEV_inputs_projected':1,'HOLDOUT_bodies_opaque':1})

    def test_duplicate_identity_and_foreign_business_fail(self):
        row=json.dumps(self.question())+'\n'
        with self.assertRaises(ValueError):M.project_questions([row,row],{'train'},{'hold'})
        with self.assertRaises(ValueError):M.project_questions([row],{'other'},{'hold'})

    def test_duplicate_protected_context_cannot_become_training(self):
        protected=self.question('p');copy=self.question('copy');clean=self.question('clean',text='other fictional input')
        rows=[protected,copy,clean,self.question('v','val')]
        manifest,eligible=M.make_universe(rows,{'train'},{'val'},{'p'})
        self.assertEqual({x['id'] for x in eligible},{'clean','v'})
        self.assertEqual(len(manifest),3)
        self.assertFalse(next(x for x in manifest if x['id']=='copy')['training_allowed'])
        self.assertEqual(next(x for x in manifest if x['id']=='v')['fold'],'validation')

    def test_validation_protected_question_is_kept(self):
        q=self.question('v','val');manifest,eligible=M.make_universe([q],{'train'},{'val'},{'v'})
        self.assertEqual(eligible,[q]);self.assertEqual(len(manifest),1)

    def test_view_restricts_business_and_all_protected_context_copies(self):
        p=self.question('p');copy=self.question('copy');clean=self.question('c',text='clean fictional input')
        rows=[p,copy,clean,self.question('v','val')]
        demo=lambda q:json.dumps({k:v for k,v in q.items() if k!='id'}|{'plan':{'type':'fictional'}})+'\n'
        source=[demo(p),demo(copy),demo(clean),demo(rows[-1])]
        kept,audit=M.make_view(source,{'train'},rows,{'p'})
        self.assertEqual(kept,[source[2]])
        self.assertEqual([a['reason'] for a in audit],['protected_context','protected_context','retained','outside_train_businesses'])

    def test_unmapped_demo_is_excluded_without_inventing_lineage(self):
        row={'as_of_date':'2031-03-07','business_id':'train','question':'unmapped','plan':{'type':'fictional'}}
        kept,audit=M.make_view([json.dumps(row)+'\n'],{'train'},[],set())
        self.assertEqual(kept,[]);self.assertEqual(audit[0]['reason'],'unmapped_DEV_context')


if __name__=='__main__':unittest.main()
