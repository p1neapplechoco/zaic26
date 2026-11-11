import sys
from pathlib import Path

import pytest

# Ensure project root is in sys.path for all pytest runs
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="session")
def train_db():
    train = ROOT / "data" / "train"
    if not (train / "data").is_dir():
        pytest.skip("data/train is missing")
    cache = ROOT / "outputs" / "plan_cache" / "train"
    built: dict[str, Path] = {}

    def get(biz: str) -> Path:
        if biz not in built:
            from src.agent.data_layer import prepare_split

            built.update(prepare_split(train, cache, [biz], workers=1))
        return built[biz]

    return get


def _write_calendar(path: Path):
    import datetime as dt

    days = [dt.date(2026, 1, 1) + dt.timedelta(n) for n in range(365)]
    rows = [f"{d.isoformat()},{d.isoweekday()},1,1,2026,false," for d in days]
    path.write_text("date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n" + "\n".join(rows) + "\n", encoding="utf-8")


@pytest.fixture
def tiny_source(tmp_path_factory):
    """(biz, file, rows, readme) -> cached source DuckDB built by the real data layer."""
    import pandas as pd

    from src.agent.data_layer import build_business_db

    def make(biz: str, file: str, rows: list[dict], readme: str, extra: dict | None = None) -> Path:
        root = tmp_path_factory.mktemp(biz)
        biz_dir = root / "data" / biz
        biz_dir.mkdir(parents=True)
        for f, r in {file: rows, **(extra or {})}.items():
            pd.DataFrame(r).to_csv(biz_dir / f, index=False)
        (biz_dir / "README.md").write_text(readme, encoding="utf-8")
        _write_calendar(root / "calendar.csv")
        return build_business_db(biz_dir, root / "cache", root / "calendar.csv")

    return make


BAD_README = """# Shop lỗi

## Cột trong `BanHang.csv`
- **Mã đơn**: mã đơn
- **Ngày bán**: ngày bán
- **Tên hàng**: tên hàng
- **Số lượng**: số lượng
- **Thành tiền**: thành tiền sau giảm

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
"""


@pytest.fixture
def tiny_sem_broken(tiny_source, tmp_path_factory):
    from src.plan.semantic import build_semantic

    rows = [{"Mã đơn": f"HD{i:03d}", "Ngày bán": f"0{i}/06/2026", "Tên hàng": "Bánh mì", "Số lượng": "1", "Thành tiền": "0"}
            for i in range(1, 4)]
    db = tiny_source("biz_bad", "BanHang.csv", rows, BAD_README)
    return build_semantic("biz_bad", db, BAD_README, tmp_path_factory.mktemp("sem_bad"))


@pytest.fixture(scope="session")
def tiny_sem(tmp_path_factory):
    import datetime as dt

    import pandas as pd

    from src.agent.data_layer import connect_ro
    from src.plan.semantic import Semantic, make_profile, save_semantic, write_tables

    out = tmp_path_factory.mktemp("sem_tiny")
    ts = pd.Timestamp
    orders = pd.DataFrame([
        ("A", ts("2026-06-02"), 9, "completed", True, False, "anh tuan 0901234567"),
        ("B", ts("2026-06-03"), 15, "cancelled", False, False, "lan 0911111111"),
        ("C", ts("2026-05-20"), None, "returned", False, False, "lan 0922222222"),
        ("D", ts("2026-06-20"), None, "completed", True, True, None),
        ("E", ts("2026-05-10"), None, "completed", True, True, None),
    ], columns=["order_id", "d", "hour", "status", "counted", "walk_in", "ckey"])
    lines = pd.DataFrame([
        ("A", "ca phe sua", "Cà phê sữa", "ly", 2, 15000, 30000, False),
        ("A", "banh mi", "Bánh mì", "cái", 1, 15000, 15000, False),
        ("A", "phi phuc vu", "Phí phục vụ", None, None, None, 5000, True),
        ("B", "ca phe sua", "Cà phê sữa", "ly", 1, 40000, 40000, False),
        ("C", "banh mi", "Bánh mì", "cái", 1, 10000, 10000, False),
        ("D", "ca phe sua", "Cà phê sữa", "ly", 1, 99000, 99000, False),
        ("E", "banh mi", "Bánh mì", "cái", 1, 25000, 25000, False),
    ], columns=["order_id", "ik", "item_name", "unit", "qty", "unit_price", "amount", "service"])
    lines = lines.merge(orders, on="order_id")
    lines["qty_base"], lines["i_base_unit"] = lines["qty"], lines["unit"]
    items = pd.DataFrame([("ca phe sua", "Cà phê sữa"), ("banh mi", "Bánh mì"), ("phi phuc vu", "Phí phục vụ")], columns=["ik", "label"])
    custs = pd.DataFrame([("anh tuan 0901234567", "Anh Tuấn"), ("lan 0911111111", "Lan"), ("lan 0922222222", "Lan")], columns=["ckey", "label"])
    path = out / "biz_tiny.sem.duckdb"
    write_tables(path, orders, lines, items, custs)
    con = connect_ro(path)
    try:
        profile = make_profile(con, has_status=True, has_customers=True, no_items=False,
                               data_min=dt.date(2026, 5, 1), data_end=dt.date(2026, 6, 30))
    finally:
        con.close()
    sem = Semantic(biz="biz_tiny", path=path, status="ok", roles={}, checks=[], data_min=dt.date(2026, 5, 1),
                   data_end=dt.date(2026, 6, 30), coded_items=False, coded_customers=False, has_customers=True,
                   no_items=False, profile=profile)
    save_semantic(sem, fingerprint=None)
    return sem


@pytest.fixture
def cost_sem(tmp_path):
    """Factory: tiny cost-bearing business; mode "line" (cost on the sale lines), "catalog" (catalogue cost per base unit),
    "partial" (one counted June line without cost)."""
    import datetime as dt

    import pandas as pd

    from src.agent.data_layer import connect_ro
    from src.plan.semantic import Semantic, make_profile, write_tables

    ts = pd.Timestamp

    def make(mode: str):
        orders = pd.DataFrame([
            ("A", ts("2026-06-02"), 9, "completed", True, False, None),
            ("B", ts("2026-06-03"), 15, "cancelled", False, False, None),
            ("E", ts("2026-05-10"), None, "completed", True, True, None),
            ("F", ts("2026-06-05"), None, "completed", True, True, None),
        ], columns=["order_id", "d", "hour", "status", "counted", "walk_in", "ckey"])
        # order, ik, name, unit, qty, qty_base, amount, sale-line cost per sale unit, catalogue cost per base unit
        raw = [("A", "ca phe sua", "Cà phê sữa", "ly", 2, 2, 30000, 8000, 5000),
               ("A", "banh mi", "Bánh mì", "cái", 1, 1, 15000, 6000, 1000),
               ("B", "ca phe sua", "Cà phê sữa", "ly", 1, 1, 40000, 8000, 5000),
               ("E", "banh mi", "Bánh mì", "cái", 1, 1, 25000, 6000, 1000),
               ("F", "banh mi", "Bánh mì", "lốc", 1, 6, 30000, 22000, 1000)]
        lines = pd.DataFrame(raw, columns=["order_id", "ik", "item_name", "unit", "qty", "qty_base", "amount", "cost", "base_cost"])
        lines["service"], lines["i_base_unit"] = False, lines["unit"].where(lines["unit"] != "lốc", "cái")
        if mode == "catalog":
            lines["cost"] = None
        else:
            lines["base_cost"] = None
        if mode == "partial":
            lines.loc[1, "cost"] = None
        lines = lines.merge(orders, on="order_id")
        items = pd.DataFrame([("ca phe sua", "Cà phê sữa"), ("banh mi", "Bánh mì")], columns=["ik", "label"])
        path = tmp_path / f"biz_cost_{mode}.sem.duckdb"
        write_tables(path, orders, lines, items, pd.DataFrame(columns=["ckey", "label"]))
        con = connect_ro(path)
        try:
            profile = make_profile(con, has_status=True, has_customers=False, no_items=False,
                                   data_min=dt.date(2026, 5, 1), data_end=dt.date(2026, 6, 30))
        finally:
            con.close()
        return Semantic(biz=f"biz_cost_{mode}", path=path, status="ok", roles={}, checks=[], data_min=dt.date(2026, 5, 1),
                        data_end=dt.date(2026, 6, 30), coded_items=False, coded_customers=False, has_customers=False,
                        no_items=False, profile=profile)

    return make


@pytest.fixture
def debt_sem(tmp_path):
    """Factory: tiny debt business (data 2026-05-01..2026-06-30); mode "payments" (a payments table) or "ledger" (no payments
    table, the order's debt-left column as of the data end)."""
    import datetime as dt

    import pandas as pd

    from src.agent.data_layer import connect_ro
    from src.plan.semantic import Semantic, make_profile, write_tables

    ts = pd.Timestamp

    def make(mode: str):
        # order, day, status, walk-in, customer, payment class, channel, order total, ledger debt left at the data end
        raw = [("P1", "2026-06-01", "completed", False, "an", "debt", "Tại quầy", 100000, 20000),   # paid later in part
               ("P2", "2026-06-02", "completed", False, "binh", "debt", "Tại quầy", 80000, 0),     # paid in full later
               ("P3", "2026-06-03", "completed", False, "an", "cod", "Tại quầy", 50000, 50000),     # COD, unpaid
               ("P4", "2026-06-03", "completed", False, "binh", "transfer", "Shopee", 60000, 60000),  # marketplace, unpaid
               ("P5", "2026-06-04", "cancelled", False, "an", "debt", "Tại quầy", 40000, 40000),   # cancelled debt order
               ("P6", "2026-05-20", "returned", False, "chi", "debt", "Tại quầy", 90000, 50000),   # returned, still owing
               ("P7", "2026-06-06", "completed", True, None, "debt", "Tại quầy", 25000, 20000),    # walk-in debt order
               ("P8", "2026-05-10", "completed", False, "an", "cash", "Tại quầy", 30000, 0)]       # paid at once
        orders = pd.DataFrame(raw, columns=["order_id", "d", "status", "walk_in", "ckey", "pmc", "channel", "order_total", "debt_left"])
        orders["d"] = orders["d"].map(ts)
        orders["counted"] = ~orders["status"].isin(["cancelled", "returned"])
        orders["payment_method"], orders["hour"] = orders["pmc"], None
        orders["debt"], orders["market"] = orders["pmc"] == "debt", orders["channel"] == "Shopee"
        if mode == "payments":
            orders["debt_left"] = None
        pays = pd.DataFrame([("P1", "2026-06-01", 30000), ("P1", "2026-06-10", 50000), ("P2", "2026-06-04", 80000),
                             ("P6", "2026-05-25", 40000), ("P7", "2026-06-06", 5000), ("P8", "2026-05-10", 30000)],
                            columns=["order_id", "d", "amount"])
        pays["d"] = pays["d"].map(ts)
        if mode == "ledger":
            pays = pays.iloc[0:0]
        lines = orders[["order_id"]].assign(ik="banh mi", item_name="Bánh mì", qty=1, qty_base=1, amount=orders["order_total"],
                                            service=False).merge(orders.drop(columns=["order_total"]), on="order_id")
        items = pd.DataFrame([("banh mi", "Bánh mì")], columns=["ik", "label"])
        custs = pd.DataFrame([("an", "An"), ("binh", "Bình"), ("chi", "Chi")], columns=["ckey", "label"])
        path = tmp_path / f"biz_debt_{mode}.sem.duckdb"
        write_tables(path, orders, lines, items, custs, pays)
        con = connect_ro(path)
        try:
            profile = make_profile(con, has_status=True, has_customers=True, no_items=False,
                                   data_min=dt.date(2026, 5, 1), data_end=dt.date(2026, 6, 30))
        finally:
            con.close()
        return Semantic(biz=f"biz_debt_{mode}", path=path, status="ok", roles={}, checks=[], data_min=dt.date(2026, 5, 1),
                        data_end=dt.date(2026, 6, 30), coded_items=False, coded_customers=False, has_customers=True,
                        no_items=False, profile=profile)

    return make


@pytest.fixture
def import_sem(tmp_path):
    """Factory: tiny import business (sales 2026-05-01..2026-06-30); mode "slips" (slip totals recorded), "ledger" (no slip
    total, line amounts only), "itemless" (slip totals, no item on any import row) or "none" (no import data)."""
    import datetime as dt

    import pandas as pd

    from src.agent.data_layer import connect_ro
    from src.plan.semantic import Semantic, make_profile, write_tables

    ts = pd.Timestamp
    AP, HB = "Công ty An Phát", "Công ty Hòa Bình"

    def make(mode: str):
        orders = pd.DataFrame([("A", ts("2026-06-02"), 9, "completed", True, False, None)],
                              columns=["order_id", "d", "hour", "status", "counted", "walk_in", "ckey"])
        lines = pd.DataFrame([("A", "sua tuoi", "Sữa tươi", "hộp", 1, 1, 20000, False)],
                             columns=["order_id", "ik", "item_name", "unit", "qty", "qty_base", "amount", "service"])
        lines["i_base_unit"] = lines["unit"]
        lines = lines.merge(orders, on="order_id")
        items = pd.DataFrame([("sua tuoi", "Sữa tươi")], columns=["ik", "label"])
        # slip, day, supplier, status, slip total, item key, item name, qty, unit, price, line amount
        raw = [("PN1", "2026-06-02", AP, "Đã nhập", 1500000, "sua tuoi", "Sữa tươi", 10, "thùng", 120000, 1200000),
               ("PN1", "2026-06-02", AP, "Đã nhập", 1500000, "banh quy", "Bánh quy", 30, "gói", 10000, 300000),
               ("PN2", "2026-06-10", HB, "Đã nhập", 600000, "sua tuoi", "Sữa tươi", 240, "hộp", 2500, 600000),
               ("PN3", "2026-06-12", AP, "Đã hủy", 100000, "banh quy", "Bánh quy", 100, "gói", 1000, 100000),
               ("PN4", "2026-06-20", HB, "Đã nhập", 200000, "banh quy", "Bánh quy", 10, "gói", 20000, 200000),
               ("PN5", "2026-05-15", HB, "Đã nhập", 200000, "banh quy", "Bánh quy", 20, "gói", 10000, 200000),
               ("PN6", "2026-06-25", HB, "Đã nhập", 260000, "keo", "Kẹo", 5, "bịch", 50000, 250000)]
        cols = ["import_id", "d", "supplier", "status", "import_total", "ik", "item_name", "qty", "import_unit", "import_price",
                "import_amount"]
        imports = pd.DataFrame(raw, columns=cols)
        imports["d"] = imports["d"].map(ts)
        imports["cancelled"] = imports["status"].str.contains("hủy")
        imports["unit_key"] = imports["import_unit"].map({"thùng": "thung", "hộp": "hop", "gói": "goi", "bịch": "bich"})
        factor = {"thùng": 24.0, "hộp": 1.0, "gói": 1.0, "bịch": None}
        imports["qty_base"] = imports["qty"] * imports["import_unit"].map(factor)
        if mode == "ledger":
            imports["import_total"] = None
        if mode == "itemless":
            imports[["ik", "item_name"]] = None
        if mode == "none":
            imports = imports.iloc[0:0]
        factors = pd.DataFrame([("sua tuoi", "hop", 1.0), ("sua tuoi", "thung", 24.0), ("banh quy", "goi", 1.0), ("keo", "vien", 1.0)],
                               columns=["ik", "unit", "factor"])
        path = tmp_path / f"biz_imp_{mode}.sem.duckdb"
        write_tables(path, orders, lines, items, pd.DataFrame(columns=["ckey", "label"]), imports=imports, unit_factors=factors)
        con = connect_ro(path)
        try:
            profile = make_profile(con, has_status=True, has_customers=False, no_items=False,
                                   data_min=dt.date(2026, 5, 1), data_end=dt.date(2026, 6, 30))
        finally:
            con.close()
        return Semantic(biz=f"biz_imp_{mode}", path=path, status="ok", roles={}, checks=[], data_min=dt.date(2026, 5, 1),
                        data_end=dt.date(2026, 6, 30), coded_items=False, coded_customers=False, has_customers=False,
                        no_items=False, profile=profile)

    return make


@pytest.fixture
def stock_sem(tmp_path):
    """Factory: tiny stock business (sales and data 2026-05-01..2026-06-30). Mode "snapshot" (stock_now at the data end), "ledger"
    (stock_ledger only), "unconverted" (snapshot plus a late import in a unit with no conversion), "nocost" (snapshot without
    catalogue cost), "noconv" (snapshot, no big unit anywhere) or "none" (no stock data)."""
    import datetime as dt

    import pandas as pd

    from src.agent.data_layer import connect_ro
    from src.plan.semantic import Semantic, make_profile, write_tables

    ts = pd.Timestamp

    def make(mode: str):
        # order, day, status, counted, item key, name, group, qty (= base qty)
        raw = [("S1", "2026-06-10", "completed", True, "sua tuoi", "Sữa tươi", "Sữa", 4),
               ("S2", "2026-06-20", "completed", True, "sua tuoi", "Sữa tươi", "Sữa", 2),
               ("S2", "2026-06-20", "completed", True, "banh quy", "Bánh quy", "Bánh kẹo", 5),
               ("S3", "2026-06-25", "cancelled", False, "sua tuoi", "Sữa tươi", "Sữa", 50),
               ("S4", "2026-05-05", "completed", True, "sua tuoi", "Sữa tươi", "Sữa", 7)]
        lines = pd.DataFrame(raw, columns=["order_id", "d", "status", "counted", "ik", "item_name", "i_group", "qty"])
        lines["d"] = lines["d"].map(ts)
        lines["qty_base"], lines["amount"], lines["service"], lines["unit"], lines["i_base_unit"] = lines["qty"], 10000, False, "hộp", "hộp"
        orders = lines[["order_id", "d", "status", "counted"]].drop_duplicates("order_id").assign(hour=None, walk_in=True, ckey=None)
        items = pd.DataFrame([("sua tuoi", "Sữa tươi"), ("banh quy", "Bánh quy"), ("keo", "Kẹo"), ("nuoc", "Nước")], columns=["ik", "label"])
        # slip, day, status, item key, name, qty, unit, qty in base units (NaN: no conversion)
        imp = [("PN1", "2026-06-15", "Đã nhập", "sua tuoi", "Sữa tươi", 1, "thùng", 24.0),
               ("PN2", "2026-06-18", "Đã hủy", "sua tuoi", "Sữa tươi", 100, "hộp", 100.0),
               ("PN3", "2026-06-22", "Đã nhập", "banh quy", "Bánh quy", 10, "gói", 10.0),
               ("PN4", "2026-05-02", "Đã nhập", "sua tuoi", "Sữa tươi", 10, "hộp", 10.0)]
        if mode == "unconverted":
            imp.append(("PN5", "2026-06-28", "Đã nhập", "keo", "Kẹo", 3, "bịch", float("nan")))
        imports = pd.DataFrame(imp, columns=["import_id", "d", "status", "ik", "item_name", "qty", "import_unit", "qty_base"])
        imports["d"] = imports["d"].map(ts)
        imports["cancelled"] = imports["status"].str.contains("hủy")
        # item, unit, base units in one unit
        fac = [("sua tuoi", "hop", 1.0), ("sua tuoi", "thung", 24.0), ("sua tuoi", "pallet", 240.0), ("banh quy", "goi", 1.0)]
        if mode == "noconv":
            fac = [f for f in fac if f[2] == 1.0]
        factors = pd.DataFrame(fac, columns=["ik", "unit", "factor"])
        cost = {"sua tuoi": 2000, "banh quy": 1000, "keo": 500, "nuoc": 700}
        now = pd.DataFrame([("sua tuoi", 100), ("banh quy", 30), ("keo", 0), ("nuoc", -5)], columns=["ik", "stock"])
        item_cost = None if mode in {"nocost", "none"} else pd.DataFrame(sorted(cost.items()), columns=["ik", "cost"])
        # item, time, stock after, row sequence
        led = [("sua tuoi", "2026-06-10 09:00", 114, 2), ("sua tuoi", "2026-06-01 08:00", 120, 0), ("sua tuoi", "2026-06-10 09:00", 116, 1),
               ("sua tuoi", "2026-06-20 10:00", 100, 3), ("banh quy", "2026-06-05 08:00", 40, 4), ("banh quy", "2026-06-30 23:00", 30, 5)]
        ledger = pd.DataFrame(led, columns=["ik", "at", "stock", "seq"])
        ledger["at"] = ledger["at"].map(ts)
        stock = {"stock_now": None if mode in {"ledger", "none"} else now, "stock_ledger": ledger if mode == "ledger" else None,
                 "item_cost": item_cost}
        path = tmp_path / f"biz_stock_{mode}.sem.duckdb"
        write_tables(path, orders, lines, items, pd.DataFrame(columns=["ckey", "label"]), imports=imports, unit_factors=factors, **stock)
        con = connect_ro(path)
        try:
            profile = make_profile(con, has_status=True, has_customers=False, no_items=False,
                                   data_min=dt.date(2026, 5, 1), data_end=dt.date(2026, 6, 30))
        finally:
            con.close()
        return Semantic(biz=f"biz_stock_{mode}", path=path, status="ok", roles={}, checks=[], data_min=dt.date(2026, 5, 1),
                        data_end=dt.date(2026, 6, 30), coded_items=False, coded_customers=False, has_customers=False,
                        no_items=False, profile=profile)

    return make


GOOD_REPLY = '```json\n{"type":"number","measure":"revenue","period":{"kind":"this_month"}}\n```'
UNSUPPORTED_REPLY = '```json\n{"type":"unsupported","reason":"x"}\n```'


class _FakeLLM:
    def __init__(self, replies=(), raise_exc=None):
        self.replies, self.raise_exc = list(replies), raise_exc
        self.seeds, self.calls = [], 0

    def chat(self, messages, temperature=0.0, max_tokens=1024, thinking=False, seed=None, stop=None, response_format=None):
        self.calls += 1
        self.seeds.append(seed)
        if self.raise_exc is not None:
            raise self.raise_exc
        r = self.replies.pop(0) if self.replies else "no reply"
        content, finish = r if isinstance(r, tuple) else (r, "stop")
        return {"content": content, "finish_reason": finish, "latency_s": 0.01, "completion_tokens": 10}


@pytest.fixture
def FakeLLM():
    return _FakeLLM
