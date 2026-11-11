"""Native granularity evidence only; no changes to cached source or main pipeline."""
from pathlib import Path
from collections import Counter
import hashlib,json,csv,datetime,re
import openpyxl
P=Path(__file__).resolve().parent;R=P.parents[2]

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def audit_dates():
    root=R/'data/public_test/data/dev_005';meta=json.loads((R/'research/goal096/source-cache/public/dev_005.meta.json').read_text())
    fingerprint={x[0]:(x[1],x[2]) for x in meta['fingerprint'] if isinstance(x,list)}
    table=next(t for t in meta['tables'] if t['name']=='banhang');out=[]
    for identity in table['source_identities']:
        path=root/identity['extracted'];w=openpyxl.load_workbook(path,read_only=True,data_only=False)
        record=dict(file=path.name,sha256=sha(path),bytes=path.stat().st_size,fingerprint_match=(path.stat().st_size,sha(path))==fingerprint[path.name],sheets=[])
        for sheet in w:
            header=None;position=None;counts=Counter();formats=Counter();types=Counter();unknown=[];examples={};rows=0;header_cells=[]
            for row in sheet.iter_rows():
                values=[c.value for c in row]
                if header is None:
                    if 'Mã đơn hàng' in values and 'Ngày đặt hàng' in values:
                        position=values.index('Ngày đặt hàng');header=getattr(row[position],'row',None);header_cells=[str(v) for v in values if v is not None]
                    continue
                rows+=1
                if position>=len(row):counts['blank']+=1;continue
                c=row[position];v=c.value
                if v is None or not str(v).strip():counts['blank']+=1;continue
                types[c.data_type]+=1;formats[str(c.number_format)]+=1
                if isinstance(v,str) and re.fullmatch(r'(?:\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2})',v.strip()):kind='native_date_text'
                elif isinstance(v,datetime.datetime):kind='native_datetime'
                elif isinstance(v,datetime.date):kind='native_date'
                elif c.data_type=='f':kind='formula'
                else:kind='unknown'
                counts[kind]+=1;examples.setdefault(kind,dict(cell=getattr(c,'coordinate',None),value=str(v),type=c.data_type,format=c.number_format))
                if kind!='native_date_text' and len(unknown)<6:unknown.append(dict(cell=getattr(c,'coordinate',None),value=str(v),type=c.data_type,format=c.number_format))
            record['sheets'].append(dict(sheet=sheet.title,header_row=header,headers=header_cells,data_rows=rows,date_counts=dict(counts),number_formats=dict(formats),cell_types=dict(types),examples=examples,non_text_date_examples=unknown))
        w.close();out.append(record)
    return dict(raw_table_rows=table['rows'],raw_sources=len(table['source_identities']),native_files=out)

def audit_errors():
    path=R/'data/public_test/data/dev_007/danh_muc_hang.csv';meta=json.loads((R/'research/goal096/source-cache/public/dev_007.meta.json').read_text());fp=next(x for x in meta['fingerprint'] if isinstance(x,list) and x[0]==path.name)
    with path.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    values=Counter(r['Tra cứu thông tin bổ sung'] for r in rows)
    return dict(file=path.name,suffix=path.suffix,sha256=sha(path),fingerprint_match=[path.name,path.stat().st_size,sha(path)]==fp,rows=len(rows),supplemental_values=dict(values),native_cell_type='CSV text; no spreadsheet error type metadata',documented_column='Tra cứu thông tin bổ sung' in (path.parent/'README.md').read_text())

if __name__=='__main__':
    dates=audit_dates();errors=audit_errors();(P/'native-granularity.json').write_text(json.dumps(dict(order_dates=dates,spreadsheet_errors=errors),ensure_ascii=False,indent=2))
    print(json.dumps(dict(files=len(dates['native_files']),fingerprints=all(f['fingerprint_match'] for f in dates['native_files']),date_kinds=dict(sum((Counter(s['date_counts']) for f in dates['native_files'] for s in f['sheets']),Counter())),errors=errors),ensure_ascii=False))
