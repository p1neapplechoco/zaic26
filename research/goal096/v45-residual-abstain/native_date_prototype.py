"""Reviewable source-only date granularity gate; standalone, no production hooks.

Absence requires V45's complete source inventory/request proof followed by
fingerprint-matched original workbook date TEXT and exact raw row/date coverage.
Native midnight datetimes alone deliberately never authorize absence.
"""
import datetime as dt
import hashlib
import re
import unicodedata
from collections import Counter
from contextlib import closing
from pathlib import Path

import openpyxl
from src.agent.data_layer import connect_ro,load_meta
from src.plan.readme import parse_readme
from src.plan.roles import column_roles,table_sources,table_sheets
from src.plan.source_facts import verify_source_fact,_text,_column_contract,_valid_column_value

DATE_TEXT = re.compile(r'(?:\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2})')
CLOCK_TEXT = re.compile(r'\b\d{1,2}:\d{2}(?::\d{2})?\b')
CLOCK_MARKER = re.compile(r'\d\s*(?:hours?|hrs?|h|gio|g|a\.?\s*m\.?|p\.?\s*m\.?)(?:\b|(?=\d))')
CLOCK_WORDS = frozenset('gio luc buoi sang trua chieu toi dem khuya ruoi nua kem am pm hour hours clock oclock morning afternoon evening night midnight noon dawn dusk sunset sunrise bedtime dinnertime lunchtime breakfast half past quarter heures stunden'.split())
UNPROVEN_LITERAL_WORDS = CLOCK_WORDS | frozenset('mot hai ba bon tu nam sau bay tam chin muoi one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty at around about before after until since during dat den thuong ghe truoc khi khong nghi khach thong tin khac'.split())
LITERAL_ROLES = frozenset({'customer_name','item_name','supplier_name','staff','brand','item_group','customer_group','unit','base_unit','big_unit','import_unit','channel','area','table','creator'})

def _clock_language(value):
    text=_text(unicodedata.normalize('NFKC',value))
    words=set(re.findall(r'\w+',text))
    return bool(CLOCK_TEXT.search(text) or CLOCK_MARKER.search(text) or words & CLOCK_WORDS)

def _bounded_literal(value):
    """A narrow literal spelling domain, not an arbitrary coarse name role."""
    text=unicodedata.normalize('NFKC',value).strip()
    if not text or len(text.split())!=1:return False
    if any(not (char.isspace() or unicodedata.category(char).startswith('M') or
                char.isalpha() and 'LATIN' in unicodedata.name(char,'')) for char in text):return False
    words=set(_text(text).split())
    roman={'i','ii','iii','iv','v','vi','vii','viii','ix','x','xi','xii','xiii','xiv','xv','xvi','xvii','xviii','xix','xx','xxi','xxii','xxiii','xxiv'}
    # Multiword prose and embedded lexical clocks are never closed merely
    # because a customer/item role or README calls the cell a name.
    folded=_text(text)
    return not any(cue in folded for cue in UNPROVEN_LITERAL_WORDS) and not bool(words & roman)

def _native_cell_closure(readme,meta,workbooks,inventories):
    columns={table:inventory['columns'] for table,inventory in inventories.items()}
    roles=column_roles(readme,columns,table_sources(meta),table_sheets(meta))
    closed=0;closed_sheets=set()
    for table,inventory in inventories.items():
        for identity in inventory['identities']:
            name,declared=identity['extracted'],identity['declared']
            matched=False
            for sheet,rows in workbooks[name].items():
                headers=[]
                for index,row in enumerate(rows[:11]):
                    values=[cell[0] if cell else None for cell in row]
                    if set(v for v in values if v is not None)==set(inventory['columns']):headers.append((index,values))
                if not headers:continue
                if len(headers)!=1:return dict(proven=False,reason='native_column_mapping_ambiguous',file=name,sheet=sheet)
                matched=True;header,names=headers[0]
                if any(cell is not None for row in rows[:header] for cell in row):return dict(proven=False,reason='native_preheader_content_not_closed',file=name,sheet=sheet)
                closed_sheets.add((name,sheet))
                for row in rows[header+1:]:
                    for index,cell in enumerate(row):
                        if cell is None:continue
                        if index>=len(names) or names[index] is None:return dict(proven=False,reason='native_undeclared_cell',file=name,cell=cell[3])
                        column=names[index];value=cell[0]
                        descriptions=[d['description'] for d in readme['columns'] if d['file']==declared and d['column']==column and d.get('sheet') in {None,sheet}]
                        role=roles.get(table,{}).get(column)
                        contract=_column_contract(column,roles.get(table,{}))
                        typed=contract and _valid_column_value(contract,value)
                        literal=isinstance(value,str) and descriptions and role in LITERAL_ROLES and _bounded_literal(value)
                        if not (typed or literal):return dict(proven=False,reason='native_cell_content_not_closed',file=name,cell=cell[3],column=column,role=role)
                        closed+=1
            if not matched:return dict(proven=False,reason='native_column_mapping_unproved',file=name,table=table)
    for name,sheets in workbooks.items():
        for sheet,rows in sheets.items():
            if (name,sheet) not in closed_sheets and any(cell is not None for row in rows for cell in row):return dict(proven=False,reason='native_sheet_not_closed',file=name,sheet=sheet)
    return dict(proven=True,closed_native_cells=closed,basis='whole_value_types_or_single_token_declared_literals')

def _date_text(value):
    if not isinstance(value,str) or not DATE_TEXT.fullmatch(value.strip()):return None
    try:return dt.datetime.strptime(value.strip(),'%Y-%m-%d' if '-' in value else '%d/%m/%Y').date().isoformat()
    except ValueError:return None

def _q(value):return '"'+value.replace('"','""')+'"'

def _native_proof(baseline,db_path,readme_text,source_dir):
    meta=load_meta(db_path);root=Path(source_dir).resolve()
    fp={v[0]:(v[1],v[2]) for v in meta['fingerprint'] if isinstance(v,list) and len(v)==3}
    targets=[v for v in baseline['source_evidence'] if v['source']=='raw_order_date']
    inventories={v['table']:v for v in baseline['source_evidence'] if v['source']=='raw_inventory'}
    if not targets:return dict(proven=False,reason='no_bound_raw_order_date')
    files={i['extracted'] for t in meta['tables'] if t['name']!='calendar' for i in t['source_identities']}
    for name in files:
        path=(root/name).resolve()
        if root not in path.parents or path.suffix.lower()!='.xlsx' or not path.is_file():return dict(proven=False,reason='native_source_unavailable_or_unsupported',file=name)
        actual=(path.stat().st_size,hashlib.sha256(path.read_bytes()).hexdigest())
        if fp.get(name)!=actual:return dict(proven=False,reason='native_fingerprint_mismatch',file=name)
    readme=parse_readme(readme_text);workbooks={};records=[]
    try:
        # A cached formula can hide text/clock information from the raw inventory.
        # Inspect all native sources, even those outside the order-date relation.
        for name in sorted(files):
            with closing(openpyxl.load_workbook(root/name,read_only=True,data_only=False)) as wb:
                sheets={}
                for ws in wb:
                    rows=[]
                    for row in ws.iter_rows():
                        cells=[]
                        for cell in row:
                            value=cell.value
                            if value is None:cells.append(None);continue
                            fmt=str(cell.number_format or 'General')
                            if cell.data_type=='f':return dict(proven=False,reason='native_formula_sidechannel',file=name,cell=cell.coordinate)
                            if isinstance(value,dt.time) or isinstance(value,dt.datetime) and value.time()!=dt.time():return dict(proven=False,reason='native_clock_value',file=name,cell=cell.coordinate)
                            if isinstance(value,str) and _clock_language(value):return dict(proven=False,reason='native_clock_text',file=name,cell=cell.coordinate)
                            if fmt!='General' and re.search('[hs]',fmt.lower()):return dict(proven=False,reason='native_clock_number_format',file=name,cell=cell.coordinate)
                            cells.append((value,cell.data_type,fmt,getattr(cell,'coordinate',None)))
                        rows.append(cells)
                    sheets[ws.title]=rows
            workbooks[name]=sheets
        closure=_native_cell_closure(readme,meta,workbooks,inventories)
        if not closure['proven']:return closure
        con=connect_ro(db_path)
        try:
            for target in targets:
                table,column=target['table'],target['column'];inventory=inventories[table]
                if '_source' not in [c[0] for c in con.execute(f'SELECT * FROM {_q(table)} LIMIT 0').description]:return dict(proven=False,reason='raw_source_lineage_unavailable')
                raw={}
                for source,value,n in con.execute(f'SELECT _source,CAST({_q(column)} AS VARCHAR),count(*) FROM {_q(table)} GROUP BY 1,2').fetchall():
                    if value is None:return dict(proven=False,reason='raw_date_coverage_incomplete')
                    try:d=dt.datetime.fromisoformat(value)
                    except ValueError:return dict(proven=False,reason='raw_date_type_unproved')
                    if d.time()!=dt.time():return dict(proven=False,reason='raw_clock_value')
                    raw.setdefault(source,Counter())[d.date().isoformat()]+=n
                native={};explicit=blank=0
                for identity in inventory['identities']:
                    name,declared=identity['extracted'],identity['declared']
                    for sheet,rows in workbooks[name].items():
                        descriptions=[x['description'] for x in readme['columns'] if x['file']==declared and x['column']==column and x.get('sheet') in {None,sheet}]
                        if not descriptions:continue
                        if any(not re.fullmatch(r'(?:ngay (?:ban|ban hang|dat hang|lap don|giao dich)|(?:sales|order|transaction) date)',_text(d).strip()) for d in descriptions):return dict(proven=False,reason='date_only_readme_contract_unproved')
                        found=[]
                        for index,row in enumerate(rows[:11]):
                            values=[c[0] if c else None for c in row]
                            if values.count(column)==1 and set(v for v in values if v is not None)==set(inventory['columns']):found.append((index,values.index(column)))
                        if len(found)!=1:return dict(proven=False,reason='native_header_mapping_ambiguous',file=name,sheet=sheet)
                        header,pos=found[0];hist=Counter();last=None
                        for row in rows[header+1:]:
                            cell=row[pos] if pos<len(row) else None
                            if cell:
                                value,kind,fmt,coordinate=cell;d=_date_text(value)
                                if kind not in {'s','inlineStr'} or d is None:return dict(proven=False,reason='native_date_text_granularity_unproved',file=name,cell=coordinate,type=kind)
                                last=d;explicit+=1
                            else:blank+=1
                            if last is None:return dict(proven=False,reason='native_leading_date_gap')
                            hist[last]+=1
                        native[name+' / '+sheet]=hist
                if not native or raw!=native:return dict(proven=False,reason='native_raw_date_population_mismatch',table=table)
                records.append(dict(table=table,column=column,native_date_text_cells=explicit,blank_continuations=blank,covered_rows=sum(sum(h.values()) for h in native.values()),source_sheets=len(native)))
        finally:con.close()
    except Exception as exc:return dict(proven=False,reason='native_read_error',error_type=type(exc).__name__)
    for name in files:
        path=root/name
        if (path.stat().st_size,hashlib.sha256(path.read_bytes()).hexdigest())!=fp[name]:return dict(proven=False,reason='native_changed_during_scan',file=name)
    return dict(proven=True,basis='original_date_only_text_plus_exact_raw_population',fingerprint_verified_files=len(files),native_cell_closure=closure,columns=records)

def verify_order_time_native(question,*,db_path,readme_text,profile,source_dir=None):
    baseline=verify_source_fact(question,'order_time',db_path=db_path,readme_text=readme_text,profile=profile)
    if baseline.get('decision')!='unknown' or baseline.get('reason')!='raw_order_date_may_include_clock_values':return baseline
    if source_dir is None:return baseline
    try:proof=_native_proof(baseline,db_path,readme_text,source_dir)
    except Exception as exc:proof=dict(proven=False,reason='native_read_error',error_type=type(exc).__name__)
    baseline['source_evidence'].append(dict(source='native_date_granularity',**proof))
    if proof['proven']:baseline.update(decision='absent',reason='complete_source_native_order_dates_have_day_granularity',source_state='no_recorded_clock_granularity')
    return baseline
