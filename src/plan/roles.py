"""Column roles: dictionaries mapping README descriptions / column names to canonical roles, and the resolver."""
import re

from src.agent.source_names import resolve_sources

from src.evaluator import normalize_string
from src.normalizer.vn_text import strip_accents

ROLES = {
    # order level
    "order_id": "order / bill code", "line_no": "line sequence number inside an order or import",
    "ordered_at": "date or datetime of ordering", "order_time": "time of day only; combined with ordered_at",
    "status_raw": "order status as written in the file", "customer_id": "customer code (empty = walk-in in shops with codes)",
    "customer_name": "customer name", "customer_group": "customer group", "channel": "sales channel",
    "payment_method": "payment method", "staff": "selling staff", "order_gross": "order goods total before order-level discount",
    "order_discount": "order-level discount", "order_total": "what the customer must pay for the whole order, after order discount, incl. delivery fee",
    "paid": "amount the customer paid on the order", "debt_left": "amount still owed on the order",
    "debt_days": "days of credit allowed", "due_date": "date the debt must be settled", "table": "table / room",
    "area": "area of the table", "guests": "number of guests",
    # line level
    "item_id": "item code", "item_name": "item name", "item_group": "item group", "unit": "unit of the line",
    "qty": "quantity in the line unit", "qty_base": "quantity converted to the base unit", "base_unit": "smallest counting unit",
    "unit_price": "price of one line unit", "line_discount": "line discount", "amount": "line total after line discount",
    "cost": "cost of one sale unit, as written on the sale line or catalog",
    # catalog
    "big_unit": "larger unit", "factor": "base units in one big unit", "price": "current sale price in catalog",
    "stock": "stock in base unit at end of data", "rx": "prescription-only flag of a drug (kê đơn)",
    "ingredient": "active ingredient(s) of a drug, several joined by ' + '",
    # imports
    "import_id": "import slip code", "supplier_id": "supplier code", "supplier_name": "supplier name",
    "import_total": "total of the whole import slip", "import_status": "import slip status", "import_unit": "unit of the import line",
    "import_price": "price of one import unit", "import_amount": "total of the import line", "imported_at": "import date (generic `date` in imports)",
    # price history / delivery / payments / misc
    "price_from": "date a new price starts", "new_price": "price from that date", "old_price": "price before the change",
    "delivery_date": "delivery date", "delivery_batch": "delivery batch number", "plate": "vehicle plate", "driver": "driver",
    "payment_id": "payment receipt code", "paid_at": "time of payment", "pay_amount": "amount of one payment",
    "phone": "phone number", "address": "address", "created_at": "creation time in the software", "note": "free-text note",
    "empty": "column declared empty",
    "expense_amount": "money spent in one line of an expense book", "expense_date": "date of an expense", "expense_group": "category of an expense",
    "customer_type": "kind of customer (individual / company), not the customer group",
    "refund_amount": "money handed back to a customer for returned goods (not a payment of the order)",
    "creator": "name of the user who created the row (never a date)", "ledger_at": "time of a stock-ledger row", "branch_id": "branch code", "staff_id": "staff code (staff = the staff name)",
    "shift_name": "work shift", "shift_cash": "cash taken in a shift", "shift_net": "net cash of a shift",
    "lot_id": "lot / batch code of a drug", "expiry": "expiry date of a lot",
    "ship_fee": "delivery fee of the order (order level)", "active": "item still sold (True/False)",
    "returned_qty": "quantity the customer gave back on a sale-lot row", "alias_names": "other names of an item, comma separated",
    "child_name": "name of the child of a member", "points": "loyalty points left", "promo_name": "name of a promotion",
    "promo_items": "items a promotion applies to", "promo_from": "first day of a promotion", "promo_to": "last day of a promotion",
    "size": "catalogue size / number of a product (Số / Size), blank = none", "brand": "catalogue brand of a product",
    "model_line": "recorded device model line",
    "upfront": "initial payment at purchase, not later repayment", "initial_debt": "original debt principal, not a current remaining snapshot",
    "term_count": "number of instalment periods", "monthly_amount": "contract amount due each period", "due_day": "monthly due day",
    "first_due_date": "first instalment due date", "instalment_paid_at": "date of one instalment repayment",
    "instalment_pay_amount": "amount of one instalment repayment",
    "registered_at": "date a customer registered as a member",
    "vehicle": "vehicle model and plate written in one cell", "job": "jobs done on a repair ticket, several in one cell",
    "commission_pct": "commission percent of a mechanic", "tradein": "money taken for the customer's old phone, deducted from the order (blank = none)",
    # generic, resolved by table kind
    "name": "generic name (item / customer by table kind)", "date": "generic date (by table kind)",
    "discount": "generic discount (line / order by table kind)", "status": "generic status (order / import by table kind)",
}

ROLES.update({"imei":"sold device IMEI", "incoming_imei":"incoming trade-in IMEI", "warranty_received_at":"warranty receipt date",
              "warranty":"explicit repair warranty flag", "model":"vehicle model", "staff_aliases":"declared staff aliases",
              "expense_month":"expense calendar month", "returned_at":"physical return date",
              "extra_kind":"invoice adjustment kind", "voucher_amount":"order voucher amount", "points_amount":"order points discount"})

# normalized README description -> role
DESC_ROLES = {
    "tiền trả trước": "upfront", "nợ ban đầu": "initial_debt", "số kỳ góp": "term_count",
    "tiền góp mỗi kỳ": "monthly_amount", "ngày đến hạn mỗi tháng": "due_day",
    "ngày trả góp": "instalment_paid_at", "số tiền góp lần đó": "instalment_pay_amount", "dòng máy": "model_line",
    "biển số xe": "plate", "bàn": "table", "còn nợ": "debt_left", "cột trống không có dữ liệu": "empty", "ghi chú": "note",
    "giá bán hiện tại": "price", "giá bán áp dụng từ ngày đó đơn vị cơ bản": "new_price",
    "giá nhập một đơn vị theo đơn vị nhập của dòng": "import_price", "giá trước lần đổi trống ở dòng đầu mỗi mặt hàng": "old_price",
    "giá vốn": "cost", "giảm giá": "discount", "giờ đặt đơn dòng trả hàng lúc trả": "order_time", "hình thức thanh toán": "payment_method",
    "hình thức thanh toán của đơn cash tiền mặt transfer chuyển khoản ewallet ví điện tử cod giao hàng thu tiền debt ghi nợ": "payment_method",
    "hạn thanh toán": "due_date", "hệ số số đơn vị cơ bản trong 1 đơn vị lớn": "factor", "khu vực của bàn": "area",
    "kênh bán": "channel", "mã hàng": "item_id", "mã khách": "customer_id", "mã khách trống nếu khách lẻ": "customer_id",
    "mã nhà cung cấp": "supplier_id", "mã nhân viên bán": "staff", "mã phiếu nhập": "import_id", "mã phiếu thu": "payment_id",
    "mã đơn": "order_id", "ngày bán": "ordered_at", "ngày bắt đầu áp dụng giá": "price_from", "ngày giao": "delivery_date",
    "ngày nhập": "date", "ngày tạo khách trên phần mềm": "created_at", "ngày tạo mặt hàng trên phần mềm": "created_at",
    "nhà cung cấp": "supplier_name", "nhóm hàng": "item_group", "nhóm khách": "customer_group",
    "số khách còn nợ của đơn đơn huỷ 0": "debt_left", "số khách của đơn": "guests",
    "số khách phải trả cho cả đơn đã tính giảm giá của đơn và phí giao": "order_total",
    "số lượng": "qty", "số lượng nhập": "qty", "số lượng đã đổi ra đơn vị cơ bản": "qty_base", "số ngày được nợ": "debt_days",
    "số thứ tự dòng trong phiếu nhập": "line_no", "số thứ tự dòng trong đơn": "line_no", "số tiền": "pay_amount",
    "số điện thoại": "phone", "thành tiền sau giảm": "amount", "thời điểm thu": "paid_at", "thời điểm đặt đơn ngày giờ": "ordered_at",
    "tiền hàng của đơn cộng thành tiền các mặt hàng trước giảm giá của đơn chưa gồm phí giao": "order_gross",
    "tiền nhập của cả dòng": "import_amount", "trạng thái phiếu nhập": "import_status", "trạng thái đơn": "status_raw",
    "tài xế": "driver", "tên": "name", "tên hàng": "item_name", "tên hàng file chỉ có mặt hàng có đơn vị lớn": "item_name",
    "tên khách khách lẻ nếu không lưu": "customer_name", "tồn kho đơn vị cơ bản": "stock",
    "tổng tiền hàng của đơn cộng thành tiền các dòng trước giảm giá của đơn": "order_gross",
    "tổng tiền phiếu nhập": "import_total", "tổng tiền đơn": "order_total", "đã thanh toán": "paid", "đơn giá": "unit_price",
    "đơn vị cơ bản": "base_unit", "đơn vị lớn thùng hộp tấn": "big_unit", "đơn vị nhập": "import_unit", "đơn vị tính": "unit",
    "địa chỉ": "address", "đợt giao 1 2 3": "delivery_batch",
    "hãng": "brand", "số của sữa theo tuổi hoặc size bỉm núm ti trống nếu không có": "size",
    "ngày đăng ký thành viên chỉ hoá đơn từ ngày này mới tích dùng điểm": "registered_at",
    "ngày sửa": "ordered_at", "dòng xe và biển số ghi chung một ô": "vehicle",
    "các việc đã làm cho xe nhiều việc ghi chung một ô": "job", "thợ làm phiếu ghi tên gọi": "staff", "tổng tiền cả phiếu": "order_total",
    "họ tên thợ": "staff", "ngày vào làm": "created_at",
    "phần trăm hoa hồng của thợ tính trên tổng tiền các phiếu thợ làm trong tháng": "commission_pct",
    "tiền thu máy cũ của khách trừ vào tiền đơn trống không thu máy": "tradein",
    "số tiền khách trả cho cả đơn đã trừ bớt và thu máy cũ": "order_total",
}

# descriptions that vary in wording but name one role; checked after the exact table
DESC_PATTERNS = [
    (re.compile(r"^tiền trả trước\b|^số tiền trả trước\b"), "upfront"),
    (re.compile(r"^(?:số tiền )?nợ ban đầu\b|^nợ gốc ban đầu\b"), "initial_debt"),
    (re.compile(r"^số (?:kỳ|tháng) (?:trả )?góp\b"), "term_count"),
    (re.compile(r"^(?:số )?tiền góp (?:mỗi|một) kỳ\b|^tiền góp hàng tháng\b"), "monthly_amount"),
    (re.compile(r"^ngày (?:đến hạn|phải góp) (?:mỗi|hàng) tháng\b"), "due_day"),
    (re.compile(r"^ngày (?:góp|đến hạn) (?:kỳ )?đầu\b"), "first_due_date"),
    (re.compile(r"^ngày (?:trả|thu) góp\b"), "instalment_paid_at"),
    (re.compile(r"^(?:số )?tiền góp lần\b|^(?:số )?tiền (?:trả|thu) góp\b"), "instalment_pay_amount"),
    (re.compile(r"^dòng máy\b"), "model_line"),
    (re.compile(r"^số tiền khách trả cho cả đơn\b"), "order_total"),
    (re.compile(r"^tổng tiền của cả phiếu\b"), "order_total"),
    (re.compile(r"^khách đã trả cho cả đơn\b"), "paid"),
    (re.compile(r"^khách còn nợ của cả đơn\b"), "debt_left"),
    (re.compile(r"^khách cần trả cho cả đơn\b"), "order_total"),
    (re.compile(r"^tiền giảm của cả dòng\b"), "line_discount"),
    (re.compile(r"^tổng tiền hàng của cả đơn\b"), "order_gross"),
    (re.compile(r"^giảm giá của cả đơn\b|^tiền bớt cho cả đơn\b"), "order_discount"),
    (re.compile(r"^phí giao hàng\b"), "ship_fee"),
    (re.compile(r"^còn kinh doanh\b"), "active"),
    (re.compile(r"^thành tiền của dòng\b"), "amount"),
    (re.compile(r"^đơn giá\b"), "unit_price"),
    (re.compile(r"^tên khách\b"), "customer_name"),
    (re.compile(r"^hàng bán\b"), "item_name"),
    (re.compile(r"^số (?:hoá|hóa) đơn\b"), "order_id"),
    (re.compile(r"^số lượng khách trả lại\b"), "returned_qty"),
    (re.compile(r"^số lượng (?:nhập|bán lấy từ lô)\b|^số lượng \(?trống"), "qty"),
    (re.compile(r"^số lô\b|^mã lô\b"), "lot_id"),
    (re.compile(r"^hạn sử dụng\b|^hạn dùng\b"), "expiry"),
    (re.compile(r"^hoạt chất\b"), "ingredient"),
    (re.compile(r"^thuốc kê đơn\b"), "rx"),
    (re.compile(r"^hệ số[: ].*đơn vị lớn\b|^quy đổi đơn vị lớn\b"), "factor"),
    (re.compile(r"^tên gọi khác\b"), "alias_names"),
    (re.compile(r"^tên bé\b|^tên ở nhà của bé\b"), "child_name"),
    (re.compile(r"^điểm còn\b"), "points"),
    (re.compile(r"^tên chương trình\b"), "promo_name"),
    (re.compile(r"^hàng áp dụng\b"), "promo_items"),
    (re.compile(r"^từ ngày\b"), "promo_from"),
    (re.compile(r"^đến ngày\b"), "promo_to"),
    (re.compile(r"^tên hàng\b"), "item_name"),
    (re.compile(r"^ngày bán\b"), "ordered_at"),
    (re.compile(r"^kênh bán\b"), "channel"),
    (re.compile(r"^số thứ tự (?:đơn|hoá đơn|hóa đơn|phiếu)\b"), "order_id"),
    (re.compile(r"^ghi chú\b"), "note"),
    (re.compile(r"^ngày (?:nhận|tiếp nhận).*bảo hành|^ngày nhận$"), "warranty_received_at"),
    (re.compile(r"^imei.*(?:thu|đổi|khách đưa)|^imei máy cũ nhận"), "incoming_imei"),
    (re.compile(r"^ngày (?:khách )?trả lại"), "returned_at"),
    (re.compile(r"^tháng (?:chi phí|chi)"), "expense_month"),
    (re.compile(r"^cờ bảo hành|^phiếu bảo hành"), "warranty"),
    (re.compile(r"\bimei\b|\bserial\b"), "imei"),
]

# `## Quy ước` definitions ("**col** là <desc>") whose wording differs from the column-section one
CONV_ROLES = {
    "tồn cuối ngày cuối có dữ liệu theo đơn vị cơ bản": "stock",
    "số tiền khách trả cho cả đơn không phải của dòng đã bớt và đã trừ tiền thu máy cũ": "order_total",
    "số tiền trả lần đó": "pay_amount",
    "số khách phải trả cho cả đơn": "order_total",
    "giá vốn một đơn vị bán": "cost",
    "số khách còn nợ của đơn tính đến hết ngày cuối dữ liệu": "debt_left",
    "tổng tiền của cả phiếu nhập": "import_total",
    "ngày khách phải trả hết đơn": "due_date",
    "số ngày được nợ tính từ ngày đặt": "debt_days",
}
CONV_PAIR = re.compile(r"(?:\*\*(?P<bold>[^*]+)\*\*|`(?P<code>[^`]+)`) là (?P<desc>.+?)(?:;|\.(?:\s|$)|$)")
# conv-defined import roles only hold in a table with an import code; elsewhere "Đơn giá" is a sale price
CONV_NEEDS_IMPORT_ID = {"import_price", "import_amount", "import_total"}

# normalized column name -> role, for columns with no README description (KiotViet-style exports)
NAME_ROLES = {
    "imei": "imei", "brand": "brand", "hãng": "brand", "size": "size", "số / size": "size",
    "model_line": "model_line", "model line": "model_line", "dòng máy": "model_line", "rx": "rx", "ingredient": "ingredient",
    "upfront": "upfront", "tiền trả trước": "upfront", "nợ ban đầu": "initial_debt", "số kỳ": "term_count",
    "số kỳ góp": "term_count", "góp mỗi kỳ": "monthly_amount", "ngày hạn": "due_day", "ngày trả góp": "instalment_paid_at",
    "tiền góp lần này": "instalment_pay_amount",
    "mã hóa đơn": "order_id", "mã phiếu": "payment_id", "mã nhập hàng": "import_id", "mã ncc": "supplier_id",
    "mã hàng": "item_id", "tên hàng": "item_name", "mã kh": "customer_id", "mã khách hàng": "customer_id", "mã kh mua": "customer_id",
    "khách hàng": "customer_name", "tên khách hàng": "customer_name", "khách hàng mua": "customer_name", "điện thoại": "phone",
    "thời gian": "date", "thời gian tạo": "created_at", "ngày tạo": "created_at",
    "tổng tiền hàng": "order_gross", "giảm giá": "discount", "tổng sau giảm giá": "order_total", "khách đã trả": "paid",
    "phương thức thanh toán": "payment_method", "trạng thái": "status", "kênh bán": "channel", "người bán": "staff",
    "ghi chú": "note", "ghi chú kh": "note", "stt": "line_no", "đvt": "unit", "đơn vị tính": "unit", "số lượng": "qty",
    "số lượng quy đổi": "qty_base", "đơn giá": "unit_price", "thành tiền": "amount", "giá vốn": "cost", "giá bán": "price",
    "giá trị": "pay_amount", "cần trả ncc": "import_total", "quy đổi": "factor", "tồn cuối kỳ": "stock",
    "nhóm hàng 3 cấp": "item_group", "nhóm khách hàng": "customer_group",
    "kiểu khách": "customer_group", "loại khách": "customer_group", "loại khách hàng": "customer_group", "hạng khách": "customer_group", "phân loại khách": "customer_group",
    "nhóm kh": "customer_group", "đối tượng kh": "customer_type", "đối tượng khách": "customer_type",
    "người tạo": "creator", "người lập": "creator", "nguoi tao": "creator", "ca": "shift_name", "tiền mặt thu": "shift_cash", "tiền mặt ròng của ca": "shift_net", "sl": "qty",
    "tiền chi": "expense_amount", "số tiền chi": "expense_amount", "khoản chi": "expense_amount",
    "mã lô": "lot_id", "số lô": "lot_id", "lô": "lot_id", "hạn dùng": "expiry", "hạn sử dụng": "expiry", "hsd": "expiry",
    "giảm giá hđ": "order_discount", "giảm giá hóa đơn": "order_discount", "phí ship": "ship_fee", "phí giao hàng": "ship_fee",
    "tong tien": "order_total",
    "thuốc kê đơn": "rx", "kê đơn": "rx", "hoạt chất": "ingredient",
}

# camelCase / snake_case column names (MaLo, ma_lo, HanSuDung): words split, accents stripped -> role
PLAIN_NAME_ROLES = {
    **{strip_accents(k): v for k, v in NAME_ROLES.items()},
    "tien hoan tra": "refund_amount", "tien hoan": "refund_amount", "hoan tien": "refund_amount", "gia von hang": "cost",
    "ma lo": "lot_id", "so lo": "lot_id", "han su dung": "expiry", "han dung": "expiry", "hsd": "expiry",
    "ma chi nhanh": "branch_id", "chi nhanh": "branch_id", "sl tra quy doi": "returned_qty",
    "ma don": "order_id", "ma don hang": "order_id", "ngay lap": "date", "thoi gian lap": "order_time",
    "tinh trang": "status", "tong thanh toan": "order_total", "con phai thu": "debt_left",
    "phuong thuc tt": "payment_method", "hinh thuc thanh toan": "payment_method",
    "kenh ban hang": "channel", "ma nhan vien": "staff",
    "ma hang hoa": "item_id", "ten goi": "name", "danh muc": "item_group", "don vi co so": "base_unit",
    "sl quy doi": "qty_base", "gia don vi": "unit_price", "tri gia": "amount", "chiet khau": "discount",
    "gia von luc ban": "cost", "phi van chuyen": "ship_fee", "dien giai": "note",
    "ma phieu nhap": "import_id", "ma nha cung cap": "supplier_id", "ngay nhap kho": "date",
    "tong gia tri nhap": "import_total", "don gia nhap": "import_price", "he so quy doi": "factor",
    "ma phieu thu": "payment_id", "ngay gio thu": "paid_at", "so tien thu": "pay_amount",
    "ngay gio phat sinh": "ledger_at", "ton cuoi": "stock",
    "don so": "order_id", "ngay hd": "ordered_at", "gio tao don": "order_time", "trang thai giao": "status",
    "hang hoa": "item_name", "ten hang hoa": "item_name", "barcode": "item_id", "ma vach": "item_id", "ma h hoa": "item_id",
    "s l": "qty", "sl dv co ban": "qty_base", "gia 1 dv": "unit_price", "thanh tien d": "amount",
    "giam d": "line_discount", "dv": "unit", "tien hang truoc giam": "order_gross", "tien giam": "order_discount",
    "ma khach": "customer_id", "khach hang ten": "customer_name", "ma nv ban": "staff",
    "da tra": "paid", "cong no": "debt_left", "nguon": "channel", "nhom hang": "item_group",
}

# roles that describe the order, not the line: filled down inside an order, taken from the first non-empty row
ORDER_LEVEL = [
    "status_raw", "customer_id", "customer_name", "customer_group", "channel", "payment_method", "staff", "ordered_at",
    "order_time", "order_gross", "order_discount", "order_total", "tradein", "paid", "debt_left", "debt_days", "due_date", "table",
    "area", "guests", "ship_fee", "delivery_date", "delivery_batch", "plate", "driver", "note",
]

ITEM_ROLES = {"item_id", "item_name"}
GENERIC = {
    "item": {"name": "item_name", "date": "ordered_at", "discount": "line_discount", "status": "status_raw"},
    "other": {"name": "customer_name", "date": "ordered_at", "discount": "order_discount", "status": "status_raw"},
}
# a table with an import code reads its date, status and unit as the import's
IMPORT_GENERIC = {"date": "imported_at", "status": "import_status", "unit": "import_unit"}
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|_")


def norm(s) -> str:
    return normalize_string(s)


def desc_role(d: str | None) -> str | None:
    return DESC_ROLES.get(d) or next((r for rx, r in DESC_PATTERNS if d and rx.search(d)), None)


def conv_pairs(conventions: list[dict]) -> dict[str, str]:
    out = {}
    for c in conventions:
        for m in CONV_PAIR.finditer(c["text"]):
            d = norm(m["desc"])
            if role := CONV_ROLES.get(d) or desc_role(d):
                out[norm(m["bold"] or m["code"])] = role
    return out


def _plain(col) -> str:
    return strip_accents(norm(_CAMEL.sub(" ", str(col))))


def _references_column(text: str, table: str, column: str) -> bool:
    for match in re.finditer(r"\*\*([^*]+)\*\*|`([^`]+)`", text):
        reference = match[1] or match[2]
        parts = reference.rsplit(".", 1)
        if len(parts) == 2 and norm(parts[0]) != norm(table):
            continue
        if _plain(parts[-1]) == _plain(column):
            return True
    return False


def _import_schema_roles(table: str, cols: list[str], raw: dict, conventions: dict) -> dict:
    """Bootstrap handwritten imports only when their source schema and README agree."""
    defined = {conventions.get(norm(f"{table}.{c}"), conventions.get(norm(c))) for c in cols}
    if "order_id" in raw.values() or not defined & {"import_price", "import_amount"}:
        return {}
    hints = {}
    for c in cols:
        plain = _plain(c)
        if re.fullmatch(r"(?:so|ma) phieu(?: nhap)?", plain):
            hints[c] = "import_id"
        elif raw[c] in ITEM_ROLES or plain in {"product", "item"}:
            hints[c] = raw[c] if raw[c] in ITEM_ROLES else "item_name"
        elif raw[c] == "supplier_name" or plain == "nha cung cap":
            hints[c] = "supplier_name"
        elif re.fullmatch(r"(?:sl|so luong) nhap", plain):
            hints[c] = "qty"
        elif re.fullmatch(r"(?:dvt|don vi(?: tinh)?) nhap", plain):
            hints[c] = "import_unit"
        elif re.fullmatch(r"ngay nhap(?: kho)?", plain):
            hints[c] = "imported_at"
    values = set(hints.values())
    required = {"import_id", "supplier_name", "qty", "import_unit", "imported_at"}
    if required <= values and values & ITEM_ROLES and list(hints.values()).count("import_id") == 1:
        return hints
    return {}


def _ledger_roles(table: str, plain: dict, raw: dict, conventions: list[dict]) -> dict:
    roles, values = {}, set(raw.values())
    has_item = bool(ITEM_ROLES & values)
    standalone = not values & {"order_id", "import_id"}
    if has_item and standalone and "ngay ap dung" in plain:
        new_price = "gia moi" if "gia moi" in plain else None
        if "gia ban le" in plain and any(
            "ap dung tu" in strip_accents(norm(c["text"]))
            and "don vi co ban" in strip_accents(norm(c["text"]))
            and _references_column(c["text"], table, plain["gia ban le"])
            and _references_column(c["text"], table, plain["ngay ap dung"])
            for c in conventions
        ):
            new_price = new_price or "gia ban le"
        if new_price:
            roles.update({"ngay ap dung": "price_from", new_price: "new_price", "gia cu": "old_price"})
    if "expense_amount" in values and standalone:
        roles["ngay mua"] = "expense_date"
    if has_item and standalone and {"bang", "quy cach"} <= plain.keys() and any(
        "he so quy doi" in strip_accents(norm(c["text"])) for c in conventions
    ):
        roles.update({"bang": "factor", "quy cach": "big_unit"})
    if "pay_amount" in values and not has_item and "ma thanh toan" in plain:
        roles["ma thanh toan"] = "payment_id"
        for column in plain:
            if re.fullmatch(r"ngay (?:tt|thanh toan)", column):
                roles[column] = "paid_at"
    if has_item and "import_id" in values:
        roles["sl nhap quy doi"] = "qty_base"
    if has_item and standalone and "ban theo don" in plain and any(
        "thuoc ke don" in strip_accents(norm(c["text"]))
        and _references_column(c["text"], table, plain["ban theo don"])
        for c in conventions
    ):
        roles.update({"ban theo don": "rx", "thanh phan chinh": "ingredient"})
    return roles


def complete_source_roles(raw: dict, conventions: list[dict], protected=()) -> dict:
    """Resolve compact export headers from a coherent schema, never a source filename."""
    raw = dict(raw)
    keys = {_plain(c) for c in raw}

    def fill(names):
        candidates = {}
        for column, role in raw.items():
            target = names.get(_plain(column))
            if target and role in {None, target}:
                candidates.setdefault(target, []).append(column)
        for role, columns in candidates.items():
            existing = [c for c, r in raw.items() if r == role]
            if len(columns) == 1 and not set(existing) - set(columns):
                raw[columns[0]] = role

    fill({"order id": "order_id", "customer id": "customer_id", "ngay ban": "ordered_at",
          "ten kh": "customer_name", "con no": "debt_left"})
    values = set(raw.values())
    conversion = ("factor" in values or {"bang", "don vi"} <= keys) and any(
        "he so quy doi" in strip_accents(norm(c["text"])) for c in conventions)
    item_codes = {"ma sp", "ma san pham", "ma hh", "ma mon", "id sp"}
    item = bool(ITEM_ROLES & values) or bool(keys & item_codes) and (
        bool(values & {"rx", "ingredient", "stock", "lot_id", "import_id"})
        or bool(keys & {"mon", "san pham", "phan loai", "gia von hien tai"}) or conversion)
    if item:
        fill({**dict.fromkeys(item_codes, "item_id"), "mon": "item_name", "san pham": "item_name",
              "chi tiet hang": "item_name"})
    values = set(raw.values())
    sales = item and "amount" in values and not values & {"import_id", "lot_id"}
    if sales:
        fill({"ma giao dich": "order_id", "slg": "qty", "sl co ban": "qty_base", "d vi": "unit", "tt dong": "line_no"})
    header = "order_id" in values or "order_total" in values and bool(values & {"customer_id", "customer_name"})
    if header and not item:
        fill({"da thu": "paid", "nguon don": "channel", "ck": "order_discount"})
    if "customer_id" in values and not item and not values & {"order_id", "order_total", "ordered_at"}:
        # Accent-insensitive names make Hạng collide with Hãng; the customer key disambiguates it.
        for column in raw:
            if column not in protected and _plain(column) == "hang" and norm(column) == "hạng":
                raw[column] = "customer_group"
    if item and not sales and not values & {"order_id", "import_id", "lot_id"}:
        fill({"phan loai": "item_group", "gia von hien tai": "cost"})
        if conversion:
            fill({"bang": "factor", "don vi": "big_unit"})
        elif not values & {"factor", "big_unit"}:
            fill({"don vi": "base_unit"})
    if "pay_amount" in values and not item and keys & {"thoi gian thu", "phieu thu"}:
        fill({"ma bill": "order_id", "phieu thu": "payment_id", "thoi gian thu": "paid_at", "pttt": "payment_method"})
    if "lot_id" in values and (item or "order_id" in values):
        fill({"sl nhap dvt co ban": "qty_base", "sl quy ra le": "qty_base", "sl tra dvt co ban": "returned_qty"})
    if not item and not values & {"order_id", "import_id"} and {"ngay chi", "so tien"} <= keys and any(
        "chi phi" in strip_accents(norm((c.get("title") or "") + " " + c["text"])) for c in conventions):
        for column in raw:
            if column not in protected and _plain(column) == "so tien":
                raw[column] = "expense_amount"
        fill({"ngay chi": "expense_date", "muc": "expense_group"})
    return raw


def uses_sales_ordinal_notes(readme: dict, roles: dict) -> bool:
    if "initial_debt" not in roles.values() or not any(
        _plain(column) == "ghi chu" and role == "order_id" for column, role in roles.items()
    ):
        return False
    conventions = [strip_accents(norm(c["text"])) for c in readme.get("conventions", [])]
    return (any("cac dong cung stt la mot don" in text for text in conventions)
            and any("ghi chu ghi so thu tu don o so ban" in text for text in conventions))


def _descs(readme: dict, file: str | None, sheet: str | None = None) -> dict[str, str]:
    def matches(template):
        pattern = re.sub(r"<[^>]+>", r"\\d+", re.escape(template))
        return file is not None and re.fullmatch(pattern, file) is not None

    cols = [c for c in readme["columns"] if (c["file"] == file or matches(c["file"]))
            and (sheet is None or c["sheet"] is None or norm(c["sheet"]) == norm(sheet))]
    out: dict[str, str] = {}
    # A known worksheet wins over file-wide defaults; legacy sources without sheet identity retain their fallback.
    for c in sorted(cols, key=lambda c: (c["file"] != file, c["sheet"] is None if sheet else c["sheet"] is not None)):
        out.setdefault(norm(c["column"]), norm(c["description"]))
    return out


def column_roles(readme: dict, tables: dict[str, list[str]], sources: dict[str, str],
                 sheets: dict[str, str] | None = None, *, weak_roles: dict | None = None) -> dict[str, dict[str, str]]:
    conv = conv_pairs(readme["conventions"])
    order_heads = {norm(m[1]) for c in readme["conventions"]
                   for m in re.finditer(r"các dòng cùng \*\*([^*]+)\*\* là một đơn", c["text"].lower())}
    declared = set(readme.get("files", [])) | {c["file"] for c in readme["columns"]}
    identities = resolve_sources(declared, (s for s in sources.values() if s is not None))
    result = {}
    for table, cols in tables.items():
        identity = identities.get(sources.get(table), {})
        descs = _descs(readme, identity.get("declared") or sources.get(table), (sheets or {}).get(table))
        by_desc = {c: desc_role(descs.get(norm(c))) for c in cols}
        by_name = {c: (c if c in ROLES else NAME_ROLES.get(norm(c)) or PLAIN_NAME_ROLES.get(_plain(c))) for c in cols}
        by_import = _import_schema_roles(table, cols, {c: by_desc[c] or by_name[c] for c in cols}, conv)
        has_imp = "import_id" in {by_desc[c] or by_import.get(c) or by_name[c] for c in cols}
        raw = {}
        for c in cols:
            cv = conv.get(norm(f"{table}.{c}"), conv.get(norm(c)))
            if cv in CONV_NEEDS_IMPORT_ID and not has_imp:
                cv = None
            raw[c] = by_desc[c] or cv or by_import.get(c) or by_name[c]
        protected = {c for c in cols if by_desc[c] or conv.get(norm(f"{table}.{c}"), conv.get(norm(c)))}
        raw = complete_source_roles(raw, readme["conventions"], protected)
        plain = {_plain(c): c for c in cols}
        for key, role in _ledger_roles(table, plain, raw, readme["conventions"]).items():
            if key in plain:
                raw[plain[key]] = raw[plain[key]] or role
        conventions = strip_accents(norm(" ".join((c.get("title") or "") + " " + c["text"] for c in readme["conventions"])))
        contextual = {}
        if {"tra truoc", "so ky", "gop thang", "han gop ngay"} <= plain.keys():
            contextual = {"stt":"order_id", "tra truoc":"upfront", "so ky":"term_count", "gop thang":"monthly_amount",
                          "han gop ngay":"due_day", "ngay gop":"instalment_paid_at", "da gop":"instalment_pay_amount", "gia":"order_total"}
        elif {"no", "da tra", "ngay tra", "ghi chu"} <= plain.keys() and "ghi chu ghi so thu tu don" in conventions:
            contextual = {"ghi chu":"order_id", "no":"initial_debt", "da tra":"pay_amount", "ngay tra":"paid_at"}
        elif {"gia thu", "tru vao stt so ban"} <= plain.keys():
            contextual = {"gia thu":"tradein", "tru vao stt so ban":"order_id", "imei":"incoming_imei"}
        elif {"ngay nhan", "imei"} <= plain.keys() and "bao hanh" in conventions:
            contextual = {"ngay nhan":"warranty_received_at", "imei":"imei"}
            if "may" in plain and any("dong may" in strip_accents(norm(c["text"]))
                                      and _references_column(c["text"], table, plain["may"])
                                      for c in readme["conventions"]):
                contextual["may"] = "model_line"
        for key, role in contextual.items():
            if key in plain: raw[plain[key]] = role
        # Short handwritten sales headers are meaningful together, not in unrelated side books.
        sales = bool(set(raw.values()) & {"qty", "qty_base", "amount"}) and (
            bool(ITEM_ROLES & set(raw.values())) or any(_plain(c) == "hang" for c in cols)) and not has_imp
        if sales:
            short = {"ngay": "ordered_at", "hang": "item_name", "khach": "customer_name", "gia": "unit_price",
                     "bot": "order_discount", "khach tra": "order_total"}
            for c in cols:
                raw[c] = "item_name" if norm(c) == "hàng" and not by_desc[c] else raw[c] or short.get(_plain(c))
                if norm(c) in order_heads and not by_desc[c]:
                    raw[c] = "order_id"
        elif ITEM_ROLES & set(raw.values()) and not has_imp:
            for c in cols:
                raw[c] = raw[c] or {"ghi tat": "alias_names", "loai": "item_group"}.get(_plain(c))
        # In a standalone staff roster, the generic name belongs to the staff code.
        if not set(raw.values()) & {"order_id", "ordered_at", "customer_id", "item_id", "item_name", "qty", "amount"}:
            codes = [c for c in cols if raw[c] == "staff_id" or
                     raw[c] == "staff" and _plain(c) in {"ma nhan vien", "ma nv"}]
            names = [c for c in cols if raw[c] == "name"]
            if len(codes) == len(names) == 1:
                raw[codes[0]], raw[names[0]] = "staff_id", "staff"
        kind = "item" if ITEM_ROLES & set(raw.values()) else "other"
        generic = {**GENERIC[kind], **IMPORT_GENERIC} if has_imp else GENERIC[kind]
        roles = {}
        weak_names = set()
        name_context = set(raw.values()) & (ITEM_ROLES | {"customer_id"})
        for c, r in raw.items():
            # A generic name alone does not establish a customer identity.
            if r == "name" and c not in protected and not name_context:
                weak_names.add(c)
            r = generic.get(r, r)
            if r and r != "empty":
                roles[c] = r
        result[table] = roles
        if weak_roles is not None:
            weak_roles[table] = weak_names
    return result


def table_sources(meta: dict) -> dict[str, str]:
    out = {}
    for t in meta["tables"]:
        identities = t.get("source_identities") or []
        if identities:
            out[t["name"]] = identities[0]["identity"]
            continue
        src = re.sub(r"^\d+ files unioned \(column _source\):\s*", "", t.get("source") or "")
        out[t["name"]] = src.split(",")[0].strip()
    return out


def table_sheets(meta: dict) -> dict[str, str]:
    return {t["name"]: t["sheet"] for t in meta["tables"] if t.get("sheet")
            and not re.fullmatch(r"\d+ sheets unioned, column _sheet", t["sheet"])}
