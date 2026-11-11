"""Source policy approval is separate from generic ranking-tool availability."""
from copy import deepcopy
import datetime as dt
import json
from pathlib import Path
from types import SimpleNamespace
import unicodedata

from jsonschema import Draft202012Validator
import pytest

from src.plan import engine, prompt, rules, schema
from src.plan.json_schema import build_decoder_json_schema, build_plan_json_schema, validate_surface
from src.plan.names import NameIndex
from src.plan.tool_contracts import compact_text
from test_plan_attributes_debt import sale
from test_plan_auxiliary import aux

ROOT = Path(__file__).resolve().parents[1]
HEADING = "## Approved rulebook rankings\n"
# Canonical policy rows, with no business/question/answer data.
POLICY = """## 3. Xếp hạng
| Khách sộp nhất | khách có **giá trị trung bình một đơn** cao nhất trong kỳ, chỉ xét khách có **từ 3 đơn trở lên** trong kỳ |
| Mặt hàng được ưa chuộng nhất | mặt hàng có mặt trong **nhiều đơn nhất** trong kỳ |
| Ngày đắt khách nhất | ngày có **nhiều đơn nhất** trong kỳ |
| Xác định khách | Shop có mã khách: mỗi **mã khách** là một khách, hai mã trùng tên là hai khách; đơn không ghi mã (**khách lẻ**) không phải khách, không đếm và không xếp hạng. Shop không có mã khách: xác định khách theo **tên ghi trên đơn**: hai tên **chỉ khác cách viết** là cùng một khách, hai tên **khác chữ hoặc khác số** là hai khách; đơn **khách lẻ** không tính. Khách mua **nhiều tiền** nhất xếp theo doanh thu (§1). |
## 5. Kho, nhập hàng, giá vốn
| Nhà cung cấp chính | nhà cung cấp có **nhiều phiếu nhập nhất** trong kỳ, bỏ phiếu huỷ. Khác nhà cung cấp nhập nhiều tiền nhất |
"""
PICK = {"order": "desc", "k": 1, "output": "key"}
EXPECTED = {
    "Nhà cung cấp chính": {"type": "string", "measure": "import_count", "by": "supplier", "pick": PICK},
    "Mặt hàng được ưa chuộng nhất": {"type": "string", "measure": "order_count", "by": "item", "pick": PICK},
    "Ngày đắt khách nhất": {"type": "date", "measure": "order_count", "by": "day", "pick": PICK},
    "Khách sộp nhất": {"type": "string", "measure": "avg_order_value", "args": {"min_orders": 3}, "by": "customer", "pick": PICK},
}


def approvals(text=POLICY):
    fn = getattr(rules, "approved_ranking_criteria", None)
    assert callable(fn), "ranking definitions need independent complete-source-row approval"
    return fn(text)


def docs(*, criteria=None, enabled=None, fields=None, profile=None, extended=True, structured=True):
    enabled = {"import_count", "order_count", "avg_order_value"} if enabled is None else enabled
    fields = {"supplier", "item", "customer"} if fields is None else fields
    profile = {"fields": sorted(fields), "measures": sorted(enabled)} if profile is None else profile
    return compact_text("Fictional ranking contract", enabled, set(), extended_tools=extended,
        fields=fields, profile=profile, structured_output=structured, ranking_criteria=criteria)


def advertised(text):
    if HEADING not in text:
        return {}
    return json.loads(text.split(HEADING, 1)[1].split("\n\n", 1)[0].rsplit("\n", 1)[1])


def test_exact_row_approval_is_separate_from_available_base_tools():
    assert approvals() == EXPECTED
    train = (ROOT / "data/train/rulebook.md").read_text()
    assert approvals(train) == {}
    assert {"order_count", "avg_order_value"} <= rules.enabled_measures(train)


@pytest.mark.parametrize("label", list(EXPECTED))
@pytest.mark.parametrize("mutation", ["missing", "body", "label", "direction"])
def test_missing_or_changed_policy_withholds_only_affected_definition(label, mutation):
    row = next(line for line in POLICY.splitlines() if line.startswith("| " + label + " |"))
    replacement = {"missing": "", "body": row[:-1] + " altered metric |",
        "label": row.replace(label, "Changed ranking label", 1),
        "direction": row.replace("nhất**", "ít nhất**").replace("cao nhất", "thấp nhất")}[mutation]
    assert replacement != row
    assert approvals(POLICY.replace(row, replacement)) == {k: v for k, v in EXPECTED.items() if k != label}


def test_changed_cutoff_withholds_policy_while_average_operation_stays_enabled():
    source = (ROOT / "data/public_test/rulebook.md").read_text()
    edited = source.replace("**từ 3 đơn trở lên**", "**từ 4 đơn trở lên**")
    assert "avg_order_value" in rules.enabled_measures(edited)
    assert "Khách sộp nhất" not in approvals(edited)
    assert "Khách sộp nhất" not in advertised(docs(criteria=approvals(edited)))


def test_nfc_whitespace_and_returned_template_independence():
    equivalent = unicodedata.normalize("NFD", POLICY.replace(" | ", " |   "))
    assert approvals(equivalent) == EXPECTED
    changed = approvals()
    changed["Khách sộp nhất"]["args"]["min_orders"] = 99
    changed["Nhà cung cấp chính"]["pick"]["order"] = "asc"
    assert approvals() == EXPECTED


@pytest.mark.parametrize("extended", [False, True])
@pytest.mark.parametrize("structured", [False, True])
def test_compact_renders_positive_source_policies_without_disabled_names(extended, structured):
    text = docs(criteria=approvals(), extended=extended, structured=structured)
    assert advertised(text) == EXPECTED
    section = text.split(HEADING)[1]
    assert "requested period" in section and "explicit metric" in section and "source identities" in section
    assert "customer_count" not in section and "qty" not in section and "import_total" not in section


@pytest.mark.parametrize("criteria", [None, {}])
def test_default_missing_approval_changes_no_compact_bytes(criteria):
    enabled = {"order_count"}; fields = {"item"}
    profile = {"fields": ["item"], "measures": ["order_count"]}
    baseline = compact_text("Fictional ranking contract", enabled, set(), extended_tools=True,
        fields=fields, profile=profile, structured_output=True)
    assert docs(criteria=criteria, enabled=enabled, fields=fields, profile=profile) == baseline


CAPABILITY_CASES = [(label, gate) for label in EXPECTED for gate in
    ["disabled_measure", "unrecorded_measure", "disabled_group", "unrecorded_group"]
    if EXPECTED[label]["by"] != "day" or "group" not in gate]


@pytest.mark.parametrize("label,gate", CAPABILITY_CASES)
def test_templates_never_advertise_unavailable_measure_or_group(label, gate):
    enabled = {"import_count", "order_count", "avg_order_value"}
    fields = {"supplier", "item", "customer"}
    profile = {"fields": sorted(fields), "measures": sorted(enabled)}
    plan = EXPECTED[label]
    if gate == "disabled_measure": enabled.remove(plan["measure"])
    if gate == "unrecorded_measure": profile["measures"].remove(plan["measure"])
    if gate == "disabled_group": fields.remove(plan["by"])
    if gate == "unrecorded_group": profile["fields"].remove(plan["by"])
    text = docs(criteria=approvals(), enabled=enabled, fields=fields, profile=profile)
    assert label not in advertised(text)
    if gate == "disabled_measure": assert all(p["measure"] != plan["measure"] for p in advertised(text).values())


@pytest.mark.parametrize("legacy", [False, True])
def test_actual_message_consumer_forwards_only_compact_approval(legacy):
    sem = SimpleNamespace(profile={"fields": ["supplier", "customer", "item"],
        "measures": ["import_count", "order_count", "avg_order_value"]}, no_items=False)
    kwargs = dict(structured_output=True, fields={"supplier", "customer", "item"}, extended_tools=True,
        tool_docs="legacy" if legacy else "compact")
    base = prompt.build_messages("Fictional request", "2034-06-30", sem, set(sem.profile["measures"]), [], [], set(), **kwargs)
    approved = prompt.build_messages("Fictional request", "2034-06-30", sem, set(sem.profile["measures"]), [], [], set(),
        ranking_criteria=approvals(), **kwargs)
    if legacy: assert approved == base
    else: assert advertised(approved[0]["content"]) == EXPECTED


@pytest.mark.parametrize("source", ["recognized", "changed_cutoff", "missing", "train"])
def test_pipeline_binds_criteria_to_its_current_rulebook(tiny_sem, FakeLLM, source):
    from src.plan.pipeline import PlanConfig
    from test_plan_pipeline import Q, _pipe
    from conftest import GOOD_REPLY
    pipe = _pipe(tiny_sem, FakeLLM([GOOD_REPLY]))
    text = (ROOT / "data/public_test/rulebook.md").read_text()
    if source == "changed_cutoff": text = text.replace("**từ 3 đơn trở lên**", "**từ 4 đơn trở lên**")
    if source == "missing":
        text = "\n".join(line for line in text.splitlines() if not line.startswith("| Khách sộp nhất |"))
    if source == "train": text = (ROOT / "data/train/rulebook.md").read_text()
    pipe.rulebook = text
    sample = pipe.run_sample(Q, 0, PlanConfig(n_examples=0, max_repairs=0, extended_tools=True, tool_docs="compact"))
    assert sample["answer"] == {"type": "number", "answer": 50000}
    actual = advertised(sample["messages"][0]["content"])
    expected = (set(EXPECTED) - {"Nhà cung cấp chính"}) | {"Khách trung thành nhất", "Khách hay đổi ý nhất"}
    if source in {"changed_cutoff", "missing"}: expected.remove("Khách sộp nhất")
    if source == "train": expected = set()
    assert set(actual) == expected


@pytest.mark.parametrize("extended", [False, True])
@pytest.mark.parametrize("facts", [False, True])
def test_emitted_templates_are_accepted_by_actual_native_language(extended, facts):
    import xgrammar
    from xgrammar.testing import _is_grammar_accept_string
    enabled = {"import_count", "order_count", "avg_order_value"}; fields = {"supplier", "customer", "item"}
    profile = {"fields": sorted(fields), "measures": sorted(enabled)}
    plans = advertised(docs(criteria=approvals(), extended=extended))
    decoder = build_decoder_json_schema(enabled, set(), fields=fields, profile=profile,
        extended_tools=extended, source_fact_checks=facts)
    grammar = xgrammar.Grammar.from_json_schema(decoder, any_order=False)
    for plan in plans.values():
        schema.validate(plan, enabled, set(), fields)
        validate_surface(plan, extended, profile=profile)
        Draft202012Validator(build_plan_json_schema(enabled, set(), fields=fields,
            profile=profile, extended_tools=extended)).validate(plan)
        assert _is_grammar_accept_string(grammar, json.dumps(plan, ensure_ascii=False))


@pytest.fixture
def ranking_source(tmp_path):
    rows = [sale(f"A{i}", "Maple", 10, day="2034-06-01", customer_name="Fictional Buyer A") for i in range(3)]
    rows += [sale("B1", "Iris", 1000, day="2034-06-02", customer_name="Fictional Buyer B"),
        sale("B2", "Iris", 1000, day="2034-06-03", customer_name="Fictional Buyer B"),
        sale("C1", "Maple", 100, day="2034-06-02", customer_name="Fictional Buyer C"),
        sale("C2", "Cedar", 100, day="2034-06-04", customer_name="Fictional Buyer C"),
        sale("C3", "Cedar", 100, day="2034-06-04", customer_name="Fictional Buyer C"),
        sale("CANCEL", "Iris", 9000, day="2034-06-02", customer_name="Fictional Buyer A", status_raw="cancelled"),
        sale("RETURN", "Iris", 9000, day="2034-06-02", customer_name="Fictional Buyer A", status_raw="returned")]
    for row in rows:
        if row["item_name"] == "Iris": row["qty"] = 100
    imports = [dict(import_id=f"IA{i}", imported_at="2034-06-01", supplier_name="Fictional Supply A", import_total=10) for i in range(3)]
    imports += [dict(import_id=f"IB{i}", imported_at="2034-06-01", supplier_name="Fictional Supply B", import_total=1000) for i in range(2)]
    imports += [dict(import_id="ICANCEL", imported_at="2034-06-01", supplier_name="Fictional Supply B",
        import_total=10000, import_status="cancelled")]
    sem = aux(tmp_path, {"sales": rows, "imports": imports})
    sem.data_min, sem.data_end = dt.date(2034, 6, 1), dt.date(2034, 6, 30)
    return sem, NameIndex.from_semantic(sem)


def run(sem, names, plan):
    return engine.evaluate({**deepcopy(plan), "period": {"kind": "month", "month": "2034-06"}},
        sem, names, "2034-06-30", None)


def test_advertised_templates_execute_distinct_criteria_on_fictional_source(ranking_source):
    sem, names = ranking_source
    plans = advertised(docs(criteria=approvals(), profile=sem.profile))
    assert set(plans) == set(EXPECTED)
    expected = {"Nhà cung cấp chính": "Fictional Supply A", "Mặt hàng được ưa chuộng nhất": "Maple",
        "Ngày đắt khách nhất": "2034-06-01", "Khách sộp nhất": "Fictional Buyer C"}
    for label, plan in plans.items(): assert run(sem, names, plan)["answer"] == expected[label]
    # Wrong but valid criteria disagree; no canonical math is changed.
    for label, wrong_measure, wrong_winner in [
        ("Nhà cung cấp chính", "import_total", "Fictional Supply B"),
        ("Mặt hàng được ưa chuộng nhất", "qty", "Iris"),
        ("Ngày đắt khách nhất", "customer_count", "2034-06-02"),
        ("Khách sộp nhất", "revenue", "Fictional Buyer B")]:
        alternate = {**plans[label], "measure": wrong_measure}; alternate.pop("args", None)
        assert run(sem, names, alternate)["answer"] == wrong_winner
    without_minimum = deepcopy(plans["Khách sộp nhất"]); without_minimum.pop("args")
    assert run(sem, names, without_minimum)["answer"] == "Fictional Buyer B"

