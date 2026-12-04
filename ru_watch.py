"""Russia watch: bounded, public first-party pages, with separate evidence/state."""
import concurrent.futures as cf
import datetime as dt
import hashlib
from html.parser import HTMLParser
import re
import urllib.parse as up

import intelligence as web

# Only fixed, locally scoped sources here. Keep distributors and offers separate.
SOURCES = (
    ("cfmoto_ru_news", "CFMOTO / AWM-Trade", "news", "https://awm-trade.ru/news/",
     r"/news/(?!page/)[^/]+/[^/]+/?"),
    ("cfmoto_ru_dealers", "CFMOTO / AWM-Trade 经销商", "news",
     "https://awm-trade.ru/category/news/news-from-dealers/", r"/news/news-from-dealers/[^/]+/?"),
    ("aodes_mdv_sale", "AODES MDV 促销", "news", "https://aodes-mdv.ru/news/sale",
     r"/news/sale/\d+[^/]*"),
    ("aodes_mdv_pathcross", "AODES MDV Pathcross 促销条款", "offer",
     "https://aodes-mdv.ru/news/sale/55-specialnye-ceny-na-kvadrocikly-aodes-vygoda-do-100-000-rub", "newsContent"),
    ("vogerus_xwolf_raffle", "隆鑫 VOGERUS XWolf 活动条款", "offer",
     "https://vogerus.ru/blog/post/rozigrish-2026", "article__main"),
)
POLICY_DOMAINS = ("publication.pravo.gov.ru", "regulation.gov.ru", "eec.eaeunion.org")
LOCAL_BRAND_QUERIES = (
    ("aodesf7.ru", "AODES акция"),
    ("segwaypowersports.ru", "квадроциклы акция"),
    ("hisun.ru", "мотовездеходы акция"),
    ("yamaha-motor.ru", "квадроциклы Yamaha"),
    ("moto.honda.ru", "квадроцикл Honda TRX"),
    ("ladoga-trophy.ru", "квадроциклы ATV регистрация"),
)
ATV = re.compile(r"квадро|мотовездеход|вездеход.{0,12}(?:UTV|SSV)|\b(?:ATV|UTV|SSV|CFORCE\w*|UFORCE\w*|ZFORCE\w*|Pathcross\w*|Desertcross\w*|XWolf\w*|ATVARMOR)\b", re.I)
RUB = re.compile(r"(?<![\d.,])(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d{4,})(?:[,.]\d{1,2})?\s*(?:₽|руб(?:\.|лей|ля)?)(?!\w)", re.I)
DATE = re.compile(r"\b(?:[0-3]?\d[./][01]?\d[./]20\d{2}|[0-3]?\d\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)\s+20\d{2})\b", re.I)
TERMS = re.compile(r"\b(?:только до\b|действу\w*|участв\w*|(?:до|по)\s+\d|скидк\w*|выгод\w*|наличи\w*|розыгрыш\w*|наличн\w*|trade.in)", re.I)
IGNORE = {"header", "footer", "nav", "aside", "script", "style", "noscript", "form"}

class Document(HTMLParser):
    def __init__(self, scope=""):
        super().__init__(convert_charrefs=True)
        self.ignored = []
        self.scope = scope
        self.scope_tag = ""
        self.scope_depth = 0
        self.saw_scope = False
        self.meta_title = ""
        self.in_title = False
        self.title = []
        self.recent_card_title = ""
        self.card_parts = None
        self.card_depth = 0
        self.anchor = None
        self.links = []
        self.parts = []
        self.heading = False
        self.h1 = []
    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        classes = set(d.get("class", "").split())
        if tag == "title":
            self.in_title = True
        if tag == "meta" and d.get("property") == "og:title" and not self.meta_title:
            self.meta_title = web.clean(d.get("content", ""))
        if tag in IGNORE:
            self.ignored.append(tag)
        if self.ignored:
            return
        if self.scope and self.scope in classes and not self.saw_scope:
            self.scope_tag = tag
            self.saw_scope = True
        if self.scope_tag == tag:
            self.scope_depth += 1
        if not self.scope and tag == "div":
            if "designH8" in classes:
                self.card_parts, self.card_depth = [], 1
            elif self.card_parts is not None:
                self.card_depth += 1
        if (not self.scope or self.scope_depth) and tag in {"p","div","li","tr","br","h1","h2","h3"}:
            self.parts.append("\n")
        if tag == "a":
            d = dict(attrs)
            self.anchor = (d.get("href", ""), d.get("title", ""), [])
        if tag == "h1":
            self.heading = True
    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if self.ignored:
            if tag == self.ignored[-1]:
                self.ignored.pop()
            return
        if tag == "a" and self.anchor:
            href, label, chunks = self.anchor
            caption = web.clean(" ".join(chunks)) or web.clean(label)
            if href.startswith("/news/sale/") and self.recent_card_title:
                caption = caption or self.recent_card_title
                self.recent_card_title = ""
            self.links.append((href, caption))
            self.anchor = None
        if tag == "h1":
            self.heading = False
        if not self.scope and tag == "div" and self.card_parts is not None:
            self.card_depth -= 1
            if self.card_depth == 0:
                self.recent_card_title = web.clean(" ".join(self.card_parts))
                self.card_parts = None
        if (not self.scope or self.scope_depth) and tag in {"p","div","li","tr","br","h1","h2","h3"}:
            self.parts.append("\n")
        if self.scope_tag == tag:
            self.scope_depth -= 1
            if not self.scope_depth:
                self.scope_tag = ""
    def handle_data(self, data):
        if self.in_title:
            self.title.append(data)
        if self.ignored:
            return
        if self.anchor:
            self.anchor[2].append(data)
        if self.heading:
            self.h1.append(data)
        if self.card_parts is not None:
            self.card_parts.append(data)
        if not self.scope or self.scope_depth:
            self.parts.append(data)

def scoped_queries():
    return [dict(country="RU", lang="ru", region="Russia & CIS", kind="ru_scoped_search",
                 domain=d, query=f'site:{d} (квадроцикл OR мотовездеход OR "утилизационный сбор" OR ТР ТС)')
            for d in POLICY_DOMAINS] + [
            dict(country="RU", lang="ru", region="Russia & CIS", kind="ru_scoped_search",
                 domain=d, query=f"site:{d} {q}") for d,q in LOCAL_BRAND_QUERIES]

def listing(doc, final, pattern):
    found, titles = {}, {}
    for href, title in doc.links:
        p = up.urlsplit(up.urljoin(final, href))
        if p.scheme != "https" or p.username or p.password or not web.hosteq(web.domain(final),p.hostname or ""):
            continue
        if not re.fullmatch(pattern, p.path.rstrip("/")):
            continue
        url = p._replace(query="", fragment="").geturl()
        if url not in titles or len(title) > len(titles[url]):
            titles[url] = title
    if not titles:
        raise ValueError("no expected article links; layout changed or access unavailable")
    for url,title in titles.items():
        slug = up.urlsplit(url).path
        # Dealer headings may mention a club/ride but not the exact vehicle kind.
        if ATV.search(title) or re.search(r"kvadro|kvadrotsikl|atvarmor|test-draiv|test-drive|pathcross|desertcross", slug, re.I):
            found[url] = title or slug.rsplit("/",1)[-1]
        if len(found) >= 25:
            break
    return found

def offer(doc):
    lines = [web.clean(s) for s in "".join(doc.parts).splitlines()]
    lines = [s for s in lines if s]
    if doc.scope and not doc.saw_scope:
        raise ValueError("expected article content missing")
    heading = doc.meta_title or web.clean(" ".join(doc.h1)) or web.clean(" ".join(doc.title))
    if not heading or not ATV.search(heading + " " + " ".join(lines[:60])):
        raise ValueError("ATV offer heading/content could not be verified")
    # Capture observed terms, not page layout, counters, or an invented model-price mapping.
    text = " ".join(lines)
    prices = sorted({re.sub(r"\s+|(?:руб(?:\.|лей|ля)?|₽)$", "", m.group(), flags=re.I) + "₽" for m in RUB.finditer(text)})
    conditions = [s.casefold() for s in lines if TERMS.search(s) and len(s) <= 280]
    dates = sorted({web.clean(m.group()).casefold() for m in DATE.finditer(" ".join(conditions))})
    terms = sorted({hashlib.sha256(s.encode()).hexdigest()[:20] for s in conditions if DATE.search(s) or RUB.search(s) or len(s) > 25})[:24]
    if not (prices or dates or terms):
        raise ValueError("no parseable price, date or condition")
    return {"heading": heading, "prices": prices[:36], "dates": dates[:24], "terms": terms}

def check(spec, prior, get):
    key,label,kind,url,pattern = spec
    log = dict(id=key, label=label, mode=kind, url=url, status="unavailable")
    state = dict(prior)
    changes = []
    stamp = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    try:
        raw,final,enc = get(url)
        if not web.hosteq(web.domain(final),web.domain(url)):
            raise ValueError("redirected to another host")
        page = Document(pattern if kind == "offer" else "")
        page.feed(raw.decode(enc,"replace"))
        if kind == "news":
            items = listing(page,final,pattern)
            log["sample_links"] = [{"url":u,"title":t} for u,t in list(items.items())[:5]]
            previous = set(prior.get("seen", []))
            if prior.get("checked"):
                for u,t in items.items():
                    if u not in previous:
                        # Discovery time only; don't replace a missing publisher/event date.
                        changes.append({"kind":"article_detected","label":label,"title":t,"url":u,"detected_at":stamp})
            state["seen"] = list(dict.fromkeys(list(items)+prior.get("seen", [])))[:300]
        else:
            facts = offer(page)
            log["offer"] = facts
            if prior.get("offer") and prior["offer"] != facts:
                changes.append({"kind":"offer_changed","label":label,"title":facts["heading"],"url":url,
                                "before":prior["offer"],"after":facts,"detected_at":stamp})
            state["offer"] = facts
        log["status"] = "changed" if changes else "no_change" if prior.get("checked") else "baseline"
        state["checked"] = stamp
    except Exception as exc:
        log["reason"] = " ".join(str(exc).split())[:160]
    log["last_success"] = state.get("checked")
    return log,state,changes

def run(previous, get=None, sources=SOURCES):
    get = get or web.get
    old = previous.get("state", {})
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        result = list(pool.map(lambda s: check(s,old.get(s[0], {}),get),sources))
    logs = [log for log,state,changes in result]
    changes = []
    seen = {(e["kind"], e["url"]) for e in previous.get("history", [])
            if e["kind"] == "article_detected"}
    for _,_,events in result:
        for event in events:
            key = (event["kind"], event["url"])
            if key not in seen:
                seen.add(key)
                changes.append(event)
    history = (changes + previous.get("history", []))[:60]
    return {"sources":logs,"changes":changes,"history":history,
            "state":{log["id"]:state for log,state,_ in result}}
