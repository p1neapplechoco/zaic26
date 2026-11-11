"""Invented repair and dispensary sources, with independent raw calculations."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP

from research.goal096.teaching.build_teachers import seal_request


def number(value):
    return {"type": "number", "answer": int(Decimal(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP))}


def percent(numerator, denominator):
    return {"type": "percent", "answer": float((Decimal(numerator) * 100 / Decimal(denominator)).quantize(Decimal(".01"), rounding=ROUND_HALF_UP))}


def documentation(title, tables, descriptions, year, conventions, intro=""):
    return "# " + title + "\n\n" + intro + "\n\n## File\n" + "\n".join(f"- `{name}`" for name in tables) + "\n\n" + "\n\n".join(
        f"## Cột trong `{name}`\n" + "\n".join(f"- **{key}**: {descriptions[key]}" for key in rows[0])
        for name, rows in tables.items()) + f"\n\n## Quy ước\n- Dữ liệu có đến hết 31/12/{year}.\n" + conventions


def case(key, family, question, plan, mutants, requirements, semantics, as_of):
    return {"id": key, "family": family, "question": question, "as_of_date": as_of, "plan": plan,
            "mutants": [{"id": name, "plan": value} for name, value in mutants],
            "requirements": requirements, "semantics": semantics}


def repair_world(variant):
    val = variant == "validation"
    year, first, second, prefix, scale = (2047, "Neri Vale", "Ivo Reed", "VX", 3) if val else (2046, "Sora Lume", "Tavi Fern", "WK", 1)
    month, as_of = {"kind": "month", "month": f"{year}-06"}, f"{year}-06-30"
    data = [
        ("A", "06-02", "77Z9-11011", "Thay nhớt máy; vá ruột", first, 180000, False),
        ("B", "06-02", "77Z9-11011", "Thay nhớt máy", first, 240000, False),
        ("C", "06-04", "77Z9-22022", "Vá ruột", second, 90000, False),
        ("D", "06-07", "77Z9-11011", "Thay nhớt máy", first, 0, True),
        ("E", "06-08", "77Z9-33033", "Vá ruột", first, 0, True),
        ("F", "06-03", "77Z9-44044", "Thay nhớt láp", second, 210000, False),
        ("G", "06-04", "77Z9-44044", "Thay nhớt máy", second, 330000, False),
        ("H", "05-10", "77Z9-55055", "Vá ruột", second, 100000, False),
        ("I", "07-01", "77Z9-66066", "Thay nhớt máy", first, 123000, False),
        ("J", "06-09", "77Z9-77077", "Thay nhớt máy; vá ruột", second, 270000, False),
    ]
    tickets = [{"order_id": prefix + key, "ordered_at": f"{year}-{day}", "vehicle": f"Kestrel {plate}",
                "plate": plate.replace("77Z9", "88Y8") if val else plate, "job": job, "staff": staff,
                "order_total": amount * scale, "warranty": warranty} for key, day, plate, job, staff, amount, warranty in data]
    if val:
        for row in tickets:
            row["vehicle"] = "Falcon " + row["plate"]
    tables = {"Visits.csv": tickets, "Mechanics.csv": [{"staff": first, "commission_pct": 13}, {"staff": second, "commission_pct": 17}]}
    descriptions = {"order_id": "mã đơn", "ordered_at": "ngày sửa", "vehicle": "dòng xe và biển số ghi chung một ô",
        "plate": "biển số xe", "job": "các việc đã làm cho xe, nhiều việc ghi chung một ô", "staff": "thợ làm phiếu, ghi tên gọi",
        "order_total": "tổng tiền cả phiếu", "warranty": "cờ bảo hành", "commission_pct": "phần trăm hoa hồng của thợ tính trên tổng tiền các phiếu thợ làm trong tháng"}
    readme = documentation("Xưởng xe hư cấu " + prefix, tables, descriptions, year,
        "- Mỗi dòng Visits.csv là một lượt xe vào sửa (một phiếu), không ghi tên khách.\n"
        "- Nhiều việc trên một phiếu ngăn bằng dấu chấm phẩy; tiền là toàn phiếu, không chia theo việc.\n"
        "- warranty đúng là phiếu bảo hành; phiếu có thu tiền có warranty sai.\n",
        "Visits.csv là sổ phiếu sửa xe. Mỗi dòng một lượt xe vào sửa (một phiếu); Mechanics.csv là danh sách thợ.")
    staff = [{"field": "staff", "value": first}]
    jobs = [{"field": "job", "value": "thay nhớt máy"}, {"field": "job", "value": "vá ruột"}]
    leaf = lambda measure, **kw: {"type": "number", "measure": measure, "period": deepcopy(month), **kw}
    req = lambda measures, fields=(): {"measures": list(measures), "fields": list(fields), "capabilities": ["repair_tickets"]}
    money = leaf("revenue", where=staff + jobs)
    commission = leaf("commission", where=staff)
    days = leaf("active_days", where=staff)
    rate = leaf("warranty_rate", type="percent")
    plates = {"type": "list", "items": [leaf("plate_count"), leaf("repeat_plates")]}
    cases = [
        case("repair_job_money", "repair_ticket_money", f"Tháng 6/{year}, tiền các phiếu {first} làm có cả thay nhớt máy và vá ruột cộng lại bao nhiêu?", money,
             [("drop_jobs", leaf("revenue", where=staff)), ("drop_mechanic", leaf("revenue", where=jobs))], req(["revenue"], ["staff", "job"]),
             ["Whole ticket money for the named mechanic and both stated jobs; no splitting or job multiplication."], as_of),
        case("repair_commission", "repair_commission", f"Hoa hồng {first} được hưởng từ các phiếu tháng 6/{year} là bao nhiêu?", commission,
             [("ticket_money", leaf("revenue", where=staff)), ("all_mechanics", leaf("commission"))],
             {**req(["commission"], ["staff"]), "capabilities": ["repair_tickets", "staff_rates"]},
             ["Apply the recorded mechanic rate once to each eligible ticket; this asks commission, not ticket money."], as_of),
        case("repair_workdays", "repair_active_days", f"Tính cả ngày chỉ làm bảo hành, {first} có bao nhiêu ngày làm việc trong tháng 6/{year}?", days,
             [("ticket_count", leaf("order_count", where=staff)), ("all_staff_days", leaf("active_days"))], req(["active_days"], ["staff"]),
             ["Distinct dates worked by the named mechanic; multiple same-day tickets count once and warranty work counts."], as_of),
        case("repair_warranty_ratio", "repair_warranty_denominator", f"Tỉ lệ phiếu bảo hành so với phiếu có thu tiền trong tháng 6/{year} là bao nhiêu phần trăm?", rate,
             [("all_ticket_denominator", leaf("order_count", type="percent", where=[{"field": "warranty", "value": True}], compare={"kind": "share"})),
              ("paying_numerator", leaf("order_count", type="percent", where=[{"field": "warranty", "value": False}], compare={"kind": "share"}))],
             req(["warranty_rate"], ["warranty"]), ["Warranty tickets divide by paying tickets of the period, not all visits."], as_of),
        case("repair_vehicle_pair", "repair_distinct_repeat_order", f"Tháng 6/{year}, ghi lần lượt số biển số khác nhau đã tới xưởng và số xe có ít nhất hai phiếu thu tiền.", plates,
             [("reverse_order", {"type": "list", "items": list(reversed(plates["items"]))}),
              ("visits_instead_of_vehicles", {"type": "list", "items": [leaf("order_count"), leaf("plate_count")]})],
             req(["plate_count", "repeat_plates"], ["plate", "warranty"]),
             ["First count distinct plates including warranty-only vehicles; second count plates with at least two paying visits."], as_of),
    ]
    if val:
        cases = [cases[0], cases[2]]
        cases[0]["question"] = f"Trong tháng sáu năm {year}, riêng những lượt do {first} làm đồng thời vá ruột và thay nhớt máy, tổng tiền phiếu là bao nhiêu?"
        cases[1]["question"] = f"{first} đi làm được mấy ngày tháng 6 năm {year}, ngày chỉ có phiếu bảo hành vẫn tính?"
    # These slots are authored from each intended request, independently of target plans.
    specs = {
        "repair_job_money": {"type": "number", "measures": ["revenue"], "periods": [month], "where": [staff + jobs], "mentions": [first, "vá ruột", "thay nhớt máy"]},
        "repair_commission": {"type": "number", "measures": ["commission"], "periods": [month], "where": [staff], "mentions": [first, "Hoa hồng"]},
        "repair_workdays": {"type": "number", "measures": ["active_days"], "periods": [month], "where": [staff], "mentions": [first, "ngày", "bảo hành"]},
        "repair_warranty_ratio": {"type": "percent", "measures": ["warranty_rate"], "periods": [month], "mentions": ["phiếu bảo hành", "phiếu có thu tiền"]},
        "repair_vehicle_pair": {"type": "list", "measures": ["plate_count", "repeat_plates"], "periods": [month, month], "ordered_mentions": ["biển số khác nhau", "ít nhất hai"]},
    }
    for row in cases:
        row["reference_scope"] = {"month": f"{year}-06", "staff": first,
                                  "jobs": ["thay nhớt máy", "vá ruột"]}
    cases = [seal_request(row, specs[row["id"]]) for row in cases]
    return {"id": f"synth_repair_{variant}", "tables": tables, "readme": readme,
            "calendar_start": f"{year}-01-01", "calendar_end": f"{year}-12-31", "cases": cases}


def dispensary_world(variant):
    val = variant == "validation"
    year, prefix, scale = (2047, "LM", 2) if val else (2046, "TR", 1)
    labels = ["Velune One", "Corin Vale", "Esra Leaf", "Talvi Plain", "Onel Salve"] if val else ["Nebali One", "Lumeni Vale", "Koreli Leaf", "Mirali Plain", "Oneli Salve"]
    rx = [True, False, None, False, None]
    ingredients = ["Sigma", "Sigma + Tau", "Tau", "Sigma", "Rho"]
    goods = [{"item_id": prefix + str(i + 1), "item_name": label, "base_unit": "viên", "rx": flag, "ingredient": formula}
             for i, (label, flag, formula) in enumerate(zip(labels, rx, ingredients))]
    data = [("A", "06-02", 0, 2, 140000, "C1", "cash", "hoàn thành"),
            ("B", "06-03", 1, 3, 210000, "", "transfer", "hoàn thành"),
            ("C", "06-04", 2, 4, 120000, "C2", "cash", "hoàn thành"),
            ("D", "06-05", 3, 1, 80000, "C3", "transfer", "hoàn thành"),
            ("E", "06-06", 4, 2, 50000, "", "cash", "hoàn thành"),
            ("X", "06-07", 0, 1, 999000, "C1", "cash", "hủy"),
            ("Y", "06-08", 1, 1, 999000, "C2", "transfer", "khách trả"),
            ("P", "04-02", 0, 1, 36000, "C1", "cash", "hoàn thành"),
            ("Q", "05-02", 1, 1, 54000, "C2", "transfer", "hoàn thành"),
            ("Z", "01-02", 2, 1, 10000, "C3", "cash", "hoàn thành")]
    sales = [{"order_id": prefix + key, "ordered_at": f"{year}-{day}", "item_id": goods[item]["item_id"],
              "item_name": labels[item], "qty": qty, "unit": "viên", "amount": amount * scale,
              "customer_id": prefix + customer if customer else "", "customer_name": "Khách lẻ" if not customer else "Fictional " + prefix + customer,
              "payment_method": payment, "status_raw": status} for key, day, item, qty, amount, customer, payment, status in data]
    tables = {"Transactions.csv": sales, "Formulations.csv": goods}
    descriptions = {"order_id": "mã đơn", "ordered_at": "ngày bán", "item_id": "mã hàng", "item_name": "tên hàng",
        "qty": "số lượng", "unit": "đơn vị tính", "amount": "thành tiền sau giảm", "customer_id": "mã khách trống nếu khách lẻ",
        "customer_name": "tên khách khách lẻ nếu không lưu", "payment_method": "hình thức thanh toán", "status_raw": "trạng thái đơn",
        "base_unit": "đơn vị cơ bản", "rx": "thuốc kê đơn", "ingredient": "hoạt chất của thuốc"}
    readme = documentation("Quầy chế phẩm hư cấu " + prefix, tables, descriptions, year,
        "- Formulations.csv là danh mục thuốc; rx đúng đánh dấu thuốc kê đơn. Mọi sản phẩm còn lại là hàng không kê đơn.\n"
        "- Hoạt chất giữ nguyên tổ hợp; Sigma + Tau khác Sigma và Tau riêng lẻ.\n"
        "- cash là tiền mặt; transfer là chuyển khoản.\n")
    period, as_of = {"kind": "month", "month": f"{year}-06"}, f"{year}-06-30"
    leaf = lambda **kw: {"type": "number", "measure": "revenue", "period": deepcopy(period), **kw}
    true = [{"field": "rx", "value": True}]
    false = [{"field": "rx", "value": False}]
    walkin = [{"field": "walk_in", "value": True}]
    req = {"measures": ["revenue"], "fields": ["rx"], "capabilities": [], "profile_flags": {"rx_complement": True}}
    pair = {"type": "list", "items": [leaf(where=[{"field": "payment_method", "value": "transfer"}]), leaf(where=[{"field": "payment_method", "value": "cash"}])]}
    month_plan = lambda m: {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": f"{year}-{m:02}"}}
    months = {"type": "list", "items": [month_plan(5), month_plan(4), month_plan(6)]}
    cases = [
        case("pharmacy_rx", "prescription_scope", f"Riêng hàng kê đơn tháng 6/{year} mang về bao nhiêu doanh thu?", leaf(where=true),
             [("walkin_customer", leaf(where=walkin)), ("whole_shop", leaf())], req,
             ["Prescription is the source product flag, independent of walk-in customer status; cancelled/returned sales are excluded."], as_of),
        case("pharmacy_nonrx", "prescription_complement", f"Doanh thu mọi hàng không kê đơn trong tháng 6/{year} là bao nhiêu?", leaf(where=false),
             [("walkin_customer", leaf(where=walkin)), ("explicit_false_only", leaf(where=[{"field": "item", "op": "in", "value": [labels[1], labels[3]]}]))], req,
             ["The rule complement includes every product not marked prescription, including blank flags; customer walk-in is unrelated."], as_of),
        case("pharmacy_share", "prescription_revenue_denominator", f"Trong tháng 6/{year}, doanh thu hàng kê đơn chiếm bao nhiêu phần trăm doanh thu toàn quầy?", leaf(type="percent", where=true, compare={"kind": "share"}),
             [("drop_numerator", leaf(type="percent", compare={"kind": "share"})), ("prescription_denominator", leaf(type="percent", where=true, compare={"kind": "share", "denom_where": true}))], req,
             ["Prescription revenue is numerator; every counted sale contributes to the whole-shop denominator."], as_of),
        case("pharmacy_ingredient", "ingredient_combination", f"Tháng 6/{year}, các sản phẩm có đúng tổ hợp hoạt chất Sigma + Tau đạt doanh thu bao nhiêu?", leaf(where=[{"field": "ingredient", "value": "Sigma + Tau"}]),
             [("single_component", leaf(where=[{"field": "ingredient", "value": "Sigma"}])), ("all_nonprescription", leaf(where=false))],
             {"measures": ["revenue"], "fields": ["ingredient"], "capabilities": []}, ["The exact recorded combination is one attribute value, not a substring or component union."], as_of),
        case("ordered_payments", "ordered_payment_amounts", f"Tháng 6/{year}, ghi doanh thu chuyển khoản trước rồi doanh thu tiền mặt, mỗi loại một số.", pair,
             [("reverse_order", {"type": "list", "items": list(reversed(pair["items"]))}), ("duplicate_whole_shop", {"type": "list", "items": [leaf(), leaf()]})],
             {"measures": ["revenue"], "fields": ["payment_method"], "capabilities": []}, ["Exactly two scalar amounts in transfer-then-cash order; each child retains its own payment scope."], as_of),
        case("ordered_months", "ordered_month_amounts", f"Ghi doanh thu tháng 5/{year}, tháng 4/{year} và tháng 6/{year}, đúng thứ tự vừa nêu.", months,
             [("chronological_instead", {"type": "list", "items": [month_plan(4), month_plan(5), month_plan(6)]}),
              ("ranked_month_table", leaf(type="table", period={"kind": "range", "from": f"{year}-04-01", "to": f"{year}-06-30"}, by="month", pick={"output": "table"}))],
             {"measures": ["revenue"], "fields": [], "capabilities": []}, ["Three monthly scalar amounts follow the explicit nonchronological enumeration, not a winner or ranked table."], as_of),
    ]
    if val:
        cases = [cases[1], cases[5]]
        cases[0]["question"] = f"Tính tiền bán tháng sáu năm {year} của tất cả sản phẩm ngoài nhóm được đánh dấu kê đơn?"
        cases[1]["question"] = f"Ba khoản doanh thu cần theo thứ tự tháng 5 rồi tháng 4 rồi tháng 6 năm {year}, từng khoản là bao nhiêu?"
    specs = {
        "pharmacy_rx": {"type": "number", "measures": ["revenue"], "periods": [period], "where": [true], "mentions": ["kê đơn"]},
        "pharmacy_nonrx": {"type": "number", "measures": ["revenue"], "periods": [period], "where": [false], "mentions": ["kê đơn"]},
        "pharmacy_share": {"type": "percent", "measures": ["revenue"], "periods": [period], "where": [true], "compare": [{"kind": "share"}], "mentions": ["kê đơn", "toàn quầy"]},
        "pharmacy_ingredient": {"type": "number", "measures": ["revenue"], "periods": [period], "where": [[{"field": "ingredient", "value": "Sigma + Tau"}]], "mentions": ["Sigma + Tau"]},
        "ordered_payments": {"type": "list", "measures": ["revenue", "revenue"], "periods": [period, period], "where": [[{"field": "payment_method", "value": "transfer"}], [{"field": "payment_method", "value": "cash"}]], "ordered_mentions": ["chuyển khoản", "tiền mặt"]},
        "ordered_months": {"type": "list", "measures": ["revenue"] * 3, "periods": [{"kind": "month", "month": f"{year}-{m:02}"} for m in (5, 4, 6)], "ordered_mentions": ["tháng 5", "tháng 4", "tháng 6"]},
    }
    for row in cases:
        row["reference_scope"] = {"month": f"{year}-06", "months": [f"{year}-{m:02}" for m in (5, 4, 6)],
                                  "payments": ["transfer", "cash"], "ingredient": "Sigma + Tau"}
    cases = [seal_request(row, specs[row["id"]]) for row in cases]
    return {"id": f"synth_dispensary_{variant}", "tables": tables, "readme": readme,
            "calendar_start": f"{year}-01-01", "calendar_end": f"{year}-12-31", "cases": cases}


def make_worlds(variant="train"):
    return [repair_world(variant), dispensary_world(variant)]


def reference(case_id, tables, as_of_date, scope=None):
    if not scope:
        raise ValueError("independent authored source scope required")
    if case_id.startswith("repair_"):
        rows = [row for row in tables["Visits.csv"] if row["ordered_at"].startswith(scope["month"]) and row["ordered_at"] <= as_of_date]
        paying = [row for row in rows if not row["warranty"] and row["order_total"] > 0]
        staff = scope["staff"]
        selected = [row for row in paying if row["staff"] == staff]
        if case_id == "repair_job_money":
            selected = [row for row in selected if set(scope["jobs"]) <= {part.strip().casefold() for part in row["job"].split(";")}]
            value = number(sum(Decimal(row["order_total"]) for row in selected))
        elif case_id == "repair_commission":
            rate = Decimal(next(row["commission_pct"] for row in tables["Mechanics.csv"] if row["staff"] == staff))
            value = number(sum(Decimal(row["order_total"]) for row in selected) * rate / 100)
        elif case_id == "repair_workdays":
            selected = [row for row in rows if row["staff"] == staff]
            value = number(len({row["ordered_at"] for row in selected}))
        elif case_id == "repair_warranty_ratio":
            selected = [row for row in rows if row["warranty"]]
            value = percent(len(selected), len(paying))
        else:
            counts = Counter(row["plate"] for row in paying)
            value = {"type": "list", "answer": [len({row["plate"] for row in rows}), sum(n >= 2 for n in counts.values())]}
            selected = rows
        return value, {"tickets": sorted(row["order_id"] for row in selected), "paying_tickets": sorted(row["order_id"] for row in paying)}
    rows = [row for row in tables["Transactions.csv"] if row["status_raw"] == "hoàn thành" and row["ordered_at"] <= as_of_date]
    june = [row for row in rows if row["ordered_at"].startswith(scope["month"])]
    products = {row["item_id"]: row for row in tables["Formulations.csv"]}
    selected = june
    if case_id in {"pharmacy_rx", "pharmacy_share"}:
        selected = [row for row in june if products[row["item_id"]]["rx"] is True]
    elif case_id == "pharmacy_nonrx":
        selected = [row for row in june if products[row["item_id"]]["rx"] is not True]
    elif case_id == "pharmacy_ingredient":
        selected = [row for row in june if products[row["item_id"]]["ingredient"] == scope["ingredient"]]
    total = lambda group: sum(Decimal(row["amount"]) for row in group)
    if case_id == "pharmacy_share":
        value = percent(total(selected), total(june))
    elif case_id == "ordered_payments":
        value = {"type": "list", "answer": [number(total([row for row in june if row["payment_method"] == method]))["answer"] for method in scope["payments"]]}
    elif case_id == "ordered_months":
        selected = [row for row in rows if row["ordered_at"][:7] in scope["months"]]
        value = {"type": "list", "answer": [number(total([row for row in rows if row["ordered_at"].startswith(month)]))["answer"] for month in scope["months"]]}
    else:
        value = number(total(selected))
    return value, {"sale_orders": sorted(row["order_id"] for row in selected), "catalog_items": sorted({row["item_id"] for row in selected})}


def perturbations(case_id, tables, scope=None):
    if not scope:
        raise ValueError("independent authored source scope required")
    relevant, irrelevant = deepcopy(tables), deepcopy(tables)
    if case_id.startswith("repair_"):
        if case_id == "repair_commission":
            next(row for row in relevant["Mechanics.csv"] if row["staff"] == scope["staff"])["commission_pct"] += 6
        elif case_id in {"repair_workdays", "repair_warranty_ratio", "repair_vehicle_pair"}:
            row = deepcopy(min((row for row in relevant["Visits.csv"] if row["staff"] == scope["staff"] and row["ordered_at"].startswith(scope["month"])), key=lambda row: row["order_id"]))
            row.update(order_id=row["order_id"] + "NEW", ordered_at=row["ordered_at"][:5] + "06-10")
            if case_id == "repair_vehicle_pair":
                row.update(plate="66X8-99099", vehicle="Kestrel 66X8-99099", order_total=70000, warranty=False)
            else:
                row.update(order_total=0, warranty=True)
            relevant["Visits.csv"].append(row)
        else:
            next(row for row in relevant["Visits.csv"] if row["staff"] == scope["staff"] and row["ordered_at"].startswith(scope["month"]) and set(scope["jobs"]) <= {part.strip().casefold() for part in row["job"].split(";")})["order_total"] += 11000
        next(row for row in irrelevant["Visits.csv"] if row["ordered_at"][5:7] == "05")["order_total"] += 19000
    else:
        rows = relevant["Transactions.csv"]
        products = {row["item_id"]: row for row in tables["Formulations.csv"]}
        eligible = [row for row in rows if row["status_raw"] == "hoàn thành" and row["ordered_at"].startswith(scope["month"])]
        if case_id == "pharmacy_nonrx":
            eligible = [row for row in eligible if products[row["item_id"]]["rx"] is not True]
        elif case_id == "pharmacy_ingredient":
            eligible = [row for row in eligible if products[row["item_id"]]["ingredient"] == scope["ingredient"]]
        elif case_id == "ordered_months":
            eligible = [row for row in rows if row["ordered_at"].startswith(scope["months"][0])]
        elif case_id in {"pharmacy_rx", "pharmacy_share"}:
            eligible = [row for row in eligible if products[row["item_id"]]["rx"] is True]
        min(eligible, key=lambda row: row["order_id"])["amount"] += 17000
        next(row for row in irrelevant["Transactions.csv"] if row["ordered_at"][5:7] == "01")["amount"] += 23000
    return [{"id": "relevant", "expect": "change", "tables": relevant},
            {"id": "irrelevant", "expect": "same", "tables": irrelevant}]
