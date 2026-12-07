from collections import Counter, defaultdict
import datetime as dt
UTC=dt.timezone.utc

def diagnostics_run(items, accepted, fresh, logs, old_ids, stamp):
    now=dt.datetime.fromisoformat(stamp); cutoff=now-dt.timedelta(hours=24)
    def recent(value):
        try:return cutoff<=dt.datetime.fromisoformat(value)<=now
        except (ValueError,TypeError):return False
    accepted_ids={i['id'] for i in accepted}; by_id={i['id']:i for i in items};by_url={u:i for i in items for u in (i.get('url'),i.get('discovery_url')) if u}
    resolved={}
    for f in fresh:
        i=by_id.get(f['id']) or by_url.get(f['url'])
        if i:resolved[i['id']]=i
    observed=list(resolved.values()); recent_discovered=[i for i in items if recent(i.get('first_seen'))];recent_published=[i for i in observed if recent(i.get('published'))]
    def counts(rows):return dict(Counter('accepted' if i['id'] in accepted_ids else i.get('reason') or 'unclassified' for i in rows))
    return {'run_rows':len(fresh),'run_unique':len(observed),'run_new_unique':sum(i['id'] not in old_ids for i in observed),'run_outcomes':counts(observed),'discovered_24h_unique':len(recent_discovered),'discovered_24h_outcomes':counts(recent_discovered),'published_24h_seen_this_run':len(recent_published),'published_24h_accepted_this_run':sum(i['id'] in accepted_ids for i in recent_published),'unknown_date_observed':sum(not i.get('published') for i in observed),'query_health':{k:{'requests':len(ls),'with_results':sum(bool(l.get('items')) for l in ls),'empty':sum(l.get('status')=='empty' for l in ls),'errors':sum(l.get('status')=='error' for l in ls),'http_attempts':sum(len(l.get('attempts',[])) or 1 for l in ls)} for k in ('discovery','marketing','site','query_probe','brand_watch','event_watch','ru_scoped_search','policy_procurement','dealer_events','official_notice') for ls in [[l for l in logs if l.get('kind')==k]]},'channels':{k:{'requests':len(ls),'ok':sum(l['status']=='ok' for l in ls),'returned_vehicle_rows':sum(l.get('items',0) for l in ls)} for k in ('search','native_rss','direct') for ls in [[l for l in logs if l.get('channel','search')==k]]},'sources':logs}

def export_audit(site, items, accepted, fresh, report):
    """Latest deployment only; no full article bodies or private runtime data."""
    import csv, json
    accepted_ids={i['id'] for i in accepted}
    byid={i['id']:i for i in items}
    byurl={u:i for i in items for u in (i.get('url'),i.get('discovery_url')) if u}
    observed={}
    for f in fresh:
        i=byid.get(f['id']) or byurl.get(f['url'])
        if i: observed[i['id']]=i
    now=dt.datetime.fromisoformat(report['updated']); cutoff=now-dt.timedelta(hours=24)
    def recent(v):
        try:return cutoff<=dt.datetime.fromisoformat(v)<=now
        except (ValueError,TypeError):return False
    def row(i):
        return {**{k:i.get(k) for k in ('id','title','url','source','source_domain','lang','published','first_seen','score','duplicate_of','scope_basis','mixed_scope')},'reason':'accepted' if i['id'] in accepted_ids else i.get('reason') or 'unclassified','published_24h':recent(i.get('published')),'discovered_24h':recent(i.get('first_seen')),'observed_this_run':i['id'] in observed}
    rows=[row(i) for i in items if report.get('local_full_audit') or i['id'] in observed or recent(i.get('first_seen'))]
    rejected=[i for i in rows if i['reason']!='accepted']
    rejected.sort(key=lambda i:(i['published_24h'],i['published'] or '',i['first_seen'] or ''),reverse=True)
    recent_rows=[i for i in rows if i['observed_this_run'] and i['published_24h']]
    queries=sorted(report.get('feeds',[]),key=lambda l:(l.get('matched_accepted',0),l.get('items',0)),reverse=True)
    audit={'version':report.get('version','2.0'),'updated':report['updated'],'report':report,'published_24h_observed':recent_rows,'rejected_records':rejected,'accepted_records':[row(i) for i in accepted],'scope':'Full local candidate archive' if report.get('local_full_audit') else 'This run plus records first discovered within 24h; not entire archive.'}
    (site/'diagnostics.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
    def csvout(name, fields, data):
        with (site/name).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader()
            for r in data:
                w.writerow({k:("'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@','\t','\r')) else v) for k,v in r.items()})
    csvout('rejected_items.csv',list(row(items[0])) if items else ['id','title','url','reason','published_24h'],rejected)
    csvout('source_report.csv',['channel','source_name','domain','country','lang','query','kind','status','items','matched_accepted','latest_published','last_success','error','mode','returned_rows','probe_variant','source_cadence','source_group','attempts'],queries+report.get('source_schedule',{}).get('not_scheduled',[]))
