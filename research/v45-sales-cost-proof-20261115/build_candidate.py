"""Build a fresh original58 derivative; never mutate the source or a release."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

HERE=Path(__file__).resolve().parent
SOURCE_SHA='1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
CONFIG_SHA='29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'


def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def tree(root):return {p.relative_to(root).as_posix():sha(p) for p in sorted(Path(root).rglob('*'))
    if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc'}
def replace(text,old,new):
    if text.count(old)!=1:raise ValueError('original source patch boundary differs: '+old[:70])
    return text.replace(old,new)


def build_candidate(original,destination):
    original,destination=Path(original).resolve(),Path(destination).resolve()
    freeze=original/'research/v45-goal/source-freeze.json';config=original/'research/v45-goal/candidate-config.json'
    if destination.exists():raise ValueError('candidate destination must be fresh')
    expected={n.removeprefix('src/'):h for n,h in json.loads(freeze.read_text()).items() if n.startswith('src/')}
    if sha(freeze)!=SOURCE_SHA or sha(config)!=CONFIG_SHA or len(expected)!=58 or tree(original/'src')!=expected:
        raise ValueError('original58/configuration differs')
    destination.mkdir(parents=True)
    for name in [*('src/'+n for n in expected),'research/v45-goal/source-freeze.json','research/v45-goal/candidate-config.json']:
        target=destination/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(original/name,target)
    path=destination/'src/plan/source_facts.py';text=path.read_text()
    text=replace(text,'                   "medical_suitability"})','                   "medical_suitability", "sales_line_cost"})')
    text=replace(text,'from src.plan.readme import parse_readme','from src.plan.readme import parse_readme\nfrom src.plan.sales_cost_proof import sales_cost_request, verify_sales_cost')
    text=replace(text,'CATEGORY_ROLES = {"customer_group", "item_group"}',
        'CATEGORY_ROLES = {"customer_group", "item_group"}\nFACT_ROLES["sales_line_cost"] = {"cost"}')
    text=replace(text,'def _question_span(question, fact, *, masked_question=None):',
        'def _question_span(question, fact, *, masked_question=None):\n    if fact == "sales_line_cost":\n        return sales_cost_request(question, masked_question=masked_question)')
    text=replace(text,'def verify_source_fact(question, fact, *, db_path, readme_text, profile):',
        'def verify_source_fact(question, fact, *, db_path, readme_text, profile, rulebook_text=None, source_dir=None):')
    text=replace(text,'        if fact in RATING_FACTS:\n            request = _rating_request',
        '        if fact == "sales_line_cost":\n            return verify_sales_cost(cert, meta=meta, readme_text=readme_text, columns=columns,\n'
        '                nonblank=nonblank, contracts=contracts, note_domains=note_domains, profile=profile, rulebook_text=rulebook_text,\n'
        '                db_path=db_path, source_dir=source_dir)\n'
        '        if fact in RATING_FACTS:\n            request = _rating_request')
    path.write_text(text)
    path=destination/'src/plan/pipeline.py';text=path.read_text()
    text=replace(text,'db_path=self.db_paths.get(q["business_id"]), readme_text=readme_text, profile=sem.profile)',
        'db_path=self.db_paths.get(q["business_id"]), readme_text=readme_text, profile=sem.profile, rulebook_text=self.rulebook, source_dir=self.split_dir / "data" / q["business_id"])')
    text=replace(text,'readme_text=readme, profile=sem.profile)',
        'readme_text=readme, profile=sem.profile, rulebook_text=self.rulebook, source_dir=self.split_dir / "data" / q["business_id"])')
    path.write_text(text);shutil.copyfile(HERE/'sales_cost_proof.py',destination/'src/plan/sales_cost_proof.py')
    after=tree(destination/'src');changed=sorted('src/'+n for n in after if expected.get(n)!=after[n])
    if changed!=['src/plan/pipeline.py','src/plan/sales_cost_proof.py','src/plan/source_facts.py']:
        raise ValueError('derived source changes differ')
    (destination/'source-freeze.json').write_text(json.dumps({'src/'+n:h for n,h in after.items()},sort_keys=True,indent=2)+'\n')
    result=dict(parent_source_freeze_sha256=SOURCE_SHA,configuration_sha256=CONFIG_SHA,
        source_freeze_sha256=sha(destination/'source-freeze.json'),changed_files=changed,cache_version=8,semantic_version=36,
        policy='recorded sales-line-cost absence only; existing fact behavior retained',
        experiment_inputs={n:sha(HERE/n) for n in ('PROTOCOL.md','build_candidate.py','sales_cost_proof.py')})
    (destination/'DERIVATION.json').write_text(json.dumps(result,sort_keys=True,indent=2)+'\n')
    if tree(original/'src')!=expected:raise ValueError('original source drift')
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--original',type=Path,required=True);parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args();print(json.dumps(build_candidate(args.original,args.out),sort_keys=True))
