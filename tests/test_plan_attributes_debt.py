"""Hand-derived catalogue and dated debt cases, independent of business IDs."""
import datetime as dt

import pandas as pd
import pytest

from src.plan.compiler import ExecError, Query, compile_value, run
from src.plan.engine import evaluate
from src.plan.names import NameIndex
from src.plan.schema import PlanError, validate
from src.plan.semantic import Semantic, _build, make_profile, write_tables


class Source:
    def __init__(self, tables):
        self.tables = {k: pd.DataFrame(v) for k, v in tables.items()}
        self.rows = {k: len(v) for k, v in tables.items()}
        self.raw = {k: list(v) for k, v in self.tables.items()}

    def data(self, t):
        return self.tables[t]

    def calendar(self):
        return dt.date(2026, 1, 1), dt.date(2026, 12, 31)


def build(tmp_path, tables, complete=False):
    src = Source(tables)
    roles = {t: {c: c for c in f} for t, f in src.tables.items()}
    res = _build(src, {"unit_conversions": [], "conventions": [], "files": ["catalogue.csv"] if complete else []}, roles)
    path = tmp_path / "attributes.sem.duckdb"
    label = lambda d, k: pd.DataFrame(d.items(), columns=[k, "label"])
    kw = {k: res[k] for k in ("payments", "item_attributes", "order_terms") if k in res}
    write_tables(path, res["orders"], res["lines"], label(res["item_labels"], "ik"),
                 label(res["cust_labels"], "ckey"), **kw)
    import duckdb
    con = duckdb.connect(str(path), read_only=True)
    profile = make_profile(con, False, False, False, dt.date(2026, 1, 1), dt.date(2026, 6, 30))
    con.close()
    profile.update({k: res[k] for k in ("source_errors", "size_basis", "rx_complement") if k in res})
    return Semantic("fixture", path, "ok", roles, res["checks"], dt.date(2026, 1, 1), dt.date(2026, 6, 30),
                    True, False, False, False, profile)


def sale(order, item, amount=100, day="2026-06-01", **extra):
    return dict(order_id=order, item_id=item, item_name=item, ordered_at=day, qty=1, amount=amount,
                order_total=amount, **extra)


def ev(sem, measure="revenue", where=None, **extra):
    plan = dict(type="number", measure=measure, period={"kind": "until", "date": "2026-06-30"})
    plan.update(extra)
    if where is not None:
        plan["where"] = where
    return evaluate(plan, sem, NameIndex.from_semantic(sem), "2026-06-15", None)


@pytest.fixture
def catalogue(tmp_path):
    return build(tmp_path, {
        "sales": [sale("O1", "A", 100), sale("O1", "B", 200), sale("O2", "C", 300)],
        "catalogue": [dict(item_id="A", item_name="Drug 1", rx=True, ingredient="A", brand="North", size="S", model_line="One"),
                      dict(item_id="B", item_name="Drug 2", rx=False, ingredient="A + B", brand="North", size=None, model_line="One"),
                      dict(item_id="C", item_name="Drug 3", rx=None, ingredient=None, brand="South", size="M", model_line="Two"),
                      dict(item_id="D", item_name="Unsold (L)", rx=False, ingredient="A", brand="South", size=None, model_line="Two")],
    })


def test_recorded_nullable_rx_and_exact_combination(catalogue):
    assert ev(catalogue, where=[dict(field="rx", value=False)])["answer"] == 200
    assert ev(catalogue, where=[dict(field="rx", value=True)])["answer"] == 100
    assert ev(catalogue, where=[dict(field="ingredient", value="a")])["answer"] == 100
    assert ev(catalogue, where=[dict(field="ingredient", value=" A + B ")])["answer"] == 200
    assert ev(catalogue, "order_count", [dict(field="brand", value="North")])["answer"] == 1


def test_attribute_grouping_does_not_split_money(catalogue):
    assert ev(catalogue, type="table", by="brand")["answer"]["rows"] == [["North", 300], ["South", 300]]
    assert ev(catalogue, type="table", by="model_line")["answer"]["rows"] == [["One", 300], ["Two", 300]]
    assert "size" in catalogue.profile["fields"]
    assert NameIndex.from_semantic(catalogue).resolve("item", "Unsold (L)") == ["D"]


def test_blank_recorded_size_never_infers_suffix(catalogue):
    assert ev(catalogue, where=[dict(field="size", value="S")])["answer"] == 100
    rows = run(catalogue, Query("SELECT size FROM item_attributes WHERE ik = 'D'", []))
    assert rows == [(None,)]
    assert catalogue.profile["size_basis"] == "catalogue"


def test_missing_attribute_is_typed_absence(tmp_path):
    sem = build(tmp_path, {"sales": [sale("O1", "A")]})
    assert ev(sem, where=[dict(field="rx", value=False)])["type"] == "unanswerable"


def test_conflicting_attribute_is_dependency_error(tmp_path):
    sem = build(tmp_path, {"sales": [sale("O1", "A")], "catalogue": [dict(item_id="A", brand="North"), dict(item_id="A", brand="South")]})
    assert ev(sem)["answer"] == 100
    with pytest.raises(ExecError, match="unreadable|conflict"):
        ev(sem, where=[dict(field="brand", value="North")])


@pytest.fixture
def debt_case(tmp_path):
    return build(tmp_path, {
        "sales": [sale("O1", "A", 100, day="2026-05-01", payment_method="debt"),
                  sale("O2", "B", 200, day="2026-06-01", payment_method="debt"),
                  sale("O3", "C", 500, day="2026-05-01", payment_method="cod"),
                  sale("O4", "D", 900, day="2026-05-01", payment_method="debt", status_raw="cancelled")],
        "terms": [dict(order_id="O1", due_date="2026-06-10", debt_days=40), dict(order_id="O2", due_date="2026-06-15", debt_days=14)],
        "receipts": [dict(payment_id="R1", order_id="O1", paid_at="2026-06-10", pay_amount=20),
                     dict(payment_id="R1", order_id="O1", paid_at="2026-06-10", pay_amount=20),
                     dict(payment_id="R2", order_id="O1", paid_at="2026-06-20", pay_amount=30)],
        "more_receipts": [dict(payment_id="R3", order_id="O2", paid_at="2026-06-10", pay_amount=20)],
    })


def test_debt_replays_all_receipts_once_and_caps_age_at_as_of(debt_case):
    assert ev(debt_case, "debt_left")["answer"] == 260
    assert ev(debt_case, "debt_age")["answer"] == 45
    assert ev(debt_case, "debt_left", [dict(field="debt_age", op="gte", value=30)])["answer"] == 80
    assert ev(debt_case, "debt_left", [dict(field="due_date", op="lt", value="2026-06-15")])["answer"] == 80
    assert ev(debt_case, "debt_left", [dict(field="days_overdue", op="gt", value=0)])["answer"] == 80


def test_age_bucket_boundaries_are_half_open(debt_case):
    plan = dict(type="table", by="debt_age_bucket", args={"age_buckets": [0, 14, 30, 45]})
    assert ev(debt_case, "debt_left", **plan)["answer"]["rows"] == [["[14,30)", 180], ["[45,inf)", 80]]


def test_same_date_amount_distinct_receipts_remain_distinct(tmp_path):
    sem = build(tmp_path, {"sales": [sale("O1", "A", payment_method="debt")],
                           "p": [dict(payment_id=p, order_id="O1", paid_at="2026-06-10", pay_amount=20) for p in ("R1", "R2")]})
    assert ev(sem, "debt_left")["answer"] == 60


def test_conflicting_receipt_error_does_not_block_revenue(tmp_path):
    sem = build(tmp_path, {"sales": [sale("O1", "A", payment_method="debt")],
                           "p": [dict(payment_id="R1", order_id="O1", paid_at="2026-06-10", pay_amount=n) for n in (20, 30)]})
    assert ev(sem)["answer"] == 100
    with pytest.raises(ExecError, match="unreadable|conflict"):
        ev(sem, "debt_left")


def test_shared_argument_catalogue_and_validation():
    from src.plan import schema
    assert schema.CORE_ARG_KEYS == frozenset({"status", "base_unit", "unit", "sold_before", "per_day", "min_orders", "agg"})
    assert "age_buckets" in schema.MEASURE_ARGS["debt_left"]
    assert schema.ARG_PROPERTIES["age_buckets"]["type"] == "array"
    for edges in ([1, 30], [0, 30, 30], [0, -1], [0, True], [0, 2.5]):
        with pytest.raises(PlanError):
            validate(dict(type="table", measure="debt_left", by="debt_age_bucket", args={"age_buckets": edges}))
    with pytest.raises(PlanError):
        validate(dict(type="number", measure="revenue", args={"mystery": 1}))
    with pytest.raises(PlanError):
        validate(dict(type="number", measure="revenue", where=[dict(field="debt_age", op="gte", value=30)]))


def test_null_where_remains_valid():
    assert validate(dict(type="number", measure="revenue", where=None))["where"] is None


def test_recorded_attributes_zero_fill_unsold_items(catalogue):
    plan = dict(type="list", by="item", having={"op": "eq", "value": 0}, pick={"output": "key"})
    assert ev(catalogue, where=[dict(field="brand", value="South")], **plan)["answer"] == ["Unsold (L)"]


def test_debt_terms_malformed_date_is_dependency_error(tmp_path):
    sem = build(tmp_path, {"sales": [sale("O1", "A", payment_method="debt")],
                           "terms": [dict(order_id="O1", due_date="bad-date")],
                           "p": [dict(payment_id="R1", order_id="O1", paid_at="2026-06-10", pay_amount=20)]})
    assert ev(sem, "debt_left")["answer"] == 80
    with pytest.raises(ExecError, match="unreadable|invalid"):
        ev(sem, "debt_left", [dict(field="due_date", op="lt", value="2026-06-15")])


def test_no_receipt_key_does_not_collapse_equal_money(tmp_path):
    sem = build(tmp_path, {"sales": [sale("O1", "A", payment_method="debt")],
                           "p": [dict(order_id="O1", paid_at="2026-06-10", pay_amount=20)] * 2})
    assert ev(sem, "debt_left")["answer"] == 60


def test_device_derived_model_preserves_4g_and_removes_capacity(tmp_path):
    sem = build(tmp_path, {"sales": [dict(sale("O1", "A"), item_name="Nokia 105 4G", imei="111"),
                                    dict(sale("O2", "B"), item_name="iPhone 14 128GB Blue", imei="222"),
                                    dict(sale("O3", "C"), item_name="Case iPhone 14")]})
    assert ev(sem, where=[dict(field="brand", value="Apple")])["answer"] == 100
    assert ev(sem, where=[dict(field="model_line", value="Nokia 105 4G")])["answer"] == 100
    assert NameIndex.from_semantic(sem).resolve("model_line", "iPhone 14") == ["iPhone 14"]
    assert run(sem, Query("SELECT brand FROM item_attributes WHERE ik = 'C'", [])) == [(None,)]


def test_field_rules_reject_edited_rx_and_debt_age():
    from pathlib import Path
    from src.plan.rules import enabled_fields
    train = Path("data/train/rulebook.md").read_text()
    assert {"rx", "ingredient", "debt_age"} <= enabled_fields(train)
    assert "rx" not in enabled_fields(train.replace("mọi sản phẩm còn lại", "chỉ sản phẩm ghi FALSE"))
    assert "debt_age" not in enabled_fields(train.replace("không từ hạn thanh toán", "hoặc từ hạn thanh toán"))
    with pytest.raises(PlanError, match="available"):
        validate(dict(type="number", measure="revenue", where=[dict(field="rx", value=False)]), fields={"item"})
    with pytest.raises(PlanError, match="available"):
        validate(dict(type="percent", measure="revenue", compare={"kind": "share", "denom_where": [dict(field="rx", value=False)]}), fields={"item"})


def test_complete_declared_rx_catalogue_has_rule_complement(tmp_path):
    sem = build(tmp_path, {"sales": [sale("O1", "A", 100), sale("O2", "B", 200), sale("O3", "C", 300)],
                           "catalogue": [dict(item_id="A", rx=True), dict(item_id="B", rx=None)]}, complete=True)
    assert sem.profile["rx_complement"] is True
    assert run(sem, Query("SELECT rx FROM item_attributes WHERE ik = 'B'", [])) == [(None,)]
    assert ev(sem, where=[dict(field="rx", value=False)])["answer"] == 500


@pytest.mark.parametrize("value", [1, 1.0, "1", "TRUE", True])
def test_nullable_numeric_rx_accepts_documented_one(tmp_path, value):
    sem = build(tmp_path, {"sales": [sale("O1", "A")],
                           "cat": [dict(item_id="A", rx=value), dict(item_id="B", rx=None)]})
    assert ev(sem, where=[dict(field="rx", value=True)])["answer"] == 100


def test_one_edge_age_bucket_is_open_from_zero(debt_case):
    assert ev(debt_case, "debt_left", type="table", by="debt_age_bucket", args={"age_buckets": [0]})["answer"]["rows"] == [["[0,inf)", 260]]


def test_new_role_names_distinguish_contract_and_repayment():
    from src.plan.readme import parse_readme
    from src.plan.roles import column_roles
    text = """## Cột trong `Contract.csv`
- **Upfront**: tiền trả trước
- **Original**: nợ ban đầu
- **Months**: số kỳ góp
- **Monthly**: tiền góp mỗi kỳ
- **DueDay**: ngày đến hạn mỗi tháng
- **RepaidAt**: ngày trả góp
- **RepaidMoney**: số tiền góp lần đó
- **ModelLine**: dòng máy
"""
    columns = ["Upfront", "Original", "Months", "Monthly", "DueDay", "RepaidAt", "RepaidMoney", "ModelLine"]
    roles = column_roles(parse_readme(text), {"t": columns}, {"t": "Contract.csv"})["t"]
    assert set(roles.values()) == {"upfront", "initial_debt", "term_count", "monthly_amount", "due_day", "instalment_paid_at", "instalment_pay_amount", "model_line"}


def test_missing_declared_terms_only_blocks_due_predicates():
    from src.plan.readme import parse_readme
    from src.plan.semantic import _missing_source_errors
    readme = parse_readme("""## Cột trong `Terms.csv`
- **Order**: mã đơn
- **Due**: hạn thanh toán
""")
    errors = _missing_source_errors(readme, ["Terms.csv"])
    assert errors[0]["critical"] is False
    assert errors[0]["family"] == "terms"
    assert "due_date" in errors[0]["fields"]


def test_age_bucket_obeys_field_guard():
    with pytest.raises(PlanError, match="available"):
        validate(dict(type="table", measure="debt_left", by="debt_age_bucket", args={"age_buckets": [0, 30]}), fields={"item"})


@pytest.mark.parametrize("having", [[], {}, {"op": "wat", "value": 3}, {"op": "gt", "value": float("nan")}, {"op": "gt", "value": True}])
def test_invalid_having_is_rejected_before_query(having):
    with pytest.raises(PlanError):
        validate(dict(type="table", measure="revenue", by="item", having=having))


def test_attribute_normalization_preserves_combination_separator(tmp_path):
    sem = build(tmp_path, {"sales": [sale("O1", "A", 100), sale("O2", "B", 200)],
                           "cat": [dict(item_id="A", ingredient="A + B", brand="North"),
                                   dict(item_id="B", ingredient="A B", brand=" north ")]})
    assert ev(sem, where=[dict(field="ingredient", value="a + b")])["answer"] == 100
    assert ev(sem, type="table", by="brand")["answer"]["rows"] == [["North", 300]]


def test_invalid_rx_on_sale_lines_is_scoped_error(tmp_path):
    sem = build(tmp_path, {"sales": [sale("O1", "A", rx="maybe")]})
    assert ev(sem)["answer"] == 100
    with pytest.raises(ExecError, match="unreadable|rx"):
        ev(sem, where=[dict(field="rx", value=False)])


def test_due_dates_use_own_values_before_prepared_order_copy():
    from src.plan.semantic import _resolve
    frame = pd.DataFrame({"Due": ["2026-06-10", "2026-06-15"], "Due__date__order": ["2026-06-10", "2026-06-10"]})
    assert list(_resolve(frame, {"Due": "due_date"})["due_date"].dt.day) == [10, 15]
