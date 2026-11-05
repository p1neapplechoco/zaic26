"""Parse the template-generated business README into structured pieces."""
import re

from src.agent.canonical import parse_number

H2 = re.compile(r"^## (.*)$", re.MULTILINE)
COL_HEAD = re.compile(r"^Cột trong `([^`]+)`(?:, sheet `([^`]+)`)?\s*$")
COL_LINE = re.compile(r"^- \*\*(.+?)\*\*:\s*(.*)$")
CONV_TITLE = re.compile(r"^- \*\*(.+?)\*\*:\s*(.*)$")
UNIT_LINE = re.compile(r"^(.*): 1 (.+?) = (\d[\d.,]*) (.+)$")
DATA_END = re.compile(r"Dữ liệu có đến hết (\d{2})/(\d{2})/(\d{4})")
FACTOR_TEXT = re.compile(r"1 (\S+) = (\d[\d.,]*) (\S+?)(?=[;,.]|\s|$)")


def _sections(text: str) -> tuple[str, list[tuple[str, str]]]:
    parts = H2.split(text)
    return parts[0], [(parts[i].strip(), parts[i + 1]) for i in range(1, len(parts), 2)]


def _files(body: str) -> list[str]:
    return [m.group(1) for m in re.finditer(r"^- `([^`]+)`", body, re.MULTILINE)]


def _columns(body: str, file: str, sheet: str | None) -> list[dict]:
    cols = []
    for line in body.splitlines():
        m = COL_LINE.match(line)
        if m:
            cols.append({"file": file, "sheet": sheet, "column": m.group(1), "description": m.group(2).strip()})
    return cols


def _conventions(body: str) -> list[dict]:
    items: list[dict] = []
    for line in body.splitlines():
        if not line.strip():
            continue
        if line.startswith((" ", "\t")) and items:
            items[-1]["items"].append(line.strip().removeprefix("- ").strip())
            continue
        text = line.removeprefix("- ").strip()
        m = CONV_TITLE.match(line)
        items.append({"title": m.group(1) if m else None, "text": m.group(2).strip() if m else text, "items": []})
    return items


def _factor(s: str) -> float | None:
    parsed = parse_number(s.rstrip(".,"))
    return parsed[0] if parsed else None


def _unit_conversions(conventions: list[dict]) -> list[dict]:
    out = []
    for c in conventions:
        m = FACTOR_TEXT.search(c["text"])
        if m and (names := re.split(r"\s+(?:bán|tính|ghi|quy đổi)\b", c["text"][:m.start()])[0].strip(" ,;:")):
            # "<item>, <item> bán theo bó, 1 bó = 10 cây": one sentence for several items
            factor = _factor(m.group(2))
            out += [{"item": n.strip(), "big_unit": m.group(1), "factor": factor, "base_unit": m.group(3)}
                    for n in names.split(",") if n.strip()]
        for sub in c["items"]:
            m = UNIT_LINE.match(sub)
            if m:
                out.append({"item": m.group(1).strip(), "big_unit": m.group(2).strip(),
                            "factor": _factor(m.group(3)), "base_unit": m.group(4).strip()})
    return out


def parse_readme(text: str) -> dict:
    intro, secs = _sections(text)
    res = {"files": [], "columns": [], "conventions": [], "data_end": None, "unit_conversions": [],
           "tables": [], "intro": intro.strip(), "other_sections": {}}
    for title, body in secs:
        m = COL_HEAD.match(title)
        if m:
            res["columns"] += _columns(body, m.group(1), m.group(2))
        elif title == "File":
            res["files"] += [re.sub(r"\s*\(\w+\)$", "", f).strip() for f in _files(body)]
        elif title == "Quy ước":
            res["conventions"] += _conventions(body)
        elif title.startswith("Bảng"):
            res["tables"] += re.findall(r"`([^`]+)`", body.split("\n\n")[0])
        else:
            res["other_sections"][title] = body.strip()
    m = DATA_END.search(text)
    if m:
        res["data_end"] = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    res["unit_conversions"] = _unit_conversions(res["conventions"])
    return res
