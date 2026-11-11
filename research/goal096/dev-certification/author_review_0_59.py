"""Explicit request-slot review, authored from original requests and TRAIN policy.

The reviewer inspected candidate correspondence before this review. These are
independently authored request bindings, not a claim of blinded review.
"""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
questions = {x['example_index']: x for x in map(json.loads, (HERE / 'request-review-input.jsonl').read_text().splitlines())}


def p(kind, **args): return {'kind': kind, **args}
def m(value): return p('month', month=value)
def w(field, value, op='eq'): return {'field': field, 'op': op, 'value': value}
def leaf(measure, period, type='number', **extra):
    return {'type': type, 'measure': measure, 'args': {}, 'period': period, **extra}
def revenue(period, where=None): return leaf('revenue', period, **({'where': where} if where else {}))
def change(period): return leaf('revenue', period, 'percent', compare={'kind': 'pct_change', 'vs': 'previous'})
def top(measure, period, by, type='string', k=1):
    return leaf(measure, period, type, by=by, pick={'k': k, 'output': 'key'})
def stagnant(period):
    return {**leaf('qty', period), 'args': {'sold_before': True}, 'by': 'item',
            'having': {'op': 'eq', 'value': 0}, 'pick': {'output': 'count'}}


# Literals reflect each original request; no candidate targets are read here.
REVIEW = {
0: (leaf('order_count', p('today')), 'hôm nay', 'Distinct counted orders today; no extra scope.'),
1: (revenue(m('2025-06')), 'Doanh thu tháng 6/2025', 'Full June 2025, shop-wide goods revenue.'),
2: (top('revenue', m('2025-06'), 'customer', 'list', 3), '3 khách chi tiêu nhiều nhất', 'Top three identified customers by goods revenue; descending, source identity tie rule; list of labels.'),
3: (change(m('2025-08')), 'tháng liền trước', 'Full August versus full July 2025, signed percentage change.'),
4: (leaf('cancel_rate', m('2025-10'), 'percent'), 'bao nhiêu % đơn bị huỷ', 'Cancelled orders over every placed order in full October, two decimal percent.'),
5: (leaf('order_count', p('today')), 'ngày hôm nay', 'Today is 2025-10-22, distinct counted orders.'),
6: (leaf('order_count', p('yesterday')), 'bua qua', 'Yesterday relative to 2026-02-14, not a rolling day.'),
7: (leaf('avg_order_value', m('2025-09')), 'dthu trung binh tren mot don', 'Goods revenue / counted distinct orders, full September; whole đồng half up.'),
8: (leaf('avg_order_value', m('2025-08')), 'dthu binh quan moi order', 'Goods revenue / counted distinct orders, full August; whole đồng half up.'),
9: (revenue(p('quarter', q=1, year=2025)), 'quý 1 năm 2025', 'Calendar January through March 2025, scalar goods revenue.'),
10: (revenue(m('2025-09'), [w('item', 'Dầu gội Clear 630g')]), 'dau goi clear 630g', 'One named product identity, no brand-family expansion; full September money.'),
11: (leaf('cancel_rate', m('2026-03'), 'percent'), 'ti le don huy', 'Cancelled/all placed orders in March 2026; returned orders remain in denominator.'),
12: (top('revenue', m('2025-09'), 'day', 'date'), 'ngày nào cao nhất', 'One date key with maximum daily revenue in September; source tie order.'),
13: (top('qty', p('last_week'), 'item'), 'bán chạy nhất tuần rồi', 'Best seller means summed base quantity; previous full Monday–Sunday; one item label.'),
14: (change(p('this_month')), 'cùng kỳ tháng trước', 'June 1–18 2026 versus May 1–18 2026, signed percent.'),
15: (change(p('this_month')), 'cùng kỳ tháng trước', 'September 1–27 2025 versus August 1–27 2025, signed percent.'),
16: (leaf('order_count', p('yesterday')), 'Số đơn hàng hqua', 'December 16 2025 distinct counted orders.'),
17: (leaf('order_count', p('ytd')), 'từ đầu năm tới hết hôm nay', 'January 1 through June 28 2026 inclusive, counted orders.'),
18: (change(p('this_month')), 'cùng kỳ tháng trước', 'April 1–22 2026 versus March 1–22, signed percent.'),
19: (stagnant(p('last_n_days', n=7)), '7 ngay gan nhat', 'Seven inclusive days ending September 11 2025; count item identities sold before the period but zero counted sales within it (§5).'),
20: (change(m('2025-04')), 'thang lien trc', 'Full April 2025 versus full March 2025, signed percentage.'),
21: (leaf('avg_order_value', p('last_week')), 'dthu binh quan moi don hang', 'Previous full Monday–Sunday week; goods revenue / counted orders, whole đồng half up.'),
22: (stagnant(p('range', **{'from': '2025-07-21', 'to': '2025-07-27'})), 'từ 21/07/2025 đến heets 27/07/2025', 'Inclusive explicit range; previously sold products with zero counted sales in period; number of distinct products.'),
23: (top('qty', p('this_week'), 'item', 'list', 3), '3 mặt hàng bán chạy nhất tuần này', 'Monday through February 5 2026 inclusive, base quantity ranking, three item labels.'),
24: (revenue(m('2026-01')), 'doanh thu tháng 1/2026', 'Full January 2026 shop goods revenue.'),
25: ({'type': 'list', 'items': [revenue(m('2025-08')), revenue(m('2025-09')), revenue(m('2025-10'))]}, 'ghi lần lượt theo thứ tự đó', 'Three independent money values in August, September, October order; no sorting.'),
26: (leaf('revenue', m('2025-02'), by='day', having={'op': 'gte', 'value': 10000000}, pick={'output': 'count'}), 'từ 10.000.000 đồng trở lên', 'Count daily revenue groups at inclusive >=10M threshold; full February 2025; output day count.'),
27: (revenue(m('2025-09')), 'Doanh thu tháng 9/2025', 'Full September 2025 shop goods revenue.'),
28: (top('qty', p('this_week'), 'item', 'list', 5), 'Top 5 sp bán nhiều nhất tuần này', 'Monday through March 27 2026 inclusive; top five products by base quantity, source tie order.'),
31: (leaf('order_count', p('quarter', q=1, year=2026)), 'số đơn quý 1/2026', 'Distinct counted orders January through March 2026.'),
32: (revenue(m('2025-11'), [w('item', 'topping trân châu đen')]), 'topping trân châu đen', 'Exact named topping item only, full November 2025 goods revenue.'),
35: (change(p('this_month')), 'cung ky th truoc', 'June 1–10 2026 versus May 1–10 inclusive, signed percent.'),
36: (revenue(p('last_n_days', n=30)), '30 ngày gần nhất', 'Thirty consecutive days ending June 5 2026 inclusive; whole-shop goods revenue.'),
37: (leaf('status_count', m('2025-06'), args={'status': 'cancelled'}), 'so don bi huy', 'Number of cancelled orders in June 2025; scalar count, not cancellation percentage.'),
38: (top('qty', m('2025-01'), 'item', 'list', 3), '3 mặt hangf chạy nhất tháng 1/2025', 'Top three item identities by base quantity, full January, source tie order.'),
40: (revenue(p('this_week')), 'doanh thu tuần này', 'Monday through December 6 2025 inclusive; scalar goods revenue.'),
41: (change(p('tet', year=2026)), '17 ngày trước Tết', 'Tết 2026 lunar span has 17 inclusive days; previous comparison means same-length immediately preceding period, signed percent.'),
42: (leaf('revenue', m('2025-02'), 'percent', where=[w('payment_method', 'ewallet')], compare={'kind': 'share'}), 'ví điện tử', 'Ewallet order-payment revenue / whole-shop revenue in February 2025; no later repayments.'),
44: (leaf('order_count', m('2026-03'), by='item', having={'op': 'gte', 'value': 123}, pick={'output': 'count'}), 'it nhat 123 don', 'Count products appearing in >=123 distinct counted orders, full March; no line-count or quantity proxy.'),
45: (revenue(p('this_month'), [w('payment_method', 'transfer')]), 'chuyen khoan thang nay', 'September 1–14 2026, recorded transfer payment on order, money not collected debt.'),
46: (leaf('avg_order_value', p('last_week')), 'dthu trung binh tren mot don tuan roi', 'Previous full Monday–Sunday; goods revenue divided by counted orders; whole đồng half up.'),
47: (revenue(m('2025-05'), [w('payment_method', 'cod')]), 'cod', 'COD is its own order payment class, not cash; full May money.'),
48: (top('order_count', m('2025-11'), 'customer'), 'tính theo số đơn', 'One identified customer with most distinct counted orders in November, source identity tie rule.'),
49: (leaf('order_count', m('2025-04'), where=[w('order_revenue', 55000, 'gte')]), 'tiền hàng từ 55.000 đồng trở lên', 'Inclusive per-order goods revenue threshold, not total payable; count distinct qualifying orders.'),
50: (revenue(m('2026-01')), 'dthu tháng 1/2026', 'Full January 2026 goods revenue.'),
51: (revenue(m('2025-07'), [w('item', 'Nước rửa chén Sunlight 750g')]), 'Nước rửa chén Sunlight 750g', 'Exact named product, full July goods revenue, no family pooling.'),
53: (revenue(p('quarter', q=3, year=2025)), 'quý 3 năm 2025', 'Calendar July through September, scalar goods revenue.'),
54: (revenue(p('quarter', q=1, year=2026)), 'quý 1/2026', 'Calendar January through March, scalar goods revenue.'),
55: (revenue(m('2026-06')), 'doanh thu tháng 6 năm 2026', 'Full June 2026 goods revenue.'),
56: (revenue(m('2025-10')), 'doanh thu tháng 10/2025', 'Full October 2025 goods revenue.'),
58: (revenue(m('2025-04'), [w('item', 'Nước suối Aquafina 500ml')]), 'Nuoc suoi Aquafina 500ml', 'Exact named product; no brand pooling; full April scalar money.'),
59: (revenue(p('quarter', q=4, year=2025)), 'quy 4/2025', 'Calendar October through December, scalar goods revenue.'),
}

rows = []
for index in range(60):
    q = questions[index]
    row = {'example_index': index, 'question_id': q['question_ids'][0], 'business_id': q['business_id'],
        'as_of_date': q['as_of_date'], 'question_text_sha256': hashlib.sha256(q['question'].encode()).hexdigest(),
        'reviewer': 'request_slot_review', 'review_method': 'Individually authored from original request and TRAIN policy; reviewer previously inspected candidate correspondence',
        'policy_path': 'data/train/rulebook.md', 'policy_sha256': hashlib.sha256((ROOT / 'data/train/rulebook.md').read_bytes()).hexdigest(),
        'business_readme_path': 'data/train/data/' + q['business_id'] + '/README.md',
        'business_readme_sha256': hashlib.sha256((ROOT / 'data/train/data' / q['business_id'] / 'README.md').read_bytes()).hexdigest()}
    if index in REVIEW:
        plan, quote, note = REVIEW[index]
        assert quote in q['question'], (index, quote)
        row.update(decision='reviewed', expected_plan=plan, request_evidence=[quote], semantic_notes={
            'measure': plan.get('measure', 'three independent revenue values'),
            'period': plan.get('period', 'explicit August, September, October 2025 in order'),
            'scope': plan.get('where') or 'whole shop; policy counting/status scope applies',
            'unit': 'identity/date labels when requested; money in đồng; percent in percentage points; counts/base quantity per policy',
            'order': plan.get('pick') or 'scalar or explicit request order', 'output_grain': plan['type'], 'review': note})
    elif index == 39:
        row.update(decision='quarantine', reason='Staff skill is not recorded in supplied sales schema; no authorized revenue proxy. Legacy unanswerable target requires separate fact proof.', request_evidence=['lành nghề nhất'])
    else:
        row.update(decision='pending', reason='Requested quantity unit or size cohort needs separate physical-source proof before certification.', request_evidence=[q['question']])
    rows.append(row)
supplement = HERE / 'request-review-supplement.jsonl'
if supplement.exists():
    supplements = {x['example_index']: x for x in map(json.loads, supplement.read_text().splitlines())}
    assert set(supplements) == {29, 30, 33, 34, 43, 52, 57}
    rows = [supplements.get(x['example_index'], x) for x in rows]
(HERE / 'authored-review-0-59.jsonl').write_text(''.join(json.dumps(x, ensure_ascii=False, sort_keys=True) + '\n' for x in rows))
print('authored', len(rows), 'reviewed', sum(x['decision'] == 'reviewed' for x in rows), 'pending', sum(x['decision'] == 'pending' for x in rows))
