"""Source-native regressions; rebuilt CSV cache, real solve/compiler/engine."""
import csv
import importlib
import json
import os
from pathlib import Path
import shutil
import sys
import unittest

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
SOURCE=Path(os.environ.get('DERIVED_COHORT_SOURCE',ROOT/'research/goal096/frozen-v46'))
sys.path.insert(0,str(SOURCE))
from src.agent.data_layer import build_business_db
from src.plan.semantic import build_semantic
from src.plan.pipeline import PlanPipeline,PlanConfig
from src.plan.examples import ExamplePool
from src.plan.engine import evaluate
from src.plan.names import NameIndex
from src.plan.periods import load_calendar
from src.plan.source_facts import requested_source_facts,verify_source_fact
import duckdb

class PlanChat:
    """Fixed authored plan transport; no model/network, real pipeline evaluation."""
    def __init__(self,plan):self.plan=plan
    def chat(self,messages,**kwargs):
        return dict(content=json.dumps(self.plan,ensure_ascii=False),finish_reason='stop',prompt_tokens=1,completion_tokens=1,latency_s=0)

RX_PLAN=dict(type='number',measure='revenue',period=dict(kind='month',month='2047-06'),where=[dict(field='rx',value=False)])
QUESTION='Tính tiền bán tháng sáu năm 2047 của tất cả sản phẩm ngoài nhóm được đánh dấu kê đơn?'

class DerivedCohort(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        mode='candidate' if SOURCE.name=='candidate' else 'baseline'
        cls.work=HERE/'rebuilt'/mode/('duckdb-'+duckdb.__version__)
        cls.work.mkdir(parents=True,exist_ok=True)
        original=ROOT/'local/goal096-sft-export-v45/synth_dispensary_validation/split'
        cls.split=cls.work/'split';shutil.copytree(original,cls.split,dirs_exist_ok=True)
        cls.biz='synth_dispensary_validation'
        # Rebuild from source CSVs; never copy a DuckDB file from another version.
        cls.db=build_business_db(cls.split/'data'/cls.biz,cls.work/'raw',cls.split/'calendar.csv')
        readme=(cls.split/'data'/cls.biz/'README.md').read_text()
        cls.sem=build_semantic(cls.biz,cls.db,readme,cls.work/'semantic')
        assert cls.sem.status=='ok',cls.sem.checks
        cls.readme=readme
        cls.group_biz='fictional_group_cohort'
        group_dir=cls.split/'data'/cls.group_biz
        shutil.copytree(cls.split/'data'/cls.biz,group_dir,dirs_exist_ok=True)
        catalog=group_dir/'Formulations.csv'
        with catalog.open(newline='') as f:rows=list(csv.DictReader(f))
        for row in rows:row['item_group']='Được chọn' if row['item_id'] in {'LM2','LM3'} else 'Khác'
        with catalog.open('w',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
        group_readme=readme.replace('- **ingredient**: hoạt chất của thuốc','- **ingredient**: hoạt chất của thuốc\n- **item_group**: nhóm hàng')
        (group_dir/'README.md').write_text(group_readme)
        cls.group_db=build_business_db(group_dir,cls.work/'raw',cls.split/'calendar.csv')
        cls.group_sem=build_semantic(cls.group_biz,cls.group_db,group_readme,cls.work/'semantic')
        assert cls.group_sem.status=='ok',cls.group_sem.checks
        cls.cfg=PlanConfig(n_samples=2,n_examples=0,max_repairs=0,early_stop=False,intent_checks=True,source_fact_checks=True,extended_tools=True,structured_output=True)
        cls.evidence=[]
    @classmethod
    def tearDownClass(cls):
        (HERE/(('candidate' if SOURCE.name=='candidate' else 'baseline')+'-pipeline-records.json')).write_text(json.dumps(dict(source_root=str(SOURCE),duckdb_version=duckdb.__version__,records=cls.evidence),ensure_ascii=False,indent=2,default=str))
    def solve(self,question,plan=RX_PLAN,*,group=False):
        biz=self.group_biz if group else self.biz;db=self.group_db if group else self.db
        pipe=PlanPipeline(self.split,{biz:db},self.work/'semantic',PlanChat(plan),ExamplePool([]))
        q=dict(id='fictional-derived-cohort',business_id=biz,question=question,as_of_date='2047-06-30')
        result=pipe.solve(q,self.cfg,{},2,0)
        self.evidence.append(dict(question=question,plan=plan,record=result))
        return result
    def test_exact_original_request_returns_real_business_answer(self):
        result=self.solve(QUESTION)
        self.assertEqual(result['prediction'],{'type':'number','answer':920000},result)
        self.assertNotEqual(result['status'],'source_verified')
    def test_author_plan_is_executable_before_binding_fix(self):
        result=evaluate(RX_PLAN,self.sem,NameIndex.from_semantic(self.sem),'2047-06-30',load_calendar(str(self.split/'calendar.csv')))
        self.assertEqual(result,{'type':'number','answer':920000})
    def test_passive_relative_cohorts_are_not_stored_group_requirements(self):
        for q in ['Tiền bán nhóm được lọc theo hoạt chất là bao nhiêu?',
                  'Tiền bán nhóm sản phẩm được xác định theo số lượng là bao nhiêu?',
                  'Nhóm khách được lựa chọn theo tổng chi tiêu mua bao nhiêu tiền?']:
            with self.subTest(question=q):self.assertFalse({'item_group','customer_group'} & set(requested_source_facts(q)))
    def test_separate_literal_group_requirement_survives_a_passive_cohort(self):
        q='Doanh thu tháng 6/2047 của nhóm Chăm sóc và của nhóm được đánh dấu kê đơn là bao nhiêu?'
        result=self.solve(q)
        self.assertEqual(result['prediction'],{'type':'unanswerable'},result)
        self.assertTrue(any(c['fact']=='item_group' and c['decision']=='absent' for c in result['source_fact_certificates']))
    def test_active_relative_cohort_behavior_is_preserved(self):
        self.assertNotIn('item_group',requested_source_facts('Nhóm có cờ riêng bán bao nhiêu tiền?'))
    def test_literal_missing_catalog_group_still_returns_source_verified_ua(self):
        result=self.solve('Doanh thu tháng 6/2047 của nhóm Chăm sóc là bao nhiêu?')
        self.assertEqual(result['prediction'],{'type':'unanswerable'},result)
        self.assertEqual(result['status'],'source_verified')
        self.assertEqual(result['source_fact_certificates'][0]['fact'],'item_group')
    def test_quoted_literal_passive_words_remain_an_executable_stored_group(self):
        plan=dict(type='number',measure='revenue',period=dict(kind='month',month='2047-06'),where=[dict(field='item_group',value='Được chọn')])
        result=self.solve('Doanh thu tháng 6/2047 của nhóm “Được chọn” là bao nhiêu?',plan,group=True)
        self.assertEqual(result['prediction'],{'type':'number','answer':660000},result)
    def test_literal_recorded_group_remains_present_and_executes(self):
        plan=dict(type='number',measure='revenue',period=dict(kind='month',month='2047-06'),where=[dict(field='item_group',value='Khác')])
        result=self.solve('Doanh thu tháng 6/2047 của nhóm Khác là bao nhiêu?',plan,group=True)
        self.assertEqual(result['prediction'],{'type':'number','answer':540000},result)
        self.assertTrue(any(c['fact']=='item_group' and c['decision']=='present' for c in result['source_fact_certificates']))
    def test_unrelated_unknown_attributes_do_not_gain_absence_certificates(self):
        q='Tiền bán nhóm được phân loại theo độ tinh khiết cao là bao nhiêu?'
        cert=verify_source_fact(q,'item_group',db_path=self.db,readme_text=self.readme,profile=self.sem.profile)
        self.assertEqual(cert['decision'],'unbound',cert)
        result=self.solve(q,dict(type='unsupported',reason='purity is not recorded'))
        self.assertIsNone(result['prediction'],result)
        self.assertNotEqual(result['status'],'source_verified')
    def test_negated_group_mention_stays_unbound(self):
        self.assertNotIn('item_group',requested_source_facts('Không cần nhóm hàng; doanh thu bao nhiêu?'))
    def test_actual_medical_suitability_requirement_is_preserved(self):
        q='Thuốc được kê đơn có an toàn cho bà bầu không?'
        self.assertIn('medical_suitability',requested_source_facts(q))
        result=self.solve(q)
        self.assertEqual(result['prediction'],{'type':'unanswerable'},result)
        self.assertTrue(any(c['fact']=='medical_suitability' and c['decision']=='absent' for c in result['source_fact_certificates']))
    def test_genuine_absent_customer_group_fact_is_preserved(self):
        q='Doanh thu tháng 6/2047 của nhóm khách sỉ là bao nhiêu?'
        result=self.solve(q)
        self.assertEqual(result['prediction'],{'type':'unanswerable'},result)
        self.assertTrue(any(c['fact']=='customer_group' and c['decision']=='absent' for c in result['source_fact_certificates']))

if __name__=='__main__':unittest.main(verbosity=2)
