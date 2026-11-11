"""Bounded optional source ledgers at their economic grain.

Only role-bound sources are read. Invalid optional facts remain capability errors;
callers must gate dependent queries on capabilities before consuming these frames.
"""
from __future__ import annotations

import calendar
import datetime as dt
import hashlib
import json
import math
import re
import unicodedata
from dataclasses import dataclass

import pandas as pd

from src.plan.model_identity import observed_model_aliases


RELATION_SCHEMA = {
    'member_registrations': [('member_key', 'VARCHAR'), ('d', 'DATE')],
    'invoice_extras': [('extra_key', 'VARCHAR'), ('order_id', 'VARCHAR'), ('kind', 'VARCHAR'), ('signed_amount', 'DOUBLE')],
    'repair_tickets': [('order_id', 'VARCHAR'), ('plate', 'VARCHAR'), ('model', 'VARCHAR'), ('warranty', 'BOOLEAN')],
    'repair_jobs': [('order_id', 'VARCHAR'), ('job_key', 'VARCHAR'), ('job', 'VARCHAR')],
    'staff_rates': [('staff', 'VARCHAR'), ('commission_pct', 'DOUBLE')],
    'devices': [('device_key', 'VARCHAR'), ('order_id', 'VARCHAR'), ('imei', 'VARCHAR'), ('ik', 'VARCHAR')],
    'warranty_events': [('event_key', 'VARCHAR'), ('d', 'DATE'), ('imei', 'VARCHAR'), ('ik', 'VARCHAR'), ('brand', 'VARCHAR'), ('model_line', 'VARCHAR'), ('recorded_model_line', 'VARCHAR')],
    'obligations': [('order_id', 'VARCHAR'), ('principal', 'DOUBLE'), ('initial_paid', 'DOUBLE'), ('debt_kind', 'VARCHAR'), ('origin_date', 'DATE')],
    'instalment_schedules': [('order_id', 'VARCHAR'), ('installment_no', 'INTEGER'), ('due_date', 'DATE'), ('amount', 'DOUBLE')],
    'instalment_payments': [('payment_key', 'VARCHAR'), ('order_id', 'VARCHAR'), ('d', 'DATE'), ('amount', 'DOUBLE'), ('kind', 'VARCHAR')],
    'tradeins': [('tradein_key', 'VARCHAR'), ('order_id', 'VARCHAR'), ('amount', 'DOUBLE'), ('incoming_imei', 'VARCHAR')],
    'lots': [('lot_key', 'VARCHAR'), ('ik', 'VARCHAR'), ('import_id', 'VARCHAR'), ('received_date', 'DATE'), ('expiry', 'DATE'), ('qty_base', 'DOUBLE'), ('unit_cost_base', 'DOUBLE')],
    'lot_sales': [('allocation_key', 'VARCHAR'), ('order_id', 'VARCHAR'), ('lot_key', 'VARCHAR'), ('qty_base', 'DOUBLE'), ('returned_qty_base', 'DOUBLE'), ('returned_at', 'DATE')],
    'price_history': [('ik', 'VARCHAR'), ('effective_at', 'DATE'), ('price_base', 'DOUBLE'), ('old_price', 'DOUBLE')],
    'expenses': [('expense_key', 'VARCHAR'), ('month', 'DATE'), ('d', 'DATE'), ('amount', 'DOUBLE'), ('category', 'VARCHAR')],
}


@dataclass
class RelationBuild:
    frames: dict[str, pd.DataFrame]
    capabilities: dict[str, dict]
    checks: list[dict]


class _Invalid(ValueError):
    def __init__(self, reason, detail):
        super().__init__(detail)
        self.reason = reason


def _text(value):
    from src.plan.semantic import _text as text
    return text(value)


def _fold(value):
    from src.plan.semantic import fold
    return fold(value) if _text(value) is not None else ''


def _number(value, optional=False):
    from src.agent.canonical import parse_number
    if _text(value) is None:
        if optional:
            return None
        raise _Invalid('partial_values', 'missing numeric value')
    if isinstance(value, bool):
        raise _Invalid('parse_error', 'boolean is not money or quantity')
    parsed = parse_number(str(value).strip().removesuffix('%'))
    if not parsed or not math.isfinite(parsed[0]):
        raise _Invalid('parse_error', f'invalid numeric value: {value!r}')
    return float(parsed[0])


def _date(value, optional=False):
    if _text(value) is None:
        if optional:
            return None
        raise _Invalid('partial_values', 'missing date')
    if isinstance(value, (int, float)):
        raise _Invalid('parse_error', 'numeric date has no declared epoch')
    iso = bool(re.match(r'^\d{4}-\d{2}-\d{2}(?:$|[ T])', str(value)))
    parsed = pd.to_datetime(value, errors='coerce', dayfirst=not iso, format='mixed')
    if pd.isna(parsed):
        raise _Invalid('parse_error', f'invalid date: {value!r}')
    return parsed.date()


def _boolean(value):
    text = _fold(value)
    if text in {'true', '1'}:
        return True
    if text in {'false', '0'}:
        return False
    if not text:
        return None
    raise _Invalid('parse_error', f'unknown boolean: {value!r}')


def _key(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False, default=str).encode()).hexdigest()[:24]


def _unique(rows, keys):
    """Deduplicate only facts whose economic grain explicitly specifies these keys."""
    result = {}
    for row in rows:
        key = tuple(row.get(k) for k in keys)
        if key in result and result[key] != row:
            raise _Invalid('conflicting_values', f'conflicting fact at {keys}: {key}')
        result[key] = row
    return list(result.values())


# Exact aliases only. Unknown jobs retain their exact normalized text.
_JOB_ALIASES = {
    'thay nhot may': 'engine_oil', 'thay dau may': 'engine_oil', 'thay nhot': 'engine_oil',
    'thay nhot lap': 'gear_oil', 'thay dau lap': 'gear_oil', 'thay nhot hop so': 'gear_oil',
    'thay sam': 'tube_replace', 'thay ruot': 'tube_replace',
    'va sam': 'tube_patch', 'va ruot': 'tube_patch', 'va lop': 'tyre_patch',
    'sua dien': 'electrical_repair', 'thay bong den': 'bulb_replace',
    'thay binh': 'battery_replace', 'thay ac quy': 'battery_replace', 'thay binh ac quy': 'battery_replace',
}


def _free_warranty_contract(readme):
    """Accept affirmative whole-ticket conventions, preserving clause boundaries."""
    texts = [readme.get('intro', '')] + [c.get('text', '') for c in readme.get('conventions', [])]
    patterns = (
        r'(?:(?:tat ca |cac )?phieu )?bao hanh (?:la |duoc )?mien phi(?: tien cong va tien phu tung bang 0)?',
        r'(?:all )?warranty visits? (?:are |is )?free(?: of charge)?',
        r'phieu ghi chu bao hanh tien 0 xe quay lai bao hanh viec cua mot phieu truoc tiem khong thu tien',
    )
    return any(re.fullmatch(pattern, _fold(clause)) for text in texts
               for clause in re.split(r'[.;\n]', text) for pattern in patterns)


def _families(roles):
    r = set(roles)
    result = []
    if 'registered_at' in r:
        result += ['member_registrations']
    if r & {'ship_fee', 'voucher_amount', 'points_amount', 'extra_kind'} or {'item_name', 'amount'} <= r:
        result += ['invoice_extras']
    delivery_only = bool(r & {'delivery_date', 'delivery_batch', 'driver'}) and not r & {'job', 'warranty'}
    if r & {'vehicle', 'plate', 'model', 'job', 'warranty'} and not r & {'warranty_received_at'} and not delivery_only:
        result += ['repair_tickets']
        if 'job' in r:
            result += ['repair_jobs']
    if 'commission_pct' in r:
        result += ['staff_rates']
    if 'imei' in r and 'warranty_received_at' not in r :
        if r & {'order_id', 'item_id', 'item_name'}:
            result += ['devices']
    if 'warranty_received_at' in r:
        result += ['warranty_events']
    if r & {'upfront', 'term_count', 'monthly_amount', 'due_day', 'first_due_date'}:
        result += ['instalment_schedules', 'obligations']
    elif 'initial_debt' in r:
        result += ['obligations']
    if r & {'instalment_paid_at', 'instalment_pay_amount'}:
        result += ['instalment_payments']
    if r & {'tradein', 'incoming_imei'}:
        result += ['tradeins']
    if 'lot_id' in r:
        result += ['lot_sales' if 'order_id' in r else 'lots']
    if r & {'price_from', 'new_price', 'old_price'}:
        result += ['price_history']
    if r & {'expense_amount', 'expense_date', 'expense_month', 'expense_group'}:
        result += ['expenses']
    return result


class _Builder:
    def __init__(self, src, roles, readme, orders, lines, labels, coded, catalog, staff_identity=None):
        self.src, self.roles, self.readme = src, roles, readme
        self.staff_identity = staff_identity
        self.orders = orders.set_index('order_id', drop=False)
        self.lines = lines.reindex(columns=['ik', 'item_name', 'i_base_unit']).drop_duplicates()
        self.labels = dict(labels[['ik', 'label']].itertuples(index=False)) if isinstance(labels, pd.DataFrame) else labels
        self.coded = coded
        self.cat = {'name': {}, 'aliases': {}, 'fac': {}, 'base': {}, **catalog}
        self.item_cache = {}
        self.known_items = set(self.labels or {}) | set(self.lines.ik.dropna()) | {k for typ, k in self.cat['name'] if typ == 'id'}
        self.cache = {}
        self.frames = {n: pd.DataFrame(columns=[c for c, _ in schema]) for n, schema in RELATION_SCHEMA.items()}
        self.caps, self.checks = {}, []
        self.tables = {n: [t for t, tr in roles.items() if n in _families(tr.values())] for n in RELATION_SCHEMA}
        # Detect a plausible unbound source without assigning its columns roles.
        for table, columns in getattr(src, 'raw', {}).items():
            if any(re.fullmatch(r'ngay dang ky(?: thanh vien)?|registration date|registered at',
                                _fold(str(c).replace('_', ' '))) for c in columns):
                if table not in self.tables['member_registrations']:
                    self.tables['member_registrations'].append(table)
        self.free_warranty = _free_warranty_contract(readme)
        self.conventions = _fold(readme.get('intro', '')) + ' ' + ' '.join(_fold(c.get('text', '')) for c in readme.get('conventions', []))
        self.lot_lookup = {}
        self.lot_receipts = {}
        self.lot_scopes = {}
        self.lot_items = {}
        self.shared_lot_items = {}
        self.shared_lot_keys = set()
        self.unproven_lot_costs = set()
        self.declared_lot_costs = set()
        self.unconverted_lot_costs = set()
        self.unique_lot_ids = bool(re.search(
            r'\b(?:lot ids? (?:do not repeat|(?:are )?unique)|'
            r'(?:ma lo|malo|so lo)(?: \([^)]*\))? (?:khong (?:lap|trung)|(?:la )?duy nhat))\b',
            self.conventions))
        self.import_receipts = None
        meta = getattr(src, 'meta', {})
        self.table_meta = {t['name']: t for t in meta.get('tables', [])}
        identities = meta.get('source_identities', []) + [i for t in meta.get('tables', []) for i in t.get('source_identities', [])]
        self.verified_sources = {i['extracted']: i.get('identity') or i['extracted'] for i in identities if i.get('extracted')}
        self.extra_header_keys = set()

    def verified_table_source(self, table):
        metadata = self.table_meta.get(table, {})
        identities = metadata.get('source_identities', [])
        if len(identities) == 1:
            identity = identities[0]
            if (identity.get('declared') and identity.get('identity') and identity.get('transform')
                    and identity.get('extracted') == metadata.get('source')):
                return identity
        return None

    def load(self, table):
        if table in self.cache:
            return self.cache[table]
        from src.plan.semantic import _resolve
        try:
            raw = self.src.data(table).copy()
        except Exception as exc:
            raise _Invalid('parse_error', f'{table}: source cannot be read: {exc}') from exc
        missing = set(self.roles[table]) - set(raw)
        if missing and len(raw):
            raise _Invalid('missing_roles', f'{table}: missing bound columns {sorted(missing)}')
        for col in missing:
            raw[col] = pd.Series(dtype=object)
        resolved = _resolve(raw, self.roles[table], readme=self.readme, order_ids=self.orders.index)
        rows = []
        identities = {}
        source_counts = {}
        previous_order = {}
        previous_import = {}
        sales_rows = {'item_name', 'amount'} <= set(self.roles[table].values())
        identity = self.verified_table_source(table)
        # Preserve pandas' row promotion and missing-value boxing in resolved data.
        data_rows = (row.to_dict() for _, row in resolved.iterrows())
        provenance = [c for c in ('_source', '_sheet', '_source_row', '_row', '_row_id') if c in raw]
        if not provenance:
            original_rows = ({} for _ in resolved.index)
        elif (raw.index.is_unique and raw.columns.is_unique
              and (raw.empty or pd.api.types.is_object_dtype(raw.iloc[0].dtype))):
            aligned = raw.reindex(index=resolved.index, columns=provenance)
            columns = {column: aligned[column].array for column in provenance}
            # Scalar array access retains low-precision provenance floats; both
            # record conversion and array iteration can box them differently.
            original_rows = ({column: values[pos] for column, values in columns.items()}
                             for pos in range(len(aligned)))
        else:
            original_rows = (raw.loc[index] for index in resolved.index)
        for index, data, original in zip(resolved.index, data_rows, original_rows, strict=True):
            source = _text(original.get('_source')) or table
            sheet = _text(original.get('_sheet')) or ''
            group = (source, sheet)
            pos = source_counts.get(group, 0)
            source_counts[group] = pos + 1
            source_row = next((_text(original.get(c)) for c in ('_source_row', '_row', '_row_id') if _text(original.get(c)) is not None), str(pos))
            data['_row_key'] = _key(table, source, sheet, source_row)
            data['_source_id'] = source
            # Table names remain event provenance; only a declared unique DB lot
            # may share its economic identity across table representations.
            data['_lot_source'] = None
            if (self.unique_lot_ids and identity
                    and re.search(r'\.(?:sqlite3?|db)$', identity['extracted'], re.I)
                    and (_text(original.get('_source')) is None or source == identity['extracted'])):
                data['_lot_source'] = identity['identity']
            data['_sheet'] = sheet
            data['_index'] = index
            data['_group'] = '|'.join(group) if sheet else source if '_source' in raw else ''
            oid = _text(data.get('order_id'))
            if oid is None and sales_rows and 'order_id' in resolved:
                oid = previous_order.get(group)
            if oid is not None:
                previous_order[group] = oid
                scoped = f"{data['_group']}|{oid}"
                data['order_id'] = scoped if scoped in self.orders.index else oid
            if 'import_id' in resolved:
                iid = _text(data.get('import_id')) or previous_import.get(group)
                data['import_id'] = iid
                if iid is not None:
                    previous_import[group] = iid
            content = {k: None if pd.isna(v) else v for k, v in data.items() if k != '_index'}
            row_identity = data['_row_key']
            if row_identity in identities:
                if content != identities[row_identity]:
                    raise _Invalid('conflicting_values', f'{table}: conflicting contents at source row {row_identity}')
                continue
            identities[row_identity] = content
            rows.append(data)
        self.cache[table] = rows
        return rows

    def members(self, table, rows):
        """An explicitly bound complete catalog, independent of transactions."""
        from src.agent.canonical import fold as source_fold, parse_date
        roles = self.roles[table]
        values = list(roles.values())
        if set(values) & {'order_id', 'ordered_at', 'item_id', 'item_name', 'qty', 'amount'}:
            raise _Invalid('ambiguous_key', 'registration source must be a standalone customer catalog')
        if any(values.count(role) > 1 for role in ('registered_at', 'customer_id', 'customer_name')):
            raise _Invalid('ambiguous_key', 'registration catalog has competing identity/date columns')
        metadata = self.table_meta.get(table, {})
        if len(metadata.get('source_identities', [])) > 1 or len({r['_source_id'] for r in rows}) > 1:
            raise _Invalid('ambiguous_key', 'registration source namespaces are not proven equivalent')
        raw = self.src.data(table)
        date_col = next(c for c, role in roles.items() if role == 'registered_at')
        if not raw.index.is_unique:
            raise _Invalid('ambiguous_key', 'registration source rows are not uniquely identified')
        coded = 'customer_id' in values
        seen_names, labels, facts = {}, {}, []
        for row in rows:
            original = raw.loc[row['_index']]
            if pd.api.types.is_number(original[date_col]):
                raise _Invalid('parse_error', 'numeric registration date has no declared epoch')
            day = _date(row.get('registered_at'))
            raw_day = original[date_col]
            if isinstance(raw_day, str):
                clock = r'(?:[ t,]+\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?)?'
                whole = (r'(?:\d{4}-\d{1,2}-\d{1,2}' + clock +
                         r'|\d{1,2}[/.-]\d{1,2}[/.-](?:\d{4}|\d{2})' + clock +
                         r'|(?:ngay\s*)?\d{1,2}\s*(?:thg|thang)\s*\d{1,2},?\s*(?:nam\s*)?\d{4})')
                parsed = parse_date(raw_day, allow_serial=False)
                if not re.fullmatch(whole, source_fold(raw_day)) or parsed is None or parsed.date() != day:
                    raise _Invalid('parse_error', 'registration date is incomplete or disagrees with its raw value')
            elif _date(raw_day) != day:
                raise _Invalid('parse_error', 'registration date disagrees with its typed raw value')
            if coded:
                code_col = next(c for c, role in roles.items() if role == 'customer_id')
                if pd.api.types.is_bool_dtype(type(original[code_col])):
                    raise _Invalid('parse_error', 'boolean is not a member identity code')
            identity = _text(row.get('customer_id' if coded else 'customer_name'))
            if not identity or (not coded and not isinstance(row.get('customer_name'), str)):
                raise _Invalid('partial_values', 'registration member identity is missing or invalid')
            if coded:
                label = _text(row.get('customer_name'))
                if label and identity in labels and labels[identity] != label:
                    raise _Invalid('ambiguous_key', 'one member code has conflicting names')
                if label:
                    labels[identity] = label
            else:
                # Same-name people cannot be merged using accents or phone tails.
                content = {c: None if pd.isna(v) else str(v) for c, v in original.items()
                           if not str(c).startswith('_') and '__' not in str(c)}
                signature = json.dumps(content, sort_keys=True, ensure_ascii=False)
                ambiguity_key = unicodedata.normalize('NFC', identity).casefold()
                if ambiguity_key in seen_names and seen_names[ambiguity_key] != signature:
                    raise _Invalid('ambiguous_key', 'name-only registration identity is ambiguous')
                seen_names[ambiguity_key] = signature
            facts.append(dict(member_key=_key('code' if coded else 'name', identity), d=day))
        return facts

    def order(self, row, table, synthetic=False):
        oid = _text(row.get('order_id'))
        if oid is None and synthetic:
            oid = f"{table}|{row['_index']}"
        if oid not in self.orders.index:
            raise _Invalid('unmatched_foreign_key', f'order {oid!r} not in canonical orders')
        if not self.orders.index.is_unique:
            raise _Invalid('ambiguous_key', 'canonical order identity is not unique')
        return oid

    def item(self, row):
        from src.plan.semantic import _item_keys
        kid, name = _text(row.get('item_id')), _text(row.get('item_name'))
        if (kid, name) in self.item_cache:
            return self.item_cache[kid, name]
        labels = self.labels or {}
        matches = {k for k, label in labels.items() if _fold(label) == _fold(name)} if name else set()
        if kid is None and len(matches) > 1:
            raise _Invalid('ambiguous_key', 'item name resolves to multiple item codes')
        key = _item_keys(pd.Series([kid], dtype=object), pd.Series([name], dtype=object), self.lines, labels, self.coded, self.cat).iloc[0]
        if _text(key) is None or (self.coded and key not in self.known_items):
            raise _Invalid('unmatched_foreign_key', f'unmatched item {kid or name!r}')
        self.item_cache[kid, name] = key
        return key

    def factor(self, row, ik):
        unit = _fold(row.get('import_unit', row.get('unit')))
        if not unit:
            return 1.0
        keys = [('id', _text(row.get('item_id'))), ('nm', _fold(row.get('item_name')))]
        for key in keys:
            if (key, unit) in self.cat['fac']:
                value = _number(self.cat['fac'][(key, unit)])
                if value <= 0:
                    raise _Invalid('conflicting_values', 'unit factor must be positive')
                return value
            if _fold(self.cat['base'].get(key)) == unit:
                return 1.0
        base = self.lines[self.lines.ik.eq(ik)]
        if 'i_base_unit' in base and any(base.i_base_unit.map(_fold).eq(unit)):
            return 1.0
        raise _Invalid('partial_values', f'unknown unit conversion: {unit}')

    def quantity(self, row, ik):
        if _text(row.get('qty_base')) is not None:
            return _number(row['qty_base'])
        return _number(row.get('qty')) * self.factor(row, ik)

    def run(self, name, fn):
        tables = self.tables[name]
        provenance = []
        cap = dict(status='absent', reason=None, sources=provenance, rows=0, valid_rows=0, null_rows=0, date_range=[None, None])
        self.caps[name] = cap
        if not tables:
            return
        rows = []
        try:
            if name == 'member_registrations' and len(tables) != 1:
                raise _Invalid('ambiguous_key', 'registration catalogs have no proven shared identity namespace')
            for table in tables:
                self.require_roles(name, table)
                records = self.load(table)
                provenance.append({'table': table, 'source_id': sorted({r['_source_id'] for r in records}) or [table],
                                   'columns': {role: col for col, role in self.roles[table].items()},
                                   'row_keys': [r['_row_key'] for r in records]})
                cap['rows'] += len(records)
                rows.extend(fn(table, records))
            self.frames[name] = pd.DataFrame(rows, columns=[c for c, _ in RELATION_SCHEMA[name]])
            cap['status'] = 'available' if rows else 'empty'
            cap['valid_rows'] = len(rows)
            dates = [v for row in rows for key, v in row.items() if key in {'d', 'received_date', 'effective_at', 'origin_date'} and v is not None]
            if dates:
                cap['date_range'] = [str(min(dates)), str(max(dates))]
            self.checks.append({'name': name, 'passed': True, 'detail': f'{len(rows)} facts from {len(tables)} sources'})
        except (ValueError, KeyError, TypeError, OverflowError) as exc:
            cap.update(status='error', reason=getattr(exc, 'reason', 'parse_error'), null_rows=max(cap['rows'] - len(rows), 0))
            cap['detail'] = str(exc)
            self.checks.append({'name': name, 'passed': False, 'detail': str(exc)})

    def require_roles(self, name, table):
        r = set(self.roles[table].values())
        required = {
            'member_registrations': [{'registered_at'}, {'customer_id', 'customer_name'}],
            'repair_jobs': [{'job'}], 'staff_rates': [{'staff'}, {'commission_pct'}],
            'devices': [{'imei'}, {'item_id', 'item_name'}],
            'warranty_events': [{'warranty_received_at'}, {'imei'}],
            'obligations': [{'order_id'}, {'upfront', 'initial_debt'}],
            'instalment_schedules': [{'order_id'}, {'upfront'}, {'term_count'}, {'monthly_amount'}, {'due_day'}],
            'instalment_payments': [{'order_id'}, {'instalment_paid_at'}, {'instalment_pay_amount'}],
            'tradeins': [{'order_id'}, {'tradein'}],
            'lots': [{'import_id'}, {'lot_id'}, {'item_id', 'item_name'}, {'qty', 'qty_base'}, {'expiry'}],
            'lot_sales': [{'order_id'}, {'lot_id'}, {'qty', 'qty_base'}],
            'price_history': [{'item_id', 'item_name'}, {'price_from'}, {'new_price'}],
            'expenses': [{'expense_amount'}, {'expense_date', 'expense_month', 'date'}],
        }.get(name, [])
        missing = [sorted(group) for group in required if not group & r]
        if missing:
            raise _Invalid('missing_roles', f'{table}: {name} needs roles {missing}')

    def finalize_unique(self, name, keys, ignore=()):
        if self.caps[name]['status'] == 'error':
            return
        rows = self.frames[name].to_dict('records')
        try:
            seen, kept = {}, []
            for row in rows:
                key = tuple(row[k] for k in keys)
                content = {k: (None if pd.isna(v) else v) for k, v in row.items() if k not in ignore}
                if key in seen:
                    if content != seen[key]:
                        raise _Invalid('conflicting_values', f'{name}: conflicting {keys} at {key}')
                else:
                    seen[key] = content
                    kept.append(row)
            self.frames[name] = pd.DataFrame(kept, columns=self.frames[name].columns)
            self.caps[name]['valid_rows'] = len(kept)
        except _Invalid as exc:
            self.caps[name].update(status='error', reason=exc.reason, detail=str(exc))
            self.checks.append({'name': name, 'passed': False, 'detail': str(exc)})

    def extras(self, table, rows):
        if rows and 'order_id' in self.roles[table].values():
            raw = self.src.data(table)
            if raw.index.is_unique and raw.columns.is_unique:
                literal = getattr(self.src, 'raw', {}).get(table, list(raw))
                literal = [c for c in literal if c in raw and not c.startswith('_') and '__' not in c]
                original = raw.reindex(index=[row['_index'] for row in rows], columns=literal).copy()
                order_column = next(c for c, role in self.roles[table].items() if role == 'order_id')
                # §8 duplicates require every literal cell, within one written
                # invoice/source. Retain physical event keys from the first row.
                original[order_column] = [row.get('order_id') for row in rows]
                original['_invoice_source'] = [row['_source_id'] for row in rows]
                original['_invoice_sheet'] = [row['_sheet'] for row in rows]
                rows = [row for row, duplicate in zip(rows, original.duplicated(), strict=True) if not duplicate]
        facts, headers = [], {}
        for row in rows:
            kind = _fold(row.get('extra_kind'))
            label = _fold(row.get('item_name'))
            no_qty = all(_text(row.get(c)) is None for c in ('qty', 'qty_base'))
            if not kind and no_qty:
                if re.fullmatch(r'voucher(?:\s+.*)?', label):
                    kind = 'voucher'
                elif re.fullmatch(r'dung \d+ diem', label):
                    kind = 'points'
                elif label in {'phi ship', 'phi giao', 'phi giao hang', 'shipping'}:
                    kind = 'shipping'
                elif label.startswith('giam gia') and _text(row.get('amount')) is not None:
                    raise _Invalid('parse_error', 'discount row has no bound voucher/points kind')
            header_present = any(_text(row.get(c)) is not None for c in ('ship_fee', 'voucher_amount', 'points_amount'))
            if not kind and not header_present:
                continue
            oid = self.order(row, table, synthetic=True)
            if kind:
                if kind not in {'voucher', 'points', 'shipping'}:
                    raise _Invalid('parse_error', f'unknown invoice extra kind {kind}')
                facts.append(dict(extra_key=row['_row_key'], order_id=oid, kind=kind, signed_amount=_number(row.get('amount'))))
            for role, header_kind in [('ship_fee', 'shipping'), ('voucher_amount', 'voucher'), ('points_amount', 'points')]:
                if _text(row.get(role)) is None:
                    continue
                value = _number(row[role])
                key = (oid, header_kind)
                if key in headers and headers[key] != value:
                    raise _Invalid('conflicting_values', 'repeated invoice header amounts disagree')
                headers[key] = value
        event_totals = {}
        for fact in facts:
            key = (fact['order_id'], fact['kind'])
            event_totals[key] = event_totals.get(key, 0) + fact['signed_amount']
        for (oid, kind), value in headers.items():
            key = (oid, kind)
            if key in event_totals:
                if not math.isclose(event_totals[key], value, abs_tol=1e-8):
                    raise _Invalid('conflicting_values', 'invoice header and extra rows disagree')
            else:
                key = _key(table, oid, kind, 'header')
                self.extra_header_keys.add(key)
                facts.append(dict(extra_key=key, order_id=oid, kind=kind, signed_amount=value))
        return facts

    def tickets(self, table, rows):
        facts = []
        for row in rows:
            oid = self.order(row, table, synthetic=True)
            plate, model = _text(row.get('plate')), _text(row.get('model'))
            vehicle = _text(row.get('vehicle'))
            if vehicle:
                match = re.fullmatch(r'\s*(.*?)\s*[-–,(]?\s*(\d{2}[A-Za-z]{1,2}[\d]?[- .]\d{3,5}(?:\.\d{2})?)\s*\)?\s*', vehicle)
                if not match:
                    raise _Invalid('parse_error', 'vehicle does not have an unambiguous model/plate')
                inferred_model, inferred_plate = match.groups()
                if plate and _fold(plate) != _fold(inferred_plate):
                    raise _Invalid('conflicting_values', 'vehicle and plate columns disagree')
                plate, model = plate or inferred_plate, model or inferred_model.strip(' -,(')
            warranty = _boolean(row.get('warranty'))
            if 'warranty' not in row and 'note' in row:
                note = _fold(row.get('note'))
                complete_notes = bool(re.search(
                    r'(?:moi|tat ca) phieu bao hanh (?:deu|luon) ghi chu bao hanh|'
                    r'phieu khong (?:ghi chu|co ghi chu) bao hanh (?:la|thi la) phieu khong bao hanh|'
                    r'all warranty visits are marked warranty in notes', self.conventions))
                if re.match(r'(?:bao hanh|warranty)\b', note):
                    warranty = True
                elif re.match(r'(?:khong bao hanh|no warranty)\b', note) or complete_notes:
                    warranty = False
            money = _number(self.orders.loc[oid, 'order_total'], optional=True)
            if warranty and money is not None and money != 0:
                raise _Invalid('conflicting_values', 'warranty visit conflicts with nonzero ticket money')
            if warranty is None and self.free_warranty and money is not None and money > 0:
                warranty = False
            facts.append(dict(order_id=oid, plate=plate, model=model, warranty=warranty))
        return _unique(facts, ['order_id'])

    def jobs(self, table, rows):
        facts = []
        for row in rows:
            oid = self.order(row, table, synthetic=True)
            text = _text(row.get('job'))
            if not text:
                raise _Invalid('partial_values', 'missing repair job')
            seen = set()
            for job in re.split(r'[,;+\n]|\s+và\s+', text):
                normalized = _fold(job)
                if not normalized:
                    continue
                key = _JOB_ALIASES.get(normalized, normalized)
                if key not in seen:
                    facts.append(dict(order_id=oid, job_key=key, job=job.strip()))
                    seen.add(key)
        return facts

    def rates(self, table, rows):
        from src.plan.staff_identity import StaffIdentity
        identity = self.staff_identity or StaffIdentity(self.src, self.roles, self.readme)
        candidates = {}
        for row in rows:
            staff = _text(row.get('staff'))
            if not staff:
                raise _Invalid('partial_values', 'missing staff name')
            rate = _number(row.get('commission_pct'))
            if not 0 <= rate <= 100:
                raise _Invalid('conflicting_values', 'commission percent outside 0..100')
            canonical = identity.canonical(staff)
            candidates.setdefault(canonical, set()).add(rate)
        facts = []
        for canonical in self.orders.get('staff', pd.Series(dtype=object)).dropna().unique():
            matches = identity.matches(canonical)
            if len(matches) > 1:
                raise _Invalid('ambiguous_key', f'ambiguous staff alias: {canonical}')
            values = candidates.get(identity.canonical(canonical), set())
            if len(values) > 1:
                raise _Invalid('conflicting_values', f'conflicting commission rates: {canonical}')
            if values:
                facts.append(dict(staff=canonical, commission_pct=next(iter(values))))
        if rows and not facts:
            raise _Invalid('unmatched_foreign_key', 'no commission staff matches canonical order staff')
        return facts

    def devices(self, table, rows):
        facts = []
        for row in rows:
            imeis = _text(row.get('imei'))
            if not imeis:
                continue  # accessories are not devices
            oid, ik = self.order(row, table), self.item(row)
            tokens = [x.strip() for x in re.split(r'[,;\n]|\s+/\s+', imeis) if x.strip()]
            if len(tokens) != len(set(tokens)):
                raise _Invalid('ambiguous_key', 'same sold IMEI repeated in one source row')
            for imei in tokens:
                facts.append(dict(device_key=_key(row['_row_key'], imei), order_id=oid, imei=imei, ik=ik))
        return facts

    def warranty(self, table, rows):
        if self.caps['devices']['status'] == 'error':
            raise _Invalid('unmatched_foreign_key', 'sold device linkage is invalid')
        facts = []
        for row in rows:
            imei = _text(row.get('imei'))
            d = _date(row.get('warranty_received_at'))
            matching = self.frames['devices'][self.frames['devices'].imei.eq(imei)]
            if len(matching) != 1:
                raise _Invalid('ambiguous_key' if len(matching) > 1 else 'unmatched_foreign_key', 'warranty IMEI must match exactly one sold occurrence')
            sold = matching.iloc[0]
            if _date(self.orders.loc[sold.order_id, 'd']) > d:
                raise _Invalid('conflicting_values', 'warranty receipt predates the sold device')
            ik = sold.ik
            name = self.labels.get(ik) or self.cat['name'].get(('id', ik))
            model = re.split(r'\b\d+\s*GB\b', name, maxsplit=1, flags=re.I)[0].strip() if name else None
            brand = 'Apple' if name and _fold(name).startswith('iphone') else name.split()[0] if name else None
            brand = self.cat.get('brand', {}).get(('id', ik), brand)
            model = self.cat.get('model_line', {}).get(('id', ik), model)
            facts.append(dict(event_key=row['_row_key'], d=d, imei=imei, ik=ik, brand=brand, model_line=model,
                              recorded_model_line=_text(row.get('model_line'))))
        return facts

    def contract(self, table, row):
        oid = self.order(row, table)
        total = _number(self.orders.loc[oid, 'order_total'])
        if _text(row.get('order_total')) is not None and not math.isclose(total, _number(row['order_total']), rel_tol=0, abs_tol=1e-8):
            raise _Invalid('conflicting_values', 'contract payable disagrees with canonical sale')
        origin = _date(self.orders.loc[oid, 'd'])
        upfront = _number(row.get('upfront'))
        principal = total - upfront
        if upfront < 0 or principal < 0:
            raise _Invalid('conflicting_values', 'upfront exceeds payable or is negative')
        if _text(row.get('initial_debt')) is not None and not math.isclose(_number(row['initial_debt']), principal, abs_tol=1e-8):
            raise _Invalid('conflicting_values', 'initial debt disagrees with contract principal')
        return oid, origin, principal, upfront

    def obligations(self, table, rows):
        facts = []
        for row in rows:
            if all(_text(row.get(c)) is None for c in ('upfront', 'initial_debt', 'term_count', 'monthly_amount', 'due_day')):
                if any(_text(row.get(c)) is not None for c in ('instalment_pay_amount', 'pay_amount')):
                    continue
            if 'upfront' in row:
                oid, origin, principal, upfront = self.contract(table, row)
                kind = 'instalment'
            elif 'initial_debt' in row:
                oid = self.order(row, table)
                origin = _date(self.orders.loc[oid, 'd'])
                principal = _number(row['initial_debt'])
                upfront = _number(self.orders.loc[oid, 'order_total']) - principal
                kind = 'debt'
                if principal < 0 or upfront < 0:
                    raise _Invalid('conflicting_values', 'invalid original debt')
            else:
                raise _Invalid('missing_roles', 'contract requires explicit upfront or original debt')
            facts.append(dict(order_id=oid, principal=principal, initial_paid=upfront, debt_kind=kind, origin_date=origin))
        return _unique(facts, ['order_id'])

    def schedules(self, table, rows):
        facts = []
        clip = bool(re.search(r'(vuot|khong co|khong ton tai).{0,90}(cuoi thang)|clip.{0,30}month.?end', self.conventions))
        for row in rows:
            if all(_text(row.get(c)) is None for c in ('upfront', 'term_count', 'monthly_amount', 'due_day')):
                if _text(row.get('instalment_pay_amount')) is not None:
                    continue
            oid, origin, principal, _ = self.contract(table, row)
            count = _number(row.get('term_count'))
            amount = _number(row.get('monthly_amount'))
            due_day = _number(row.get('due_day'))
            if not count.is_integer() or not 1 <= count <= 600 or not due_day.is_integer() or not 1 <= due_day <= 31 or amount < 0:
                raise _Invalid('conflicting_values', 'invalid monthly contract terms')
            if not math.isclose(count * amount, principal, rel_tol=0, abs_tol=1e-8):
                raise _Invalid('conflicting_values', 'monthly schedule does not reconcile to original principal')
            for number in range(1, int(count) + 1):
                month_index = origin.year * 12 + origin.month - 1 + number
                year, month = divmod(month_index, 12)
                month += 1
                last = calendar.monthrange(year, month)[1]
                if due_day > last and not clip:
                    raise _Invalid('ambiguous_key', 'monthly due-day overflow convention is not declared')
                due = dt.date(year, month, min(int(due_day), last))
                if number == 1 and _text(row.get('first_due_date')) is not None and _date(row['first_due_date']) != due:
                    raise _Invalid('conflicting_values', 'explicit first due date disagrees with monthly terms')
                facts.append(dict(order_id=oid, installment_no=number, due_date=due, amount=amount))
        return _unique(facts, ['order_id', 'installment_no'])

    def repayments(self, table, rows):
        facts = []
        contracts = set(self.frames['obligations'].query("debt_kind == 'instalment'").order_id)
        for row in rows:
            if all(_text(row.get(c)) is None for c in ('instalment_paid_at', 'instalment_pay_amount')):
                if _text(row.get('upfront')) is not None:
                    continue
            oid = self.order(row, table)
            if oid not in contracts or self.caps['obligations']['status'] == 'error':
                raise _Invalid('unmatched_foreign_key', 'repayment has no valid instalment obligation')
            d = _date(row.get('instalment_paid_at'))
            amount = _number(row.get('instalment_pay_amount'))
            if d < _date(self.orders.loc[oid, 'd']) or amount < 0:
                raise _Invalid('conflicting_values', 'invalid instalment repayment date/amount')
            receipt = _text(row.get('payment_id'))
            key = _key(table, row['_source_id'], row['_sheet'], receipt) if receipt else row['_row_key']
            facts.append(dict(payment_key=key, order_id=oid, d=d, amount=amount, kind='instalment'))
        return _unique(facts, ['payment_key'])

    def tradeins(self, table, rows):
        facts = []
        for row in rows:
            if _text(row.get('tradein')) is None:
                if re.search(r'trong.{0,30}(khong thu may|khong co|none)', self.conventions):
                    continue
                raise _Invalid('partial_values', 'blank trade-in offset lacks a blank-means-none convention')
            amount = _number(row['tradein'])
            if amount < 0:
                raise _Invalid('conflicting_values', 'negative trade-in offset')
            oid = self.order(row, table)
            incoming = _text(row.get('incoming_imei'))
            facts.append(dict(tradein_key=_key(oid, incoming, 'tradein'), order_id=oid, amount=amount, incoming_imei=incoming))
        return _unique(facts, ['order_id', 'incoming_imei'])

    def import_scope(self, row):
        source = row.get('_lot_source') or row['_source_id']
        return self.verified_sources.get(source, source), row['_sheet'], _text(row.get('import_id'))

    def receipt_index(self):
        from src.plan.semantic import IMPORT_CANCELLED
        if self.import_receipts is not None:
            return self.import_receipts
        receipts = {}
        for source, bindings in self.roles.items():
            roles = set(bindings.values())
            if 'import_id' not in roles or 'order_id' in roles or not roles & {'imported_at', 'date', 'import_status'}:
                continue
            for receipt in self.load(source):
                scope = self.import_scope(receipt)
                if scope[2] is None:
                    continue
                fact = receipts.setdefault(scope, {'date': None, 'cancelled': None, 'header': False})
                fact['header'] |= 'lot_id' not in roles
                status = _text(receipt.get('import_status'))
                if status is not None:
                    cancelled = bool(IMPORT_CANCELLED.search(_fold(status)))
                    if fact['cancelled'] is not None and fact['cancelled'] != cancelled:
                        raise _Invalid('conflicting_values', 'same scoped import has conflicting cancellation state')
                    fact['cancelled'] = cancelled
                value = receipt.get('imported_at', receipt.get('date'))
                if _text(value) is not None:
                    date = _date(value)
                    if fact['date'] is not None and fact['date'] != date:
                        raise _Invalid('conflicting_values', 'same scoped import has conflicting receipt dates')
                    fact['date'] = date
        self.import_receipts = receipts
        return receipts

    def lot_receipt(self, row):
        receipts = self.receipt_index()
        own = self.import_scope(row)
        candidates = [scope for scope, fact in receipts.items() if scope[2] == own[2] and (fact['date'] is not None or fact['cancelled'])]
        source_headers = [scope for scope in candidates if scope[0] == own[0] and receipts[scope]['header']]
        if own in source_headers:
            chosen = own
        elif source_headers:
            if len(source_headers) != 1:
                raise _Invalid('ambiguous_key', 'lot matches multiple import header sheets in its source')
            chosen = source_headers[0]
        elif own in candidates:
            chosen = own
        else:
            # Another lot's self-recorded receipt is never a shared import header.
            candidates = [scope for scope in candidates if receipts[scope]['header']]
            if len(candidates) != 1:
                reason = 'ambiguous_key' if candidates else 'partial_values'
                raise _Invalid(reason, 'lot must resolve to one source-scoped import receipt')
            chosen = candidates[0]
        local = receipts.get(own, {})
        target = receipts[chosen]
        if local.get('cancelled') is not None and target['cancelled'] is not None and local['cancelled'] != target['cancelled']:
            raise _Invalid('conflicting_values', 'lot and matched import header disagree about cancellation')
        if local.get('date') is not None and target['date'] is not None and local['date'] != target['date']:
            raise _Invalid('conflicting_values', 'lot and matched import header disagree about receipt date')
        return target

    def lots(self, table, rows):
        price_columns = [column for column, role in self.roles[table].items() if role == 'import_price']
        declared_price_unit = any(re.search(
            r'\b' + re.escape(_fold(table + '.' + column)) +
            r' la gia nhap mot don vi theo don vi nhap cua dong\b', _fold(convention.get('text', '')))
            for column in price_columns for convention in self.readme.get('conventions', []))
        facts = []
        for row in rows:
            lot, import_id = _text(row.get('lot_id')), _text(row.get('import_id'))
            if lot is None or import_id is None:
                raise _Invalid('partial_values', 'lot requires import and lot identity')
            receipt = self.lot_receipt(row)
            ik = self.item(row)
            scope = self.import_scope(row)
            key = _key(scope, ik, lot)
            if row.get('_lot_source'):
                identity = (scope[:2], lot)
                import_item = (import_id, ik)
                if identity in self.shared_lot_items and self.shared_lot_items[identity] != import_item:
                    raise _Invalid('conflicting_values', 'declared unique lot has conflicting import/item identity')
                self.shared_lot_items[identity] = import_item
                self.shared_lot_keys.add(key)
            self.lot_lookup.setdefault((ik, lot), set()).add(key)
            self.lot_scopes[key] = scope
            self.lot_items[key] = ik
            if receipt['cancelled']:
                continue
            qty = self.quantity(row, ik)
            if qty < 0:
                raise _Invalid('conflicting_values', 'negative received lot quantity')
            price = _number(row.get('import_price'), optional=True)
            unproven = bool(row.get('_lot_source') and price is not None
                            and not _text(row.get('import_unit', row.get('unit'))))
            cost = None
            if price is not None and not unproven:
                try:
                    cost = price / self.factor(row, ik)
                except _Invalid as exc:
                    if not row.get('_lot_source') or exc.reason != 'partial_values':
                        raise
                    unproven = True
                    self.unconverted_lot_costs.add(key)
            if declared_price_unit and cost is not None and row.get('_lot_source'):
                if (_text(row.get('qty')) is None or not _text(row.get('import_unit', row.get('unit')))):
                    raise _Invalid('partial_values', 'declared import price needs quantity and import unit')
                if not math.isclose(_number(row['qty']) * self.factor(row, ik), qty, rel_tol=0, abs_tol=1e-8):
                    raise _Invalid('conflicting_values', 'import quantity and converted lot quantity disagree')
                self.declared_lot_costs.add(key)
            if cost is None and _text(row.get('import_amount')) is not None and qty:
                cost = _number(row['import_amount']) / qty
            if unproven and cost is None:
                self.unproven_lot_costs.add(key)
            received = receipt['date']
            if received is None:
                raise _Invalid('partial_values', 'lot has no bound import receipt date')
            self.lot_receipts[key] = received
            facts.append(dict(lot_key=key, ik=ik, import_id=import_id, received_date=received,
                              expiry=_date(row.get('expiry')), qty_base=qty, unit_cost_base=cost))
        return facts

    def reconcile_lot_costs(self):
        if self.caps['lots']['status'] == 'error' or not self.shared_lot_keys:
            return
        frame = self.frames['lots']
        costs = {}
        for row in frame.itertuples(index=False):
            if row.lot_key not in self.shared_lot_keys or pd.isna(row.unit_cost_base):
                continue
            if row.lot_key in costs and not math.isclose(costs[row.lot_key], row.unit_cost_base, rel_tol=0, abs_tol=1e-8):
                self.caps['lots'].update(status='error', reason='conflicting_values', detail='same unique lot has conflicting proven base costs')
                return
            costs[row.lot_key] = row.unit_cost_base
        # A table-scoped import-unit declaration prices the identical verified lot;
        # an unlabelled duplicate price is never interpreted or compared numerically.
        for index, row in frame.iterrows():
            if row.lot_key in self.shared_lot_keys:
                unknown = (row.lot_key in self.unconverted_lot_costs or
                           row.lot_key in self.unproven_lot_costs and row.lot_key not in self.declared_lot_costs)
                frame.at[index, 'unit_cost_base'] = None if unknown else costs.get(row.lot_key)

    def allocations(self, table, rows):
        if self.caps['lots']['status'] == 'error':
            raise _Invalid('unmatched_foreign_key', 'lot imports are invalid')
        facts = []
        for row in rows:
            oid = self.order(row, table)
            lot_id = _text(row.get('lot_id'))
            if any(_text(row.get(c)) is not None for c in ('item_id', 'item_name')):
                ik = self.item(row)
                keys = self.lot_lookup.get((ik, lot_id), set())
            else:
                matches = [(item, keys) for (item, lot), keys in self.lot_lookup.items() if lot == lot_id]
                keys = set().union(*(keys for _, keys in matches))
                ik = matches[0][0] if len(matches) == 1 else None
            scope = self.import_scope(row)
            if scope[2] is not None:
                keys = {key for key in keys if self.lot_scopes[key][2] == scope[2]}
            exact_scope = {key for key in keys if self.lot_scopes[key][:2] == scope[:2]}
            source_scope = {key for key in keys if self.lot_scopes[key][0] == scope[0]}
            keys = exact_scope or source_scope or keys
            if len(keys) != 1:
                raise _Invalid('ambiguous_key' if keys else 'unmatched_foreign_key', 'allocation must resolve to exactly one imported lot')
            lot_key = next(iter(keys))
            if lot_key not in self.lot_receipts:
                raise _Invalid('unmatched_foreign_key', 'allocation refers to a cancelled import')
            ik = self.lot_items[lot_key]
            receipt = self.lot_receipts[lot_key]
            if receipt > _date(self.orders.loc[oid, 'd']):
                raise _Invalid('conflicting_values', 'lot allocation predates receipt')
            qty = self.quantity(row, ik)
            returned = _number(row.get('returned_qty'), optional=True)
            if returned is None:
                returned = 0 if 'returned_qty' not in self.roles[table].values() else None
                if self.orders.loc[oid].get('status') == 'returned':
                    raise _Invalid('partial_values', 'returned order has no recorded lot return quantity')
            if returned is None:
                raise _Invalid('partial_values', 'blank recorded returned quantity')
            # Existing returned_qty role is explicitly base quantity (sl_tra_quy_doi).
            if qty < 0 or not 0 <= returned <= qty:
                raise _Invalid('conflicting_values', 'returned lot quantity outside allocated quantity')
            returned_at = _date(row.get('returned_at'), optional=True)
            if returned_at and returned_at < _date(self.orders.loc[oid, 'd']):
                raise _Invalid('conflicting_values', 'return predates sale')
            facts.append(dict(allocation_key=row['_row_key'], order_id=oid, lot_key=lot_key, qty_base=qty,
                              returned_qty_base=returned, returned_at=returned_at))
        return facts

    def prices(self, table, rows):
        return [dict(ik=self.item(r), effective_at=_date(r.get('price_from')), price_base=_number(r.get('new_price')),
                     old_price=_number(r.get('old_price'), optional=True)) for r in rows]

    def expenses(self, table, rows):
        facts = []
        for row in rows:
            d = _date(row.get('expense_date', row.get('date')), optional=True)
            month_text = _text(row.get('expense_month'))
            month = d.replace(day=1) if d else None
            if month_text:
                parsed = None
                for fmt in ('%Y-%m', '%m/%Y', '%Y-%m-%d'):
                    try:
                        parsed = dt.datetime.strptime(month_text, fmt).date().replace(day=1)
                        break
                    except ValueError:
                        pass
                if parsed is None:
                    raise _Invalid('parse_error', 'unrecognized expense month')
                if month and month != parsed:
                    raise _Invalid('conflicting_values', 'expense month disagrees with date')
                month = parsed
            if month is None:
                raise _Invalid('partial_values', 'expense needs date or explicit calendar month')
            facts.append(dict(expense_key=row['_row_key'], month=month, d=d, amount=_number(row.get('expense_amount')),
                              category=_text(row.get('expense_group'))))
        return facts

    def field_capability(self, name, parent, invalid, reason='partial_values'):
        cap = {**self.caps[parent]}
        if cap['status'] in {'available', 'empty'} and invalid:
            cap.update(status='error', reason=reason, null_rows=int(invalid))
        self.caps[name] = cap

    def validate_price_chain(self):
        if self.caps['price_history']['status'] == 'error':
            return
        frame = self.frames['price_history'].sort_values(['ik', 'effective_at'])
        for _, group in frame.groupby('ik', sort=False):
            previous = None
            for row in group.itertuples(index=False):
                if row.price_base < 0 or (pd.notna(row.old_price) and row.old_price < 0):
                    self.caps['price_history'].update(status='error', reason='conflicting_values', detail='negative recorded price')
                if previous is not None and pd.notna(row.old_price) and not math.isclose(previous, row.old_price, abs_tol=1e-8):
                    self.caps['price_history'].update(status='error', reason='conflicting_values', detail='old price disagrees with preceding recorded price')
                previous = row.price_base
        self.frames['price_history'] = frame.reset_index(drop=True)

    def reconcile_extras(self):
        if self.caps['invoice_extras']['status'] == 'error':
            return
        frame = self.frames['invoice_extras']
        records = frame.to_dict('records')
        amounts = frame.signed_amount.to_numpy()
        groups = {}
        for index, row in enumerate(records):
            group = groups.setdefault((row['order_id'], row['kind']), [None, []])
            if row['extra_key'] in self.extra_header_keys:
                if group[0] is not None and group[0]['signed_amount'] != row['signed_amount']:
                    self.caps['invoice_extras'].update(status='error', reason='conflicting_values', detail='header and event representations disagree across sources')
                    return
                if group[0] is None:
                    group[0] = row
            else:
                group[1].append(index)
        facts = []
        for header, events in groups.values():
            # NumPy reduction preserves the previous pandas summation behavior,
            # including large signed cancellation; Python's sequential sum differs.
            if header is not None and events and not math.isclose(header['signed_amount'], amounts[events].sum(), rel_tol=0, abs_tol=1e-8):
                self.caps['invoice_extras'].update(status='error', reason='conflicting_values', detail='header and event representations disagree across sources')
                return
            facts.extend((records[index] for index in events) if events else [header])
        self.frames['invoice_extras'] = pd.DataFrame(facts, columns=frame.columns)
        self.caps['invoice_extras']['valid_rows'] = len(facts)

    def reconcile_tradeins(self):
        if self.caps['tradeins']['status'] == 'error':
            return
        facts = []
        for _, group in self.frames['tradeins'].groupby('order_id', sort=False):
            headers = group[group.incoming_imei.isna()]
            details = group[group.incoming_imei.notna()]
            values = headers.amount.unique()
            try:
                events = _unique(details.to_dict('records'), ['order_id', 'incoming_imei'])
                if len(values) > 1 or (len(values) and events and not math.isclose(values[0], sum(e['amount'] for e in events), rel_tol=0, abs_tol=1e-8)):
                    raise _Invalid('conflicting_values', 'trade-in device offsets disagree with header')
            except _Invalid as exc:
                self.caps['tradeins'].update(status='error', reason=exc.reason, detail=str(exc))
                return
            facts.extend(events if events else headers.iloc[:1].to_dict('records'))
        self.frames['tradeins'] = pd.DataFrame(facts, columns=self.frames['tradeins'].columns)
        self.caps['tradeins']['valid_rows'] = len(facts)

    def binding_provenance(self, table):
        """Project verified ingestion provenance for binding, without changing IDs."""
        metadata = self.table_meta.get(table, {})
        verified = [i for i in metadata.get('source_identities', [])
                    if all(i.get(k) for k in ('extracted', 'declared', 'identity', 'transform'))]
        raw = {(r['_source_id'], r['_sheet']) for r in self.cache.get(table, [])}
        projected = set()
        for source, sheet in raw:
            interpretations = set()
            for identity in verified:
                filename = identity['extracted']
                prefix = filename + ' / '
                if source == filename:
                    interpretations.add((filename, sheet))
                elif source.startswith(prefix) and source[len(prefix):]:
                    suffix = source[len(prefix):]
                    summary = re.fullmatch(r'\d+ sheets unioned, column _sheet', suffix)
                    if sheet and sheet != suffix and not summary:
                        continue
                    interpretations.add((filename, sheet or ('' if summary else suffix)))
            if len(interpretations) > 1:
                return None
            projected.update(interpretations or {(source, sheet)})
        single = self.verified_table_source(table)
        if (single and not any(sheet for _, sheet in raw)
                and all(source in {table, metadata.get('source')} for source, _ in raw)):
            literal_sheet = _text(metadata.get('sheet'))
            if literal_sheet and not re.search(r'\bunioned\b', literal_sheet, re.I):
                projected = {(single['extracted'], literal_sheet)}
        return projected

    def declared_sources(self):
        """A declared family without verified role-bound source coverage is repairable."""
        from src.agent.source_names import resolve_sources
        from src.plan.roles import NAME_ROLES, PLAIN_NAME_ROLES, ROLES, _plain, desc_role, norm
        extra_roles = {'upfront', 'term_count', 'monthly_amount', 'due_day', 'first_due_date', 'initial_debt',
                       'instalment_paid_at', 'instalment_pay_amount', 'warranty_received_at', 'incoming_imei',
                       'expense_month', 'returned_at', 'warranty', 'model', 'staff_aliases'}
        declarations = {}
        for column in self.readme.get('columns', []):
            label = column.get('column', '')
            role = column.get('role') or desc_role(norm(column.get('description', '')))
            role = role or (label if label in set(ROLES) | extra_roles else None)
            role = role or NAME_ROLES.get(norm(label)) or PLAIN_NAME_ROLES.get(_plain(label))
            if role:
                declarations.setdefault((column.get('file'), column.get('sheet')), set()).add(role)
        provenance = {}
        for (source, sheet), roles in declarations.items():
            for family in _families(roles):
                bound = False
                for table in self.tables[family]:
                    metadata = self.table_meta.get(table, {})
                    identities = metadata.get('source_identities', [])
                    if table not in provenance:
                        provenance[table] = self.binding_provenance(table)
                    projected = provenance[table]
                    if projected is None:
                        continue
                    if any(i.get('declared') == source for i in identities):
                        bound = True
                    physical = {r['_source_id'] for r in self.cache.get(table, [])} | {p for p, _ in projected}
                    physical |= {metadata['source']} if metadata.get('source') else set()
                    if source:
                        try:
                            matches = resolve_sources([source], physical)
                            bound |= any(i.get('declared') == source for i in matches.values())
                        except ValueError:
                            bound = False
                    if bound and sheet:
                        matching = {p for p, _ in projected}
                        if source:
                            try:
                                matching = {p for p, identity in resolve_sources([source], matching).items()
                                            if identity.get('declared') == source}
                            except ValueError:
                                matching = set()
                        bound = sheet in {s for p, s in projected if p in matching}
                    if bound:
                        break
                if not bound:
                    cap = self.caps[family]
                    cap.update(status='error', reason='unbound_declared_source', detail=f'declared {source!r}/{sheet!r} has no verified {family} binding')
                    cap['sources'].append({'table': None, 'source_id': source, 'columns': {}, 'declared_roles': sorted(roles)})
                    self.checks.append({'name': family, 'passed': False, 'detail': cap['detail']})


def build_relations(src, roles, readme, orders, lines, item_labels, coded_items, catalog, *, staff_identity=None) -> RelationBuild:
    """Build fixed optional tables. Base payments/attributes/order terms belong to semantic.py."""
    b = _Builder(src, roles, readme, orders, lines, item_labels, coded_items, catalog, staff_identity)
    for name, fn in [('member_registrations', b.members), ('invoice_extras', b.extras), ('repair_tickets', b.tickets), ('repair_jobs', b.jobs),
                     ('staff_rates', b.rates), ('devices', b.devices), ('warranty_events', b.warranty),
                     ('obligations', b.obligations), ('instalment_schedules', b.schedules),
                     ('instalment_payments', b.repayments), ('tradeins', b.tradeins), ('lots', b.lots),
                     ('lot_sales', b.allocations), ('price_history', b.prices), ('expenses', b.expenses)]:
        b.run(name, fn)
        if name == 'lots':
            b.reconcile_lot_costs()
        keys = {'member_registrations': ['member_key'], 'invoice_extras': ['extra_key'], 'repair_tickets': ['order_id'], 'repair_jobs': ['order_id', 'job_key'], 'staff_rates': ['staff'],
                'devices': ['order_id', 'imei'], 'obligations': ['order_id'], 'instalment_schedules': ['order_id', 'installment_no'],
                'instalment_payments': ['payment_key'], 'warranty_events': ['event_key'], 'lots': ['lot_key'],
                'lot_sales': ['allocation_key'], 'expenses': ['expense_key'], 'price_history': ['ik', 'effective_at']}.get(name)
        if keys:
            b.finalize_unique(name, keys, ignore=('device_key',) if name == 'devices' else ())
    if b.caps['repair_tickets']['status'] in {'available', 'empty'}:
        tickets = b.frames['repair_tickets']
        models = tickets['model']
        observations = tickets.loc[models.notna(), ['model', 'plate']].itertuples(index=False, name=None)
        aliases, evidence = observed_model_aliases(observations)
        b.frames['repair_tickets']['model'] = models.map(lambda value: aliases.get(value, value))
        b.caps['repair_tickets']['model_aliases'] = aliases
        b.caps['repair_tickets']['model_alias_evidence'] = evidence
    b.validate_price_chain()
    # Receipt labels merge only formatting equivalents; retain source spelling for output.
    from src.plan.semantic import _attribute_key, _mode
    warranty = b.frames['warranty_events']
    labels = warranty.recorded_model_line.dropna()
    display = _mode(labels.map(_attribute_key), labels)
    warranty['recorded_model_line'] = warranty.recorded_model_line.map(lambda v: display.get(_attribute_key(v)) if pd.notna(v) else None)
    b.reconcile_extras()
    b.reconcile_tradeins()
    b.declared_sources()
    for dependent, parent in [('warranty_events', 'devices'), ('lot_sales', 'lots'), ('instalment_payments', 'obligations')]:
        if b.caps[dependent]['status'] in {'available', 'empty'} and b.caps[parent]['status'] == 'error':
            b.caps[dependent].update(status='error', reason='unmatched_foreign_key', detail=f'{parent} source coverage is invalid')
    b.field_capability('repair_tickets.warranty', 'repair_tickets', b.frames['repair_tickets'].warranty.isna().sum())
    b.field_capability('repair_tickets.plate', 'repair_tickets', b.frames['repair_tickets'].plate.isna().sum())
    b.field_capability('repair_tickets.model', 'repair_tickets', b.frames['repair_tickets'].model.isna().sum())
    b.field_capability('lots.cost', 'lots', b.frames['lots'].unit_cost_base.isna().sum())
    allocations = b.frames['lot_sales']
    b.field_capability('lot_sales.return_timing', 'lot_sales', (allocations.returned_qty_base.gt(0) & allocations.returned_at.isna()).sum())
    for name, capability in b.caps.items():
        if capability['status'] == 'error' and not any(c['name'] == name and not c['passed'] for c in b.checks):
            b.checks.append({'name': name, 'passed': False, 'detail': capability.get('detail') or capability['reason']})
    return RelationBuild(b.frames, b.caps, b.checks)
