from collections import Counter, defaultdict
import datetime as dt
UTC=dt.timezone.utc

def diagnostics_run(items, accepted, fresh, logs, old_ids, stamp):
    now=dt.datetime.fromisoformat(stamp); cutoff=now-dt.timedelta(hours=24)
    def recent(value):
        try:return cutoff<=dt.datetime.fromisoformat(value)<=now
        except (ValueError,TypeError):return False
    accepted_ids={i['id'] for i in accepted}; by_id={i['id']:i for i in items};by_url={i['url']:i for i in items}
    resolved={}
    for f in fresh:
        i=by_id.get(f['id']) or by_url.get(f['url'])
        if i:resolved[i['id']]=i
    observed=list(resolved.values()); recent_discovered=[i for i in items if recent(i.get('first_seen'))];recent_published=[i for i in observed if recent(i.get('published'))]
    def counts(rows):return dict(Counter('accepted' if i['id'] in accepted_ids else i.get('reason') or 'unclassified' for i in rows))
    return {'run_rows':len(fresh),'run_unique':len(observed),'run_new_unique':sum(i['id'] not in old_ids for i in observed),'run_outcomes':counts(observed),'discovered_24h_unique':len(recent_discovered),'discovered_24h_outcomes':counts(recent_discovered),'published_24h_seen_this_run':len(recent_published),'published_24h_accepted_this_run':sum(i['id'] in accepted_ids for i in recent_published),'unknown_date_observed':sum(not i.get('published') for i in observed),'channels':{k:{'requests':len(ls),'ok':sum(l['status']=='ok' for l in ls),'returned_vehicle_rows':sum(l.get('items',0) for l in ls)} for k in ('search','direct') for ls in [[l for l in logs if l.get('channel','search')==k]]},'sources':logs}
