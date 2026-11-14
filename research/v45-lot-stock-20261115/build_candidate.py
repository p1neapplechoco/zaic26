"""Build a source-only SEM37 research derivative of the pinned V45 capsule."""
import argparse
import hashlib
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
FROZEN = Path('/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45')
PARENT_FREEZE = 'research/v45-goal/source-freeze.json'
CONFIG = 'research/v45-goal/candidate-config.json'
FREEZE_SHA = '1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
CONFIG_SHA = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def replace_once(text, before, after):
    if text.count(before) != 1:
        raise ValueError('frozen integration anchor is missing or ambiguous')
    return text.replace(before, after, 1)


def build_candidate(destination: Path, *, parent: Path = FROZEN, helper: Path = HERE / 'lot_stock.py') -> dict:
    """Validate the complete parent first, then create a fresh source capsule."""
    parent, destination, helper = Path(parent), Path(destination), Path(helper)
    freeze_bytes = (parent / PARENT_FREEZE).read_bytes()
    if sha(freeze_bytes) != FREEZE_SHA:
        raise ValueError('parent source freeze differs from pinned V45')
    freeze = json.loads(freeze_bytes)
    expected = {k: v for k, v in freeze.items() if k.startswith('src/')}
    source = {p.relative_to(parent).as_posix(): p.read_bytes() for p in sorted((parent / 'src').rglob('*'))
              if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'}
    if len(expected) != 58 or {k: sha(v) for k, v in source.items()} != expected:
        raise ValueError('parent source differs from the exact 58-file V45 freeze')
    config = (parent / CONFIG).read_bytes()
    if sha(config) != CONFIG_SHA:
        raise ValueError('parent configuration differs from pinned V45')
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        raise ValueError('candidate destination must be fresh or empty')

    semantic = source['src/plan/semantic.py'].decode()
    semantic = replace_once(semantic, 'SEM_VERSION = 36', 'SEM_VERSION = 37')
    semantic = replace_once(semantic,
        'capabilities=None, payments_recorded=False) -> dict:',
        'capabilities=None, payments_recorded=False, source_contract=None) -> dict:')
    semantic = replace_once(semantic,
        '    if one("SELECT (SELECT count(*) FROM stock_now) + (SELECT count(*) FROM stock_ledger)"):\n'
        '        measures |= {"stock", "stock_big"}\n'
        '        if one("SELECT count(cost) FROM item_cost"):\n'
        '            measures.add("stock_value")',
        '    explicit_stock = bool(one("SELECT (SELECT count(*) FROM stock_now) + (SELECT count(*) FROM stock_ledger)"))\n'
        '    if explicit_stock:\n'
        '        measures |= {"stock", "stock_big"}\n'
        '        if one("SELECT count(cost) FROM item_cost"):\n'
        '            measures.add("stock_value")\n'
        '    else:\n'
        '        from src.plan.lot_stock import certify_lot_stock\n'
        '        lot_stock = certify_lot_stock(con, capabilities or {}, data_end, source_contract=source_contract)\n'
        '        if lot_stock["status"] != "absent":\n'
        '            capabilities = {**(capabilities or {}), "lot_stock": lot_stock}\n'
        '        if lot_stock["status"] == "error":\n'
        '            stock_unreadable = True\n'
        '        elif lot_stock["status"] == "available" and not stock_unreadable:\n'
        '            measures |= {"stock", "stock_big"}')
    semantic = replace_once(semantic,
        '    critical = [error["source"] for error in source_errors if error["critical"]]',
        '    source_contract = dict(res.get("source_contract") or {})\n'
        '    if source_errors or meta.get("unmatched_declared_sources"):\n'
        '        source_contract["missing_declared_sources"] = source_errors or meta["unmatched_declared_sources"]\n'
        '    from src.plan.lot_stock import derive_base_quantity_tables, derive_base_return_tables\n'
        '    source_contract["base_quantity_tables"] = derive_base_quantity_tables(readme, meta, res.get("capabilities") or {})\n'
        '    source_contract["base_return_tables"] = derive_base_return_tables(readme, meta, res.get("capabilities") or {})\n'
        '    critical = [error["source"] for error in source_errors if error["critical"]]')
    semantic = replace_once(semantic,
        'capabilities=res.get("capabilities"), payments_recorded=res.get("payments_recorded", False))',
        'capabilities=res.get("capabilities"), payments_recorded=res.get("payments_recorded", False),\n'
        '                               source_contract=source_contract)')
    source['src/plan/semantic.py'] = semantic.encode()

    compiler = source['src/plan/compiler.py'].decode()
    compiler = replace_once(compiler,
        '    elif sem.data_end is None or top >= sem.data_end:\n'
        '        inner, pre = "SELECT ik, stock FROM stock_now", []',
        '    elif not run(sem, Query("SELECT count(*) FROM stock_now", []), trace=trace)[0][0]:\n'
        '        from src.plan.lot_stock import lot_stock_sql\n'
        '        try:\n'
        '            inner, pre = lot_stock_sql(sem.profile.get("capabilities", {}).get("lot_stock", {}), top, sem.data_end)\n'
        '        except ValueError as exc:\n'
        '            raise ExecError(str(exc)) from None\n'
        '    elif sem.data_end is None or top >= sem.data_end:\n'
        '        inner, pre = "SELECT ik, stock FROM stock_now", []')
    source['src/plan/compiler.py'] = compiler.encode()
    source['src/plan/lot_stock.py'] = helper.read_bytes()
    for name, data in source.items():
        compile(data, name, 'exec') if name.endswith('.py') else None
    hashes = {k: sha(v) for k, v in sorted(source.items())}
    changed = {k: {'parent_sha256': expected.get(k), 'candidate_sha256': v}
               for k, v in hashes.items() if expected.get(k) != v}
    if set(changed) != {'src/plan/semantic.py', 'src/plan/compiler.py', 'src/plan/lot_stock.py'}:
        raise ValueError('candidate source changes exceed the lot-stock integration')
    derivation = {
        'format': 1, 'purpose': 'isolated recorded-lot stock research candidate',
        'parent_source_freeze': PARENT_FREEZE, 'parent_source_freeze_sha256': FREEZE_SHA,
        'parent_source_file_count': 58, 'source_file_count': 59,
        'parent_semantic_version': 36, 'semantic_version': 37,
        'configuration': CONFIG, 'configuration_sha256': CONFIG_SHA,
        'changes': changed, 'parent_source_files': expected, 'source_files': hashes,
        'coverage': 'recorded lot universe; unrecorded opening inventory and external movements remain unknown',
        'model_calls': 0, 'question_or_answer_values_parsed': 0,
    }
    for name, data in {**source, PARENT_FREEZE: freeze_bytes, CONFIG: config,
                       'research/v45-goal/DERIVATION.json': (parent / 'research/v45-goal/DERIVATION.json').read_bytes()}.items():
        path = destination / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    (destination / 'source-freeze.json').write_text(json.dumps(hashes, indent=2) + '\n')
    (destination / 'DERIVATION.json').write_text(json.dumps(derivation, indent=2) + '\n')
    return {'output': str(destination.resolve()), **derivation}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = build_candidate(args.output)
    print(json.dumps({k: report[k] for k in ('output', 'source_file_count', 'semantic_version', 'configuration_sha256')}, indent=2))
