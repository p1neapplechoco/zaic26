"""Fictional review/grade/eligibility joins; no real target or reference is read."""
import importlib.util
from pathlib import Path
import unittest

p = Path(__file__).with_name('prepare_export.py')
s = importlib.util.spec_from_file_location('registry_preparation', p)
m = importlib.util.module_from_spec(s)
s.loader.exec_module(m)


def fixture():
    rows = [dict(id=f'fiction-{i}', business_id='fictional-shop', fold='train',
                 question_sha256=str(i), context_sha256=str(i), tags=[]) for i in range(5)]
    eligibility = {r['id']: r | dict(training_allowed=True, protected_ID=False, protected_context_copy=False) for r in rows}
    scope = {'fiction-0': {'decision': 'SCOPE_AND_THOUGHT_SUPPORTED'}, 'fiction-1': {'decision': 'QUARANTINE'},
             'fiction-3': {'decision': 'SCOPE_AND_THOUGHT_SUPPORTED'}}
    priority = {'fiction-2': dict(source_answer_alignment='matches', reasoning_semantics='supported_no_contradiction_found', source_quarantine_preserved=False)}
    grades = {r['id']: dict(initial_sample_score=1, sample_status='answered', business_id=r['business_id']) for r in rows}
    return rows, eligibility, scope, priority, 'fiction-0', grades


class RegistryTests(unittest.TestCase):
    def test_only_prior_reviewed_cases_enter_and_historical_raw_preferred(self):
        out = m.choose(*fixture())
        self.assertEqual(out['selected'], {'fiction-0': 'historical_raw', 'fiction-2': 'priority_raw', 'fiction-3': 'TRAIN_reference'})
        self.assertEqual(set(out['quarantine']), {'fiction-1', 'fiction-4'})

    def test_grade_does_not_promote_quarantine_and_full_thought_is_required(self):
        args = list(fixture())
        args[3]['fiction-1'] = dict(source_answer_alignment='matches', reasoning_semantics='supported_no_contradiction_found', source_quarantine_preserved=False)
        args[3]['fiction-2']['reasoning_semantics'] = 'ambiguous'
        args[5]['fiction-3']['initial_sample_score'] = -1
        out = m.choose(*args)
        self.assertEqual(out['selected'], {'fiction-0': 'historical_raw'})
        self.assertEqual(len(out['quarantine']), 4)

    def test_no_nonanswered_nonTRAIN_or_unknown_protected_row_can_enter(self):
        for change in [('sample_status', 'failed'), ('fold', 'validation'), ('protected_ID', None), ('protected_context_copy', True)]:
            args = list(fixture())
            key, value = change
            (args[5] if key == 'sample_status' else args[1])['fiction-0'][key] = value
            out = m.choose(*args)
            self.assertNotIn('fiction-0', out['selected'])
            self.assertIn('fiction-0', out['quarantine'])


if __name__ == '__main__':
    unittest.main()
