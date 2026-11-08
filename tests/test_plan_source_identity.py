"""Source bindings retain physical paths and reject silent README ledger loss."""
import unicodedata

import pytest

from src.agent.data_layer import load_meta
from src.plan.semantic import build_semantic


@pytest.mark.parametrize("encoding", ["NFD", "cp437", "cp850"])
def test_source_identity_and_bound_roles_survive_cache_and_semantic_build(tiny_source, tmp_path, encoding):
    declared = "Danh sách hàng hóa.csv"
    extracted = unicodedata.normalize("NFD", declared) if encoding == "NFD" else declared.encode("utf-8").decode(encoding)
    readme = f"""# Shop
## Cột trong `{declared}`
- **Code**: mã đơn
- **When**: ngày bán
- **Product**: tên hàng
- **Count**: số lượng
- **Value**: thành tiền sau giảm
- **Category**: nhóm hàng
"""
    db = tiny_source("shop", extracted, [{"Code": "A", "When": "01/06/2026", "Product": "Tea",
        "Count": "1", "Value": "123", "Category": "Drink"}], readme)
    meta = load_meta(db)
    identity = meta["source_identities"][0]
    assert identity["extracted"] == extracted and identity["declared"] == declared
    assert identity["identity"] == declared and identity["transform"]
    table = next(t for t in meta["tables"] if t["name"] != "calendar")
    assert table["source"] == extracted and table["source_identities"] == [identity]
    sem = build_semantic("shop", db, readme, tmp_path / "semantic", llm=None)
    assert sem.status == "ok"
    binding = next(b for b in sem.profile["source_bindings"] if b["table"] == table["name"])
    assert binding["source_identities"] == [identity]
    assert binding["roles"]["Category"] == "item_group"


def test_unmatched_declared_ledger_is_visible_in_semantic_checks(tiny_source, tmp_path):
    readme = """# Shop
## Cột trong `Sales.csv`
- **Mã đơn**: mã đơn
## Cột trong `Deliveries.csv`
- **Batch**: đợt giao
"""
    db = tiny_source("shop", "Sales.csv", [{"Mã đơn": "A", "Ngày bán": "01/06/2026", "Tên hàng": "Tea", "Số lượng": "1", "Thành tiền": "123"}], readme)
    sem = build_semantic("shop", db, readme, tmp_path / "semantic", llm=None)
    assert sem.status == "norm_fail"
    assert sem.profile["unmatched_declared_sources"] == ["Deliveries.csv"]
    assert any(not c["passed"] and "Deliveries.csv" in c["detail"] for c in sem.checks)


def test_only_readme_file_sections_declare_source_paths(tiny_source):
    readme = """# Shop
## File
- `Sales.csv` (csv)
## Quy ước
- `Value` is the original amount; do not round it.
"""
    db = tiny_source("shop", "Sales.csv", [{"Value": "123"}], readme)
    assert load_meta(db)["unmatched_declared_sources"] == []
