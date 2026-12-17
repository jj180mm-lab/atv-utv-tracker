import difflib, html, argparse, concurrent.futures, csv, datetime as dt, email.utils, hashlib, json, pathlib, re, unicodedata, urllib.parse, urllib.request, xml.etree.ElementTree as ET
from intelligence import enrich, extract_facts, role_scores, market_fields, parse_date, google
from quality import page_rejection, canonical_brands, actual_language, translation_language_ok, diagnostics, EDITORIAL, LISTING_HOSTS
from direct import SOURCES, fetch_direct
import ru_watch
from market_updates import adjust_report, collection_health, evidence_market, group_and_repair, original_rank
from discovery import simple_feeds, probes
from knowledge import identify
from v2_features import extra_feeds, cached_response, CONSUMER, TECH_TERMS, search_index, translation_valid, recall_id
from run_diagnostics import diagnostics_run, export_audit
from coverage_plan import (ADDED_MARKETS, CORE_COUNTRIES, core_queries, local_sources, local_site_query,
                           rotation, rotation_report, source_group, stable_key)
import priority_watch
NOISY_DOMAINS=set()
ROOT=pathlib.Path(__file__).resolve().parent
UTC=dt.timezone.utc
CONFIG=json.loads((ROOT/'config.json').read_text(encoding='utf-8'))
EXPANSION=json.loads((ROOT/'sources_v05.json').read_text(encoding='utf-8'))
EXPANSION['markets'] += [m for m in ADDED_MARKETS if m['country'] not in {x['country'] for x in EXPANSION['markets']}]
LOCAL_SOURCES=local_sources(EXPANSION['markets'])
# Existing custom configuration takes precedence. The expansion is an additive registry.
_source_keys={(x['domain'],x['country'],x['lang']) for x in CONFIG['sources']}
for x in EXPANSION['sources']+LOCAL_SOURCES:
    key=(x['domain'],x['country'],x['lang'])
    if key not in _source_keys:
        CONFIG['sources'].append(x)
        _source_keys.add(key)
MARKETING_QUERIES={
 'US':'(ATV OR UTV OR SSV OR "side-by-side") ("marketing campaign" OR "brand ambassador" OR "sponsorship agreement" OR "dealer promotion" OR "trade show" OR "test drive event")',
 'AU':'(ATV OR UTV OR "quad bike") ("marketing campaign" OR "brand ambassador" OR sponsorship OR "dealer promotion" OR "field days")',
 'DE':'(ATV OR UTV OR Quad) (Marketingkampagne OR Werbekampagne OR Markenbotschafter OR Sponsoring OR Messeauftritt OR Händleraktion)',
 'FR':'(quad OR ATV OR SSV) ("campagne marketing" OR "ambassadeur de marque" OR sponsoring OR "salon professionnel" OR "offre promotionnelle")',
 'PL':'(quad OR ATV OR UTV) ("kampania marketingowa" OR "ambasador marki" OR sponsoring OR targi OR promocja)',
 'RU':'(квадроциклы OR мотовездеходы OR UTV) ("рекламная кампания" OR "амбассадор бренда" OR спонсорство OR выставка OR "дилерская акция")',
 'CN':'(全地形车 OR 沙滩车 OR ATV OR UTV) (品牌营销 OR 营销活动 OR 品牌代言 OR 品牌推广 OR 展会 OR 试驾活动 OR 整车促销)',
 'BR':'(quadriciclo OR UTV OR ATV) ("campanha de marketing" OR "embaixador da marca" OR patrocínio OR feira OR promoção)',
 'MX':'(cuatrimoto OR UTV OR ATV) ("campaña de marketing" OR "embajador de marca" OR patrocinio OR feria OR promoción)',
 'JP':'(ATV OR UTV OR 四輪バギー) (販促キャンペーン OR ブランドアンバサダー OR スポンサー契約 OR 展示会 OR 試乗会)',
}
def marketing_feeds():
    return [dict(m,query=MARKETING_QUERIES[m['country']],kind='marketing') for m in EXPANSION['markets'] if m['country'] in MARKETING_QUERIES]

def feed_plan(bootstrap=False, at=None, previous=None):
    plan = rotation(at or dt.datetime.now(UTC), previous)
    slot = plan['primary']
    # Normal broad search continues daily. The high-priority queries and market
    # sources do not compete with rotating auxiliary source/edition pairs.
    fixed = [dict(x, source_cadence='daily') for x in CONFIG['feeds'] if x.get('kind') != 'discovery']
    fixed += [dict(x, source_cadence='daily') for x in simple_feeds(EXPANSION['markets'],MARKETING_QUERIES,slot)]
    fixed += list(core_queries(EXPANSION['markets']))
    # A local Malaysia edition is needed; broad feeds can miss mixed launches.
    for domain in ('mforce.my', 'news.imotorbike.com', 'paultan.org'):
        fixed.append(dict(country='MY', lang='en', region='Asia', domain=domain,
                          kind='my_launch_watch', source_cadence='daily',
                          query=f'site:{domain} (CFORCE OR UFORCE OR ZFORCE OR ((CFMOTO OR MForce) (ATV OR UTV))) '
                                '(launch OR launches OR lancar OR pelancaran OR ATV OR UTV)'))
    site = [x for x in EXPANSION['feeds'] if x['kind'] == 'site']
    official={(x['domain'],x['country'],x['lang']) for x in CONFIG['sources']
              if x['country'] in CORE_COUNTRIES and x.get('tier') in {'official','data','regulator'}}
    official.update((x['domain'],x['country'],x['lang']) for x in LOCAL_SOURCES)
    daily=[dict(x,source_cadence='daily') for x in site if (x['domain'],x['country'],x['lang']) in official]
    covered={(x['domain'],x['country'],x['lang']) for x in fixed+daily if x.get('domain')}
    daily += [local_site_query(x) for x in LOCAL_SOURCES if (x['domain'],x['country'],x['lang']) not in covered]
    mandatory={stable_key(x) for x in fixed+daily}
    supplemental={}
    for x in site:
        if stable_key(x) not in mandatory:
            supplemental.setdefault(stable_key(x),dict(x,source_cadence='rotating',source_group=source_group(x)))
    active = [x for x in supplemental.values() if bootstrap or x['source_group'] in plan['groups']]
    skipped = [dict(query=x['query'],domain=x['domain'],country=x['country'],lang=x['lang'],
                    source_group=x['source_group'],source_cadence='rotating', status='not_scheduled', channel='search')
               for x in supplemental.values() if not bootstrap and x['source_group'] not in plan['groups']]
    specialized=probes(EXPANSION['markets'])+extra_feeds(EXPANSION['markets'],slot)+ru_watch.scoped_queries()
    seen=set();out=[]
    for x in fixed+daily+active+specialized:
        key=stable_key(x)
        if key not in seen:
            seen.add(key);out.append(dict(x,lookback_days=90 if bootstrap else CONFIG['lookback_days']))
    return out,plan,[x for x in skipped if stable_key(x) not in seen]

def scheduled_feeds(bootstrap=False, at=None, previous=None):
    return feed_plan(bootstrap,at,previous)[0]
def now(): return dt.datetime.now(UTC).isoformat(timespec='seconds')
def dump(path, obj):
    temp=path.with_suffix(path.suffix+'.tmp'); temp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8'); temp.replace(path)
def norm(text): return re.sub(r'[^\w]+','',unicodedata.normalize('NFKC',text).casefold())
def match(text, word):
    return bool(re.search(r'(?<![\w])'+re.escape(word.casefold())+r'(?![\w])',text.casefold())) if word.isascii() and len(word)<5 else word.casefold() in text.casefold()
def feed_url(feed):
    if feed.get('url'): return feed['url']
    lang,country=feed['lang'],feed['country']; locale='zh-Hans' if lang=='zh' else lang
    query=feed['query']
    if feed.get('probe_variant')=='legacy':query='('+query+')'
    return 'https://news.google.com/rss/search?'+urllib.parse.urlencode({'q':f"{query} when:{feed.get('lookback_days',CONFIG['lookback_days'])}d",'hl':f'{lang}-{country}','gl':country,'ceid':f'{country}:{locale}'})
def parse_feed(raw,feed):
    result=[]
    root=ET.fromstring(raw)
    if root.tag.split('}')[-1]!='rss' or root.find('channel') is None:raise ValueError('not a valid RSS channel')
    for x in root.findall('./channel/item'):
        title=(x.findtext('title') or '').strip(); source=x.findtext('source') or feed.get('domain',''); srcnode=x.find('source'); source_url=srcnode.get('url','') if srcnode is not None else ''; source_domain=urllib.parse.urlsplit(source_url).hostname or (feed.get('domain','') if feed.get('kind')=='direct_rss' else ''); url=(x.findtext('link') or '').strip()
        if source and title.endswith(' - '+source): title=title[:-len(source)-3]
        if not title or urllib.parse.urlsplit(url).scheme not in ('https','http') or not urllib.parse.urlsplit(url).hostname: continue
        source=source or source_domain or urllib.parse.urlsplit(url).hostname
        try: published=parse_date(x.findtext('pubDate'))
        except (ValueError,TypeError,AttributeError): published=None
        result.append({'id':hashlib.sha256((norm(title)+'|'+(source_domain or source).casefold()).encode()).hexdigest()[:24],'title':title,'lang':feed['lang'],'url':url,'source':source,'published':published,'first_seen':now(),'regions':[],'editions':[feed['country']], 'source_domain':source_domain, 'query_regions':[feed['region']], 'query_kinds':[feed.get('kind','discovery')],'translations':{feed['lang']:title}})
    return result
def fetch(feed):
    log={'region':feed['region'],'country':feed['country'],'lang':feed['lang'],'query':feed['query'],'kind':feed.get('kind','discovery'),'domain':feed.get('domain',''),'channel':'native_rss' if feed.get('url') else 'search','attempts':[]}
    if feed.get('probe_variant'):log['probe_variant']=feed['probe_variant']
    for k in ('source_cadence','source_group'):
        if k in feed: log[k]=feed[k]
    def attempt(q):
        f=dict(feed,query=q);url=feed_url(f);info={'query':q,'url':url}
        try:
            req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0 (compatible; ATVUTVTracker/0.9)'})
            def load():
                with urllib.request.urlopen(req,timeout=18) as response: return response.read(4_000_000)
            raw,cache_hit=cached_response(url,load);info['cache_hit']=cache_hit
            data=parse_feed(raw,f)
            info['rss_items']=len(ET.fromstring(raw).findall('./channel/item'))
            info.update(status='ok' if data else 'empty',items=len(data))
        except Exception as e:
            data=[];info.update(status='error',error=str(e)[:300],items=0)
        log['attempts'].append(info);return data
    data=attempt(feed['query'])
    if not data and log['attempts'][-1]['status']=='empty' and feed.get('fallback_query') and feed['fallback_query']!=feed['query']:
        data=attempt(feed['fallback_query'])
    last=log['attempts'][-1]; log.update(status=last['status'],items=len(data),latest_published=max((i['published'] for i in data if i['published']),default=None))
    if last.get('error'):log['error']=last['error']
    return data,log
def merge(old,fresh):
    byid={i['id']:i for i in old}; byurl={i['url']:i for i in old}
    for i in fresh:
        prev=byid.get(i['id']) or (None if i.get('verified_notice') else byurl.get(i['url']))
        if prev:
            for k in ['editions','query_regions','query_kinds']:
                prev[k]=sorted(set(prev.get(k,[])+i.get(k,[])))
            if not prev.get('source_domain'): prev['source_domain']=i.get('source_domain','')
            if i.get('verified_notice'):
                for k in ('verified_notice','activity_start','activity_end','notice_facts','notice_title_zh','notice_id'):
                    if k in i: prev[k]=i[k]
            if i.get('published') and (not prev.get('published') or i.get('publisher_date_basis') in ('publisher','publisher_feed')):
                prev['published']=i['published'];prev['publisher_date_basis']=i.get('publisher_date_basis')
            # Keep the original search link for provenance and prefer a matching publisher RSS link.
            if google(prev['url']) and not google(i['url']) and any(k in i.get('query_kinds',[]) for k in ('direct_rss','direct_newsroom')):
                prev['discovery_url']=prev['url'];prev['url']=i['url'];byurl[i['url']]=prev
                if i.get('published'):prev['published']=i['published'];prev['publisher_date_basis']=i.get('publisher_date_basis')
                prev.pop('enrichment',None)
        else: byid[i['id']]=i; byurl[i['url']]=i
    return sorted(byid.values(),key=lambda i:i['published'] or i['first_seen'],reverse=True)
# Translation v3: never publish unchecked legacy machine translations.
TRANSLATION_REV=6
GLOSSARY={
 'zh':{'Honda':'本田','Yamaha':'雅马哈','Suzuki':'铃木','Kawasaki':'川崎','Polaris':'Polaris','Can-Am':'Can-Am','CFMOTO':'CFMOTO','Massimo':'Massimo','KYMCO':'KYMCO','Arctic Cat':'Arctic Cat','John Deere':'John Deere','Segway':'Segway','ATV':'ATV','UTV':'UTV','SSV':'SSV','SxS':'SxS','RZR':'RZR','Outlander':'Outlander','Pioneer':'Pioneer','Defender':'Defender','Ranger':'Ranger','CFORCE':'CFORCE','UFORCE':'UFORCE','ZFORCE':'ZFORCE','HVAC':'HVAC（冷暖空调）','CVT':'CVT','MSRP':'建议零售价','Inventory':'库存','Safety Recall':'安全召回','recalls':'召回','recall':'召回','Zulassungen':'注册量','flooring extensions':'延长经销商库存融资期限','retail incentives':'零售激励政策','twin-cylinder engine':'双缸发动机','horsepower':'马力','Crew':'Crew（多座版）','Factory Boost':'Factory Boost','Highland':'Highland'},
 'en':{'Zulassungen':'registrations','квадроциклы':'ATVs','全地形车':'ATV','沙滩车':'ATV'} }
GLOSSARY['zh'].update({'All-Terrain Vehicles':'全地形车','All Terrain Vehicles':'全地形车','All-Terrain Vehicle':'全地形车','All Terrain Vehicle':'全地形车','lineup':'产品阵容','Warrior':'Warrior','Sentinel':'Sentinel','Super Villain':'Super Villain','Nordic Pro':'Nordic Pro','diesel':'柴油','year-end':'年末','sport side-by-side':'运动型SSV','MSRP':'建议零售价','retail sales':'零售销量','sales':'销售','manufacturing partner':'制造合作伙伴','Fertigungspartner':'制造合作伙伴','recalls':'召回','mandatory standard':'强制性标准','safety recall':'安全召回','new models':'新车型','notable upgrades':'重要升级','X-BOW Arrow':'X-BOW Arrow','Factory Racing':'Factory Racing'})
GLOSSARY['zh'].update(TECH_TERMS)
# Protect numbers including currencies, multipliers, technical units and model identifiers.
NUMERIC=r'(?:[$€£¥]\s*)?\b\d+(?:[.,]\d+)*(?:\s*(?:billion|million|thousand|bn|tys\.\s*zł|USD|EUR|RUB|PLN|cc|cm³|kWh|kW|hp|HP|Nm|mph|km/h|%))?'
MODEL_TOKEN=r'\b(?:[A-Za-z]+[0-9]+[A-Za-z0-9-]*|[0-9]+[A-Za-z][A-Za-z0-9-]*|[A-Z]{2,}(?:-[A-Z0-9]+)+)\b'
def protect_title(title,dest):
    glossary=dict(GLOSSARY.get(dest,{}))
    for brand in CONFIG['companies']: glossary.setdefault(brand,brand)
    terms=sorted(glossary,key=len,reverse=True)
    pattern=re.compile('|'.join([r'(?<!\w)'+re.escape(x)+r'(?!\w)' for x in terms]+[MODEL_TOKEN,NUMERIC]),re.I)
    lookup={k.casefold():v for k,v in glossary.items()}; protected=[]
    def sub(m):
        raw=m.group(); protected.append(lookup.get(raw.casefold(),raw));return f'ZXQ{len(protected)-1:03d}QXZ'
    return pattern.sub(sub,title),protected

def restore_title(output,protected,original):
    # Strict sentinel validation. Any altered, missing, duplicated or reordered token fails closed.
    ids=re.findall(r'ZXQ(\d{3})QXZ',output)
    if ids!=[f'{n:03d}' for n in range(len(protected))]: return None
    remainder=re.sub(r'ZXQ\d{3}QXZ','',output)
    if re.search(r'ZXQ|QXZ|\d',remainder,re.I): return None
    out=re.sub(r'ZXQ(\d{3})QXZ',lambda m:protected[int(m.group(1))],output).strip()
    return out if out and not re.search(r'ZXQ|QXZ',out,re.I) else None

MONTHS={'januar':'1','februar':'2','märz':'3','april':'4','mai':'5','juni':'6','juli':'7','august':'8','september':'9','oktober':'10','november':'11','dezember':'12'}
def template_translation(title,dest):
    m=re.fullmatch(r'Продажи квадроциклов в России (выросли|снизились)(?: на (\d+(?:[.,]\d+)?)\s*%)?',title,re.I)
    if m:
        up=m.group(1).casefold()=='выросли'; suffix=m.group(2)
        if dest=='zh':return '俄罗斯ATV销量'+('增长' if up else '下降')+((suffix+'%') if suffix else '')
        if dest=='en':return 'ATV sales in Russia '+('rose' if up else 'fell')+((' by '+suffix+'%') if suffix else '')
    if dest=='zh':
        for pat,fmt in [
            (r'Kawasaki Unveils 2-Seater Teryx H2 UTV\. It\x27s Still Supercharged Insanity','川崎发布双座版 Teryx H2 UTV，延续强劲机械增压性能'),
            (r'(CFMOTO CFORCE C7 PRO) REVEALED WITH NEW TWIN-CYLINDER ENGINE',r'\1 搭载全新双缸发动机亮相'),
            (r'(Arctic Cat) Launches (20\d{2}) ATV & SXS Lineup Featuring New Models and Notable Upgrades',r'\1 发布\2款 ATV / SSV 产品阵容，新增车型及重要升级'),
            (r'YAMAHA ATV SALES SHINE AS THE COMPANY REFOCUSES ON QUADS','雅马哈重新聚焦 ATV 业务，ATV 销售表现亮眼'),
            (r'All Terrain Vehicles - Market Data (20\d{2})',r'\1年全地形车市场数据'),
            (r'Polaris Reveals Diesel Ranger Nordic Pro in (20\d{2}) UTV Lineup',r'Polaris 发布\1款柴油 Ranger Nordic Pro UTV'),
            (r'(KYMCO) launches year-end flooring extensions, ATV retail incentives',r'\1 推出年末经销商库存融资延期及 ATV 零售激励政策'),
            (r'(Z-\d{2}-\d{2}) RZR Safety Recall \| Polaris Off-Road',r'Polaris RZR 安全召回（\1）'),
            (r'Massimo reveals (Warrior 1500XD) and (Sentinel 1500 HVAC Crew) at SEMA',r'Massimo 在 SEMA 展会上发布 \1 和 \2'),
        ]:
            if re.fullmatch(pat,title,re.I):return re.sub(pat,fmt,title,flags=re.I)
        m=re.fullmatch(r'HONDA ANNOUNCES PRICE AND RELEASE OF (HVAC PIONEER \d+)',title,re.I)
        if m:return '本田公布 '+m.group(1).upper()+' 的售价及上市信息'
    m=re.fullmatch(r'ATV und Quad Zulassungen ([^ ]+) (20\d{2})',title,re.I)
    if m and m.group(1).casefold() in MONTHS:
        month=MONTHS[m.group(1).casefold()];year=m.group(2)
        return f'{year}年{month}月ATV及Quad注册量' if dest=='zh' else f'ATV and quad registrations, {year}-{int(month):02d}'
    return None

def prepare_translations(items):
    for i in items:
        corrected=actual_language(i['title'],i['lang'])
        if corrected!=i['lang']:
            i['lang']=corrected;i.pop('translation_rev',None)
        if i.get('translation_rev')!=TRANSLATION_REV:
            i['translations']={i['lang']:i['title']};i['translation_rev']=TRANSLATION_REV;i['translation_status']={}
        i.setdefault('translation_status',{})
        if i.get('notice_title_zh'):
            i['translations']['zh']=i['notice_title_zh'];i['translation_status']['zh']='rule_template'
        for dest in ('zh',):
            if dest in i['translations'] and dest!=i['lang'] and not translation_valid(i['translations'][dest]):
                i['translations'].pop(dest,None);i['translation_status'].pop(dest,None)
            if dest not in i['translations']:
                v=template_translation(i['title'],dest)
                if v:i['translations'][dest]=v;i['translation_status'][dest]='rule_template'

def translate(items):
    prepare_translations(items)
    pending=[i for i in items if any(k not in i['translations'] and i['translation_status'].get(k)!='fallback_original' for k in ('zh',))][:CONFIG['max_translation_items']]
    if not pending: return {'processed':0,'validated':0,'fallback':0,'error':None}
    validated=fallback=0
    try:
        import torch
        from transformers import M2M100ForConditionalGeneration,M2M100Tokenizer
        torch.set_num_threads(min(4,torch.get_num_threads())); model_id='facebook/m2m100_418M'; tok=M2M100Tokenizer.from_pretrained(model_id); model=M2M100ForConditionalGeneration.from_pretrained(model_id).eval()
        for src in sorted({i['lang'] for i in pending}):
            if src not in tok.lang_code_to_id:
                for i in pending:
                    if i['lang']==src:
                        for dest in ('zh',):
                            if dest not in i['translations']:i['translation_status'][dest]='fallback_original';fallback+=1
                continue
            tok.src_lang=src
            for dest in ('zh',):
                group=[i for i in pending if i['lang']==src and dest not in i['translations'] and i['translation_status'].get(dest)!='fallback_original']
                for start in range(0,len(group),12):
                    batch=group[start:start+12]; prepared=[protect_title(i['title'],dest) for i in batch]; inputs=tok([x[0] for x in prepared],return_tensors='pt',padding=True,truncation=True,max_length=240)
                    with torch.inference_mode(): generated=model.generate(**inputs,forced_bos_token_id=tok.get_lang_id(dest),max_new_tokens=180,num_beams=2)
                    for i,(_,tokens),t in zip(batch,prepared,tok.batch_decode(generated,skip_special_tokens=True)):
                        result=restore_title(t,tokens,i['title'])
                        if result and translation_valid(result) and translation_language_ok(result,dest,i['title']):
                            i['translations'][dest]=result;i['translation_status'][dest]='token_checked';validated+=1
                        else:
                            i['translation_status'][dest]='fallback_original';fallback+=1
        return {'processed':len(pending),'validated':validated,'fallback':fallback,'error':None}
    except Exception as e: return {'processed':len(pending),'validated':validated,'fallback':fallback,'error':str(e)[:500]}
# All classification rules operate on actual title text, not search-edition geography.
VEHICLE=r"\b(?:atvs?|utvs?|ssvs?|sxs|side[ -]by[ -]side|all[ -]terrain vehicles?|quad(?:s|ricycles?|riciclos?|ricicli)?|quady|czterokołowc\w*|cuatrimotos?|cuatriciclos?|fyrhjuling\w*|terränghjuling\w*|quads?)\b|全地形[车車]|沙[滩灘][车車]|[农農]夫[车車]|квадроцикл\w*|мотовездеход\w*"
MODELS=r"\b(?:ranger xp|ranger crew|ranger northstar|rzr|sportsman|general xp|defender (?:hd|xu|max)|maverick (?:r|x3|trail|sport)|outlander|renegade|cforce|uforce|zforce|segway fugleman|villain|snarler|teryx|mule pro|talon|pioneer 1000|grizzly 700|wolverine rmax|warrior 1500|sentinel 1500)\b"
NEGATIVE=r"\b(?:fatal|crash(?:es)?|died|dies|death|killed|injured|accident|stolen|theft|obituary|missing rider|traffic collision|unfall|tödlich|gestorben|wypadek|zginął|mort|décès|accidente|falleció|acidente|morreu|olycka|omkom|mountain bike|bicycle|tracked vehicle|tracked all-terrain|snowmobile|jet ski|personal watercraft)\b|交通事故|车祸|遇难|死亡|履带式|履带车|南极科考|дтп|погиб|авария"
RECALL=r"\b(?:recall|recalls|recalled|safety notice|repair campaign|Rückruf|rappel|retirada)\b|召回|отзыв"
LOW=r"\b(?:club|trail ride|festival|race|racing|rally|sponsor|giveaway|celebrates|charity|donation|black friday|youtube|accessories|aftermarket|tires|tyres|helmets?)\b|俱乐部|赛事"
CORP=r"\b(?:financial results|quarterly results|earnings|annual report|revenue|retail demand|inventory|joint venture)\b|财报"
GEOS={
 'North America':r'\b(?:north america|united states|usa|u\.s\.|canada|canadian|california|texas|ontario|quebec|québec|sonoma|santa rosa)\b|美国|加拿大',
 'Europe':r'\b(?:europe|european|germany|german|deutschland|france|french|poland|polish|polska|sweden|swedish|sverige|spain|spanish|italy|italian|united kingdom|britain|finland|norway|croatia|lubliniec)\b|欧洲|德国|法国|波兰|瑞典',
 'Russia & CIS':r'\b(?:russia|russian|kazakhstan|belarus)\b|росси\w*|россий\w*|казахстан|俄罗斯',
 'China':r'\b(?:china|chinese)\b|中国', 'Oceania':r'\b(?:australia|australian|new zealand)\b|澳大利亚',
 'Latin America':r'\b(?:brazil|brasil|mexico|méxico|argentina|chile|colombia|latin america)\b|巴西|墨西哥',
 'Asia':r'\b(?:japan|japanese|india|indian|indonesia|vietnam|thailand)\b|日本|印度',
 'Africa':r'\b(?:africa|african|kenya|south africa|nigeria)\b|非洲', 'Middle East':r'\b(?:middle east|saudi arabia|uae|dubai)\b|中东', 'Global':r'\b(?:global|worldwide)\b|全球'}
SOURCE_COUNTRY_REGIONS={'DE':'Europe','PL':'Europe','SE':'Europe','FR':'Europe','GB':'Europe','IT':'Europe','ES':'Europe','CA':'North America','US':'North America','RU':'Russia & CIS','BR':'Latin America','AU':'Oceania'}
def hits(pattern,text): return bool(re.search(pattern,text,re.I))
def source_info(i):
    domain=(i.get('source_domain') or '').lower(); name=(i.get('source') or '').lower()
    for x in sorted(CONFIG['sources'],key=lambda x:len(x['domain']),reverse=True):
        d=x['domain']; aliases={'powersportsbusiness.com':'powersports business','motorcyclesdata.com':'motorcycles data','quadwelt.de':'quadwelt','ir.polaris.com':'polaris investor relations','dealernews.com':'dealernews'}
        if domain==d or domain.endswith('.'+d) or name==d or (d in aliases and name==aliases[d]) or (name in {'polaris':'polaris.com','can-am':'can-am.brp.com','cfmoto usa':'cfmotousa.com','arctic cat':'arcticcat.com','dirt wheels magazine':'dirtwheelsmag.com','utv action magazine':'utvactionmag.com','motorcyclesdata':'motorcyclesdata.com' } and {'polaris':'polaris.com','can-am':'can-am.brp.com','cfmoto usa':'cfmotousa.com','arctic cat':'arcticcat.com','dirt wheels magazine':'dirtwheelsmag.com','utv action magazine':'utvactionmag.com','motorcyclesdata':'motorcyclesdata.com'}[name]==d): return x
    return {}
# Classify from original headlines only; never from machine translation or search-edition labels.
STATIC=r'\b(?:build\s*(?:&|and)\s*price|build your own|search available inventory|available inventory|reviews,? prices and specs|reviews,? prices and specifications|factory audio|audio stage|accessory kit|shop accessories|parts catalog|owner.s manual|dealer locator|find a dealer)\b|\binventory\s*$|\b(?:atv(?:s)? and sxs promotions|electric all-terrain vehicles \(atv\))\s*[-|]'
OUTSIDE=r'\b(?:700cl-x|800mt|450mt|450ss|450sr|papio|naked motorcycle|street motorcycle|sportbike|road bike|mountain bike|tracked all-terrain|snowmobile|jet ski)\b|公路摩托车|履带式'
EVENT=r'\b(?:launch\w*|unveil\w*|reveal\w*|announc\w*|introduc\w*|debut\w*|release\w*|new|upgrad\w*|redesign\w*|model year|lineup|patent|recall\w*|partner\w*|collaborat\w*|agreement|acquisition|results|earnings|registration\w*|zulassung\w*|sales|market share|market data|demand|forecast|fertigungspartner|incentive\w*|flooring extensions|discount\w*|rebate\w*|price cut|price increase|tariff\w*|regulation\w*|homologation|contract|tender)\b|发布|注册量|销量|召回|合作|专利|降价|新款|财报|продаж|новинк|регистрац|immatriculation|rejestrac|matriculaciones|Verkäufe|försäljning|vendite|ventas|vendas|lançamento|lancement|Neues Modell|ratowniczy|otrzymała'
RACE_RESULT=r'\b(?:podium|race results|strong showings|sweeps|wins|winner|victory|championship|racing plans|dakar plans|race teams|race recap)\b'
MARKET_REAL=r'\b(?:registration\w*|zulassung\w*|sales|market share|retail demand|unit sales|imports|exports|deliveries|market data|sales figures)\b|注册量|销量|市场份额|продаж|регистрац|immatriculation|rejestrac|matriculaciones|Verkäufe|försäljning|vendite|ventas|vendas'
CORP_REAL=r'\b(?:financial results|quarterly results|earnings|annual report|revenue|joint venture|manufacturing partner\w*|fertigungspartner|partnership|acquisition|investment|capacity|production|retail demand|inventory financing)\b|财报|制造合作|并购|产能|производств|инвестици'
SOURCE_REGIONS={'cpsc.gov':'North America','quadwelt.de':'Europe','kba.de':'Europe','pzpm.org.pl':'Europe','ivm-ev.de':'Europe','cfmotousa.com':'North America','atvmag.se':'Europe','recalls-rappels.canada.ca':'North America'}
SOURCE_ALIASES={'cpsc.gov':'North America','cfmoto usa':'North America','quadwelt':'Europe','quadwelt.de':'Europe'}
ROLE_MAP={'Market':['Sales','Product planning','Management'],'Pricing':['Sales','Product planning'],'Distribution':['Sales','Management'],'Company':['Management','Sales'],'Product':['Product planning','Engineering','Sales'],'Technical':['Engineering','Product planning'],'Quality':['Engineering','Product planning'],'Policy':['Sales','Engineering'],'Procurement':['Sales'],'Marketing':['Marketing']}
# Local terminology is scoped to the actual headline. Search locale alone is never geographic evidence.
LOCAL_VEHICLE=r"mönkij|firehjul|čtyřkol|štvorkol|\bkvad\b|γουρούν|τετράτροχ|مركبات الطرق الوعرة|دراجات رباعية|四輪バギー|全地形対応車|quadricicl|quatricicl|quads?"
LOCAL_MARKET=r"rekisteröin|myynti|registrering|\bsalg\b|registratie|verkoop|registrac|prodej|registráci|predaj|regisztráció|értékesítés|înmatricul|vânzări|πωλήσεις|ταξινομήσεις|satış|tescil|مبيعات|تسجيل|販売|登録|emplacamento|sprzedaż|rejestrac|försäljning|immatricul|продаж|регистрац|Zulassung|Absatz|Verkäufe|ventas|matricul|vendas|vendite|销量|注册量|市场份额|进口量|出口量"
LOCAL_PRODUCT=r"uusi malli|ny modell|ny model|nieuw model|nový model|nová generace|új modell|model nou|νέο μοντέλο|yeni model|طراز جديد|新型|発売|lançamento|nouveau modèle|lanzamiento|nuevo modelo|nuovo modello|nowy model|nowość|новинк|новая модель|Neuheit|neues Modell|发布|新款"
LOCAL_CHANNEL=r"jälleenmyyj|återförsäljar|concessionnair|concessionari|concessionári|distribuidor|forhandler|prodejce|predajca|kereskedő|дилер|经销商|代理商|وكيل"
LOCAL_QUALITY=r"takaisinveto|tilbakekalling|tilbagekaldelse|terugroepactie|svolávací akce|visszahívás|rechemare|ανάκληση|geri çağırma|استدعاء|リコール|återkallelse|Rückruf|rappel|richiamo|召回|отзыв"
LOCAL_POLICY=r"mandatory standard|safety reform|safety standard|homologation|homologacja|homologación|homologação|типовое одобрение|认证标准|强制标准"
LOCAL_NOISE=r"mopoauto|voiture sans permis|voiturette|microcar|ATV television|ATV channel|ATV network|Austrian television|all-terrain crane|Citroën Ami|Fiat Topolino|Ligier|Aixam|山地自行车|maastopyör|horská kola|horský bicykel|\b(?:bike crash|quad bike crash)\b|нештатн|ДТП|смертельн|ukrad|nehod|tragick|wywrot|smrteln|onnettomuu|ulykke|ulykk|dodelijk|accident mortel|baleset|θανατηφόρ|حادث وفاة"
# Marketing is a professional role, not a blanket exemption for event noise.
MARKETING_ACTION=r"\b(?:marketing campaign|advertising campaign|brand campaign|brand ambassador|sponsorship agreement|sponsorship deal|title sponsor|official sponsor|marketing partnership|dealer promotion|retail campaign|test drive event|demo tour|roadshow|trade show|product showcase|customer survey|consumer research|brand positioning|brand strategy|market positioning|field days|marketingkampagne|werbekampagne|markenbotschafter|sponsoring|messeauftritt|händleraktion)\b|campagne (?:marketing|publicitaire)|ambassadeur de marque|salon professionnel|offre promotionnelle|kampania marketingowa|ambasador marki|рекламн\w* кампани\w*|амбассадор\w* бренд\w*|спонсорск\w* (?:контракт|соглашени)\w*|дилерск\w* акци\w*|品牌营销|营销活动|品牌代言|品牌推广|试驾活动|整车促销|品牌战略|用户调研|campanha de marketing|embaixador da marca|campaña de marketing|embajador de marca|patrocínio oficial|patrocinio oficial|販促キャンペーン|ブランドアンバサダー|スポンサー契約|試乗会"
MARKETING_EXPO=r"\b(?:SEMA|EICMA|Equip Expo|AIMExpo|Intermot|Agritechnica|trade show|exhibition|expo|messe|targi|salon professionnel)\b|展会|博览会|выставк|展示会"
MARKETING_EXPO_ACTION=r"\b(?:launch\w*|unveil\w*|reveal\w*|announc\w*|showcase\w*|exhibit\w*|present\w*|debut\w*|display\w*|participat\w*)\b|发布|亮相|参展|展示|представ\w*|показ\w*|展示|出展"
MARKETING_NOISE=r"\b(?:giveaway|club|trail ride|charity ride|race recap|race results|podium|winner|wins|sweeps|strong showings|aftermarket accessories|audio kit)\b|抽奖|俱乐部|赛事成绩"
def professional_marketing(i,vehicle,model,tier):
    text=i['title']
    if not (vehicle or model) or not (i['companies'] or tier in {'official','trade','specialist','data'}):return False
    if hits(MARKETING_NOISE,text):return False
    return hits(MARKETING_ACTION,text) or (hits(MARKETING_EXPO,text) and hits(MARKETING_EXPO_ACTION,text) and bool(i['companies']))

def classify(i):
    i.pop('duplicate_of',None);i.pop('related_sources',None)
    if priority_watch.classify_verified(i):return True
    if 'query_regions' not in i: i['query_regions']=list(i.get('regions',[]))
    text=i['title']; source=source_info(i);tier=source.get('tier','general')
    i['source_tier']=tier;i['source_search_edition']=source.get('country');i['source_country']=source.get('country') if len({x['country'] for x in CONFIG['sources'] if x['domain']==source.get('domain')})<=1 else None
    knowledge=identify(text,i.get('source_domain') or source.get('domain',''))
    i['scope_basis']=knowledge['basis'] or 'headline_terms';i['mixed_scope']=knowledge['mixed']
    i['companies']=canonical_brands([w for w in CONFIG['companies'] if match(text,w)]+knowledge['brands'])
    model=hits(MODELS,text) or hits(r'\b(?:cforce|uforce|zforce)\w*|\b(?:x-bow arrow|ranger nordic|cfmoto cforce)\b',text);model=model or knowledge['model'];vehicle=hits(VEHICLE,text) or hits(LOCAL_VEHICLE,text) or hits(r'\bquadricicl\w*|recreational off[- ](?:highway|road) vehicles?\b',text)
    corp=hits(CORP_REAL,text) and any(x in i['companies'] for x in ['Polaris','BRP','CFMOTO','Massimo'])
    cats=[k for k,words in CONFIG['categories'].items() if any(match(text,w) for w in words)]
    market_signal=hits(MARKET_REAL+'|'+LOCAL_MARKET+r'|\bmarket (?:report|analysis|study|size|research|trend\w*)\b',text)
    if market_signal and 'Market' not in cats:cats.append('Market')
    if not market_signal and 'Market' in cats:cats.remove('Market')
    if vehicle or model:
        for pat,cat in [(LOCAL_PRODUCT,'Product'),(LOCAL_QUALITY,'Quality'),(LOCAL_POLICY,'Policy')]:
            if hits(pat,text) and cat not in cats:cats.append(cat)
        if hits(LOCAL_CHANNEL,text) and hits(EVENT+'|'+LOCAL_PRODUCT+'|'+LOCAL_MARKET,text) and 'Distribution' not in cats:cats.append('Distribution')
    if not hits(CORP_REAL,text) and 'Company' in cats:cats.remove('Company')
    if hits(CORP_REAL,text) and 'Company' not in cats:cats.append('Company')
    if hits(r'\b(?:flooring extensions|retail incentives)\b',text):cats=list(dict.fromkeys(cats+['Distribution','Pricing']));cats=[x for x in cats if x!='Product']
    if hits(r'\b(?:manufacturing partner|fertigungspartner)\w*',text):cats=list(dict.fromkeys(cats+['Company']))
    if (i.get('source_domain','').lower().removeprefix('www.') in {'mforce.my','news.imotorbike.com','paultan.org'}
        and (vehicle or model) and 'CFMOTO' in i['companies']
        and hits(r'\b(?:lancar\w*|pelancaran|memperkenalkan)\b',text)):
        cats=list(dict.fromkeys(cats+['Product']))
        local_launch=True
    else:
        local_launch=False
    if (model or (vehicle and i['companies'])) and hits(r'\b(?:announc\w*|reveal\w*|unveil\w*|launch\w*|debut\w*|release\w*)\b',text):cats=list(dict.fromkeys(cats+['Product']))
    if hits(r'\b(?:twin-cylinder|dual-cylinder|engine|patent)\b',text) and (model or vehicle):cats=list(dict.fromkeys(cats+['Technical']))
    if hits(r'\bzulassung\w*',text) and 'Policy' in cats and not hits(r'\b(?:regulation|homologation|certification)\b',text):cats.remove('Policy')
    if hits(RECALL+'|'+LOCAL_QUALITY,text):cats=list(dict.fromkeys(cats+['Quality']))
    marketing=professional_marketing(i,vehicle,model,tier)
    cats=[c for c in cats if c!='Marketing']
    if marketing:cats.append('Marketing')
    cats=list(dict.fromkeys(cats+knowledge['categories']))
    consumer=bool((vehicle or model) and CONSUMER.search(text))
    channel_event=bool((vehicle or model) and i['companies'] and hits(r'\b(?:dealer|dealership|distributor) network\b[^.!?]{0,45}\b(?:expand\w*|grow\w*|surpass\w*|reach\w*|open\w*)\b|\b(?:expand\w*|grow\w*)[^.!?]{0,35}\b(?:dealer|dealership|distributor) network\b',text))
    if channel_event and 'Distribution' not in cats:cats.append('Distribution')
    if consumer and 'Consumer' not in cats:cats.append('Consumer')
    marketing=marketing or 'Marketing' in knowledge['categories']
    i['categories']=cats or ['Other'];i['roles']=sorted({r for c in cats for r in ROLE_MAP.get(c,[])})
    i['regions']=[k for k,v in GEOS.items() if hits(v,text)] or ['Unknown'];i['region_basis']='title' if i['regions']!=['Unknown'] else 'unknown'
    d=(i.get('source_domain') or source.get('domain') or '').lower(); name=i.get('source','').lower()
    scoped=next((v for k,v in SOURCE_REGIONS.items() if d==k or d.endswith('.'+k)),None) or SOURCE_ALIASES.get(name)
    if i['regions']==['Unknown'] and scoped and (hits(RECALL,text) or hits(MARKET_REAL,text) or 'cfmoto' in name):i['regions']=[scoped];i['region_basis']='market_scoped_source'
    i['facts']=[m.group().strip() for m in re.finditer(r'(?:[$€£¥]\s*\d+(?:[,.]\d+)*(?:\s*(?:billion|million|thousand|bn))?|\b\d+(?:[,.]\d+)*\s*(?:cc|cm³|kWh|kW|hp|horsepower|Nm|%|units|tys\.\s*zł)\b)',text,re.I)]
    i['reason']='';i['score']=0
    if hits(r'ćwicze(?:ni[a-ząćęłńóśźż]*|ń)[^.!?]{0,35}ratownicz|rescue drill|rescue exercise|rettungsübung|учени[яе].*спасател',text) and not hits(r'procurement|purchase|zakup|contract|tender|recall',text):i['reason']='routine_rescue_exercise';return False
    rejected=page_rejection(i)
    if rejected:i['reason']=rejected;return False
    if hits(r'\bstvzo zulassungspapiere\b',text) and hits(r'\bneu\b',text) and '+' in text:i['reason']='transaction_listing';return False
    if hits(r'\b(?:boat holdings|boat manufacturer|pontoon boats?|marine division|boat business|marine acquisition|watercraft)\b',text) and not (vehicle or model):i['reason']='unrelated_business';return False
    if (hits(OUTSIDE,text) or hits(r"\b(?:ATV television|ATV channel|ATV network|microcar|Citroën Ami|Fiat Topolino)\b",text) or hits(LOCAL_NOISE,text) and not hits(RECALL+'|'+LOCAL_QUALITY+'|'+LOCAL_POLICY,text)) or not (vehicle or model or corp or knowledge['categories']):i['reason']='outside_product_scope';return False
    if hits(NEGATIVE,text) and not (hits(RECALL+'|'+LOCAL_QUALITY+'|'+LOCAL_POLICY,text) and (vehicle or model)):i['reason']='incident_or_out_of_scope';return False
    if hits(STATIC,text) and not hits(r'\b(?:launch\w*|unveil\w*|recall\w*|announc\w*|price cut|price increase)\b',text):i['reason']='static_page';return False
    if hits(r'\b(?:five[- ]driver lineup|race driver lineup|announce\w*.*driver lineup|rally driver lineup)\b',text) and not hits(r'\b(?:new platform|engine|horsepower|hp|new model)\b',text):i['reason']='race_team_only';return False
    if hits(RACE_RESULT,text) and not marketing and not hits(r'\b(?:unveil\w*|launch\w*|new platform|patent|engine|horsepower|hp)\b',text):i['reason']='race_result';return False
    useful=set(cats)-{'Other'}
    if 'Pricing' in useful and hits(r'\b(?:black friday|accessories|aftermarket|youtube)\b',text) and not hits(r'\b(?:MSRP|whole vehicle|vehicle discount|vehicle rebate)\b',text): useful.remove('Pricing')
    if event_key(i) and i['facts'] and not useful:
        cats=list(dict.fromkeys(cats+['Technical']));i['categories']=cats;i['roles']=sorted({r for c in cats for r in ROLE_MAP.get(c,[])});useful={'Technical'}
    if not useful or not (local_launch or consumer or channel_event or marketing or hits(EVENT+'|'+LOCAL_MARKET+'|'+LOCAL_PRODUCT+'|'+LOCAL_QUALITY+'|'+LOCAL_POLICY,text) or market_signal or knowledge['categories'] or (event_key(i) and i['facts'])):i['reason']='no_professional_event';return False
    if hits(LOW,text) and not marketing and not (useful & {'Market','Company','Quality','Policy','Procurement','Technical'} or ('Product' in useful and hits(r'\b(?:launch\w*|unveil\w*|lineup|new model)\b',text))):i['reason']='consumer_or_event_noise';return False
    weights={'Market':48,'Company':46,'Product':44,'Technical':44,'Quality':46,'Policy':45,'Pricing':36,'Distribution':42,'Procurement':28,'Marketing':43,'Consumer':48}
    score=20+{'official':12,'regulator':15,'data':15,'trade':12,'specialist':8,'general':0}.get(tier,0)+max(weights.get(k,0) for k in useful)+min(8,(len(useful)-1)*4)
    score+=5 if i['companies'] or model else 0;score+=8 if i['facts'] else 0
    if knowledge['mixed']:score=max(60,score-8)
    if hits(r'\b(?:forecast|by 20\d\d)\b',text) and not hits(r'\b(?:registration|sales figures)\b',text):score-=10
    if hits(r'\b(?:race machine|race car|racing)\b',text):score-=8
    # Observed listing-heavy domains are downweighted only for weak non-editorial signals.
    # Clear market reports, product launches, safety recalls and official policy are exempt.
    host=(i.get('source_domain') or source.get('domain') or '').lower()
    if (host in NOISY_DOMAINS or any(host==d or host.endswith('.'+d) for d in LISTING_HOSTS)) and not marketing and not hits(EDITORIAL+'|'+LOCAL_PRODUCT+'|'+LOCAL_QUALITY+'|'+LOCAL_POLICY+r'|\b(?:launch\w*|unveil\w*|reveal\w*|announc\w*)\b',text):
        score-=8
    i['score']=max(0,min(100,score));i['reason']='accepted' if score>=60 else 'low_score';return score>=60

def event_key(i):
    t=i['title'].casefold()
    recall=re.search(r'\b([a-z]{1,4}-\d{2}-\d{2,4})\b',t)
    if recall and hits(RECALL+'|'+LOCAL_QUALITY,t) and hits(r'\bpolaris\b|\brzr\b',t):return 'polaris_recall_'+recall.group(1)
    if hits(r'rzr\s+pro\s+r',t) and hits(r'factory boost|400\s*(?:hp|horsepower)|200,000',t):return 'rzr_pro_r_factory_boost'
    if hits(r'x-bow',t) and hits(r'arrow',t):return 'ktm_xbow_arrow'
    return None

def event_dedupe(items):
    kept=[];buckets={};recalls={}
    for i in sorted(items,key=lambda x:(original_rank(x),x.get('published') or x['first_seen']),reverse=True):
        title=re.sub(r'[^\w]+',' ',i['title'].casefold()).strip();tokens=set(title.split());day=dt.datetime.fromisoformat(i['published'] or i['first_seen']).date().toordinal();dup=None;key=event_key(i)
        rid=recall_id(i); rid=rid or (key if key and key.startswith('polaris_recall_') else None)
        if rid:dup=recalls.get(rid)
        for offset in range(-7,8) if not dup else ():
            for j,jtitle,jtokens in buckets.get((day+offset,),[]):
                overlap=len(tokens & jtokens)/max(1,len(tokens | jtokens));ratio=difflib.SequenceMatcher(None,title,jtitle).ratio()
                years=lambda t:set(re.findall(r'\b20\d{2}\b',t))
                if years(title) and years(jtitle) and years(title)!=years(jtitle):continue
                left=set(i.get('market_countries') or []);right=set(j.get('market_countries') or [])
                if left and right and left.isdisjoint(right):continue
                if ('Pricing' in i.get('categories',[]) or 'Pricing' in j.get('categories',[])) and i['url']!=j['url']:
                    # Similar model names/titles are not proof of identical offer terms.
                    continue
                if title==jtitle or (key and key==event_key(j)) or (i['lang']==j['lang'] and len(tokens)>=5 and overlap>=.60 and ratio>=.72 and set(re.findall(r'\d+',title))==set(re.findall(r'\d+',jtitle))):dup=j;break
            if dup:break
        if dup:
            i['reason']='near_duplicate';i['duplicate_of']=dup['id'];dup['related_sources'].append({'title':i['title'],'source':i['source'],'url':i['url'],'published':i.get('published'),'facts':i.get('facts',[]),'market_countries':i.get('market_countries',[]),'market_basis':i.get('market_basis','unknown')})
            continue
        i['related_sources']=[];kept.append(i);
        if rid:recalls[rid]=i
        buckets.setdefault((day,),[]).append((i,title,tokens))
    return sorted(kept,key=lambda i:(i.get('score',0)>=80,i['published'] or i['first_seen'],i.get('score',0)),reverse=True)
def publish(items,report):
    site=ROOT/'site'; data={'items':items,'report':report}; dump(site/'items.json',data)
    (site/'data.js').write_text('window.TRACKER_DATA='+json.dumps(data,ensure_ascii=False).replace('\u2028','\\u2028').replace('\u2029','\\u2029')+';\n',encoding='utf-8')
    with (site/'items.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f); w.writerow(['published','source','regions','companies','categories','score','original_language','original_title','zh_title','en_title','url','event_published','date_basis','market_countries','market_basis','source_country','body_status','article_url','structured_facts','role_scores'])
        def safe(v): return "'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v
        for i in items: w.writerow([safe(v) for v in [i['published'],i['source'],';'.join(i['regions']),';'.join(i['companies']),';'.join(i['categories']),i.get('score',0),i['lang'],i['title'],i['translations'].get('zh',''),i['translations'].get('en',''),i['url'],i.get('event_published'),i.get('date_basis'),';'.join(i.get('market_countries',[])),i.get('market_basis'),i.get('source_country'),i.get('enrichment',{}).get('status','not_attempted'),i.get('enrichment',{}).get('article_url'),json.dumps(i.get('enrichment',{}).get('facts',[]),ensure_ascii=False),json.dumps(i.get('role_scores',{}))]])
    rss=ET.Element('rss',version='2.0'); channel=ET.SubElement(rss,'channel'); ET.SubElement(channel,'title').text='ATV & UTV Tracker'; ET.SubElement(channel,'link').text=report.get('site_url') or 'https://news.google.com/'; ET.SubElement(channel,'description').text='ATV and UTV news links'
    recent=[i for i in items if i.get('event_published') and dt.datetime.fromisoformat(i['event_published'])>=dt.datetime.now(UTC)-dt.timedelta(days=30)]
    for i in recent[:100]:
        entry=ET.SubElement(channel,'item'); ET.SubElement(entry,'title').text=i['title']; ET.SubElement(entry,'link').text=i['url']; ET.SubElement(entry,'guid',isPermaLink='false').text=i['id']; ET.SubElement(entry,'description').text=i['source']
        if i['published']: ET.SubElement(entry,'pubDate').text=email.utils.format_datetime(dt.datetime.fromisoformat(i['published']))
    ET.ElementTree(rss).write(site/'feed.xml',encoding='utf-8',xml_declaration=True)
def main():
    p=argparse.ArgumentParser(); p.add_argument('--no-translate',action='store_true'); p.add_argument('--retry-translation',action='store_true'); p.add_argument('--site-url',default=''); p.add_argument('--backfill',action='store_true'); p.add_argument('--headline-only',action='store_true',help='Do not fetch article bodies'); p.add_argument('--offline',action='store_true',help='Replay archive without network or model downloads'); args=p.parse_args()
    if args.offline and not (ROOT/'.offline-sandbox').is_file(): p.error('--offline requires isolated replay workspace; use tools/local_test.py')
    old=json.loads((ROOT/'data/archive.json').read_text(encoding='utf-8')); fresh=[]; logs=[]
    try: previous_site=json.loads((ROOT/'site/items.json').read_text(encoding='utf-8'))
    except (OSError,ValueError): previous_site={}
    previous=previous_site.get('report',{})
    previous_accepted={i['id'] for i in previous_site.get('items',[])} if 'items' in previous_site else {i['id'] for i in old if i.get('reason')=='accepted'}
    old_ids={i['id'] for i in old}
    NOISY_DOMAINS.clear();NOISY_DOMAINS.update(x['domain'] for x in previous.get('quality',{}).get('sources',[]) if x.get('review'))
    bootstrap=args.backfill or not previous.get('backfill_complete',False)
    feeds,plan,skipped=feed_plan(bootstrap,previous=previous)
    bulletin_state=previous.get('priority_bulletins',{})
    if not args.offline:
        rows,structured_logs,bulletin_state=priority_watch.collect(bulletin_state)
        for log in structured_logs:
            source_rows=[x for x in rows if x['source']==log['source_name']]
            log['candidate_keys']=[(i['id'],i['url']) for i in source_rows]
        fresh.extend(rows);logs.extend(structured_logs)
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
            for rows,log in pool.map(fetch,feeds): fresh.extend(rows); log['candidate_keys']=[(i['id'],i['url']) for i in rows]; logs.append(log); print({k:v for k,v in log.items() if k!='candidate_keys'},flush=True)
        direct_priority=set(priority_watch.PUBLIC_PAGES)
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            endpoints=list(dict.fromkeys(SOURCES+priority_watch.PUBLIC_PAGES))
            for spec,(rows,log) in zip(endpoints,pool.map(fetch_direct,endpoints)):
                log['source_cadence']='daily'
                if spec in direct_priority: log['priority_source']=True
                fresh.extend(rows); log['candidate_keys']=[(i['id'],i['url']) for i in rows]; logs.append(log); print({k:v for k,v in log.items() if k!='candidate_keys'},flush=True)
    items=merge(old,fresh)
    if args.retry_translation:
        for i in items:
            i['translation_status']={k:v for k,v in i.get('translation_status',{}).items() if v!='fallback_original'}
    classified=[i for i in items if i.get('title') and urllib.parse.urlsplit(i.get('url','')).scheme in ('http','https') and urllib.parse.urlsplit(i.get('url','')).hostname and classify(i)]
    for i in classified:
        market_fields(i)
        evidence_market(i)
    candidates=event_dedupe(classified)
    accepted=candidates
    prepare_translations(accepted)
    detail_status=enrich(accepted, offline=True) if args.offline or args.headline_only else enrich(accepted)
    accepted=group_and_repair(accepted)
    for i in accepted:
        i['search_index']=search_index(i)
    status={'processed':0,'error':'disabled'} if args.no_translate or args.offline else translate(sorted(accepted,key=lambda i:i.get('event_published') or i.get('first_seen',''),reverse=True))
    old_ids={i['id'] for i in old}
    accepted_ids={i['id'] for i in accepted}; accepted_urls={i['url'] for i in accepted}
    accepted_lookup={i['id']:i['id'] for i in accepted}
    accepted_lookup.update({src:i['id'] for i in accepted for src in i.get('grouped_from_ids',[])})
    previous_logs={(l.get('kind'),l.get('country'),l.get('lang'),l.get('query')):l for l in previous.get('feeds',[])}
    for l in logs:
        keys=l.pop('candidate_keys',[])
        l['matched_accepted']=len({accepted_lookup.get(a,a) for a,b in keys if a in accepted_lookup or b in accepted_urls})
        key=(l.get('kind'),l.get('country'),l.get('lang'),l.get('query'))
        l['last_success']=now() if l['status'] in ('ok','empty') else previous_logs.get(key,{}).get('last_success')
    report={'updated':now(),'new':sum(i['id'] not in previous_accepted and not (set(i.get('grouped_from_ids',[])) & (old_ids|previous_accepted)) and i['id'] not in old_ids for i in accepted),'restored':len((accepted_ids&old_ids)-previous_accepted),'total':len(accepted),'raw_total':len(items),'excluded':len(items)-len(accepted),'version':'2.0','mode':'offline_replay' if args.offline else 'live','previous_total':len(previous_accepted),'removed':len(previous_accepted-accepted_ids),'net_change':len(accepted_ids)-len(previous_accepted),'retained':len(previous_accepted&accepted_ids),'collection_diagnostics':diagnostics_run(items,accepted,fresh,logs,old_ids,now()),'quality':diagnostics(items,accepted,logs,fresh),'backfill':bootstrap,'backfill_complete':(previous.get('backfill_complete',False) or (bootstrap and bool(logs) and sum(l['status'] in ('ok','empty') for l in logs)/len(logs)>=0.8)), 'coverage':{'configured_markets':len(EXPANSION['markets']),'candidate_targets':len(CONFIG['sources']),'candidate_domains':len({x['domain'] for x in CONFIG['sources']}),'publishers_with_accepted_items':len({i.get('source_domain') or i.get('source') for i in accepted}),'market_countries_with_evidence':sorted({c for i in accepted for c in i.get('market_countries',[])}),'source_countries_with_items':sorted({i['source_country'] for i in accepted if i.get('source_country')})},'enrichment':detail_status,'feeds':logs,'translation':status,'pending':sum(any(k not in i['translations'] and i['translation_status'].get(k)!='fallback_original' for k in ('zh',)) for i in accepted),'fallback':sum(any(i['translation_status'].get(k)=='fallback_original' for k in ('zh',)) for i in accepted),'site_url':args.site_url,'local_full_audit':(ROOT/'.offline-sandbox').is_file()}
    report['source_schedule']=previous.get('source_schedule',{}) if args.offline else rotation_report(plan,logs,skipped)
    report['priority_bulletins']=bulletin_state
    report['collection_health']=collection_health(logs,previous,report['updated'],args.offline)
    adjust_report(report,accepted)
    if not args.offline and report['collection_health']['status']=='failed' and previous_site.get('items'):
        accepted=group_and_repair(previous_site['items'])
        report={**previous, 'collection_health':report['collection_health'], 'source_schedule':report['source_schedule'],
                'feeds':logs, 'collection_diagnostics':report['collection_diagnostics']}
        adjust_report(report,accepted)
    if args.offline:
        report['ru_watch'] = previous.get('ru_watch', {})
    else:
        report['ru_watch'] = ru_watch.run(previous.get('ru_watch', {}))
    dump(ROOT/'data/archive.json',items); publish(accepted,report); export_audit(ROOT/'site',items,accepted,fresh,report); print(json.dumps(report,ensure_ascii=False),flush=True)
    if not args.offline and not any(log['status']=='ok' for log in logs): print('WARNING: all feeds failed; previous data retained.',flush=True)
if __name__=='__main__': main()
