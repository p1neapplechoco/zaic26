import importlib.util,json,sys
from pathlib import Path
P=Path(__file__).resolve().parent;R=P.parents[2]
sys.path.insert(0,str(R/'research/goal096/frozen-v45'))
s=importlib.util.spec_from_file_location('proto',P/'absence_prototype.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
from src.plan.semantic import load_semantic
rows=json.loads((P/'abstentions.json').read_text());out=[]
for x in rows:
 r=x['record']
 if r['id']!='q_e2e4e0639619':continue
 b=r['business_id'];sem=load_semantic(R/'research/goal096/runs/v44-prep/public/sem',b)
 c=m.verify_source_fact(r['question'],'item_rating',db_path=R/f'research/goal096/source-cache/public/{b}.duckdb',readme_text=(R/f'data/public_test/data/{b}/README.md').read_text(),profile=sem.profile)
 out.append(dict(id=r['id'],certificate=c))
 print(r['id'],c['decision'],c['reason'])
(P/'absence-prototype-native-replay.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
