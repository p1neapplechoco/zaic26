"""Proof-only dependency: missing recorded sales-line cost, never inferred COGS.

Called after source_facts' complete readable raw-inventory and identity checks.
No profile omission or executor message is source evidence.
"""
from collections import Counter
import csv
import hashlib
from itertools import chain,islice
from pathlib import Path
import re
from xml.etree import ElementTree
from zipfile import ZipFile

from src.plan.readme import parse_readme,COL_HEAD,COL_LINE
from src.plan.roles import column_roles,norm,table_sheets

COST=r'\b(?:cost|cogs|gia von|gia nhap|gia mua|purchase price|lai gop|loi nhuan|profit|margin)\b'


def _cost_text(value):
    from src.plan.source_facts import _field_text
    return isinstance(value,str) and bool(re.search(COST,re.sub(r'[^a-z0-9]+',' ',_field_text(value))))


def _plain_workbook(path):
    """Accept plain cell workbooks only; never interpret other payload channels."""
    allowed=r'(?:\[Content_Types\]\.xml|_rels/\.rels|docProps/(?:app|core)\.xml|xl/(?:workbook\.xml|_rels/workbook\.xml\.rels|styles\.xml|sharedStrings\.xml|theme/theme\d+\.xml|worksheets/sheet\d+\.xml))'
    local=lambda tag:tag.rsplit('}',1)[-1]
    def cells(root,graph):
        for e in root.iter():
            tag=local(e.tag)
            if tag not in graph or any(local(c.tag) not in graph[tag] for c in e):return False
            if (e.tail or '').strip() or (tag not in {'t','v'} and (e.text or '').strip()):return False
            if tag in {'c','is','si'} and len(e)>1:return False
        return True
    with ZipFile(path) as archive:
        names=archive.namelist()
        if len(names)!=len(set(names)) or any(not re.fullmatch(allowed,n) for n in names):return False
        for name in names:
            if name!='xl/sharedStrings.xml' and not name.startswith('xl/worksheets/'):
                if any(_cost_text(v) for e in ElementTree.fromstring(archive.read(name)).iter() for v in [e.text,e.tail,*e.attrib.values()]):return False
            if name.endswith('.rels'):
                if any(e.get('TargetMode')=='External' for e in ElementTree.fromstring(archive.read(name))):return False
            elif name=='xl/workbook.xml':
                tree=ElementTree.fromstring(archive.read(name))
                if any(local(e.tag)=='definedName' for e in tree.iter()):return False
                if any(local(e.tag) not in {'fileVersion','workbookPr','workbookProtection','bookViews','sheets','definedNames','calcPr'} for e in tree):return False
            elif re.fullmatch(r'xl/worksheets/sheet\d+\.xml',name):
                tree=ElementTree.fromstring(archive.read(name))
                if any(local(e.tag) not in {'sheetPr','dimension','sheetViews','sheetFormatPr','cols','sheetData',
                    'sheetProtection','printOptions','pageMargins','pageSetup'} for e in tree):return False
                if any(local(e.tag)=='f' for e in tree.iter()):return False
                data=next((e for e in tree if local(e.tag)=='sheetData'),None)
                if data is None or not cells(data,{'sheetData':{'row'},'row':{'c'},'c':{'v','is'},'is':{'t'},'t':set(),'v':set()}):return False
                known={'worksheet','sheetPr','outlinePr','pageSetUpPr','tabColor','dimension','sheetViews','sheetView','pane','selection',
                    'sheetFormatPr','cols','col','sheetData','row','c','v','is','t','sheetProtection','printOptions','pageMargins','pageSetup'}
                if any(local(e.tag) not in known for e in tree.iter()):return False
                value_slots={id(e) for e in data.iter() if local(e.tag) in {'t','v'}}
                if any(_cost_text(v) for e in tree.iter() for v in [e.tail,*e.attrib.keys(),*e.attrib.values(),
                    e.text if id(e) not in value_slots else None]):return False
            elif name=='xl/sharedStrings.xml':
                tree=ElementTree.fromstring(archive.read(name))
                if not cells(tree,{'sst':{'si'},'si':{'t'},'t':set()}) or any(_cost_text(e.text) for e in tree.iter()):return False
            elif name=='xl/styles.xml':
                if any(local(e.tag)=='numFmt' for e in ElementTree.fromstring(archive.read(name)).iter()):return False
            elif name=='docProps/core.xml':
                if any(local(e.tag) not in {'creator','lastModifiedBy','created','modified','revision','lastPrinted'}
                    and (e.text or '').strip() for e in ElementTree.fromstring(archive.read(name))):return False
            elif name=='docProps/app.xml':
                if any(local(e.tag) not in {'Application','AppVersion'} for e in ElementTree.fromstring(archive.read(name))):return False
    return True


def sales_cost_request(question,masked_question=None):
    from src.plan.source_facts import _text
    from src.plan.intent import _question_semantics
    masked=question if masked_question is None else masked_question;text=_text(masked)
    if len(text)!=len(question) or re.search(r'["“”‘’`«»]|\b(?:khong|chang|chua|bo qua|ghi chu|luu y|dinh nghia)\b',text):return []
    spans=list(re.finditer(r'\b(?:lai gop|loi nhuan gop|gross profit)\b',text))
    if len(spans)!=1:return []
    period=_question_semantics(masked,{})['fields']['period'];rest=list(text)
    if period.get('state')=='known':
        for evidence in period.get('evidence',[]):
            if evidence.get('source')=='question':rest[evidence['start']:evidence['end']]=' '* (evidence['end']-evidence['start'])
    residual=' '.join(''.join(rest).split()).strip(' ,?.!')
    profit=r'(?:lai gop|loi nhuan gop)';shop=r'(?:(?:cua )?(?:cua hang|shop|tiem) )?'
    command=r'(?:(?:cho (?:toi )?(?:hoi|biet)|tinh|xem) )?'
    request=command+shop+r'(?:tong )?'+profit+r'(?: cua (?:cua hang|shop|tiem))?(?: la)?(?: bao nhieu(?: tien| dong)?)?'
    if not re.fullmatch(request,residual) and not re.fullmatch(r'how much (?:total )?gross profit',residual):return []
    if re.fullmatch(r'(?:tong )?'+profit,residual):return []
    return [dict(source='question',start=m.start(),end=m.end(),text=question[m.start():m.end()]) for m in spans]


def _raw_coverage(source_dir,db_path,meta,columns):
    """Independent raw CSV/XLSX inventory; reject unsupported or ambiguous layouts."""
    from src.agent.data_layer import connect_ro,_q
    from openpyxl import load_workbook
    if source_dir is None:return None
    directory=Path(source_dir)
    if not directory.is_dir() or any(not p.is_file() for p in directory.iterdir()):return None
    fp={f[0]:(f[1],f[2]) for f in meta['fingerprint'] if isinstance(f,list) and len(f)==3}
    files={i['extracted'] for t in meta['tables'] if t['name']!='calendar' for i in t['source_identities']}
    if {p.name for p in directory.iterdir()}!=files|{'README.md'}:return None
    for filename in sorted(files|{'README.md'}):
        p=directory/filename
        with p.open('rb') as stream:pin=hashlib.file_digest(stream,'sha256').hexdigest()
        if fp.get(filename)!=(p.stat().st_size,pin):return None
    def header_key(c):return norm(re.sub(r'(?:\.\d+|_\d+)$','',c))
    def headers(cs):return Counter(header_key(c) for c in cs)
    units={};con=connect_ro(db_path)
    try:
        for table in meta['tables']:
            name=table['name']
            if name=='calendar':continue
            names={d[0] for d in con.execute('SELECT * FROM '+_q(name)+' LIMIT 0').description}
            group=[c for c in ('_source','_sheet') if c in names]
            query='SELECT '+','.join([*map(_q,group),'count(*)'])+' FROM '+_q(name)
            if group:query+=' GROUP BY '+','.join(map(_q,group))
            parts=con.execute(query).fetchall()
            if not parts:parts=[(*([None]*len(group)),0)]
            origins={i['extracted'] for i in table['source_identities']}
            for part in parts:
                attrs=dict(zip(group,part));origin=attrs.get('_source');sheet=attrs.get('_sheet');suffix=None
                if origin is None:
                    if len(origins)!=1:return None
                    filename=next(iter(origins))
                else:
                    matched=[f for f in origins if origin==f or origin.startswith(f+' / ')]
                    if len(matched)!=1:return None
                    filename=matched[0];suffix=origin[len(filename):].removeprefix(' / ') or None
                sheet=sheet or suffix or table.get('sheet')
                if sheet and re.fullmatch(r'\d+ sheets unioned, column _sheet',sheet):return None
                if Path(filename).suffix.lower()=='.csv':
                    if sheet is not None:return None
                elif Path(filename).suffix.lower()!='.xlsx' or not isinstance(sheet,str):return None
                key=(filename,sheet)
                if key in units:return None
                units[key]=(headers(columns[name]),part[-1])
    finally:con.close()
    evidence=[]
    def inspect(filename,sheet,iterator,excel):
        expected,count=units[(filename,sheet)]
        prefix=list(islice(iterator,12 if excel else 1))
        if any(isinstance(v,str) and v.startswith('=') for row in prefix for v in row):return False
        choices=[i for i,row in enumerate(prefix) if expected<=headers([str(c).strip() for c in row if c is not None])]
        if len(choices)!=1:return False
        position=choices[0]
        if any(v is not None and str(v).strip() for row in prefix[:position] for v in row):return False
        raw_headers=prefix[position];active=[bool(c is not None and str(c).strip()) for c in raw_headers]
        actual=headers([str(c).strip() for c,keep in zip(raw_headers,active) if keep])
        if actual!=expected:return False
        rows=0
        for row in chain(prefix[position+1:],iterator):
            if any(isinstance(v,str) and v.startswith('=') for v in row):return False
            if any(_cost_text(v) for v in row):return False
            if not any(v is not None and str(v).strip() for v in row):continue
            if len(row)>len(raw_headers) and any(v is not None and str(v).strip() for v in row[len(raw_headers):]):return False
            if not excel and len(row)!=len(raw_headers):return False
            if any(not active[i] and v is not None and str(v).strip() for i,v in enumerate(row[:len(active)])):return False
            rows+=1
        if rows!=count:return False
        evidence.append(dict(source='independent_raw_coverage',file=filename,sheet=sheet,rows=rows,
            headers=[str(c).strip() for c,keep in zip(raw_headers,active) if keep],sha256=fp[filename][1]))
        return True
    for filename in sorted(files):
        path=directory/filename;expected={s for f,s in units if f==filename}
        if path.suffix.lower()=='.csv':
            if expected!={None}:return None
            with path.open(encoding='utf-8-sig',newline='') as stream:
                if not inspect(filename,None,iter(csv.reader(stream)),False):return None
        elif path.suffix.lower()=='.xlsx':
            if not _plain_workbook(path):return None
            workbook=load_workbook(path,read_only=True,data_only=False)
            try:
                if {s.title for s in workbook.worksheets}!=expected:return None
                for sheet in workbook.worksheets:
                    if not inspect(filename,sheet.title,sheet.iter_rows(values_only=True),True):return None
            finally:workbook.close()
        else:return None
    return evidence


def verify_sales_cost(cert,*,meta,readme_text,columns,nonblank,contracts,note_domains,profile,rulebook_text,db_path,source_dir):
    from src.plan.source_facts import _field_text,_text,_closed_note_domain
    from src.plan.rules import enabled_measures,parse_rulebook,S5
    def done(decision,reason):cert.update(decision=decision,reason=reason);return cert
    if not rulebook_text or 'gross_profit' not in enabled_measures(rulebook_text):return done('unknown','unapproved_gross_profit_dependency')
    row=parse_rulebook(rulebook_text)[S5]['rows']['Lãi gộp']
    cert['source_evidence'].append(dict(source='approved_rulebook_dependency',measure='gross_profit',section=S5,row='Lãi gộp',
        sha256=hashlib.sha256(row['text'].encode()).hexdigest()))
    if profile.get('metadata_conflicts') or meta.get('metadata_conflicts'):return done('unknown','conflicting_source_metadata')
    section=None
    for number,line in enumerate(readme_text.splitlines(),1):
        if line.startswith('## '):
            title=line[3:].strip();section='columns' if COL_HEAD.fullmatch(title) else title
            if section=='columns':continue
        if section=='columns' and COL_LINE.match(line):continue
        content=line
        if section=='File' and (match:=re.match(r'^- `([^`]+)`',line)):
            content=line[:match.start(1)]+' '*len(match[1])+line[match.end(1):]
        if _cost_text(content):
            cert['source_evidence'].append(dict(source='unconsumed_README_cost_content',line=number,text=line))
            return done('unknown','unconsumed_cost_bearing_source_contract')
    coverage=_raw_coverage(source_dir,db_path,meta,columns)
    if not coverage:return done('unknown','independent_raw_source_coverage_unproven')
    cert['source_evidence'].extend(coverage)
    readme=parse_readme(readme_text);sheets=table_sheets(meta);sales=[]
    for declared in {c['file'] for c in readme['columns'] if c['sheet'] is not None}:
        required={norm(c['sheet']) for c in readme['columns'] if c['file']==declared and c['sheet'] is not None}
        represented={norm(sheets[t['name']]) for t in meta['tables'] if t['name'] in sheets
            and any(i['declared']==declared for i in t.get('source_identities',[]))}
        if not required<=represented:return done('unknown','unrepresented_declared_worksheet')
    fingerprint={f[0] for f in meta.get('fingerprint',[]) if isinstance(f,list) and len(f)==3}
    for table in meta['tables']:
        name=table['name']
        if name=='calendar':continue
        cols=columns[name];scopes=[];descriptions={};documented=set()
        for identity in table['source_identities']:
            if identity['extracted'] not in fingerprint:return done('unknown','source_fingerprint_inventory_incomplete')
            source=identity['identity'];sheet=sheets.get(name)
            scoped=[c for c in readme['columns'] if c['file']==identity['declared']]
            if sheet is None and any(c['sheet'] is not None for c in scoped):return done('unknown','unresolved_worksheet_contract')
            scoped=[c for c in scoped if c['sheet'] is None or norm(c['sheet'])==norm(sheet)]
            for column in scoped:
                key=norm(column['column'])
                if _cost_text(column['column']+' '+column['description']) and key not in {norm(c) for c in cols}:
                    return done('unknown','declared_cost_column_missing_from_raw_inventory')
                if key in descriptions and descriptions[key]!=norm(column['description']):return done('unknown','conflicting_source_column_contract')
                descriptions[key]=norm(column['description']);documented.add(key)
            rolemap=column_roles(readme,{name:cols},{name:source},{name:sheet} if sheet else {})[name]
            scopes.append(rolemap)
        if not scopes or any(scope!=scopes[0] for scope in scopes[1:]):return done('unknown','conflicting_source_roles')
        roles=scopes[0];values=set(roles.values());item=bool(values&{'item_id','item_name'})
        if 'order_id' in values and 'import_id' in values:return done('unknown','ambiguous_sales_source_scope')
        sale='order_id' in values and item and bool(values&{'qty','qty_base','amount','unit_price','cost'})
        sale_markers=values&{'line_no','ordered_at','qty','qty_base','amount','unit_price','status_raw','returned_qty'}
        lot_receipt='lot_id' in values and item and not values&{'order_id','line_no','ordered_at','amount','returned_qty'} \
            and any(re.fullmatch(r'so luong nhap(?: \(don vi co ban\)| don vi co ban)?',_text(d)) for d in descriptions.values())
        catalogue=item and not values&{'order_id','lot_id'} and not sale_markers and (
            {'item_id','item_name'}<=values or bool(values&{'factor','big_unit','base_unit','ingredient','rx'}))
        purchase='import_id' in values and not values&{'order_id','ordered_at','amount','unit_price','status_raw','returned_qty','customer_id','customer_name'}
        kind=('sales' if sale else 'purchase' if purchase else
            'lot' if lot_receipt else 'catalogue' if catalogue else
            'order_auxiliary' if 'order_id' in values and not item and bool(values&{'order_total','paid','payment_id','pay_amount','ordered_at'}) else
            'customer_catalogue' if {'customer_id','customer_name'}<=values and not sale_markers and 'order_id' not in values else None)
        if kind is None:return done('unknown','unclassified_source_scope')
        if kind not in {'purchase','lot','catalogue'} and any(_cost_text(v) for v in
                [name,table.get('source'),table.get('sheet'),*[v for i in table['source_identities'] for v in (i['declared'],i['extracted'],i['identity'])]]):
            return done('unknown','uninterpreted_cost_source_identity')
        if sale:
            if table['rows']<=0:return done('unknown','empty_sales_source')
            sales.append(name);cert['source_evidence'].append(dict(source='sales_source',table=name,identities=table['source_identities'],rows=table['rows']))
        for column in cols:
            role=roles.get(column);description=descriptions.get(norm(column),'');count=nonblank[name][column]
            if count and contracts[name].get(column,{}).get('invalid'):
                return done('unknown','invalid_typed_raw_column')
            candidate=role in {'cost','import_price','import_amount','import_total'} or _cost_text(column+' '+description)
            if candidate:
                proof=contracts[name].get(column,{})
                cert['source_evidence'].append(dict(source='raw_cost_candidate',table=name,column=column,role=role,nonblank=count,scope=kind))
                if kind in {'sales','order_auxiliary'}:
                    if sale and role=='cost' and count and proof.get('contract')=='number' and not proof['invalid']:
                        return done('present','recorded_sales_line_cost')
                    return done('unknown','retained_sales_cost_candidate')
                if kind not in {'purchase','lot','catalogue'} or role not in {'cost','import_price','import_amount','import_total'}:
                    return done('unknown','ambiguous_cost_field_scope')
                cert['source_evidence'].append(dict(source='excluded_non_sale_cost',table=name,column=column,scope=kind))
            if not count:
                if role is None:return done('unknown','unclassified_retained_raw_header')
                continue
            if re.search(r'\b(?:ghi chung|thong tin khac|tu do|tuy y|free text)\b',_text(description)):
                return done('unknown','mixed_content_source_column')
            if norm(column) not in documented or role is None or role=='note':
                evidence=[c for c in readme['columns'] if norm(c['column'])==norm(column)
                    and any(c['file']==i['declared'] for i in table['source_identities'])]
                domain=note_domains[name].get(column)
                closed=_closed_note_domain(domain,evidence,roles) if domain else None
                proof=contracts[name].get(column,{})
                if not closed and (not proof.get('contract') or proof['invalid']):return done('unknown','unclassified_or_open_source_column')
    if not sales:return done('unknown','no_positive_sales_source')
    cert['source_state']='sales_line_cost_absent_from_closed_inventory'
    return done('absent','no_sales_line_cost_in_complete_closed_source_inventory')
