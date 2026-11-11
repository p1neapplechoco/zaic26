import importlib.util,json
from pathlib import Path
P=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('r',P/'reproduce.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
sem=m.load_semantic(P/'sem36','dev_012');names=m.NameIndex.from_semantic(sem)
rows=[]
for x in m.ROWS:
 r=x['record'];p=m.plans.get(r['id'])
 if r['business_id']!='dev_012' or not p:continue
 out=m.evaluate(p,sem,names,r['as_of_date'],m.CAL)
 rows.append(dict(id=r['id'],plan=p,result=out,diagnostic_matches_reference=out.get('answer')==x['score']['reference'].get('answer')))
print(json.dumps(rows,ensure_ascii=False))
(P/'sem36-replay.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2))
