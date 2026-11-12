"""Bounded source absence certificates. Model text is never source evidence."""
FACTS = frozenset({"member_registration", "customer_address", "customer_gender", "customer_group", "payment_method",
                   "staff", "staff_rating", "cancellation_reason", "return_reason", "item_group",
                   "channel", "order_time", "customer_rating", "supplier_rating", "item_rating",
                   "medical_suitability"})
RATING_FACTS = frozenset({"staff_rating", "customer_rating", "supplier_rating", "item_rating"})
# No current query operation consumes these cause fields.
REASON_FACTS = frozenset({"cancellation_reason", "return_reason"})

import hashlib
import math
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from src.agent.data_layer import _q, connect_ro, load_meta
from src.agent.source_names import declared_files
from src.normalizer.vn_text import strip_accents
from src.plan.readme import parse_readme
from src.plan.roles import _descs, column_roles, desc_role, norm, table_sources, table_sheets

# Deliberately bounded expressions: entity mentions alone do not request an attribute.
LABELS = {
    "member_registration": r"(?:ngay dang ky thanh vien|thong tin dang ky thanh vien|member registration dates?)",
    "customer_address": r"(?:dia chi (?:cua )?khach(?: hang)?|customer address)",
    "customer_gender": r"(?:gioi tinh (?:cua )?khach(?: hang)?|customer gender)",
    "customer_group": r"(?:nhom khach(?: hang)?|customer group)",
    "payment_method": r"(?:(?:hinh thuc|phuong thuc) thanh toan|payment method)",
    "staff": r"(?:nhan vien ban hang|nhan vien phu trach|tho phu trach|selling staff)",
    "staff_rating": r"(?:danh gia nhan vien|diem danh gia (?:cua )?nhan vien|staff rating)",
    "cancellation_reason": r"(?:ly do huy don|nguyen nhan huy don|cancellation reason)",
    "return_reason": r"(?:ly do tra hang|nguyen nhan tra hang|return reason)",
    "item_group": r"(?:nhom hang|nhom san pham|item group)",
    "channel": r"(?:kenh ban|kenh ban hang|sales channel)",
    "order_time": r"(?:gio dat don|gio ban|order time)",
    "customer_rating": r"(?:danh gia khach hang|customer rating)",
    "supplier_rating": r"(?:danh gia nha cung cap|supplier rating)",
    "item_rating": r"(?:danh gia san pham|product rating)",
    "medical_suitability": r"(?:chi dinh thai ky|pregnancy suitability)",
}
FIELD_PATTERNS = {
    "member_registration": r"(?:ngay dang ky(?: thanh vien)?|registration date|registered at|thanh vien moi|new member)",
    "customer_address": r"(?:address|addr|dia chi(?: lien he)?)",
    "customer_gender": r"(?:gender|sex|gioi tinh|nam nu|namnu)",
    "customer_group": r"(?:customer group|nhom khach)",
    "payment_method": r"(?:payment method|hinh thuc thanh toan|phuong thuc thanh toan)",
    "staff": r"(?:staff|nhan vien|tho|nguoi ban)",
    "staff_rating": r"(?:rating|danh gia|diem nhan vien|tay nghe|lanh nghe|ky nang|skill|competence)",
    "cancellation_reason": r"(?:cancel.*reason|ly do huy|nguyen nhan huy)",
    "return_reason": r"(?:return.*reason|ly do tra|nguyen nhan tra|nguyen nhan)",
    "item_group": r"(?:item group|product group|nhom hang|nhom san pham|loai san pham|danh muc)",
    "channel": r"(?:channel|kenh ban(?: hang)?)",
    "order_time": r"(?:order time|gio|thoi gian lap|hour)",
    "customer_rating": r"(?:customer rating|danh gia khach|diem khach)",
    "supplier_rating": r"(?:supplier rating|danh gia nha cung cap|uy tin)",
    "item_rating": r"(?:product rating|item rating|danh gia san pham|chat luong|do ngon)",
    "medical_suitability": r"(?:pregnancy|thai ky|phu nu mang thai|chong chi dinh|chi dinh)",
}
FACT_ROLES = {"member_registration": {"registered_at"}, "customer_address": {"address"}, "customer_gender": {"gender"},
              "customer_group": {"customer_group"}, "payment_method": {"payment_method"},
              "staff": {"staff", "staff_id", "staff_aliases"}, "staff_rating": {"staff_rating"},
              "cancellation_reason": {"cancellation_reason"}}
FACT_ROLES.update(return_reason={"return_reason"}, item_group={"item_group"}, channel={"channel"},
                  order_time={"order_time"}, customer_rating={"customer_rating"},
                  supplier_rating={"supplier_rating"}, item_rating={"item_rating"},
                  medical_suitability={"medical_suitability"})
IDENTITY_ROLES = {"item_name", "item_id", "alias_names", "customer_name", "customer_id",
                  "supplier_name", "supplier_id", "staff", "staff_id", "staff_aliases"}
CATEGORY_ROLES = {"customer_group", "item_group"}

CUSTOMER_GROUP_NOUN = r"(?:nhom khach(?: hang)?|khach(?: hang)? (?:thuoc )?nhom)\b"
STAFF_SKILL = r"(?:lanh nghe|gioi nghe|thanh thao|tay nghe(?: cao)?) nhat"
STAFF_ROLE = r"(?:nhan vien|tho)"
STAFF_COHORT = r" trong (?:so |doi |nhom |cac )?" + STAFF_ROLE + r"\b"
CUSTOMER_COHORT = r"trong (?:so |cac )?khach(?: hang)?\b"
CUSTOMER_RATING = r"(?:than thien|trung thuc|kho tinh) nhat"

PREDICATES = {
    "member_registration": r"(?:bao nhieu|so luong|tong so) (?:khach(?: hang)? )?(?:dang ky )?thanh vien moi\b",
    "customer_address": r"khach(?: hang)? (?:o (?:duong|dia chi) |duong )|dia chi (?:cua )?khach(?: hang)?",
    "customer_gender": r"khach(?: hang)? (?:nam|nu)\b|gioi tinh (?:cua )?khach(?: hang)?",
    "customer_group": CUSTOMER_GROUP_NOUN,
    "payment_method": LABELS["payment_method"],
    "staff": r"(?:(?:theo|cua)(?: tung| moi)? )" + LABELS["staff"] +
             r"|" + LABELS["staff"] + r" (?:nao|gioi nhat|cham chi nhat)",
    "item_group": r"nhom (?!khach\b|tuoi\b|no\b|bao nhieu\b|nao\b|nay\b|kia\b|do\b)[a-z]",
    "channel": r"ban tai quay|ban qua dien thoai|ban tai tiem|kenh ban",
    "order_time": r"(?:may|bao nhieu) gio|gio nao",
    "cancellation_reason": r"huy(?: don)? (?:chu yeu )?vi|ly do huy|nguyen nhan huy",
    "return_reason": r"tra(?: lai)?(?: hang| mon)? (?P<because>vi)\b|ly do tra|nguyen nhan tra",
    "staff_rating": r"(?:nhan vien|tho)\b[^?;.]{0,60}\b(?:than thien|nhiet tinh) nhat",
    "customer_rating": r"khach(?: hang)?\b[^?;.]{0,40}\b" + CUSTOMER_RATING,
    "supplier_rating": r"nha cung cap (?:uy tin|dang tin cay)",
    "item_rating": r"(?:mat hang|san pham)\b[^?;.]{0,30}\b(?:chat luong tot|ngon) nhat",
    "medical_suitability": (
        r"(?:phu hop|an toan|nen dung|dung duoc|uong duoc) (?:cho |voi )?"
        r"(?:ba bau|phu nu mang thai|thai ky)\b|"
        r"(?:ba bau|phu nu mang thai|thai ky)(?: co)? (?:nen dung|nen uong|dung duoc|uong duoc)\b|"
        r"(?:ba bau|phu nu mang thai|thai ky)(?: co)? (?:dung|uong|su dung)\b"
        r"[^?;.]{0,160}\b(?:duoc khong|an toan|phu hop)"),
}

EXTRA_PREDICATES = {
    "payment_method": r"(?:tra|thanh toan) bang (?:cod|vi dien tu|tien mat|chuyen khoan|cash|transfer|ewallet)\b",
    "customer_rating": r"(?:ai|nguoi nao)\s+" + CUSTOMER_RATING + r"\s+" + CUSTOMER_COHORT,
    "staff_rating": r"(?:" + STAFF_ROLE + r" nao|(?:tim|chon|cho biet) " + STAFF_ROLE + r")\b[^?;.]{0,40}\b" + STAFF_SKILL
                    + r"|" + STAFF_ROLE + r" " + STAFF_SKILL + r"\b[^?;.]{0,60}\bla ai\b"
                    + r"|(?:ai|nguoi nao)\b[^?;.]{0,40}\b" + STAFF_SKILL + STAFF_COHORT
                    + r"|" + STAFF_SKILL + STAFF_COHORT + r"[^?;.]{0,20}\bla ai\b",
}


def _text(value):
    return strip_accents(value).lower()


def _field_text(value):
    return _text(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", value).replace("_", " "))


def _request_text(text):
    """Discard explicit notes/reporters while retaining original character offsets."""
    for pattern in (
        r"\b(?:ghi chu|luu y)\s*:[^;?.\n]*(?:[;.]|$)",
        r"^\s*theo\b[^,;?.\n]*[,;]",
        r"^\s*[^,;?.\n]*?\b(?:hoi|muon biet|yeu cau)\b",
    ):
        text = re.sub(pattern, lambda m: " " * len(m.group()), text)
    return text


def _new_request_text(text, original):
    """Scope only new request phrases; excluding a row cohort still needs its facts."""
    active = text.rstrip(" .?!;\r\n\t")
    boundaries = list(re.finditer(r"[!?;\n]|\.(?=\s)", active))
    if boundaries:
        start = boundaries[-1].end()
        text = " " * start + text[start:]
    exclusion = r"\b(?:khong xet viec|dung (?:xet|so sanh|hoi))\b[^,;?.\n]*(?:[,;.]|$)"

    def discard_excluded(match):
        # Accent folding conflates the directive đừng with dùng/đúng.
        if original[match.start():match.start() + 4].lower() in {"dùng", "đúng"}:
            return match.group()
        return " " * len(match.group())

    text = re.sub(exclusion, discard_excluded, text)
    return text


def _question_span(question, fact, *, masked_question=None):
    text = _text(question if masked_question is None else masked_question)
    # Match a complete attribute request, not an incidental mention in another task.
    request = r"\s*(?:(?:cho biet|liet ke|what is|show) )?" + LABELS[fact] + r"(?: la gi)?[?.]?\s*"
    if len(text) != len(question):
        return []
    # Check the original wording first: stripping a reporter such as "không
    # hỏi" must never turn the following attribute into a positive requirement.
    if re.search(r"\b(?:khong can|khong(?: (?:muon|can|dinh))? hoi|(?:chang|chua) hoi|"
                 r"bo qua|khong quan trong|ghi chu nhac|without|do not)\b", text):
        return []
    text = _request_text(text)
    if fact == "customer_rating" and re.search(PREDICATES["staff_rating"], text):
        return []
    standalone = bool(re.fullmatch(request, text))
    if not standalone and fact in {"customer_group", "item_group"}:
        noun = CUSTOMER_GROUP_NOUN if fact == "customer_group" else r"nhom(?: (?:hang|san pham|mat hang))?"
        relative = r"(?:co|da|chua|mua|ban|chi tieu)\b|(?:tu|tren|duoi|it nhat|toi thieu|toi da)\s+\d"
        if re.search(r"\b" + noun + r"\s+(?:" + relative + r")", text):
            return []
    if not standalone and fact == "order_time":
        if (re.search(r"\b(?:mat|keo dai|bao lau|giao|van chuyen|nhap|tra hang|tra lai)\b", text) or
                not re.search(r"\b(?:ban|mua|dong khach|dat|don|hoa don)\b", text)):
            return []
    if fact == "member_registration":
        # Certify only a single positive count request. Other source facts keep
        # their existing request grammar; unsupported residual wording is unknown.
        if standalone:
            return []
        text = _new_request_text(text, question)
        population = r"(?:khach(?: hang)? )?(?:dang ky )?thanh vien moi"
        temporal = (r"(?:trong )?(?:hom (?:nay|qua)|tuan (?:nay|truoc)|"
                    r"thang (?:nay|truoc|(?:1[0-2]|0?[1-9])(?:/(?:\d{4}|\d{2})| nam \d{4})?)|"
                    r"quy (?:nay|truoc|[1-4](?:/(?:\d{4}|\d{2})| nam \d{4})?)|nam (?:nay|truoc|\d{4}))")
        tail = r"(?: " + temporal + r")?"
        command = r"(?:cho(?: toi)? biet|tinh|dem) "
        cardinal = r"(?:co )?bao nhieu " + population
        nominal = r"(?:so luong|tong so) " + population
        request = (r"(?:(?:" + command + r")?" + cardinal + tail + r"|" +
                   command + nominal + tail + r"|" + nominal + tail + r" la bao nhieu)")
        if not re.fullmatch(r"\s*(?:" + temporal + r"\s*,?\s*)?" + request + r"\s*[?.!]?\s*", text):
            return []
    pattern = LABELS[fact] if standalone else PREDICATES.get(fact)
    if not pattern:
        return []
    matches = list(re.finditer(r"\b(?:" + pattern + r")", text))
    if not standalone and fact in EXTRA_PREDICATES:
        scoped = _new_request_text(text, question)
        matches += list(re.finditer(r"\b(?:" + EXTRA_PREDICATES[fact] + r")", scoped))
        matches.sort(key=lambda match: match.start())
    if fact == "item_group":
        customers = list(re.finditer(r"\b" + CUSTOMER_GROUP_NOUN, text))
        matches = [m for m in matches if not any(c.start() < m.end() and m.start() < c.end() for c in customers)]
    if fact == "customer_group":
        # A demographic cohort need not be a recorded catalogue classification.
        matches = [m for m in matches if not re.match(r"\s+(?:nam|nu)\b", text[m.end():])]
        derived = (r"\s+(?:tuoi no\b|(?:no|tuoi)\s+(?:tu|tren|duoi|it nhat|toi da|toi thieu|hon|kem|\d+)\b|"
                   r"theo\s+(?:so|tong|tuoi|no|muc|chi tieu|doanh thu)\b)")
        matches = [m for m in matches if not (m.group().startswith("khach") and re.match(derived, text[m.end():]))]
    for match in matches:
        if fact == "return_reason" and not standalone and match.group("because"):
            # Accent folding conflates causal vì with wallet ví.
            token = question[match.start("because"):match.end("because")].lower()
            if token != "vì" and (token != "vi" or re.match(r"\s+dien\s+tu\b", text[match.end():])):
                continue
        start, end = match.span()
        return [{"source": "question", "start": start, "end": end, "text": question[start:end]}]
    return []


def requested_source_facts(question):
    """Independently bound source requirements, never model-proposed absences."""
    return [fact for fact in sorted(FACTS) if _question_span(question, fact)]


def _reason_request(question, fact, masked):
    """Bind a closed request frame; a count word in a declaration is not proof."""
    text = _text(masked)
    if len(text) != len(question):
        return []
    text = _new_request_text(_request_text(text), question)
    values = text
    for quoted in re.finditer(r'"[^"\n]*"|“[^”\n]*”|\'[^\'\n]*\'', question):
        text = text[:quoted.start()] + ' ' * len(quoted.group()) + text[quoted.end():]
    if re.search(r'\b(?:cot|truong|cum|chuoi|tieu de|nhac den|ghi chu|da co san|da duoc ghi)\b', text):
        return []
    from src.plan.intent import _question_semantics
    period = _question_semantics(text)['fields']['period']
    if period['state'] == 'known':
        for evidence in period['evidence']:
            if evidence.get('source') != 'question':
                continue
            start, end = evidence['start'], evidence['end']
            preposition = re.search(r'\b(?:trong|vao)\s*$', text[:start])
            start = preposition.start() if preposition else start
            text = text[:start] + ' ' * (end - start) + text[end:]
            values = values[:start] + ' ' * (end - start) + values[end:]
    standalone = r'\s*(?:(?:cho biet|liet ke|what is|show) )?' + LABELS[fact] + r'(?: la gi)?[?.]?\s*'
    population = r'(?:don(?: hang)?|hoa don|phieu|mon|thiet bi)(?: khach(?: hang)?)?(?: da)?(?: bi)?\s*'
    nominal = r'(?:so(?: luong)?|tong so) '
    frames = (r'\s*(?:co )?(?P<query>bao nhieu|may) ' + population,
              r'\s*(?P<query>dem|tinh) (?:' + nominal + r')?' + population)
    accented = {'may': {'mấy', 'may'}, 'dem': {'đếm', 'dem'}, 'tinh': {'tính', 'tinh'}}
    spans = _question_span(question, fact, masked_question=text)
    for span in spans:
        left = text.rfind(',', 0, span['start']) + 1
        right = text.find(',', span['end'])
        right = len(text) if right < 0 else right
        if re.fullmatch(standalone, text[left:right]):
            return [span]
        if not re.search(r'\bvi\s*$', _text(span['text'])):
            continue
        prefix, tail = text[left:span['start']], text[span['end']:right]
        # Excluding reason-qualified rows owns the following remaining aggregate;
        # an incidental/declarative exclusion does not prove this dependency.
        exclusion = r'\s*khong xet (?:cac )?' + population
        remaining = (r'\s*(?:tong\s+)?(?:doanh\s+thu|so(?:\s+luong)?\s+don(?:\s+hang)?)'
                     r'\s+(?:cua\s+)?(?:cac\s+don(?:\s+hang)?\s+)?con\s+lai'
                     r'\s+(?:la\s+)?bao\s+nhieu\s*[?.!]*\s*')
        if (re.fullmatch(exclusion, prefix) and right < len(text)
                and re.fullmatch(remaining, text[right + 1:])
                and re.fullmatch(r'[\w\s-]*', tail)
                and re.search(r'\w', values[span['end']:right])):
            return [span]
        ending = re.search(r'(?:\bla\s+)?\bbao nhieu\s*[?.!]*\s*$', tail)
        match = next((m for frame in frames if (m := re.fullmatch(frame, prefix))), None)
        if match is not None:
            token = match['query']
            original = question[left + match.start('query'):left + match.end('query')].lower()
            if token in accented and original not in accented[token]:
                continue
        elif not (ending and re.fullmatch(r'\s*' + nominal + population, prefix)):
            continue
        value_end = span['end'] + ending.start() if ending else right
        if re.search(r'\w', values[span['end']:value_end]) and re.fullmatch(r'[\w\s-]*[?.!]*\s*', tail):
            return [span]
    return []


def _mask_source_identities(question, identities, fact):
    """Literal source names and codes cannot themselves request an attribute."""
    text = _text(question)
    if len(text) != len(question):
        return question, []
    words = list(re.finditer(r"\w+", text))
    tokens = [m.group() for m in words]
    masked, evidence = list(question), []
    for i, token in enumerate(tokens):
        for identity, table, column, role, value in identities.get(token, ()):
            if role in CATEGORY_ROLES and role in FACT_ROLES[fact]:
                continue
            if tuple(tokens[i:i + len(identity)]) != identity:
                continue
            start, end = words[i].start(), words[i + len(identity) - 1].end()
            literal = re.findall(r"\w+", unicodedata.normalize("NFC", value).casefold())
            actual = [unicodedata.normalize("NFC", question[m.start():m.end()]).casefold()
                      for m in words[i:i + len(identity)]]
            # ASCII wording stays ambiguous; two explicit, conflicting accents
            # cannot prove that a predicate is the same literal source name.
            if any(a != b and _text(a) != a and _text(b) != b for a, b in zip(actual, literal)):
                continue
            masked[start:end] = " " * (end - start)
            evidence.append({"source": "raw_entity_identity", "table": table, "column": column, "role": role,
                             "value": value, "start": start, "end": end})
    return "".join(masked), evidence


def _documented_catalog(readme, table, roles, sheet):
    required = {"item_id", "item_name"}
    if not required <= set(roles.values()) or "order_id" in roles.values():
        return False
    if sheet is None:
        readme = {**readme, "columns": [c for c in readme["columns"] if c["sheet"] is None]}
    sources = table.get("source_identities", [])
    for source in sources:
        descriptions = _descs(readme, source["declared"], sheet)
        bound = {role for column, role in roles.items()
                 if desc_role(descriptions.get(norm(column))) == role
                 or role == "item_name" and desc_role(descriptions.get(norm(column))) == "name"}
        if not required <= bound:
            return False
    return bool(sources)


def _rating_request(question, fact, masked_question, profile):
    """Prove one actual rating ask, without interpreting unexplained residue."""
    text = _text(masked_question)
    if len(text) != len(question):
        return []
    standalone = r"\s*(?:cho biet|liet ke|show) " + LABELS[fact] + r"[?.]?\s*"
    if match := re.fullmatch(standalone, text):
        return [{"source": "question", "start": match.start(), "end": match.end(), "text": question[match.start():match.end()]}]
    roles = {"staff_rating": r"(?:nhan vien|tho)", "customer_rating": r"khach(?: hang)?",
             "supplier_rating": r"nha cung cap", "item_rating": r"(?:mat hang|san pham)"}
    properties = {"staff_rating": r"(?:than thien|nhiet tinh|lanh nghe|gioi nghe|thanh thao|tay nghe(?: cao)?) nhat",
                  "customer_rating": CUSTOMER_RATING,
                  "supplier_rating": r"(?:uy tin|dang tin cay)(?: nhat)?",
                  "item_rating": r"(?:chat luong tot|ngon) nhat"}
    bridge = r"(?:(?:co|phuc vu(?: khach(?: hang)?)?|lam viec)\s+)?" if fact == "staff_rating" else ""
    item_identity = re.search(r"\bla gi(?=\s*[?.!]*\s*$)", text) if fact == "item_rating" else None
    if item_identity:
        bridge = r"(?:co\s+)?"
    matches = list(re.finditer(r"\b" + roles[fact] + r"\s+(?:(?P<which>nao)\s+)?" + bridge + properties[fact] + r"\b", text))
    if fact == "staff_rating":
        matches += list(re.finditer(r"\b(?:nguoi\s+)?" + STAFF_SKILL + STAFF_COHORT, text))
    if fact == "customer_rating":
        matches += list(re.finditer(r"\b" + CUSTOMER_COHORT + r"\s*,?\s*(?P<which>ai|nguoi nao)\s+" + properties[fact], text))
        matches += list(re.finditer(r"\b(?P<which>ai|nguoi nao)\s+" + properties[fact] + r"\s+" + CUSTOMER_COHORT, text))
    if len(matches) != 1:
        return []
    row = matches[0]
    before = re.search(r"\b(?:ai|nguoi nao)\s+(?:la\s+)?$", text[:row.start()])
    after = re.compile(r"\b(?:la\s+)?(?:ai|nguoi nao)\b").search(text, row.end())
    if item_identity and row.end() <= item_identity.start() and not (row.groupdict().get('which') or before or after):
        after = item_identity
    command = re.match(r"\s*(?:(?P<use_data>dung (?:so lieu|du lieu|bao cao) de)\s+)?(?:tim|chon|cho biet|liet ke)\b", text)
    if command and command['use_data'] and question[command.start('use_data'):command.start('use_data')+4].lower() != 'dùng':
        command = None
    if not (row.groupdict().get('which') or before or after or command):
        return []
    proof = [match for match in (row, before, after, command) if match is not None]
    if any(match.start() < quoted.end() and quoted.start() < match.end()
           for quoted in re.finditer(r'"[^"\n]*"|“[^”\n]*”|\'[^\'\n]*\'|‘[^’\n]*’|`[^`\n]*`|«[^»\n]*»', question)
           for match in proof):
        return []
    # This is independent deterministic question evidence, never model intent.
    from src.plan.intent import _question_semantics
    period = _question_semantics(masked_question, profile)["fields"]["period"]
    residual = list(text)
    for match in proof:
        residual[match.start():match.end()] = " " * len(match[0])
    if period.get("state") == "known":
        for span in period.get("evidence", []):
            if span.get("source") == "question":
                residual[span['start']:span['end']] = " " * (span['end'] - span['start'])
    for i in range(min(match.start() for match in proof)):
        if residual[i] == ',':
            residual[i] = ' '
    remaining = ''.join(residual).strip().rstrip('?.!').strip()
    neutral = r"(?:xem|giup|minh|toi|quan|ban|nhi|nhe|nha|cua\s+hang|cua|tiem|shop|trong|vao|la|thi)"
    if remaining and not re.fullmatch(neutral + r"(?:\s+" + neutral + r")*", remaining):
        return []
    return [{"source": "question", "start": match.start(), "end": match.end(),
             "text": question[match.start():match.end()]} for match in proof]


def _column_contract(column, roles, *, documented_catalog=False):
    """Proof-only types for explicit roles and narrowly named export metadata."""
    role, name = roles.get(column), _field_text(column)
    if role in {"qty", "qty_base", "amount", "unit_price", "price", "cost", "stock", "factor", "line_no",
                "order_gross", "order_discount", "order_total", "paid", "debt_left", "debt_days",
                "line_discount", "import_total", "import_price", "import_amount", "pay_amount", "delivery_batch"}:
        return "number"
    if role in {"ordered_at", "created_at", "imported_at", "paid_at", "delivery_date", "due_date",
                "price_from", "date"}:
        return "date"
    if role == "order_time":
        return "clock"
    if role in {"order_id", "item_id", "customer_id", "supplier_id", "staff_id", "payment_id", "import_id", "plate", "creator"}:
        return "identifier"
    if role == "phone":
        return "phone"
    if role in {"status_raw", "import_status", "payment_method"}:
        return role
    catalog = {"item_id", "item_name"} & set(roles.values()) and "order_id" not in roles.values()
    customer = {"customer_id", "customer_name"} <= set(roles.values()) and "order_id" not in roles.values()
    if catalog:
        if name == "dinh muc ton toi da" and documented_catalog:
            return "catalog_max_stock_integer"
        if name in {"ma barcode", "ma vach ean", "barcode", "ean"}:
            return "barcode"
        if name in {"ton lon nhat", "ton nho nhat", "dinh muc ton toi thieu"}:
            return "nonnegative_integer"
        if name in {"duoc ban truc tiep", "dang kinh doanh"}:
            return "boolean"
        if name == "loai hang hoa":
            return "goods_or_service"
    if customer:
        if name == "loai hinh khach":
            return "individual_or_company"
        if name in {"tong diem", "diem tich luy"}:
            return "nonnegative_integer"
        if name in {"ngay sinh", "sinh nhat"}:
            return "date"
        if name in {"ma so thue", "mst"}:
            return "tax_identifier"
    return None


def _valid_column_value(contract, value):
    from src.agent.canonical import STATUS_RULES, parse_date, parse_number

    if contract == "catalog_max_stock_integer":
        return bool(re.fullmatch(r"[0-9]+(?:\.0+)?", str(value)))
    text = _text(str(value)).strip()
    if contract == "nonnegative_integer":
        return bool(re.fullmatch(r"\d+(?:\.0+)?", text))
    if contract == "number":
        parsed = parse_number(value)
        return bool(parsed is not None and parsed[1] is None and math.isfinite(parsed[0]))
    if contract == "date":
        clock = r"(?:[ t]\d{1,2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?)?"
        whole = (r"(?:\d{4}-\d{1,2}-\d{1,2}" + clock + r"|\d{1,2}[/.-]\d{1,2}[/.-]\d{4}"
                 + clock + r"|\d{1,2}\s+thg\s+\d{1,2}\s+\d{4}|\d{5}(?:\.0+)?)")
        return bool(re.fullmatch(whole, text)) and parse_date(value, allow_serial=True) is not None
    if contract == "clock":
        return bool(re.fullmatch(r"(?:[01]?\d|2[0-3])(?::[0-5]\d){1,2}(?:\.\d+)?", text))
    if contract in {"barcode", "tax_identifier"}:
        return bool(re.fullmatch(r"\d{8,14}(?:\.0+)?", text))
    if contract == "boolean":
        return text in {"0", "1", "0.0", "1.0", "true", "false"}
    if contract == "goods_or_service":
        return text in {"hang hoa", "dich vu"}
    if contract == "individual_or_company":
        return text in {"ca nhan", "doanh nghiep"}
    if contract == "payment_method":
        return text in {"tien mat", "chuyen khoan", "vi dien tu", "thu ho (cod)", "ghi no",
                        "cash", "transfer", "ewallet", "cod", "debt"}
    if contract in {"status_raw", "import_status"}:
        statuses = {s for _, names in STATUS_RULES for s in names} | {"dang hoat dong", "ngung hoat dong", "da nhap hang"}
        return bool(re.fullmatch(r"(?:da )?(?:" + "|".join(map(re.escape, statuses)) + r")(?: don)?", text))
    if contract == "identifier":
        return bool(re.fullmatch(r"[a-z0-9][a-z0-9._/-]{0,63}", text))
    if contract == "phone":
        return bool(re.fullmatch(r"\+?[\d ().-]{7,24}", text)) and 7 <= sum(c.isdigit() for c in text) <= 15
    return False


@lru_cache(maxsize=32)
def _raw_inventory(db_path, readme_text, signature):
    """Cache source-only evidence; request spans and decisions stay per question."""
    meta = load_meta(Path(db_path))
    tables = [t for t in meta["tables"] if t["name"] != "calendar"]
    columns, stats, evidence, note_domains, identities, contracts = {}, {}, [], {}, {}, {}
    con = connect_ro(db_path)
    try:
        if {r[0] for r in con.execute("SHOW TABLES").fetchall()} - {"calendar"} != {t["name"] for t in tables}:
            raise ValueError("source_inventory_mismatch")
        headers = {t["name"]: [c[0] for c in con.execute(f'SELECT * FROM {_q(t["name"])} LIMIT 0').description]
                   for t in tables}
        readme = parse_readme(readme_text)
        sheets = table_sheets(meta)
        roles = column_roles(readme, headers, table_sources(meta), sheets)
        for table in tables:
            cursor = con.execute(f'SELECT * FROM {_q(table["name"])}')
            generated = {"_source", "_sheet", "_row_kind", "_status", "_dup", "_filled"}
            for section in ("columns", "order_dates"):
                for info in table.get("quality", {}).get(section, {}).values():
                    generated.update(info[key] for key in ("canonical", "unit_column") if key in info)
            names = [c[0] for c in cursor.description]
            columns[table["name"]] = [c for c in names if c not in generated]
            counts = {c: 0 for c in columns[table["name"]]}
            documented_catalog = _documented_catalog(readme, table, roles.get(table["name"], {}),
                                                      sheets.get(table["name"]))
            contracts[table["name"]] = {
                c: {"contract": contract, "invalid": False}
                for c in counts if (contract := _column_contract(c, roles.get(table["name"], {}),
                                                               documented_catalog=documented_catalog)) is not None}
            domains = {c: set() for c in counts if re.search(
                r"\b(?:note|comment|ghi chu|luu y|dien giai|description|noi dung)\b", _field_text(c))}
            entities = {c: set() for c in counts
                        if roles.get(table["name"], {}).get(c) in IDENTITY_ROLES | CATEGORY_ROLES}
            count = 0
            while batch := cursor.fetchmany(4096):
                count += len(batch)
                for row in batch:
                    for col, value in zip(names, row):
                        if col in counts and value is not None and str(value).strip():
                            counts[col] += 1
                            proof = contracts[table["name"]].get(col)
                            if proof and not proof["invalid"] and not _valid_column_value(proof["contract"], value):
                                proof["invalid"] = True
                            if col in domains and len(domains[col]) <= 4096:
                                domains[col].add(str(value).strip())
                            if col in entities:
                                entities[col].add(str(value).strip())
            if count != table["rows"]:
                raise ValueError("source_row_count_mismatch")
            stats[table["name"]] = counts
            note_domains[table["name"]] = domains
            for column, values in entities.items():
                for value in sorted(values):
                    labels = (re.split(r"[,;|\n]", value)
                              if roles[table["name"]][column] in {"alias_names", "staff_aliases"} else [value])
                    for label in labels:
                        tokens = tuple(re.findall(r"\w+", _text(label)))
                        if tokens:
                            identities.setdefault(tokens[0], []).append((tokens, table["name"], column,
                                                                         roles[table["name"]][column], label))
            evidence.append({"source": "raw_inventory", "table": table["name"], "rows": count,
                             "columns": columns[table["name"]], "nonblank": counts,
                             "identities": table["source_identities"]})
    finally:
        con.close()
    return columns, stats, evidence, note_domains, identities, contracts


def _closed_note_domain(values, descriptions, roles):
    """Only whole status/import/payment annotations under a bound source contract."""
    if not values or len(values) > 4096:
        return None
    normalized = {_text(v).strip() for v in values}
    status_contract = any(re.search(r"\b(?:trang thai|huy|dang giao|tra lai|tra hang)\b", _text(d["description"]))
                          for d in descriptions)
    if status_contract:
        from src.agent.canonical import STATUS_RULES
        statuses = {s for _, names in STATUS_RULES for s in names} | {"chua giao"}
        if normalized <= statuses:
            return "README-declared status annotations only"
    if normalized == {"nhap dau ky"} and {"import_id", "imported_at"} <= set(roles.values()):
        return "declared import ledger; opening-inventory annotation only"
    debt_contract = "order_id" in roles.values() and any(
        re.search(r"\b(?:no|cong no|con thieu)\b", _text(d["description"])) for d in descriptions)
    if debt_contract:
        money = r"\d+(?:[.,]\d+)*(?:\s*(?:tr\d{0,3}|nghin|ngan|k|dong|d))?"
        amount = r"(?:khach )?(?:dua truoc|tra(?: truoc)?|ck|chuyen khoan|con thieu|thieu lai|ghi so|ghi no|no) " + money
        settled = r"(?:khach )?(?:da )?(?:tra (?:du|het)(?: roi)?|(?:ck|chuyen khoan) du(?: roi)?)"
        owing = r"(?:(?:ghi )?no(?: ca don)?|ghi so|con lai ghi (?:so|no)|chua tra)"
        clause = r"(?:" + amount + r"|" + settled + r"|" + owing + r")"
        if (all(re.fullmatch(clause + r"(?:\s*[,;]\s*" + clause + r")*", value) for value in normalized)
                and all(_valid_column_value("number", re.sub(r"\b(?:nghin|ngan)\b", "k", match[0]))
                        for value in normalized for match in re.finditer(money, value))):
            return "README-declared debt/payment annotations only"
    return None


def verify_source_fact(question, fact, *, db_path, readme_text, profile):
    """Return an auditable certificate; only ``absent`` authorizes an answer.

    Structured requirements use a complete closed raw inventory. Legacy standalone
    attribute requests require an explicit README negative. Nonempty raw fields
    override profile omissions; unclassified text and incomplete sources stay unknown.
    """
    cert = {"fact": fact, "question_evidence": [], "source_evidence": [], "decision": "unknown", "reason": "unproven"}

    def done(decision, reason):
        cert.update(decision=decision, reason=reason)
        return cert

    if not isinstance(fact, str) or fact not in FACTS:
        return done("unknown", "unsupported_fact")
    if fact in RATING_FACTS | REASON_FACTS:
        cert["question_matches"] = False
    cert["question_evidence"] = _question_span(question, fact)
    if not cert["question_evidence"]:
        return done("unbound", "original_question_does_not_request_fact")
    if not db_path or not readme_text or profile.get("source_errors") or profile.get("unmatched_declared_sources"):
        return done("unknown", "incomplete_source_contract")
    try:
        db_path = Path(db_path)
        if not db_path.is_file():
            return done("unknown", "unreadable_source")
        meta = load_meta(db_path)
        digest = hashlib.sha256(readme_text.encode()).hexdigest()
        if not any(isinstance(f, list) and len(f) == 3 and f[0] == "README.md" and f[2] == digest
                   for f in meta.get("fingerprint", [])):
            return done("unknown", "source_contract_fingerprint_mismatch")
        declared = set(declared_files(readme_text))
        tables = [t for t in meta["tables"] if t["name"] != "calendar"]
        identities = [i for t in tables for i in t.get("source_identities", [])]
        if (not tables or not declared or meta.get("unmatched_declared_sources") or
                any(not t.get("source_identities") for t in tables) or
                any(not i.get("declared") for i in identities) or
                {i["declared"] for i in identities} != declared):
            return done("unknown", "incomplete_source_inventory")
        if any(Path(i["extracted"]).suffix.lower() not in {".csv", ".xlsx", ".xls", ".sqlite", ".db", ".sqlite3"} for i in identities):
            return done("unknown", "free_text_source")
        meta_path = db_path.with_suffix(".meta.json")
        signature = (db_path.stat().st_mtime_ns, db_path.stat().st_size,
                     meta_path.stat().st_mtime_ns, meta_path.stat().st_size)
        columns, nonblank, evidence, note_domains, identities, contracts = _raw_inventory(str(db_path.resolve()), readme_text, signature)
        cert["source_evidence"].extend(evidence)
        masked, entities = _mask_source_identities(question, identities, fact)
        if entities:
            cert["source_evidence"].extend(entities)
            cert["question_evidence"] = _question_span(question, fact, masked_question=masked)
            if not cert["question_evidence"]:
                return done("unbound", "fact_mention_overlaps_literal_source_entity")
        if fact in RATING_FACTS:
            request = _rating_request(question, fact, masked, profile)
            if not request:
                return done("unbound", "qualitative_request_not_independently_bound")
            cert["question_matches"] = True
            cert["request_evidence"] = request
        elif fact in REASON_FACTS:
            request = _reason_request(question, fact, masked)
            if not request:
                return done("unbound", "reason_request_not_independently_bound")
            cert["question_matches"] = True
            cert["request_evidence"] = request
        readme = parse_readme(readme_text)
        roles = column_roles(readme, columns, table_sources(meta), table_sheets(meta))
        declared_by_table = {t["name"]: {i["declared"] for i in t["source_identities"]} for t in tables}
        opaque = False
        recorded_blank = False
        closed_columns = set()
        for table, cols in columns.items():
            documented = {c["column"] for c in readme["columns"] if c["file"] in declared_by_table[table] and c["description"]}
            for column in cols:
                role = roles.get(table, {}).get(column)
                if role in FACT_ROLES[fact] or re.search(r"\b" + FIELD_PATTERNS[fact] + r"\b", _field_text(column)):
                    count = nonblank[table][column]
                    cert["source_evidence"].append({"source": "raw_field", "table": table, "column": column,
                                                    "role": role, "nonblank": count})
                    if count:
                        return done("present", "recorded_field_overrides_absence_claim")
                    recorded_blank = True
                    continue
                if not nonblank[table][column]:
                    if contracts[table].get(column, {}).get("contract") == "catalog_max_stock_integer":
                        opaque = True
                    continue
                descriptions = [c for c in readme["columns"]
                                if c["file"] in declared_by_table[table] and c["column"] == column]
                values = note_domains[table].get(column)
                closed = _closed_note_domain(values, descriptions, roles.get(table, {})) if values else None
                if closed:
                    closed_columns.add((table, column))
                    cert["source_evidence"].append({"source": "closed_note_domain", "table": table,
                        "column": column, "distinct": len(values), "sha256": hashlib.sha256(
                            "\n".join(sorted(values)).encode()).hexdigest(), "contract": closed,
                        "README_columns": descriptions})
                    continue
                if column not in documented or role in {None, "note"} or re.search(r"\b(?:note|comment|ghi chu|noi dung|description)\b", _text(column)):
                    proof = contracts[table].get(column)
                    if proof and not proof["invalid"]:
                        cert["source_evidence"].append({"source": "closed_column_contract", "table": table,
                            "column": column, "role": role, "contract": proof["contract"],
                            "validated_nonblank": nonblank[table][column]})
                        continue
                    opaque = True
        # A coarse role such as customer_name must not hide another fact recorded
        # in that same cell. Descriptions are part of the source contract too.
        for column in readme["columns"]:
            description = _text(column["description"])
            related = re.search(r"\b" + FIELD_PATTERNS[fact] + r"\b", description.replace("_", " "))
            populated = any(nonblank[table].get(column["column"], 0) for table in columns
                            if column["file"] in declared_by_table[table] and (table, column["column"]) not in closed_columns)
            if not populated:
                continue
            if (related or
                    re.search(r"\b(?:ghi chung|thong tin khac|tu do|tuy y|free text|ghi chu)\b", description)):
                cert["source_evidence"].append({"source": "README_column", **column})
                return done("unknown", "documented_fact_or_mixed_content")
        if opaque:
            return done("unknown", "opaque_or_free_text_columns")
        if fact == "order_time":
            # A raw order-date cell can carry its clock even without a separate
            # hour column. No date-only value coverage has been proved here.
            order_dates = [{"source": "raw_order_date", "table": table, "column": column,
                            "role": roles.get(table, {}).get(column), "nonblank": nonblank[table][column]}
                           for table, cols in columns.items() for column in cols
                           if roles.get(table, {}).get(column) in {"ordered_at", "date"} and nonblank[table][column]]
            if order_dates:
                cert["source_evidence"].extend(order_dates)
                return done("unknown", "raw_order_date_may_include_clock_values")
        if recorded_blank:
            if fact == "member_registration":
                return done("unknown", "recorded_registration_dates_missing")
            cert["source_state"] = "recorded_but_all_blank"
            return done("absent", "required_fact_has_no_usable_values_in_complete_inventory")
        # Whole-line matching excludes scoped/qualified negatives (e.g. only in 2025).
        pattern = r"\s*(?:-\s*)?(?:du lieu|he thong|cua hang) khong (?:ghi|luu|ghi nhan) " + LABELS[fact] + r"[.]?\s*"
        for line_no, line in enumerate(readme_text.splitlines(), 1):
            if re.fullmatch(pattern, _text(line)):
                cert["source_evidence"].append({"source": "README.md", "line": line_no, "text": line, "sha256": digest})
                return done("absent", "explicit_global_absence_with_complete_readable_inventory")
        # Structured predicates/rankings can use the complete closed field inventory.
        # Legacy standalone attribute requests retain their explicit-negative contract.
        if fact == "member_registration":
            return done("unknown", "no_explicit_registration_absence_proof")
        standalone = r"\s*(?:(?:cho biet|liet ke|what is|show) )?" + LABELS[fact] + r"(?: la gi)?[?.]?\s*"
        if not re.fullmatch(standalone, _text(question)):
            cert["source_state"] = "absent_from_closed_schema"
            return done("absent", "required_fact_absent_from_complete_closed_inventory")
        return done("unknown", "no_explicit_absence_proof")
    except Exception as exc:
        cert["source_evidence"].append({"source": "read_error", "error_type": type(exc).__name__})
        return done("unknown", "unreadable_or_malformed_source")
