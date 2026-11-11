"""Request-first semantic review authoring; proposed plans/references are never read."""
import copy, hashlib, json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
OUT=Path(__file__).resolve().parent
inputs={r['example_index']:r for r in map(json.loads,(OUT/'request-review-input.jsonl').read_text().splitlines()) if 60<=r['example_index']<=119}
def period(kind,**kwargs):return {'kind':kind,**kwargs}
def month(m):return period('month',month=m)
def leaf(measure,p,type='number',**kwargs):return {'type':type,'measure':measure,'args':{},'period':p,**kwargs}
def cond(field,value,op='eq'):return {'field':field,'op':op,'value':value}
def rev(p,where=None):return leaf('revenue',p,**({'where':where} if where else {}))
def growth(p,vs='previous'):return leaf('revenue',p,'percent',compare={'kind':'pct_change','vs':vs})
def share(p,field,value):return leaf('revenue',p,'percent',where=[cond(field,value)],compare={'kind':'share'})
def best(measure,p,by,type='string',k=1):return leaf(measure,p,type,by=by,pick={'k':k,'output':'key'})
def sizeqty(p,s):return leaf('qty',p,where=[cond('size',s)])
def pair(a,b):return {'type':'list','items':[a,b]}
# Each entry was authored against the request-only file, TRAIN policy, and source documentation.
S={
60:(rev(month('2025-11'),[cond('item','Sữa tắm Lifebuoy 850g')]),['thang 11/2025','sua tam lifebuoy 850g','bnhiu tien'],'One named item; monetary sales means goods revenue, not quantity or collected cash.'),
61:(share(month('2025-01'),'item_group','mì gói'),['nhóm hàng mì gói','phần trăm tổng doanh thu','tháng 1 năm 2025'],'Numerator exact recorded item group; denominator whole-shop revenue including walk-ins and service-fee revenue.'),
62:(growth(month('2026-03'),period('month',month='2025-03')),['tháng 3 năm 2026','so với tháng 3 năm 2025'],'Signed percent change; explicit baseline March 2025. same_period_last_year is equivalent for these full months.'),
63:(growth(month('2025-05')),['tháng 5/2025','bao nhiêu phần trăm','so với tháng trước'],'May 2025 versus full April 2025; percent change has signed result.'),
64:(leaf('avg_order_value',month('2025-02')),['Doanh thu trung bình trên một đơn','tháng 2/2025'],'Counted-order goods revenue divided by counted orders; rounded to đồng half up.'),
65:(best('revenue',month('2025-12'),'staff'),['Nhân viên bán giỏi nhất','tháng 12/2025','là ai'],'Policy defines best-selling staff by revenue. One staff label, maximum descending; deterministic policy ties.'),
66:(rev(month('2025-09'),[cond('staff','NV002')]),['mã NV002','tháng 9/2025','bao nhiêu tiền'],'Exact staff code; no name or other staff pooling.'),
67:(best('revenue',month('2025-12'),'day','date'),['Tháng 12/2025','ngày nào','nhiều tiền nhất'],'Group sales revenue by day, return maximum day key as ISO date.'),
68:(share(month('2025-03'),'customer_group','thân thiết'),['tháng 3/2025','khách nhóm thân thiết','mấy phần trăm'],'Loyal-customer-group revenue divided by whole shop including anonymous purchases.'),
69:(rev(period('last_week'),[cond('shift','morning')]),['ca sáng','tuần trước','Tổng tiền bán hàng'],'Previous full Monday–Sunday week relative to as-of; morning uses creation time 06:00–13:59.'),
70:(rev(period('today')),['dthu hôm nay'],'Today is as_of_date 2025-06-23; shop-wide monetary sales.'),
71:(share(month('2026-04'),'customer_group','thân thiết'),['tháng 4/2026','khachs nhoms thân thiết','mấy %'],'Typographic variants preserve loyal customer group and percentage share of whole-shop revenue.'),
72:(leaf('order_count',period('yesterday')),['hom qua','bao nhieu don hang'],'Yesterday is 2025-10-20; distinct counted orders, cancelled/returned excluded.'),
73:(leaf('order_count',month('2025-09'),where=[cond('order_revenue',180000,'gte')]),['số đơn hàng tháng 9/2025','tiền hàng từ 180.000 đồng trở lên'],'Inclusive threshold on per-order goods revenue, not payable/paid cash; count each qualifying order once.'),
74:(leaf('order_count',period('yesterday')),['Hôm qua','mấy đơn'],'Yesterday is 2026-03-02; cancelled and returned orders excluded.'),
75:(growth(period('this_month')),['cùng kỳ tháng trước','từ đầu tháng này đến hết hôm nay','bao nhiêu %'],'August 1–17 2025 versus July 1–17 2025; same day count, signed percent.'),
76:(rev(month('2026-01'),[cond('staff','NV003')]),['Tháng 1/2026','mã NV003','bao nhiêu tiền'],'One staff code, goods revenue of counted orders, scalar đồng.'),
77:(leaf('order_count',month('2026-04'),by='customer',having={'op':'gte','value':3},pick={'output':'count'}),['Tháng 4/2026','bao nhiêu khách','từ 3 đơn trở lên'],'Count customer identities with at least 3 counted orders; anonymous walk-ins excluded; inclusive >=3.'),
78:(rev(month('2025-05'),[cond('staff','NV002')]),['Tháng 5/2025','mã NV002','bao nhiêu tiền'],'One staff code, goods revenue, no quantity or order-count substitution.'),
79:(pair(rev(month('2026-07'),[cond('payment_method','cash')]),rev(month('2026-07'),[cond('payment_method','cod')])),['Tháng 7/2026','tiền mặt','COD'],'Two independent revenue amounts in request order cash then COD. COD is a separate order payment class, not cash.'),
80:(growth(period('tet',year=2026),period('tet',year=2025)),['dthu tết năm nay','tết năm trc','mấy phần trăm'],'Current year is 2026; each Tết is lunar-defined 23 Chạp through 10 Giêng. Explicit prior Tết, not shifted solar days or immediately pre-Tết period.'),
81:(rev(month('2026-07'),[cond('customer_group','sỉ')]),['khach nhom si','thang 7/2026'],'Wholesale customer group by recorded customer catalogue. Walk-ins do not belong to any group.'),
82:(rev(month('2025-11')),['dthu tháng 11/2025'],'Whole-shop full November 2025 revenue.'),
83:(leaf('order_count',period('ytd')),['tu dau nam den het hom nay','bao nhieu order'],'January 1 through as-of June 21 2025 inclusive; distinct counted orders.'),
84:(rev(month('2026-06')),['Doanh thu tháng 6/2026'],'Invoice-only business: revenue uses source Tien hang goods total, not TongTien payable.'),
85:(rev(period('yesterday')),['Hôm qua','bao nhiêu tiền'],'Invoice-only goods revenue for January 22 2026.'),
86:(best('revenue',month('2025-12'),'day','date'),['Ngày nào','tháng 12/2025','doanh thu cao nhất'],'One maximum-revenue day key. Invoice-only business supplies goods revenue per invoice.'),
87:(rev(month('2025-09')),['Tháng 9/2025','bao nhiêu tiền'],'Full-month goods revenue, not customer payable total.'),
88:(rev(period('quarter',q=1,year=2026)),['quý 1 năm 2026','doanh thu'],'Calendar quarter January 1–March 31 2026; scalar goods revenue.'),
89:(rev(period('yesterday')),['Tổng doanh thu hôm qua'],'Yesterday is 2026-03-02; one scalar goods revenue.'),
90:(rev(period('today')),['Tổng dthu','hôm nay'],'Today is 2025-06-13; no future transactions included.'),
91:(rev(period('yesterday')),['bua qua','dthu'],'Yesterday is 2026-01-09; typo does not alter revenue measure.'),
92:(rev(period('yesterday')),['doanh thu hôm qua'],'Yesterday is 2025-11-19; invoice goods revenue.'),
93:(leaf('order_count',period('yesterday')),['bua qua','may don'],'Yesterday is 2025-10-02; one invoice is one order, counted-status exclusions apply.'),
94:(leaf('order_count',period('today')),['hnay','nhiêu ddown'],'Today is 2026-05-03; colloquial typo means order count, not money.'),
95:(leaf('order_count',period('quarter',q=4,year=2025)),['quý 4/2025','bn order'],'Calendar October–December 2025; count distinct noncancelled nonreturned invoices.'),
96:(pair(rev(month('2026-02'),[cond('channel','Zalo OA')]),rev(month('2026-02'),[cond('channel','Tại quầy')])),['Zalo OA','tại quầy','tháng 2/2026 lần lượt'],'Two channel revenue amounts in the stated order. Kênh Bán qua records source channel, not payment method.'),
97:(share(month('2026-06'),'customer_group','thân thiết'),['Khách nhóm thân thiết','% tổng doanh thu','tháng 6/2026'],'Whole-shop denominator includes anonymous customers; numerator only recorded loyal group.'),
98:(sizeqty(month('2025-06'),'M'),['bao nhiêu ly size M','tháng 6/2025','cộng mọi món'],'All item identities with size M, no one-product filter. Source catalogue has 21 (M) rows, all base unit ly, so size-only quantity scope retains requested unit.'),
99:(leaf('cancel_rate',period('this_month'),'percent'),['tháng này','tỉ lệ đơn huỷ','phần trăm'],'August 1–19 2026; cancelled/all placed orders including returned/shipping in denominator; two decimal percent.'),
100:(rev(period('yesterday')),['tổng dthu hqua'],'Yesterday is 2026-04-07; shop-wide goods revenue.'),
101:(growth(month('2025-02')),['thang 2/2025','hon hay kem th truoc','phan tram'],'Full February 2025 versus full January 2025; signed percent change.'),
102:(rev(month('2025-06')),['dthu thang 6/2025'],'Whole-shop full-month goods revenue.'),
103:(leaf('cancel_rate',month('2025-01'),'percent'),['thang 1/2025','% don bi huy'],'Cancelled / all placed orders in January 2025; not returned-order rate.'),
104:(sizeqty(period('this_month'),'M'),['trong thang nay','so ly size m','moi loai do uong'],'August 1–19 2026, all size M beverage items; catalogue 21 (M) items all use ly base unit.'),
105:(share(month('2025-10'),'customer_group','thân thiết'),['thang 10/2025','khach nhom than thiet','may phan tram'],'Loyal customer group numerator, whole-shop goods-revenue denominator.'),
106:(share(month('2025-09'),'item_group','sinh tố'),['nhoms hàng sinh tố','% tổng doanh thu','thangs 9 năm 2025'],'Exact product group sinh tố only; whole-shop denominator includes service fees and other groups.'),
107:(growth(period('this_month')),['từ đầu tháng này đến hết hôm nay','cùng kỳ tháng trước','bao nhiêu phần trăm'],'June 1–8 2025 versus May 1–8 2025, not full previous month.'),
108:(best('qty',period('last_week'),'item','list',3),['liệt kê 3 mặt hàng','bán chạy nhất','tuần rồi'],'Top 3 distinct item labels by summed base quantity, descending; previous full Mon–Sun May 18–24 2026. Service-fee lines excluded from item ranking.'),
109:(rev(month('2026-01'),[cond('item','Espresso (double)')]),['Tháng 1/2026','Espresso (double)','bao nhiêu tiền'],'Exact double Espresso item only; revenue, not count of drinks or single Espresso.'),
110:(rev(month('2025-06')),['Tổng doanh thu tháng 6 năm 2025'],'Shop-wide full June 2025 goods revenue.'),
111:(rev(period('yesterday')),['doanh thu hqua'],'Yesterday is 2025-07-28, one calendar day.'),
112:(rev(period('last_n_days',n=30)),['dthu 30 ngay gan nhat'],'Thirty consecutive inclusive days ending as-of June 18 2026, i.e. May 20–June 18.'),
113:(leaf('avg_order_value',period('last_week')),['dthu trung binh tren mot don','tuan roi'],'Previous full Monday–Sunday January 12–18 2026; goods revenue divided by counted distinct orders, integer đồng half up.'),
114:(leaf('avg_order_value',month('2026-04')),['giá trị trung bình một đơn','tháng 4/2026'],'Full April 2026; counted revenue / counted orders; rounded half up to đồng.'),
116:(sizeqty(month('2025-04'),'L'),['bn ly size l','thang 4/2025','cong moi mon'],'All size L products. Source catalogue has 21 (L) rows, each base unit ly; no product narrowing or unit conversion invented.'),
117:(rev(month('2026-06')),['thang 6/2026','bao nhieu tien'],'Full June 2026 shop-wide goods revenue.'),
118:(leaf('revenue',month('2026-06'),by='day',having={'op':'gte','value':12000000},pick={'output':'count'}),['tháng 6/2026','nhiêu ngày','từ 12.000.000 đồng trở leen'],'Count day groups with daily goods revenue >=12M, inclusive threshold; output number of days, not sum revenue.'),
119:(rev(period('yesterday')),['Doanh thu hôm qua'],'Yesterday is 2026-08-07; construction-store goods revenue without unit conversion or item scope.'),
}
rows=[]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
for i in range(60,120):
 q=inputs[i]
 row={'example_index':i,'question_id':q['question_ids'][0],'business_id':q['business_id'],'as_of_date':q['as_of_date'],'reviewer':'independent_request_review','review_method':'Codex request-first review blinded to proposed plan and reference answer','original_request_sha256':sha(ROOT/'data/train/questions.jsonl'),'question_text_sha256':hashlib.sha256(q['question'].encode()).hexdigest(),'policy_path':'data/train/rulebook.md','policy_sha256':sha(ROOT/'data/train/rulebook.md'),'business_readme_path':f"data/train/data/{q['business_id']}/README.md",'business_readme_sha256':sha(ROOT/'data/train/data'/q['business_id']/'README.md')}
 if i==115:
  row.update(decision='quarantine',request_evidence=['nhân viên nào','tay nghề cao nhất'],reason='Skill is not an authorized revenue ranking synonym; source README records sales lines/products and no staff skill assessment. Legacy unanswerable object requires independent fact proof before use.',semantic_notes={'measure':'unrecorded staff skill; no licensed sales proxy','period':'unspecified','scope':'staff of this business','unit':'staff identity','order':'highest skill, absent criterion','output_grain':'one staff identity; unsupported by recorded evidence'})
 else:
  plan,evidence,note=S[i]
  row.update(decision='reviewed',request_evidence=evidence,expected_plan=plan,semantic_notes={'measure':plan.get('measure','ordered independent revenue items'),'period':plan.get('period',[p['period'] for p in plan.get('items',[])]),'scope':plan.get('where',[p.get('where',[]) for p in plan.get('items',[])]) or 'whole shop','unit':'percent (2 dp)' if plan['type']=='percent' else 'date key' if plan['type']=='date' else 'identity labels' if plan['type'] in {'string','list'} and not plan.get('items') else 'đồng (integer half up)' if plan.get('measure') in {'revenue','avg_order_value'} and not plan.get('by') else 'count/base quantity or ordered values as requested','order':plan.get('pick','request order for compound output' if plan.get('items') else 'scalar, no ranking'),'output_grain':plan['type'],'review':note},policy_sections=['§1 counted orders/revenue and numerator/denominator semantics','§2 period/threshold semantics','§3 ranking/units/customer identity','§9 formatting/ties'])
  if i in {98,104,116}:
   cat=ROOT/'data/train/data'/q['business_id']/('san_pham.csv' if q['business_id']=='biz_111' else 'Danh sách hàng hóa.xlsx')
   row['source_unit_proof']={'physical_catalogue':str(cat.relative_to(ROOT)),'sha256':sha(cat),'selection':'item name suffix (M)' if i!=116 else 'item name suffix (L)','selected_catalogue_items':21,'base_unit_counts':{'ly':21},'conclusion':'Every item in asked size scope has requested base unit ly; omitting redundant args.base_unit leaves scope intact.'}
 rows.append(row)
(OUT/'authored-review-60-119.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False,sort_keys=True)+'\n' for r in rows))
print(json.dumps({'rows':len(rows),'reviewed':sum(r['decision']=='reviewed' for r in rows),'quarantine':sum(r['decision']=='quarantine' for r in rows),'pending':sum(r['decision']=='pending' for r in rows)}))
