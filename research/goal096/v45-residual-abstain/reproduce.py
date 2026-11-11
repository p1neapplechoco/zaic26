"""Diagnostic only: frozen V45, local raw sources, no network/model calls or training outputs."""
import json
import re
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'research/goal096/frozen-v45'))
from src.plan.semantic import load_semantic
from src.plan.names import NameIndex
from src.plan.engine import evaluate
from src.plan.periods import load_calendar
from src.plan.source_facts import _raw_inventory, _field_text, _text, _closed_note_domain
from src.plan.readme import parse_readme
from src.plan.roles import column_roles, table_sources, table_sheets
from src.agent.data_layer import load_meta
from src.plan.scope import check_scope
from src.plan.intent import check_intent

ROWS = json.loads((OUT / 'abstentions.json').read_text())
SEM = ROOT / 'research/goal096/runs/v44-prep/public/sem'
CAL = load_calendar(str(ROOT / 'data/public_test/calendar.csv'))

def raw_path(biz):
    p = ROOT / f'research/goal096/source-cache/public/{biz}.duckdb'
    return p if p.exists() else ROOT / f'local/v11-public-source-audit/db/{biz}.duckdb'

def source_inventory(biz):
    path = raw_path(biz)
    readme = (ROOT / f'data/public_test/data/{biz}/README.md').read_text()
    mp = path.with_suffix('.meta.json')
    sig = (path.stat().st_mtime_ns,path.stat().st_size,mp.stat().st_mtime_ns,mp.stat().st_size)
    columns,stats,evidence,notes,identities,contracts = _raw_inventory(str(path.resolve()),readme,sig)
    meta = load_meta(path)
    rm = parse_readme(readme)
    roles = column_roles(rm,columns,table_sources(meta),table_sheets(meta))
    declared = {t['name']:{x['declared'] for x in t['source_identities']} for t in meta['tables'] if t['name']!='calendar'}
    blockers = []
    con = __import__('duckdb').connect(str(path),read_only=True)
    try:
        for table,cols in columns.items():
            for col in cols:
                if not stats[table][col]: continue
                descriptions = [d for d in rm['columns'] if d['file'] in declared[table] and d['column']==col]
                role = roles.get(table,{}).get(col)
                vals = notes[table].get(col)
                closed = _closed_note_domain(vals,descriptions,roles.get(table,{})) if vals else None
                opaque = (not descriptions or role in {None,'note'} or re.search(r'\b(?:note|comment|ghi chu|noi dung|description)\b',_text(col)))
                proof = contracts[table].get(col)
                mixed = any(re.search(r'\b(?:ghi chung|thong tin khac|tu do|tuy y|free text|ghi chu)\b',_text(d['description'])) for d in descriptions)
                if closed: continue
                if (opaque and not (proof and not proof['invalid'])) or mixed:
                    qt='"'+table.replace('"','""')+'"';qc='"'+col.replace('"','""')+'"'
                    values=sorted(vals) if vals is not None else [str(x[0]) for x in con.execute(f'SELECT DISTINCT {qc} FROM {qt} WHERE {qc} IS NOT NULL LIMIT 12').fetchall()]
                    blockers.append(dict(table=table,column=col,role=role,nonblank=stats[table][col],contract=proof,descriptions=descriptions,distinct_notes=len(vals) if vals is not None else None,values=values[:60]))
        date_values={}
        if biz=='dev_005':
            for table,rs in roles.items():
                for col,role in rs.items():
                    if role=='ordered_at':
                        qt='"'+table.replace('"','""')+'"';qc='"'+col.replace('"','""')+'"'
                        date_values[table+'.'+col]=con.execute(f'SELECT count(*), count(DISTINCT {qc}), count(*) FILTER(WHERE regexp_matches(CAST({qc} AS VARCHAR), \'[0-9]{{1,2}}:[0-9]{{2}}\')) FROM {qt} WHERE {qc} IS NOT NULL').fetchone()
    finally: con.close()
    return biz,dict(path=str(path.relative_to(ROOT)),blockers=blockers,date_clock_coverage=date_values)

def month(m): return {'kind':'month','month':m}
plans = {
'q_052834325528':dict(type='percent',measure='revenue',period=month('2025-10'),where=[dict(field='shift',value='afternoon')],compare=dict(kind='pct_vs',where=[dict(field='shift',value='morning')])),
'q_32733a8ce625':dict(type='string',measure='revenue',period=month('2025-10'),by='model',pick=dict(order='desc',k=1,output='key')),
'q_393d0d4ee0e2':dict(type='number',measure='qty',args=dict(base_unit='lon'),period=dict(kind='yesterday')),
'q_4c24acd737a8':dict(type='number',measure='customer_pays',period=month('2026-02')),
'q_4e280a1755de':dict(type='number',measure='order_count',where=[dict(field='job',value='electrical_repair')],period=month('2025-08')),
'q_4f77d67fdf9c':dict(type='number',measure='revenue',period=month('2025-11'),by='day',having=dict(op='gte',value=9500000),pick=dict(output='count')),
'q_62010007db00':dict(type='list',items=[dict(type='number',measure='revenue',period=month('2026-'+m)) for m in ['04','05','06']]),
'q_6d42e3d7b79b':dict(type='number',measure='instalments_overdue',period=dict(kind='until',date='2026-06-01')),
'q_78b9ca050ca1':dict(type='number',measure='customer_pays',period=dict(kind='this_month')),
'q_a8d7ce013c6d':dict(type='number',measure='instalments_overdue',period=dict(kind='until',date='2025-11-26')),
'q_af96aaf1f4e2':dict(type='number',measure='order_count',where=[dict(field='due_date',op='gte',value='2026-02-01'),dict(field='due_date',op='lte',value='2026-02-28')],period=dict(kind='until',date='2026-01-05')),
'q_b01bee67cde2':dict(type='number',measure='stock',period=dict(kind='today'),by='item',having=dict(op='eq',value=0),pick=dict(output='count')),
'q_bfbe25641230':dict(type='number',measure='debt_collected',period=month('2026-06')),
'q_c38425d8aec8':dict(type='number',measure='order_count',where=[dict(field='job',value='tube_patch')],period=dict(kind='this_month')),
'q_cfa36137a14a':dict(type='percent',measure='revenue',where=[dict(field='customer_group',value='thân thiết')],period=month('2026-04'),compare=dict(kind='share')),
}

def main():
    unans=sorted({x['record']['business_id'] for x in ROWS if x['score']['reference_type']=='unanswerable'})
    with ThreadPoolExecutor(max_workers=4) as pool:
        sources=dict(pool.map(source_inventory,unans))
    (OUT/'source-blockers.json').write_text(json.dumps(sources,ensure_ascii=False,indent=2,default=str))
    sems={};results=[];identities=[]
    for x in ROWS:
        r=x['record'];biz=r['business_id']
        if biz not in sems:
            sem=load_semantic(SEM,biz);sems[biz]=(sem,NameIndex.from_semantic(sem))
        sem,names=sems[biz]
        if r['id'] not in plans:
            for s in r['samples']:
                p=next((p for p in s['plans'] if p and p.get('where') and any(w['field']=='item' for w in p['where'])),None)
                if not p:continue
                query=next(w['value'] for w in p['where'] if w['field']=='item')
                try: result=evaluate(p,sem,names,r['as_of_date'],CAL)
                except Exception as exc: result={'error':str(exc)}
                from difflib import SequenceMatcher
                pairs=sorted({(n,k) for n,k in names.pairs['item']},key=lambda nk:SequenceMatcher(None,query.casefold(),nk[0].casefold()).ratio(),reverse=True)
                identities.append(dict(id=r['id'],query=query,literal_plan_result=result,candidates=pairs[:4]))
                break
            continue
        p=plans[r['id']];trace=[]
        try: result=evaluate(p,sem,names,r['as_of_date'],CAL,trace)
        except Exception as exc:result={'error':str(exc)}
        try:scope=check_scope(p,r['question'],names,deterministic_intent=r.get('intent'))
        except Exception as exc:scope={'error':str(exc)}
        try:intent=check_intent(p,r['intent'],as_of=r['as_of_date'],calendar=CAL)
        except Exception as exc:intent={'error':str(exc)}
        results.append(dict(id=r['id'],business_id=biz,plan=p,result=result,scope=scope,intent=intent,sql=trace))
    (OUT/'handwritten-plan-replay.json').write_text(json.dumps(dict(semantic_cache='source-only SEM35; frozen V45 engine SEM36',results=results),ensure_ascii=False,indent=2,default=str))
    (OUT/'identity-diagnostics.json').write_text(json.dumps(identities,ensure_ascii=False,indent=2,default=str))
    print(json.dumps({'source_businesses':len(sources),'handwritten_plans':len(results),'identity_cases':len(identities),'results':[(r['id'],r['result']) for r in results]},ensure_ascii=False))

if __name__=='__main__':main()
