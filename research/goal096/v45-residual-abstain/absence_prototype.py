"""Conservative revision: CSV error-looking text supplies no absence proof.

V1's lexical closure is preserved in absence_prototype_v1_unsafe.py solely to
reproduce the rejected hypothesis. Production candidates must never use it.
"""
import hashlib
from pathlib import Path
import openpyxl
from src.plan import source_facts as sf
ERRORS=frozenset({'#NULL!','#DIV/0!','#VALUE!','#REF!','#NAME?','#NUM!','#N/A','#SPILL!','#CALC!','#GETTING_DATA'})

def native_error_granularity(path,column,*,expected_bytes,expected_sha256):
    """Describe unusable native errors; this alone never certifies a missing fact."""
    path=Path(path)
    if path.suffix.lower()!='.xlsx':return dict(proven=False,reason='source_has_no_native_error_type')
    if not path.is_file() or (path.stat().st_size,hashlib.sha256(path.read_bytes()).hexdigest())!=(expected_bytes,expected_sha256):return dict(proven=False,reason='native_fingerprint_mismatch')
    count=0;matches=0
    try:
        wb=openpyxl.load_workbook(path,read_only=True,data_only=False)
        try:
            for ws in wb:
                position=None
                for row in ws.iter_rows():
                    if position is None:
                        values=[c.value for c in row]
                        if values.count(column)==1:position=values.index(column);matches+=1
                        continue
                    if position>=len(row):continue
                    cell=row[position]
                    if cell.value is None:continue
                    if cell.data_type!='e' or str(cell.value) not in ERRORS:return dict(proven=False,reason='literal_formula_or_readable_content',cell=getattr(cell,'coordinate',None),native_type=cell.data_type)
                    count+=1
        finally:wb.close()
    except Exception as exc:return dict(proven=False,reason='native_read_error',error_type=type(exc).__name__)
    return dict(proven=matches==1 and count>0,reason='typed_native_error_cells_only' if matches==1 and count>0 else 'native_column_mapping_unproved',native_error_cells=count)

def verify_source_fact(question,fact,**kwargs):
    # No additional certificate: CSV spelling cannot prove a native error type.
    kwargs.pop('source_dir',None)
    return sf.verify_source_fact(question,fact,**kwargs)
