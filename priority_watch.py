"""Traceable priority sources and two bounded, first-party adapters.

No logins, link guessing, or dates inferred from crawl time. A gazette reading
uses the official table of contents, then optionally verifies the ATV line on
the page. The surrounding non-ATV notices are never emitted.
"""
import datetime as dt
import hashlib
import re
import subprocess
import tempfile
import unicodedata
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import intelligence as e

UTC = dt.timezone.utc
MEX = "https://chihuahua.gob.mx/periodicooficial/ultimo"
DIRT = "https://thedirtexpo.com/"
MEX_NAME = "Periódico Oficial del Estado de Chihuahua"
EXPO_NAME = "The Dirt Expo | Organizer"
PDF_PATH = re.compile(r"/sites/default/atach2/periodico-oficial/periodicos/20\d{2}-\d{2}/PO\d{1,3}-20\d{2}\.pdf$", re.I)
PUBLIC_PAGES = [
    ("CFMOTO Russia / AWM dealer news", "https://awm-trade.ru/news/", "RU", "ru", "Russia & CIS"),
    ("AODES MDV Russia news", "https://aodes-mdv.ru/news/", "RU", "ru", "Russia & CIS"),
    ("Segway Russia news", "https://segwaypowersports.ru/news/", "RU", "ru", "Russia & CIS"),
    ("CFMOTO France ATV/SSV news", "https://www.cf-moto.fr/quad-ssv-utv/actualites/", "FR", "fr", "Europe"),
    ("CFMOTO Canada UTV promotions", "https://cfmoto.ca/en/promotions/utv", "CA", "en", "North America"),
    ("CFMOTO Mexico City dealer", "https://cfmotocdmx.com/", "MX", "es", "Latin America"),
    ("CFMOTO UK news", "https://www.cfmoto.co.uk/news/", "GB", "en", "Europe"),
    ("CFMOTO Australia news", "https://www.cfmoto.com.au/news/", "AU", "en", "Oceania"),
    ("ANESDOR registrations releases", "https://www.anesdor.com/noticias/", "ES", "es", "Europe"),
    ("MAPA agricultural registrations 2026 index", "https://www.mapa.gob.es/es/agricultura/temas/medios-de-produccion/maquinaria-agricola/estadisticas/avance-2026", "ES", "es", "Europe"),
]
ES_MONTH = {w: i for i, w in enumerate("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split(), 1)}
EN_MONTH = {w: i for i, w in enumerate("january february march april may june july august september october november december".split(), 1)}

class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []
    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get("href")
        if tag == "a" and href:
            self.urls.append(href)

def pdf_links(data, base):
    parser = Links()
    parser.feed(data)
    candidates = []
    for href in parser.urls:
        u = urlsplit(urljoin(base, href))
        if u.scheme == "https" and e.hosteq(u.hostname or "", "chihuahua.gob.mx") and PDF_PATH.fullmatch(u.path):
            candidates.append(u._replace(query="", fragment="").geturl())
    return list(dict.fromkeys(candidates))[:2]

def strip_accents(text):
    return ''.join(x for x in unicodedata.normalize("NFD", text) if not unicodedata.combining(x))

def datum(day, month, year, utc_offset):
    return dt.datetime(int(year), month, int(day), tzinfo=dt.timezone(dt.timedelta(hours=utc_offset))).astimezone(UTC).isoformat()

def result(key, title, title_zh, source, url, country, lang, kind, stamp, pub=None, facts=(), **kwargs):
    region = {"MX": "Latin America", "US": "North America"}[country]
    return dict(id=hashlib.sha256(key.encode()).hexdigest()[:24], title=title,
                translations={lang:title}, notice_title_zh=title_zh, lang=lang,
                source=source, source_domain=e.domain(url), url=url, editions=[country],
                query_kinds=["official_notice"], query_regions=[region], regions=[],
                published=pub, publisher_date_basis="publisher" if pub else "unknown",
                first_seen=stamp, verified_notice={"kind":kind,"country":country},
                notice_id=key, notice_facts=list(facts), **kwargs)

def gazette_entries(toc):
    plain = strip_accents(toc)
    # A printed-page number from the first page makes the PDF deep-link auditable.
    head = re.search(r"\bPERIODICO OFICIAL\s+(\d{3,6})\b", plain.split("\f", 1)[0], re.I)
    date = re.search(r"\b(\d{1,2}) de ("+'|'.join(ES_MONTH)+r") de (20\d\d)\b", plain[:4000], re.I)
    if not (head and date and re.search(r"PERIODICO OFICIAL", plain, re.I)):
        raise ValueError("gazette date/page table not readable")
    pub = datum(date[1], ES_MONTH[date[2].lower()], date[3], -6)
    sections = re.split(r"(?m)^\s*-0-\s*$", plain)
    vehicle = r"\b(?:cuatrimotos?|cuatriciclos?|ATV|UTV)\b"
    for block in sections:
        if not re.search(r"convocatoria.*?licitaci[oó]n.*?(?:adquisici[oó]n|arrendamiento)", block, re.I|re.S) or not re.search(vehicle,block,re.I):
            continue
        entry = e.clean(block)
        identify = re.search(r"(?:Presencial|Estatal|Nacional)\s+N[°ºo.]?\s*([A-Z0-9][A-Z0-9./-]{4,70})",entry,re.I)
        page = re.findall(r"P[áa]g\.\s*(\d+)",entry,re.I)
        if not identify or not page:
            continue
        pdf_page = int(page[-1])-int(head[1])+1
        if 1 <= pdf_page <= 500:
            yield identify[1].rstrip("."), pdf_page, pub

def page_facts(text):
    text = strip_accents(text)
    count = re.search(r"(?mi)^\s*\d{1,2}\s*[|lI]?\s*(\d{1,3})\s*[|lI]?\s*cuatrimotos?\s+ATV\s+4\s*x\s*4",text)
    facts = [f"{int(count[1])} × 4×4 ATV"] if count and int(count[1]) else []
    # Confirm only the count here; local deadlines/terms remain in the linked notice.
    return facts

def pdf_text(path, start, end):
    return subprocess.run(["pdftotext", "-f",str(start),"-l",str(end),"-layout", str(path), "-"],
                          capture_output=True, check=True, timeout=35).stdout.decode("utf-8","replace")

def extract_gazette(raw, pdf_url, stamp):
    if not raw.startswith(b"%PDF-"):
        raise ValueError("gazette link did not return PDF")
    with tempfile.TemporaryDirectory(prefix="atv-gazette-") as inside:
        root=Path(inside)
        path=root/"issue.pdf";path.write_bytes(raw)
        toc=pdf_text(path,1,8)
        rows=[]
        for code,page,pub in list(gazette_entries(toc))[:8]:
            facts=page_facts(pdf_text(path,page,page))
            if not facts:
                try:
                    prefix=root/"notice"
                    subprocess.run(["pdftoppm","-f",str(page),"-l",str(page),"-singlefile","-r","155","-gray","-png",str(path),str(prefix)],
                                   capture_output=True,check=True,timeout=25)
                    txt=subprocess.run(["tesseract",str(prefix)+".png","stdout"],capture_output=True,check=True,timeout=25)
                    facts=page_facts(txt.stdout.decode("utf-8","replace"))
                except (OSError,subprocess.SubprocessError):
                    pass  # The official table of contents still verifies a tender; it does not verify volume.
            deep=f"{pdf_url}#page={page}"
            amount = facts[0].split()[0] if facts else ''
            zh=f"墨西哥奇瓦瓦州发布 ATV 采购招标：{code}" + (f"（{amount} 台四驱 ATV）" if amount else "")
            title=f"Chihuahua: licitación de adquisición de cuatrimotos ATV — {code}"
            rows.append(result("mx-gazette:"+code,title,zh,MEX_NAME,deep,"MX","es","procurement",stamp,pub,facts))
        return rows

def expo_entry(raw, stamp):
    page=e.parse_page(raw,"utf-8")
    description=page.meta.get("og:description") or page.meta.get("description") or ""
    # Use a single official edition's description, not mixed homepage dates.
    m=re.search(r'\b('+'|'.join(EN_MONTH)+r')\s+(\d{1,2})\s*[-–—]\s*(\d{1,2}),\s*(20\d\d)\b',description,re.I)
    if not m or not re.search(r"\bscottsdale,\s*arizona\b",description,re.I) or not re.search(rb"\bUTV\b",raw,re.I):
        raise ValueError("Dirt Expo edition date/location or UTV scope not verified")
    start=dt.date(int(m[4]),EN_MONTH[m[1].lower()],int(m[2]))
    end=start.replace(day=int(m[3]))
    if end < start: raise ValueError("invalid event interval")
    today=dt.datetime.fromisoformat(stamp).date()
    if not(today-dt.timedelta(days=10)<=end and start<=today+dt.timedelta(days=120)):
        return []
    month=m[1]; days=f"{m[2]}–{m[3]}"
    title=f'Dirt Expo Scottsdale: UTV and off-road show, {month} {days}, {m[4]}'
    zh=f"美国亚利桑那州 Dirt Expo：UTV 与越野展（{start.month} 月 {days} 日）"
    return [result("us-dirt-expo-scottsdale:"+str(start),title,zh,EXPO_NAME,DIRT,"US",
                   "en","expo",stamp,
                   activity_start=str(start),activity_end=str(end))]

def collect(previous, fetch=e.get, stamp=None, pdf_fetch=None):
    stamp=stamp or dt.datetime.now(UTC).isoformat(timespec="seconds")
    pdf_fetch=pdf_fetch or (lambda u:e.get(u,max_bytes=72_000_000))
    finished=list(previous.get("chihuahua_issues",[]))
    out=[];logs=[]
    def log(name,url,c,l):
        return dict(kind="official_notice",channel="direct",query=url,source_name=name,domain=e.domain(url),
                    country=c,lang=l,source_cadence="daily",status="error",items=0)
    def finish(l, found):
        out.extend(found)
        l.update(status="ok" if found else "empty",items=len(found),
                 latest_published=max((x["published"] for x in found if x["published"]),default=None))
    l=log(MEX_NAME,MEX,"MX","es");logs.append(l)
    found=[]
    try:
        body,final,encoding=fetch(MEX)
        urls=pdf_links(body.decode(encoding,"replace"),final)
        if not urls:raise ValueError("official issue PDF link not found")
        for u in urls:
            if u in finished: continue
            raw,redirect,_=pdf_fetch(u)
            if not e.hosteq(e.domain(redirect),"chihuahua.gob.mx"):
                raise ValueError("gazette PDF redirected outside issuer")
            rows=extract_gazette(raw,u,stamp)
            finished.append(u)
            found.extend(rows)
        finish(l,found)
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        finish(l,found)
        l.update(status="error",error=str(exc)[:250])
    l=log(EXPO_NAME,DIRT,"US","en");logs.append(l)
    try:
        raw,final,_=fetch(DIRT)
        if not e.hosteq(e.domain(final),"thedirtexpo.com"):raise ValueError("organizer redirected outside issuer")
        finish(l,expo_entry(raw,stamp))
    except (OSError,ValueError) as exc:l.update(status="error",error=str(exc)[:250])
    return out,logs,{"chihuahua_issues":finished[-12:]}

def classify_verified(i):
    notice=i.get("verified_notice") or {}
    kind=notice.get("kind")
    host=e.domain(i.get("url","")).removeprefix("www.")
    if (kind,notice.get("country"),host) not in {
        ("procurement","MX","chihuahua.gob.mx"),("expo","US","thedirtexpo.com")
    }:
        return False
    if not i.get("notice_id") or "official_notice" not in i.get("query_kinds",[]):
        return False
    i.update(companies=[],categories=["Procurement" if kind=="procurement" else "Marketing"],
             roles=["Sales","Marketing"],scope_basis="official_notice",mixed_scope=False,
             source_tier="official",source_search_edition=notice["country"],source_country=notice["country"],
             score=85,reason="accepted",facts=i.get("notice_facts",[]))
    return True
