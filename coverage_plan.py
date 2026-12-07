"""Daily core coverage, date-based supplementary rotation and measurable gaps."""
import datetime as dt
import hashlib
from collections import Counter

BEIJING = dt.timezone(dt.timedelta(hours=8))
CORE_COUNTRIES = frozenset("RU PL DE FR CA CZ SI EE RS ES FI GB SE MX AU US".split())
ADDED_MARKETS = [
    dict(country="SI", lang="sl", region="Europe"),
    dict(country="EE", lang="et", region="Europe"),
    dict(country="RS", lang="sr", region="Europe"),
]
# These searches are always run; site/edition, not inferred market.
WATCH_TERMS = {
    "en": ('ATV OR UTV OR "side-by-side"', 'tender OR procurement OR recall OR investment OR factory', 'expo OR "dealer meeting" OR "test drive" OR rebate'),
    "es": ('cuatrimoto OR cuatrimotos OR ATV OR UTV', 'licitación OR licitacion OR adquisición OR convocatoria OR retiro OR inversión', 'feria OR promoción OR concesionario OR "prueba de manejo"'),
    "de": ('ATV OR Quad OR UTV', 'Ausschreibung OR Rückruf OR Investition', 'Messe OR Händleraktion OR Probefahrt'),
    "fr": ('quad OR ATV OR UTV', 'appel d’offres OR rappel OR investissement', 'salon OR promotion OR essai'),
    "pl": ('quad OR ATV OR UTV', 'przetarg OR zamówienie OR wycofanie', 'targi OR promocja OR "jazda próbna"'),
    "ru": ('квадроцикл OR мотовездеход OR UTV', 'закупка OR тендер OR отзыв OR завод', 'выставка OR акция OR тест-драйв'),
    "cs": ('čtyřkolka OR ATV OR UTV', 'zakázka OR stažení OR investice', 'výstava OR akce OR "zkušební jízda"'),
    "sl": ('štirikolesnik OR ATV OR UTV', 'razpis OR odpoklic OR investicija', 'sejem OR akcija OR testiranje'),
    "et": ('ATV OR UTV OR neljarattaline', 'riigihange OR tagasikutsumine OR investeering', 'mess OR kampaania OR proovisõit'),
    "sr": ('kvad OR ATV OR UTV', 'nabavka OR opoziv OR fabrika', 'sajam OR akcija OR "probna vožnja"'),
    "fi": ('mönkijä OR ATV OR UTV', 'hankinta OR takaisinveto OR investointi', 'messut OR tarjous OR koeajo'),
    "sv": ('fyrhjuling OR ATV OR UTV', 'upphandling OR återkallelse OR investering', 'mässa OR kampanj OR provkörning'),
}

def stable_key(feed):
    return (feed["country"], feed["lang"], feed.get("url") or feed["query"], feed.get("probe_variant", ""))

def source_group(feed):
    key = '|'.join((feed["domain"], feed["country"], feed["lang"]))
    return int(hashlib.sha256(key.encode()).hexdigest(), 16) % 4

def rotation(when, previous=None):
    day = when.astimezone(BEIJING).date()
    primary = day.toordinal() % 4
    prior = (previous or {}).get("source_schedule") or {}
    try:
        last = dt.date.fromisoformat(prior["day"])
    except (KeyError, ValueError, TypeError):
        last = None
    pending = [g for g in prior.get("pending", []) if isinstance(g, int) and 0 <= g < 4]
    # Bound the catch-up backlog. Do not make another full run or replay the same group twice in one run.
    if last and day > last:
        for delta in range(max(1, (day - last).days - 3), (day - last).days):
            pending.append((last + dt.timedelta(days=delta)).toordinal() % 4)
    pending = list(dict.fromkeys(g for g in pending if g != primary))
    return dict(day=day.isoformat(), primary=primary, groups=[primary] + pending[:1],
                pending=pending[1:])

def core_queries(markets):
    for m in markets:
        if m["country"] not in CORE_COUNTRIES:
            continue
        vehicle, policy, events = WATCH_TERMS[m["lang"]]
        for name, words in (("policy_procurement", policy), ("dealer_events", events)):
            yield dict(m, kind=name, query=f"({vehicle}) ({words})", source_cadence="daily")

def rotation_report(plan, logs, skipped):
    # Error in one endpoint does not requeue the whole day forever.
    pending = list(plan["pending"])
    groups = {g: [l for l in logs if l.get("source_group") == g] for g in plan["groups"]}
    for g, rows in groups.items():
        if rows and not any(l["status"] in ("ok", "empty") for l in rows):
            pending.append(g)
    return {
        **plan, "pending": list(dict.fromkeys(pending)),
        "running_groups": [g + 1 for g in plan["groups"]],
        "daily_status": dict(Counter(l["status"] for l in logs if l.get("source_cadence") == "daily")),
        "rotating_status": dict(Counter(l["status"] for l in logs if l.get("source_cadence") == "rotating")),
        "not_scheduled_count": len(skipped), "not_scheduled": skipped,
    }

# First-party country sources not present in the legacy registry, plus
# industry authority and regulator sources. A domain search is not a direct check.
LOCAL_DOMAINS = {
    "RU": {"official": "awm-trade.ru aodes-mdv.ru aodesf7.ru segwaypowersports.ru vogerus.ru hisun.ru yamaha-motor.ru moto.honda.ru brp.ru", "data": "publication.pravo.gov.ru"},
    "PL": {"official": "cfmoto.pl", "data": "pzpm.org.pl uokik.gov.pl"},
    "DE": {"official": "cfmoto.de", "data": "ivm-ev.de kba.de"},
    "FR": {"official": "cf-moto.fr goeseurope.fr segwaypowersports.fr", "data": "mobilians.fr rappel.conso.gouv.fr"},
    "CA": {"official": "cfmoto.ca", "data": "recalls-rappels.canada.ca motocanada.com"},
    "CZ": {"official": "cfmoto.cz aspgroup.cz", "data": "sda-cia.cz"},
    "SI": {"official": "cfmoto.si"},
    "EE": {"official": "cfmoto.ee", "data": "transpordiamet.ee"},
    "RS": {"official": "cfmoto.rs odes.rs"},
    "ES": {"official": "cfmoto.es", "data": "anesdor.com mapa.gob.es"},
    "FI": {"official": "cfmoto.fi", "data": "traficom.fi tieto.traficom.fi"},
    "GB": {"official": "cfmoto.co.uk barrus.co.uk", "data": "mcia.co.uk find-tender.service.gov.uk"},
    "SE": {"official": "cfmoto.se", "data": "adda.se trafa.se"},
    "MX": {"official": "cfmotomexico.mx cfmotocdmx.com", "data": "chihuahua.gob.mx amda.mx gob.mx"},
    "AU": {"official": "cfmoto.com.au", "data": "productsafety.gov.au fcai.com.au"},
    "US": {"data": "cpsc.gov nhtsa.gov mic.org", "trade": "powersportsbusiness.com dirtwheelsmag.com utvguide.net"},
}

def local_sources(markets):
    lookup = {m["country"]: m for m in markets}
    return [dict(lookup[c], domain=domain, tier=tier, method="google_news_site",
                 verification="configured_priority")
            for c, tiers in LOCAL_DOMAINS.items() for tier, domains in tiers.items() for domain in domains.split()]

def local_site_query(x):
    words = WATCH_TERMS[x["lang"]][0]
    return dict(x, kind="site", query=f"site:{x['domain']} ({words})", source_cadence="daily")
