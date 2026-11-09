"""Advance the frozen Molab candidate through DEV, reused confirmation and public."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from dev_gate import ALLOWED, SUFFIXES, collect, read, require
from scripts.molab_runtime import HubCheckpoint, experiment_lock
from src.agent.answers import coerce_answer
from src.agent.runner import read_jsonl
from src.plan.experiments import _metrics, comparability
from src.plan.run_identity import digest, file_digest, question_digest

REPO = 'pineapplechoco/zaic26-molab-plan-v4-tools'
MODEL = 'gemma-43c9d014b231-43c9d014b231'


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    temporary.replace(path)


class Advance:
    def __init__(self, out, baseline, candidate):
        self.out, self.baseline, self.candidate = map(Path, (out, baseline, candidate))
        self.train = self.baseline / 'data/train'
        self.freeze = self.candidate / 'research/v6-pod/source-freeze.json'
        self.frozen, self.freeze_sha = read(self.freeze), file_digest(self.freeze)

    def status(self, **values):
        path = self.out / 'orchestration.json'
        write(path, {**(read(path) if path.exists() else {}), **values})

    def unchanged(self):
        require(file_digest(self.freeze) == self.freeze_sha, 'source freeze changed')
        require(set(self.frozen['allowed_source_changes']) == ALLOWED, 'unexpected candidate scope')
        require({p for p in self.frozen['baseline_source'] if self.frozen['baseline_source'][p] !=
                 self.frozen['candidate_source'].get(p)} == ALLOWED, 'unexpected frozen source changes')
        for arm, root in [('control', self.baseline), ('candidate', self.candidate)]:
            expected = self.frozen['baseline_source' if arm == 'control' else 'candidate_source']
            actual = {str(p.relative_to(root)): file_digest(p) for p in (root / 'src').rglob('*')
                      if p.is_file() and p.suffix in SUFFIXES}
            require(actual == expected, f'{arm} source changed after freeze')
            require(all(file_digest(root / p) == sha for p, sha in self.frozen['helpers'].items()),
                    f'{arm} native helper changed')
        require(all(os.environ.get(k) == self.frozen['model_revision']
                    for k in ('MODEL_REVISION', 'TOKENIZER_REVISION')), 'model revisions changed')

    def report_path(self, arm):
        return self.out / f'{arm}-study' / f'v6-newpod-5a73e154-{arm}.json'

    def report(self, arm):
        report = read(self.report_path(arm))
        require(report['selected_arm'] == arm and report['arms'][arm]['eligible'] is True,
                f'{arm} native DEV evidence is ineligible')
        return report

    def backup(self):
        names = ['dev-gate.json', 'confirmation-gate.json', 'release.json', 'advance.exit.json']
        files = {name: self.out / name for name in names}
        files.update({p.name: p for p in self.out.glob('confirmation-*.json')})
        files.update({p.name: p for p in self.out.glob('phase-*.json')})
        files.update({p.name: p for p in self.out.glob('*-dev-report.json')})
        files.update({'source-freeze.json': self.freeze, 'advance.py': Path(__file__)})
        checkpoint = HubCheckpoint(REPO, 'studies/v6-newpod-5a73e154/advance', files)
        checkpoint.flush(final=True)  # HubCheckpoint requires a private model repository.
        return checkpoint.last_revision

    def command(self, arm, flags):
        root = self.baseline if arm == 'control' else self.candidate
        return [sys.executable, str(root / 'scripts/molab_study.py'), '--train-dir', str(self.train),
                '--local-dir', str(self.out / 'cache' / arm), '--output-dir', str(self.out / f'{arm}-study'),
                '--output-repo', REPO, '--model', MODEL, '--base-url', 'http://localhost:8000/v1',
                '--workers', '64', '--examples-path', str(self.baseline / 'src/plan/examples.jsonl'),
                '--study-name', f'v6-newpod-5a73e154-{arm}', '--experiments',
                json.dumps({arm: {'preset': 'tools'}}), '--skip-dev', *flags]

    def phase(self, name, arm, flags):
        self.unchanged()
        receipt, archived = self.out / f'phase-{name}.exit.json', self.out / f'phase-{name}.report.json'
        command = self.command(arm, flags)
        identity = {'freeze_sha256': self.freeze_sha, 'command': command}
        if receipt.exists():
            saved = read(receipt)
            require(all(saved.get(k) == v for k, v in identity.items()), 'phase receipt identity changed')
            if saved['exit_code'] == 0:
                require(file_digest(archived) == saved['report_sha256'], 'archived phase report changed')
                return read(archived)
        pid_path = self.out / f'phase-{name}.pid'
        if pid_path.exists():
            proc_cmd = Path('/proc') / pid_path.read_text().strip() / 'cmdline'
            require(not proc_cmd.exists() or proc_cmd.read_bytes().split(b'\0')[:-1] !=
                    [arg.encode() for arg in command], 'previous phase process is still active')
        self.status(phase=name, candidate_status=f'running {name}')
        with (self.out / f'phase-{name}.log').open('a') as log:
            process = subprocess.Popen(command, cwd=self.baseline if arm == 'control' else self.candidate,
                                       stdout=log, stderr=subprocess.STDOUT)
            pid_path.write_text(str(process.pid) + '\n')
            rc = process.wait()
        saved = {**identity, 'exit_code': rc, 'finished_at': time.time()}
        if rc == 0:
            self.unchanged()
            report = self.report(arm)
            write(archived, report)
            saved['report_sha256'] = file_digest(archived)
        write(receipt, saved)
        require(rc == 0, f'{name} failed; inspect its phase log')
        return report

    def confirmation(self, arm):
        """Worker: recompute only aggregate evidence; never export individual outcomes."""
        self.unchanged()
        report = read(self.out / f'phase-confirmation-{arm}.report.json')
        native = report['arms'][arm]
        business_ids = sorted(read(self.candidate / 'src/plan/splits.json')['holdout'])
        require(len(business_ids) == 10, 'confirmation needs all 10 canonical businesses')
        questions = [q for q in read_jsonl(self.train / 'questions.jsonl') if q['business_id'] in business_ids]
        expected = {q['id']: q for q in questions}
        require(len(questions) == len(expected) == 1103, 'confirmation needs all 1103 questions')
        paths = list((self.out / 'cache' / arm / native['checkpoint_prefix'] / 'holdout').glob('*/holdout.jsonl'))
        require(len(paths) == 1, 'missing or ambiguous confirmation run')
        path = paths[0]
        identity, dev = read(path.with_suffix('.run.json')), read(Path(native['output_dir']) / 'dev.run.json')
        require(digest({k: v for k, v in identity.items() if k != 'run_id'}) == identity['run_id'], 'invalid confirmation identity')
        require(identity['business_ids'] == business_ids and identity['questions'] ==
                [question_digest(q) for q in questions], 'confirmation question identity changed')
        frozen = self.frozen['baseline_source' if arm == 'control' else 'candidate_source']
        require({f'src/{p}': sha for p, sha in identity['implementation']} == frozen, 'confirmation source changed')
        require(all(identity[k] == dev[k] for k in ('config', 'model', 'runtime', 'examples')),
                'confirmation configuration/model differs from DEV')
        require(all(file_digest(self.train / p) == sha for p, sha in identity['source_files']), 'confirmation data changed')
        records = {}
        for record in read_jsonl(path):
            qid = record.get('id')
            require(qid in expected and record.get('run_id') == identity['run_id'] and
                    record.get('question_hash') == question_digest(expected[qid]) and
                    record.get('business_id') == expected[qid]['business_id'], 'invalid confirmation record identity')
            records[qid] = record
        require(set(records) == set(expected) and not any(r.get('retryable') for r in records.values()),
                'confirmation incomplete or retryable')
        gold = {a['id']: a for a in read_jsonl(self.train / 'answers.jsonl') if a['id'] in expected}
        require(set(gold) == set(expected), 'missing confirmation references')
        metrics = _metrics(questions, gold, records)
        require(metrics['missing'] == metrics['prepare_failed'] == metrics['solve_failed'] == 0,
                'confirmation has infrastructure failures')
        require(metrics['precision'] is not None and metrics['precision'] >= .90, 'confirmation precision below .90')
        require(all(math.isclose(metrics[k], report['holdout'][k], rel_tol=1e-9, abs_tol=1e-12)
                    for k in ('n', 'correct', 'wrong', 'PA', 'precision', 'coverage')), 'confirmation metric mismatch')
        write(self.out / f'confirmation-{arm}.json', {'aggregate': metrics, 'identity': identity,
              'records_sha256': file_digest(path), 'native_report_sha256': file_digest(self.out / f'phase-confirmation-{arm}.report.json'),
              'freeze_sha256': self.freeze_sha, 'interpretation': 'Reused confirmation split; not unseen evaluation.'})

    def run(self):
        self.unchanged()
        self.status(phase='waiting for candidate DEV', candidate_status='DEV running; advance waiting')
        for name in ('control', 'candidate'):
            path = self.out / f'{name}.exit.json'
            while not path.exists():
                time.sleep(5)
            require(read(path)['exit_code'] == 0, f'{name} DEV process failed')
        reports = {arm: self.report(arm) for arm in ('control', 'candidate')}
        dirs = {arm: reports[arm]['arms'][arm]['output_dir'] for arm in reports}
        gate = collect(dirs['control'], dirs['candidate'], self.train, self.freeze)
        write(self.out / 'dev-gate.json', gate)
        self.backup()
        if gate['selected_arm'] == 'control':
            return self.finish('retain V5: candidate did not win DEV', public=False)
        for arm in ('control', 'candidate'):
            archive = self.out / f'{arm}-dev-report.json'
            if not archive.exists():
                write(archive, reports[arm])
            self.phase(f'confirmation-{arm}', arm, ['--run-holdout'])
            command = [sys.executable, str(Path(__file__)), '--out', str(self.out), '--baseline', str(self.baseline),
                       '--candidate', str(self.candidate), '--confirmation-arm', arm]
            require(subprocess.run(command, check=False).returncode == 0, f'{arm} aggregate confirmation failed')
            self.backup()
        before, after = [read(self.out / f'confirmation-{arm}.json') for arm in ('control', 'candidate')]
        comparison = comparability(before['identity'], after['identity'])
        require(comparison['same_inputs_and_runtime'] and before['identity']['config'] == after['identity']['config'],
                'confirmation arms have different inputs/runtime/configuration')
        net = lambda row: row['aggregate']['correct'] - row['aggregate']['wrong']
        authorized = net(after) >= net(before)
        confirmation = {'public_authorized': authorized, 'freeze_sha256': self.freeze_sha,
                        'aggregates': {'control': before['aggregate'], 'candidate': after['aggregate']},
                        'run_ids': {arm: bundle['identity']['run_id'] for arm, bundle in [('control', before), ('candidate', after)]},
                        'comparability': comparison, 'interpretation': 'Reused confirmation split; not unseen evaluation.'}
        write(self.out / 'confirmation-gate.json', confirmation)
        self.backup()
        if not authorized:
            return self.finish('retain V5: candidate regressed on confirmation', public=False)
        report = self.phase('public-candidate', 'candidate', ['--public-dir', str(self.baseline / 'data/public_test')])
        info = report['public']
        require(info['status'] == 'complete' and info['complete_public'] is True and info['preview'] is False and info['limit'] is None,
                'public native study is incomplete or preview')
        path = Path(info['submission'])
        questions = read_jsonl(self.baseline / 'data/public_test/questions.jsonl')
        identity = read(Path(info['work_dir']) / 'records.run.json')
        dev = read(Path(reports['candidate']['arms']['candidate']['output_dir']) / 'dev.run.json')
        require({f'src/{p}': sha for p, sha in identity['implementation']} == self.frozen['candidate_source'] and
                all(identity[k] == dev[k] for k in ('config', 'model', 'runtime', 'examples')) and
                identity['questions'] == [question_digest(q) for q in questions], 'public identity changed')
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        require(len(rows) == len(questions) == 1000 and [r['id'] for r in rows] == [q['id'] for q in questions],
                'public IDs/count/order differ')
        json.dumps(rows, allow_nan=False)
        for row in rows:
            if row.get('type') == 'abstain':
                require(row == {'id': row['id'], 'type': 'abstain'}, 'invalid abstention')
            else:
                answer, error = coerce_answer(row.get('type'), row.get('reason') if row.get('type') == 'unanswerable' else row.get('answer'))
                require(error is None and row == {'id': row['id'], **(answer or {})}, 'invalid typed public answer')
        write(self.out / 'release.json', {'status': 'complete', 'submission': str(path), 'sha256': file_digest(path),
              'questions': 1000, 'answered': sum(r['type'] != 'abstain' for r in rows), 'freeze_sha256': self.freeze_sha,
              'confirmation_gate_sha256': file_digest(self.out / 'confirmation-gate.json'), 'official_upload': 'manual'})
        return self.finish('validated candidate public file ready', public=True)

    def finish(self, reason, public):
        self.unchanged()
        revision = self.backup()
        write(self.out / 'advance.exit.json', {'exit_code': 0, 'reason': reason, 'new_public_file': public,
              'freeze_sha256': self.freeze_sha, 'private_backup_revision': revision, 'finished_at': time.time()})
        self.status(phase='complete', candidate_status=reason)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=Path('/marimo/zaic26/outputs/v6-newpod'))
    parser.add_argument('--baseline', type=Path, default=Path('/marimo/zaic26'))
    parser.add_argument('--candidate', type=Path, default=Path('/marimo/zaic26-v6'))
    parser.add_argument('--confirmation-arm', choices=('control', 'candidate'), help=argparse.SUPPRESS)
    args = parser.parse_args()
    runner = Advance(args.out, args.baseline, args.candidate)
    if args.confirmation_arm:
        runner.confirmation(args.confirmation_arm)
        return 0
    with experiment_lock(args.out / 'advance-owner'):
        try:
            runner.run()
        except Exception as error:
            runner.status(phase='failed', candidate_status=f'advance failed: {type(error).__name__}')
            write(args.out / 'advance.exit.json', {'exit_code': 1, 'error': f'{type(error).__name__}: {error}',
                  'freeze_sha256': runner.freeze_sha, 'finished_at': time.time()})
            raise
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
