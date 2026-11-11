"""Closed auxiliary queries; every aggregate keeps its source's economic grain."""
from datetime import date, timedelta

from src.plan.semantic import fold

EXTRAS = {'voucher_total':'voucher','points_total':'points','ship_total':'shipping'}
INSTALMENTS = {'instalments_due','instalments_left','instalments_overdue','overdue_customers'}
EXPIRY = {'expiring_value','expiring_lots','expiring_items','nearest_expiry'}
PRICES = {'price_effect','price_change_date'}
EXTENDED = set(EXTRAS) | INSTALMENTS | EXPIRY | PRICES | {'new_members','delivered_qty','net_profit','commission','plate_count','repeat_plates','warranty_rate','warranty_events','warrantied_devices','instalments_matured','tradein_total','customer_pays','active_days','delivery_orders','customer_purchase_days','avg_customer_pays','avg_unit_revenue'}
REPAIR_FIELDS = {'plate','model','job','warranty'}
DEPENDENCIES = {
    'new_members':['member_registrations'],
    'delivered_qty':['delivery_lines'],
    **{m:['invoice_extras'] for m in EXTRAS},
    **{m:['obligations','instalment_schedules'] for m in INSTALMENTS},
    **{m:['lots','lot_sales'] for m in EXPIRY},
    **{m:['price_history'] for m in PRICES},
    'net_profit':['expenses'], 'commission':['repair_tickets','staff_rates'],
    'plate_count':['repair_tickets','repair_tickets.plate'],
    'repeat_plates':['repair_tickets','repair_tickets.plate','repair_tickets.warranty'],
    'tradein_total':['tradeins'], 'customer_pays':[], 'active_days':[],
    'warranty_events':['warranty_events'],
    'warrantied_devices':['devices','warranty_events'],
    'instalments_matured':['obligations','instalment_schedules'],
}


def require(sem, relation, *, optional=False):
    from src.plan.compiler import ExecError, Unanswerable
    cap = sem.profile.get('capabilities', {}).get(relation, {'status':'absent'})
    state = cap.get('status')
    if state == 'error':
        raise ExecError(f'{relation} source unreadable: {cap.get("reason")}')
    if state not in {'available','empty'} and not optional:
        raise Unanswerable(f'shop does not record {relation}')
    return state


def profile_relations(con, caps):
    good = lambda r: caps.get(r, {}).get('status') in {'available','empty'}
    measures = {m for m, rs in DEPENDENCIES.items() if rs and all(good(r) for r in rs)}
    if good('repair_tickets'):
        measures.add('active_days')
        if good('repair_tickets.warranty'):
            measures.add('warranty_rate')
    elif good('warranty_events') and good('devices'):
        measures.add('warranty_rate')
    if con.execute('SELECT count(order_total) FROM orders').fetchone()[0]:
        measures.add('customer_pays')
    if con.execute('SELECT count(qty_base) FROM lines').fetchone()[0]:
        measures.add('price_effect')
    if con.execute('SELECT count(staff) FROM orders').fetchone()[0]:
        measures.add('active_days')
    if con.execute('SELECT count(ckey) FROM orders WHERE NOT walk_in').fetchone()[0]:
        measures.add('customer_purchase_days')
    if good('obligations'):
        measures |= {'debt_left','debt_age','debt_added','debt_collected'}
    fields = [f for f, r in [('plate','repair_tickets.plate'),('model','repair_tickets.model'),('job','repair_jobs'),('warranty','repair_tickets.warranty'),('tradein','tradeins')] if good(r)]
    return {'measures':measures,'fields':fields,'extended_debt':any(caps.get(r,{}).get('status','absent') != 'absent' for r in ('obligations','instalment_payments'))}


def available_relations(sem, m, where, by):
    from src.plan.compiler import ExecError, Unanswerable
    fs = {w['field'] for w in where} | ({by} if by else set())
    for f in fs & REPAIR_FIELDS:
        require(sem, 'repair_jobs' if f == 'job' else 'repair_tickets.' + f)
        if f == 'job':
            require(sem,'repair_tickets.warranty')
    if 'tradein' in fs:
        require(sem,'tradeins')
    if by == 'job' and m != 'order_count':
        raise ExecError('by job supports distinct ticket counts only; per-job money is not recorded')
    if m not in EXTENDED:
        # Optional contract failures invalidate debt, not ordinary sales.
        if m in {'debt_left','debt_age','debt_added','debt_collected'}:
            for r in ('obligations','instalment_payments'):
                require(sem,r,optional=True)
        return False
    if m == 'delivered_qty':
        if sem.profile.get('capabilities', {}).get('delivery_lines', {}).get('status') not in {'available','empty'}:
            raise ExecError('delivery quantities require a complete verified physical item ledger')
    elif m == 'delivery_orders':
        if sem.profile.get('deliveries_unreadable'):
            raise ExecError('delivery source unreadable')
        if 'delivery_batches' not in sem.profile.get('measures',[]):
            raise Unanswerable('shop does not record deliveries')
    elif m == 'warranty_rate':
        if sem.profile.get('ticket_ledger'):
            require(sem,'repair_tickets'); require(sem,'repair_tickets.warranty')
        else:
            require(sem,'warranty_events'); require(sem,'devices')
    else:
        for r in DEPENDENCIES.get(m,[]):
            if m != 'price_effect': require(sem,r)
    if m in INSTALMENTS:
        require(sem,'instalment_payments',optional=True)
    if m in EXPIRY:
        if m == 'expiring_value': require(sem,'lots.cost')
    if m == 'customer_purchase_days' and not sem.has_customers:
        raise Unanswerable('shop does not record customers')
    allowed = {'customer','customer_group','walk_in','channel','payment_method','staff','status','weekday','order_revenue'}
    groups = {None,'day','week','month','customer','customer_group','staff','channel','payment_method','order'}
    if m in EXPIRY | PRICES:
        allowed, groups = {'item'}, {None}
    elif m == 'instalments_matured':
        allowed, groups = {'customer'}, {None}
    elif m == 'warrantied_devices':
        allowed, groups = {'item','brand','model_line'}, {None}
    elif m in {'warranty_rate','warranty_events'} and not sem.profile.get('ticket_ledger'):
        allowed, groups = {'item','brand','model_line'}, {None}
        if m == 'warranty_events': groups.add('model_line')
    elif m in {'commission','plate_count','repeat_plates','warranty_rate','active_days'}:
        allowed |= REPAIR_FIELDS; groups |= {'plate','model'}
    elif m in {'new_members', 'net_profit'}: allowed, groups = set(), {None}
    elif m == 'delivered_qty': allowed, groups = {'item'}, {None}
    elif m == 'delivery_orders': groups={None}; allowed -= {'order_revenue'}
    if m == 'repeat_plates': groups = {None,'plate'}
    if m == 'active_days':
        allowed, groups = {'staff','weekday'}, {None,'staff','day','week','month'}
    if m == 'customer_purchase_days':
        allowed, groups = {'customer','customer_group','weekday'}, {None,'customer'}
        scoped = [w for w in where if w['field'] == 'customer' and
                  (w.get('op','eq') == 'eq' or w.get('op') == 'in' and len(w['value']) == 1)]
        if by != 'customer' and not scoped:
            raise ExecError('customer_purchase_days needs an exact customer or customer grouping')
    unsupported = {w['field'] for w in where} - allowed
    if unsupported or by not in groups:
        raise ExecError(f'{m} unsupported filters/grouping: {sorted(unsupported)} / {by}')
    return True


def compile_relation(m,args,where,rng,by,sem,names,as_of,trace):
    from src.plan.compiler import Query, ExecError, Unanswerable, _cond, _select, run, OPEN_ORDER
    top = min(rng[1],as_of)
    start = rng[0]
    conds = [('d <= ?',[top])] + ([('d >= ?',[start])] if start else [])
    filters = [_cond(w,names) for w in where]
    counted = [('counted',[])]
    if m == 'new_members':
        return _select('count(*)', 'member_registrations', conds, None)
    if m == 'delivered_qty':
        unit = fold(args['unit'])
        cap = sem.profile.get('capabilities', {}).get('delivery_lines', {})
        if unit not in cap.get('units', []): raise ExecError('requested delivery unit is not source-proven')
        cohort = _select('order_id', 'orders', conds, None)
        scope = ' AND e.ik = ?' if where else ''
        item_params = names.resolve('item', where[0]['value']) if where else []
        if item_params and not run(sem,Query('SELECT count(*) FROM delivery_unit_factors WHERE ik=? AND unit=?', [item_params[0],unit]),trace=trace)[0][0]:
            raise ExecError('requested delivery unit is not proven for the selected item')
        source = f'(SELECT e.* FROM delivery_lines e WHERE e.d <= ? AND e.order_id IN ({cohort.sql}){scope}) e'
        params = [as_of, *cohort.params, *item_params]
        joined = source+' LEFT JOIN delivery_unit_factors f ON f.ik=e.ik AND f.unit=?'
        missing = Query('SELECT count(*) FROM '+joined+' WHERE f.factor IS NULL', [*params,unit])
        if run(sem,missing,trace=trace)[0][0]:
            raise ExecError('selected physical delivery item has no conversion to the requested unit')
        return Query('SELECT coalesce(sum(e.qty_base / f.factor),0) FROM '+joined, [*params,unit])
    if m == 'instalments_matured':
        src = "(SELECT o.*, s.due_date FROM instalment_schedules s JOIN obligations b USING(order_id) JOIN orders o USING(order_id) WHERE b.debt_kind='instalment')"
        return _select('count(*)',src,[(OPEN_ORDER,[]),('d <= ?',[top]),('due_date <= ?',[top])]+filters,None)
    if m == 'warrantied_devices':
        src = '(SELECT o.*, v.imei, v.ik, a.brand, a.model_line FROM devices v JOIN orders o USING(order_id) LEFT JOIN item_attributes a USING(ik)) sold'
        return _select('count(DISTINCT imei)',src,conds+counted+filters+[
            ('EXISTS (SELECT 1 FROM warranty_events e WHERE e.imei=sold.imei AND e.d <= ?)',[as_of])],None)
    if m == 'customer_purchase_days':
        return _select('count(DISTINCT d)','orders',conds+counted+filters+[('NOT walk_in AND ckey IS NOT NULL',[])],by)
    if m in EXTRAS:
        src = '(SELECT o.*, e.kind, e.signed_amount FROM invoice_extras e JOIN orders o USING(order_id))'
        return _select('coalesce(sum(abs(signed_amount)),0)',src,conds+counted+filters+[('kind = ?',[EXTRAS[m]])],by)
    if m == 'tradein_total':
        return _select('coalesce(sum(amount),0)','(SELECT o.*, t.amount FROM tradeins t JOIN orders o USING(order_id))',conds+counted+filters,by)
    if m == 'customer_pays':
        q=_select('count(*)','orders',conds+counted+filters+[('order_total IS NULL',[])],None)
        if run(sem,q,trace=trace)[0][0]: raise ExecError('customer_pays missing payable total')
        return _select('coalesce(sum(order_total),0)','orders',conds+counted+filters,by)
    if m == 'delivery_orders':
        cohort = _select('order_id','orders',conds+filters,None)
        sql = f'SELECT d.order_id, count(DISTINCT batch_id) n FROM deliveries d WHERE d.d <= ? AND order_id IN ({cohort.sql}) GROUP BY 1 HAVING count(DISTINCT batch_id) >= ?'
        return Query('SELECT order_id FROM ('+sql+') ORDER BY order_id' if args.get('_list') else 'SELECT count(*) FROM ('+sql+')',[as_of,*cohort.params,args['min_batches']])
    if m == 'net_profit':
        import calendar
        if start is None or start.day != 1 or rng[1] != date(start.year,start.month,calendar.monthrange(start.year,start.month)[1]):
            raise ExecError('net_profit requires one calendar month')
        missing=run(sem,_select('count(*)','lines',conds+counted+[('cost IS NULL OR qty IS NULL',[])],None),trace=trace)[0][0]
        if missing: raise ExecError('net_profit missing sale-line cost or quantity')
        gross=_select('coalesce(sum(amount-qty*cost),0)','lines',conds+counted,None)
        return Query(f'SELECT ({gross.sql}) - (SELECT coalesce(sum(amount),0) FROM expenses WHERE month = ? AND (d IS NULL OR d <= ?))',gross.params+[start,top])
    if m in INSTALMENTS:
        due_cmp = '<' if m in {'instalments_overdue','overdue_customers'} else '<='
        owed = 'b.principal' if m == 'instalments_left' else f'(SELECT coalesce(sum(s.amount),0) FROM instalment_schedules s WHERE s.order_id=o.order_id AND s.due_date {due_cmp} ?)'
        pre=[] if m=='instalments_left' else [top]
        paid="(SELECT coalesce(sum(p.amount),0) FROM payments p WHERE p.order_id=o.order_id AND p.d <= ? AND (p.d > b.origin_date OR p.kind='instalment'))"
        src=f"(SELECT o.*, greatest({owed}-{paid},0) AS remaining FROM orders o JOIN obligations b USING(order_id) WHERE b.debt_kind='instalment')"
        val='count(DISTINCT ckey) FILTER(WHERE remaining>0)' if m=='overdue_customers' else 'coalesce(sum(remaining),0)'
        return _select(val,src,[(OPEN_ORDER,[]),('d <= ?',[top])]+filters,by,pre+[top])
    if m in EXPIRY:
        timing=sem.profile.get('capabilities',{}).get('lot_sales.return_timing',{})
        if timing.get('status')=='error' and (sem.data_end is None or top < sem.data_end):
            raise ExecError('lot return timing unavailable for historical replay')
        ret = 'CASE WHEN a.returned_at <= ? OR (a.returned_at IS NULL AND ?) THEN a.returned_qty_base ELSE 0 END'
        sql=f'''SELECT l.*, l.qty_base - coalesce((SELECT sum(a.qty_base - {ret}) FROM lot_sales a JOIN orders o USING(order_id)
              WHERE a.lot_key=l.lot_key AND o.status <> 'cancelled' AND o.d <= ?),0) AS remaining
              FROM lots l WHERE l.received_date <= ?'''
        pre=[top,bool(sem.data_end and top>=sem.data_end),top,top]
        cs=[('remaining > 0',[]),('expiry >= ?',[top])]+filters
        if m!='nearest_expiry':
            try:
                endpoint = top + timedelta(days=args['n'])
            except (OverflowError, ValueError):
                raise ExecError('expiry horizon is outside the valid date range') from None
            cs += [('expiry <= ?',[endpoint])]
        if m=='expiring_items' and args.get('_list'):
            q=_select('ik, min(expiry)',f'({sql})',cs,None,pre)
            return Query(q.sql+' GROUP BY ik ORDER BY min(expiry), ik',q.params)
        val={'expiring_lots':'count(*)','expiring_items':'count(DISTINCT ik)','nearest_expiry':'min(expiry)',
             'expiring_value':'coalesce(sum(remaining*unit_cost_base),0)'}[m]
        return _select(val,f'({sql})',cs,None,pre)
    if m in PRICES:
        key=names.resolve('item',where[0]['value'])[0]
        if m == 'price_effect' and 'date' in args:
            d = date.fromisoformat(args['date'])
        else:
            require(sem, 'price_history')
            selector=[('ik = ?',[key]),('effective_at <= ?',[as_of])]
            direction=args.get('direction','increase')
            selector.append(({'increase':'price_base > previous','decrease':'price_base < previous','any':'price_base <> previous'}[direction],[]))
            if 'target_price' in args: selector.append(('price_base = ?',[args['target_price']]))
            if 'date' in args: selector.append(('effective_at = ?',[args['date']]))
            events='(SELECT *, lag(price_base) OVER(PARTITION BY ik ORDER BY effective_at) previous FROM price_history)'
            q=_select('min(effective_at)' if args.get('occurrence','first')=='first' else 'max(effective_at)',events,selector,None)
            d=run(sem,q,trace=trace)[0][0]
            if d is None: raise Unanswerable('no recorded matching price-change event')
            if m=='price_change_date': return Query('SELECT CAST(? AS DATE)',[d])
        n=args['n']; before=d-timedelta(days=n); end=d+timedelta(days=n-1)
        if end>as_of or sem.data_end is None or end>sem.data_end: raise ExecError('price_effect full post-event window is in the future or outside coverage')
        if sem.data_min is None or before<sem.data_min: raise Unanswerable('price_effect before window outside coverage')
        sql='SELECT CASE WHEN bool_or(qty IS NOT NULL AND qty_base IS NULL) THEN NULL ELSE coalesce(sum(qty_base) FILTER(WHERE d>=?),0)*100.0/nullif(sum(qty_base) FILTER(WHERE d<?),0)-100 END FROM lines WHERE counted AND NOT service AND ik=? AND d BETWEEN ? AND ?'
        return Query(sql,[d,d,key,before,end])
    if m in {'warranty_rate','warranty_events'} and not sem.profile.get('ticket_ledger'):
        # Event identity resolves independently of the period of its original sale.
        event_filters=[]
        for w in where:
            if w['field']=='item': event_filters.append(_cond(w,names))
            else:
                vals=w['value'] if w.get('op')=='in' else [w['value']]
                vals=[x for v in vals for x in names.resolve(w['field'],v)]
                event_filters.append((w['field']+' IN ('+','.join('?'*len(vals))+')',vals))
        numerator=_select('count(*)','warranty_events',conds+event_filters,None)
        if m=='warranty_events':
            if by == 'model_line':
                selected = conds+event_filters
                if run(sem,_select('count(*)','warranty_events',selected+[('recorded_model_line IS NULL',[])],None),trace=trace)[0][0]:
                    raise ExecError('warranty_events missing recorded model_line for selected visits')
                # Filters keep their established sold-item meaning; grouping uses receipt labels.
                scoped = _select('recorded_model_line','warranty_events',selected,None)
                return Query(f'SELECT recorded_model_line AS k, count(*) AS v FROM ({scoped.sql}) GROUP BY 1',scoped.params)
            return numerator
        denominator=_select('count(*)','(SELECT o.*, v.ik, a.brand, a.model_line FROM devices v JOIN orders o USING(order_id) LEFT JOIN item_attributes a USING(ik))',conds+counted+event_filters,None)
        return Query(f'SELECT ({numerator.sql})*100.0/nullif(({denominator.sql}),0)',numerator.params+denominator.params)
    src='(SELECT o.*, r.plate, r.model, r.warranty FROM orders o JOIN repair_tickets r USING(order_id))'
    if m=='active_days':
        return _select('count(DISTINCT d)','orders',conds+filters,by)
    if m=='commission':
        money='(SELECT order_id, sum(amount) money FROM lines WHERE counted GROUP BY order_id)'
        src=f'(SELECT o.*, t.money, r.commission_pct, ticket.model, ticket.plate FROM orders o JOIN {money} t USING(order_id) JOIN repair_tickets ticket USING(order_id) LEFT JOIN staff_rates r ON lower(trim(o.staff))=lower(trim(r.staff)))'
        if run(sem,_select('count(*)',src,conds+filters+[('commission_pct IS NULL',[])],None),trace=trace)[0][0]:
            raise ExecError('commission rate missing for selected staff')
        return _select('coalesce(sum(money*commission_pct/100),0)',src,conds+filters,by)
    if m=='plate_count': return _select('count(DISTINCT plate)',src,conds+filters,by)
    if m=='repeat_plates':
        q=_select('plate',src,conds+filters+[('NOT warranty AND order_total>0',[])],None)
        if by == 'plate':
            return Query(q.sql.replace('SELECT plate FROM','SELECT plate, count(DISTINCT order_id) FROM',1)+' GROUP BY plate HAVING count(DISTINCT order_id)>=2',q.params)
        return Query(f'SELECT count(*) FROM ({q.sql} GROUP BY plate HAVING count(DISTINCT order_id)>=2)',q.params)
    if m=='warranty_rate':
        return _select('count(*) FILTER(WHERE warranty)*100.0/nullif(count(*) FILTER(WHERE NOT warranty AND order_total>0),0)',src,conds+filters,by)
    raise ExecError(f'{m} has no auxiliary SQL')
