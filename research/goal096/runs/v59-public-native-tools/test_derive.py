"""Source-only derivation checks; never runs the public entry or SDK."""
import ast
import importlib.util
from pathlib import Path
import unittest
HERE=Path(__file__).resolve().parent
def module():
 p=HERE/'derive.py';assert p.exists(),'deriver missing';s=importlib.util.spec_from_file_location('derive',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
class Controls(unittest.TestCase):
 def test_executed_generation_and_journal_tail_changes_only_scoping_wrappers(self):
  m=module();parent=HERE.parent/'v56-public-native-tools/sealed-v1/tools/full_public.py';text=m.derive(parent,'a'*64)
  ast.parse(text);self.assertIn('BINDING = None',text);self.assertIn('gate.fenced_llm(LLMClient, args.base_url, MODEL)',text)
  marker='    os.environ[\'MODEL_REVISION\']';before=marker+parent.read_text().split(marker)[1];after=marker+text.split(marker)[1]
  after=after.replace('gate.fenced_llm(LLMClient, args.base_url, MODEL)','LLMClient(args.base_url, MODEL)').replace('gate.runtime_observation(runtime_observation, llm, service)','runtime_observation(llm, service)').replace('gate.artifact_snapshot(artifact_snapshot, root,','artifact_snapshot(root,').replace('\n    pipe = gate.scope_pipeline(pipe)','').replace('gate.build_identity(build_run_identity,','build_run_identity(')
  self.assertEqual(ast.dump(ast.parse('def tail():\n'+before)),ast.dump(ast.parse('def tail():\n'+after)))
  self.assertNotIn('CAPTURE',text);self.assertNotIn('initial_parity',text)
 def test_reference_and_all_original_execution_controls_stay_fixed(self):
  m=module();text=m.derive(HERE.parent/'v56-public-native-tools/sealed-v1/tools/full_public.py','a'*64)
  for span in ["gold=None",'strict_records(history, questions',"check_canonical(read(records_path)","range(args.infra_retries + 1)","--workers', type=int, default=32","--server-max-num-seqs', type=int, default=48","--infra-retries', type=int, default=2",'public_answers.exists()','gate.check_preflight()','gate.install_readonly()']:
   with self.subTest(span=span):self.assertIn(span,text)
  with self.assertRaises(ValueError):m.replace('unreviewed','expected','new')
 def test_source_only_preflight_exercises_identity_hashing_without_model_info_or_run_claim(self):
  m=module();text=m.derive(HERE.parent/'v56-public-native-tools/sealed-v1/tools/full_public.py','a'*64)
  prefix=text.split('    if args.check_inputs:')[1].split('        return 0')[0]
  self.assertIn('gate.build_identity(build_run_identity, split, questions, cfg, MODEL',prefix)
  self.assertIn('model_info=None',prefix);self.assertIn("'identity_hash_probe_no_generation': True",prefix)
  self.assertNotIn("'run_id':",prefix)
if __name__=='__main__':unittest.main()
