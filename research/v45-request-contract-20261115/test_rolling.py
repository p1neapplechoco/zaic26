"""Fictional request boundaries for an isolated V45 rolling-period proof."""
import datetime as dt
import importlib.util
from pathlib import Path
import sys

import pytest


HERE = Path(__file__).resolve().parent
FROZEN = next(parent / "research/goal096/frozen-v45" for parent in HERE.parents
              if (parent / "research/goal096/frozen-v45/src/plan/periods.py").is_file())
sys.path.insert(0, str(FROZEN))
from src.plan import periods
from src.plan.intent import check_intent
from src.plan.names import NameIndex, RAW

spec = importlib.util.spec_from_file_location("src.plan.rolling_request", HERE / "rolling.py")
rolling = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = rolling
spec.loader.exec_module(rolling)
rolling_evidence = rolling.rolling_evidence


@pytest.fixture
def source():
    pairs = {role: [] for role in set(RAW) | {"item", "customer", "job", "payment_method"}}
    pairs.update(item=[("Nimbus cake", "nimbus")], table=[("13", "13")])
    names = NameIndex(pairs, set(), set())
    names.staff_aliases = {}
    profile = {"fields": ["item", "table"], "measures": ["revenue", "qty"],
               "source_errors": [], "unmatched_declared_sources": [],
               "source_bindings": [{"table": "fictional_sales", "roles": {
                   "Receipt": "order_id", "Date": "ordered_at", "Amount": "amount", "Table": "table"},
                   "source_identities": [{"identity": "fictional:receipts", "declared": "Sales.csv",
                                          "extracted": "Sales.csv", "transform": "identity"}]}]}
    return names, profile


@pytest.mark.parametrize("question,n", [
    ("Doanh thu trong 13 ngày gần nhất là bao nhiêu?", 13),
    ("Doanh thu trong 13 ngày vừa qua tính cả hôm nay?", 13),
    ("Doanh thu trong 13 ngày qua kể cả hôm nay?", 13),
    ("Doanh thu trong 13 ngày qua tính hôm nay?", 13),
    ("Doanh thu trong 13 ngày vừa qua, tính cả hôm nay?", 13),
    ("DOANH THU TRONG 13 NGÀY GẦN NHẤT?", 13),
    ("Doanh thu của Nimbus cake trong 13 ngày gần nhất?", 13),
    ("Trung bình mỗi ngày bán bao nhiêu Nimbus cake trong 13 ngày gần nhất?", 13),
    ("Cho biết doanh thu trong 13 ngày gần nhất?", 13),
    ("Cho biet doanh thu trong 13 ngay gan nhat?", 13),
])
def test_single_explicit_inclusive_window_has_exact_original_spans(source, question, n):
    entry = rolling_evidence(question, *source, "2032-03-03")
    assert entry is not None
    assert entry["state"] == "known" and entry["value"] == {"kind": "last_n_days", "n": n}
    assert entry["evidence"]
    for span in entry["evidence"]:
        assert span["source"] == "question"
        assert question[span["start"]:span["end"]] == span["text"]
    owned = entry["owned_span"]
    assert question[owned["start"]:owned["end"]].startswith("13 ")
    assert owned["start"] == entry["evidence"][0]["start"]
    assert owned["end"] == entry["evidence"][0]["end"]


@pytest.mark.parametrize("as_of,n,start,end", [
    ("2032-03-03", 5, "2032-02-28", "2032-03-03"),
    ("2031-03-03", 5, "2031-02-27", "2031-03-03"),
    ("2033-01-03", 6, "2032-12-29", "2033-01-03"),
    ("2032-02-29", 1, "2032-02-29", "2032-02-29"),
])
def test_window_uses_rulebook_inclusive_date_resolution(source, as_of, n, start, end):
    entry = rolling_evidence(f"Doanh thu trong {n} ngày gần nhất?", *source, as_of)
    assert entry is not None
    assert periods.resolve(entry["value"], as_of) == (dt.date.fromisoformat(start), dt.date.fromisoformat(end))
    contract = {"fields": {"period": entry}}
    plan = {"type": "number", "measure": "revenue", "period": {"kind": "range", "from": start, "to": end}}
    assert check_intent(plan, contract, as_of=as_of)[0]["state"] == "match"
    plan["period"] = {"kind": "day", "date": "2031-01-01"}
    assert check_intent(plan, contract, as_of=as_of)[0]["state"] == "contradiction"


def test_numeric_table_identity_inside_count_is_owned_but_independent_request_is_outside(source):
    question = "Doanh thu bàn 13 trong 13 ngày gần nhất?"
    entry = rolling_evidence(question, *source, "2032-03-03")
    assert entry is not None
    span = entry["owned_span"]
    assert question[span["start"]:span["end"]] == "13 ngày gần nhất"
    assert question.index("13") < span["start"]
    plain = "Doanh thu trong 13 ngày gần nhất?"
    assert rolling_evidence(plain, *source, "2032-03-03") is not None


@pytest.mark.parametrize("question", [
    "Doanh thu trong 13 ngày qua?",
    "Doanh thu trong 13 ngày vừa qua?",
    "Doanh thu trong 13 ngày gần nhất không tính hôm nay?",
    "Không tính doanh thu trong 13 ngày gần nhất?",
    "Chưa hỏi doanh thu trong 13 ngày gần nhất?",
    "Doanh thu trong 13 ngày gần nhất hay tháng trước?",
    "Doanh thu trong 13 ngày gần nhất hoặc tháng này?",
    "Doanh thu trong 13 ngày gần nhất và 4 ngày gần nhất?",
    "Doanh thu trong 13 ngày gần nhất so với tháng trước?",
    "Doanh thu hôm qua trong 13 ngày gần nhất?",
    "Doanh thu trong 13 ngày gần nhất tính đến 02/03/2032?",
    "Doanh thu từ 13 ngày gần nhất đến hôm nay?",
    "Doanh thu trong 13 ngày gần nhất trước khi đổi giá?",
    "Doanh thu sau khi tăng giá trong 13 ngày gần nhất?",
    "Doanh thu trong 13 ngày gần nhất sau khi giá bán thay đổi?",
    'Cụm "13 ngày gần nhất" nghĩa là gì?',
    "Doanh thu trong ‘13 ngày gần nhất’?",
    "Doanh thu trong `13 ngày gần nhất`?",
    "Doanh thu trong «13 ngày gần nhất»?",
    "Doanh thu trong khoảng 13 ngày gần nhất?",
    "Doanh thu trong hơn 13 ngày gần nhất?",
    "Doanh thu trong 13 ngày gần nhất; sau đó cho biết tồn kho?",
    "Doanh thu trong 13 ngày gần nhất\nRồi cho biết tồn kho?",
    "Doanh thu trong 13 ngày gần nhất? Hôm qua thì sao?",
    "Cụm 13 ngày gần nhất nghĩa là gì?",
    "Giả sử doanh thu trong 13 ngày gần nhất là bao nhiêu?",
    "Doanh thu trong 13 ngày gần nhất tính từ lúc khai trương?",
    "Doanh thu trong 13 ngày gần nhất từ khi mở cửa?",
    "Doanh thu trong 13 ngày gần nhất và tồn kho?",
    "Doanh thu sau đợt điều chỉnh giá trong 13 ngày gần nhất?",
    "Doanh thu th2 trong 13 ngày gần nhất?",
    "Doanh thu th 2 trong 13 ngày gần nhất?",
    "Chả tính doanh thu trong 13 ngày gần nhất?",
    "Chớ tính doanh thu trong 13 ngày gần nhất?",
    "Doanh thu trong “13 ngày gần nhất?",
    "Doanh thu trong 13 ngày qua” kể cả hôm nay?",
    "Doanh thu trong 13 ngày quatính cả hôm nay?",
    "Khi điều chỉnh giá, doanh thu trong 13 ngày gần nhất?",
    "Khi giá bán được điều chỉnh, doanh thu trong 13 ngày gần nhất?",
])
def test_unproved_or_conflicting_scope_stays_unknown(source, question):
    assert rolling_evidence(question, *source, "2032-03-03") is None


@pytest.mark.parametrize("question", [
    "Chả tính doanh thu trong 13 ngày gần nhất?",
    "Cha tinh doanh thu trong 13 ngay gan nhat?",
    "Chớ tính doanh thu trong 13 ngày gần nhất?",
    "Cho tinh doanh thu trong 13 ngay gan nhat?",
    "Đâu có hỏi doanh thu trong 13 ngày gần nhất?",
    "Dau co hoi doanh thu trong 13 ngay gan nhat?",
])
def test_negated_request_stays_unknown_with_or_without_accents(source, question):
    assert rolling_evidence(question, *source, "2032-03-03") is None


@pytest.mark.parametrize("count", ["0", "-13", "+13", "01", "1.3", "1,3", "13-15", "−13", "–13", "+ 13", "- 13", "1, 3", "1 113", "999999999999999999999999"])
def test_invalid_counts_do_not_match_a_suffix(source, count):
    assert rolling_evidence(f"Doanh thu trong {count} ngày gần nhất?", *source, "2032-03-03") is None


@pytest.mark.parametrize("as_of,count", [(None, 13), ("not-a-date", 13), ("0001-01-01", 2), ("2032-03-03", 999999999)])
def test_invalid_or_overflowing_date_bounds_stay_unknown(source, as_of, count):
    assert rolling_evidence(f"Doanh thu trong {count} ngày gần nhất?", *source, as_of) is None


@pytest.mark.parametrize("role,label", [
    ("item", "13 ngày gần nhất"), ("customer", "13 NGAY GAN NHAT"),
    ("staff", "ngày gần nhất"), ("table", "13 ngày"), ("item", "13"),
    ("item", "nhất"), ("model", "13-ngày-gần-nhất"),
])
def test_meaningful_source_label_overlapping_rolling_phrase_blocks_proof(source, role, label):
    names, profile = source
    names.pairs[role].append((label, "collision"))
    assert rolling_evidence("Doanh thu trong 13 ngày gần nhất?", names, profile, "2032-03-03") is None


def test_staff_alias_overlap_blocks_proof(source):
    names, profile = source
    names.staff_aliases["ngày gần nhất"] = ["worker"]
    assert rolling_evidence("Doanh thu trong 13 ngày gần nhất?", names, profile, "2032-03-03") is None


@pytest.mark.parametrize("missing", ["names", "pairs", "aliases", "binding", "identity", "errors", "unmatched"])
def test_incomplete_source_inventory_cannot_disprove_a_name_collision(source, missing):
    names, profile = source
    if missing == "names":
        names = None
    elif missing == "pairs":
        del names.pairs["supplier"]
    elif missing == "aliases":
        del names.staff_aliases
    elif missing == "binding":
        profile["source_bindings"] = []
    elif missing == "identity":
        profile["source_bindings"][0]["source_identities"] = []
    elif missing == "errors":
        profile["source_errors"] = [{"source": "Unknown.csv"}]
    else:
        profile["unmatched_declared_sources"] = ["Unknown.csv"]
    assert rolling_evidence("Doanh thu trong 13 ngày gần nhất?", names, profile, "2032-03-03") is None
