"""Invented 2046+ phone books; independent raw-row witnesses stay internal."""
from calendar import monthrange
from copy import deepcopy
from datetime import date
from decimal import Decimal, ROUND_HALF_UP


DEVICE_GROUPS = {"field": "item_group", "op": "in", "value": ["máy mới", "máy cũ"]}


def make_world(variant="train"):
    from research.goal096.teaching.build_teachers import seal_request

    if variant not in {"train", "validation"}:
        raise ValueError("phone variant must be train or validation")
    validation = variant == "validation"
    year, prefix = (2047, "PX") if validation else (2046, "QZ")
    brand, other = ("Zelvani", "Orrivex") if validation else ("Nivora", "Tessari")
    customer, second = ("Đào Mây Nghi", "Lâm Khê Vũ") if validation else ("Bích Lưu Nhi", "Trúc Duy Lam")
    accessory = "Dây chuyển Túc Vân" if validation else "Dây nối Quang Miên"
    scale = 3 if validation else 1
    oid = lambda suffix: prefix + suffix
    product = lambda suffix: prefix + "-" + suffix
    imei = lambda number: str((971000000000000 if validation else 963000000000000) + number)

    def sale(suffix, item, day, qty, amount, total, discount=0, serials="", status="hoàn thành", buyer=None, payment="cash"):
        return {"order_id": oid(suffix), "ordered_at": f"{year}-{day}", "item_id": product(item),
                "item_name": {"A": f"{brand} Vela 128GB", "B": f"{brand} Vela 256GB",
                              "C": f"{other} Dune 64GB", "X": accessory}[item],
                "qty": qty, "amount": amount * scale, "order_total": total * scale,
                "order_discount": discount * scale, "imei": serials, "status_raw": status,
                "customer_name": buyer or second, "payment_method": payment, "channel": "tại quầy"}

    sales = [
        sale("1", "A", "02-04", 2, 1460, 1450, 40, imei(1) + " / " + imei(2), buyer=customer),
        sale("1", "X", "02-04", 3, 90, 1450, 40, buyer=customer),
        sale("2", "B", "02-08", 1, 510, 420, 20, imei(3), buyer=customer, payment="transfer"),
        sale("3", "C", "02-14", 1, 830, 800, 30, imei(4)),
        sale("4", "X", "02-18", 2, 100, 95, 5),
        sale("R", "A", "02-20", 1, 770, 740, 30, imei(5), status="khách trả"),
        sale("C", "C", "02-21", 1, 999, 999, serials=imei(6), status="hủy"),
        sale("5", "A", "01-06", 1, 690, 650, 40, imei(7), buyer=customer, payment="debt"),
        sale("6", "C", "01-14", 1, 460, 420, 40, imei(8), payment="debt"),
        sale("9", "X", "04-08", 2, 126, 126),
    ]
    catalogue = [{"item_id": product(key), "item_name": label, "item_group": group,
                  "brand": maker, "model_line": model}
                 for key, label, group, maker, model in [
                     ("A", f"{brand} Vela 128GB", "máy mới", brand, f"{brand} Vela"),
                     ("B", f"{brand} Vela 256GB", "máy cũ", brand, f"{brand} Vela"),
                     ("C", f"{other} Dune 64GB", "máy mới", other, f"{other} Dune"),
                     ("X", accessory, "phụ kiện", "", ""),
                 ]]
    tables = {
        "Sales.csv": sales,
        "Catalogue.csv": catalogue,
        "Tradeins.csv": [{"order_id": oid("1"), "tradein": 60 * scale, "incoming_imei": imei(21)},
                         {"order_id": oid("2"), "tradein": 70 * scale, "incoming_imei": imei(22)}],
        "Contracts.csv": [{"order_id": oid("5"), "upfront": 50 * scale, "term_count": 4,
                           "monthly_amount": 150 * scale, "due_day": 12},
                          {"order_id": oid("6"), "upfront": 60 * scale, "term_count": 3,
                           "monthly_amount": 120 * scale, "due_day": 12}],
        "Receipts.csv": [{"order_id": oid("5"), "payment_id": oid("-PAY1"),
                          "instalment_paid_at": f"{year}-02-10", "instalment_pay_amount": 40 * scale},
                         {"order_id": oid("5"), "payment_id": oid("-PAY1"),
                          "instalment_paid_at": f"{year}-02-10", "instalment_pay_amount": 40 * scale},
                         {"order_id": oid("6"), "payment_id": oid("-PAY2"),
                          "instalment_paid_at": f"{year}-02-18", "instalment_pay_amount": 30 * scale},
                         {"order_id": oid("5"), "payment_id": oid("-PAY3"),
                          "instalment_paid_at": f"{year}-03-15", "instalment_pay_amount": 50 * scale}],
    }
    descriptions = {
        "order_id": "mã đơn", "ordered_at": "ngày bán", "item_id": "mã hàng", "item_name": "tên hàng",
        "qty": "số lượng", "amount": "thành tiền sau giảm", "order_discount": "tiền bớt cho cả đơn",
        "order_total": "số tiền khách trả cho cả đơn đã trừ bớt và thu máy cũ", "imei": "IMEI của máy bán",
        "status_raw": "trạng thái đơn", "customer_name": "tên khách", "payment_method": "hình thức thanh toán",
        "channel": "kênh bán", "item_group": "nhóm hàng", "brand": "hãng", "model_line": "dòng máy",
        "tradein": "tiền thu máy cũ của khách trừ vào tiền đơn trống không thu máy",
        "incoming_imei": "IMEI máy cũ thu vào", "upfront": "tiền trả trước", "term_count": "số kỳ góp",
        "monthly_amount": "tiền góp mỗi kỳ", "due_day": "ngày đến hạn mỗi tháng",
        "payment_id": "mã phiếu thu", "instalment_paid_at": "ngày trả góp",
        "instalment_pay_amount": "số tiền góp lần đó",
    }
    readme = "# Sổ điện thoại hư cấu " + prefix + "\n\n" + "\n\n".join(
        f"## Cột trong `{filename}`\n" + "\n".join(f"- **{column}**: {descriptions[column]}" for column in rows[0])
        for filename, rows in tables.items())
    readme += (f"\n\n## Quy ước\n- Dữ liệu có từ 01/01/{year} đến hết 30/04/{year}.\n"
               "- Các dòng Sales.csv có cùng order_id là một đơn; order_total và order_discount lặp lại ở các dòng của đơn.\n"
               "- Thành tiền là tiền hàng trước khoản bớt ở cấp đơn và trước tiền thu máy cũ.\n"
               "- order_total là tiền hàng trừ order_discount và tổng tradein liên kết, bao gồm phần chưa thanh toán.\n"
               "- IMEI để trống ở phụ kiện; nhiều IMEI máy bán ngăn bằng dấu / có khoảng trắng hai bên.\n"
               "- Thu máy cũ: Tradeins.csv liên kết với Sales.csv bằng order_id; incoming_imei là máy nhận vào, không phải máy bán.\n"
               "- Contracts.csv ghi trả trước, số kỳ, tiền mỗi kỳ và ngày đến hạn; kỳ đầu ở tháng sau ngày bán.\n"
               "- Receipts.csv là các lần thu góp thực tế; cùng payment_id lặp lại là cùng một phiếu thu.\n"
               "- cash là tiền mặt, transfer là chuyển khoản, debt là ghi nợ.\n")
    period, cutoff = {"kind": "month", "month": f"{year}-02"}, f"{year}-03-12"
    until = {"kind": "until", "date": cutoff}
    customer_filter = [{"field": "customer", "value": customer}]
    brand_filter = {"field": "brand", "value": brand}

    def amount(measure, **extra):
        return {"type": "number", "measure": measure, "period": deepcopy(period), **extra}

    def balance(measure, **extra):
        return amount(measure, period=deepcopy(until), **extra)

    def case(family, question, plan, mutants, measures, fields, capabilities, semantics):
        scope = {"sale_month": f"{year}-02", "output_type": "number", "source_entities": {
            "payable_order_id": oid("1"), "tradein_order_id": oid("1"), "tradein_incoming_imei": imei(21),
            "additional_tradein_order_id": oid("3"), "additional_tradein_incoming_imei": imei(23),
            "brand_item_id": product("B"), "replacement_item_id": product("C"), "revenue_order_id": oid("3"),
            "instalment_receipt_id": oid("-PAY1"), "future_accessory_order_id": oid("9")}}
        if family in {"tradein_order_share", "device_brand_share"}:
            scope["output_type"] = "percent"
        if family == "device_brand_share":
            scope["brand"] = brand
        if family == "instalments_left":
            scope["customer_name"] = customer
        for entity in (scope.get("brand"), scope.get("customer_name")):
            if entity is not None and entity not in question:
                raise ValueError("reference identity must occur literally in the authored question")
        if family == "instalment_boundary":
            scope.update(output_type="list", ordered_outputs=["instalments_due", "instalments_overdue"],
                         due_date_inclusive=True, overdue_date_strict=True)
        result = {"id": f"phone_{variant}__{family}", "family": family, "question": question,
                  "as_of_date": cutoff, "plan": plan,
                  "mutants": [{"id": name, "plan": value} for name, value in mutants],
                  "requirements": {"measures": measures, "fields": fields, "capabilities": capabilities},
                  "semantics": semantics, "reference_scope": scope}
        requested_measures = {"tradein_order_share": ["order_count"], "device_brand_share": ["qty"],
                              "instalment_boundary": ["instalments_due", "instalments_overdue"]}.get(family, [family])
        spec = {"type": scope["output_type"], "measures": requested_measures,
                "periods": [deepcopy(until if family in {"instalments_left", "instalment_boundary"} else period)
                            for _ in requested_measures],
                "where": [[] for _ in requested_measures],
                "mentions": [scope[key] for key in ("brand", "customer_name") if key in scope]}
        if family == "tradein_order_share":
            spec.update(where=[[{"field": "tradein", "value": True}]], compare=[{"kind": "share"}])
        elif family == "device_brand_share":
            spec.update(where=[[deepcopy(DEVICE_GROUPS), {"field": "brand", "value": scope["brand"]}]],
                        compare=[{"kind": "share", "denom_where": [deepcopy(DEVICE_GROUPS)]}])
        elif family == "avg_unit_revenue":
            spec["where"] = [[deepcopy(DEVICE_GROUPS)]]
        elif family == "instalments_left":
            spec["where"] = [[{"field": "customer", "value": scope["customer_name"]}]]
        elif family == "instalment_boundary":
            spec["ordered_mentions"] = ["đến hạn", "quá hạn"]
        return seal_request(result, spec)

    share = amount("order_count", type="percent", where=[{"field": "tradein", "value": True}], compare={"kind": "share"})
    device_share = amount("qty", type="percent", where=[deepcopy(DEVICE_GROUPS), brand_filter],
                          compare={"kind": "share", "denom_where": [deepcopy(DEVICE_GROUPS)]})
    boundary = {"type": "list", "items": [balance("instalments_due"), balance("instalments_overdue")]}
    cases = [
        case("customer_pays", f"Tháng 2/{year}, khách phải trả tổng cộng bao nhiêu tiền, sau khi trừ bớt và tiền máy cũ thu lại?",
             amount("customer_pays"), [("goods_money", amount("revenue")),
                                       ("one_customer", amount("customer_pays", where=customer_filter))],
             ["customer_pays"], [], ["devices"],
             ["Count each completed order payable once despite repeated line headers.",
              "Payable includes unpaid money after order discounts and linked trade-in credits."]),
        case("tradein_total", (f"Tháng 2/{year}, tiền thu lại máy cũ của khách cộng lại là bao nhiêu tiền?" if validation else
                               f"Trong tháng 2/{year}, tổng các khoản tiền thu mua máy cũ của khách là bao nhiêu?"),
             amount("tradein_total"), [("used_goods_sales", amount("revenue", where=[{"field": "item_group", "value": "máy cũ"}])),
                                       ("one_customer", amount("tradein_total", where=[{"field": "customer", "value": second}]))],
             ["tradein_total"], ["tradein"], ["devices", "tradeins"],
             ["Sum incoming trade-in credits linked to counted sale orders in the requested month.",
              "Incoming device identities and sold used-device categories describe different populations."]),
        case("tradein_order_share", f"Tháng 2/{year}, hóa đơn có thu máy cũ của khách chiếm bao nhiêu phần trăm trên tổng số hóa đơn?",
             share, [("used_goods_orders", amount("order_count", type="percent", where=[{"field": "item_group", "value": "máy cũ"}], compare={"kind": "share"})),
                     ("restricted_denominator", {**share, "compare": {"kind": "share", "denom_where": [{"field": "tradein", "value": True}]}})],
             ["order_count", "tradein_total"], ["tradein"], ["devices", "tradeins"],
             ["Numerator counts distinct counted orders with a positive linked trade-in credit.",
              "Denominator includes all counted orders, including accessory-only orders."]),
        case("device_brand_share", f"Máy {brand} chiếm bao nhiêu phần trăm tổng số máy bán ra trong tháng 2/{year}?",
             device_share, [("accessory_denominator", amount("qty", type="percent", where=[brand_filter], compare={"kind": "share"})),
                            ("order_grain", {**device_share, "measure": "order_count"})],
             ["qty"], ["item_group", "brand"], ["devices"],
             ["Count sold device quantity, including multiple serialized devices in one line.",
              "Both numerator and denominator exclude accessories, returned sales and cancelled sales."]),
        case("avg_unit_revenue", f"Không kể phụ kiện, trung bình một máy bán được bao nhiêu tiền trong tháng 2/{year}?",
             amount("avg_unit_revenue", where=[deepcopy(DEVICE_GROUPS)]),
             [("per_order", amount("avg_order_value", where=[deepcopy(DEVICE_GROUPS)])),
              ("one_brand", amount("avg_unit_revenue", where=[deepcopy(DEVICE_GROUPS), brand_filter]))],
             ["avg_unit_revenue"], ["item_group"], ["devices"],
             ["Divide device sale-line money by sold device quantity, with accessories excluded from both.",
              "Use sale money before order discount and trade-in deduction, then round money half up."]),
        case("instalments_left", f"Đến 12/03/{year}, khách {customer} còn bao nhiêu tiền gốc trả góp chưa thanh toán?",
             balance("instalments_left", where=customer_filter),
             [("only_due_money", balance("instalments_due", where=customer_filter)),
              ("all_customers", balance("instalments_left"))],
             ["instalments_left"], ["customer"], ["obligations", "instalment_schedules", "instalment_payments"],
             ["Remaining principal equals contract payable minus upfront minus unique receipts through the cutoff.",
              "Include future scheduled principal but exclude future receipts and other customers."]),
        case("instalment_boundary", (f"Chốt sổ ngày 12/03/{year}: báo lần lượt tiền góp đến hạn còn thiếu rồi tiền góp đã quá hạn còn thiếu." if validation else
                                     f"Tại ngày 12/03/{year}, hãy ghi theo thứ tự: tiền góp đến hạn chưa trả; tiền góp quá hạn chưa trả."),
             boundary, [("swapped_requested_order", {"type": "list", "items": list(reversed(boundary["items"]))}),
                        ("due_twice", {"type": "list", "items": [balance("instalments_due"), balance("instalments_due")]})],
             ["instalments_due", "instalments_overdue"], [], ["obligations", "instalment_schedules", "instalment_payments"],
             ["Return the due-money result first and the overdue-money result second.",
              "Due includes installments dated exactly at cutoff; overdue uses dates strictly before cutoff.",
              "Subtract unique actual repayments through cutoff from each eligible contract, flooring at zero."]),
    ]
    if validation:
        cases = [c for c in cases if c["family"] in {"tradein_total", "instalment_boundary"}]
    return {"id": "fictional_phone_" + variant, "tables": tables, "readme": readme,
            "calendar_start": f"{year}-01-01", "calendar_end": f"{year}-04-30", "cases": cases}


def _number(value, kind="number"):
    rounded = value.quantize(Decimal("0.01") if kind == "percent" else Decimal("1"), rounding=ROUND_HALF_UP)
    return {"type": kind, "answer": int(rounded) if rounded == rounded.to_integral_value() else float(rounded)}


def _family(case_id):
    return case_id.split("__", 1)[1]


def reference(case_id, tables, as_of_date, scope=None):
    """Calculate from raw business identities, without calling the plan engine."""
    if not scope:
        raise ValueError("phone reference requires an explicit authored reference_scope")
    family, cutoff = _family(case_id), date.fromisoformat(as_of_date)
    sales, catalogue = tables["Sales.csv"], {r["item_id"]: r for r in tables["Catalogue.csv"]}
    sale_identity = lambda row: "Sales.csv:" + row["order_id"] + ":" + row["item_id"]
    selected = sorted((r for r in sales if r["ordered_at"][:7] == scope["sale_month"]
                       and date.fromisoformat(r["ordered_at"]) <= cutoff and r["status_raw"] == "hoàn thành"),
                      key=sale_identity)
    witnesses = {"sale_lines": [sale_identity(r) for r in selected]}
    orders = {r["order_id"]: r for r in selected}
    decimal = lambda value: Decimal(str(value))
    if family == "customer_pays":
        witnesses["orders"] = sorted(orders)
        return _number(sum((decimal(r["order_total"]) for r in orders.values()), Decimal(0))), witnesses
    if family in {"tradein_total", "tradein_order_share"}:
        credits = sorted((r for r in tables["Tradeins.csv"] if r["order_id"] in orders),
                         key=lambda r: (r["order_id"], r["incoming_imei"]))
        witnesses["tradeins"] = ["Tradeins.csv:" + r["order_id"] + ":" + r["incoming_imei"] for r in credits]
        if family == "tradein_total":
            return _number(sum((decimal(r["tradein"]) for r in credits), Decimal(0))), witnesses
        incoming = {r["order_id"] for r in credits if decimal(r["tradein"]) > 0}
        witnesses.update(numerator_orders=sorted(incoming), denominator_orders=sorted(orders))
        return _number(Decimal(len(incoming)) * 100 / Decimal(len(orders)), "percent"), witnesses
    if family in {"device_brand_share", "avg_unit_revenue"}:
        devices = [r for r in selected if catalogue[r["item_id"]]["item_group"] in {"máy mới", "máy cũ"}]
        quantity = sum((decimal(r["qty"]) for r in devices), Decimal(0))
        witnesses["sale_lines"] = [sale_identity(r) for r in devices]
        witnesses["sold_imeis"] = sorted(x.strip() for r in devices for x in r["imei"].split(" / "))
        if family == "avg_unit_revenue":
            revenue = sum((decimal(r["amount"]) for r in devices), Decimal(0))
            return _number(revenue / quantity), witnesses
        numerator = [r for r in devices if catalogue[r["item_id"]]["brand"] == scope["brand"]]
        witnesses["numerator_lines"] = [sale_identity(r) for r in numerator]
        return _number(sum((decimal(r["qty"]) for r in numerator), Decimal(0)) * 100 / quantity, "percent"), witnesses
    if family not in {"instalments_left", "instalment_boundary"}:
        raise ValueError("unknown phone teaching family: " + family)
    raw_orders = {r["order_id"]: r for r in sales}
    receipts = {}
    for receipt in tables["Receipts.csv"]:
        key = receipt["payment_id"]
        if key in receipts and receipts[key] != receipt:
            raise ValueError("conflicting receipt identity")
        receipts[key] = receipt
    remaining, due, overdue = Decimal(0), Decimal(0), Decimal(0)
    witnesses = {"sale_lines": [], "contracts": [], "receipts": [], "due_entries": [], "overdue_entries": []}
    for contract in sorted(tables["Contracts.csv"], key=lambda r: r["order_id"]):
        order = raw_orders[contract["order_id"]]
        origin = date.fromisoformat(order["ordered_at"])
        if origin > cutoff or order["status_raw"] == "hủy" or order["payment_method"] != "debt":
            continue
        if family == "instalments_left" and order["customer_name"] != scope["customer_name"]:
            continue
        witnesses["contracts"].append("Contracts.csv:" + contract["order_id"])
        witnesses["sale_lines"].extend(sorted(sale_identity(r) for r in sales if r["order_id"] == order["order_id"]))
        paid = Decimal(0)
        for receipt in sorted(receipts.values(), key=lambda r: r["payment_id"]):
            if receipt["order_id"] == order["order_id"] and date.fromisoformat(receipt["instalment_paid_at"]) <= cutoff:
                paid += decimal(receipt["instalment_pay_amount"])
                witnesses["receipts"].append(receipt["payment_id"])
        principal = decimal(order["order_total"]) - decimal(contract["upfront"])
        assert principal == decimal(contract["monthly_amount"]) * contract["term_count"]
        matured, past = Decimal(0), Decimal(0)
        for term in range(1, contract["term_count"] + 1):
            year, month = divmod(origin.year * 12 + origin.month - 1 + term, 12)
            due_date = date(year, month + 1, min(contract["due_day"], monthrange(year, month + 1)[1]))
            identity = order["order_id"] + ":" + str(term)
            if due_date <= cutoff:
                matured += decimal(contract["monthly_amount"])
                witnesses["due_entries"].append(identity)
            if due_date < cutoff:
                past += decimal(contract["monthly_amount"])
                witnesses["overdue_entries"].append(identity)
        remaining += max(principal - paid, Decimal(0))
        due += max(matured - paid, Decimal(0))
        overdue += max(past - paid, Decimal(0))
    if family == "instalments_left":
        return _number(remaining), witnesses
    return {"type": "list", "answer": [_number(due)["answer"], _number(overdue)["answer"]]}, witnesses


def perturbations(case_id, tables, scope=None):
    if not scope:
        raise ValueError("phone perturbations require an explicit authored reference_scope")
    family = _family(case_id)
    relevant, irrelevant = deepcopy(tables), deepcopy(tables)
    entities = scope["source_entities"]

    def adjust_order(source, order_id, column, delta):
        for row in source["Sales.csv"]:
            if row["order_id"] == order_id:
                row[column] += delta

    if family == "customer_pays":
        order_id = entities["payable_order_id"]
        adjust_order(relevant, order_id, "order_total", 7)
        adjust_order(relevant, order_id, "order_discount", -7)
    elif family == "tradein_total":
        credit = next(r for r in relevant["Tradeins.csv"] if r["order_id"] == entities["tradein_order_id"]
                      and r["incoming_imei"] == entities["tradein_incoming_imei"])
        credit["tradein"] += 11
        adjust_order(relevant, credit["order_id"], "order_total", -11)
    elif family == "tradein_order_share":
        order_id = entities["additional_tradein_order_id"]
        relevant["Tradeins.csv"].append({"order_id": order_id, "tradein": 17,
                                        "incoming_imei": entities["additional_tradein_incoming_imei"]})
        adjust_order(relevant, order_id, "order_total", -17)
    elif family == "device_brand_share":
        changed = next(r for r in relevant["Catalogue.csv"] if r["item_id"] == entities["brand_item_id"])
        replacement = next(r for r in relevant["Catalogue.csv"] if r["item_id"] == entities["replacement_item_id"])
        changed.update(brand=replacement["brand"], model_line=replacement["model_line"],
                       item_name=replacement["model_line"] + " 256GB")
        for row in relevant["Sales.csv"]:
            if row["item_id"] == changed["item_id"]:
                row["item_name"] = changed["item_name"]
    elif family == "avg_unit_revenue":
        sale = next(r for r in relevant["Sales.csv"] if r["order_id"] == entities["revenue_order_id"])
        sale["amount"] += 40
        adjust_order(relevant, sale["order_id"], "order_total", 40)
    elif family in {"instalments_left", "instalment_boundary"}:
        receipt_id = entities["instalment_receipt_id"]
        for row in relevant["Receipts.csv"]:
            if row["payment_id"] == receipt_id:
                row["instalment_pay_amount"] += 20
    else:
        raise ValueError("unknown phone teaching family: " + family)
    future = next(r for r in irrelevant["Sales.csv"] if r["order_id"] == entities["future_accessory_order_id"])
    future["amount"] += 19
    adjust_order(irrelevant, future["order_id"], "order_total", 19)
    return [{"id": "relevant_business_change", "expect": "change", "tables": relevant},
            {"id": "future_accessory_money", "expect": "same", "tables": irrelevant}]
