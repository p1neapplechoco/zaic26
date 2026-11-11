import hashlib
import json
import re
import unicodedata
from pathlib import Path

SEP = " :: "
PREAMBLE = "preamble"
HASHES_JSON = Path(__file__).with_name("rule_hashes.json")
_SEPARATOR = re.compile(r"^\s*:?-{2,}:?\s*$")
_BULLET = re.compile(r"^\s*[-*]\s+\*\*(.+?):?\*\*:?\s*(.*)$")


def h12(text: str) -> str:
    t = " ".join(unicodedata.normalize("NFC", text).split())
    return hashlib.sha256(t.encode("utf-8")).hexdigest()[:12]


def parse_rulebook(text: str) -> dict:
    """{section: {"hash", "text", "rows": {label: {"hash", "text"}}}}; headings of level >= 2 are sections, text before the first is "preamble"."""
    secs: dict[str, dict] = {}
    cur, table = PREAMBLE, []

    def open_section(name):
        if name in secs:
            raise ValueError(f"duplicate section heading {name!r}")
        secs[name] = {"lines": [], "rows": {}}

    def add_row(label, body):
        rows = secs[cur]["rows"]
        if label in rows:
            raise ValueError(f"duplicate row {label!r} in section {cur!r}")
        rows[label] = {"hash": h12(f"{label} | {body}"), "text": body}

    def flush():
        body = table[2:] if len(table) >= 2 and all(_SEPARATOR.match(c) for c in table[1]) else table
        for cells in body:
            add_row(cells[0], " | ".join(cells[1:]))
        table.clear()

    open_section(PREAMBLE)
    for line in text.splitlines():
        m = re.match(r"^(#{1,6})\s+(.*\S)\s*$", line)
        if m:
            flush()
            if len(m[1]) == 1:
                continue
            cur = m[2].strip()
            open_section(cur)
            continue
        secs[cur]["lines"].append(line)
        if line.lstrip().startswith("|"):
            table.append([c.strip() for c in line.strip().strip("|").split("|")])
            continue
        flush()
        if b := _BULLET.match(line):
            add_row(b[1].strip(), b[2].strip())
    flush()
    return {n: {"hash": h12("\n".join(s["lines"])), "text": "\n".join(s["lines"]).strip(), "rows": s["rows"]}
            for n, s in secs.items()}


def hashes(parsed: dict) -> dict[str, str]:
    out = {}
    for n, s in parsed.items():
        out[n] = s["hash"]
        out.update({f"{n}{SEP}{r}": v["hash"] for r, v in s["rows"].items()})
    return out


S1, S2, S3, S4, S5, S8, S9, S10 = ("1. Đơn hàng và doanh thu", "2. Thời gian", "3. Xếp hạng", "4. Công nợ",
                                   "5. Kho, nhập hàng, giá vốn", "8. Cách ghi trong file", "9. Đáp án và chấm điểm",
                                   "10. Từ ngữ")


def _r(section, row):
    return f"{section}{SEP}{row}"


# Ranking policy approval is separate from availability of its base measure.
_RANKING_CRITERIA = {
    "Khách trung thành nhất": (S3, "3a20f17729c6010ed2becac50212e9460014ed9778ac8a2cc03b11fb9169a6cd", "string", "customer_purchase_days", "customer", {}),
    "Khách hay đổi ý nhất": (S3, "2c87b7d0db4d7dae5eadead4b016405a1bc0dfcfad9a3ffd41b12422c9ab4c70", "string", "status_count", "customer", {"status": "cancelled"}),
    "Nhà cung cấp chính": (S5, "100023d8865a17fca531128eb771633842432c901a2e56a4ad91db2b2cb803cf", "string", "import_count", "supplier", {}),
    "Mặt hàng được ưa chuộng nhất": (S3, "cb78937e2b5a0afa8dfe61a01df9c9d2cba4b447aabb54f92ce1360d54aa4214", "string", "order_count", "item", {}),
    "Ngày đắt khách nhất": (S3, "7ab23fda0e9f87d0533ec5141fb20eb54e7ee60647fb1aa9ebc60ea8589a865a", "date", "order_count", "day", {}),
    "Khách sộp nhất": (S3, "06acb24595df132ec0983cf195bfc842e3d33c519ae036c1ea75d0b653c7ba98", "string", "avg_order_value", "customer", {"min_orders": 3}),
}


def approved_ranking_criteria(rulebook_text: str) -> dict:
    parsed = parse_rulebook(unicodedata.normalize("NFC", rulebook_text))
    identity_ref = _r(S3, "Xác định khách")
    identity_approved = hashes(parsed).get(identity_ref) in _accepted().get(identity_ref, ())
    approved = {}
    for label, (section, expected, kind, measure, grouping, args) in _RANKING_CRITERIA.items():
        if grouping == "customer" and not identity_approved:
            continue
        if sum(label in source["rows"] for source in parsed.values()) != 1:
            continue
        row = parsed.get(section, {}).get("rows", {}).get(label)
        if row is None:
            continue
        normalized = " ".join(unicodedata.normalize("NFC", f"{label} | {row['text']}").split())
        if hashlib.sha256(normalized.encode("utf-8")).hexdigest() == expected:
            approved[label] = {"type": kind, "measure": measure, **({"args": dict(args)} if args else {}),
                               "by": grouping, "pick": {"order": "desc", "k": 1, "output": "key"}}
    return approved


def ranking_criterion_source(label: str) -> dict:
    section, sha256, *_ = _RANKING_CRITERIA[label]
    return {"source": "rulebook", "section": section, "row": label, "sha256": sha256}


# every period kind of src/plan/periods.py reads one of these rows
TIME_REFS = [_r(S2, row) for row in (
    "Ngày X, hôm nay, hôm qua", "Đến hết ngày X, tính đến hôm nay", "Từ X đến Y, nhóm X–Y", "N ngày gần nhất", "Tuần",
    "Tháng M/Y", "Tháng này", "Từ đầu năm, từ đầu năm tới nay", "Tháng M, quý Q không ghi năm", "Tết năm Y, dịp Tết, mùa Tết")]

_MEASURE_ROWS = {
    "new_members": [_r("Mẹ và bé", "Khách thành viên mới trong tháng")],
    "delivered_qty": [_r(S1, "Đơn thuộc kỳ nào"), _r("Vật liệu xây dựng", "Giao nhiều đợt"), _r(S9, "Làm tròn")],
    "unit_price": [_r(S5, "Giá bán X ngày D"), _r(S9, "Làm tròn")],
    "delivery_batches": [_r("Vật liệu xây dựng", "Giao nhiều đợt")],
    "revenue": [_r(S1, "Đơn thuộc kỳ nào"), _r(S1, "Đơn tính vào doanh thu"), _r(S1, "Doanh thu một đơn"),
                _r(S1, "Bán được bao nhiêu tiền, thu về bao nhiêu tiền"), _r(S3, "Mặt hàng")],
    "order_count": [_r(S1, "Đơn thuộc kỳ nào"), _r(S1, "Số đơn"), _r(S1, "Đơn tính vào doanh thu"), _r(S3, "Mặt hàng")],
    "avg_order_value": [_r(S1, "Đơn thuộc kỳ nào"), _r(S1, "Doanh thu một đơn"), _r(S3, "Giá trị trung bình một đơn"),
                        _r(S9, "Làm tròn")],
    "cancel_rate": [_r(S1, "Đơn thuộc kỳ nào"), _r(S1, "Tỉ lệ đơn huỷ trong kỳ"), _r(S1, "Đơn bị huỷ")],
    "status_count": [_r(S1, "Đơn thuộc kỳ nào"), _r(S1, "Đơn bị huỷ")],
    "customer_count": [_r(S1, "Đơn thuộc kỳ nào"), _r(S1, "Số đơn"), _r(S3, "Xác định khách")],
    "qty": [_r(S1, "Đơn thuộc kỳ nào"), _r(S3, "Bán chạy"), _r(S3, "Bán được bao nhiêu <đơn vị>"), _r(S3, "Mặt hàng")],
    "gross_profit": [_r(S1, "Đơn thuộc kỳ nào"), _r(S5, "Lãi gộp"), _r(S5, "Giá vốn"), _r(S3, "Hàng lời nhất")],
    "debt_left": [_r(S2, "Đến hết ngày X, tính đến hôm nay"), _r(S4, "Đơn được tính vào nợ"), _r(S4, "Nợ một đơn tại ngày X"),
                  _r(S4, "Đơn COD, đơn bán qua sàn TMĐT"), _r(S4, "Nợ theo khách")],
    "debt_added": [_r(S1, "Đơn thuộc kỳ nào"), _r(S4, "Nợ thêm, trả nợ, thu nợ trong kỳ")],
    "debt_collected": [_r(S4, "Nợ thêm, trả nợ, thu nợ trong kỳ")],
    # debt_age replays the open debt of debt_left, so it also reads those rows
    "debt_age": [_r(S2, "Đến hết ngày X, tính đến hôm nay"), _r(S4, "Tuổi nợ"), _r(S4, "Đơn COD, đơn bán qua sàn TMĐT"),
                 _r(S4, "Đơn được tính vào nợ"), _r(S4, "Nợ một đơn tại ngày X")],
    "import_total": [_r(S5, "Tiền nhập hàng trong kỳ")],
    "avg_import_price": [_r(S5, "Giá nhập bình quân một mặt hàng trong tháng")],
    "import_qty": [_r(S5, "Nhập trừ bán, chênh nhập và bán"), _r(S5, "Tiền nhập hàng trong kỳ")],
    "stock": [_r(S5, "Mặt hàng hết hàng cuối ngày")],
    "stock_big": [_r(S5, "Tồn theo đơn vị lớn")],
    "stock_value": [_r(S5, "Giá trị hàng tồn kho")],
    # the public rulebook adds this row; train and the reviewed hashes do not have it
    "import_count": [_r(S5, "Nhà cung cấp chính")],
}

_EXTRAS_ROW = _r("Mẹ và bé", "Tiền giảm voucher, tiền giảm nhờ dùng điểm, phí ship")
_REPAIR_TICKETS = _r("Sửa xe", "Lượt xe, phiếu")
_PHONE_DEBT = _r("Cửa hàng điện thoại", "Trả góp")
_WARRANTY_ROWS = [_r("Sửa xe", "Bảo hành"), _r("Cửa hàng điện thoại", "Bảo hành")]
_MEASURE_ROWS.update({
    "avg_customer_pays": [*_MEASURE_ROWS["order_count"], _r(S4, "Nợ một đơn tại ngày X"),
                          _r("Cửa hàng điện thoại", "Thu máy cũ"), _r(S9, "Làm tròn")],
    "avg_unit_revenue": [*_MEASURE_ROWS["revenue"], *_MEASURE_ROWS["qty"], _r(S9, "Làm tròn")],
    **{m: [_EXTRAS_ROW, _r(S1, "Đơn thuộc kỳ nào")] for m in ("voucher_total", "points_total", "ship_total")},
    "commission": [_REPAIR_TICKETS, _r(S9, "Làm tròn")],
    "plate_count": [_r("Sửa xe", "Dòng xe, biển số"), _REPAIR_TICKETS],
    "repeat_plates": [_r("Sửa xe", "Khách quen, xe tới nhiều lần"), _REPAIR_TICKETS],
    "warranty_rate": [_r(S9, "Làm tròn")],
    "warranty_events": [_r("Cửa hàng điện thoại", "Bảo hành")],
    "warrantied_devices": [_r("Cửa hàng điện thoại", "Bảo hành"), *_MEASURE_ROWS["order_count"]],
    "instalments_matured": [_PHONE_DEBT, *_MEASURE_ROWS["debt_left"]],
    **{m: [_r("Cửa hàng điện thoại", "Thu máy cũ"), _r(S1, "Đơn thuộc kỳ nào")] for m in ("tradein_total", "customer_pays")},
    **{m: [_PHONE_DEBT, *_MEASURE_ROWS["debt_left"]] for m in ("instalments_due", "instalments_left", "instalments_overdue", "overdue_customers")},
    **{m: [_r("Nhà thuốc", "Hàng hết hạn trong N ngày tới")] for m in ("expiring_value", "expiring_lots", "expiring_items")},
    "nearest_expiry": [_r("Nhà thuốc", "Lô gần hết hạn nhất của một thuốc")],
    "net_profit": [*_MEASURE_ROWS["gross_profit"], _r(S5, "Lãi ròng một tháng")],
    **{m: [_r(S5, "Hiệu ứng tăng giá"), *_MEASURE_ROWS["qty"]] for m in ("price_effect", "price_change_date")},
    "delivery_orders": [_r("Vật liệu xây dựng", "Giao nhiều đợt"), _r(S1, "Đơn thuộc kỳ nào")],
    "active_days": [_r(S3, "Nhân viên, thợ chăm chỉ nhất")],
    "customer_purchase_days": [_r(S3, "Khách trung thành nhất"), _r(S3, "Xác định khách"),
                               _r(S1, "Đơn thuộc kỳ nào"), _r(S1, "Đơn tính vào doanh thu")],
})

# normaliser conventions the semantic layer applies to every measure
GLOBAL_REFS = [PREAMBLE, *(_r(S8, row) for row in (
    "Ô để trống ở các dòng sau của cùng một nhóm dòng", "Trạng thái đơn", "Hai dòng của **cùng một đơn** giống nhau ở mọi ô",
    "Bảng không ghi theo đơn", "Ngày không ghi năm", "Tên gọi, nhãn")), _r(S10, "Đơn vị cơ bản, đơn vị lớn")]

MEASURE_RULES: dict[str, list[str]] = {
    m: sorted({*GLOBAL_REFS, *TIME_REFS, *rows}) for m, rows in _MEASURE_ROWS.items()
}


# Comparisons are separately guarded; a measure being available never approves an edited comparison rule.
COMPARE_RULES = {
    "pct_change": [_r(S1, "Phần trăm thay đổi, tăng trưởng"), _r(S9, "Làm tròn")],
    "diff": [_r(S1, "Chênh lệch, hơn / kém, tăng / giảm bao nhiêu (số, không phải %)"), _r(S9, "Làm tròn")],
    "share": [_r(S1, "Doanh thu theo nhóm khách"), _r(S3, "Mặt hàng"), _r(S9, "Làm tròn")],
    "pct_vs": [_r(S1, "Phần trăm thay đổi, tăng trưởng"), _r(S2, "Ca sáng, ca chiều"), _r(S9, "Làm tròn")],
    "trend": [_r(S2, "Quá N, hơn N, trên N, dưới N"), _r(S9, "boolean")],
    "gt": [_r(S2, "Quá N, hơn N, trên N, dưới N"), _r(S9, "boolean")],
}
COMPARE_RULES = {k: sorted({*GLOBAL_REFS, *TIME_REFS, *refs}) for k, refs in COMPARE_RULES.items()}


# a new or edited row in these sections may change how every table is read
GLOBAL_SECTIONS = (PREAMBLE, S8, S10)


def freeze(train_rulebook: Path, out: Path) -> None:
    h = hashes(parse_rulebook(Path(train_rulebook).read_text(encoding="utf-8")))
    compatible = json.loads(Path(out).read_text(encoding="utf-8"))["compatible"] if Path(out).exists() else []
    Path(out).write_text(json.dumps({"train": h, "compatible": compatible}, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                         encoding="utf-8")


def _accepted() -> dict[str, set[str]]:
    data = json.loads(HASHES_JSON.read_text(encoding="utf-8"))
    ok = {ref: {h} for ref, h in data["train"].items()}
    for c in data["compatible"]:
        ok.setdefault(c["ref"], set()).add(c["hash"])
    return ok


def enabled_measures(rulebook_text: str, profile: dict | None = None) -> set[str]:
    cur, ok = hashes(parse_rulebook(rulebook_text)), _accepted()
    if any(r.startswith(f"{s}{SEP}") and h not in ok.get(r, ()) for r, h in cur.items() for s in GLOBAL_SECTIONS):
        return set()
    enabled = {m for m, refs in MEASURE_RULES.items() if all(r in cur and cur[r] in ok.get(r, ()) for r in refs)}
    warranty = [_WARRANTY_ROWS[0]] if (profile or {}).get("ticket_ledger") else [_WARRANTY_ROWS[1]] if profile is not None else _WARRANTY_ROWS
    if not any(ref in cur and cur[ref] in ok.get(ref, ()) for ref in warranty):
        enabled.discard("warranty_rate")
    if (profile or {}).get("extended_debt") and cur.get(_PHONE_DEBT) not in ok.get(_PHONE_DEBT, ()):
        enabled -= {"debt_left", "debt_age", "debt_added", "debt_collected"}
    if (profile or {}).get("ticket_ledger"):
        ref = _r("Sửa xe", "Lượt xe, phiếu")
        if ref not in cur or cur[ref] not in ok.get(ref, ()):
            enabled -= {"avg_order_value", "order_count", "active_days"}
    return enabled


def enabled_comparisons(rulebook_text: str) -> set[str]:
    cur, ok = hashes(parse_rulebook(rulebook_text)), _accepted()
    if any(r.startswith(f"{s}{SEP}") and h not in ok.get(r, ()) for r, h in cur.items() for s in GLOBAL_SECTIONS):
        return set()
    return {k for k, refs in COMPARE_RULES.items() if all(r in cur and cur[r] in ok.get(r, ()) for r in refs)}


def changed_refs(rulebook_text: str) -> list[str]:
    cur, ok = hashes(parse_rulebook(rulebook_text)), _accepted()
    return sorted(r for r, h in cur.items() if h not in ok.get(r, ()))


# Field semantics need their own guard: revenue availability does not approve an
# altered prescription/complement, catalogue-size or debt-age definition.
FIELD_RULES = {
    "job": [[_r("Sửa xe", "Việc ghi trong ô Làm gì"), _REPAIR_TICKETS]],
    "plate": [[_r("Sửa xe", "Dòng xe, biển số")]],
    "model": [[_r("Sửa xe", "Dòng xe, biển số")]],
    "warranty": [[_r("Sửa xe", "Bảo hành"), _REPAIR_TICKETS]],
    "tradein": [[_r("Cửa hàng điện thoại", "Thu máy cũ")]],
    "rx": [[_r("Nhà thuốc", "Thuốc kê đơn")]],
    "ingredient": [[_r("Nhà thuốc", "Doanh thu theo hoạt chất")]],
    "size": [[_r("Cà phê", "Size M, size L")], [_r("Mẹ và bé", "Số sữa, size bỉm")]],
    "brand": [[_r("Mẹ và bé", "Số sữa, size bỉm")], [_r("Cửa hàng điện thoại", "Dòng máy, hãng")]],
    "model_line": [[_r("Cửa hàng điện thoại", "Dòng máy, hãng")]],
    "debt_age": [[_r(S4, "Tuổi nợ"), _r(S4, "Nợ một đơn tại ngày X"), _r(S4, "Đơn được tính vào nợ")]],
    "due_date": [[_r(S4, "Tuổi nợ"), _r(S4, "Nợ một đơn tại ngày X")]],
    "days_overdue": [[_r(S4, "Tuổi nợ"), _r(S4, "Nợ một đơn tại ngày X")]],
}


def enabled_fields(rulebook_text: str, profile: dict | None = None) -> set[str]:
    """Rule-authorized field names, independent of whether a shop records facts."""
    from src.plan.schema import FIELDS

    cur, ok = hashes(parse_rulebook(rulebook_text)), _accepted()
    if any(r.startswith(f"{s}{SEP}") and h not in ok.get(r, ()) for r, h in cur.items() for s in GLOBAL_SECTIONS):
        return set()
    rules = dict(FIELD_RULES)
    basis = (profile or {}).get("size_basis")
    if basis == "catalogue":
        rules["size"] = [[_r("Mẹ và bé", "Số sữa, size bỉm")]]
    elif basis == "cafe_suffix":
        rules["size"] = [[_r("Cà phê", "Size M, size L")]]
    if profile is not None and (profile.get("attribute_basis") or {}).get("brand") == "device_name":
        rules["brand"] = [[_r("Cửa hàng điện thoại", "Dòng máy, hãng")]]
    elif profile is not None and (profile.get("attribute_basis") or {}).get("brand") == "catalogue":
        rules["brand"] = [[_r("Mẹ và bé", "Số sữa, size bỉm")]]
    enabled = FIELDS - rules.keys()
    for field, alternatives in rules.items():
        if any(all(r in cur and cur[r] in ok.get(r, ()) for r in [*GLOBAL_REFS, *refs]) for refs in alternatives):
            enabled.add(field)
    return enabled
