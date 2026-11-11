"""Offline capability diagnostics. Never use as inference overrides or teaching data."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / 'research/goal096/frozen-v45'))
from src.plan.semantic import load_semantic
from src.plan.names import NameIndex
from src.plan.engine import evaluate
from src.plan.periods import load_calendar

month = lambda value: {'kind': 'month', 'month': value}
where = lambda field, value: [{'field': field, 'value': value}]
checks = [
    ('count_ytd', 'dev_001', '2025-09-12', dict(type='number', measure='order_count', period={'kind': 'ytd'})),
    ('shift_month', 'dev_007', '2026-08-31', dict(type='number', measure='revenue', where=where('shift', 'afternoon'), period=month('2026-08'))),
    ('debt_added', 'dev_006', '2026-08-08', dict(type='number', measure='debt_added', where=where('customer', 'Lê Sơn Trung'), period=month('2026-07'))),
    ('expiry_capital', 'dev_006', '2026-08-08', dict(type='number', measure='expiring_value', args={'n': 120}, period={'kind': 'until', 'date': '2026-08-08'})),
    ('ordered_age_amounts', 'dev_003', '2025-07-06', {'type': 'list', 'items': [
        dict(type='number', measure='debt_left', where=[{'field': 'debt_age', 'op': op, 'value': value} for op, value in filters],
             period={'kind': 'until', 'date': '2025-07-06'})
        for filters in [[('gte', 0), ('lte', 7)], [('gte', 8), ('lte', 15)], [('gt', 15)]]]}),
    ('tuesday_mean', 'dev_012', '2026-08-31', dict(type='number', measure='order_count', args={'per_day': True}, where=where('weekday', 2), period={'kind': 'this_month'})),
    ('category_size', 'dev_013', '2026-08-31', dict(type='number', measure='qty', where=where('item_group', 'bỉm tã') + where('size', 'Size M'), period=month('2026-05'))),
    ('import_minus_sale', 'dev_003', '2026-08-31', dict(type='number', measure='import_qty', args={'unit': 'cái'}, where=where('item', 'Bánh croissant'), period=month('2026-03'),
        compare={'kind': 'diff', 'other': dict(type='number', measure='qty', args={'unit': 'cái'}, where=where('item', 'Bánh croissant'), period=month('2026-03'))})),
    ('native_unit_cohort', 'dev_003', '2025-12-27', dict(type='number', measure='qty', args={'base_unit': 'ly'}, period={'kind': 'last_n_days', 'n': 30})),
    ('ticket_money', 'dev_012', '2026-08-31', dict(type='number', measure='revenue', where=where('staff', 'Hà Loan Đạt'), period=month('2026-07'))),
]

if __name__ == '__main__':
    calendar = load_calendar(str(ROOT / 'data/public_test/calendar.csv'))
    receipts = []
    for label, business, as_of, plan in checks:
        semantic = load_semantic(HERE / 'sem36', business)
        names = NameIndex.from_semantic(semantic)
        trace = []
        result = evaluate(plan, semantic, names, as_of, calendar, trace)
        receipts.append(dict(operator_check=label, business=business, as_of=as_of,
                             semantic_version=36, diagnostic_plan=plan, result=result, sql=trace))
        print(label, result)
    (HERE / 'operator-capability-sem36.json').write_text(json.dumps({
        'usage': 'Offline operator capability diagnostic only; not inference, examples, overrides, training, or a gain measurement.',
        'checks': receipts,
    }, ensure_ascii=False, indent=2, default=str) + '\n')
