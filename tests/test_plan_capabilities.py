"""Regression fixtures that distinguish newly supported plans from plausible wrong measures."""
import dataclasses
import shutil
from pathlib import Path

import duckdb
import pytest

from src.plan.engine import ExecError, evaluate
from src.plan.names import NameIndex
from src.plan.rules import enabled_measures
from src.plan.schema import PlanError, validate


def ev(sem, plan, as_of="2026-06-16"):
    return evaluate(plan, sem, NameIndex.from_semantic(sem), as_of, None)


def changed(sem, tmp_path, sql):
    path = tmp_path / "changed.duckdb"
    shutil.copyfile(sem.path, path)
    con = duckdb.connect(str(path))
    try:
        con.execute(sql)
    finally:
        con.close()
    return dataclasses.replace(sem, path=path)


def test_trend_strict_direction_and_equal_values(tiny_sem):
    p = {"type": "boolean", "measure": "revenue", "compare": {"kind": "trend", "direction": "increasing", "periods": [
        {"kind": "month", "month": "2026-05"}, {"kind": "month", "month": "2026-06"}]}}
    assert ev(tiny_sem, p) == {"type": "boolean", "answer": True}
    p["compare"]["direction"] = "decreasing"
    assert ev(tiny_sem, p)["answer"] is False
    p["compare"]["periods"] = [{"kind": "day", "date": "2026-06-10"}, {"kind": "day", "date": "2026-06-11"}]
    assert ev(tiny_sem, p)["answer"] is False


def test_trend_outside_coverage_and_ordered_periods(tiny_sem):
    p = {"type": "boolean", "measure": "revenue", "compare": {"kind": "trend", "direction": "increasing", "periods": [
        {"kind": "month", "month": "2020-05"}, {"kind": "month", "month": "2026-06"}]}}
    assert ev(tiny_sem, p)["type"] == "unanswerable"
    p["compare"]["periods"] = list(reversed([{ "kind": "month", "month": "2026-05"}, {"kind": "month", "month": "2026-06"}]))
    with pytest.raises(ExecError, match="chronological"):
        ev(tiny_sem, p)


def test_pct_vs_replaces_shift_preserves_item_and_compares_unrounded(tiny_sem, tmp_path):
    sem = changed(tiny_sem, tmp_path, "UPDATE lines SET counted=true, qty=2, qty_base=2, amount=60000 WHERE order_id='B'")
    p = {"type": "percent", "measure": "revenue", "period": {"kind": "this_month"}, "where": [
        {"field": "shift", "value": "afternoon"}, {"field": "item", "value": "Cà phê sữa"}],
         "compare": {"kind": "pct_vs", "where": [{"field": "shift", "value": "morning"}]}}
    assert ev(sem, p) == {"type": "percent", "answer": 100.0}  # 60000 vs 30000, not the shop's 50000
    p["where"][0]["value"] = "morning"
    p["compare"]["where"][0]["value"] = "afternoon"
    p["where"] = p["where"][:1]
    # Real zero denominator on the unmodified fixture must fail.
    with pytest.raises(ExecError, match="division by zero"):
        ev(tiny_sem, p)


def test_gt_uses_unrounded_values_and_nested_availability(tiny_sem, tmp_path):
    sem = changed(tiny_sem, tmp_path, "UPDATE lines SET amount=amount+0.1 WHERE order_id='A'")
    leaf = {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2026-05"}}
    p = {"type": "boolean", "measure": "revenue", "period": {"kind": "this_month"}, "compare": {"kind": "gt", "other": leaf}}
    assert ev(sem, p)["answer"] is True
    p["compare"]["other"] = {"type": "number", "measure": "revenue", "period": {"kind": "this_month"}}
    assert ev(sem, p)["answer"] is False
    p["compare"]["other"]["where"] = [{"field": "channel", "value": "unknown"}]
    with pytest.raises(ExecError, match="record channel"):
        ev(sem, p)


@pytest.mark.parametrize("plan", [
    {"type": "number", "measure": "revenue", "compare": {"kind": "trend", "direction": "increasing", "periods": [{"kind": "today"}]}},
    {"type": "boolean", "measure": "revenue", "period": {"kind": "today"}, "compare": {"kind": "trend", "direction": "increasing", "periods": [{"kind": "today"}, {"kind": "yesterday"}]}},
    {"type": "boolean", "measure": "revenue", "by": "item", "compare": {"kind": "trend", "direction": "increasing", "periods": [{"kind": "today"}, {"kind": "yesterday"}]}},
    {"type": "percent", "measure": "revenue", "period": {"kind": "today"}, "compare": {"kind": "pct_vs", "where": [{"field": "nonexistent", "value": "x"}]}},
    {"type": "boolean", "measure": "revenue", "period": {"kind": "today"}, "compare": {"kind": "gt", "other": {"type": "number", "measure": "qty", "period": {"kind": "today"}}}},
    {"type": "boolean", "measure": "revenue", "period": {"kind": "today"}, "compare": {"kind": "gt", "other": {"type": "number", "measure": "revenue", "by": "item", "period": {"kind": "today"}}}},
])
def test_new_comparison_invalid_shapes_are_plan_errors(plan):
    with pytest.raises(PlanError):
        validate(plan)


def test_recursive_compare_guards_cannot_be_bypassed():
    other = {"type": "number", "measure": "qty", "period": {"kind": "today"}}
    p = {"type": "boolean", "measure": "qty", "period": {"kind": "today"}, "compare": {"kind": "gt", "other": other}}
    with pytest.raises(PlanError, match="not available"):
        validate(p, enabled={"revenue"})
    p["measure"] = other["measure"] = "revenue"
    with pytest.raises(PlanError, match="compare"):
        validate(p, enabled={"revenue"}, comparisons={"diff"})


def test_comparison_rule_guards_read_the_actual_semantic_rows():
    from src.plan.rules import enabled_comparisons
    train = Path("data/train/rulebook.md").read_text()
    assert {"trend", "gt", "pct_vs"} <= enabled_comparisons(train)
    edited = train.replace("mốc là **ca sáng**", "mốc là **ca chiều**")
    assert edited != train
    assert "pct_vs" not in enabled_comparisons(edited)
    assert {"trend", "gt"} <= enabled_comparisons(edited)


def test_unit_price_is_train_only_and_includes_cancelled_and_returned_lines(tiny_sem):
    assert "unit_price" in enabled_measures(Path("data/train/rulebook.md").read_text())
    assert "unit_price" not in enabled_measures(Path("data/public_test/rulebook.md").read_text())
    p = {"type": "number", "measure": "unit_price", "where": [{"field": "item", "value": "Cà phê sữa"}],
         "period": {"kind": "day", "date": "2026-06-03"}}
    assert ev(tiny_sem, p)["answer"] == 40000  # cancelled order, valid recorded unit price
    p.update(where=[{"field": "item", "value": "Bánh mì"}], period={"kind": "day", "date": "2026-05-20"})
    assert ev(tiny_sem, p)["answer"] == 10000  # returned order


def test_unit_price_uses_pre_discount_price_per_base_unit(tiny_sem, tmp_path):
    sem = changed(tiny_sem, tmp_path, "UPDATE lines SET qty=2, qty_base=12, unit='lốc', unit_price=120000, amount=230000 WHERE order_id='A' AND ik='ca phe sua'")
    p = {"type": "number", "measure": "unit_price", "where": [{"field": "item", "value": "Cà phê sữa"}],
         "period": {"kind": "day", "date": "2026-06-02"}}
    assert ev(sem, p)["answer"] == 20000
    p["period"]["date"] = "2026-06-10"
    assert ev(sem, p)["type"] == "unanswerable"


@pytest.mark.parametrize("edit,expected", [
    ("UPDATE lines SET qty_base=NULL WHERE ik='ca phe sua'", "conversion"),
    ("INSERT INTO lines SELECT * REPLACE (17000 AS unit_price) FROM lines WHERE order_id='A' AND ik='ca phe sua'", "conflicting"),
])
def test_unit_price_rejects_missing_conversion_or_conflicting_prices(tiny_sem, tmp_path, edit, expected):
    sem = changed(tiny_sem, tmp_path, edit)
    p = {"type": "number", "measure": "unit_price", "where": [{"field": "item", "value": "Cà phê sữa"}],
         "period": {"kind": "day", "date": "2026-06-02"}}
    with pytest.raises(ExecError, match=expected):
        ev(sem, p)


@pytest.fixture
def delivery_sem(tiny_source, tmp_path):
    def make(conflicting=False):
        from src.plan.semantic import build_semantic
        readme = """
    # Delivery fixture
    ## Cột trong `sales.csv`
    - **Mã đơn**: mã đơn
    - **Ngày bán**: ngày bán
    - **Tên hàng**: tên hàng
    - **Số lượng**: số lượng
    - **Đơn giá**: đơn giá
    - **Thành tiền**: thành tiền sau giảm
    - **Trạng thái**: trạng thái đơn
    ## Cột trong `deliveries.csv`
    - **Mã đơn**: mã đơn
    - **Ngày giao**: ngày giao
    - **Lần giao**: đợt giao (1, 2, 3)
    - **Tên hàng**: tên hàng
    - **SL giao**: số lượng đã đổi ra đơn vị cơ bản
    ## Quy ước
    - Dữ liệu có đến hết 30/06/2026.
    """
        import textwrap
        readme = textwrap.dedent(readme)
        sales = [{"Mã đơn": "A", "Ngày bán": "20/05/2026", "Tên hàng": "Cát", "Số lượng": 2, "Đơn giá": 10000, "Thành tiền": 20000, "Trạng thái": "trả hàng"},
                 {"Mã đơn": "B", "Ngày bán": "02/06/2026", "Tên hàng": "Cát", "Số lượng": 1, "Đơn giá": 10000, "Thành tiền": 10000, "Trạng thái": "hoàn thành"}]
        deliveries = [{"Mã đơn": a, "Ngày giao": d, "Lần giao": batch, "Tên hàng": item, "SL giao": 1} for a,d,batch,item in [
            ("A","02/06/2026",1,"Cát"),("A","02/06/2026",1,"Đá"),("B","03/06/2026",1,"Cát"),
            ("A","20/06/2026",2,"Cát"),("A","21/05/2026",3,"Cát")]]
        if conflicting:
            deliveries.append({**deliveries[0], "Ngày giao": "04/06/2026"})
        db = tiny_source("delivery_fixture", "sales.csv", sales, readme, {"deliveries.csv": deliveries})
        sem = build_semantic("delivery_fixture", db, readme, tmp_path / "sem")
        return sem
    return make


def test_delivery_semantic_counts_batches_by_delivery_date_and_caps_asof(delivery_sem):
    sem = delivery_sem()
    assert sem.status == "ok", sem.checks
    assert "delivery_batches" in sem.profile["measures"]
    assert ev(sem, {"type": "number", "measure": "delivery_batches", "period": {"kind": "this_month"}})["answer"] == 2
    with pytest.raises((PlanError, ExecError), match="delivery_batches"):
        ev(sem, {"type": "number", "measure": "delivery_batches", "where": [{"field": "item", "value": "Cát"}], "period": {"kind": "this_month"}})



def test_conflicting_delivery_dates_are_unreadable_not_missing_or_sales_failure(delivery_sem):
    sem = delivery_sem(conflicting=True)
    assert sem.status == "ok", sem.checks
    assert sem.profile["deliveries_unreadable"] is True
    with pytest.raises(ExecError, match="unreadable"):
        ev(sem, {"type": "number", "measure": "delivery_batches", "period": {"kind": "this_month"}})


def test_delivery_absent_is_source_missing_and_public_rule_is_reviewed(tiny_sem):
    p = {"type": "number", "measure": "delivery_batches", "period": {"kind": "this_month"}}
    assert ev(tiny_sem, p)["type"] == "unanswerable"
    public = Path("data/public_test/rulebook.md").read_text()
    assert "delivery_batches" in enabled_measures(public)
    edited = public.replace("Đợt đã chở vẫn tính dù đơn sau đó trả hàng", "Đợt đã chở không tính nếu đơn trả hàng")
    assert edited != public
    assert "delivery_batches" not in enabled_measures(edited)


@pytest.mark.parametrize("plan", [
    {"type": "list", "measure": "revenue", "by": "customer", "pick": {"output": "table"}},
    {"type": "number", "measure": "revenue", "by": "customer", "pick": {"output": "table"}},
    {"type": "table", "measure": "revenue"},
    {"type": "table", "measure": "revenue", "by": "customer", "pick": {"output": "key"}},
    {"type": "percent", "measure": "revenue", "by": "customer", "pick": {"output": "count"}},
    {"type": "number", "measure": "revenue", "by": "customer", "having": {"op": "gt", "value": 10}, "pick": {"output": "share"}},
    {"type": "string", "measure": "revenue", "by": "customer", "pick": {"k": 3, "output": "key"}},
    {"type": "boolean", "measure": "revenue", "by": "customer"},
])
def test_output_type_pick_shape_must_agree(plan):
    with pytest.raises(PlanError):
        validate(plan)


def test_nested_comparison_respects_disabled_other_measure():
    # Check the nested measure itself, rather than only the top-level measure.
    p = {"type": "boolean", "measure": "revenue", "period": {"kind": "today"}, "compare": {"kind": "gt", "other": {
        "type": "number", "measure": "qty", "period": {"kind": "today"}}}}
    with pytest.raises(PlanError, match="not available"):
        validate(p, enabled={"revenue"})



def test_gt_compares_before_money_rounding(tiny_sem, tmp_path):
    sem = changed(tiny_sem, tmp_path, "UPDATE lines SET amount=CASE WHEN ik='ca phe sua' THEN 10000.1 ELSE 10000.2 END WHERE order_id='A'")
    p = {"type": "boolean", "measure": "revenue", "period": {"kind": "this_month"},
         "where": [{"field": "item", "value": "Bánh mì"}],
         "compare": {"kind": "gt", "other": {"type": "number", "measure": "revenue", "period": {"kind": "this_month"},
                     "where": [{"field": "item", "value": "Cà phê sữa"}]}}}
    assert ev(sem, p)["answer"] is True


def test_repair_ticket_rule_guards_only_ticket_businesses():
    public = Path('data/public_test/rulebook.md').read_text()
    assert {'avg_order_value', 'order_count'} <= enabled_measures(public, {'ticket_ledger': True})
    edited = public.replace('chia cho số phiếu **có thu tiền**', 'chia cho mọi phiếu')
    assert edited != public
    assert {'avg_order_value', 'order_count'}.isdisjoint(enabled_measures(edited, {'ticket_ledger': True}))
    assert {'avg_order_value', 'order_count'} <= enabled_measures(edited, {'ticket_ledger': False})


def test_oracle_capability_filter_includes_new_comparisons_and_nested_measures():
    from scripts.plan_oracle import _is_mvp
    trend = {'type': 'boolean', 'measure': 'revenue', 'compare': {'kind': 'trend', 'direction': 'increasing', 'periods': [
        {'kind': 'month', 'month': '2026-01'}, {'kind': 'month', 'month': '2026-02'}]}}
    assert _is_mvp(trend)
    nested = {'type': 'boolean', 'measure': 'revenue', 'compare': {'kind': 'gt', 'other': {'type': 'number', 'measure': 'price_effect'}}}
    assert not _is_mvp(nested)


def test_sales_table_with_delivery_columns_keeps_sales_grain(tiny_source, tmp_path):
    from src.plan.semantic import build_semantic
    readme = '''# Combined source
## Cột trong `sales.csv`
- **Mã đơn**: mã đơn
- **Ngày bán**: ngày bán
- **Tên hàng**: tên hàng
- **Số lượng**: số lượng
- **Đơn giá**: đơn giá
- **Thành tiền**: thành tiền sau giảm
- **Ngày giao**: ngày giao
- **Lần giao**: đợt giao (1, 2, 3)
## Quy ước
- Dữ liệu có đến hết 30/06/2026.
'''
    db = tiny_source('combined', 'sales.csv', [{'Mã đơn': 'A', 'Ngày bán': '20/05/2026', 'Tên hàng': 'Cát', 'Số lượng': 2,
                     'Đơn giá': 10000, 'Thành tiền': 20000, 'Ngày giao': '02/06/2026', 'Lần giao': 1}], readme)
    sem = build_semantic('combined', db, readme, tmp_path / 'sem')
    assert sem.status == 'ok', sem.checks
    assert ev(sem, {'type':'number', 'measure':'revenue', 'period':{'kind':'month','month':'2026-05'}})['answer'] == 20000



def test_trend_rejects_reversed_range_before_execution(tiny_sem):
    p = {'type':'boolean','measure':'revenue','compare':{'kind':'trend','direction':'increasing','periods':[
        {'kind':'range','from':'2026-06-10','to':'2026-06-01'}, {'kind':'day','date':'2026-06-02'}]}}
    with pytest.raises(PlanError,match='reversed|start'):
        ev(tiny_sem,p)


def test_import_qty_comparisons_require_an_explicit_common_unit(import_sem):
    sem=import_sem('slips')
    where=[{'field':'item','value':'Sữa tươi'}]
    first={'kind':'day','date':'2026-06-02'}
    second={'kind':'day','date':'2026-06-10'}
    trend={'type':'boolean','measure':'import_qty','where':where,'compare':{'kind':'trend','direction':'increasing','periods':[first,second]}}
    gt={'type':'boolean','measure':'import_qty','where':where,'period':second,'compare':{'kind':'gt','other':{
        'type':'number','measure':'import_qty','where':where,'period':first}}}
    for plan in [trend,gt]:
        with pytest.raises((PlanError,ExecError),match='unit'):
            ev(sem,plan)
        plan['args']={'unit':'hộp'}
        if plan['compare']['kind']=='gt':
            plan['compare']['other']['args']={'unit':'hộp'}
        assert ev(sem,plan)['answer'] is False  # 10 thùng=240 hộp, not growth from10to240
    with pytest.raises(PlanError,match='unit'):
        validate({'type':'percent','measure':'import_qty','period':first,'compare':{'kind':'pct_vs','where':[{'field':'supplier','value':'x'}]}})
