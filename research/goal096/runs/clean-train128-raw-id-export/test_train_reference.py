"""Four fictional boundary controls; no real reference, prompt, target or model reads."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from test_exporter import fixture, args, blob, h

PATH = Path(__file__).with_name('exporter_train_reference.py')
SPEC = importlib.util.spec_from_file_location('train_reference_export', PATH)
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)
TIER = 'semantic_source_binding_plus_TRAIN_reference'
REFERENCE = h('fictional frozen training reference')


def reference_fixture():
    f = fixture()
    entry = f['registry']['entries']['fiction_0']
    cert = json.loads(f['proofs'][entry['certificate_sha256']])
    for key in ['protected_inputs_unchanged', 'labels_references_other_QA_or_scoring_used', 'replay_matches_independent_result']:
        cert.pop(key)
    cert.update(evidence_tier=TIER, labels_used=True, independent_raw_recalculation=False,
                context_sha256=f['cohort']['selected_rows'][0]['context_sha256'],
                full_scope_reviewed=True, full_thought_supported=True, source_pins_unchanged=True,
                reference_scope='selected_TRAIN_cohort_only', reference_sha256=REFERENCE,
                comparison_after_all_acquisition_terminal=True, typed_reference_match=True)
    replace_certificate(f, cert)
    return f


def replace_certificate(f, cert):
    value = blob(cert)
    f['registry']['entries']['fiction_0']['certificate_sha256'] = m.sha(value)
    f['proofs'][m.sha(value)] = value


def changed_certificate(f, key, value):
    entry = f['registry']['entries']['fiction_0']
    cert = json.loads(f['proofs'][entry['certificate_sha256']])
    cert[key] = value
    replace_certificate(f, cert)


def supplied_args(f):
    values = list(args(f))
    values[-1]['training_reference_sha256'] = REFERENCE
    return values


class ReferenceTierTests(unittest.TestCase):
    def test_honest_reference_tier_preserves_exact_sequence_and_old_strict_tier(self):
        try:
            data = m.assemble_dataset(*supplied_args(reference_fixture()))
        except m.IntegrityError as exc:
            self.fail('new reference certificate was rejected: '+str(exc))
        row = data['rows'][0]
        self.assertEqual(row['input_ids'], [2, 105, 9, 106, 105, 7, 100, 8, 101, 9, 106])
        self.assertEqual(row['labels'], [-100]*6+[100, 8, 101, 9, 106])
        self.assertEqual(row['provenance']['evidence_tier'], TIER)
        self.assertIs(row['provenance']['labels_used'], True)
        self.assertEqual(row['provenance']['training_reference_sha256'], REFERENCE)
        self.assertEqual(data['manifest']['accepted_by_evidence_tier'], {TIER: 1})
        self.assertEqual(len(data['quarantine']), 127)
        old = m.assemble_dataset(*args(fixture()))
        self.assertEqual(old['manifest']['accepted'], 1)
        self.assertEqual(old['rows'][0]['provenance']['evidence_tier'], 'independent_raw_recalculation')
        self.assertIs(old['rows'][0]['provenance']['labels_used'], False)

    def test_reference_scope_hash_and_label_declarations_fail_closed(self):
        f = reference_fixture()
        with self.assertRaisesRegex(m.IntegrityError, 'training_reference_identity'):
            m.assemble_dataset(*args(f))
        for key, value in [('reference_sha256', h('different reference')), ('reference_scope', 'PUBLIC'),
                           ('reference_scope', 'HOLDOUT'), ('reference_scope', 'unknown'), ('labels_used', False),
                           ('labels_used', 1), ('independent_raw_recalculation', True),
                           ('replay_matches_independent_result', True), ('labels_references_other_QA_or_scoring_used', False)]:
            f = reference_fixture()
            changed_certificate(f, key, value)
            with self.subTest(key=key, value=value), self.assertRaisesRegex(m.IntegrityError, 'TRAIN_reference_certificate'):
                m.assemble_dataset(*supplied_args(f))
        for key, value in [('evidence_tier', 'unknown'), ('labels_used', True)]:
            f = fixture()
            changed_certificate(f, key, value)
            with self.subTest(raw_declaration=key), self.assertRaises(m.IntegrityError):
                m.assemble_dataset(*args(f))

    def test_full_context_semantics_and_terminal_phase_cannot_be_partial(self):
        for key, value in [('context_sha256', h('other context')), ('full_scope_reviewed', False),
                           ('full_thought_supported', False), ('source_pins_unchanged', False),
                           ('comparison_after_all_acquisition_terminal', False), ('typed_reference_match', False)]:
            f = reference_fixture()
            changed_certificate(f, key, value)
            with self.subTest(key=key), self.assertRaisesRegex(m.IntegrityError, 'TRAIN_reference_certificate'):
                m.assemble_dataset(*supplied_args(f))

    def test_invalid_reference_proof_cannot_write_and_unresolved_keeps128(self):
        f = reference_fixture()
        f['registry']['entries']['fiction_0']['decision'] = 'unresolved'
        data = m.assemble_dataset(*supplied_args(f))
        self.assertEqual((len(data['rows']), len(data['quarantine'])), (0, 128))
        f = reference_fixture()
        changed_certificate(f, 'typed_reference_match', False)
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            protected = base/'fictional-proof.json'
            protected.write_text('{}')
            target = base/'out'
            with self.assertRaisesRegex(m.IntegrityError, 'TRAIN_reference_certificate'):
                m.export_dataset(target, *supplied_args(f), protected_paths=[protected])
            self.assertFalse(target.exists())


if __name__ == '__main__':
    unittest.main()
