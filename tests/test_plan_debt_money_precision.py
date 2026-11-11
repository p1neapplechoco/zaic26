"""Whole-VND debt inputs; fictional future-dated source facts only."""
import datetime as dt
import pandas as pd
import pytest
from src.agent.canonical import parse_number
from src.plan.compiler import compile_value, run
from src.plan.engine import evaluate
from src.plan.names import NameIndex
from src.plan import semantic

class Source:
    def __init__(self, tables):
        self.tables = {k: pd.DataFrame(v) for k, v in tables.items()}
        for frame in self.tables.values():
            for column in list(frame):
                if column in semantic.NUM_ROLES and frame[column].dtype.kind not in "iuf":
                    frame[column + "__num"] = frame[column].map(lambda value: parse_number(value)[0] if parse_number(value) else None)
        self.rows = {k: len(v) for k, v in self.tables.items()}
        self.raw = {k: [c for c in f if "__" not in c] for k, f in self.tables.items()}
    def data(self, table):
        return self.tables[table]
    def calendar(self):
        return dt.date(2033, 1, 1), dt.date(2033, 12, 31)

def sale(order="A", customer="C1", total="1.0132tr", **extra):
    return dict(order_id=order, customer_id=customer, customer_name=customer, item_id="I1", item_name="Aster",
                ordered_at="2033-06-01", qty=1, amount=1013200, order_total=total, payment_method="debt") | extra

def build(tmp_path, sales, receipts=(), contracts=()):
    tables = {"sales": sales}
    if receipts: tables["receipts"] = receipts
    if contracts: tables["contracts"] = contracts
    source = Source(tables)
    roles = {t: {c: c for c in source.raw[t]} for t in tables}
    result = semantic._build(source, {"unit_conversions": [], "conventions": [], "files": [], "intro": ""}, roles)
    assert all(c["passed"] for c in result["checks"]), result["checks"]
    assert not result.get("source_errors"), result.get("source_errors")
    path = tmp_path / "debt.sem.duckdb"
    label = lambda values, key: pd.DataFrame(values.items(), columns=[key, "label"])
    semantic.write_tables(path, result["orders"], result["lines"], label(result["item_labels"], "ik"),
                          label(result["cust_labels"], "ckey"), payments=result["payments"],
                          order_terms=result["order_terms"], relations=result["relations"])
    with semantic.connect_ro(path) as con:
        profile = semantic.make_profile(con, False, True, False, dt.date(2033, 1, 1), dt.date(2033, 6, 30),
                                        capabilities=result["capabilities"], payments_recorded=result["payments_recorded"])
    return semantic.Semantic("fictional", path, "ok", roles, result["checks"], dt.date(2033, 1, 1),
                             dt.date(2033, 6, 30), True, True, True, False, profile)

def value(sem, measure="debt_left", **extra):
    plan = dict(type="number", measure=measure, period={"kind": "until", "date": "2033-06-30"}, **extra)
    return evaluate(plan, sem, NameIndex.from_semantic(sem), "2033-06-30", None)["answer"]

@pytest.mark.parametrize("role", ["order_total", "paid", "debt_left", "pay_amount", "upfront", "initial_debt", "monthly_amount", "instalment_pay_amount"])
def test_whole_vnd_reparses_preserved_source_even_when_num_column_exists(role):
    raw = "1.0132tr"
    frame = pd.DataFrame({"money": [raw], "money__num": [parse_number(raw)[0]]})
    assert semantic._series(frame, "money", role).iloc[0] == 1013200

@pytest.mark.parametrize("raw,expected", [
    ("1.0132tr", 1013200), ("1,0132 triệu", 1013200), ("1tr013", 1013000),
    ("1013,2k", 1013200), ("1,013,200đ", 1013200), ("1.013.200 VND", 1013200),
    ("1,013,200.0000", 1013200), ("1", 1), ("0", 0), ("-1k", -1000), ("(1k)", -1000)])
def test_exact_whole_vnd_uses_existing_accepted_grammar(raw, expected):
    from src.agent.canonical import parse_whole_vnd
    assert parse_number(raw) is not None
    assert parse_whole_vnd(raw) == expected

@pytest.mark.parametrize("raw", ["0.1", "0.0000000001", "0.0000000001tr", "10.000000000000001", "1,234,56", "3 widgets", "2 viên", True, "nan", "inf", "9007199254740993"])
def test_fractional_ambiguous_unit_boolean_and_out_of_range_values_are_not_normalized(raw):
    from src.agent.canonical import parse_whole_vnd
    assert parse_whole_vnd(raw) is None

@pytest.mark.parametrize("role", ["qty", "qty_base", "unit_price", "cost", "factor", "amount", "order_gross"])
def test_unrelated_numeric_roles_keep_existing_values(role):
    raw = "1.0132tr"; old = parse_number(raw)[0]
    frame = pd.DataFrame({"value": [raw], "value__num": [old]})
    assert semantic._series(frame, "value", role).iloc[0] == old

def test_differently_formatted_equal_receipt_has_no_customer_group_or_age(tmp_path):
    sem = build(tmp_path, [sale()], [dict(payment_id="R1", order_id="A", paid_at="2033-06-02", pay_amount="1,013,200đ")])
    assert value(sem, by="customer", having={"op": "gt", "value": 0}, pick={"output": "count"}) == 0
    query = compile_value("debt_age", {}, [], (None, dt.date(2033, 6, 30)), None, sem, NameIndex.from_semantic(sem), dt.date(2033, 6, 30))
    assert run(sem, query) == [(None,)]

def test_equal_money_does_not_mask_genuine_one_vnd_debtor_or_age_boundary(tmp_path):
    sales = [sale(), sale("B", "C2", "1.013201tr", ordered_at="2033-06-20")]
    receipts = [dict(payment_id="R1", order_id="A", paid_at="2033-06-02", pay_amount="1,013,200đ"),
                dict(payment_id="R2", order_id="B", paid_at="2033-06-21", pay_amount="1.0132tr")]
    sem = build(tmp_path, sales, receipts)
    assert value(sem) == 1
    assert value(sem, by="customer", having={"op": "gt", "value": 0}, pick={"output": "count"}) == 1
    assert value(sem, by="customer", having={"op": "gte", "value": 1}, pick={"output": "count"}) == 1
    assert value(sem, by="customer", having={"op": "gt", "value": 1}, pick={"output": "count"}) == 0
    assert value(sem, "debt_age") == 10
    assert value(sem, where=[{"field": "debt_age", "op": "gt", "value": 10}]) == 0

def test_distinct_partial_receipts_sum_to_exact_whole_vnd(tmp_path):
    receipts = [dict(payment_id="R1", order_id="A", paid_at="2033-06-02", pay_amount="400k"),
                dict(payment_id="R2", order_id="A", paid_at="2033-06-03", pay_amount="0.6132tr")]
    sem = build(tmp_path, [sale()], receipts)
    assert value(sem, by="customer", having={"op": "gt", "value": 0}, pick={"output": "count"}) == 0
    with sem.connect() as con:
        assert con.execute("SELECT count(*),sum(amount) FROM payments").fetchone() == (2, 1013200)

def test_true_fractional_debt_is_not_erased(tmp_path):
    sem = build(tmp_path, [sale(total="0.1")], [dict(payment_id="R1", order_id="A", paid_at="2033-06-02", pay_amount="0.09")])
    assert value(sem, by="customer", having={"op": "gt", "value": 0}, pick={"output": "count"}) == 1
    with sem.connect() as con:
        assert con.execute("SELECT order_total FROM orders").fetchone()[0] == parse_number("0.1")[0]
        assert con.execute("SELECT amount FROM payments").fetchone()[0] == parse_number("0.09")[0]

def test_paid_snapshot_whole_vnd_difference_keeps_one_vnd(tmp_path):
    sem = build(tmp_path, [sale(total="1.013201tr", paid="1.0132tr")])
    assert value(sem) == 1
    assert value(sem, by="customer", having={"op": "gt", "value": 0}, pick={"output": "count"}) == 1

@pytest.mark.parametrize("total,note,expected", [
    (1013200, "đưa trước 1.0132tr", 0),
    (1013201, "đưa trước 1.0132tr", 1),
    (0.2, "đưa trước 0.1", 0.1),
])
def test_explicit_debt_note_advance_uses_same_monetary_boundary(total, note, expected):
    assert semantic._note_debt(note, total) == expected


def test_obligation_and_instalment_receipt_keep_exact_whole_money(tmp_path):
    sem = build(tmp_path, [sale(total="1,013,201đ")],
                [dict(order_id="A", payment_id="P1", instalment_paid_at="2033-06-02", instalment_pay_amount="1.0132tr")],
                [dict(order_id="A", upfront="0", initial_debt="1.013201tr")])
    assert value(sem) == 1
    assert value(sem, by="customer", having={"op": "gt", "value": 0}, pick={"output": "count"}) == 1
    with sem.connect() as con:
        assert con.execute("SELECT principal FROM obligations").fetchone() == (1013201,)
        assert con.execute("SELECT amount FROM payments").fetchone() == (1013200,)


def test_raw_filled_continuation_money_and_auxiliary_dates_are_preserved():
    # The canonicalizer keeps the same raw source spelling on continuation
    # rows; __num is the older float interpretation that debt resolution fixes.
    from src.agent.canonical import canonicalize
    raw = pd.DataFrame({"Mã đơn": ["HD001", None], "Ngày bán": ["01/06/2033", None],
                        "Tổng tiền": ["1.0132tr", None], "Tên hàng": ["Aster", "Birch"],
                        "Số lượng": [1, 2], "Thành tiền": [600000, 413200]})
    canonical, report = canonicalize(raw)
    assert report["filled_rows"] == 1
    assert canonical["Tổng tiền"].tolist() == ["1.0132tr", "1.0132tr"]
    resolved = semantic._resolve(canonical, {"Mã đơn": "order_id", "Ngày bán": "ordered_at", "Tổng tiền": "order_total"})
    assert resolved["order_total"].tolist() == [1013200, 1013200]
    receipts = pd.DataFrame({"Money": ["0.4tr", "0.6132tr"], "Money__num": [400000.0, 613200.0],
                             "When": pd.to_datetime(["2033-06-02", "2033-06-03"]),
                             "When__order": pd.to_datetime(["2033-06-02", "2033-06-02"])})
    resolved = semantic._resolve(receipts, {"Money": "pay_amount", "When": "paid_at"})
    assert resolved["pay_amount"].tolist() == [400000, 613200]
    assert resolved["paid_at"].dt.date.tolist() == [dt.date(2033, 6, 2), dt.date(2033, 6, 3)]
