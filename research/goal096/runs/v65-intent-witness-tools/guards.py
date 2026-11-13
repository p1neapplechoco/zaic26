"""Read-only deterministic contract coverage; one fresh process per source."""
import argparse
from collections import Counter
import hashlib
import importlib
import importlib.abc
import inspect
import json
import os
from pathlib import Path
import re
import sys

BASE = Path('/marimo/goal096-v55-contract-coverage')
CONFIG = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
OLD = '1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
SOURCES = {
    'V54': dict(root='/marimo/zaic26-v54-debt-alias', namespace='v54',
        freeze_sha256='33d988ff43e6cb447891c101e15e7a3d6d4474f0e2bb8307a9061eb7f856fa25',
        full=dict(path=str(BASE/'proofs/V54-VERIFICATION.json'), sha256='692434e8b642e76114b03e6bcfcc9f7efd5c50822ebf279036b6b0e1bf9be9ae', status='PASS_V54_debt_alias_full_CPU_gate')),
    'V55': dict(root='/marimo/zaic26-v55-combined', namespace='v55',
        freeze_sha256='f7edec98859f9ac844631cf57fde6cc962b4e3ee00a2db7a15651936a377c9a9',
        full=dict(path=str(BASE/'proofs/V55-VERIFICATION.json'), sha256='1a708dd0f04d61aa84699fa25ed432f274640fa690a6d741ee782611cbb6c85f', status='PASS_V55_combined_full_CPU_gate', calls_key='benchmark_model_native_HF_or_external_service_calls')),
}
TRAIN = Path('/marimo/goal096-v53-recovery/train30-raw/data/train')
TRAIN_WORK = Path('/marimo/goal096-v53-recovery/train30-semantic-v45-v1')
PUBLIC = Path('/marimo/zaic26-v6/data/public_test')
PUBLIC_WORK = Path('/marimo/goal096-public-semantic-v45-v1')
DEV = Path('/marimo/goal096-v54-dev24-bank/questions.jsonl')
DEV_FREEZE = DEV.with_name('QUESTION_FREEZE.json')
RAW = Path('/marimo/goal096-v54-dev24-bank/proofs/raw30-manifest.json')
RAW_FREEZE = Path('/marimo/goal096-v53-recovery/raw-input-freeze.json')
COMPAT = BASE/'proofs/PREPARATION_COMPATIBILITY.json'
PINS = {
    DEV: '346cba6313e55dee6c97ea148a9461eb0ee613731b3dc12d9ae8a2a1e11a97ae',
    DEV_FREEZE: '42a88bdac0ae4f14d34393546a3f2ceef2e5c0fa57bde0eff0b29833b769c6fa',
    RAW: 'a6eb229786881cd1e78299d7950d7fd0407c686e46e827b8acb7f55f150e17b7',
    RAW_FREEZE: '15e676f2697cb236c25a3fd29ac5384f0d2f123d2211cb43f75d88e9aac896dd',
    TRAIN_WORK/'preparation.json': '59190ad7122d4c22770fcc534461af90fa188d287277e5354f909e0264700b6e',
    Path('/marimo/goal096-v53-recovery/prepared-train30-v45.json'): '87db07c79fda8d9aac68dc3f8a38fc3040493a1b69cb32d648d9789542a01059',
    PUBLIC_WORK/'PREPARATION.json': 'ed6bad6da0feb5225ebc68834d035d155f09681c084e8ed29ad04d4c08e685ee',
    COMPAT: 'ca607e1d4d69f934123ad2f3c8da237ff3b5f1bbdc493952de06a888076cbd29',
}
TRAIN_QUESTIONS = 'b258ebd978a6d51b3b0b431b26926f958e56522beeb7da2984fea8333e21cec1'
PUBLIC_QUESTIONS = 'b33ae585ed5d4acdacbd6a2873d442e3a5673a8238b6e932827f40c48c158832'
PREP_MAP = '8ddcb68a7392a72163c3b93986a438b537da31621099d15b99213c5777928c6c'
KEYS = {'id', 'business_id', 'question', 'as_of_date'}
ACTIVE_IO = None
sys.dont_write_bytecode = True


def require(value, message):
    if not value: raise RuntimeError(message)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str, separators=(',', ':')).encode()).hexdigest()


def sha(path):
    p = Path(path); require(p.is_file() and not p.is_symlink(), 'regular input required')
    previous = ACTIVE_IO.hashing if ACTIVE_IO else None
    if ACTIVE_IO: ACTIVE_IO.hashing = p.resolve()
    try:
        with p.open('rb') as stream: return hashlib.file_digest(stream, 'sha256').hexdigest()
    finally:
        if ACTIVE_IO: ACTIVE_IO.hashing = previous


def read(path): return json.loads(Path(path).read_bytes())


def check_full(spec):
    full = spec['full']
    require(full.get('sha256') and full.get('status'), 'full proof pending')
    require(sha(full['path']) == full['sha256'], 'full proof pin')
    proof = read(full['path']); counts = proof.get('full', {})
    require(proof.get('status') == full['status'] and proof.get('source_freeze_sha256') == spec['freeze_sha256']
        and counts.get('returncode') == counts.get('failures') == counts.get('errors') == 0
        and type(counts.get('selected_cases')) is int and counts['selected_cases'] > 0
        and counts.get('passed', -1) + counts.get('skipped', -1) == counts['selected_cases']
        and proof.get(full.get('calls_key', 'actual_model_GPU_or_external_service_calls')) == 0, 'failed or incomplete full proof')


def verify_tree(root, expected):
    root = Path(root); entries = list(root.rglob('*'))
    require(not any(p.is_symlink() for p in entries), 'input symlink')
    files = {p.relative_to(root).as_posix(): p for p in entries if p.is_file()
             and '__pycache__' not in p.parts and p.suffix != '.pyc'}
    require(set(files) == set(expected), 'input inventory changed')
    actual = {n: sha(p) for n, p in files.items()}
    require(actual == expected, 'input bytes changed')
    return actual


def snapshot_trees(trees, fixed):
    actual = {}
    for folder, expected in trees:
        actual.update({str(Path(folder)/n): pin for n, pin in verify_tree(folder, expected).items()})
    actual.update({str(p): sha(p) for p in fixed})
    require(all(actual[str(p)] == pin for p, pin in fixed.items()), 'protected input mutation')
    return digest(actual), len(actual)


def read_questions(path, pin, n, businesses):
    require(sha(path) == pin, 'question pin')
    rows = [json.loads(line) for line in Path(path).read_bytes().splitlines()]
    require(len(rows) == len({q.get('id') for q in rows}) == n
        and all(set(q) == KEYS and all(isinstance(q[k], str) and q[k] for k in KEYS)
                and q['business_id'] in businesses for q in rows), 'question-only cohort')
    return rows


def signature(contract):
    return {field: dict(state=entry.get('state'), value_type=type(entry.get('value')).__name__,
        value_sha256=digest(entry.get('value')), **{k: entry[k] for k in ('argument', 'exclusive_argument', 'unfiltered') if k in entry})
        for field, entry in contract.get('fields', {}).items()}


def trip(hits, code):
    hits.append(code)
    raise RuntimeError('blocked API: ' + code)


class ImportFence(importlib.abc.MetaPathFinder):
    def __init__(self, hits): self.hits = hits
    def find_spec(self, fullname, path=None, target=None):
        blocked = ('src.agent.llm', 'src.agent.loop', 'src.agent.runner', 'src.plan.engine', 'src.plan.compiler',
                   'src.plan.eval', 'src.plan.prompt', 'src.plan.examples', 'src.plan.submit', 'openai', 'transformers')
        if any(fullname == p or fullname.startswith(p + '.') for p in blocked): trip(self.hits, 'import.' + fullname)


def require_clean_source_imports():
    require(not any(n == 'src' or n.startswith('src.') for n in sys.modules), 'fresh child process required')


def fresh_bytecode_namespace(output):
    prefix = Path(str(Path(output).resolve()) + '.bytecode')
    require(not prefix.exists() and not prefix.is_symlink(), 'fresh bytecode namespace required')
    sys.pycache_prefix = str(prefix)
    sys.dont_write_bytecode = True


def fence_evaluator(module, hits):
    for name, value in list(vars(module).items()):
        if inspect.isfunction(value) and name != 'normalize_string':
            setattr(module, name, lambda *a, _name=name, **k: trip(hits, 'evaluator.' + _name))


class IOFence:
    def __init__(self, output, train_questions, hits):
        self.output, self.train, self.hits = Path(output).resolve(), Path(train_questions).resolve(), hits
        self.hashing = None
    def __call__(self, event, args):
        if event.startswith(('socket.', 'subprocess.Popen', 'os.system', 'os.exec', 'os.spawn', 'os.posix_spawn')) or event in {'os.fork', 'os.forkpty'}:
            trip(self.hits, event)
        if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
            p = Path(os.fsdecode(args[0])).resolve(); mode, flags = args[1], args[2]
            if p.name.lower() in {'answers.jsonl', 'reference.json', 'reference.jsonl', 'gold.jsonl', 'scores.json'}:
                trip(self.hits, 'reference.open')
            if p == self.train and self.hashing != p: trip(self.hits, 'unselected_train.body')
            writing = isinstance(mode, str) and any(c in mode for c in 'wax+') or isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
            if writing and not p.is_relative_to(self.output): trip(self.hits, 'filesystem.write')
        if event in {'os.mkdir', 'os.remove', 'os.rmdir', 'os.rename', 'os.link', 'os.symlink'}:
            paths = args[:2] if event in {'os.rename', 'os.link', 'os.symlink'} else args[:1]
            if any(isinstance(p, (str, bytes, os.PathLike)) and not Path(os.fsdecode(p)).resolve().is_relative_to(self.output) for p in paths):
                trip(self.hits, 'filesystem.mutate')


class IndexFence:
    def __init__(self, connect, allowed, hits):
        self.original, self.allowed, self.hits = connect, {Path(p).resolve() for p in allowed}, hits
        self.active, self.queries = False, 0
    def connect(self, path, *args, **kwargs):
        if not self.active or kwargs.get('read_only') is not True or Path(path).resolve() not in self.allowed:
            trip(self.hits, 'index.connection')
        return IndexConnection(self, self.original(path, *args, **kwargs))


class IndexConnection:
    def __init__(self, gate, connection): self.gate, self.connection = gate, connection
    def execute(self, sql, *args):
        if not self.gate.active or not re.match(r'\s*(SELECT|WITH)\b', sql, re.I) or re.search(r'\b(INSERT|UPDATE|DELETE|COPY|ATTACH|CREATE|DROP|ALTER|EXPORT|INSTALL|LOAD)\b', sql, re.I):
            trip(self.gate.hits, 'index.query')
        self.gate.queries += 1; self.connection.execute(sql, *args); return self
    def fetchall(self):
        if not self.gate.active: trip(self.gate.hits, 'index.fetch')
        return self.connection.fetchall()
    def close(self): self.connection.close()
    def __enter__(self): return self
    def __exit__(self, *args): self.close()


def trace_contract(intent, question, names, profile, **kwargs):
    routes = []; source = str(Path(intent.__file__).resolve())
    def trace(frame, event, arg):
        if frame.f_code.co_filename != source: return None
        frame.f_trace_lines = False
        name = frame.f_code.co_name
        if event == 'return' and ('evidence' in name or name in {'_question_semantics', '_quantity_unit_source'}):
            fields = arg.get('fields', arg) if isinstance(arg, dict) else {}
            routes.append(dict(function=name, return_line=frame.f_lineno, result_type=type(arg).__name__,
                known_fields=sorted(k for k, v in fields.items() if isinstance(v, dict) and v.get('state') == 'known')))
        return trace
    sys.settrace(trace)
    try: contract = intent.question_evidence(question, names, profile, **kwargs)
    finally: sys.settrace(None)
    return contract, routes


def inputs(spec):
    for p, pin in PINS.items(): require(sha(p) == pin, 'native input receipt pin')
    root = Path(spec['root']); fp = root/f"research/{spec['namespace']}-goal/source-freeze.json"
    require(sha(fp) == spec['freeze_sha256'], 'source freeze pin'); frozen = read(fp)
    require(all(sha(root/p) == pin for p, pin in frozen.items()), 'frozen source payload')
    require(sha(root/f"research/{spec['namespace']}-goal/candidate-config.json") == CONFIG, 'R0 config pin')
    compat = read(COMPAT); require(len(compat['files']) == 27 and digest(compat['files']) == PREP_MAP
        and all(sha(root/p) == pin for p, pin in compat['files'].items()), 'preparation module bytes')
    train, public, raw = read(TRAIN_WORK/'preparation.json'), read(PUBLIC_WORK/'PREPARATION.json'), read(RAW)
    require(train['source'] == public['source_freeze_sha256'] == OLD
        and len(train['prepared_files']) == 120 and len(public['prepared_files']) == 56
        and public['cache_version'] == 8 and public['semantic_version'] == 36 and public['duckdb_version'] == '1.5.4'
        and not train['failed'] and not public['failed'], 'native CACHE8 SEM36 preparation')
    raw_train = {n: v['sha256'] for n, v in raw['files'].items()} | {'questions.jsonl': TRAIN_QUESTIONS}
    require(len(raw_train) == 161 and len(public['raw_inputs_sha256']) == 97
        and public['raw_inputs_sha256']['questions.jsonl'] == PUBLIC_QUESTIONS, 'raw inventory')
    trees = [(root/'src', {n[4:]: pin for n, pin in frozen.items() if n.startswith('src/')}),
             (TRAIN, raw_train), (PUBLIC, public['raw_inputs_sha256'])]
    for work, prep in [(TRAIN_WORK, train), (PUBLIC_WORK, public)]:
        for family in ('db', 'sem', 'metadata'):
            trees.append((work/family, {n[len(family)+1:]: pin for n, pin in prep['prepared_files'].items() if n.startswith(family+'/')}))
    fixed = dict(PINS) | {fp: spec['freeze_sha256']} | {root/n: pin for n, pin in frozen.items()}
    fixed |= {Path(s['full']['path']): s['full']['sha256'] for s in SOURCES.values()}
    return root, lambda: snapshot_trees(trees, fixed), train, public


def run(version, output):
    global ACTIVE_IO
    output = Path(output).resolve(); require(output.is_relative_to(BASE/'out') and not output.exists(), 'fresh coverage output')
    hits = []; ACTIVE_IO = IOFence(output.parent, TRAIN/'questions.jsonl', hits); sys.addaudithook(ACTIVE_IO)
    for spec in SOURCES.values(): check_full(spec)
    spec = SOURCES[version]; root, snapshot, train, public = inputs(spec); before, protected = snapshot()
    config = read(root/f"research/{spec['namespace']}-goal/candidate-config.json")
    require(config['intent_source'] == 'deterministic' and config['intent_checks'] is True
        and config['extended_tools'] is True, 'deterministic intent config')
    selection = read(DEV_FREEZE); splits = read(root/'src/plan/splits.json')
    dev = read_questions(DEV, PINS[DEV], 24, set(splits['dev']))
    pub = read_questions(PUBLIC/'questions.jsonl', PUBLIC_QUESTIONS, 1000, set(public['businesses']))
    require([q['id'] for q in dev] == selection['ordered_ids'] and len({q['business_id'] for q in dev}) == 11
        and len({q['business_id'] for q in pub}) == 14 and not ({q['business_id'] for q in dev} & set(splits['holdout'])), 'exact DEV11/public14')
    require_clean_source_imports(); fresh_bytecode_namespace(output)
    sys.meta_path.insert(0, ImportFence(hits)); sys.path.insert(0, str(root))
    import src
    require(Path(src.__file__).resolve().parent == root/'src', 'foreign source imported')
    evaluator = importlib.import_module('src.evaluator'); fence_evaluator(evaluator, hits)
    import duckdb
    from importlib import metadata
    require(metadata.version('duckdb') == '1.5.4', 'native DuckDB1.5.4 required')
    allowed = {work/'sem'/(q['business_id']+'.sem.duckdb') for rows, work in [(dev, TRAIN_WORK), (pub, PUBLIC_WORK)] for q in rows}
    gate = IndexFence(duckdb.connect, allowed, hits); duckdb.connect = gate.connect
    for name in ('sql', 'query', 'execute'): setattr(duckdb, name, lambda *a, _n=name, **k: trip(hits, 'duckdb.'+_n))
    from src.plan import intent, periods
    from src.plan.names import NameIndex
    from src.plan.semantic import load_semantic, SEM_VERSION
    from src.plan.json_schema import surface_measures
    from src.plan.rules import enabled_measures, enabled_comparisons, approved_ranking_criteria
    from src.agent.data_layer import CACHE_VERSION
    require(SEM_VERSION == 36 and CACHE_VERSION == 8, 'CACHE8 SEM36 source versions')
    results = []; known = Counter(); route_counts = Counter()
    for dataset, rows, split, work in [('DEV24', dev, TRAIN, TRAIN_WORK), ('PUBLIC1000', pub, PUBLIC, PUBLIC_WORK)]:
        rulebook = (split/'rulebook.md').read_text(); calendar = periods.load_calendar(str(split/'calendar.csv'))
        comparisons = enabled_comparisons(rulebook); contexts = {}
        for q in rows:
            biz = q['business_id']
            if biz not in contexts:
                sem = load_semantic(work/'sem', biz); require(sem.status == 'ok', 'unready semantic context')
                gate.active = True
                try: names = NameIndex.from_semantic(sem)
                finally: gate.active = False
                require(enabled_measures(rulebook, sem.profile), 'pipeline intent gate disabled')
                enabled = surface_measures(enabled_measures(rulebook, sem.profile), sem.profile, config['extended_tools'])
                rankings = {label: p for label, p in approved_ranking_criteria(rulebook).items() if p['measure'] in enabled}
                contexts[biz] = sem, names, rankings
            sem, names, rankings = contexts[biz]
            contract, routes = trace_contract(intent, q['question'], names, sem.profile,
                as_of=q['as_of_date'], calendar=calendar, shift_policy='pct_vs' in comparisons, ranking_criteria=rankings)
            fields = signature(contract); known.update(k for k, v in fields.items() if v['state'] == 'known')
            route_counts.update(f"{r['function']}:{r['return_line']}:{r['result_type']}" for r in routes)
            results.append(dict(id=q['id'], business_id=biz, dataset=dataset, question_identity=digest(q),
                                fields=fields, contract_sha256=digest(contract), proof_route=routes))
    after, _ = snapshot(); require(before == after and not hits, 'mutation or trapped API observed')
    result = dict(status='source_only_contract_coverage', source=version, source_freeze_sha256=spec['freeze_sha256'],
        input_identity=digest({str(p): pin for p, pin in PINS.items()}), rows=results,
        counts=dict(DEV24=24, PUBLIC1000=1000, known_fields=dict(known), return_routes=dict(route_counts)),
        protected_snapshot=dict(before_sha256=before, after_sha256=after, checked_files=protected, unchanged=True),
        source_index_queries=gate.queries, blocked_API_attempts=hits, models_answers_scores_references=0,
        unselected_train_question_bodies_decoded=0, question_or_evidence_string_bodies_in_output=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x') as stream: json.dump(result, stream, ensure_ascii=False, indent=2); stream.write('\n')


def join(left, right):
    require(left['source'] == 'V54' and right['source'] == 'V55'
        and left['status'] == right['status'] == 'source_only_contract_coverage'
        and left['input_identity'] == right['input_identity'], 'incompatible source outputs')
    a = {(r['dataset'], r['id']): r for r in left['rows']}; b = {(r['dataset'], r['id']): r for r in right['rows']}
    require(len(a) == len(left['rows']) and len(b) == len(right['rows']) and set(a) == set(b), 'coverage cohort differs')
    changed = []; fields = Counter(); datasets = Counter()
    for key, old in a.items():
        new = b[key]; require(old['question_identity'] == new['question_identity'], 'question identity differs')
        delta = [f for f in set(old['fields']) | set(new['fields']) if old['fields'].get(f) != new['fields'].get(f)]
        if delta: changed.append(dict(dataset=key[0], id=key[1], fields=sorted(delta))); fields.update(delta); datasets[key[0]] += 1
    return dict(status='body_free_source_coverage_comparison', changed_contracts=len(changed), changed_fields=dict(fields),
                changed_contracts_by_dataset=dict(datasets), changed=changed, question_answer_evidence_bodies=False)


def join_files(paths, output):
    output = Path(output).resolve(); allowed = Path(__file__).resolve().parent/'joined'
    require(output.is_relative_to(allowed) and not output.exists(), 'fresh local joined output required')
    result = join(*[read(p) for p in paths])
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x') as stream: json.dump(result, stream, indent=2); stream.write('\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('--source', choices=SOURCES)
    parser.add_argument('--join', nargs=2, type=Path); parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(); require(bool(args.source) != bool(args.join), 'choose source run or local join')
    if args.join: join_files(args.join, args.output)
    else: run(args.source, args.output)


if __name__ == '__main__':
    try: main()
    except Exception as error:
        print(json.dumps(dict(status='failed_closed', error_type=type(error).__name__, error_sha256=digest(str(error)))), file=sys.stderr)
        raise SystemExit(2)
