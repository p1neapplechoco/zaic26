"""Complete physical item events, kept separate from sale and batch aggregates."""
import datetime as dt
import hashlib
import json
import math
import re
from collections import defaultdict

import pandas as pd

from src.agent.canonical import fold, parse_date, parse_number
from src.plan.roles import _descs, desc_role, norm, table_sheets
from src.plan.unit_graph import conversion_factors, parse_conversion_cell, parse_factor_cell


SCHEMA = {
    'delivery_lines': [('order_id','VARCHAR'), ('batch_id','VARCHAR'), ('ik','VARCHAR'),
                       ('d','DATE'), ('qty_base','DOUBLE'), ('base_unit','VARCHAR'),
                       ('source','VARCHAR'), ('source_row','VARCHAR')],
    'delivery_unit_factors': [('ik','VARCHAR'), ('unit','VARCHAR'), ('factor','DOUBLE')],
}


def build_delivery_quantity(src, roles, readme, orders, lines, labels, catalog, *, coded_items=True):
    """Return new frames/capability only. Unproved rows never become an empty log."""
    from src.plan.semantic import _resolve, _text, _qty_cell
    frames = {t: pd.DataFrame(columns=[c for c, _ in s]) for t, s in SCHEMA.items()}
    cap = dict(status='absent', sources=[], rows=0, valid_rows=0, units=[])
    tables = [t for t, tr in roles.items() if {'delivery_date','delivery_batch'} & set(tr.values())]
    if not tables:
        return frames, cap
    try:
        meta = getattr(src, 'meta', {})
        if meta.get('unmatched_declared_sources'):
            raise ValueError('incomplete declared source inventory')
        metadata = {t['name']: t for t in meta.get('tables', [])}

        def bound(table, required, alternatives=()):
            tr = roles[table]
            m = metadata.get(table, {})
            identities = m.get('source_identities', [])
            if len(identities) != 1:
                raise ValueError('source identity is not unique and verified')
            identity = identities[0]
            declared = identity.get('declared')
            if (declared not in readme['files'] or not identity.get('identity')
                    or not identity.get('transform') or identity.get('extracted') != m.get('source')):
                raise ValueError('source provenance is incomplete')
            sheet = table_sheets(meta).get(table)
            needed = required | set(alternatives)
            candidates = {norm(c) for c,r in tr.items() if r in needed}
            scoped_required = any(c['file'] == declared and c.get('sheet') is not None
                                  and (norm(c['column']) in candidates or desc_role(norm(c['description'])) in needed)
                                  for c in readme['columns'])
            if sheet is None and scoped_required:
                raise ValueError(table+': worksheet-scoped roles lack a known agreeing table sheet')
            descriptions = _descs(readme, declared, sheet)
            proof = {c: r for c, r in tr.items() if desc_role(descriptions.get(norm(c))) == r}
            for role in required | set(alternatives):
                if list(tr.values()).count(role) > 1:
                    raise ValueError('competing columns for '+role)
            if not required <= set(proof.values()) or (alternatives and not set(alternatives) & set(proof.values())):
                raise ValueError('required roles lack explicit source descriptions')
            raw = src.df(table) if hasattr(src, 'df') else src.data(table)
            if '_source' in raw:
                allowed = {identity.get(k) for k in ('declared','extracted','identity')}
                if any(_text(value) is not None and str(value) not in allowed for value in raw['_source']):
                    raise ValueError(table+': row source contradicts the verified source identity')
            if sheet is not None and '_sheet' in raw:
                if any(_text(value) is not None and str(value) != sheet for value in raw['_sheet']):
                    raise ValueError(table+': row worksheet contradicts the verified table sheet')
            if not raw.index.is_unique or not raw.columns.is_unique or set(proof) - set(raw):
                raise ValueError('source rows/columns cannot be uniquely read')
            return raw, proof, declared

        def number(value):
            if isinstance(value, bool) or value is None:
                raise ValueError('quantity is missing or boolean')
            if isinstance(value, str) and not re.fullmatch(r'\s*[+-]?\d+(?:[.,]\d+)?\s*', value):
                raise ValueError('quantity is not a whole numeric cell')
            parsed = parse_number(value)
            if not parsed or not math.isfinite(parsed[0]) or parsed[1] is not None or parsed[0] < 0:
                raise ValueError('quantity is not finite nonnegative base quantity')
            return parsed[0]

        def day(value, resolved, *, placement=False, sheet=None, excel=False):
            if value is None or pd.isna(value) or resolved is None or pd.isna(resolved):
                raise ValueError('missing date')
            target = pd.Timestamp(resolved).date()
            years = set(re.findall(r'(?<!\d)(\d{4})(?!\d)', str(sheet or '')))
            year = int(next(iter(years))) if len(years) == 1 else None
            serial = isinstance(value, (int,float)) or (isinstance(value,str) and bool(re.fullmatch(r'\d{5}(?:\.\d+)?', value)))
            if serial and (not placement or not excel or year != target.year or isinstance(value,bool)):
                raise ValueError('numeric placement date has no matching spreadsheet year proof')
            if isinstance(value, str):
                clock = r'(?:[ t]+\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?)?'
                full = r'(?:\d{4}-\d{1,2}-\d{1,2}'+clock+r'|\d{1,2}[/.-]\d{1,2}[/.-](?:\d{4}|\d{2})'+clock+r'|\d{1,2} (?:thg|thang) \d{1,2} \d{4})'
                yearless = bool(re.fullmatch(r'\d{1,2}[/.-]\d{1,2}|\d{1,2} (?:thg|thang) \d{1,2}', fold(value)))
                if not serial and not re.fullmatch(full, fold(value)) and not (yearless and year == target.year):
                    raise ValueError('date contains unsupported or partial wording')
            elif not isinstance(value, (dt.date, dt.datetime, pd.Timestamp)) and not placement:
                raise ValueError('physical date has no declared numeric epoch')
            parsed = parse_date(value, year_hint=year, allow_serial=serial)
            if parsed is None or parsed.date() != target:
                raise ValueError('raw date and canonical date disagree')
            return target

        if not orders.order_id.is_unique:
            raise ValueError('original order identity is ambiguous')
        parents = orders.set_index('order_id')
        positive = lines[lines.qty.gt(0)].copy()
        names = defaultdict(set)
        for row in positive.itertuples():
            if pd.notna(row.item_name): names[fold(row.item_name)].add(row.ik)
        for ik, label in labels.items(): names[fold(label)].add(ik)
        for alias, targets in catalog.get('alias_targets', {}).items():
            for target in targets: names[fold(alias)].update(names.get(fold(target), ()))
        order_items = positive.groupby('order_id').ik.agg(set).to_dict()
        known_items = set(lines.ik.dropna()) | set(labels)

        # A catalogue code is not a sale key in a name-keyed source. Prove its
        # one-to-one name bridge from the same declared catalogue rows used below.
        catalog_rows, code_names, name_codes = [], defaultdict(set), defaultdict(set)
        for table, tr in roles.items():
            if not {'item_id','item_name'} & set(tr.values()) or not {'base_unit','factor'} & set(tr.values()):
                continue
            if table in tables: continue
            required = {'base_unit'} | ({'factor','big_unit'} if 'factor' in tr.values() else set())
            raw, proof, _ = bound(table, required, {'item_id','item_name'})
            resolved = _resolve(raw, {c: 'factor_raw' if r == 'factor' else r for c, r in proof.items()})
            catalog_rows.append((tr, resolved))
            for row in resolved.to_dict('records'):
                code, name = _text(row.get('item_id')), _text(row.get('item_name'))
                if code is not None and name is not None:
                    code_names[code].add(fold(name))
                    name_codes[fold(name)].add(code)
        canonical_codes = defaultdict(set)
        for code, declared_names in code_names.items():
            for name in declared_names:
                for ik in names.get(name, ()):
                    canonical_codes[ik].add(code)

        def item(record, scope=None):
            code, name = _text(record.get('item_id')), _text(record.get('item_name'))
            by_name = names.get(fold(name), set()) if name else set()
            if code is not None:
                if coded_items:
                    if code not in known_items or (name and code not in by_name):
                        raise ValueError('item code/name does not uniquely agree with sales')
                    ik = code
                else:
                    declared = code_names.get(code, set())
                    if len(declared) != 1 or len(name_codes[next(iter(declared))]) != 1:
                        raise ValueError('catalogue code/name bridge is missing or ambiguous')
                    targets = names.get(next(iter(declared)), set())
                    if (len(targets) != 1 or (name and targets != by_name)
                            or len(canonical_codes[next(iter(targets))]) != 1):
                        raise ValueError('catalogue code/name bridge conflicts with sales')
                    ik = next(iter(targets))
            else:
                if len(by_name) != 1:
                    raise ValueError('item name is unknown or ambiguous')
                ik = next(iter(by_name))
            if scope is not None and ik not in order_items.get(scope, ()):
                raise ValueError('delivery item does not belong to the positive original order')
            return ik

        # Prove placement dates from positive original source lines, not returns.
        placement_dates = defaultdict(set)
        for table, tr in roles.items():
            if not {'order_id','ordered_at','qty'} <= set(tr.values()) or not {'item_id','item_name'} & set(tr.values()):
                continue
            raw, proof, declared = bound(table, {'order_id','ordered_at','qty'}, {'item_id','item_name'})
            resolved = _resolve(raw, proof)
            date_col = next(c for c, r in proof.items() if r == 'ordered_at')
            qty_col = next(c for c, r in proof.items() if r == 'qty')
            unit_col = next((c for c, r in proof.items() if r == 'unit'), None)
            for index, row in resolved.iterrows():
                original_qty = raw.loc[index, qty_col]
                qty, suffix = _qty_cell(original_qty)
                if pd.api.types.is_bool_dtype(type(original_qty)) or not math.isfinite(qty):
                    if _text(row.get('order_id')) and (_text(row.get('item_id')) or _text(row.get('item_name'))):
                        raise ValueError('positive original sale quantity is unproven')
                    continue
                if qty > 0:
                    if suffix and (unit_col is None or fold(suffix) != fold(raw.loc[index,unit_col])):
                        raise ValueError('original quantity suffix lacks an agreeing declared unit')
                    oid = _text(row.get('order_id'))
                    if oid is None: raise ValueError('positive order line has no identity')
                    source_sheet = raw.loc[index].get('_sheet', metadata[table].get('sheet'))
                    placement_dates[oid].add(day(raw.loc[index, date_col], row.get('ordered_at'), placement=True,
                                                sheet=source_sheet, excel=declared.lower().endswith(('.xlsx','.xls'))))

        events, payloads, batches, bases = [], {}, defaultdict(set), defaultdict(set)
        namespaces = set()
        for table in tables:
            raw, proof, declared = bound(table, {'order_id','delivery_batch','delivery_date','qty_base','base_unit'}, {'item_id','item_name'})
            if {'ordered_at','amount','unit_price'} & set(proof.values()):
                raise ValueError('delivery quantities require a standalone physical ledger')
            namespaces.add(declared)
            if len(namespaces) > 1:
                raise ValueError('independent delivery namespaces are not proven equivalent')
            resolved = _resolve(raw, proof)
            columns = {r: c for c, r in proof.items()}
            cap['sources'].append(dict(table=table, declared=declared, roles=columns))
            cap['rows'] += len(raw)
            for index, row in resolved.iterrows():
                oid, batch = _text(row.get('order_id')), _text(row.get('delivery_batch'))
                if oid not in parents.index or batch is None:
                    raise ValueError('delivery order/batch identity is missing or orphaned')
                dates = placement_dates.get(oid, set())
                if len(dates) != 1 or next(iter(dates)) != pd.Timestamp(parents.loc[oid, 'd']).date():
                    raise ValueError('original positive placement date is unproven or conflicting')
                if parents.loc[oid, 'status'] == 'cancelled':
                    raise ValueError('cancelled parent conflicts with physical delivery')
                ik = item(row, oid)
                physical = day(raw.loc[index, columns['delivery_date']], row.get('delivery_date'),
                               sheet=raw.loc[index].get('_sheet', metadata[table].get('sheet')))
                if physical < next(iter(dates)):
                    raise ValueError('delivery predates original placement')
                qty = number(raw.loc[index, columns['qty_base']])
                base = _text(raw.loc[index, columns['base_unit']])
                if base is None: raise ValueError('delivery base unit is missing')
                base = fold(base)
                literal = {c: None if pd.isna(v) else str(v) for c, v in raw.loc[index].items()
                           if c in getattr(src, 'raw', {}).get(table, [])}
                payload = json.dumps(literal, sort_keys=True, ensure_ascii=False)
                key = oid, batch, ik
                if key in payloads:
                    # Executing this measure also requires the reviewed same-order export-duplicate rule.
                    if payloads[key] != payload: raise ValueError('conflicting repeated item event grain')
                    continue
                payloads[key] = payload
                batches[oid, batch].add(physical)
                bases[ik].add(base)
                events.append(dict(order_id=oid,batch_id=batch,ik=ik,d=physical,qty_base=qty,base_unit=base,
                                   source=declared,source_row=hashlib.sha256(payload.encode()).hexdigest()))
        if any(len(v) != 1 for v in batches.values()):
            raise ValueError('physical dates conflict within a batch')

        edges = defaultdict(list)
        for tr, resolved in catalog_rows:
            for _, row in resolved.iterrows():
                ik = item(row)
                base = _text(row.get('base_unit'))
                if base is None: raise ValueError('catalog base unit is missing')
                base = fold(base); bases[ik].add(base)
                if 'factor' in tr.values():
                    unit = _text(row.get('big_unit'))
                    if unit is None: raise ValueError('conversion unit is missing')
                    value = row.get('factor_raw')
                    if isinstance(value, str) and '=' in value:
                        edges[ik].extend((fold(a),fold(b),n) for a,b,n in parse_conversion_cell(value))
                    else:
                        factor, target = parse_factor_cell(value)
                        if target and fold(target) != base: raise ValueError('factor target conflicts with base unit')
                        edges[ik].append((fold(unit),base,factor))
        for conversion in readme.get('unit_conversions', []):
            ik = item({'item_name':conversion['item']})
            base = fold(conversion['base_unit']); bases[ik].add(base)
            edges[ik].append((fold(conversion['big_unit']),base,conversion['factor']))
        factors = []
        for ik, units in bases.items():
            if len(units) != 1: raise ValueError('item has conflicting base units')
            base = next(iter(units)); mapping = conversion_factors(edges[ik], base)
            if {u for a,b,_ in edges[ik] for u in (a,b)} - mapping.keys():
                raise ValueError('conversion graph is disconnected from the declared base')
            factors += [dict(ik=ik,unit=u,factor=n) for u,n in mapping.items()]
        frames['delivery_lines'] = pd.DataFrame(events, columns=frames['delivery_lines'].columns)
        frames['delivery_unit_factors'] = pd.DataFrame(factors, columns=frames['delivery_unit_factors'].columns)
        cap.update(status='available' if events else 'empty', valid_rows=len(events),
                   units=sorted({r['unit'] for r in factors}),
                   grain='original-order / physical-batch / item; quantity already base converted')
        if bases:
            sample = sorted(bases)[0]
            cap['example_scope'] = {'item':sample, 'unit':next(iter(bases[sample]))}
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        cap.update(status='error', reason='unproven_delivery_quantity', detail=str(exc))
    return frames, cap
