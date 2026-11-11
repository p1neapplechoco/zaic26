"""Isolated proof experiment only. Port hooks into source_facts before concurrent use.

Unmapped cells can close an inventory only when every populated value is an
entire spreadsheet error sentinel. Readable content and mixed descriptions retain
V45's conservative behavior. No question, business, item or source-name mappings.
"""
from unittest.mock import patch
from src.plan import source_facts as sf

ERRORS=frozenset({'#NULL!','#DIV/0!','#VALUE!','#REF!','#NAME?','#NUM!','#N/A','#SPILL!','#CALC!','#GETTING_DATA'})

def verify_source_fact(question,fact,**kwargs):
    old_contract=sf._column_contract
    old_valid=sf._valid_column_value
    def contract(column,roles,**options):
        return old_contract(column,roles,**options) or 'spreadsheet_error'
    def valid(kind,value):
        if kind=='spreadsheet_error':return str(value).strip().upper() in ERRORS
        return old_valid(kind,value)
    # This process-local prototype deliberately re-scans the same native source.
    sf._raw_inventory.cache_clear()
    with patch.object(sf,'_column_contract',contract),patch.object(sf,'_valid_column_value',valid):
        result=sf.verify_source_fact(question,fact,**kwargs)
    sf._raw_inventory.cache_clear()
    return result
