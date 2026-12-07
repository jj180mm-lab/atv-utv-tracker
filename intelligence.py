"""V0.4: free, bounded public article enrichment. No paid APIs or full-text archive."""
import concurrent.futures as cf
import datetime as dt
import difflib
import email.utils
import html
from html.parser import HTMLParser
import ipaddress
import json
import re
import socket
import urllib.parse as up
import urllib.request as ur
import urllib.error
import urllib.robotparser as rp
import xml.etree.ElementTree as ET
from functools import lru_cache

UTC=dt.timezone.utc
UA='ATVUTVTracker/0.4'
REV=4
MAX_BODY=50
MAX_DOMAINS=18
MAX_BYTES=2_000_000

def clean(s):return re.sub(r'\s+',' ',html.unescape(str(s or ''))).strip()
def domain(url):return (up.urlsplit(url).hostname or '').lower()
def hosteq(a,b):return a.removeprefix('www.')==b.removeprefix('www.')
def google(url):return domain(url) in {'news.google.com','www.google.com','google.com','consent.google.com'}
def public_url(url):
    p=up.urlsplit(url)
    if p.scheme not in ('https','http') or not p.hostname or p.username or p.password or p.port not in (None,80,443):raise ValueError('unsafe URL')
    # Reject local/private/link-local destinations including redirect targets.
    for entry in socket.getaddrinfo(p.hostname,p.port or (443 if p.scheme=='https' else 80),type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(entry[4][0]).is_global:raise ValueError('non-public address')
    return url
class PublicRedirect(ur.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        public_url(newurl)
        if not google(newurl) and not permitted(newurl):raise ValueError('redirect disallowed by robots.txt')
        return super().redirect_request(req,fp,code,msg,headers,newurl)
class RobotsRedirect(ur.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        public_url(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)
@lru_cache(maxsize=256)
def robots(origin):
    robot=rp.RobotFileParser(); url=origin+'/robots.txt'
    try:
        public_url(url)
        with ur.build_opener(RobotsRedirect()).open(ur.Request(url,headers={'User-Agent':UA}),timeout=8) as f:
            robot.parse(f.read(250_000).decode('utf-8','replace').splitlines())
        return robot
    except urllib.error.HTTPError as e:
        return True if e.code in (404,410) else False
    except Exception:return False

def permitted(url):
    p=up.urlsplit(url); r=robots(p.scheme+'://'+p.netloc)
    return r if isinstance(r,bool) else r.can_fetch(UA,url)

def get(url, max_bytes=MAX_BYTES):
    public_url(url)
    if not permitted(url):raise ValueError('robots restricted or unavailable')
    req=ur.Request(url,headers={'User-Agent':UA,'Accept':'text/html,application/rss+xml,application/atom+xml,application/xml;q=0.9,*/*;q=0.5'})
    with ur.build_opener(PublicRedirect()).open(req,timeout=12) as f:
        raw=f.read(max_bytes+1)
        if len(raw)>max_bytes:raise ValueError('response too large')
        return raw,f.geturl(),f.headers.get_content_charset() or 'utf-8'

class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.stack=[];self.paras=[];self.article_paras=[];self.buf=None;self.in_title=False;self.title=[];self.meta={};self.feeds=[];self.jsonld=[];self.ld=None;self.canonical=''
    def handle_starttag(self,tag,attrs):
        a=dict(attrs);tag=tag.lower()
        if tag not in {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}:self.stack.append(tag)
        if tag=='title':self.in_title=True
        if tag=='meta':
            k=a.get('property') or a.get('name') or a.get('itemprop');v=a.get('content')
            if k and v:self.meta[k.lower()]=v
        if tag=='link':
            rel=(a.get('rel') or '').lower();typ=a.get('type') or ''
            if 'alternate' in rel and ('rss' in typ or 'atom' in typ) and a.get('href'):self.feeds.append(a['href'])
            if 'canonical' in rel:self.canonical=a.get('href','')
        if tag=='script' and (a.get('type') or '').lower()=='application/ld+json':self.ld=[]
        if tag=='p' and not set(self.stack)&{'nav','footer','header','aside','script','style','noscript','form'}:self.buf=[];self.article=('article' in self.stack or 'main' in self.stack)
    def handle_endtag(self,tag):
        if tag=='title':self.in_title=False
        if tag=='script' and self.ld is not None:self.jsonld.append(''.join(self.ld));self.ld=None
        if tag=='p' and self.buf is not None:
            s=clean(''.join(self.buf));self.buf=None
            if len(s)>=45:self.paras.append(s);self.article_paras.append(s) if self.article else None
        if tag in self.stack:
            while self.stack:
                if self.stack.pop()==tag:break
    def handle_data(self,data):
        if self.ld is not None:self.ld.append(data)
        if self.in_title:self.title.append(data)
        if self.buf is not None:self.buf.append(data)

def parse_page(raw,enc='utf-8'):
    p=Page();p.feed(raw.decode(enc,errors='replace'));return p

def nodes(obj):
    if isinstance(obj,dict):
        yield obj
        for v in obj.values():
            if isinstance(v,(dict,list)):yield from nodes(v)
    elif isinstance(obj,list):
        for v in obj:yield from nodes(v)

def article_meta(p):
    for raw in p.jsonld:
        try:
            for o in nodes(json.loads(raw)):
                types=o.get('@type',[]);types=[types] if isinstance(types,str) else types
                if any(t in ('NewsArticle','Article','BlogPosting','Report','TechArticle') for t in types):return o
        except (ValueError,TypeError):pass
    return {}

def parse_date(value):
    if not value:return None
    try:d=dt.datetime.fromisoformat(str(value).replace('Z','+00:00'))
    except ValueError:
        try:d=email.utils.parsedate_to_datetime(str(value))
        except (ValueError,TypeError):return None
    if d.tzinfo is None:d=d.replace(tzinfo=UTC)
    d=d.astimezone(UTC)
    if d>dt.datetime.now(UTC)+dt.timedelta(days=1):return None
    return d.isoformat(timespec='seconds')

def title_key(s):return re.sub(r'[^\w]+',' ',clean(s).casefold()).strip()
def title_match(a,b):
    a,b=title_key(a),title_key(b)
    if not a or not b:return False
    if a==b:return True
    ta,tb=set(a.split()),set(b.split());na=set(re.findall(r'\d+',a));nb=set(re.findall(r'\d+',b))
    return len(ta)>=4 and na==nb and len(ta&tb)/max(1,len(ta|tb))>=.67 and difflib.SequenceMatcher(None,a,b).ratio()>=.76

def rss_entries(raw,url):
    root=ET.fromstring(raw);result=[]
    for x in root.findall('./channel/item')+root.findall('{*}entry'):
        title=x.findtext('title') or x.findtext('{*}title') or ''; link=x.findtext('link')
        if not link:
            for e in x.findall('{*}link'):
                if e.get('rel','alternate')=='alternate':link=e.get('href');break
        if title and link:result.append((clean(title),up.urljoin(url,link)))
    return result[:250]

def publisher_index(host):
    root='https://'+host; candidates=[];out=[];errors=[]
    try:
        raw,url,enc=get(root);p=parse_page(raw,enc);candidates.extend(up.urljoin(url,x) for x in p.feeds)
    except Exception as e:errors.append(str(e)[:100])
    candidates.extend([root+'/feed/',root+'/rss.xml'])
    for u in list(dict.fromkeys(candidates))[:4]:
        if not hosteq(domain(u),host):continue
        try:
            raw,final,_=get(u);out.extend(rss_entries(raw,final))
            if out:break
        except Exception as e:errors.append(str(e)[:100])
    return out

# Each metric keeps the literal number, its immediate label, and article link. Never infer per-model allocation.
PATTERNS={
 'price':r'(?:US\$|CA\$|AU\$|[$€£¥]|USD\s*|EUR\s*|PLN\s*|RUB\s*)\s*\d+(?:[,.\s]\d{3})*(?:[.,]\d+)?(?:\s*(?:billion|million|thousand|bn|mio\.?))?\b|\b\d+(?:[.,]\d+)*\s*(?:USD|EUR|PLN|RUB|zł|tys\.\s*zł|美元|欧元)\b',
 'displacement':r'\b\d+(?:[.,]\d+)*\s*(?:cc|cm³|cm3)\b|\b\d+(?:[.,]\d+)?\s*(?:liter|litre)[- ](?:engine|motor)\b',
 'power':r'\b\d+(?:[.,]\d+)*\s*(?:hp|bhp|horsepower|PS|kW)\b',
 'torque':r'\b\d+(?:[.,]\d+)*\s*(?:N[· -]?m|lb[- ]ft|ft[- ]lb)\b',
 'volume':r'\b\d+(?:[.,\s]\d{3})*(?:[.,]\d+)?\s*(?:units|vehicles|registrations|ATVs|UTVs|quads|Fahrzeuge|Zulassungen|шт\.?|台)\b',
 'change':r'[+−-]?\d+(?:[.,]\d+)?\s*%',
 'configuration':r'\b(?:twin[- ]cylinder|single[- ]cylinder|three[- ]cylinder|turbocharged|naturally aspirated|HVAC|CVT|EPS|4WD|AWD|ABS|EFI|diesel|electric|liquid[- ]cooled)\b'}
CONTEXT={'price':r'price|msrp|cost|retail|售价|价格|preis|prix|цена|cena|preço|precio|recall|investment|revenue|million|billion', 'volume':r'sales|sold|registrat|zulass|deliver|import|export|produ|recall|销量|注册|продаж|регистрац|vend|immatricul|rejestr', 'change':r'sales|sold|registrat|zulass|deliver|import|export|market share|revenue|growth|increase|decrease|declin|margin|销量|增长|продаж|ventas|vendas'}

def extract_facts(text,url,origin='body'):
    results=[];seen=set();budget=24 # at most 24 words of verbatim evidence, excluding factual values
    for kind,pat in PATTERNS.items():
        for m in re.finditer(pat,text,re.I):
            raw=clean(m.group());left=max(0,m.start()-90);right=min(len(text),m.end()+90);around=text[left:right]
            if kind in CONTEXT and not re.search(CONTEXT[kind],around,re.I):continue
            k=(kind,raw.casefold())
            if k in seen:continue
            seen.add(k)
            # Small evidence fragments only. No article prose stored.
            before=text[max(0,m.start()-45):m.start()].split()[-3:];after=text[m.end():m.end()+45].split()[:3]
            words=(before+after)[:min(6,budget)];budget-=len(words)
            evidence=(' '.join(before[-3:])+' ['+raw+'] '+' '.join(after[:3])).strip() if len(words)==len(before+after) and words else raw
            results.append({'kind':kind,'value':raw,'evidence':evidence,'source_url':url,'origin':origin})
            if len(results)>=16:return results
    return results

COUNTRY_MARKETS={'DE':('Europe',r'\b(?:Germany|German market|Deutschland|deutschen Markt)\b|德国'), 'US':('North America',r'\b(?:United States|U\.S\. market|US market|USA|American market)\b|美国'), 'CA':('North America',r'\b(?:Canada|Canadian market)\b|加拿大'), 'PL':('Europe',r'\b(?:Poland|Polska|polski rynek)\b|波兰'), 'SE':('Europe',r'\b(?:Sweden|Sverige)\b|瑞典'), 'FR':('Europe',r'\bFrance\b|法国'), 'RU':('Russia & CIS',r'\b(?:Russia|Russian market)\b|Россия|России|俄罗斯'), 'AU':('Oceania',r'\bAustralia\b|澳大利亚'), 'BR':('Latin America',r'\b(?:Brazil|Brasil)\b|巴西'), 'MX':('Latin America',r'\b(?:Mexico|México)\b|墨西哥'), 'CN':('China',r'\b(?:China|Chinese market)\b|中国')}
COUNTRY_MARKETS.update({'GB':('Europe',r'\b(?:United Kingdom|UK market|British market)\b|英国'),'IT':('Europe',r'\b(?:Italy|Italia)\b|意大利'),'ES':('Europe',r'\b(?:Spain|España)\b|西班牙'),'FI':('Europe',r'\b(?:Finland|Suomi)\b|芬兰'),'NO':('Europe',r'\b(?:Norway|Norge)\b|挪威'),'NZ':('Oceania',r'\bNew Zealand\b|新西兰'),'KZ':('Russia & CIS',r'\bKazakhstan\b|Казахстан|哈萨克斯坦'),'AE':('Middle East',r'\b(?:United Arab Emirates|UAE|Dubai)\b|阿联酋'),'SA':('Middle East',r'\bSaudi Arabia\b|沙特阿拉伯'),'JP':('Asia',r'\bJapan\b|日本')})
# Explicit country-name clues, not inference from the search edition.
COUNTRY_MARKETS.update({
 'AT':('Europe',r'\b(?:Austria|Österreich)\b|奥地利'), 'CH':('Europe',r'\b(?:Switzerland|Schweiz|Suisse|Svizzera)\b|瑞士'), 'BE':('Europe',r'\b(?:Belgium|Belgique|België)\b|比利时'), 'NL':('Europe',r'\b(?:Netherlands|Nederland)\b|荷兰'), 'IE':('Europe',r'\b(?:Ireland|Irish market)\b|爱尔兰'), 'CZ':('Europe',r'\b(?:Czechia|Czech Republic|Česko|Česku|České republice)\b|捷克'), 'SK':('Europe',r'\b(?:Slovakia|Slovensko|Slovensku)\b|斯洛伐克'), 'HU':('Europe',r'\b(?:Hungary|Magyarország)\b|匈牙利'), 'RO':('Europe',r'\b(?:Romania|România)\b|罗马尼亚'), 'DK':('Europe',r'\b(?:Denmark|Danmark)\b|丹麦'), 'PT':('Europe',r'\bPortugal\b|葡萄牙'), 'GR':('Europe',r'\b(?:Greece|Ελλάδα)\b|希腊'), 'TR':('Asia',r'\b(?:Turkey|Türkiye)\b|土耳其'), 'AR':('Latin America',r'\bArgentina\b|阿根廷'), 'CL':('Latin America',r'\bChile\b|智利'), 'CO':('Latin America',r'\bColombia\b|哥伦比亚'), 'ZA':('Africa',r'\bSouth Africa\b|南非'), 'IN':('Asia',r'\bIndia\b|印度')})
COUNTRY_MARKETS['SA']=('Middle East',r'\bSaudi Arabia\b|السعودية|沙特阿拉伯')
COUNTRY_MARKETS['NO']=('Europe',r'\b(?:Norway|Norge)\b|挪威')
COUNTRY_MARKETS['FI']=('Europe',r'\b(?:Finland|Suomi|Suomessa)\b|芬兰')
SCOPED={'acap.pt':('PT','Europe'),'quadwelt.de':('DE','Europe'),'kba.de':('DE','Europe'),'cpsc.gov':('US','North America'),'pzpm.org.pl':('PL','Europe'),'recalls-rappels.canada.ca':('CA','North America'),'tieto.traficom.fi':('FI','Europe'),'productsafety.gov.au':('AU','Oceania'),'safeworkaustralia.gov.au':('AU','Oceania')}

def market_fields(item,lead=''):
    # Publisher country is distinct from market. Only explicit country mentions and scoped datasets.
    cats=set(item.get('categories',[]));title=item['title'];countries=[];basis='unknown'
    verified=item.get('verified_notice') or {}
    c=verified.get('country')
    if item.get('scope_basis')=='official_notice' and c in COUNTRY_MARKETS:
        item.update(market_countries=[c],market_basis='market_scoped_source',
                    regions=[COUNTRY_MARKETS[c][0]],region_basis='market_scoped_source')
        return
    for c,(region,pattern) in COUNTRY_MARKETS.items():
        if re.search(pattern,title,re.I):countries.append(c);basis='title_country_mention'
    host=item.get('source_domain','') or domain(item.get('url',''))
    for d,(c,reg) in SCOPED.items():
        if (hosteq(host,d) or host.endswith('.'+d) or item.get('source','').lower() in {d,d.split('.')[0]}) and cats&{'Market','Quality','Policy'}:
            countries=[c];basis='market_scoped_source';break
    # Chinese recall headlines can name the manufacturing origin and the recall market separately.
    if 'Quality' in cats and re.search(r'在美(?:国|國)?(?:被)?召回',title):
        countries=['US'];basis='title_country_mention'
    # Do not infer target market from an arbitrary country name in body.
    if not countries and lead:
        for c,(_,pattern) in COUNTRY_MARKETS.items():
            if re.search(r'(?:market|sales|registrations|recall|sold|available|launch)[^.!?]{0,70}(?:'+pattern+r')|(?:'+pattern+r')[^.!?]{0,35}(?:market|sales|registrations|recall|launch)',lead,re.I):countries.append(c);basis='body_market_context'
    item['market_countries']=sorted(set(countries));item['market_basis']=basis
    if countries and basis in {'market_scoped_source','body_market_context','title_country_mention'}:
        item['regions']=sorted({COUNTRY_MARKETS[c][0] for c in countries});item['region_basis']=basis

# Role weights in order: Sales, Product planning, Engineering, Management, Marketing.
ROLE_WEIGHTS={'Market':[95,95,30,95,80],'Pricing':[95,90,20,80,90],'Distribution':[95,70,10,85,80],'Product':[85,95,90,85,85],'Technical':[60,95,95,70,35],'Quality':[65,85,95,85,30],'Policy':[85,90,95,90,35],'Company':[70,75,30,95,45],'Procurement':[55,50,30,40,40],'Marketing':[65,65,30,65,95]}
ROLES=['Sales','Product planning','Engineering','Management','Marketing']
def role_scores(i):
    cats=i.get('categories',[]); scores={r:max((ROLE_WEIGHTS.get(c,[0]*len(ROLES))[n] for c in cats),default=0) for n,r in enumerate(ROLES)}
    if re.search(r'\b(?:race car|race machine|racing|rally|dakar)\b',i['title'],re.I) and 'Technical' not in cats:
        scores={k:(v if k=='Marketing' and 'Marketing' in cats else min(v,45)) for k,v in scores.items()}
    i['role_scores']=scores;i['roles']=[r for r,s in scores.items() if s>=60]

def enrich_one(i,index):
    title=i['title'];url=i['url']; host=i.get('source_domain','');e={'revision':REV,'status':'title_only','checked':dt.datetime.now(UTC).isoformat(timespec='seconds'),'article_url':None,'article_published':None,'facts':extract_facts(title,url,'title'),'reason':''}
    try:
        if google(url):
            matches=[(t,u) for t,u in index.get(host,[]) if title_match(title,t) and hosteq(domain(u),host)]
            urls=list(dict.fromkeys(u for _,u in matches))
            if len(urls)==1:url=urls[0]
            elif len(urls)>1:raise ValueError('ambiguous publisher RSS match')
            else:
                # Ordinary HTTP redirects only; opaque Google News links are not decoded or bypassed.
                raw,final,enc=get(url)
                if google(final):raise ValueError('Google News link unresolved; no matching publisher RSS entry')
                url=final
        raw,final,enc=get(url)
        if google(final):raise ValueError('unresolved Google News link')
        p=parse_page(raw,enc);meta=article_meta(p)
        headline=meta.get('headline') or p.meta.get('og:title') or clean(''.join(p.title))
        if not title_match(title,headline):raise ValueError('publisher title mismatch')
        # Article body from JSON-LD or semantic HTML. Optional trafilatura when installed.
        text=clean(meta.get('articleBody'))
        if len(text)<200:
            try:
                import trafilatura
                text=clean(trafilatura.extract(raw.decode(enc,errors='replace'),include_comments=False,include_tables=False,favor_precision=True))
            except Exception:pass
        if len(text)<200:text=clean(' '.join(p.article_paras))
        if len(text)<200:raise ValueError('article body too short or inaccessible')
        if re.search(r'\b(?:subscribe to (?:continue|read)|sign in to (?:continue|read)|enable javascript to continue|access denied)\b',text,re.I) and len(text)<1200:raise ValueError('paywall or access restriction')
        published=parse_date(meta.get('datePublished') or p.meta.get('article:published_time') or p.meta.get('datepublished'))
        e.update(status='body_extracted',article_url=final,article_published=published,facts=extract_facts(text[:50000],final),reason='')
        market_fields(i,text[:800]);
    except Exception as ex:e['reason']=str(ex)[:180];market_fields(i)
    return e

def enrich(items, offline=False):
    now=dt.datetime.now(UTC);queue=[]
    for i in items:
        market_fields(i);role_scores(i)
        if i.get('scope_basis')=='official_notice':
            i['enrichment']={'status':'primary_source_linked','article_url':i['url'],
                             'article_published':i.get('published'),'facts':[]}
            continue
        e=i.get('enrichment',{});stamp=parse_date(e.get('checked'))
        if e.get('revision')==REV and (e.get('status')=='body_extracted' or (stamp and (now-dt.datetime.fromisoformat(stamp)).total_seconds()<86400)):
            if e.get('market_countries') and e.get('market_basis')=='body_market_context' and i['market_basis']=='unknown':
                i['market_countries']=e['market_countries'];i['market_basis']=e['market_basis'];i['regions']=sorted({COUNTRY_MARKETS[c][0] for c in i['market_countries']});i['region_basis']=i['market_basis']
            continue
        if not offline and i.get('published') and dt.datetime.fromisoformat(i['published'])>=now-dt.timedelta(days=45):queue.append(i)
    queue=queue[:MAX_BODY];hosts=list(dict.fromkeys(i.get('source_domain','') for i in queue if google(i['url']) and i.get('source_domain') and not google('https://'+i['source_domain'])))[:MAX_DOMAINS]
    with cf.ThreadPoolExecutor(max_workers=5) as pool:index=dict(zip(hosts,pool.map(publisher_index,hosts)))
    with cf.ThreadPoolExecutor(max_workers=5) as pool:
        for i,e in zip(queue,pool.map(lambda item:enrich_one(item,index),queue)):
            e['market_countries']=i['market_countries'];e['market_basis']=i['market_basis'];i['enrichment']=e
    for i in items:
        e=i.get('enrichment',{});
        if not e:
            i['enrichment']={'status':'not_attempted','facts':extract_facts(i['title'],i['url'],'title'),'reason':'outside recent window or run budget'}
        i['event_published']=e.get('article_published') or i.get('published');i['date_basis']='publisher' if e.get('article_published') or i.get('publisher_date_basis')=='publisher' else 'publisher_feed' if i.get('publisher_date_basis')=='publisher_feed' else 'feed' if i.get('published') else 'unknown'
    return {'attempted':len(queue),'body_extracted':sum(i.get('enrichment',{}).get('status')=='body_extracted' for i in items),'title_only':sum(i.get('enrichment',{}).get('status')=='title_only' for i in items),'publisher_feeds_matched':sum(bool(v) for v in index.values()),'publisher_feeds_attempted':len(index)}
