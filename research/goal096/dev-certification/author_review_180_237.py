"""Independent request-first review; candidate plans/references are never read."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];OUT=Path(__file__).resolve().parent
inputs={x['example_index']:x for x in map(json.loads,(OUT/'request-review-input.jsonl').read_text().splitlines()) if 180<=x['example_index']<=237}
def p(k,**kw):return {'kind':k,**kw}
def mo(s):return p('month',month=s)
def leaf(m,period,type='number',**kw):return {'type':type,'measure':m,'args':{},'period':period,**kw}
def c(f,v,op='eq'):return {'field':f,'op':op,'value':v}
def rev(period,field=None,value=None):return leaf('revenue',period,**({'where':[c(field,value)]} if field else {}))
def qty(period,item):return leaf('qty',period,where=[c('item',item)])
def growth(period):return leaf('revenue',period,'percent',compare={'kind':'pct_change','vs':'previous'})
def share(period,field,value):return leaf('revenue',period,'percent',where=[c(field,value)],compare={'kind':'share'})
def best(m,period,by,type='string',k=1):return leaf(m,period,type,by=by,pick={'k':k,'output':'key'})
def pair(a,b):return {'type':'list','items':[a,b]}
S={
180:(rev(p('today')),['Tổng dthu','hôm nay'],'April 15 2026 whole-shop goods revenue; policy includes service-fee line revenue.'),
181:(leaf('order_count',p('yesterday')),['bua qua','bn don'],'May 4 2025 distinct counted order IDs; no sale-line count.'),
182:(rev(mo('2025-10')),['tháng 10/2025','tổng cộng bnhiu tieenf'],'Full October 2025 goods revenue, service-fee lines included.'),
183:(rev(p('yesterday')),['dthu hôm qua'],'June 1 2025 goods revenue.'),
184:(rev(p('yesterday')),['hom qua','bnhiu tien'],'January 17 2026 goods revenue.'),
185:(rev(p('quarter',q=2,year=2025)),['quý 2 năm 2025','bnhiu tiền'],'Calendar April 1–June 30 2025 goods revenue.'),
186:(qty(mo('2025-11'),'Má heo nướng nước mắm'),['so dia ma heo nuong nuoc mam','thang 11/2025'],'Exact dish, base unit đĩa established by 523 source rows; not revenue or all pork dishes.'),
187:(rev(mo('2025-01')),['tháng 1/2025','total bn tieenf'],'Full January 2025 shop revenue.'),
188:(leaf('order_count',p('quarter',q=3,year=2025)),['quy 3 nam 2025','bao nhiu don'],'Full July 1–September 30 2025 distinct noncancelled/nonreturned orders.'),
189:(qty(mo('2025-11'),'Sụn gà rang muối'),['thang 11 nam 2025','may dia Sun ga rang muoi'],'Exact salt-roasted chicken cartilage dish; source establishes đĩa on 1799 rows; unaccented Sun refers to source Sụn.'),
190:(rev(mo('2026-04')),['Doanh thu tháng 4/2026'],'Full April 2026 whole-shop revenue including service fees.'),
191:(rev(mo('2025-11')),['Tháng 11/2025','bao nhiêu tiền'],'Full November 2025 monetary goods sales.'),
192:(best('revenue',mo('2025-03'),'day','date'),['Tháng 3/2025','ngày nào','nhiều tiền nhất'],'One maximum-revenue day key; descending daily revenue, deterministic ties, ISO date.'),
193:(qty(mo('2025-02'),'Bò lá lốt nướng'),['tháng 2 năm 2025','mấy đĩa Bò lá lốt nướng'],'Exact grilled beef in lolot leaves dish, base unit đĩa on 1243 source rows. No other beef items.'),
194:(rev(mo('2025-02')),['Tổng doanh thu tháng 2 năm 2025'],'Full February 2025 whole-shop revenue.'),
195:(rev(mo('2025-03')),['Tổng doanh thu tháng 3 năm 2025'],'Full March 2025 whole-shop revenue.'),
196:(rev(mo('2025-12'),'item','Nghêu hấp sả'),['tiền bán Nghêu hấp sả','tháng 12/2025'],'Exact lemongrass steamed clam dish monetary revenue.'),
197:(rev(p('yesterday')),['dthu bữa qua'],'January 25 2026 goods revenue.'),
198:(rev(p('yesterday')),['dthu hom qua'],'January 11 2026 goods revenue.'),
199:(rev(mo('2026-05')),['doanh thu tháng 5/2026'],'Full May 2026 goods revenue.'),
200:(qty(mo('2025-12'),'Gỏi bò bóp thấu'),['số đĩa gỏi bò bóp thấu','tháng 12/2025'],'Exact beef salad dish base đĩa confirmed on 646 source rows; not other salads.'),
201:(best('qty',mo('2025-04'),'item'),['thang 4/2025','hang nao ban chay nhat'],'One item ranked by summed base quantity, not revenue or line count; exclude Phí phục vụ; different base units rank together under policy.'),
202:(best('revenue',mo('2026-04'),'day','date'),['tháng 4/2026','ngày nào','nhiều tiền nhất'],'Return one day key of maximum shop revenue, not its revenue value.'),
203:(pair(rev(mo('2025-10'),'payment_method','cod'),rev(mo('2025-10'),'payment_method','ewallet')),['COD','ví điện tử','tháng 10/2025 lần lượt'],'Two scalar revenue values in exact request order COD then ewallet; use order payment class, not later receipt methods.'),
204:(share(p('this_month'),'payment_method','cash'),['tiền mặt tháng này','% tổng doanh thu tháng này'],'July 1–28 2026 cash-class goods revenue divided by whole-shop same-period goods revenue. COD remains separate.'),
205:(rev(p('quarter',q=2,year=2025)),['Quý 2 năm 2025','bao nhiêu tiền'],'Calendar April–June 2025 revenue.'),
206:(dict(leaf('status_count',mo('2025-11')),args={'status':'cancelled'}),['Tháng 11/2025','huỷ mấy đơn'],'Count cancelled orders, not percentage and not default order_count.'),
207:(rev(mo('2025-10'),'payment_method','cash'),['tiền mặt tháng 10/2025'],'Goods revenue filtered by order cash payment class; no COD or later debt receipts.'),
208:(share(mo('2026-01'),'item_group','cơm mì cháo'),['nhom hang com mi chao','phan tram tong doanh thu','thang 1 nam 2026'],'Exact recorded product group cơm mì cháo; denominator shop total including service fees and other groups.'),
209:(qty(mo('2025-11'),'Cơm trắng'),['thang 11/2025','mon com trang','bnhiu phan'],'Exact plain rice product; source catalogue proves base unit phần, no all-rice-dish expansion.'),
210:(pair(rev(mo('2025-03'),'payment_method','ewallet'),rev(mo('2025-03'),'payment_method','transfer')),['thang 3/2025','vi dien tu','chuyen khoan'],'Two independent goods-revenue outputs in order ewallet then transfer; not later cash collections.'),
211:(leaf('cancel_rate',mo('2025-08'),'percent'),['thang 8/2025','ti le don bi huy','phan tram'],'Cancelled divided by all placed orders in full August 2025, two decimal percent.'),
212:(pair(rev(p('this_month'),'payment_method','cod'),rev(p('this_month'),'payment_method','cash')),['tháng này','cod','tm mỗi loại'],'July 1–28 2026; two goods-revenue outputs in order COD then cash. tm colloquially means tiền mặt, not all payment.'),
213:(dict(leaf('status_count',mo('2025-08')),args={'status':'cancelled'}),['tháng 8/2025','mấy đơn ở trạng thái huỷ'],'Number of cancelled orders, not percentage or returned orders.'),
214:(rev(p('today')),['tổng dthu','hôm nay'],'July 22 2025 goods revenue through as-of.'),
215:(leaf('avg_order_value',mo('2025-04')),['giá trị trung bình một đơn','tháng 4/2025'],'Counted goods revenue / counted orders, integer đồng half up; not customer payable total.'),
216:(leaf('cancel_rate',mo('2026-02'),'percent'),['Tháng 2/2026','tỉ lệ đơn bị huỷ','phần trăm'],'Cancelled/all placed orders including returned and shipping; two decimals.'),
217:(share(mo('2025-12'),'customer_group','thân thiết'),['khách nhóm thân thiết','tổng doanh thu tháng 12/2025','phần trăm'],'Loyal group goods-revenue numerator; denominator whole shop including walk-ins and service-fee revenue.'),
218:(rev(p('quarter',q=3,year=2025)),['Tổng doanh thu quý 3/2025'],'Calendar July–September 2025 whole-shop revenue.'),
219:(rev(p('today')),['dthu bữa nay'],'June 22 2025 goods revenue.'),
220:(qty(mo('2025-06'),'Lòng mề gà xào sa tế'),['số đĩa Lòng mề gà xào sa tế','tháng 6/2025'],'One exact dish; physical catalogue proves base unit đĩa; no related chicken dishes.'),
221:(qty(mo('2025-11'),'Gỏi khoai môn hải sản'),['thang 11/2025','goi khoai mon hai san','bao nhieu dia'],'One exact salad dish, catalogue base unit đĩa; do not substitute generic seafood group.'),
222:(share(mo('2025-07'),'customer_group','thân thiết'),['thang 7/2025','khach nhom than thiet','phan tram tong doanh thu'],'Loyal-customer revenue divided by full shop revenue including anonymous orders.'),
223:(leaf('cancel_rate',mo('2025-09'),'percent'),['ti le huy don thang 9/2025'],'Full September 2025 cancellation percent, two decimals.'),
224:(rev(p('last_n_days',n=30)),['Doanh thu 30 ngày gần nhất'],'Thirty inclusive days May 10–June 8 2025; not a calendar month.'),
225:(qty(mo('2025-07'),'Gỏi khoai môn hải sản'),['Số đĩa Gỏi khoai môn hải sản','tháng 7/2025'],'Exact dish summed base đĩa, source catalogue confirms unit.'),
226:(leaf('cancel_rate',mo('2025-10'),'percent'),['tháng 10/2025','tỉ lệ đơn huỷ','phần trăm'],'Cancelled/all placed orders for full October 2025.'),
227:(leaf('order_count',mo('2025-08'),by='item',having={'op':'gte','value':187},pick={'output':'count'}),['tháng 8 năm 2025','số sản phẩm','từ 187 đơn khác nhau trở lên'],'Count item identities appearing in >=187 distinct counted orders; no line multiplicity or physical-quantity substitute. Service fee is not a product.'),
228:(leaf('order_count',p('ytd')),['Từ đầu năm đến hết hôm nay','bao nhiêu đơn'],'January 1–July 10 2026 inclusive; count distinct noncancelled/nonreturned orders.'),
229:(leaf('avg_order_value',mo('2026-03')),['trung binh moi don thang 3/2026','bao nhieu dthu'],'Full March 2026 counted revenue / counted orders, integer đồng half up.'),
230:(growth(p('this_month')),['từ đầu tháng này đến hết bữa nay','cùng kỳ tháng rồi','mấy %'],'November 1–26 2025 versus October 1–26 2025, signed percent change.'),
231:(rev(p('last_n_days',n=30)),['doanh thu 30 ngày gần nhất'],'Thirty inclusive days September 30–October 29 2025.'),
232:(leaf('avg_order_value',p('last_week')),['giá trị trung bình một đơn','tuần rồi'],'Previous full Monday–Sunday March 9–15 2026; revenue/order average rounded half up.'),
233:(leaf('avg_order_value',p('last_week')),['giá trị trung bình một đơn','tuần rồi'],'Previous full Monday–Sunday December 15–21 2025; counted revenue/order average.'),
235:(leaf('order_count',mo('2025-09'),where=[c('order_revenue',430000,'gte')]),['tháng 9/2025','mấy đơn','doanh thu từ 430.000 đồng trở lên'],'Count distinct qualifying orders, inclusive per-order goods-revenue >=430000; do not threshold total payable or paid cash.'),
236:(leaf('cancel_rate',mo('2025-08'),'percent'),['tháng 8/2025','tir leej đơn huỷ'],'Typographic variants preserve cancellation percent in August 2025.'),
237:(leaf('avg_order_value',mo('2026-06')),['trung binh moi don thang 6/2026','bao nhieu dthu'],'Full June 2026 counted goods revenue / counted orders, integer đồng half up.'),
}
proofs={186:('ban_hang.csv','đĩa',523),189:('ban_hang.csv','đĩa',1799),193:('SoBanHang.xlsx','đĩa',1243),200:('SoBanHang.xlsx','đĩa',646),209:('san_pham.csv','phần',1),220:('DanhSachSanPham.xlsx','đĩa',1),221:('DanhSachSanPham.xlsx','đĩa',1),225:('Danh sách hàng hóa.xlsx','đĩa',1)}
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
rows=[]
for i in range(180,238):
 q=inputs[i]
 row={'example_index':i,'question_id':q['question_ids'][0],'business_id':q['business_id'],'as_of_date':q['as_of_date'],'reviewer':'independent_request_review','review_method':'Codex request-first review blinded to proposed plan and reference answer','original_request_sha256':sha(ROOT/'data/train/questions.jsonl'),'question_text_sha256':hashlib.sha256(q['question'].encode()).hexdigest(),'policy_path':'data/train/rulebook.md','policy_sha256':sha(ROOT/'data/train/rulebook.md'),'business_readme_path':f"data/train/data/{q['business_id']}/README.md",'business_readme_sha256':sha(ROOT/'data/train/data'/q['business_id']/'README.md')}
 if i==234:
  row.update(decision='quarantine',request_evidence=['sp nao dang con hang','han dung tu 29/08/2026 den het 27/12/2026'],reason='Request needs item-level in-stock lot expiry evidence. Restaurant source inventory lists sale lines and product cost catalogue, with no lot/expiry records. Legacy unanswerable object is not an independently proved current fact target.',semantic_notes={'measure':'identify in-stock items with expiry in inclusive requested interval','period':'snapshot 2026-08-29; expiry interval 2026-08-29 through 2026-12-27 inclusive','scope':'all actual in-stock products; no arbitrary food category narrowing','unit':'item identities','order':'nearest expiry then code under policy if evidence existed','output_grain':'list of item identities; evidence unavailable'})
 else:
  plan,evidence,note=S[i]
  row.update(decision='reviewed',request_evidence=evidence,expected_plan=plan,semantic_notes={'measure':plan.get('measure','ordered independent revenue items'),'period':plan.get('period',[v['period'] for v in plan.get('items',[])]),'scope':plan.get('where',[v.get('where',[]) for v in plan.get('items',[])]) or 'whole shop/eligible groups as requested','unit':'percent (2 dp)' if plan['type']=='percent' else 'date key' if plan['type']=='date' else 'đồng for each ordered independent output' if plan.get('items') else 'identity labels' if plan['type'] in {'string','list'} else 'đồng (integer half up)' if plan.get('measure') in {'revenue','avg_order_value'} and not plan.get('by') else 'order/item count or specified base quantity','order':plan.get('pick') or ('request order' if plan.get('items') else 'scalar, no ranking'),'output_grain':plan['type'],'review':note},policy_sections=['§1 counted orders, revenue, statuses and payment/customer groups','§2 inclusive periods/thresholds','§3 base quantity ranking and customer identity','§9 rounding/output order/ties'])
  if i in proofs:
   fn,unit,n=proofs[i];path=ROOT/'data/train/data'/q['business_id']/fn
   row['source_unit_proof']={'physical_source':str(path.relative_to(ROOT)),'sha256':sha(path),'selection':plan['where'][0]['value'],'selected_source_rows':n,'base_unit_counts':{unit:n},'conclusion':'Requested exact item has requested base unit; args.base_unit is redundant with this item scope.'}
 rows.append(row)
(OUT/'authored-review-180-237.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False,sort_keys=True)+'\n' for r in rows))
print('58 request records: 57 reviewed, 1 quarantined; no native execution or final certification.')
