"""Bounded direct publisher discovery; no paid services, no date invention."""
import datetime as dt, hashlib, re, urllib.parse as up, xml.etree.ElementTree as ET
from html.parser import HTMLParser
import intelligence as e
from knowledge import identify
def relevant(title,host):
    return bool(VEHICLE.search(title) or identify(title,host)['basis'])
UTC=dt.timezone.utc
# Candidate endpoints: actual reachability and feed format are checked each run.
SOURCES=[
 ('Powersports Business ATV','https://powersportsbusiness.com/category/news/atv/','US','en','North America'),
 ('Powersports Business UTV','https://powersportsbusiness.com/category/news/utv/','US','en','North America'),
 ('Powersports Business RSS','https://powersportsbusiness.com/feed/','US','en','North America'),
 ('Dirt Wheels','https://dirtwheelsmag.com/feed/','US','en','North America'),
 ('UTV Action','https://utvactionmag.com/feed/','US','en','North America'),
 ('UTV Guide','https://utvguide.net/utv-news/','US','en','North America'),
 ('ATV World','https://atvworldmag.com/feed/','CA','en','North America'),
 ('Quadwelt','https://quadwelt.de/feed/','DE','de','Europe'),
 ('Polaris IR','https://ir.polaris.com/news/default.aspx','US','en','North America'),
 ('BRP IR','https://ir.brp.com/news-releases','CA','en','North America'),
 ('CFMOTO USA','https://www.cfmotousa.com/news','US','en','North America'),
 ('Dealernews','https://www.dealernews.com/','US','en','North America'),
 ('ATV Mag','https://www.atvmag.se/','SE','sv','Europe'),
 ('PZPM','https://www.pzpm.org.pl/','PL','pl','Europe'),
 ('Autostat','https://www.autostat.ru/news/','RU','ru','Russia & CIS'),
 ('CPSC recall newsroom','https://www.cpsc.gov/Recalls','US','en','North America'),
 ('ACAP market reports','https://www.acap.pt/pt/noticia/','PT','pt','Europe'),
 ('CFMOTO Russia news','https://cfmoto.ru/news/','RU','ru','Russia & CIS'),
 ('ATV.com news','https://www.atv.com/feed','US','en','North America'),
 ('MotorCyclesData','https://www.motorcyclesdata.com/','IT','en','Europe'),
]
VEHICLE=re.compile(r'\b(?:atvs?|utvs?|ssv|sxs|side[- ]by[- ]sides?|quads?|cforce\w*|uforce\w*|rzr|outlander|pioneer|maverick|powersports|off-road vehicles?)\b|квадроцикл|мотовездеход|quadricicl|cuatrimoto|全地形车|沙滩车|mönkij|fyrhjuling',re.I)
class Headings(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.heading=0;self.anchor=None;self.parts=[];self.links=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag in ('h2','h3','h4'):self.heading+=1
        if tag=='a':self.anchor=a.get('href');self.parts=[];self.anchor_heading=bool(self.heading)
        if tag in ('h2','h3','h4') and self.anchor:self.anchor_heading=True
    def handle_data(self,data):
        if self.anchor:self.parts.append(data)
    def handle_endtag(self,tag):
        if tag=='a' and self.anchor:
            if self.anchor_heading:self.links.append((e.clean(' '.join(self.parts)),self.anchor))
            self.anchor=None
        if tag in ('h2','h3','h4'):self.heading=max(0,self.heading-1)
def xml_rows(raw,base):
    root=ET.fromstring(raw); rows=[]
    if root.tag.split('}')[-1] not in ('rss','feed','RDF'):raise ValueError('not RSS/Atom')
    for x in root.findall('./channel/item')+root.findall('{*}entry')+root.findall('{*}item'):
        title=x.findtext('title') or x.findtext('{*}title') or '';link=x.findtext('link') or ''
        if not link:
            for a in x.findall('{*}link'):
                if a.get('rel','alternate')=='alternate':link=a.get('href','');break
        date=x.findtext('pubDate') or x.findtext('{*}published') or x.findtext('{*}date')
        rows.append((e.clean(title),up.urljoin(base,link),e.parse_date(date),'publisher_feed' if date else 'unknown'))
    return rows

def fetch_direct(spec):
    name,url,country,lang,region=spec; host=e.domain(url);log=dict(region=region,country=country,lang=lang,query=url,kind='direct_publisher',domain=host,source_name=name,channel='direct',status='error',items=0,latest_published=None);out=[]
    try:
        raw,final,enc=e.get(url)
        try: rows=xml_rows(raw,final);mode='rss_atom'
        except (ET.ParseError,ValueError):
            page=e.parse_page(raw,enc);rows=[];mode='news_list'
            for feed in page.feeds[:2]:
                u=up.urljoin(final,feed)
                if not e.hosteq(e.domain(u),e.domain(final)):continue
                try:
                    r,f,_=e.get(u);rows=xml_rows(r,f);mode='rss_discovered';break
                except Exception:continue
            if not rows:
                parser=Headings();parser.feed(raw.decode(enc,'replace'));seen=set()
                for title,link in parser.links:
                    link=up.urljoin(final,link)
                    if not relevant(title,e.domain(final)) or link in seen or not e.hosteq(e.domain(link),e.domain(final)) or link==final:continue
                    seen.add(link)
                    # Headlines remain usable without article access; never infer date from crawl time.
                    date=None
                    if len(rows)<6:
                        try:
                            b,fu,ce=e.get(link);p=e.parse_page(b,ce);m=e.article_meta(p);date=e.parse_date(m.get('datePublished') or p.meta.get('article:published_time'))
                        except Exception:pass
                    rows.append((title,link,date,'publisher' if date else 'unknown'))
                    if len(rows)>=20:break
        log['mode']=mode;log['returned_rows']=len(rows);log['latest_published']=max((d for _,_,d,_ in rows if d),default=None)
        for title,link,date,basis in rows[:100]:
            if not title or not link or not relevant(title,e.domain(final)) or up.urlsplit(link).scheme not in ('http','https') or not e.hosteq(e.domain(link),e.domain(final)):continue
            stamp=dt.datetime.now(UTC).isoformat(timespec='seconds')
            norm=re.sub(r'[^\w]+','',title.casefold()); d=e.domain(final)
            out.append(dict(id=hashlib.sha256((norm+'|'+d).encode()).hexdigest()[:24],title=title,lang=lang,url=link,source=name,published=date,first_seen=stamp,regions=[],editions=[country],source_domain=d,query_regions=[region],query_kinds=['direct_rss' if mode.startswith('rss') else 'direct_newsroom'],translations={lang:title},publisher_date_basis=basis))
        log.update(status='ok' if out else 'empty',items=len(out))
    except Exception as exc:log['error']=str(exc)[:250]
    return out,log
