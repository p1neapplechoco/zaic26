"""Narrow stock_big arguments in a fresh, validated recorded-lot V1 capsule."""
import argparse
import hashlib
import json
from pathlib import Path


V1_FREEZE_SHA = '04f43c2f3dad467c4fc31d1fdeba0d57fbf25128e3c0a5d75a823ff61754f4b5'
CONFIG = 'research/v45-goal/candidate-config.json'
CONFIG_SHA = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
LOT_CHANGES = {'src/plan/semantic.py', 'src/plan/compiler.py', 'src/plan/lot_stock.py'}
ARG_CHANGES = {'src/plan/schema.py', 'src/plan/json_schema.py'}


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def apply_stock_arg_contract(fresh_candidate_dir):
    """Validate V1 before writing two argument-map edits and derivative manifests."""
    root = Path(fresh_candidate_dir)
    freeze_bytes = (root/'source-freeze.json').read_bytes()
    if _sha(freeze_bytes) != V1_FREEZE_SHA:
        raise ValueError('stock argument patch requires the exact fresh V1 source freeze')
    before = json.loads(freeze_bytes)
    source = {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted((root/'src').rglob('*'))
              if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'}
    if len(before) != 59 or {k:_sha(v) for k,v in source.items()} != before:
        raise ValueError('candidate source differs from its pinned V1 freeze')
    if _sha((root/CONFIG).read_bytes()) != CONFIG_SHA:
        raise ValueError('candidate configuration differs from pinned V1')
    derivation = json.loads((root/'DERIVATION.json').read_text())
    parent_files = derivation.get('parent_source_files', {})
    if (derivation.get('source_files') != before or derivation.get('semantic_version') != 37
            or derivation.get('source_file_count') != 59 or set(derivation.get('changes', {})) != LOT_CHANGES
            or set(k for k in before if parent_files.get(k) != before[k]) != LOT_CHANGES):
        raise ValueError('V1 derivation does not match the pinned recorded-lot source')

    edits = {
        'src/plan/schema.py': ('"stock_big": _GLOBAL_ARGS | {"unit"}', '"stock_big": frozenset({"unit"})'),
        'src/plan/json_schema.py': ('"stock_big": frozenset({"sold_before", "per_day", "unit"})',
                                    '"stock_big": frozenset({"unit"})'),
    }
    for name,(old,new) in edits.items():
        text = source[name].decode()
        if text.count(old) != 1:
            raise ValueError('stock argument integration anchor is missing or ambiguous')
        source[name] = text.replace(old,new,1).encode()
        compile(source[name],name,'exec')
    hashes = {k:_sha(v) for k,v in sorted(source.items())}
    changes = {k:{'parent_sha256':parent_files.get(k),'candidate_sha256':v}
               for k,v in hashes.items() if parent_files.get(k) != v}
    if set(changes) != LOT_CHANGES | ARG_CHANGES:
        raise ValueError('stock argument patch changes exceed the two argument catalogues')
    derivation.update(source_files=hashes, changes=changes, stock_argument_contract={
        'allowed_args':['unit'], 'parent_candidate_source_freeze_sha256':V1_FREEZE_SHA,
        'scope':'stock_big runtime validation and core/extended constrained decoding',
    })
    new_freeze = (json.dumps(hashes,indent=2)+'\n').encode()
    for name in edits:
        (root/name).write_bytes(source[name])
    (root/'source-freeze.json').write_bytes(new_freeze)
    (root/'DERIVATION.json').write_text(json.dumps(derivation,indent=2)+'\n')
    return {'output':str(root.resolve()), 'source_freeze_sha256':_sha(new_freeze),
            'source_file_count':59, 'semantic_version':37, 'changes':changes}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate',type=Path,required=True)
    args = parser.parse_args()
    print(json.dumps(apply_stock_arg_contract(args.candidate),indent=2))
