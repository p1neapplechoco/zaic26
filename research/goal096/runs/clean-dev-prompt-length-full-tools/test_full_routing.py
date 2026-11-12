"""Fictional full-universe metadata only; no bodies/native/tokenizer calls."""
import importlib.util
from pathlib import Path
import unittest

P=Path(__file__).with_name('measure.py');S=importlib.util.spec_from_file_location('fullmeasure',P)
M=importlib.util.module_from_spec(S);S.loader.exec_module(M)


class FullRoutingTests(unittest.TestCase):
    def cohort(self):
        rows=[dict(id='fictional-'+str(i).zfill(4),business_id='fictional-shop',fold='train' if i<1414 else 'validation',
            question_sha256=str(i),route='captured_initial_transport') for i in range(1808)]
        expected=[{k:r[k] for k in ('id','business_id','fold','question_sha256')} for r in rows]
        data=dict(rows=rows,selected_for_capture=1808,complete_selected_request_capture=True,
            route_counts={'captured_initial_transport':1808})
        return data,expected

    def test_all1808_metadata_and_bound_preserved(self):
        data,expected=self.cohort();selected,counts=M.validate_full_routing(data,expected)
        self.assertEqual(len(selected),1808);self.assertEqual(counts,{'captured_initial_transport':1808})

    def test_nochat_stays_in_denominator_and_route_counts(self):
        data,expected=self.cohort()
        for row in data['rows'][:4]:row['route']='no_chat_return';row['status']='guarded'
        data.update(complete_selected_request_capture=False,route_counts={'captured_initial_transport':1804,'no_chat_return':4})
        selected,counts=M.validate_full_routing(data,expected)
        self.assertEqual(len(data['rows']),1808);self.assertEqual(len(selected),1804);self.assertEqual(counts['no_chat_return'],4)

    def test_missing_duplicate_extra_or_changed_identity_fails(self):
        for mutation in ('missing','duplicate','extra','changed'):
            data,expected=self.cohort()
            if mutation=='missing':data['rows'].pop()
            if mutation=='duplicate':data['rows'][-1]=data['rows'][0]
            if mutation=='extra':data['rows'].append(dict(data['rows'][0],id='foreign'))
            if mutation=='changed':data['rows'][0]['question_sha256']='other'
            with self.assertRaises(ValueError):M.validate_full_routing(data,expected)

    def test_fold_drift_or_outside_pilot_route_fails(self):
        for field,value in [('fold','validation'),('route','outside_fixed_pilot')]:
            data,expected=self.cohort();data['rows'][0][field]=value
            with self.assertRaises(ValueError):M.validate_full_routing(data,expected)

    def test_false_complete_flag_or_false_counts_fails(self):
        for key,value in [('complete_selected_request_capture',False),('route_counts',{'captured_initial_transport':1807}),('selected_for_capture',1807)]:
            data,expected=self.cohort();data[key]=value
            with self.assertRaises(ValueError):M.validate_full_routing(data,expected)


if __name__=='__main__':unittest.main()
