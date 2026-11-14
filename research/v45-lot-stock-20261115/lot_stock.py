"""Source-certified balances for the recorded lot universe, independent of compiler imports.

Unrecorded opening lots and external adjustments remain unknown. This fallback
never establishes complete physical inventory or monetary inventory value.
"""
import re

import duckdb

from src.evaluator import normalize_string
from src.normalizer.vn_text import strip_accents


_BOUNDARY = ('All recorded catalogue items and lot births reconcile to recorded gross sale allocations and original-lot returns; '
             'unrecorded opening inventory, external adjustments and disposals are outside this balance.')


def derive_base_quantity_tables(readme, meta, capabilities):
    """Authorize unitless qty only from its verified source/column declaration."""
    return _derive_base_tables(readme, meta, capabilities, 'qty', ('lots', 'lot_sales'))


def derive_base_return_tables(readme, meta, capabilities):
    """Return quantities need their own source-scoped unit proof."""
    return _derive_base_tables(readme, meta, capabilities, 'returned_qty', ('lot_sales',))


def _derive_base_tables(readme, meta, capabilities, role, families):
    from src.plan.roles import _descs, norm, table_sheets

    tables = {t['name']: t for t in meta.get('tables', [])}
    sheets = table_sheets(meta)
    proofs = {}
    for family in families:
        for source in capabilities.get(family, {}).get('sources', []):
            table, column = source.get('table'), source.get('columns', {}).get(role)
            if not column:
                continue
            identities = tables.get(table, {}).get('source_identities', [])
            valid = bool(identities)
            for identity in identities:
                if not all(isinstance(identity.get(k), str) and identity[k]
                           for k in ('identity', 'declared', 'extracted', 'transform')):
                    valid = False
                    break
                sheet = sheets.get(table)
                scoped = [c for c in readme.get('columns', [])
                          if norm(column) in _descs({'columns': [c]}, identity['declared'], sheet)]
                if sheet:
                    exact = [c for c in scoped if c.get('sheet') and norm(c['sheet']) == norm(sheet)]
                    scoped = exact or scoped
                descriptions = [strip_accents(normalize_string(c['description'])) for c in scoped]
                if not descriptions or any(
                    not re.search(r'\b(?:so luong|quantity|qty)\b', d)
                    or not re.search(r'\b(?:don vi co (?:ban|so)|base units?)\b', d)
                    or re.search(r'\b(?:khong|chua|not|non|before|truoc)\b', d)
                    for d in descriptions
                ):
                    valid = False
                    break
            proofs.setdefault(table, []).append(valid)
    return sorted(table for table, valid in proofs.items() if all(valid))


def certify_lot_stock(con, capabilities, data_end, *, source_contract=None):
    """Validate prepared ledgers once; callers preserve explicit stock authority.

    source_contract carries affirmative producer facts, never inferred absence:
    unrepresented_movements / missing_declared_sources must block the fallback;
    base_quantity_tables / base_return_tables name independently declared bases.
    """
    cap = dict(status='absent', reason=None, scope='recorded_lot_universe',
               coverage_boundary=_BOUNDARY, sources=[], checks=[], date_end=str(data_end) if data_end else None)
    if all(capabilities.get(name, {}).get('status', 'absent') == 'absent' for name in ('lots', 'lot_sales')):
        return cap

    def fail(reason):
        cap.update(status='error', reason=reason)
        return cap

    if data_end is None:
        return fail('recorded data end is unavailable')
    contract = source_contract or {}
    if contract.get('unrepresented_movements') or contract.get('missing_declared_sources'):
        return fail('declared inventory movements or sources are not represented')
    base_tables = contract.get('base_quantity_tables', [])
    if not isinstance(base_tables, (list, tuple, set)) or not all(isinstance(t, str) and t for t in base_tables):
        return fail('invalid source base quantity contract')
    cap['base_quantity_tables'] = sorted(base_tables)
    return_tables = contract.get('base_return_tables', [])
    if not isinstance(return_tables, (list, tuple, set)) or not all(isinstance(t, str) and t for t in return_tables):
        return fail('invalid source base return contract')
    cap['base_return_tables'] = sorted(return_tables)
    for name in ('lots', 'lot_sales'):
        source = capabilities.get(name, {})
        if source.get('status') not in {'available', 'empty'} or not source.get('sources'):
            return fail(name + ' source is absent or unusable')
        for provenance in source['sources']:
            roles = set(provenance.get('columns', {}))
            required = {'import_id', 'lot_id'} if name == 'lots' else {'order_id', 'lot_id', 'returned_qty'}
            quantity = 'qty_base' in roles or ('qty' in roles and (bool(roles & {'unit', 'import_unit'})
                or provenance.get('table') in base_tables))
            if (not provenance.get('table') or not provenance.get('source_id') or not required <= roles
                    or not quantity or name == 'lots' and not roles & {'item_id', 'item_name'}):
                return fail(name + ' provenance has incomplete keys, quantity units or return coverage')
            cap['sources'].append({k: provenance[k] for k in ('table', 'source_id', 'columns')})

    checks = [
        ('unique canonical receipt-lot keys', '''SELECT count(*) FROM (
            SELECT lot_key FROM lots GROUP BY lot_key HAVING lot_key IS NULL OR count(*) <> 1)''', []),
        ('valid receipt quantities and dates', '''SELECT count(*) FROM lots WHERE ik IS NULL OR import_id IS NULL
            OR received_date IS NULL OR received_date > ? OR qty_base IS NULL OR NOT isfinite(qty_base) OR qty_base < 0''', [data_end]),
        ('unique catalogue', '''SELECT count(*) FROM (SELECT ik FROM item_labels GROUP BY ik
            HAVING ik IS NULL OR count(*) <> 1)''', []),
        ('complete catalogue lot coverage', '''SELECT count(*) FROM item_labels i FULL JOIN
            (SELECT DISTINCT ik FROM lots) l USING(ik) WHERE i.ik IS NULL OR l.ik IS NULL''', []),
        ('usable unit factors', '''SELECT count(*) FROM unit_factors f LEFT JOIN item_labels i USING(ik)
            WHERE i.ik IS NULL OR f.unit IS NULL OR f.factor IS NULL OR NOT isfinite(f.factor) OR f.factor <= 0''', []),
        ('consistent unit factors', '''SELECT count(*) FROM (SELECT ik, unit FROM unit_factors
            GROUP BY ik, unit HAVING count(DISTINCT factor) <> 1)''', []),
        ('recorded base unit per item', '''SELECT count(*) FROM item_labels i WHERE NOT EXISTS
            (SELECT 1 FROM unit_factors f WHERE f.ik=i.ik AND f.factor=1)''', []),
        ('unique dated order identities', '''SELECT count(*) FROM (SELECT order_id FROM orders GROUP BY order_id
            HAVING order_id IS NULL OR count(*) <> 1)''', []),
        ('known dated order states', '''SELECT count(*) FROM orders WHERE d IS NULL OR d > ? OR status IS NULL''', [data_end]),
        ('unique allocation identities', '''SELECT count(*) FROM (SELECT allocation_key FROM lot_sales GROUP BY allocation_key
            HAVING allocation_key IS NULL OR count(*) <> 1)''', []),
        ('complete valid allocation quantities', '''SELECT count(*) FROM lot_sales a
            LEFT JOIN lots l USING(lot_key) LEFT JOIN orders o USING(order_id)
            WHERE l.lot_key IS NULL OR o.order_id IS NULL OR o.status='cancelled'
            OR o.d < l.received_date OR a.qty_base IS NULL OR NOT isfinite(a.qty_base) OR a.qty_base < 0
            OR a.returned_qty_base IS NULL OR NOT isfinite(a.returned_qty_base)
            OR a.returned_qty_base < 0 OR a.returned_qty_base > a.qty_base
            OR a.returned_at < o.d OR a.returned_at > ?''', [data_end]),
        ('complete sale keys and conversions', '''SELECT count(*) FROM lines s
            LEFT JOIN orders o USING(order_id) LEFT JOIN item_labels i USING(ik)
            WHERE o.order_id IS NULL OR s.service IS NULL OR
            (o.status <> 'cancelled' AND NOT s.service AND
             (i.ik IS NULL OR s.qty_base IS NULL OR NOT isfinite(s.qty_base) OR s.qty_base < 0
              OR s.i_base_unit IS NULL))''', []),
        ('gross sale allocation reconciliation', '''SELECT count(*) FROM
            (SELECT s.order_id, s.ik, sum(s.qty_base) q FROM lines s JOIN orders o USING(order_id)
             WHERE o.status <> 'cancelled' AND NOT s.service GROUP BY 1,2) s
            FULL JOIN (SELECT a.order_id, l.ik, sum(a.qty_base) q FROM lot_sales a
                       JOIN lots l USING(lot_key) JOIN orders o USING(order_id)
                       WHERE o.status <> 'cancelled' GROUP BY 1,2) a USING(order_id,ik)
            WHERE s.order_id IS NULL OR a.order_id IS NULL OR NOT isfinite(s.q)
               OR NOT isfinite(a.q) OR abs(s.q-a.q) > 1e-8''', []),
        ('nonnegative end lot balances', '''SELECT count(*) FROM lots l LEFT JOIN
            (SELECT lot_key, sum(qty_base-returned_qty_base) q FROM lot_sales GROUP BY 1) a USING(lot_key)
            WHERE NOT isfinite(l.qty_base-coalesce(a.q,0)) OR l.qty_base-coalesce(a.q,0) < -1e-8''', []),
        ('finite item balances', '''SELECT count(*) FROM (SELECT l.ik,
            sum(l.qty_base-coalesce(a.q,0)) stock FROM lots l LEFT JOIN
            (SELECT lot_key, sum(qty_base-returned_qty_base) q FROM lot_sales GROUP BY 1) a USING(lot_key)
            GROUP BY l.ik) WHERE NOT isfinite(stock)''', []),
    ]
    try:
        if not con.execute('SELECT count(*) FROM lots').fetchone()[0]:
            return fail('no recorded receipt-born lot universe')
        for name, sql, params in checks:
            count = con.execute(sql, params).fetchone()[0]
            cap['checks'].append(dict(name=name, violations=count))
            if count:
                return fail(name)
        bases = {(ik, unit) for ik, unit in con.execute('SELECT ik, unit FROM unit_factors WHERE factor=1').fetchall()}
        for ik, unit in con.execute('''SELECT DISTINCT s.ik, s.i_base_unit FROM lines s JOIN orders o USING(order_id)
                WHERE o.status <> 'cancelled' AND NOT s.service''').fetchall():
            if (ik, strip_accents(normalize_string(unit))) not in bases:
                return fail('sale base unit is not a recorded factor of one')
        if con.execute('SELECT count(*) FROM lot_sales WHERE returned_qty_base > 0').fetchone()[0]:
            if any(s['table'] not in return_tables for s in capabilities['lot_sales']['sources']):
                return fail('positive lot returns have no independent source base unit declaration')
        cap['undated_returns'] = con.execute('''SELECT count(*) FROM lot_sales
            WHERE returned_qty_base > 0 AND returned_at IS NULL''').fetchone()[0]
        cap['rows'] = con.execute('SELECT count(*) FROM lots').fetchone()[0]
        cap['allocation_rows'] = con.execute('SELECT count(*) FROM lot_sales').fetchone()[0]
    except (duckdb.Error, ValueError, TypeError) as exc:
        return fail('recorded lot validation failed: ' + str(exc))
    cap['status'] = 'available'
    return cap


def lot_stock_sql(capability, top, data_end):
    """Return item/base-quantity SQL; expiry never removes physical lot balance."""
    if capability.get('status') != 'available':
        raise ValueError('recorded lot stock unavailable: ' + str(capability.get('reason')))
    if data_end is None or capability.get('date_end') != str(data_end):
        raise ValueError('recorded lot stock has no matching source coverage end')
    if capability.get('undated_returns') and top < data_end:
        raise ValueError('lot return timing unavailable for historical replay')
    sql = '''WITH remaining AS (
        SELECT l.ik, l.qty_base-coalesce((SELECT sum(a.qty_base-
            CASE WHEN a.returned_at <= ? OR (a.returned_at IS NULL AND ?)
                 THEN a.returned_qty_base ELSE 0 END)
            FROM lot_sales a JOIN orders o USING(order_id)
            WHERE a.lot_key=l.lot_key AND o.status <> 'cancelled' AND o.d <= ?),0) stock
        FROM lots l WHERE l.received_date <= ?)
        SELECT i.ik, CASE WHEN bool_or(r.stock < -1e-8) THEN error('negative recorded lot balance at cutoff')
                    WHEN NOT isfinite(coalesce(sum(r.stock),0)) THEN error('nonfinite recorded lot balance at cutoff')
                    ELSE coalesce(sum(r.stock),0) END AS stock
        FROM item_labels i LEFT JOIN remaining r USING(ik) GROUP BY i.ik'''
    return sql, [top, top >= data_end, top, top]
