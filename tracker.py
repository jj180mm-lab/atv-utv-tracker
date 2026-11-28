import difflib, html, argparse, concurrent.futures, csv, datetime as dt, email.utils, hashlib, json, pathlib, re, unicodedata, urllib.parse, urllib.request, xml.etree.ElementTree as ET
ROOT=pathlib.Path(__file__).resolve().parent
UTC=dt.timezone.utc
CONFIG=json.loads((ROOT/'config.json').read_text(encoding='utf-8'))
def now(): return dt.datetime.now(UTC).isoformat(timespec='seconds')
def dump(path, obj):
    temp=path.with_suffix(path.suffix+'.tmp'); temp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8'); temp.replace(path)
def norm(text): return re.sub(r'[^\w]+','',unicodedata.normalize('NFKC',text).casefold())
def match(text, word):
    return bool(re.search(r'(?<![\w])'+re.escape(word.casefold())+r'(?![\w])',text.casefold())) if word.isascii() and len(word)<5 else word.casefold() in text.casefold()
def feed_url(feed):
    if feed.get('url'): return feed['url']
    lang,country=feed['lang'],feed['country']; locale='zh-Hans' if lang=='zh' else lang
    return 'https://news.google.com/rss/search?'+urllib.parse.urlencode({'q':f"({feed['query']}) when:{CONFIG['lookback_days']}d",'hl':f'{lang}-{country}','gl':country,'ceid':f'{country}:{locale}'})
def parse_feed(raw,feed):
    result=[]
    for x in ET.fromstring(raw).findall('./channel/item'):
        title=(x.findtext('title') or '').strip(); source=x.findtext('source') or feed.get('domain',''); srcnode=x.find('source'); source_url=srcnode.get('url','') if srcnode is not None else ''; source_domain=urllib.parse.urlsplit(source_url).hostname or (feed.get('domain','') if feed.get('kind')=='direct_rss' else ''); url=(x.findtext('link') or '').strip()
        if source and title.endswith(' - '+source): title=title[:-len(source)-3]
        if not title or urllib.parse.urlsplit(url).scheme not in ('https','http'): continue
        try: published=email.utils.parsedate_to_datetime(x.findtext('pubDate')).astimezone(UTC).isoformat(timespec='seconds')
        except (ValueError,TypeError,AttributeError): published=None
        result.append({'id':hashlib.sha256(norm(title).encode()).hexdigest()[:24],'title':title,'lang':feed['lang'],'url':url,'source':source,'published':published,'first_seen':now(),'regions':[],'editions':[feed['country']], 'source_domain':source_domain, 'query_regions':[feed['region']], 'query_kinds':[feed.get('kind','discovery')],'translations':{feed['lang']:title}})
    return result
def fetch(feed):
    try:
        req=urllib.request.Request(feed_url(feed),headers={'User-Agent':'Mozilla/5.0 (compatible; ATVUTVTracker/0.1)'})
        with urllib.request.urlopen(req,timeout=35) as response: data=parse_feed(response.read(4_000_000),feed)
        return data,{'region':feed['region'],'country':feed['country'],'lang':feed['lang'],'query':feed['query'],'kind':feed.get('kind','discovery'),'domain':feed.get('domain',''),'status':'ok','items':len(data)}
    except Exception as e: return [],{'region':feed['region'],'country':feed['country'],'lang':feed['lang'],'query':feed['query'],'kind':feed.get('kind','discovery'),'domain':feed.get('domain',''),'status':'error','error':str(e)[:300]}
def merge(old,fresh):
    byid={i['id']:i for i in old}; byurl={i['url']:i for i in old}
    for i in fresh:
        prev=byid.get(i['id']) or byurl.get(i['url'])
        if prev:
            for k in ['editions','query_regions','query_kinds']:
                prev[k]=sorted(set(prev.get(k,[])+i.get(k,[])))
            if not prev.get('source_domain'): prev['source_domain']=i.get('source_domain','')
        else: byid[i['id']]=i; byurl[i['url']]=i
    return sorted(byid.values(),key=lambda i:i['published'] or i['first_seen'],reverse=True)
def translate(items):
    pending=[i for i in items if any(k not in i['translations'] for k in ('zh','en'))][:CONFIG['max_translation_items']]
    if not pending: return {'processed':0,'error':None}
    try:
        import torch
        from transformers import M2M100ForConditionalGeneration,M2M100Tokenizer
        torch.set_num_threads(min(4,torch.get_num_threads())); model_id='facebook/m2m100_418M'; tok=M2M100Tokenizer.from_pretrained(model_id); model=M2M100ForConditionalGeneration.from_pretrained(model_id).eval()
        for src in sorted({i['lang'] for i in pending}):
            tok.src_lang=src
            for dest in ('zh','en'):
                group=[i for i in pending if i['lang']==src and dest not in i['translations']]
                for start in range(0,len(group),12):
                    batch=group[start:start+12]; inputs=tok([i['title'] for i in batch],return_tensors='pt',padding=True,truncation=True,max_length=180)
                    with torch.inference_mode(): generated=model.generate(**inputs,forced_bos_token_id=tok.get_lang_id(dest),max_new_tokens=120,num_beams=1)
                    for i,t in zip(batch,tok.batch_decode(generated,skip_special_tokens=True)):
                        if t.strip(): i['translations'][dest]=t.strip()
        return {'processed':len(pending),'error':None}
    except Exception as e: return {'processed':0,'error':str(e)[:500]}
# All classification rules operate on actual title text, not search-edition geography.
VEHICLE=r"\b(?:atvs?|utvs?|ssvs?|sxs|side[ -]by[ -]side|all[ -]terrain vehicles?|quad(?:s|ricycles?|riciclos?|ricicli)?|quady|czterokołowc\w*|cuatrimotos?|cuatriciclos?|fyrhjuling\w*|terränghjuling\w*|quads?)\b|全地形车|沙滩车|农夫车|квадроцикл\w*|мотовездеход\w*"
MODELS=r"\b(?:ranger xp|ranger crew|ranger northstar|rzr|sportsman|general xp|defender (?:hd|xu|max)|maverick (?:r|x3|trail|sport)|outlander|renegade|cforce|uforce|zforce|segway fugleman|villain|snarler|teryx|mule pro|talon|pioneer 1000|grizzly 700|wolverine rmax|warrior 1500|sentinel 1500)\b"
NEGATIVE=r"\b(?:fatal|crash(?:es)?|died|dies|death|killed|injured|accident|stolen|theft|obituary|missing rider|traffic collision|unfall|tödlich|gestorben|wypadek|zginął|mort|décès|accidente|falleció|acidente|morreu|olycka|omkom|mountain bike|bicycle|tracked vehicle|tracked all-terrain|snowmobile|jet ski|personal watercraft)\b|交通事故|车祸|遇难|死亡|履带式|履带车|南极科考|дтп|погиб|авария"
RECALL=r"\b(?:recall|recalls|safety notice|repair campaign|Rückruf|rappel|retirada)\b|召回|отзыв"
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
    domain=i.get('source_domain','').lower(); name=i.get('source','').lower()
    for x in sorted(CONFIG['sources'],key=lambda x:len(x['domain']),reverse=True):
        d=x['domain']; aliases={'powersportsbusiness.com':'powersports business','motorcyclesdata.com':'motorcyclesdata','quadwelt.de':'quadwelt','ir.polaris.com':'polaris investor relations','dealernews.com':'dealernews'}
        if domain==d or domain.endswith('.'+d) or (d in aliases and name==aliases[d]): return x
    return {}
def classify(i):
    i.pop('duplicate_of',None)
    if 'query_regions' not in i: i['query_regions']=list(i.get('regions',[]))
    original=i['title']; text=' '.join(dict.fromkeys([original,*i.get('translations',{}).values()])); source=source_info(i); tier=source.get('tier','general')
    i['source_tier']=tier; i['source_search_edition']=source.get('country'); i['source_country']=None
    i['companies']=[w for w in CONFIG['companies'] if match(text,w)]
    model=hits(MODELS,text); vehicle=hits(VEHICLE,text); corp=hits(CORP,text) and any(x in i['companies'] for x in ['Polaris','BRP','CFMOTO','Massimo'])
    cats=[k for k,words in CONFIG['categories'].items() if any(match(text,w) for w in words)]
    if corp and 'Company' not in cats: cats.append('Company')
    i['categories']=cats or ['Other']; i['regions']=[k for k,v in GEOS.items() if hits(v,text)] or ['Unknown']
    i['region_basis']='title' if i['regions']!=['Unknown'] else 'unknown'
    if i['regions']==['Unknown'] and source.get('domain') in ('quadwelt.de','kba.de','pzpm.org.pl','scb.se','ivm-ev.de') and 'Market' in cats:
        i['regions']=[SOURCE_COUNTRY_REGIONS[source['country']]];i['region_basis']='national_statistics_source'
    i['reason']='';i['score']=0
    if not (vehicle or model or corp): i['reason']='outside_product_scope';return False
    if hits(NEGATIVE,text) and not (hits(RECALL,text) and (vehicle or model)): i['reason']='incident_or_out_of_scope';return False
    useful=set(cats)-{'Marketing','Other'}
    if 'Pricing' in useful and hits(r'\b(?:black friday|accessories|aftermarket|youtube)\b',text) and not hits(r'\b(?:MSRP|whole vehicle|vehicle discount|vehicle rebate)\b',text): useful.remove('Pricing')
    if not useful: i['reason']='no_professional_signal';return False
    if hits(LOW,text) and not (useful & {'Market','Company','Quality','Policy','Procurement','Technical'} or ('Product' in useful and hits(r'\b(?:launch|unveil|lineup|model year|new model)\b|新车',text))): i['reason']='consumer_or_event_noise';return False
    score=35+{'official':20,'regulator':20,'data':20,'trade':17,'specialist':12,'general':0}[tier]
    score+=min(30, max({'Market':30,'Company':25,'Product':24,'Technical':24,'Quality':28,'Policy':25,'Pricing':20,'Distribution':23,'Procurement':18}.get(k,0) for k in useful)+max(0,len(useful)-1)*3)
    score+=5 if i['companies'] or model else 0
    score+=5 if re.search(r'\d+(?:[,.]\d+)?\s*(?:%|cc|hp|kW|USD|EUR|units|台|辆)',text,re.I) else 0
    i['score']=min(100,score);i['reason']='accepted' if score>=60 else 'low_score';return score>=60

def event_dedupe(items):
    kept=[]; buckets={}
    for i in sorted(items,key=lambda x:(x.get('score',0),x.get('published') or x['first_seen']),reverse=True):
        # Compare only similar same-language headlines within a rolling 7-day window.
        title=re.sub(r'[^\w]+',' ',i['title'].casefold()).strip(); tokens=set(title.split()); day=dt.datetime.fromisoformat(i['published'] or i['first_seen']).date().toordinal(); dup=None
        for offset in range(-7,8):
            for j,jtitle,jtokens in buckets.get((i['lang'],day+offset),[]):
                overlap=len(tokens & jtokens)/max(1,len(tokens | jtokens)); ratio=difflib.SequenceMatcher(None,title,jtitle).ratio()
                if title==jtitle or (len(tokens)>=5 and overlap>=.68 and ratio>=.80 and set(re.findall(r'\d+',title))==set(re.findall(r'\d+',jtitle))): dup=j;break
            if dup:break
        if dup:
            i['reason']='near_duplicate';i['duplicate_of']=dup['id'];continue
        kept.append(i);buckets.setdefault((i['lang'],day),[]).append((i,title,tokens))
    return sorted(kept,key=lambda i:(i.get('score',0)>=80,i['published'] or i['first_seen'],i.get('score',0)),reverse=True)
def publish(items,report):
    site=ROOT/'site'; data={'items':items,'report':report}; dump(site/'items.json',data)
    (site/'data.js').write_text('window.TRACKER_DATA='+json.dumps(data,ensure_ascii=False).replace('\u2028','\\u2028').replace('\u2029','\\u2029')+';\n',encoding='utf-8')
    with (site/'items.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f); w.writerow(['published','source','regions','companies','categories','score','original_language','original_title','zh_title','en_title','url'])
        def safe(v): return "'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v
        for i in items: w.writerow([safe(v) for v in [i['published'],i['source'],';'.join(i['regions']),';'.join(i['companies']),';'.join(i['categories']),i.get('score',0),i['lang'],i['title'],i['translations'].get('zh',''),i['translations'].get('en',''),i['url']]])
    rss=ET.Element('rss',version='2.0'); channel=ET.SubElement(rss,'channel'); ET.SubElement(channel,'title').text='ATV & UTV Tracker'; ET.SubElement(channel,'link').text=report.get('site_url') or 'https://news.google.com/'; ET.SubElement(channel,'description').text='ATV and UTV news links'
    for i in items[:100]:
        entry=ET.SubElement(channel,'item'); ET.SubElement(entry,'title').text=i['title']; ET.SubElement(entry,'link').text=i['url']; ET.SubElement(entry,'guid',isPermaLink='false').text=i['id']; ET.SubElement(entry,'description').text=i['source']
        if i['published']: ET.SubElement(entry,'pubDate').text=email.utils.format_datetime(dt.datetime.fromisoformat(i['published']))
    ET.ElementTree(rss).write(site/'feed.xml',encoding='utf-8',xml_declaration=True)
def main():
    p=argparse.ArgumentParser(); p.add_argument('--no-translate',action='store_true'); p.add_argument('--site-url',default=''); args=p.parse_args()
    old=json.loads((ROOT/'data/archive.json').read_text(encoding='utf-8')); fresh=[]; logs=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        for rows,log in pool.map(fetch,CONFIG['feeds']): fresh.extend(rows); logs.append(log); print(log,flush=True)
    items=merge(old,fresh)
    candidates=[i for i in items if classify(i)]
    status={'processed':0,'error':'disabled'} if args.no_translate else translate(candidates)
    accepted=event_dedupe([i for i in items if classify(i)])
    old_ids={i['id'] for i in old}
    report={'updated':now(),'new':sum(i['id'] not in old_ids for i in accepted),'total':len(accepted),'raw_total':len(items),'excluded':len(items)-len(accepted),'version':'0.2','feeds':logs,'translation':status,'pending':sum(any(k not in i['translations'] for k in ('zh','en')) for i in accepted),'site_url':args.site_url}
    dump(ROOT/'data/archive.json',items); publish(accepted,report); print(json.dumps(report,ensure_ascii=False),flush=True)
    if not any(log['status']=='ok' for log in logs): print('WARNING: all feeds failed; previous data retained.',flush=True)
if __name__=='__main__': main()
