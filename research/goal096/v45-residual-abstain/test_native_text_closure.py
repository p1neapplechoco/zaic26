"""Independent clock-language and coarse-role negative controls."""
import importlib.util
from pathlib import Path
import unittest
import hashlib,json
import duckdb,openpyxl
P=Path(__file__).resolve().parent
sp=importlib.util.spec_from_file_location('independent_review',P.parent/'review-next-contracts/test_native_clock_sidechannels.py')
review=importlib.util.module_from_spec(sp);sp.loader.exec_module(review)

class NativeTextClosure(review.NativeClockSidechannels):
    def test_clock_languages_and_free_prose_never_close_customer_cells(self):
        for value in [
            'Cedar - đặt lúc 18h10', 'Cedar đặt lúc 18 giờ 10',
            'Cedar 6pm', 'Cedar lúc 6 p.m.', 'Cedar buổi tối 7',
            'Cedar lúc bảy giờ', 'Cedar bảy rưỡi', 'Cedar 7 tối',
            'Cedar at seven in the evening', 'Cedar half past seven',
            'Cedar 18.10', 'Cedar １８ｈ１０', 'Cedar 七点',
            'Cedar thường ghé sau đóng cửa', 'Cedar / thông tin khác',
            'Cedar khách đến trước khi nghỉ',
            'Seventeen', 'Sunset', 'VIIpm', 'lúcbảygiờ',
        ]:
            with self.subTest(value=value):
                x=self.certificate(value)
                self.assertEqual(x['decision'],'unknown',x)


    def mutated_certificate(self,change):
        kw=review.fixture.NativeDateProof().source(['12/02/2044'])
        path=kw['source_dir']/'journal.xlsx';wb=openpyxl.load_workbook(path)
        con=duckdb.connect(str(kw['db_path']))
        if change=='item_prose':
            wb.active.cell(1,3).value='Tên hàng';wb.active.cell(2,3).value='Cedar additional undecoded material'
            con.execute('ALTER TABLE journal RENAME COLUMN "Tên khách" TO "Tên hàng"')
            con.execute('UPDATE journal SET "Tên hàng" = ?', ['Cedar additional undecoded material'])
            kw['readme_text']=kw['readme_text'].replace('**Tên khách**: tên khách','**Tên hàng**: tên hàng')
            (kw['source_dir']/'README.md').write_text(kw['readme_text'])
        elif change=='undeclared_cell':wb.active.cell(2,5).value='additional undecoded material'
        elif change=='preheader':wb.active.insert_rows(1);wb.active.cell(1,1).value='Seventeen'
        elif change=='unmapped_sheet':wb.create_sheet('Context').cell(1,1).value='Seventeen'
        con.close();wb.save(path);wb.close()
        mp=kw['db_path'].with_suffix('.meta.json');meta=json.loads(mp.read_text())
        for fp in meta['fingerprint']:
            source=kw['source_dir']/fp[0]
            fp[1:]=[source.stat().st_size,hashlib.sha256(source.read_bytes()).hexdigest()]
        mp.write_text(json.dumps(meta))
        baseline=review.verify_source_fact('Tiệm đông khách nhất mấy giờ?','order_time',**{k:v for k,v in kw.items() if k!='source_dir'})
        self.assertEqual(baseline['reason'],'raw_order_date_may_include_clock_values',baseline)
        return review.fixture.verify(**kw)

    def test_coarse_item_role_cannot_close_free_prose(self):
        self.assertEqual(self.mutated_certificate('item_prose')['decision'],'unknown')
    def test_undeclared_native_cell_is_not_discarded(self):
        self.assertEqual(self.mutated_certificate('undeclared_cell')['decision'],'unknown')
    def test_unclassified_preheader_is_not_discarded(self):
        self.assertEqual(self.mutated_certificate('preheader')['decision'],'unknown')
    def test_unmapped_native_sheet_is_not_discarded(self):
        self.assertEqual(self.mutated_certificate('unmapped_sheet')['decision'],'unknown')

if __name__=='__main__':unittest.main(verbosity=2)
