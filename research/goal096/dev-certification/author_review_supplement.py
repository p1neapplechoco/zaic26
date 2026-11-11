"""Independent explicit-unit supplement; no proposed plans/reference answers read."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];OUT=Path(__file__).resolve().parent
ids={29,30,33,34,43,52,57}
inputs={x['example_index']:x for x in map(json.loads,(OUT/'request-review-input.jsonl').read_text().splitlines()) if x['example_index'] in ids}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def qty(month,field,value):return {'type':'number','measure':'qty','args':{},'period':{'kind':'month','month':month},'where':[{'field':field,'op':'eq','value':value}]}
S={
29:(qty('2026-03','size','M'),['tháng 3/2026','số ly size M','mọi loại đồ uống'],'All size M drinks, summed base ly. No single-item narrowing. Under TRAIN café rule size is terminal (M) case-insensitive; source stock catalogue contains 21 such items, each ly.'),
30:(qty('2025-05','size','M'),['tháng 5/2025','số ly size M','mọi loại đồ uống'],'All size M drinks, summed base ly. Preserve all drink types; no conversion, count rows or money substitution.'),
33:(qty('2025-08','size','M'),['tháng 8/2025','bn ly size m'],'All size M drinks, terminal (M) source naming rule; case-insensitive m. Requested physical quantity ly, not sales revenue.'),
34:(qty('2026-05','item','Trà sữa trân châu (L)'),['thang 5 nam 2026','may ly Tra sua tran chau (L)'],'Exact large pearl milk tea item only, base ly from stock source. (L) is part of item scope; do not select all L drinks.'),
43:(qty('2026-03','item','Bánh tiramisu'),['Tháng 3/2026','bao nhiêu cái Bánh tiramisu'],'Exact tiramisu product (catalogue code SP0050), base cái. Source unit table SP0050 explicitly converts hộp to 6 cái; summed converted base quantity retains boxes and individual pieces.'),
52:(qty('2026-04','item','Nếp cái hoa vàng'),['Tháng 4/2026','bao nhiêu kg Nếp cái hoa vàng'],'Exact rice variety only, requested kg. Physical sale source has 253 rows for this item, all source unit kg; no factor inferred from unrelated rice or product name.'),
57:(qty('2025-03','item','Nếp cái hoa vàng'),['thang 3/2025','bao nhieu kg nep cai hoa vang'],'Exact rice variety, base kg, no other rice pooling; unaccented name resolves to recorded complete source name.'),
}
stock=ROOT/'data/train/data/biz_105/TonKho.xlsx'
proofs={
29:{'physical_source':str(stock.relative_to(ROOT)),'sha256':sha(stock),'selection':'item name suffix (M), case-insensitive','selected_source_rows':21,'base_unit_counts':{'ly':21}},
30:{'physical_source':str(stock.relative_to(ROOT)),'sha256':sha(stock),'selection':'item name suffix (M), case-insensitive','selected_source_rows':21,'base_unit_counts':{'ly':21}},
33:{'physical_source':str(stock.relative_to(ROOT)),'sha256':sha(stock),'selection':'item name suffix (M), case-insensitive','selected_source_rows':21,'base_unit_counts':{'ly':21}},
34:{'physical_source':str(stock.relative_to(ROOT)),'sha256':sha(stock),'selection':'Trà sữa trân châu (L)','selected_source_rows':1,'base_unit_counts':{'ly':1}},
43:{'physical_source':'data/train/data/biz_106/DanhSachSanPham.xlsx','sha256':sha(ROOT/'data/train/data/biz_106/DanhSachSanPham.xlsx'),'selection':'Bánh tiramisu / SP0050','selected_source_rows':1,'base_unit_counts':{'cái':1},'conversion_source':'data/train/data/biz_106/DanhSachDonViTinh.xlsx','conversion_source_sha256':sha(ROOT/'data/train/data/biz_106/DanhSachDonViTinh.xlsx'),'conversion_row':{'Mã hàng':'SP0050','ĐVT':'hộp','Quy đổi':6}},
52:{'physical_source':'data/train/data/biz_107/SoBanHang.xlsx','sha256':sha(ROOT/'data/train/data/biz_107/SoBanHang.xlsx'),'selection':'Nếp cái hoa vàng','selected_source_rows':253,'base_unit_counts':{'kg':253}},
57:{'physical_source':'data/train/data/biz_107/SoBanHang.xlsx','sha256':sha(ROOT/'data/train/data/biz_107/SoBanHang.xlsx'),'selection':'Nếp cái hoa vàng','selected_source_rows':253,'base_unit_counts':{'kg':253}},
}
observations={x['example_index']:x for x in json.loads((OUT/'supplement-unit-observations.json').read_text())}
rows=[]
for i in sorted(ids):
 q=inputs[i];plan,evidence,note=S[i]
 proof=proofs[i]
 if i in observations:
  ob=observations[i];proof['requested_month_sale_scope']={**ob,'source_sha256':sha(ROOT/'data/train/data'/q['business_id']/ob['source_file'])}
 proof['conclusion']='Requested source cohort or exact item is entirely in the requested base unit. args.base_unit would be redundant with the independently verified scope; its omission does not widen or narrow that scope.'
 row={'example_index':i,'question_id':q['question_ids'][0],'business_id':q['business_id'],'as_of_date':q['as_of_date'],'reviewer':'independent_request_review','review_method':'Codex request-first review blinded to proposed plan and reference answer, physical unit supplement','original_request_sha256':sha(ROOT/'data/train/questions.jsonl'),'question_text_sha256':hashlib.sha256(q['question'].encode()).hexdigest(),'policy_path':'data/train/rulebook.md','policy_sha256':sha(ROOT/'data/train/rulebook.md'),'business_readme_path':f"data/train/data/{q['business_id']}/README.md",'business_readme_sha256':sha(ROOT/'data/train/data'/q['business_id']/'README.md'),'decision':'reviewed','request_evidence':evidence,'expected_plan':plan,'source_unit_proof':proof,'semantic_notes':{'measure':'qty: summed proven base quantity from counted orders','period':plan['period'],'scope':plan['where'],'unit':'ly' if i in {29,30,33,34} else 'cái' if i==43 else 'kg','order':'scalar, no ranking','output_grain':'one numeric total in requested base unit','review':note},'policy_sections':['§1 counted orders exclude cancelled and returned','§2 full named calendar months','§3 requested base-unit quantity scope','§6 café terminal size suffix rule','§10 source-defined conversion factors']}
 if i in {29,30,33,34}:
  row['review_method']='Independently authored request slots and physical unit supplement; initial inherited context included earlier candidate correspondence for these indices, so this is not claimed as blinded'
 rows.append(row)
(OUT/'request-review-supplement.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False,sort_keys=True)+'\n' for r in rows))
print('7 reviewed request-first explicit-unit records; no native execution/final certification.')
