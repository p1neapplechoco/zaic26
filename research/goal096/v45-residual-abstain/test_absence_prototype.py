"""Current conservative CSV controls; V1 lexical closure is rejected."""
import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
import duckdb
P=Path(__file__).resolve().parent;ROOT=P.parents[2]
sys.path.insert(0,str(ROOT/'research/goal096/frozen-v45'))
from src.plan import source_facts as sf

def verify(*args,**kwargs):
    file=P/'absence_prototype.py'
    if not file.exists():return sf.verify_source_fact(*args,**kwargs)
    s=importlib.util.spec_from_file_location('prototype',file);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
    return m.verify_source_fact(*args,**kwargs)

class SourceAbsence(unittest.TestCase):
    def make(self,values,*,extra=None,description='résultat de calcul',column='Auxiliaire'):
        # French neutral supplementary header: no public column names/synonyms.
        root=P/'synthetic';root.mkdir(exist_ok=True)
        d=Path(tempfile.mkdtemp(dir=root));db=d/'native.duckdb'
        cols={'Mã đơn':'mã đơn','Tên khách':'tên khách','Thành tiền':'thành tiền sau giảm',column:description}
        if extra:cols.update({key:key for key in extra})
        readme='# Fictional atelier\n## File\n- `ledger.csv` (csv)\n## Cột trong `ledger.csv`\n'+''.join(f'- **{k}**: {v}\n' for k,v in cols.items())
        c=duckdb.connect(str(db));c.execute('CREATE TABLE ledger('+','.join('"'+k+'" VARCHAR' for k in cols)+')')
        for i,value in enumerate(values):c.execute('INSERT INTO ledger VALUES ('+','.join('?' for _ in cols)+')',[str(i),'Aster','123',value,*((extra or {}).values())])
        c.close();ident=dict(extracted='ledger.csv',declared='ledger.csv',identity='ledger.csv',transform='exact')
        db.with_suffix('.meta.json').write_text(json.dumps(dict(fingerprint=[['README.md',len(readme),hashlib.sha256(readme.encode()).hexdigest()]],tables=[dict(name='ledger',rows=len(values),source_identities=[ident])],unmatched_declared_sources=[])))
        return dict(db_path=db,readme_text=readme,profile={})
    def test_all_error_cells_cannot_supply_gender(self):
        x=verify('Khách nữ mua bao nhiêu tiền?','customer_gender',**self.make(['#N/A','#VALUE!','#REF!']))
        self.assertEqual(x['decision'],'unknown',x)
    def test_all_error_cells_cannot_supply_staff_rating(self):
        x=verify('Nhân viên nào thân thiện nhất?','staff_rating',**self.make(['#DIV/0!','#NUM!']))
        self.assertEqual(x['decision'],'unknown',x)
    def test_one_readable_value_keeps_fact_unknown(self):
        x=verify('Khách nữ mua bao nhiêu tiền?','customer_gender',**self.make(['#VALUE!','khách nữ']))
        self.assertNotEqual(x['decision'],'absent',x)
    def test_error_substring_is_readable_content(self):
        x=verify('Nhân viên nào thân thiện nhất?','staff_rating',**self.make(['#VALUE! đánh giá tốt']))
        self.assertNotEqual(x['decision'],'absent',x)
    def test_explicit_recorded_fact_wins_over_error_metadata(self):
        x=verify('Khách nữ mua bao nhiêu tiền?','customer_gender',**self.make(['#VALUE!'],extra={'Giới tính':'Nữ'}))
        self.assertEqual(x['decision'],'present',x)
    def test_unreadable_inventory_cannot_be_closed_by_errors(self):
        kw=self.make(['#VALUE!']);kw['profile']={'source_errors':[{'error':'missing'}]}
        x=verify('Khách nữ mua bao nhiêu tiền?','customer_gender',**kw)
        self.assertEqual(x['decision'],'unknown',x)
    def test_negated_requirement_stays_unbound(self):
        x=verify('Không hỏi khách nữ mua bao nhiêu tiền, chỉ tính doanh thu?','customer_gender',**self.make(['#VALUE!']))
        self.assertEqual(x['decision'],'unbound',x)
    def test_mixed_description_stays_unknown(self):
        x=verify('Khách nữ mua bao nhiêu tiền?','customer_gender',**self.make(['#VALUE!'],description='ghi chú tự do, giới tính ghi chung'))
        self.assertNotEqual(x['decision'],'absent',x)

if __name__=='__main__':unittest.main()
