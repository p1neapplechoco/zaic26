"""Request-first review; never reads candidate plans or reference answers."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];OUT=Path(__file__).resolve().parent
inputs={x['example_index']:x for x in map(json.loads,(OUT/'request-review-input.jsonl').read_text().splitlines()) if 120<=x['example_index']<=179}
def p(k,**kw):return {'kind':k,**kw}
def mo(s):return p('month',month=s)
def leaf(m,period,type='number',**kw):return {'type':type,'measure':m,'args':{},'period':period,**kw}
def c(f,v,op='eq'):return {'field':f,'op':op,'value':v}
def rev(period,item=None):return leaf('revenue',period,**({'where':[c('item',item)]} if item else {}))
def qty(period,item):return leaf('qty',period,where=[c('item',item)])
def growth(period):return leaf('revenue',period,'percent',compare={'kind':'pct_change','vs':'previous'})
def best(m,period,by,type='string',k=1):return leaf(m,period,type,by=by,pick={'k':k,'output':'key'})
def customer_count(period,n):return leaf('order_count',period,by='customer',having={'op':'gte','value':n},pick={'output':'count'})
def item_order_count(period,n):return leaf('order_count',period,by='item',having={'op':'gte','value':n},pick={'output':'count'})
def zero(period):return {'type':'number','measure':'qty','args':{'sold_before':True},'period':period,'by':'item','having':{'op':'eq','value':0},'pick':{'output':'count'}}
S={
120:(qty(mo('2026-01'),'Thép cuộn phi 8 Hòa Phát'),['Tháng 1/2026','bao nhiêu kg Thép cuộn phi 8 Hòa Phát'],'One exact item, base kilograms; source sale rows use kg and record proven base quantity. Do not count rolls or monetary sales.'),
121:(rev(p('quarter',q=2,year=2026)),['quý 2 năm 2026','dthu'],'Calendar April 1–June 30 2026 shop-wide goods revenue.'),
122:(best('revenue',mo('2026-01'),'day','date'),['tháng 1/2026','xét theo doanh thu','ngày nào bán đắt nhất'],'Explicit revenue criterion; one maximum daily revenue date key, descending with policy tie order.'),
123:(rev(p('yesterday')),['bữa qua','bao nhiêu tiền'],'October 14 2025 monetary sales; revenue rather than amounts collected.'),
124:(rev(mo('2025-03')),['revenue thang 3/2025'],'Full March 2025 shop-wide goods revenue.'),
125:(rev(p('yesterday')),['doanh thu hom qua'],'March 4 2026 goods revenue.'),
126:(rev(p('yesterday')),['dthu hqua'],'September 23 2025 goods revenue.'),
127:(rev(p('today')),['hnay','bao nhiêu tiền'],'June 2 2026 goods revenue through as-of.'),
128:(rev(mo('2026-02'),'Công tắc 1 chiều Panasonic Wide kèm mặt'),['công tắc 1 chiều panasonic wide kèm mặt','tháng 2/2026'],'Exact complete requested product including faceplate; do not combine bare switch or alternative direction products.'),
129:(rev(p('today')),['bữa nay','bao nhiu tiền'],'September 2 2025 goods revenue.'),
130:(qty(mo('2025-05'),'Thép cuộn phi 8 Hòa Phát'),['số kg Thép cuộn phi 8 Hòa Phát','tháng 5/2025'],'Exact item, summed base kg; no name-to-other-thickness substitution.'),
131:(qty(mo('2025-09'),'Đinh 5 phân'),['số kg Đinh 5 phân','tháng 9/2025'],'One exact nail product, source kg base unit. No all-nails expansion.'),
132:(leaf('order_count',p('today')),['Hôm nay','mấy đơn hàng'],'July 25 2025 distinct counted order IDs despite repeated line rows.'),
133:(leaf('order_count',p('quarter',q=4,year=2025)),['quý 4 năm 2025','bao nhiêu đơn'],'October 1–December 31 2025; distinct noncancelled/nonreturned orders, not line count.'),
134:(rev(mo('2026-04')),['Tổng doanh thu tháng 4 năm 2026'],'Full April 2026 shop-wide revenue.'),
135:(rev(mo('2025-07')),['dthu tháng 7/2025'],'Full July 2025 shop-wide revenue.'),
136:(rev(p('yesterday')),['dthu bua qua'],'April 26 2025 goods revenue.'),
137:(rev(p('quarter',q=1,year=2025)),['dthu quý 1/2025'],'Calendar January 1–March 31 2025 revenue.'),
138:(leaf('order_count',p('yesterday')),['hqua','nhiêu ddown'],'November 24 2025 counted distinct orders.'),
139:(rev(mo('2026-02')),['tong doanh thu thang 2 nam 2026'],'Full February 2026 revenue.'),
140:(best('qty',mo('2025-06'),'item','list',5),['5 mặt hàng bán chạy nhất','tháng 6/2025'],'Five item identities ranked descending by base quantity, even across different base units; no revenue criterion or service-fee items.'),
141:(leaf('order_count',p('quarter',q=4,year=2025)),['Quý 4/2025','bao nhiêu đơn hàng'],'Full calendar Q4 2025 distinct counted orders.'),
142:(growth(mo('2026-08')),['Tháng 8/2026','% so với tháng liền trước'],'Full August 2026 versus full July 2026; signed percent change.'),
143:(rev(mo('2026-06'),'Kẽm buộc 1mm'),['Tiền bán Kẽm buộc 1mm','tháng 6/2026'],'Exact 1mm tying wire product revenue, not quantity or other gauges.'),
144:(growth(mo('2026-02')),['tháng 2/2026','tháng trc','phần trăm'],'Full February 2026 versus full January 2026 signed percent change.'),
145:(leaf('avg_order_value',mo('2025-06')),['dthu trung bình trên một đơn','tháng 6/2025'],'Counted revenue divided by counted orders, rounded half up to đồng.'),
146:(rev(mo('2026-04')),['doanh thu tháng 4/2026'],'Full April 2026 shop revenue.'),
147:(rev(mo('2026-02'),'Thép hộp 40x80 dày 1.4mm cây 6m'),['tháng 2/2026','thép hộp 40x80 dày 1.4mm cây 6m','bao nhiêu tiền'],'All dimensions/thickness/length belong to exact item identity; revenue not quantity.'),
148:(qty(mo('2025-07'),'Keo chà ron Weber 1kg'),['tháng 7/2025','bn gói keo chà ron weber 1kg'],'Count base gói of the 1kg product; do not convert product-name 1kg to total weight. Physical catalogue confirms gói.'),
149:(rev(mo('2026-08')),['tháng 8/2026','tổng cộng bn tiền'],'Full August 2026 revenue.'),
150:(rev(mo('2025-12'),'Thép Pomina D10 cây 11.7m'),['Thep Pomina D10 cay 11.7m','thang 12 nam 2025','doanh thu'],'Exact brand/diameter/length product revenue.'),
151:(dict(leaf('status_count',mo('2026-02')),args={'status':'cancelled'}),['số đơn đã huỷ','tháng 2/2026'],'Count cancelled orders as status_count, not default counted order_count, not cancellation percentage.'),
152:(best('revenue',p('last_week'),'customer','list',3),['3 khách hàng','tổng tiền mua cao nhất','tuần rồi'],'Previous full Mon–Sun July 28–August 3 2025; top three identified customers by counted goods revenue, exclude walk-ins.'),
153:(best('revenue',mo('2025-08'),'customer'),['khách hàng chi tiêu nhiều nhất','tháng 8 năm 2025'],'One identified customer ranked by counted revenue. Name identity follows source without codes, policy spelling rules; exclude walk-ins.'),
154:(zero(p('last_n_days',n=7)),['bao nhiêu mặt hàng','7 ngày gần nhất','không bán ra được cái nào'],'TRAIN §5 defines unsold item cohort as previously sold before the requested period, not catalogue universe. Cái nào is idiomatic zero sales, not a base-unit cái filter. Count item groups with zero base quantity in February 9–15 2026.'),
155:(leaf('cancel_rate',mo('2026-02'),'percent'),['Tháng 2/2026','% đơn bị huỷ'],'Cancelled / all placed orders including returned/shipping, two decimal percent.'),
156:(qty(mo('2025-08'),'Tôn lạnh Hoa Sen 0.4mm'),['Tháng 8/2025','bao nhiêu m Tôn lạnh Hoa Sen 0.4mm'],'Exact product summed base meters, physical stock catalogue records m; do not count sheets or revenue.'),
157:(customer_count(mo('2026-01'),3),['tháng 1 năm 2026','số khách mua ít nhất 3 đơn'],'Count identified customers with >=3 distinct counted orders, exclude walk-ins; no revenue threshold.'),
158:(customer_count(mo('2025-10'),4),['tháng 10 năm 2025','số khách mua ít nhất 4 đơn'],'Count identified customers with >=4 distinct counted orders, inclusive.'),
159:(qty(mo('2026-02'),'Thép Pomina D14 cây 11.7m'),['tháng 2 năm 2026','mấy cây Thép Pomina D14 cây 11.7m'],'Exact product summed base cây, no conversion of embedded length 11.7m to meters; stock catalogue confirms cây.'),
160:(growth(p('this_month')),['Từ đầu tháng này đến hết hnay','cùng kỳ tháng trước','mấy %'],'May 1–7 2026 versus April 1–7 2026, signed percent change.'),
161:(growth(p('this_month')),['Từ đầu tháng này đến hết hôm nay','cùng kỳ tháng trước'],'June 1–3 2025 versus May 1–3 2025; partial-month comparison.'),
162:(rev(p('last_n_days',n=30)),['doanh thu 30 ngày gần nhất'],'Thirty inclusive days ending April 25 2025, March 27–April 25.'),
163:(growth(p('this_month')),['từ đầu tháng này đến hết bữa nay','cùng kỳ tháng rồi','%'],'March 1–20 2026 versus February 1–20 2026; not a full previous month.'),
164:(growth(p('this_month')),['tu dau thang nay den het hom nay','cung ky thang trc'],'July 1–20 2025 versus June 1–20 2025 signed percent change.'),
165:(leaf('avg_order_value',p('last_week')),['trung binh moi don','tuan roi','dthu'],'Previous full Monday–Sunday March 2–8 2026, counted revenue / counted orders, integer đồng.'),
166:(zero(p('last_n_days',n=7)),['7 ngày gần nhất','mặt hàng ế','không được cái nào'],'Previously sold item cohort under TRAIN §5; August 24–30 2026 inclusive, zero sold quantity, count items. Cái nào does not narrow to base-unit cái.'),
167:(rev(p('last_n_days',n=30)),['doanh thu 30 ngày gần nhất'],'Thirty inclusive days December 18 2025–January 16 2026.'),
168:(growth(p('this_month')),['từ đầu tháng này đến hết hôm nay','cùng kỳ tháng trước'],'March 1–13 2026 versus February 1–13 2026; signed percent.'),
169:(item_order_count(mo('2025-02'),35),['Tháng 2/2025','mấy mặt hàng','35 đơn khác nhau trở lên'],'Count item identities appearing in >=35 distinct counted orders. Do not count line multiplicity or sum physical quantities; inclusive >=35.'),
170:(leaf('cancel_rate',mo('2025-03'),'percent'),['Tỉ lệ huỷ đơn tháng 3/2025'],'Cancelled/all placed orders in March 2025; two decimal percent.'),
171:(rev(p('today')),['Tổng doanh thu','hôm nay'],'March 15 2026 goods revenue.'),
172:(best('revenue',mo('2025-08'),'customer','list',5),['liet ke 5 khach chi tieu nhiu nhat','thang 8 nam 2025'],'Top five identified customers by counted revenue descending, exclude walk-ins and obey deterministic ties.'),
173:(rev(p('last_n_days',n=30)),['doanh thu 30 ngày gần nhất'],'Thirty inclusive days March 7–April 5 2025; no calendar-month substitution.'),
174:(growth(p('this_month')),['tu dau thang nay den het hnay','cung ky thang trc','phan tram'],'October 1–8 2025 versus September 1–8 2025 signed percent.'),
175:(leaf('cancel_rate',p('this_month'),'percent'),['tháng này','% đơn bị huỷ'],'September 1–10 2026, cancelled/all placed orders; no future rows.'),
176:(leaf('cancel_rate',mo('2026-04'),'percent'),['tỉ lệ huỷ đơn tháng 4/2026'],'Full April 2026 cancellation percent.'),
177:(item_order_count(mo('2025-07'),42),['số mặt hàng','≥ 42 đơn hàng khác nhau','tháng 7/2025'],'Inclusive >=42 distinct counted orders per item, then count item identities. Not sum quantity, revenue or repeated lines.'),
178:(customer_count(mo('2025-04'),4),['số khách đã mua ≥ 4 đơn','tháng 4/2025'],'Inclusive >=4 distinct counted orders per identified customer then count customer groups; anonymous sales excluded.'),
179:(best('qty',mo('2026-01'),'item'),['mặt hàng bán chạy nhất','tháng 1 năm 2026'],'One maximum item key by summed base quantities under TRAIN policy; service-fee line excluded, mixed base-unit items ranked together by quantities.'),
}
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
proofs={120:('SoBanHang.xlsx','kg',592),130:('SoBanHang.xlsx','kg',592),131:('ban_hang.csv','kg',507),148:('Bao_cao_ban_hang.xlsx','gói',1),156:('TonKho.xlsx','m',1),159:('TonKho.xlsx','cây',1)}
rows=[]
for i in range(120,180):
 q=inputs[i];plan,evidence,note=S[i]
 row={'example_index':i,'question_id':q['question_ids'][0],'business_id':q['business_id'],'as_of_date':q['as_of_date'],'reviewer':'independent_request_review','review_method':'Codex request-first review blinded to proposed plan and reference answer','original_request_sha256':sha(ROOT/'data/train/questions.jsonl'),'question_text_sha256':hashlib.sha256(q['question'].encode()).hexdigest(),'policy_path':'data/train/rulebook.md','policy_sha256':sha(ROOT/'data/train/rulebook.md'),'business_readme_path':f"data/train/data/{q['business_id']}/README.md",'business_readme_sha256':sha(ROOT/'data/train/data'/q['business_id']/'README.md'),'decision':'reviewed','request_evidence':evidence,'expected_plan':plan,'semantic_notes':{'measure':plan['measure'],'period':plan['period'],'scope':plan.get('where') or 'whole shop/eligible groups specified by request and policy','unit':'percent (2 dp)' if plan['type']=='percent' else 'date key' if plan['type']=='date' else 'identity labels' if plan['type'] in {'string','list'} else 'đồng (integer half up)' if plan['measure'] in {'revenue','avg_order_value'} and not plan.get('by') else 'item/customer/order count or requested base quantity','order':plan.get('pick') or 'scalar, no ranking','output_grain':plan['type'],'review':note},'policy_sections':['§1 counted orders/revenue/status counts','§2 inclusive periods and thresholds','§3 ranking, base units and customer identity','§5 previously-sold unsold-item cohort','§9 formatting/ties']}
 if i in proofs:
  fn,unit,n=proofs[i];path=ROOT/'data/train/data'/q['business_id']/fn
  row['source_unit_proof']={'physical_source':str(path.relative_to(ROOT)),'sha256':sha(path),'selection':plan['where'][0]['value'],'selected_source_rows':n,'base_unit_counts':{unit:n},'conclusion':'Exact requested item has requested base unit; args.base_unit is redundant with the item scope. Sale quantities are interpreted through source mappings and documented conversion.'}
 rows.append(row)
(OUT/'authored-review-120-179.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False,sort_keys=True)+'\n' for r in rows))
print('60 reviewed request records authored; execution and final certification not performed.')
