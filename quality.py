"""V0.6: deterministic page-type gates and transparent source diagnostics."""
import re
from collections import Counter, defaultdict
from urllib.parse import urlsplit, unquote

def hit(p,s): return bool(re.search(p,s,re.I))
# Strong transactional markers, not generic words for sales or used vehicles.
ADS = r'''объявлени[яеий]\s+о\s+продаж|(?:^|[|–—:])\s*купить\b|\bпродам\b|\bкуплю\b|\b(?:for sale|classified ads?|classified listings?|buy now|shop now|add to cart|vehicle listings?|used inventory|new inventory|vehicles in stock|search inventory|browse inventory|view inventory|find your next)\b|\b(?:à vendre|annonces? de vente|petites annonces|acheter un|acheter des|acheter votre)\b|\b(?:zu verkaufen|kleinanzeigen|gebraucht kaufen|neu kaufen|jetzt kaufen|fahrzeugangebote)\b|\b(?:ogłoszenia sprzedaży|na sprzedaż|kup teraz|sprzedam)\b|\b(?:en venta|anuncios de venta|comprar ahora|anúncios de venda|à venda|comprar agora)\b|\b(?:in vendita|annunci di vendita|compra ora|te koop|koop nu|advertenties)\b|\b(?:til salgs|til salg|till salu|köp nu|myydään|osta nyt|na prodej|na predaj|inzeráty|eladó|de vânzare|satılık)\b| للبيع|للبيع|إعلانات البيع|中古車販売|中古車情報|在庫一覧|二手车出售|二手车交易|求购|转让出售|现车出售|购买链接'''
# Page-specific URL paths on known classifieds platforms. A news subdomain is not banned.
LISTING_HOSTS = {'kolesa.kz','drom.ru','avito.ru','auto.ru','mobile.de','autoscout24.com','olx.pl','otomoto.pl','leboncoin.fr','cycletrader.com','atvtrader.com','gumtree.com.au','trademe.co.nz','mercadolivre.com.br','mercadolibre.com.mx','kijiji.ca','blocket.se','finn.no','nettimoto.com','bikewale.com'}
LISTING_PATH = r'/(?:listing[s]?|classified[s]?|advert[s]?|inventory|vehicles-for-sale|atvs-for-sale|mototechnika|mototehnika|kvadrocikly|kvadrotsikly|quad-bikes|annonces|annunci|gebrauchtwagen|oferta|oferty|anuncio[s]?|item[s]?|marketplace|forsale)(?:/|$)'
EDITORIAL = r'''\b(?:market (?:report|analysis|study|size|share|trend\w*|data|research)|sales (?:figures|data|statistics|volume|growth|declin\w*|trend\w*)|registrations?|price (?:index|trend\w*|analysis|survey)|(?:sales|market|demand)\s+(?:rose|fell|grow\w*|increas\w*|decreas\w*|declin\w*)|dealer (?:incentive\w*|financing|policy)|recall\w*|safety standard|official rebate)\b|объ[её]м\s+продаж|динамик\w*\s+продаж|дол[яию]\s+рынка|рынок\s+(?:новых|подержанных|квадроцикл)|статистик\w*|регистрац\w*|продаж\w*[^.!?]{0,45}(?:вырос\w*|снизил\w*|упал\w*|сократил\w*|увеличил\w*)|(?:рост|снижение|падение)\s+продаж|immatriculation|zulassungen|rejestrac|matricul|registrering|rekisteröin|销量|注册量|市场规模|市场份额|价格趋势|召回|促销政策|经销商政策'''
RENTAL = r'''\b(?:rent an? (?:atv|utv|quad)|atv rentals?|utv rentals?|quad rentals?|rental booking|book your tour|quad safari|location de quad|quad mieten|alquiler de quad|noleggio quad|wynajem quad|аренда квадроцикл\w*|прокат квадроцикл\w*)\b|租赁预订|租车服务'''
FORUM = r'\b(?:forum thread|reddit post|owner forum|discussion forum|forum discussion)\b'

def page_rejection(i):
    title=i.get('title',''); source=i.get('source',''); urls=[i.get('url',''),i.get('enrichment',{}).get('article_url','') or '']
    # Explicit ad headline is a decisive signal, even when search URL is opaque.
    if hit(ADS,title) or hit(r"объявлени[ея]\s*(?:№|#|номер)\s*\d+|объявлени[ея]\s*о\s*продаж",title):return 'transaction_listing'
    for url in urls:
        u=urlsplit(url); host=(u.hostname or '').lower(); path=unquote(u.path)
        if any(host==h or host.endswith('.'+h) for h in LISTING_HOSTS) and hit(LISTING_PATH,path) and not hit(r'/(?:news|journal|blog|articles?|research)(?:/|$)',path):return 'transaction_listing_url'
    if hit(RENTAL,title) and not hit(EDITORIAL,title):return 'rental_listing'
    if hit(FORUM,title) and not hit(EDITORIAL,title):return 'consumer_forum'
    # Classified source plus generic buying/selling text; keep genuine market reporting.
    host=(i.get('source_domain') or '').lower()
    marketplace=any(host==h or host.endswith('.'+h) for h in LISTING_HOSTS) or hit(r'\b(?:drom|avito|дром)\b',source)
    if marketplace and not hit(EDITORIAL,title) and hit(r'купить|продажа|продам|\bbuy\b|\bsell\b|\bused\b|\bnew inventory\b|\bprice\b|цена|б/у|подержан',title):return 'marketplace_non_event'
    return ''

def canonical_brands(brands):
    aliases={'loncin':'LONCIN','kymco':'KYMCO','aodes':'AODES','odes':'AODES','cfmoto':'CFMOTO','春风动力':'CFMOTO'}
    out={}
    for b in brands:
        v=aliases.get(b.casefold(),b);out.setdefault(v.casefold(),v)
    return list(out.values())

def actual_language(title,declared):
    # Query locale is only a hint. Correct unmistakable script mismatches.
    letters=[c for c in title if c.isalpha()];n=len(letters) or 1
    if sum('\u0400'<=c<='\u052f' for c in letters)/n>=.4 and declared not in ('ru','uk','bg','be','mk','sr','kk','mn'):return 'ru'
    if any('\u3040'<=c<='\u30ff' for c in letters):return 'ja'
    if sum('\u4e00'<=c<='\u9fff' for c in letters)/n>=.5 and declared!='ja':return 'zh'
    if sum('\u0600'<=c<='\u06ff' for c in letters)/n>=.5 and declared not in ('fa','ur','ps'):return 'ar'
    return declared

def translation_language_ok(title,dest,original):
    # Do not mark predominantly Cyrillic/Arabic/Han or unchanged source as English.
    if not title or title.strip().casefold()==original.strip().casefold():return False
    if dest=='en':
        letters=[c for c in title if c.isalpha()]
        if letters and sum('\u0400'<=c<='\u052f' or '\u0600'<=c<='\u06ff' or '\u3040'<=c<='\u9fff' for c in letters)/len(letters)>.12:return False
    if dest=='zh' and not re.search(r'[\u4e00-\u9fff]',title):return False
    return True

def diagnostics(items,accepted,logs,fresh):
    # Archive quality is based on unique candidate records, not repeated RSS hits.
    ac={i['id'] for i in accepted}; by=defaultdict(Counter); regions=defaultdict(Counter); query=defaultdict(Counter)
    for i in items:
        host=(i.get('source_domain') or i.get('source') or 'unknown').lower()
        c=by[host];c['candidates']+=1;c['accepted']+=i['id'] in ac
        reason=i.get('reason','unknown');c['listings']+=reason in {'transaction_listing','transaction_listing_url','marketplace_non_event','rental_listing','consumer_forum'};c['duplicates']+=reason=='near_duplicate'
        if i['id'] in ac:
            for country in i.get('market_countries',[]):regions[country]['market_evidence']+=1
            if i.get('source_country'):regions[i['source_country']]['publisher_records']+=1
    for l in logs:
        c=query[l.get('country','unknown')];c['queries']+=1;c['successful']+=l.get('status')=='ok';c['returned_rows']+=l.get('items',0) or 0
    # Accepted matches attributed to search editions (not actual markets), unique per edition.
    fresh_editions=defaultdict(set)
    for i in fresh:
        for key in (i['id'],i['url']):fresh_editions[key].update(i.get('editions',[]))
    for i in accepted:
        for country in fresh_editions[i['id']]|fresh_editions[i['url']]:query[country]['matched_archive_records']+=1
    source_rows=[]
    for host,c in by.items():
        rate=c['accepted']/c['candidates']; noisy=c['listings']/c['candidates'];flag=c['candidates']>=5 and noisy>=.5
        source_rows.append(dict(domain=host,**dict(c),acceptance_rate=round(rate,3),listing_rate=round(noisy,3),review=flag))
    return {'reasons':dict(Counter(i.get('reason','unknown') for i in items)), 'sources':sorted(source_rows,key=lambda x:(x['review'],x['listings'],x['candidates']),reverse=True),'markets':[{ 'country':c,**dict(query[c]),**dict(regions[c])} for c in sorted(set(query)|set(regions))]}
