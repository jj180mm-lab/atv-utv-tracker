import argparse, concurrent.futures, csv, datetime as dt, email.utils, hashlib, json, pathlib, re, unicodedata, urllib.parse, urllib.request, xml.etree.ElementTree as ET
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
    lang,country=feed['lang'],feed['country']; locale='zh-Hans' if lang=='zh' else lang
    return 'https://news.google.com/rss/search?'+urllib.parse.urlencode({'q':f"({feed['query']}) when:{CONFIG['lookback_days']}d",'hl':f'{lang}-{country}','gl':country,'ceid':f'{country}:{locale}'})
def parse_feed(raw,feed):
    result=[]
    for x in ET.fromstring(raw).findall('./channel/item'):
        title=(x.findtext('title') or '').strip(); source=x.findtext('source') or ''; url=(x.findtext('link') or '').strip()
        if source and title.endswith(' - '+source): title=title[:-len(source)-3]
        if not title or urllib.parse.urlsplit(url).scheme not in ('https','http'): continue
        try: published=email.utils.parsedate_to_datetime(x.findtext('pubDate')).astimezone(UTC).isoformat(timespec='seconds')
        except (ValueError,TypeError,AttributeError): published=None
        result.append({'id':hashlib.sha256(norm(title).encode()).hexdigest()[:24],'title':title,'lang':feed['lang'],'url':url,'source':source,'published':published,'first_seen':now(),'regions':[feed['region']],'editions':[feed['country']],'translations':{feed['lang']:title}})
    return result
def fetch(feed):
    try:
        req=urllib.request.Request(feed_url(feed),headers={'User-Agent':'Mozilla/5.0 (compatible; ATVUTVTracker/0.1)'})
        with urllib.request.urlopen(req,timeout=35) as response: data=parse_feed(response.read(4_000_000),feed)
        return data,{'region':feed['region'],'country':feed['country'],'lang':feed['lang'],'query':feed['query'],'status':'ok','items':len(data)}
    except Exception as e: return [],{'region':feed['region'],'country':feed['country'],'lang':feed['lang'],'query':feed['query'],'status':'error','error':str(e)[:300]}
def merge(old,fresh):
    byid={i['id']:i for i in old}; byurl={i['url']:i for i in old}
    for i in fresh:
        prev=byid.get(i['id']) or byurl.get(i['url'])
        if prev:
            for k in ['regions','editions']: prev[k]=sorted(set(prev[k]+i[k]))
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
def categorize(items):
    for i in items:
        text=' '.join([i['title'],*i['translations'].values()]); i['companies']=[w for w in CONFIG['companies'] if match(text,w)]; i['categories']=[k for k,words in CONFIG['categories'].items() if any(match(text,w) for w in words)] or ['Other']
def publish(items,report):
    site=ROOT/'site'; data={'items':items,'report':report}; dump(site/'items.json',data)
    (site/'data.js').write_text('window.TRACKER_DATA='+json.dumps(data,ensure_ascii=False).replace('\u2028','\\u2028').replace('\u2029','\\u2029')+';\n',encoding='utf-8')
    with (site/'items.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f); w.writerow(['published','source','regions','companies','categories','original_language','original_title','zh_title','en_title','url'])
        def safe(v): return "'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v
        for i in items: w.writerow([safe(v) for v in [i['published'],i['source'],';'.join(i['regions']),';'.join(i['companies']),';'.join(i['categories']),i['lang'],i['title'],i['translations'].get('zh',''),i['translations'].get('en',''),i['url']]])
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
    items=merge(old,fresh); status={'processed':0,'error':'disabled'} if args.no_translate else translate(items); categorize(items)
    report={'updated':now(),'new':len(items)-len(old),'total':len(items),'feeds':logs,'translation':status,'pending':sum(any(k not in i['translations'] for k in ('zh','en')) for i in items),'site_url':args.site_url}
    dump(ROOT/'data/archive.json',items); publish(items,report); print(json.dumps(report,ensure_ascii=False),flush=True)
    if not any(log['status']=='ok' for log in logs): print('WARNING: all feeds failed; previous data retained.',flush=True)
if __name__=='__main__': main()
