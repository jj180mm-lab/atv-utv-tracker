"""Small, auditable RSS queries; no assumption that empty RSS means no news."""
import re
# Local product and high-specificity event vocabulary (candidate search, not classification).
TERMS={
'en':('ATV','UTV','sales','new model','dealer network','marketing campaign'),
'de':('Quad','ATV','Zulassungen','Neuheiten','Händler','Messe'),
'fr':('quad','SSV','immatriculations','nouveau modèle','concessionnaire','salon'),
'pl':('quady','ATV','rejestracje','nowości','dealer','targi'),
'ru':('квадроциклы','мотовездеходы','рынок','новинки','дилер','выставка'),
'zh':('全地形车','UTV','销量','新品','经销商','展会'),
'pt':('quadriciclos','UTV','mercado','lançamento','concessionária','feira'),
'es':('cuatrimotos','UTV','ventas','lanzamiento','distribuidor','feria'),
'it':('quad','UTV','immatricolazioni','novità','concessionario','fiera'),
'nl':('quad','UTV','registraties','nieuw model','dealer','beurs'),
'cs':('čtyřkolky','UTV','registrace','novinky','prodejce','výstava'),
'sk':('štvorkolky','UTV','registrácie','novinky','predajca','výstava'),
'hu':('quad','UTV','értékesítés','új modell','kereskedő','kiállítás'),
'ro':('ATV','UTV','înmatriculări','model nou','dealer','expoziție'),
'sv':('fyrhjuling','UTV','registrering','ny modell','återförsäljare','mässa'),
'fi':('mönkijät','UTV','rekisteröinti','uusi malli','jälleenmyyjä','messut'),
'no':('firehjuling','UTV','registrering','ny modell','forhandler','messe'),
'da':('ATV','UTV','registrering','ny model','forhandler','messe'),
'el':('γουρούνα','UTV','πωλήσεις','νέο μοντέλο','αντιπρόσωπος','έκθεση'),
' tr':('ATV','UTV','satış','yeni model','bayi','fuar'),
'ar':('دراجات رباعية','UTV','مبيعات','طراز جديد','وكيل','معرض'),
'ja':('四輪バギー','UTV','販売','新型','販売店','展示会')}
TERMS['tr']=TERMS.pop(' tr')
# One market and one product query every run. Alternate ATV and UTV focus each 6h.
def simple_feeds(markets,marketing_countries,slot):
    out=[]
    for m in markets:
        a,b,s,p,d,k=TERMS.get(m['lang'],TERMS['en']); product=(a,b)[slot%2];other=(b,a)[slot%2]
        out += [dict(m,kind='discovery',query=prod+' '+event,fallback_query=prod) for prod,event in ((product,s),(other,p if slot<2 else d))]
        if m['country'] in marketing_countries:out.append(dict(m,kind='marketing',query=product+' '+k,fallback_query=product+' '+d))
    return out
# Deliberately tiny A/B control: the identical locale, window and parser.
def probes(markets):
    out=[]
    for m in markets:
        if m['country'] not in {'US','DE','RU','BR'}:continue
        a,b,s,p,d,k=TERMS[m['lang']]
        for variant,q in [('simple',a+' '+s),('legacy',f'({a} OR {b}) ({s} OR {p})'),('single',a)]:out.append(dict(m,kind='query_probe',query=q,probe_variant=variant))
    return out
