"""Conservative scope bridge: named models and commercial events, never brand alone."""
import re
BRANDS={'Denago':r'\bdenago\b','Benda':r'\bbenda\b','Vanderhall':r'\bvanderhall\b','ASP Group':r'\basp group\b','J.Toledo':r'\bj\.?\s*toledo\b','Segway Powersports':r'\bsegway powersports\b','Arctic Cat':r'\barctic cat\b','Tao Motor':r'\btao motor\b','Troxus':r'\btroxus\b','AODES':r'\baodes\b','KAYO':r'\bkayo\b','LONCIN':r'\bloncin\b','TGB':r'\btgb\b','Linhai':r'\blinhai\b','Hisun':r'\bhisun\b','STELS':r'\bstels\b','Massimo':r'\bmassimo\b','YATORP':r'\byatorp\b','Suzuki':r'\bsuzuki\b','John Deere':r'\bjohn deere\b','Kubota':r'\bkubota\b'}
MODELS={'Denago':r'\branchhawk\b','Vanderhall':r'\bbrawley\b','ARGO':r'\bargo xtv\b','Segway':r'\b(?:super villain|fugleman|snarler)\b','CFMOTO':r'\b(?:cforce|uforce|zforce)\w*\b','Polaris':r'\b(?:rzr|ranger nordic|xpedition)\b','Kawasaki':r'\b(?:teryx|mule pro|krx 1000)\b','Honda':r'\b(?:pioneer 1000|talon 1000|fourtrax)\b','Yamaha':r'\b(?:grizzly 700|wolverine rmax|yfz450r|raptor 700)\b','Can-Am':r'\b(?:maverick x3|maverick r|outlander electric|defender hd)\b','LONCIN':r'\bxwolf\b','AODES':r'\bpathcross\b','Suzuki':r'\bkingquad\w*\b','John Deere':r'\bgator (?:xuv|hpx)\w*\b','Kubota':r'\brtv[- ]?(?:x|xg|520|900|1100)\w*\b'}
# Corporate brands with mixed product lines are not scope evidence by themselves.
CHANNEL=r'\b(?:dealer|dealership|distributor) network\b|\b(?:dealer|dealership|distributor)\w*[^.!?]{0,40}(?:surpass\w*|expand\w*|appoint\w*|open\w*|grow\w*)|\b(?:expand\w*|appoint\w*|open\w*)[^.!?]{0,30}(?:dealer|dealership|distributor)\w*'
EXPO=r'\b(?:eicma|sema|aimexpo|equip expo)\b'
MARKET=r'\b(?:MIC Q[1-4] report|Moto Canada.{0,30}annual report|powersports market report|powersports sales)\b'
NOISE=r'\b(?:motorcycle(?:s)?|scooter|snowmobile|pontoon|boat|watercraft|helmet|trailer|cycling|bicycle|handlebar|decal|apparel|venice blackjack)\b'

def hit(p,t):return bool(re.search(p,t,re.I))
def identify(title,host):
    host=host.lower().removeprefix('www.'); brands=[b for b,p in BRANDS.items() if hit(p,title)]; models=[b for b,p in MODELS.items() if hit(p,title)]
    cats=[];basis='';mixed=False
    if models: basis='named_vehicle_model'
    if hit(r'\bdenago powersports\b',title) and hit(CHANNEL,title) and not hit(NOISE,title):cats+=['Distribution'];basis='brand_channel_event'
    if hit(r'\bsegway powersports\b',title) and hit(EXPO,title) and hit(r'\b(?:svela|showcase\w*|present\w*|unveil\w*|reveal\w*|tecnologi\w*|comfort|hi-tech)\b',title) and not hit(NOISE,title):cats+=['Marketing','Product'];basis='brand_expo_event'
    if hit(r'\basp group\b',title) and hit(r'\bsegway powersports\b',title) and hit(r'oceněn|awards?|premi',title):cats+=['Marketing','Distribution'];basis='brand_partner_award'
    if hit(r'\bsegway\b',title) and hit(r'produ[cç][aã]o|production',title) and hit(r'quadricicl',title):cats+=['Company','Product'];basis='vehicle_production'
    if host=='acap.pt' and hit(r'mercado',title) and hit(r'quadricicl',title):cats+=['Market'];basis='mixed_vehicle_market_report';mixed=True
    if host=='powersportsbusiness.com' and hit(MARKET,title) and hit(r'report|sales',title):cats+=['Market'];basis='mixed_powersports_report';mixed=True
    if host in {'powersportsbusiness.com','atv.com'} and hit(EXPO,title) and hit(r'new powersports (?:section|pavilion)',title):cats+=['Marketing'];basis='mixed_industry_expo';mixed=True
    if models and hit(r'first (?:ride|drive)|test drive|review|premier essai',title) and not hit(NOISE,title):cats+=['Product','Technical'];basis='named_model_review'
    if models and hit(r'\b(?:adds?|welcoming|welcomes?|lineup|portfolio)\b',title) and hit(r'argo xtv',title):cats+=['Product','Company'];basis='named_model_portfolio'
    return {'brands':list(dict.fromkeys(brands+models)),'model':bool(models),'categories':list(dict.fromkeys(cats)),'basis':basis,'mixed':mixed}
