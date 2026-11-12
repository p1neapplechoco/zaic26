"""Fictional token arrays only; no real target/tokenizer/model/GPU execution."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import unittest

PATH=Path(__file__).with_name('raw_data.py')


def module():
    assert PATH.exists(),'raw-ID validation must exist without retokenization'
    spec=importlib.util.spec_from_file_location('raw_data',PATH);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


def row(i=0,p=4,t=5):
    sequence=[2,105]+[7]*(p-2)+[100,9,101]+[9]*(t-4)+[106]
    return dict(teacher_id='fictional-'+str(i),business_id='fictional-business',split='train',input_ids=sequence,
        attention_mask=[1]*len(sequence),labels=[-100]*p+sequence[p:],loss_positions=list(range(p,len(sequence))),
        prompt_tokens=p,target_tokens=t,provenance={'evidence_tier':'independent_raw_recalculation','labels_used':False})


class Controls(unittest.TestCase):
    def test_thought_final_channel_boundaries_cannot_be_dropped(self):
        m=module()
        for offset,value in [(0,101),(2,9)]:
            r=row();pos=r['prompt_tokens']+offset;r['input_ids'][pos]=r['labels'][pos]=value
            with self.subTest(offset=offset),self.assertRaises(ValueError):m.validate_row(r)

    def test_exact_full_prompt_mask_and_whole_continuation(self):
        m=module();r=row();self.assertIs(m.validate_row(r),r)
    def test_prompt_leak_hole_or_tail_rewrite_fails(self):
        m=module()
        for change in ('prompt','hole','tail','position'):
            r=row()
            if change=='prompt':r['labels'][0]=r['input_ids'][0]
            if change=='hole':r['labels'][-2]=-100
            if change=='tail':r['labels'][-2]=88
            if change=='position':r['loss_positions']=r['loss_positions'][1:]
            with self.subTest(change=change),self.assertRaises(ValueError):m.validate_row(r)
    def test_no_truncation_appended_terminal_or_8k_limit(self):
        m=module();self.assertIsNotNone(m.validate_row(row(p=9000,t=8)))
        for r in (row(p=16380,t=8),row()):
            if len(r['input_ids'])<16384:r['input_ids'][-1]=1;r['labels'][-1]=1
            with self.assertRaises(ValueError):m.validate_row(r)
        r=row();r['input_ids'][-2]=106;r['labels'][-2]=106
        with self.assertRaises(ValueError):m.validate_row(r)
    def test_typed_ids_split_and_attention_cannot_be_repaired(self):
        m=module()
        for change in ('bool','range','validation','attention','prompt_zero'):
            r=row()
            if change=='bool':r['input_ids'][0]=True
            if change=='range':r['input_ids'][0]=262144
            if change=='validation':r['split']='validation'
            if change=='attention':r['attention_mask'][0]=0
            if change=='prompt_zero':r['prompt_tokens']=0
            with self.subTest(change=change),self.assertRaises(ValueError):m.validate_row(r)
    def test_longest_total_and_longest_continuation_both_selected_without_duplicates(self):
        m=module();rows=[row(0,p=20,t=5),row(1,p=4,t=10),row(2,p=6,t=4)]
        self.assertEqual([r['teacher_id'] for r in m.preflight_rows(rows)],['fictional-0','fictional-1'])
        self.assertEqual(len(m.preflight_rows([row()])),1)


if __name__=='__main__':unittest.main()
