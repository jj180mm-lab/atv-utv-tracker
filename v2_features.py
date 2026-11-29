"""V2.0 supplementary discovery, evidence and searchable vocabulary. Standard library only."""
import re, hashlib, json, os, time, pathlib, threading, unicodedata
from collections import Counter
from discovery import TERMS
BRAND_QUERIES=[('Polaris','US'),('Can-Am','CA'),('CFMOTO','US'),('Segway Powersports','US'),('Honda FourTrax','US'),('Yamaha Grizzly','US'),('Kawasaki Teryx','US'),('Suzuki KingQuad','US'),('KYMCO ATV','US'),('Arctic Cat','US'),('Denago Powersports','US'),('Massimo Motor','US'),('AODES ATV','US'),('Hisun UTV','US'),('KAYO ATV','US'),('Linhai ATV','DE'),('TGB Quad','DE'),('STELS квадроциклы','RU'),('CFMOTO квадроциклы','RU'),('Segway quadriciclos','BR'),('春风动力 全地形车','CN'),('隆鑫 全地形车','CN'),('John Deere Gator','US'),('Kubota RTV','US'),('ARGO XTV','CA'),('GOES quad','FR'),('Access Motor Quad','DE'),('Vanderhall Brawley','US')]
EXTRA_EVENTS={'en':('recall','dealer network','sponsorship','consumer survey','retail incentives','market report','patent','production'), 'de':('Rückruf','Händlernetz','Sponsoring','Käuferbefragung','Rabatt','Marktbericht','Patent','Produktion'),'fr':('rappel','réseau concessionnaires','sponsoring','enquête consommateurs','promotion','marché','brevet','production'),'ru':('отзыв','дилерская сеть','спонсорство','опрос покупателей','скидки','статистика','патент','производство'),'zh':('召回','经销商网络','赞助','消费者调查','促销','市场统计','专利','产能'),'pt':('recall','rede concessionárias','patrocínio','pesquisa consumidores','promoção','mercado','patente','produção'),'es':('retirada','red concesionarios','patrocinio','encuesta consumidores','promoción','mercado','patente','producción')}
def extra_feeds(markets,slot):
    by={m['country']:m for m in markets}; out=[]
    for m in markets:
        a,b,*_=TERMS.get(m['lang'],TERMS['en']); events=EXTRA_EVENTS.get(m['lang'])
        if events:
            for k in (slot%4,(slot%4)+4):out.append(dict(m,kind='event_watch',query=(a,b)[k%2]+' '+events[k]))
    for n,(brand,c) in enumerate(BRAND_QUERIES):
        if c not in by:continue
        m=by[c];events=EXTRA_EVENTS.get(m['lang'],EXTRA_EVENTS['en']); event=events[(slot+n)%len(events)]
        out.append(dict(m,kind='brand_watch',query=brand+' '+event))
    return out
# Translation-free concept index. These labels express classification, not a literal translation.
CONCEPTS={
'Market':'市场数据 销量 注册量 上牌量 市场份额 进口 出口 销售量 sales registrations imports exports market share Zulassungen продажи',
'Product':'产品动态 新品 新车 车型 配置 试驾 发布 升级 product launch new model lineup review',
'Pricing':'价格动态 定价 降价 涨价 建议零售价 促销 折扣 MSRP price discount rebate',
'Distribution':'渠道经营 经销商 经销商网络 代理商 库存 dealership dealer network distributor inventory',
'Marketing':'市场营销 品牌推广 展会 赞助 营销活动 市场营销 campaign sponsorship exhibition trade show',
'Technical':'技术研发 专利 动力系统 发动机 底盘 悬架 机械增压 涡轮增压 patent engine technology',
'Quality':'产品质量 召回 安全 风险 safety recall defect',
'Company':'企业动态 财报 投资 并购 产能 生产 战略合作 earnings acquisition production investment partnership',
'Policy':'政策法规 关税 认证 准入 标准 tariff homologation regulation legislation',
'Consumer':'消费者研究 购买动机 使用场景 用户评价 消费趋势 用户调查 consumer survey purchase motives owner research',
'Procurement':'机构采购 招标 政府采购 tender procurement contract'}
ALIASES={'CFMOTO':'春风 春风动力','Polaris':'北极星','Can-Am':'坎安','BRP':'庞巴迪','Honda':'本田','Yamaha':'雅马哈','Kawasaki':'川崎','Suzuki':'铃木','Segway':'赛格威 九号','LONCIN':'隆鑫','KAYO':'华洋','Kymco':'光阳','STELS':'Стелс','Denago':'Denago'}
COUNTRY_LABELS={'US':'美国','CA':'加拿大','DE':'德国','AT':'奥地利','CH':'瑞士','FR':'法国','BE':'比利时','NL':'荷兰','GB':'英国','IE':'爱尔兰','PL':'波兰','CZ':'捷克','SK':'斯洛伐克','HU':'匈牙利','RO':'罗马尼亚','SE':'瑞典','FI':'芬兰','NO':'挪威','DK':'丹麦','ES':'西班牙','PT':'葡萄牙','IT':'意大利','GR':'希腊','TR':'土耳其','RU':'俄罗斯','KZ':'哈萨克斯坦','AU':'澳大利亚','NZ':'新西兰','BR':'巴西','MX':'墨西哥','AR':'阿根廷','CL':'智利','CO':'哥伦比亚','ZA':'南非','AE':'阿联酋','SA':'沙特阿拉伯','CN':'中国','JP':'日本','IN':'印度'}
CONSUMER=re.compile(r'\b(?:consumer|buyer|owner|rider|customer)\s+(?:survey|research|study|preferences|purchase motives|buying habits)|\b(?:survey|study)\s+of\s+(?:atv|utv)\s+(?:buyers|owners)|消费者(?:调查|调研|研究|偏好)|购买(?:动机|原因)|опрос\s+покупател|Käuferbefragung|enquête consommateurs|pesquisa (?:de )?consumidores',re.I)
TECH_TERMS={'supercharged':'机械增压','supercharger':'机械增压器','turbocharged':'涡轮增压','ground clearance':'离地间隙','suspension travel':'悬架行程','payload':'有效载荷','towing capacity':'牵引能力','dealer network':'经销商网络','retail sales':'终端销量','wholesale shipments':'批发出货量','market share':'市场份额','2-seater':'双座版','two-seater':'双座版','four-seater':'四座版','unveils':'发布','Teryx H2':'Teryx H2'}
def search_index(i):
    cats=i.get('categories',[]); brands=i.get('companies',[]); cs=i.get('market_countries',[])
    text=' '.join([i.get('title',''),i.get('source',''),*brands,*cs,*i.get('regions',[]),*(CONCEPTS.get(c,c) for c in cats),*(ALIASES.get(b,'') for b in brands),*(COUNTRY_LABELS.get(c,'') for c in cs)])
    return unicodedata.normalize('NFKC',text).casefold()
def translation_valid(text):
    return bool(text) and not re.search(r'超[充沖衝]電?人[類类]|超充电人类|超充電人類|ZXQ\d|QXZ',text,re.I)
def recall_id(i):
    # Explicit campaign number only; do not equate generic counts/model names across countries.
    title=i.get('title',''); brands=i.get('companies',[])
    if 'Quality' not in i.get('categories',[]) or not brands:return None
    m=re.search(r'\b(?:recall (?:no\.?|number|#)\s*|召回编号\s*)([A-Z0-9-]{4,25})\b',title,re.I)
    return ('recall',sorted(brands)[0].casefold(),m.group(1).casefold()) if m and re.search(r'\d',m.group(1)) else None
# Local only, explicit opt-in. Cache validated successful response bytes, not errors.
_lock=threading.Lock()
def cached_response(url,loader):
    base=os.environ.get('ATV_HTTP_CACHE'); ttl=int(os.environ.get('ATV_CACHE_TTL','1800'))
    if not base:return loader(),False
    root=pathlib.Path(base);root.mkdir(parents=True,exist_ok=True);path=root/(hashlib.sha256(url.encode()).hexdigest()+'.rss')
    try:
        if ttl>0 and time.time()-path.stat().st_mtime<ttl:return path.read_bytes(),True
    except OSError:pass
    raw=loader()
    # Store valid RSS only; avoid caching blocking pages or errors.
    import xml.etree.ElementTree as ET
    r=ET.fromstring(raw)
    if r.tag.split('}')[-1]!='rss' or r.find('channel') is None:raise ValueError('not RSS')
    if r.tag.split('}')[-1]=='rss' and r.find('channel') is not None:
        with _lock:
            temp=path.with_suffix('.tmp');temp.write_bytes(raw);temp.replace(path)
    return raw,False
