import importlib.util,json,sys
from pathlib import Path
P=Path(__file__).resolve().parent;R=P.parents[2];sys.path.insert(0,str(R/'research/goal096/frozen-v45'))
s=importlib.util.spec_from_file_location('native',P/'native_date_prototype.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
from src.plan.semantic import load_semantic
sem=load_semantic(R/'research/goal096/runs/v44-prep/public/sem','dev_005')
q=next(x['record'] for x in json.loads((P/'abstentions.json').read_text()) if x['record']['id']=='q_1bd68f25b288')
c=m.verify_order_time_native(q['question'],db_path=R/'research/goal096/source-cache/public/dev_005.duckdb',readme_text=(R/'data/public_test/data/dev_005/README.md').read_text(),profile=sem.profile,source_dir=R/'data/public_test/data/dev_005')
(P/'native-date-replay.json').write_text(json.dumps(c,ensure_ascii=False,indent=2))
print(c['decision'],c['reason']);print(c['source_evidence'][-1])
