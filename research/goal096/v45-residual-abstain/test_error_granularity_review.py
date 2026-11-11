"""Counterexamples distinguish literal CSV text from native spreadsheet errors."""
import hashlib,importlib.util,json,sys,unittest
from pathlib import Path
P=Path(__file__).resolve().parent;R=P.parents[2]
sys.path.insert(0,str(R/'research/goal096/frozen-v45'))
s=importlib.util.spec_from_file_location('fixtures',P/'test_absence_prototype.py');fixtures=importlib.util.module_from_spec(s);s.loader.exec_module(fixtures)
UNSAFE='--unsafe-v1' in sys.argv
if UNSAFE:sys.argv.remove('--unsafe-v1')
def verify(question,fact,**kwargs):
 path=P/('absence_prototype_v1_unsafe.py' if UNSAFE else 'absence_prototype.py')
 sp=importlib.util.spec_from_file_location('errors',path);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m)
 return m.verify_source_fact(question,fact,**kwargs)
class ErrorGranularityReview(fixtures.SourceAbsence):
 # Original positive expectations are intentionally replaced: CSV has no native
 # error-cell type, and its undocumented contents cannot supply this contract.
 def test_all_error_cells_cannot_supply_gender(self):
  x=verify('Khách nữ mua bao nhiêu tiền?','customer_gender',**self.make(['#N/A','#VALUE!','#REF!']))
  self.assertEqual(x['decision'],'unknown',x)
 def test_all_error_cells_cannot_supply_staff_rating(self):
  x=verify('Nhân viên nào thân thiện nhất?','staff_rating',**self.make(['#DIV/0!','#NUM!']))
  self.assertEqual(x['decision'],'unknown',x)
class NativeTypedErrorProof(unittest.TestCase):
 def source(self,cells):
  import tempfile,openpyxl
  root=P/'synthetic-native-errors';root.mkdir(exist_ok=True)
  d=Path(tempfile.mkdtemp(dir=root));path=d/'supplement.xlsx';wb=openpyxl.Workbook();ws=wb.active;ws.append(['Supplement'])
  for i,(value,kind) in enumerate(cells,2):ws.cell(i,1,value);ws.cell(i,1).data_type=kind
  wb.save(path);wb.close();return path
 def proof(self,cells):
  path=self.source(cells);sp=importlib.util.spec_from_file_location('reviewed',P/'absence_prototype.py');m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m)
  return m.native_error_granularity(path,'Supplement',expected_bytes=path.stat().st_size,expected_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
 def test_typed_errors_have_proven_native_granularity(self):
  self.assertTrue(self.proof([('#N/A','e'),('#VALUE!','e')])['proven'])
 def test_same_strings_with_literal_cell_type_are_unproved(self):
  self.assertFalse(self.proof([('#N/A','s'),('#VALUE!','s')])['proven'])
 def test_error_and_readable_rating_is_unproved(self):
  self.assertFalse(self.proof([('#N/A','e'),('staff rating 4','s')])['proven'])
 def test_error_formula_without_native_error_result_is_unproved(self):
  self.assertFalse(self.proof([('=NA()','f')])['proven'])
 def test_error_code_followed_by_text_is_unproved(self):
  self.assertFalse(self.proof([('#VALUE! positive feedback','s')])['proven'])

if __name__=='__main__':unittest.main()
