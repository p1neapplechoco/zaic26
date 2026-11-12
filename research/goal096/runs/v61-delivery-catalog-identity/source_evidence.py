"""Read-only TRAIN source-role evidence; never accesses answers or evaluates plans."""
import hashlib,json
from pathlib import Path
import sys
import openpyxl

ROOT=Path(__file__).resolve().parents[4]
HERE=Path(__file__).resolve().parent
PARENT=ROOT/'outputs/worktrees/v60-month-comparison-anchor'
sys.path.insert(0,str(PARENT))
from src.agent.canonical import fold


def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def main():
    projection=ROOT/'research/goal096/runs/clean-train128-collection-design/frozen-cohort-v1/TRAIN_PROJECTION.json'
    rows=json.loads(projection.read_bytes());assert len(rows)==1414 and all(r['fold']=='train' for r in rows)
    businesses={r['business_id'] for r in rows};assert len(businesses)==16 and not businesses & {'biz_112','biz_113','biz_127','biz_130'}
    manifest=ROOT/'research/goal096/runs/v56-dev24-native-tools/proofs/raw30-manifest.json'
    rawpins=json.loads(manifest.read_bytes())['files'];prep=ROOT/'research/goal096/runs/v56-native-preparation-tools/TRAIN_PREPARATION.json'
    preparation=json.loads(prep.read_bytes());assert preparation['raw_manifest_sha256']==sha(manifest)
    pins={str(p.relative_to(ROOT)):sha(p) for p in [projection,manifest,prep]}
    summary={}
    metadata=ROOT/'research/goal096/runs/train128-balanced-source-scope-review/native-metadata'
    for biz in sorted(businesses):
        path=metadata/(biz+'.semantic.json');a=json.loads(path.read_bytes());pins[str(path.relative_to(ROOT))]=sha(path)
        readme=ROOT/'data/train/data'/biz/'README.md';key='data/'+biz+'/README.md';assert sha(readme)==rawpins[key]['sha256'];pins[str(readme.relative_to(ROOT))]=sha(readme)
        v=a['profile'];caps=v.get('capabilities',{})
        summary[biz]={'status':a['status'],'coded_items':a['coded_items'],'imports_unreadable':v['imports_unreadable'],'stock_unreadable':v['stock_unreadable'],'source_errors':v['source_errors'],'unmatched_declared_sources':v.get('unmatched_declared_sources',[]),'delivery_lines':{k:d for k,d in caps.get('delivery_lines',{}).items() if k in {'status','reason','detail'}}}
    candidates={}
    for biz,filename,sheet in [('biz_116','Bao_cao_ban_hang.xlsx','Danh sách hàng hóa'),('biz_118','Danh sách hàng hóa.xlsx','Sheet1')]:
        paths=[p for p in (ROOT/'data/train/data'/biz).iterdir() if p.is_file()]
        for path in paths:
            key='data/'+biz+'/'+path.name;assert sha(path)==rawpins[key]['sha256'];pins[str(path.relative_to(ROOT))]=sha(path)
        book=openpyxl.load_workbook(ROOT/'data/train/data'/biz/filename,read_only=True,data_only=True)
        it=book[sheet].iter_rows(values_only=True);headers=list(next(it));ci,ni=headers.index('Mã hàng hóa'),headers.index('Tên hàng hóa')
        codes,names={},{}
        for row in it:
            if row[ci] is None and row[ni] is None:continue
            assert row[ci] is not None and row[ni] is not None
            code,name=str(row[ci]).strip(),fold(str(row[ni]));codes.setdefault(code,set()).add(name);names.setdefault(name,set()).add(code)
        book.close()
        candidates[biz]={'all_declared_local_files_match_original_raw_receipt':True,'catalog_sheet':sheet,'catalog_identity_columns':['Mã hàng hóa','Tên hàng hóa'],'catalog_distinct_codes':len(codes),'catalog_code_to_multiple_names':sum(len(v)>1 for v in codes.values()),'catalog_name_to_multiple_codes':sum(len(v)>1 for v in names.values()),'catalog_identity_pair_sha256':hashlib.sha256(json.dumps(sorted((k,n) for k,v in codes.items() for n in v),ensure_ascii=False).encode()).hexdigest(),'native_profile':summary[biz]}
    base=ROOT/'research/goal096/runs/clean-dev-train128-collector/terminal-hf-download/actual';binding=json.loads((base/'BINDING.json').read_bytes());assert len(binding['cases'])==128 and {c['business_id'] for c in binding['cases']}==businesses
    pins[str((base/'BINDING.json').relative_to(ROOT))]=sha(base/'BINDING.json')
    measures={};record_hashes=[]
    for case in binding['cases']:
        record=base/'out/cases'/f"{case['index']:03d}"/'sample-record.json'
        if not record.exists():continue
        payload=json.loads(record.read_bytes());record_hashes.append((case['index'],sha(record)))
        for plan in payload.get('plans',[]):
            if isinstance(plan,dict) and plan.get('measure'):measures[plan['measure']]=measures.get(plan['measure'],0)+1
    evidence={'status':'SOURCE_PRESENT_BINDING_GAP_CONFIRMED_NO_ACTUAL_REPREPARATION','eligible_train_contexts':len(rows),'businesses':len(businesses),'profile_summary':summary,'mechanism_candidates':candidates,'saved_plan_projection':{'records_hashed':len(record_hashes),'record_inventory_sha256':hashlib.sha256(json.dumps(record_hashes).encode()).hexdigest(),'measure_counts':measures,'delivered_qty_plans':measures.get('delivered_qty',0),'answer_grade_question_fields_accessed':False},'input_pins':pins,'script_sha256':sha(Path(__file__)),'actual_source_answer_arithmetic':False,'native_model_engine_or_scoring_calls':0,'limits':['Raw workbook inspection used identity columns only; no source quantities/money totals were computed.','Existing source roles/profile and fictional reproduction establish a join mechanism,not a successful rebuilt real capability or quality gain.','The fixed128 saved plans contain no delivered_qty plan; no observed benchmark activation is claimed.']}
    (HERE/'SOURCE_EVIDENCE.json').write_text(json.dumps(evidence,indent=2,ensure_ascii=False)+'\n')
    print(json.dumps({'contexts':len(rows),'businesses':len(businesses),'candidates':candidates,'saved_delivered_qty_plans':measures.get('delivered_qty',0)},ensure_ascii=False))

if __name__=='__main__':main()
