"""Independent fictional workbooks for original source granularity proofs."""
import datetime as dt
import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
import duckdb
import openpyxl
P=Path(__file__).resolve().parent;R=P.parents[2]
sys.path.insert(0,str(R/'research/goal096/frozen-v45'))
from src.plan import source_facts as sf

def verify(**kwargs):
    path=P/'native_date_prototype.py'
    if not path.exists():
        kwargs.pop('source_dir',None);return sf.verify_source_fact('Tiệm đông khách nhất mấy giờ?','order_time',**kwargs)
    spec=importlib.util.spec_from_file_location('native',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    return m.verify_order_time_native('Tiệm đông khách nhất mấy giờ?',**kwargs)

class NativeDateProof(unittest.TestCase):
    def source(self,values,*,number_format='General',note=None,raw_values=None,desc='ngày bán'):
        base=P/'synthetic-native';base.mkdir(exist_ok=True);root=Path(tempfile.mkdtemp(dir=base));path=root/'journal.xlsx'
        wb=openpyxl.Workbook();ws=wb.active;ws.title='Transactions';headers=['Mã đơn','Ngày','Tên khách','Thành tiền']+(['Nội dung'] if note is not None else [])
        ws.append(headers)
        for i,value in enumerate(values):
            ws.append([f'R{i}',value,'Cedar',42]+([note] if note is not None else []));ws.cell(i+2,2).number_format=number_format
        wb.save(path);wb.close()
        readme='# Fictional workshop\n## File\n- `journal.xlsx` (xlsx)\n## Cột trong `journal.xlsx`, sheet `Transactions`\n- **Mã đơn**: mã đơn\n- **Ngày**: '+desc+'\n- **Tên khách**: tên khách\n- **Thành tiền**: thành tiền sau giảm\n'+('- **Nội dung**: ghi chú tự do\n' if note is not None else '')
        (root/'README.md').write_text(readme)
        db=root/'native.duckdb';con=duckdb.connect(str(db));con.execute('CREATE TABLE journal("Mã đơn" VARCHAR,"Ngày" TIMESTAMP,"Tên khách" VARCHAR,"Thành tiền" INTEGER,"_source" VARCHAR'+(',"Nội dung" VARCHAR' if note is not None else '')+')')
        last=None
        for i,value in enumerate(raw_values if raw_values is not None else values):
            if value is not None:
                last=value if isinstance(value,dt.datetime) else dt.datetime.combine(value,dt.time()) if isinstance(value,dt.date) else dt.datetime.strptime(str(value).split(' ')[0],'%d/%m/%Y')
            con.execute('INSERT INTO journal VALUES ('+','.join('?' for _ in range(6 if note is not None else 5))+')',[f'R{i}',last,'Cedar',42,'journal.xlsx / Transactions']+([None if str(note).startswith('=') else note] if note is not None else []))
        con.close();identity=dict(extracted=path.name,declared=path.name,identity=path.name,transform='exact')
        fp=[[p.name,p.stat().st_size,hashlib.sha256(p.read_bytes()).hexdigest()] for p in [path,root/'README.md']]
        db.with_suffix('.meta.json').write_text(json.dumps(dict(fingerprint=fp,tables=[dict(name='journal',rows=len(values),sheet='Transactions',source_identities=[identity])],unmatched_declared_sources=[])))
        return dict(db_path=db,readme_text=readme,profile={},source_dir=root)
    def test_original_date_strings_close_clock_requirement(self):
        x=verify(**self.source(['12/02/2044','13/02/2044']));self.assertEqual(x['decision'],'absent',x)
    def test_blank_continuation_is_proved_by_raw_histogram(self):
        x=verify(**self.source(['12/02/2044',None,'13/02/2044']));self.assertEqual(x['decision'],'absent',x)
    def test_native_midnight_datetimes_are_not_date_granularity_proof(self):
        x=verify(**self.source([dt.datetime(2044,2,12),dt.datetime(2044,2,13)],number_format='dd/mm/yyyy'));self.assertNotEqual(x['decision'],'absent',x)
    def test_time_format_on_date_strings_remains_unknown(self):
        x=verify(**self.source(['12/02/2044'],number_format='dd/mm/yyyy hh:mm'));self.assertNotEqual(x['decision'],'absent',x)
    def test_datetime_text_remains_unknown_even_at_midnight(self):
        x=verify(**self.source(['12/02/2044 00:00:00']));self.assertNotEqual(x['decision'],'absent',x)
    def test_raw_histogram_mismatch_remains_unknown(self):
        x=verify(**self.source(['12/02/2044'],raw_values=['13/02/2044']));self.assertNotEqual(x['decision'],'absent',x)
    def test_readable_undocumented_clock_sidechannel_blocks_absence(self):
        x=verify(**self.source(['12/02/2044'],note='đặt lúc 18:10'));self.assertNotEqual(x['decision'],'absent',x)
    def test_uncached_formula_sidechannel_blocks_absence(self):
        x=verify(**self.source(['12/02/2044'],note='=TEXT(NOW(),"hh:mm")'));self.assertNotEqual(x['decision'],'absent',x)
    def test_date_description_with_clock_semantics_is_rejected(self):
        x=verify(**self.source(['12/02/2044'],desc='ngày giờ bán'));self.assertNotEqual(x['decision'],'absent',x)
    def test_source_fingerprint_mismatch_blocks_absence(self):
        kw=self.source(['12/02/2044']);(kw['source_dir']/'journal.xlsx').write_bytes(b'changed');x=verify(**kw);self.assertNotEqual(x['decision'],'absent',x)

if __name__=='__main__':unittest.main()
