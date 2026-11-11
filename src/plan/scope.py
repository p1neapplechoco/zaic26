"""Check source-backed entity scope without freezing a mistaken first plan."""
import re
import unicodedata

from src.evaluator import normalize_string
from src.plan.intent import PAYMENT_PAIR_METHODS, _period_identity, _without_period_spans, counter_revenue_share_month, plan_operation, walk_plans
from src.plan.schema import PlanError
from src.plan.semantic import fold


def _text(value, *, accents=False):
    text=normalize_string(value)
    text=re.sub(r'(?<=[^\W\d_])(?=\d)|(?<=\d)(?=[^\W\d_])',' ',text)
    for m in reversed(list(re.finditer(r'\bban so (?=\d)',fold(text)))):
        text=text[:m.start()+3]+' '+text[m.end():]
    return text if accents else fold(text)


def _matches(question, field, names, *, include_numeric=True):
    text=_text(question)
    spelling=_text(question,accents=True)
    if len(spelling)!=len(text):return []
    matches=[]
    idioms=[m.span() for m in re.finditer(r'\b(?:trung binh|binh quan)\b',text)]
    labels={}
    aliases = getattr(names, "counter_channel_aliases", ()) if field == "channel" else ()
    allow_counter = counter_revenue_share_month(question) if aliases else None
    for label,key in names.pairs.get(field,[]):
        if not include_numeric and isinstance(label, str) and label.isdecimal():
            continue
        if aliases and fold(label) in aliases and allow_counter is None:
            continue
        if _text(label):
            labels.setdefault((_text(label),key),[]).append(_text(label,accents=True).split())
    for (label,key),variants in labels.items():
        for m in re.finditer(r'(?<!\w)'+re.escape(label)+r'(?!\w)',text):
            if any(start<=m.start() and m.end()<=end for start,end in idioms):continue
            words=spelling[m.start():m.end()].split()
            if any(len(v)!=len(words) for v in variants):continue
            for i,word in enumerate(words):
                # Canonical unaccented keys cannot erase conflicting source accents.
                accented={v[i] for v in variants if v[i]!=fold(v[i])}
                if word!=fold(word) and accented and word not in accented:break
            else:
                matches.append((m.start(),m.end(),key))
    # "ruột" contained in "vá ruột" cannot authorize a replacement job.
    return sorted({(start,end,key) for start,end,key in matches if not any(
        a<=start and end<=b and (a<start or end<b) for a,b,_ in matches)})


def _mentions(question, field, names):
    return {key for _,_,key in _matches(question,field,names)}


def _included(question, field, names):
    text=_text(question)
    included=set()
    matches=_matches(question,field,names)
    for cue in re.finditer(r'\b(?:ke ca|bao gom)\b',text):
        pos=cue.end()
        for start,end,key in matches:
            if start<pos:continue
            # Inclusion applies to the following entity/list, not earlier
            # item scope or a job whose price includes labour and parts.
            if not re.fullmatch(r'(?:(?:ca|cac|nhung|dich vu|mat hang|mon|hang|va|cung|voi)\s*)*',text[pos:start].strip()):break
            included.add(key)
            pos=end
    return included


def _rows(plan, names):
    for path,leaf in walk_plans(plan or {}):
        if leaf.get('type') in {'unsupported','unanswerable'}:continue
        compare=leaf.get('compare') or {}
        for scope,filters in [('where',leaf.get('where') or [])]+[
                ('compare.'+key,compare.get(key) or []) for key in ('where','denom_where')]:
            for i,predicate in enumerate(filters):
                field=predicate['field']
                if field not in names.pairs:continue
                values=predicate['value'] if isinstance(predicate['value'],list) else [predicate['value']]
                for value in values:
                    if isinstance(value,str):yield field,value,f'{path}.{scope}[{i}]'


def _identities(field,value,names):
    try:return set(names.resolve(field,value))
    except PlanError:return set()


def _counter_share_matches(plan, month, names):
    where = plan.get("where") or []
    compare = plan.get("compare") or {}
    if (plan.get("type") != "percent" or plan.get("measure") != "revenue"
            or _period_identity(plan.get("period")) != {"kind": "month", "month": month}
            or any(plan.get(key) for key in ("by", "args", "having", "pick", "items"))
            or compare.get("kind") != "share" or compare.get("denom_where")
            or set(compare) - {"kind", "denom_where"} or len(where) != 1):
        return False
    predicate = where[0]
    value = predicate.get("value")
    op = predicate.get("op", "eq")
    if op == "in" and isinstance(value, list) and len(value) == 1:
        value, = value
        op = "eq"
    return (predicate.get("field") == "channel" and op == "eq" and isinstance(value, str)
            and _identities("channel", value, names) == {names.counter_channel})


def _ordered_payment_matches(plan, expected, names):
    items = plan.get("items") or []
    if set(plan) != {"type", "items"} or plan["type"] != "list" or len(items) != 2:
        return False
    for leaf, proved in zip(items, expected["items"], strict=True):
        where = leaf.get("where") or []
        if (leaf.get("type") != "number" or leaf.get("measure") != "revenue" or len(where) != 1
                or any(leaf.get(key) for key in ("by", "args", "pick", "having", "compare", "items"))):
            return False
        predicate, = where
        op, value = predicate.get("op", "eq"), predicate.get("value")
        if op == "in" and isinstance(value, list) and len(value) == 1:
            op, value = "eq", value[0]
        if (predicate.get("field") != "payment_method" or op != "eq" or not isinstance(value, str)
                or fold(value) not in PAYMENT_PAIR_METHODS
                or _identities("payment_method", value, names) != {proved["where"][0]["value"]}):
            return False
    return True


def _device_group_keys(filters, names):
    groups = [p for p in filters or [] if p["field"] == "item_group"]
    if len(groups) != 1 or groups[0].get("op", "eq") not in {"eq", "in"}:
        return set()
    values = groups[0]["value"] if groups[0].get("op") == "in" else [groups[0]["value"]]
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        return set()
    resolved = [_identities("item_group", value, names) for value in values]
    return set().union(*resolved) if all(len(keys) == 1 for keys in resolved) else set()


def _proved_device_group_paths(plan, names, intent):
    if not intent or intent.get("origin") != "deterministic":
        return {}
    fields = intent["fields"]
    predicates = fields["predicates"]
    proof = predicates.get("sold_device_scope")
    if (not proof or predicates.get("exact") is not True or plan_operation(plan) != fields["operation"]["value"]
            or plan.get("measure") != fields["measure"]["value"] or plan.get("by") != fields["grouping"]["value"]):
        return {}
    root = _device_group_keys(plan.get("where"), names)
    paths = {}
    if root and any(root == _device_group_keys(where, names)
                    for where in (predicates["value"], proof["equivalent_where"])):
        paths["$.where"] = root
    compare = plan.get("compare") or {}
    comparison = fields["comparison"]["value"] or {}
    if compare.get("kind") == comparison.get("kind") == "share":
        denominator = _device_group_keys(compare.get("denom_where"), names)
        if denominator and denominator == _device_group_keys(comparison["denom_where"], names):
            paths["$.compare.denom_where"] = denominator
    return paths


def check_scope(plan, question, names, *, previous=None, deterministic_intent=None):
    """Reject invented table/jobs and ungrounded entity changes during repair.

    Other initial entity interpretations stay with the intent checker. Source
    aliases can change spellings; they cannot establish a different identity.
    """
    if names is None or plan.get('type') in {'unsupported','unanswerable'}:return []
    device_groups = _proved_device_group_paths(plan, names, deterministic_intent)
    current=list(_rows(plan,names));old=list(_rows(previous,names))
    fields={field for field,_,_ in current+old}|{'job','table','item'}
    allowed={field:_mentions(question,field,names) for field in fields}
    included={field:_included(question,field,names) for field in fields}
    entity_request = _without_period_spans(question, deterministic_intent)
    temporal_only = {}
    if entity_request != question:
        for field in fields:
            numeric = {key for label, key in names.pairs.get(field, [])
                       if isinstance(label, str) and label.isdecimal()}
            temporal_only[field] = numeric - _mentions(entity_request, field, names)
            temporal_only[field] -= {key for _, _, key in _matches(
                question, field, names, include_numeric=False)}
            allowed[field] -= temporal_only[field]
            included[field] -= temporal_only[field]
    # A literal table noun without a bound identity leaves the identity
    # unknown (e.g. "bàn mười"). Accent-folded "bán" is not that noun.
    unknown_table=not allowed.get('table') and bool(re.search(
        r'(?<!\w)bàn(?!\w)',unicodedata.normalize('NFC',question).lower()))
    findings=[]
    def finding(field,value,path,reason):
        findings.append({'field':field,'state':'contradiction','actual':value,
                         'plan_path':path,'reason':reason,'evidence_source':'original_question',
                         'expected_source_identities':sorted(allowed.get(field,set()))})
    counter_aliases = getattr(names, "counter_channel_aliases", ())
    counter_month = counter_revenue_share_month(question) if counter_aliases else None
    if counter_month and not _counter_share_matches(plan, counter_month, names):
        finding("channel", None, "$", "counter-sales share needs the recorded channel numerator and whole-shop monthly revenue denominator")
    payment_matches = False
    if deterministic_intent and deterministic_intent.get("origin") == "deterministic":
        payment_plan = deterministic_intent.get("ordered_payment_plan")
        if payment_plan:
            payment_matches = _ordered_payment_matches(plan, payment_plan, names)
            if not payment_matches:
                finding("payment_method", None, "$", "use the two proved payment methods in question order: "
                        + str([item["where"][0]["value"] for item in payment_plan["items"]]))
    old_ids={(field,key) for field,value,_ in old for key in _identities(field,value,names)}
    new_ids={(field,key) for field,value,_ in current for key in _identities(field,value,names)}
    for field,value,path in current:
        ids=_identities(field,value,names)
        grounded=bool(ids & allowed[field])
        if field == "item_group" and ids and ids <= device_groups.get(path.rsplit("[", 1)[0], set()):
            grounded = True
        if field == "payment_method" and payment_matches:
            grounded = True
        counter_alias = field == "channel" and bool(counter_aliases) and fold(value) in counter_aliases
        if counter_alias and counter_month is None:
            finding(field, value, path, "counter alias requires a positive single monthly counter-sales revenue share")
            continue
        if field=='table' and unknown_table:continue
        if (field in {'job','table'} or counter_alias) and not grounded:
            finding(field,value,path,'entity filter has no matching original-question source identity')
        elif previous is not None and not grounded and not any((field,key) in old_ids for key in ids):
            finding(field,value,path,'repair introduced an entity absent from the original question')
    # Only these explicit source labels establish mandatory filters here. Other
    # roles can be mentioned incidentally (e.g. customer Bình in "bình quân").
    for field,value,path in old:
        ids=_identities(field,value,names)
        if field in {'job','table','item'} and ids & (allowed[field]-included[field]) and not any((field,key) in new_ids for key in ids):
            finding(field,value,path,'repair removed an explicitly grounded entity')
    jobs=allowed.get('job',set())-included.get('job',set())
    if len(jobs)==1 and not any(field=='job' for field,_,_ in current) and not re.search(
            r'\b(?:khong|tru|ngoai|hoac|hay|tat ca dich vu|toan bo dich vu)\b',_text(question)):
        finding('job',None,'$','explicit job scope is missing')
    # A named population before "chiếm ... tổng" belongs to the
    # numerator. Moving its identity to the denominator changes the question.
    text=_text(question,accents=True)
    cue=re.search(r'\bchiem\b',fold(text))
    parts=[text[:cue.start()],text[cue.end():]] if cue else [text]
    if (plan.get('compare') or {}).get('kind')=='share' and len(parts)==2 and re.search(r'\btong\b',_text(parts[1])):
        for field in {'job','table','item'}:
            expected=_mentions(parts[0],field,names)-_included(parts[0],field,names)
            expected -= temporal_only.get(field, set())
            if not expected or _mentions(parts[1],field,names):continue
            root_ids={key for f,value,path in current if f==field and path.startswith('$.where[')
                      for key in _identities(field,value,names)}
            if not expected <= root_ids:
                finding(field,None,'$.where','original-question numerator scope is missing')
            for f,value,path in current:
                if f==field and path.startswith('$.compare.denom_where['):
                    finding(field,value,path,'original question requests an unfiltered total denominator')
    return findings
