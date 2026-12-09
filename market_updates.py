"""Conservative market evidence, event grouping, and public snapshot health."""
import datetime as dt
import json
import re
import unicodedata
from urllib.parse import urlsplit

UTC = dt.timezone.utc
REVISION = 2
REGION = {'RU':'Russia & CIS', 'DE':'Europe', 'FR':'Europe', 'PL':'Europe',
          'CA':'North America', 'US':'North America', 'MX':'Latin America', 'BR':'Latin America'}
PLACES = {
    'RU':r'москв\w*|подмосков\w*|краснодар\w*|петербург\w*|екатеринбург\w*|новосибирск\w*|калужск\w*|Moscow|Krasnodar|Yekaterinburg|Novosibirsk',
    'DE':r'Berlin|Hamburg|München|Munich|Hannover|Cologne|Köln|Stuttgart|Bayern|Bavaria|Baden-Württemberg|Deutschland|deutschen Markt',
    'FR':r'Paris|Lyon|Clermont-Ferrand|Bordeaux|Pyrénées|en France|marché français',
    'PL':r'Warszaw\w*|Warsaw|Pozna\w+|Lubliniec|Krak\w+|Wrocław|Polsce|polski rynek',
    'CA':r'Québec|Quebec|Ontario|Alberta|Manitoba|Saskatchewan|British Columbia|au Canada|Canadian market',
    'MX':r'CDMX|Ciudad de México|Guadalajara|Monterrey|en México|mercado mexicano',
    'US':r'United States|U\.S\. market|U\.S\. dealers|US market|Missouri|Wisconsin|Minnesota|Arizona|California|Oklahoma|Iowa|Nebraska|Tennessee',
    'BR':r'Manaus|Zona Franca de Manaus|Polo Industrial de Manaus|no Brasil',
}
ACTION = re.compile(r'launch|available|discount|promo|price|retail|dealer|test.driv|event|ride|recall|registr|assembl|production|rally|showroom|deliv|purchase|sales|продаж|цен[аы]|тест.драйв|акци[яию]|дилер|презентац|сборк|поставк|quadro?cykl|otrzyma|sprzeda|premier|Angebot|Zulassung|Händler|Probefahrt|Preis|immatricul|essai|concession|lancement|lanzamiento|concesionari|disponib|oferta|produ[cç][aã]o|lançamento|quadriciclo|上市|促销|下订|到店|试驾|上牌|召回|投产', re.I)
DISTANT = re.compile(r'\b(?:EICMA|Milan|Milano|global|worldwide|mondial|international|weltweit|dakar|world premiere)\b|глобальн|миров\w+ премьер|全球|米兰', re.I)
MARKET_ONLY_SOURCES = {
    'awm-trade.ru':'RU','cfmoto.ru':'RU','swm-powersports.ru':'RU','aodes-mdv.ru':'RU',
    'aodesf7.ru':'RU','segwaypowersports.ru':'RU','hisun.ru':'RU','vogerus.ru':'RU',
    'cfmoto.de':'DE','cf-moto.fr':'FR','cfmoto.pl':'PL','cfmoto.ca':'CA','cfmotomexico.mx':'MX',
    'cfmotousa.com':'US','cpsc.gov':'US','recalls-rappels.canada.ca':'CA',
}
LOCAL_ROUTE = re.compile(r'promo|promotion|/sale/|/stock/|rabatt|recall|essai|test.dra|news-from-dealers|/dealers/|dealer|angebot|distribut|promoc|vente|stock', re.I)
REPORTING = re.compile(r'earnings|quarter results|financial results|transcript|conference call|revenue beat|财报',re.I)
FINANCE = re.compile(r'earnings|quarter(?:ly| results)|q[1-4]\b|financial results|財報|财报|résultats|revenue|conference call',re.I)
BRP_PRIMARY = 'https://investors.brp.com/static-files/fec31d06-7865-4ae6-a9e4-58e73418ab5d'
BRP_TITLE = 'BRP Presents its Third Quarter Results for Fiscal Year 2027'

def host(url):
    try:
        return (urlsplit(url or '').hostname or '').lower().removeprefix('www.')
    except ValueError:
        return ''

def dates(value):
    try:
        d = dt.datetime.fromisoformat(str(value).replace('Z','+00:00'))
        return d.replace(tzinfo=d.tzinfo or UTC)
    except (ValueError, TypeError):
        return None

def keytext(value):
    return re.sub(r'[^\w]+',' ',unicodedata.normalize('NFKC',value or '').casefold()).strip()

def title_sources(i):
    return [i.get('title',''), *((i.get('translations') or {}).values())]

def evidence_market(i, lead=''):
    title = i.get('title','')
    if REPORTING.search(title) and re.search(r'\b(?:BRP|DOOO?)\b',title,re.I):
        # Corporate HQ, publisher location and trading listing are not retail markets.
        if i.get('market_basis') != 'market_scoped_source':
            i['market_countries'] = []
            i['market_basis'] = 'global_company_reporting'
            if i.get('region_basis') in {'title_country_mention','body_market_context'}:
                i['regions'] = []
                i['region_basis'] = 'unknown'
        return
    existing = set(i.get('market_countries') or [])
    if existing:
        return
    if DISTANT.search(title):
        return
    if not ACTION.search(title) and not re.search(r'trail review|rock crawling|регистрац|equip expo|sema|baja 1000',title,re.I):
        return
    hit = [code for code,pat in PLACES.items() if re.search(r'(?<!\w)(?:'+pat+r')(?!\w)',title,re.I)]
    basis = 'event_location_in_title'
    evidence = next((m.group() for p in PLACES.values() if (m:=re.search(r'(?<!\w)(?:'+p+r')(?!\w)',title,re.I))), '')
    if len(hit) != 1:
        hit=[]; evidence=''
    if not hit and not DISTANT.search(title):
        candidates=(
           ('US',r'\b(?:SEMA(?: Show)?|Equip Expo(?:sition)?|Southern Utah|Sand Hollow|Idaho)\b'),
           ('MX',r'\b(?:SCORE Baja 1000|Baja 1000)\b'),
           ('DE',r'\bStVZO\b')
        )
        found=[(c,m.group()) for c,p in candidates if (m:=re.search(p,title,re.I))]
        if len(found)==1:
            c,evidence=found[0];hit=[c]
    if not hit and not DISTANT.search(title):
        url=(i.get('enrichment') or {}).get('article_url') or i.get('url','')
        h=host(url)
        # A named local action on a vetted distributor's own route is different
        # from a publisher's ccTLD, language or Google News search edition.
        p=urlsplit(url or '').path
        if h in MARKET_ONLY_SOURCES and LOCAL_ROUTE.search(p):
            hit=[MARKET_ONLY_SOURCES[h]]; evidence=h; basis='local_first_party_action'
    if len(hit)==1:
        i['market_countries']=hit
        i['market_basis']=basis
        i['market_evidence']=evidence
        i['regions']=[REGION[hit[0]]]
        i['region_basis']=basis

def grouped_identity(i):
    title = i.get('title','')
    d=dates(i.get('event_published') or i.get('published'))
    if not d:return None
    day=d.astimezone(UTC).date()
    if (day>=dt.date(2026,12,2) and day<=dt.date(2026,12,6)
        and re.search(r'\b(?:BRP|DOOO?)\b',title,re.I) and REPORTING.search(title)
        and (re.search(r'earnings call|quarter results|\bq3\b|third quarter',title,re.I))):
        return 'brp-fy2027-q3'
    if (dt.date(2026,11,23)<=day<=dt.date(2026,12,2)
        and re.search(r'Segway',title,re.I)
        and re.search(r'Manaus|\bZFM\b|\bPIM\b',title,re.I)
        and re.search(r'produ[cç][aã]o|production|assembl',title,re.I)):
        return 'segway-manaus-2026-11'
    quarter=re.search(r'\bq([1-4])\s*(?:fy\s*)?(20\d{2}|\d{2})\b',title,re.I)
    brands=i.get('companies') or []
    if quarter and len(brands)==1 and str(brands[0]).strip() and FINANCE.search(title) and re.search(r'earnings|results|transcript|conference call|财报',title,re.I):
        year=int(quarter[2])
        if year<100:year+=2000
        if day.year-1<=year<=day.year+1:
            slug=keytext(brands[0]).replace(' ','-')
            return f'{slug}-fy{year}-q{quarter[1]}'
    if i.get('grouped_from_ids') and '-fy' in str(i.get('id','')):
        return i['id']
    return None

def original_rank(i):
    u=(i.get('enrichment') or {}).get('article_url') or i.get('url')
    h=host(u)
    if not h or h=='news.google.com':h=(i.get('source_domain') or '').lower().removeprefix('www.')
    first=(i.get('scope_basis')=='official_notice' or h in MARKET_ONLY_SOURCES or h.endswith('.gov.br') or h=='gov.br' or h in {'ir.brp.com','investors.brp.com','investisseurs.brp.com'})
    return (first, bool((i.get('enrichment') or {}).get('article_url')), i.get('score',0) or 0)

def related_row(i):
    return {k:i.get(k) for k in ('id','title','source','url','published','first_seen','market_countries','market_basis')} | {
      'url':(i.get('enrichment') or {}).get('article_url') or i.get('url'),
      'facts':i.get('facts',[]),
    }

def group_and_repair(items):
    output=[]; groups={}
    for i in items:
        evidence_market(i)
        k=grouped_identity(i)
        if not k:
            output.append(i); continue
        if k not in groups:
            groups[k]=[];output.append(k)
        groups[k].append(i)
    results=[]
    for entry in output:
        if not isinstance(entry,str):
            results.append(entry);continue
        sources=sorted(groups[entry],key=original_rank,reverse=True)
        rep=sources[0]
        if len(sources)==1 and not rep.get('grouped_from_ids') and entry not in {'brp-fy2027-q3','segway-manaus-2026-11'}:
            results.append(rep);continue
        item=dict(rep)
        item['id']=entry
        item['grouped_from_ids']=list(dict.fromkeys(member for row in sources for member in [row.get('id'),*(row.get('grouped_from_ids') or [])] if member and member!=entry))
        item['companies']=sorted(set(value for row in sources for value in row.get('companies',[])))
        stamps=[r.get('first_seen') for r in sources if dates(r.get('first_seen'))]
        if stamps:item['first_seen']=min(stamps,key=dates)
        rel=[]; seen=set()
        for row in sources:
            for d in ([] if row is rep and entry!='brp-fy2027-q3' else [related_row(row)])+(row.get('related_sources') or []):
                u=d.get('url')
                if u and u not in seen and not (entry=='brp-fy2027-q3' and u==BRP_PRIMARY):
                    rel.append(d);seen.add(u)
        item['related_sources']=rel
        if entry=='brp-fy2027-q3':
            item.update(title=BRP_TITLE,source='BRP Investor Relations',source_domain='investors.brp.com',
                        url=BRP_PRIMARY, published='2026-12-03T11:00:00+00:00',
                        event_published='2026-12-03T11:00:00+00:00',
                        translations={'zh':'BRP 发布 2027 财年第三季度业绩','en':BRP_TITLE},
                        market_countries=[], market_basis='global_company_reporting', regions=[],
                        region_basis='unknown', date_basis='publisher')
            item['enrichment']={'article_url':BRP_PRIMARY,'article_published':item['published'],
                                'status':'primary_source_linked','facts':[]}
            item['facts']=[]  # Secondary metrics do not belong to the new primary card.
        elif entry=='segway-manaus-2026-11':
            item.update(market_countries=['BR'],market_basis='event_location_in_title',
                        market_evidence='Manaus',regions=[REGION['BR']],region_basis='event_location_in_title')
        results.append(item)
    return results

def add_verified_market_notes(rows):
    # These are individually verified references, not automated collection hits.
    fr_id = '260a47c183b315e7d929f065'
    fr_url = ('https://www.cf-moto.fr/quad-ssv-utv/offres/'
              '1500e-de-prime-a-limmatriculation-pour-lachat-dun-cforce-1000-r-abs/')
    for row in rows:
        if row.get('id') != fr_id:
            continue
        row.setdefault('source_feed_published', row.get('published'))
        if row.get('url') != fr_url:
            row.setdefault('discovery_url', row.get('url'))
        row.update(url=fr_url, published='', event_published='', date_basis='unknown',
                   market_countries=['FR'], regions=['Europe'],
                   market_basis='local_first_party_action', region_basis='local_first_party_action',
                   market_evidence='CFMOTO France',
                   offer_valid_from='2026-12-01', offer_valid_until='2026-12-31',
                   facts=['2026年12月1日至31日，限参与经销商及库存',
                          '官方活动价 €13,499（原 €14,999，含 €1,500 上牌补贴）'])
        row.setdefault('translations', {})['zh'] = '法国春风 CFORCE 1000 R ABS：上牌补贴 €1,500，活动价 €13,499'
        row.setdefault('enrichment', {}).update(
            status='primary_source_linked', article_url=fr_url, article_published='')
    pl_url = 'https://pl.linkedin.com/posts/atvradar_quady-atv-utv-activity-7534700163336994817-H8Uh'
    pl_id = 'verified-pl-atvradar-registrations-2026-11-27'
    if not any(row.get('id') == pl_id or '7534700163336994817' in
               (row.get('enrichment', {}).get('article_url') or row.get('url') or '') for row in rows):
        rows.append(dict(
            id=pl_id, title='Polska: 30 389 nowych rejestracji ATV, UTV i SSV do 27 listopada 2026',
            translations={'zh':'波兰 ATV／UTV／SSV 新车上牌 30,389 台，同比增长 67.4%'},
            lang='pl', source='ATV Radar（CEPiK 登记数据）', source_domain='linkedin.com',
            url=pl_url, first_seen='2026-12-08T04:18:46+00:00', published='', event_published='',
            date_basis='unknown', companies=[], regions=['Europe'], categories=['Market'],
            roles=[], score=85, source_country='PL', source_tier='industry',
            source_search_edition='PL', reason='accepted', mixed_scope=False,
            market_countries=['PL'], market_basis='market_scoped_source',
            region_basis='market_scoped_source', market_evidence='Poland / CEPiK',
            scope_basis='verified_editorial_reference', translation_status={'zh':'editorial'},
            facts=['2026年1月1日至11月27日，去年同期 18,158 台',
                   'ATV 29,778 台；UTV／SSV 合计 611 台',
                   '人工核实补录：ATV Radar 对 CEPiK 的整理；新车登记量，不是终端销量'],
            enrichment={'status':'primary_source_linked','article_url':pl_url,'facts':[]},
            related_sources=[]))
    return rows


def collection_health(logs, previous, stamp, offline=False):
    prior=previous.get('collection_health') or {}
    if offline:return prior
    success=sum(x.get('status') in {'ok','empty'} for x in logs)
    errors=sum(x.get('status')=='error' for x in logs)
    last=prior.get('last_success_at') or (previous.get('updated') if previous.get('mode')=='live' else None)
    return {'last_attempt_at':stamp,'last_success_at':stamp if success else last,
            'status':'failed' if not success else 'partial' if errors else 'ok',
            'responded':success,'errors':errors}

def adjust_report(report, items):
    from v2_features import search_index
    add_verified_market_notes(items)
    editorial = sum(i.get('scope_basis') == 'verified_editorial_reference' for i in items)
    for i in items:
        if i.get('scope_basis') == 'verified_editorial_reference' or i.get('offer_valid_from'):
            i['search_index'] = search_index(i)
    report['total']=len(items)
    report['verified_editorial_records']=editorial
    if 'raw_total' in report:report['excluded']=max(0,report['raw_total']-len(items)+editorial)
    coverage=report.setdefault('coverage',{})
    coverage['market_countries_with_evidence']=sorted({v for i in items for v in i.get('market_countries',[])})
    coverage['publishers_with_accepted_items']=len({i.get('source_domain') or i.get('source') for i in items})
    report['market_quality_revision']=REVISION

def update_embedded_snapshot():
    # Static UI deploy may improve an already-published snapshot; never count
    # that operation as a new collection or write to the raw archive.
    import tracker
    src=tracker.ROOT/'site'/'items.json'
    data=json.loads(src.read_text(encoding='utf-8'))
    report=data['report']
    if report.get('market_quality_revision')==REVISION:
        return
    rows=group_and_repair(data['items'])
    for i in rows:
        i['search_index']=tracker.search_index(i)
    adjust_report(report,rows)
    tracker.publish(rows,report)

if __name__=='__main__':
    update_embedded_snapshot()
