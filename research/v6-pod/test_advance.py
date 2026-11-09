import importlib.util, json, os, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

P=Path(__file__).with_name('advance.py')
spec=importlib.util.spec_from_file_location('v6_advance',P); m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class Safety(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.r=object.__new__(m.Advance)
        self.r.out=self.root/'out';self.r.out.mkdir()
        self.r.baseline=self.root/'baseline';self.r.candidate=self.root/'candidate'
        self.r.train=self.r.baseline/'data/train';self.r.freeze_sha='frozen';self.r.freeze=self.root/'source-freeze.json'
        self.r.frozen={'candidate_source':{'src/plan/names.py':'sha'},'baseline_source':{'src/plan/names.py':'sha'}}
        self.r.unchanged=MagicMock();self.r.backup=MagicMock(return_value='private-sha')
        self.reports={}
        self.common={'config':{'early_stop':True},'model':{'revision':'pinned'},'runtime':{'workers':64},'examples':'same'}
        for arm in ['control','candidate']:
            m.write(self.r.out/f'{arm}.exit.json',{'exit_code':0})
            folder=self.root/arm
            self.reports[arm]={'selected_arm':arm,'arms':{arm:{'eligible':True,'output_dir':str(folder),'checkpoint_prefix':f'studies/{arm}'}}}
            m.write(folder/'dev.run.json',self.common)
            m.write(self.r.out/f'confirmation-{arm}.json',{'aggregate':{'correct':96,'wrong':4},'identity':dict(self.common,run_id=arm)})
        self.r.report=MagicMock(side_effect=lambda arm:self.reports[arm])
        self.r.phase=MagicMock(return_value={})
        self.collect=patch.object(m,'collect',return_value={'selected_arm':'candidate'}).start();self.addCleanup(patch.stopall)
        self.subprocess=patch.object(m.subprocess,'run',return_value=SimpleNamespace(returncode=0)).start()
    def public(self,bad=False):
        folder=self.r.baseline/'data/public_test';folder.mkdir(parents=True)
        qs=[{'id':f'p{i}','business_id':'b','question':'synthetic'} for i in range(1000)]
        (folder/'questions.jsonl').write_text(''.join(json.dumps(q)+'\n' for q in qs))
        work=self.root/'public-work';work.mkdir()
        rows=[{'id':q['id'],'type':'abstain'} for q in qs]
        if bad:rows[0]={'id':'p0','type':'number','answer':'garbage'}
        submission=self.root/'submission.jsonl';submission.write_text(''.join(json.dumps(q)+'\n' for q in rows))
        identity=dict(self.common,implementation=[['plan/names.py','sha']],questions=[m.question_digest(q) for q in qs])
        m.write(work/'records.run.json',identity)
        result={'public':{'status':'complete','complete_public':True,'preview':False,'limit':None,'submission':str(submission),'work_dir':str(work)}}
        self.r.phase.side_effect=lambda name,*args: result if name=='public-candidate' else {}
    def test_control_win_prevents_confirmation_and_public(self):
        self.collect.return_value={'selected_arm':'control'};self.r.run()
        self.r.phase.assert_not_called();self.assertFalse(m.read(self.r.out/'advance.exit.json')['new_public_file'])
    def test_confirmation_regression_prevents_public(self):
        p=self.r.out/'confirmation-candidate.json';data=m.read(p);data['aggregate']={'correct':95,'wrong':5};m.write(p,data)
        self.r.run();self.assertEqual(self.r.phase.call_count,2)
        self.assertFalse(m.read(self.r.out/'confirmation-gate.json')['public_authorized'])
    def test_success_runs_public_and_validates_release(self):
        self.public();self.r.run();self.assertEqual(self.r.phase.call_count,3)
        self.assertEqual(m.read(self.r.out/'release.json')['questions'],1000)
        self.assertTrue(m.read(self.r.out/'advance.exit.json')['new_public_file'])
    def test_confirmation_identity_mismatch_prevents_public(self):
        p=self.r.out/'confirmation-candidate.json';data=m.read(p);data['identity']['runtime']={'workers':32};m.write(p,data)
        with self.assertRaisesRegex(ValueError,'different inputs'):self.r.run()
        self.assertEqual(self.r.phase.call_count,2);self.assertFalse((self.r.out/'release.json').exists())
    def test_backup_failure_prevents_dependent_inference(self):
        self.r.backup.side_effect=RuntimeError('offline')
        with self.assertRaisesRegex(RuntimeError,'offline'):self.r.run()
        self.r.phase.assert_not_called()
    def test_invalid_public_type_prevents_release(self):
        self.public(bad=True)
        with self.assertRaisesRegex(ValueError,'invalid typed'):self.r.run()
        self.assertFalse((self.r.out/'release.json').exists())
    def test_stale_phase_receipt_rejected(self):
        self.r.command=MagicMock(return_value=['fake'])
        m.write(self.r.out/'phase-x.exit.json',{'freeze_sha256':'old','command':['fake'],'exit_code':0})
        with self.assertRaisesRegex(ValueError,'receipt identity'):m.Advance.phase(self.r,'x','candidate',[])
    def test_active_native_phase_not_duplicated(self):
        args=[s.decode() for s in Path(f'/proc/{os.getpid()}/cmdline').read_bytes().split(b'\0')[:-1]]
        self.r.command=MagicMock(return_value=args)
        (self.r.out/'phase-x.pid').write_text(str(os.getpid()))
        with self.assertRaisesRegex(ValueError,'still active'):m.Advance.phase(self.r,'x','candidate',[])
        self.assertFalse((self.r.out/'phase-x.log').exists())
    def fixture_confirmation(self):
        r=self.r; r.report=MagicMock(side_effect=lambda arm:self.reports[arm])
        businesses=[f'h{i}' for i in range(10)]
        m.write(r.candidate/'src/plan/splits.json',{'holdout':businesses})
        qs=[{'id':f'q{i}','business_id':businesses[i%10],'question':'synthetic'} for i in range(1103)]
        r.train.mkdir(parents=True)
        (r.train/'questions.jsonl').write_text(''.join(json.dumps(q)+'\n' for q in qs))
        (r.train/'answers.jsonl').write_text(''.join(json.dumps({'id':q['id'],'type':'number','answer':1})+'\n' for q in qs))
        (r.train/'rulebook.md').write_text('synthetic')
        identity=dict(self.common,business_ids=businesses,questions=[m.question_digest(q) for q in qs],implementation=[['plan/names.py','sha']],source_files=[['rulebook.md',m.file_digest(r.train/'rulebook.md')]])
        identity['run_id']=m.digest(identity)
        records=[dict(q,run_id=identity['run_id'],question_hash=m.question_digest(q),status='decided',prediction={'type':'number','answer':1}) for q in qs]
        path=r.out/'cache/control/studies/control/holdout'/identity['run_id']/'holdout.jsonl';path.parent.mkdir(parents=True)
        path.write_text(''.join(json.dumps(row)+'\n' for row in records));m.write(path.with_suffix('.run.json'),identity)
        report=self.reports['control'];report['holdout']={'n':1103,'correct':1103,'wrong':0,'PA':1.0,'precision':1.0,'coverage':1.0}
        m.write(r.out/'phase-confirmation-control.report.json',report)
        return path,records
    def test_confirmation_exports_only_aggregate(self):
        self.fixture_confirmation();self.r.confirmation('control')
        result=m.read(self.r.out/'confirmation-control.json');self.assertEqual(result['aggregate']['correct'],1103)
        self.assertNotIn('q0',(self.r.out/'confirmation-control.json').read_text())
        self.assertNotIn('prediction',result);self.assertNotIn('gold',result)
    def test_confirmation_rejects_question_hash_mismatch(self):
        path,rows=self.fixture_confirmation();rows[0]['question_hash']='wrong';path.write_text(''.join(json.dumps(row)+'\n' for row in rows))
        with self.assertRaisesRegex(ValueError,'record identity'):self.r.confirmation('control')
    def test_confirmation_rejects_infrastructure_failure(self):
        path,rows=self.fixture_confirmation();rows[0]['status']='solve_failed';path.write_text(''.join(json.dumps(row)+'\n' for row in rows))
        with self.assertRaisesRegex(ValueError,'infrastructure'):self.r.confirmation('control')
    def test_confirmation_rejects_metric_mismatch(self):
        self.fixture_confirmation();p=self.r.out/'phase-confirmation-control.report.json';d=m.read(p);d['holdout']['correct']=1102;m.write(p,d)
        with self.assertRaisesRegex(ValueError,'metric mismatch'):self.r.confirmation('control')

    def frozen_fixture(self):
        r=self.r; helpers={'scripts/molab_study.py':'native','scripts/molab_runtime.py':'checkpoint'}
        before={};after={}
        for name in sorted(m.ALLOWED):
            for root,value,mapping in [(r.baseline,'baseline',before),(r.candidate,'candidate',after)]:
                p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(value);mapping[name]=m.file_digest(p)
        for root in [r.baseline,r.candidate]:
            for name,value in helpers.items():
                p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(value)
        r.frozen={'baseline_source':before,'candidate_source':after,'allowed_source_changes':sorted(m.ALLOWED),'helpers':{name:m.file_digest(r.baseline/name) for name in helpers},'model_revision':'pinned'}
        m.write(r.freeze,r.frozen);r.freeze_sha=m.file_digest(r.freeze)
        return patch.dict(os.environ,MODEL_REVISION='pinned',TOKENIZER_REVISION='pinned')
    def test_frozen_sources_accept_matching_bytes(self):
        with self.frozen_fixture():m.Advance.unchanged(self.r)
    def test_untracked_implementation_file_is_rejected(self):
        with self.frozen_fixture():
            (self.r.candidate/'src/injected.py').write_text('unexpected')
            with self.assertRaisesRegex(ValueError,'source changed'):m.Advance.unchanged(self.r)
    def test_helper_mutation_is_rejected(self):
        with self.frozen_fixture():
            (self.r.baseline/'scripts/molab_study.py').write_text('different')
            with self.assertRaisesRegex(ValueError,'helper changed'):m.Advance.unchanged(self.r)
    def test_model_pin_mutation_is_rejected(self):
        with self.frozen_fixture():
            with patch.dict(os.environ,TOKENIZER_REVISION='wrong'):
                with self.assertRaisesRegex(ValueError,'revisions changed'):m.Advance.unchanged(self.r)
    def test_confirmation_rejects_incomplete_records(self):
        path,rows=self.fixture_confirmation();path.write_text(''.join(json.dumps(row)+'\n' for row in rows[:-1]))
        with self.assertRaisesRegex(ValueError,'incomplete'):self.r.confirmation('control')
    def test_confirmation_rejects_low_precision(self):
        path,rows=self.fixture_confirmation()
        for row in rows[:200]:row['prediction']['answer']=99
        path.write_text(''.join(json.dumps(row)+'\n' for row in rows))
        with self.assertRaisesRegex(ValueError,'precision below'):self.r.confirmation('control')

    def test_duplicate_driver_does_not_overwrite_owner_status(self):
        self.r.status=MagicMock();self.r.run=MagicMock()
        with patch.object(m,'Advance',return_value=self.r), patch.object(m.sys,'argv',['advance.py','--out',str(self.r.out)]):
            with m.experiment_lock(self.r.out/'advance-owner'):
                with self.assertRaisesRegex(RuntimeError,'already locked'):m.main()
        self.r.status.assert_not_called();self.r.run.assert_not_called()
        self.assertFalse((self.r.out/'advance.exit.json').exists())
    def test_owned_driver_failure_records_exit(self):
        self.r.status=MagicMock();self.r.run=MagicMock(side_effect=RuntimeError('owned-error'))
        with patch.object(m,'Advance',return_value=self.r), patch.object(m.sys,'argv',['advance.py','--out',str(self.r.out)]):
            with self.assertRaisesRegex(RuntimeError,'owned-error'):m.main()
        self.r.status.assert_called_once();self.assertEqual(m.read(self.r.out/'advance.exit.json')['exit_code'],1)

unittest.main(verbosity=2)
