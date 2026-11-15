"""Own an explicit import-minus-sale request; numeric coverage stays with the executor."""
from copy import deepcopy
import re

from src.normalizer.vn_text import strip_accents
from src.plan import schema
from src.plan.semantic import fold

KEY = 'quantity_difference'
_RAW = {'import': {'nhập', 'nhap'}, 'subtract': {'trừ', 'tru'}, 'sale': {'bán', 'ban'},
        'left_count': {'số', 'so', 'tổng', 'tong', 'tổng số', 'tong so'},
        'right_count': {'số', 'so', 'tổng', 'tong', 'tổng số', 'tong so'},
        'direction': {'vào', 'vao', 'vô', 'vo'}}


def _item_span(question, text, names):
    from src.plan.scope import _matches
    matches = set()
    for label, key in names.pairs.get('item', []):
        if not isinstance(label, str) or not label.strip(): continue
        literal = strip_accents(label).lower()
        pattern = re.escape(literal).replace(r'\ ', r'[ \t]+')
        for match in re.finditer(r'(?<!\w)'+pattern+r'(?!\w)', text):
            raw = question[match.start():match.end()]
            try:
                if names.resolve('item', raw) == [key] and any(k == key for _,_,k in _matches(raw, 'item', names)):
                    matches.add((match.start(), match.end(), key))
            except schema.PlanError:
                pass
    matches = [m for m in matches if not any(a <= m[0] and m[1] <= b and (a < m[0] or m[1] < b) for a,b,_ in matches)]
    return matches[0] if len(matches) == 1 else None


def _sources(profile):
    if (not {'qty', 'import_qty', 'import_count'} <= set(profile.get('measures') or [])
            or 'item' not in (profile.get('fields') or []) or profile.get('imports_unreadable') is not False
            or profile.get('source_errors') or profile.get('unmatched_declared_sources')):
        return None
    bindings = profile.get('source_bindings') or []
    if not bindings: return None
    sales, imports, dates, evidence = False, False, set(), []
    for i, binding in enumerate(bindings):
        if not isinstance(binding, dict) or not isinstance(binding.get('roles'), dict): return None
        identities = binding.get('source_identities') or []
        if not identities or any(not isinstance(v, dict) or any(not isinstance(v.get(k), str) or not v[k]
                for k in ('identity','declared','extracted','transform')) for v in identities): return None
        roles = set(binding['roles'].values()); dates |= roles
        item_qty = bool(roles & {'item_id','item_name'}) and bool(roles & {'qty','qty_base'})
        if {'order_id','import_id'} <= roles: return None
        sales |= item_qty and 'order_id' in roles
        imports |= item_qty and 'import_id' in roles
        if roles & {'order_id','import_id','factor','base_unit'}:
            evidence.extend({'source':'semantic','pointer':f'/source_bindings/{i}','source_id':v} for v in identities)
    return evidence if sales and imports and {'ordered_at','imported_at'} <= dates else None


def evidence(question, names, profile, *, origin='deterministic'):
    """Return a fully consumed request contract, or None without changing legacy parsing."""
    if not isinstance(question, str) or names is None or any(c in question for c in '\r\n;'): return None
    text = strip_accents(question).lower()
    if len(text) != len(question): return None
    provenance = _sources(profile)
    if provenance is None: return None
    item = _item_span(question, text, names)
    if item is None: return None
    start, end, identity = item
    roles = getattr(names, 'quantity_unit_roles', None)
    if not isinstance(roles, dict): return None
    # Membership is positive source unit evidence, not proof of a numeric factor or of absent units.
    units = {fold(unit) for family in ('base','native','declared') for unit, keys in (roles.get(family) or {}).items()
             if isinstance(unit, str) and unit.strip() and isinstance(keys, (set,list,tuple)) and identity in keys}
    if not units: return None
    masked = text[:start]+' '*(end-start)+text[end:]
    months = list(re.finditer(r'(?<!\w)(?:thang +|th *|t *)(?P<month>1[0-2]|0?[1-9])(?:/| +nam +)(?P<year>20\d{2})(?![\w/])', masked))
    if len(months) != 1: return None
    month = months[0]; period = {'kind':'month','month':f"{month['year']}-{int(month['month']):02}"}
    masked = masked[:month.start()]+' '*(month.end()-month.start())+masked[month.end():]
    unit_pattern = '(?:'+'|'.join(re.escape(u).replace(r'\ ', ' +') for u in sorted(units, key=lambda u:(-len(u),u)))+')'
    clause_pattern = (rf'(?:(?P<left_count>tong so|tong|so) (?:(?P<left_unit>{unit_pattern}) )?)?'
        rf'(?P<import>nhap)(?: (?P<direction>vao|vo))? (?P<subtract>tru) '
        rf'(?:(?P<right_count>tong so|tong|so) (?:(?P<right_unit>{unit_pattern}) )?)?(?P<sale>ban)(?: ra)?')
    clauses = list(re.finditer(r'(?<!\w)'+clause_pattern+r'(?!\w)', masked))
    if len(clauses) != 1: return None
    clause = clauses[0]
    if any(a < clause.end() and clause.start() < b for a,b in ((start,end),month.span())): return None
    for key, accepted in _RAW.items():
        if clause[key] and question[slice(*clause.span(key))].casefold() not in accepted: return None
    for match in re.finditer(r'(?<!\w)lay(?!\w)', masked):
        if question[slice(*match.span())].casefold() not in {'lấy','lay'}: return None
    skeleton = text
    for a,b,token in sorted([(start,end,'@item@'),(*month.span(),'@month@'),(*clause.span(),'@clause@')], reverse=True):
        skeleton = skeleton[:a]+token+skeleton[b:]
    ask = rf'(?:(?:thi )?(?:duoc|dc) |la |chenh )?(?:bao nhieu|bnhiu)(?: (?P<asked_unit>{unit_pattern}))?'
    suffix = rf'(?: {ask})?\??'
    layouts = (rf'(?:lay )?@clause@ cua @item@ trong @month@{suffix}',
        rf'@item@ (?:trong )?@month@[,:]? (?:lay )?@clause@{suffix}',
        rf'(?:trong )?@month@,? @item@[,:]? (?:lay )?@clause@{suffix}',
        rf'chenh lech @clause@ (?:cua )?@item@ (?:trong )?@month@{suffix}')
    request = next((m for pattern in layouts if (m := re.fullmatch(pattern, skeleton))), None)
    if request is None: return None
    expressed = [v for v in (clause['left_unit'],clause['right_unit'],request['asked_unit']) if v]
    if not expressed or len(set(map(fold, expressed))) != 1: return None
    if not re.search(r'\b(?:bao nhieu|bnhiu)\b', skeleton) and not (
            clause['left_unit'] and clause['right_unit'] and question.endswith('?')): return None
    unit_spans = [clause.span(key) for key in ('left_unit','right_unit') if clause[key]]
    if request['asked_unit']:
        asked = re.search(r'(?<!\w)('+re.escape(request['asked_unit'])+r')\??$', text)
        if asked is None: return None
        unit_spans.insert(0, asked.span(1))
    unit = question[slice(*unit_spans[0])]
    literal = question[start:end]
    aliases = {literal}
    for label, key in names.pairs['item']:
        if key != identity or not isinstance(label,str): continue
        try:
            if names.resolve('item',label) == [identity]: aliases.add(label)
        except schema.PlanError:
            pass
    span = lambda a,b:{'source':'question','start':a,'end':b,'text':question[a:b]}
    spans = [span(0,len(question)),span(start,end),span(*month.span()),span(*clause.span())]
    spans.extend(span(*bounds) for bounds in unit_spans)
    proof = {'version':1,'origin':'deterministic','operator':'import_minus_sale',
        'item':{'identity':identity,'literal':literal,'accepted_literals':sorted(aliases)},
        'period':period,'unit':unit,'evidence':spans+provenance}
    from src.plan.intent import unknown_contract
    result = unknown_contract(origin)
    known = lambda value, evidence:{'state':'known','value':value,'evidence':evidence}
    result['fields'].update(period=known(period,[span(*month.span())]),unit=known(unit,spans+provenance),
        entities=known([{'role':'item','value':literal}],[span(start,end)]+provenance),
        operation=known('diff',spans+provenance),grouping=known(None,spans+provenance),
        output=known({'type':'number','output':'scalar'},spans+provenance))
    result[KEY] = proof
    return result


def _plan(proof):
    common = {'type':'number','period':deepcopy(proof['period']),'args':{'unit':proof['unit']},
              'where':[{'field':'item','value':proof['item']['literal']}]}
    return {**deepcopy(common),'measure':'import_qty','compare':{'kind':'diff','other':{**common,'measure':'qty'}}}


def source_plan(question, names, contract):
    proof = contract.get(KEY)
    if not isinstance(proof,dict) or proof.get('origin') != 'deterministic' or contract.get('ordered_clauses'): return None
    if not any(e.get('source')=='question' and e.get('start')==0 and e.get('end')==len(question)
               and e.get('text')==question for e in proof.get('evidence',[])): return None
    try:
        if names.resolve('item',proof['item']['literal']) != [proof['item']['identity']]: return None
        plan = _plan(proof)
        return plan if not any(f['state']=='contradiction' for f in check(plan,contract)) else None
    except (KeyError,TypeError,schema.PlanError):
        return None


def check(plan, contract):
    """Check both owned leaves without applying one measure to the other leaf."""
    proof = contract.get(KEY)
    if not isinstance(proof,dict): return None
    valid = (proof.get('origin')=='deterministic' and proof.get('version')==1
        and proof.get('operator')=='import_minus_sale' and not contract.get('ordered_clauses')
        and not contract.get('ordered_payment_plan'))
    compare = plan.get('compare') or {}
    other = compare.get('other')
    valid = (valid and set(plan)=={'type','measure','args','where','period','compare'}
        and isinstance(compare,dict) and set(compare)=={'kind','other'} and compare['kind']=='diff'
        and isinstance(other,dict) and set(other)=={'type','measure','args','where','period'})
    from src.plan.intent import _period_identity
    if valid:
        aliases = {v.casefold() for v in proof['item']['accepted_literals']}
        for leaf, measure in ((plan,'import_qty'),(other,'qty')):
            args, where = leaf.get('args'), leaf.get('where')
            valid = (valid and leaf.get('type')=='number' and leaf.get('measure')==measure
                and _period_identity(leaf.get('period'))==proof['period']
                and isinstance(args,dict) and set(args)=={'unit'} and isinstance(args['unit'],str)
                and fold(args['unit'])==fold(proof['unit']) and isinstance(where,list) and len(where)==1)
            if valid:
                p = where[0]
                valid = (isinstance(p,dict) and {'field','value'} <= set(p) <= {'field','op','value'}
                    and p['field']=='item' and p.get('op','eq')=='eq' and isinstance(p['value'],str)
                    and p['value'].casefold() in aliases)
        valid = valid and plan['args']==other['args'] and plan['where']==other['where']
    return [{'field':KEY,'state':'match' if valid else 'contradiction','plan_path':'$',
             'expected':'import_qty minus qty with the owned item, month and unit',
             'evidence':proof.get('evidence',[])}]
