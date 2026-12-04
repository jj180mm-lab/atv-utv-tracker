import copy
import unittest
from market_updates import collection_health,evidence_market,group_and_repair
from tracker import event_dedupe

def row(title, url='https://publisher.invalid/story', market=None, **extra):
    result={'id':title,'title':title,'lang':'en','url':url,'source':'Test','score':72,
            'published':'2026-12-03T21:00:00+00:00','first_seen':'2026-12-04T06:40:00+00:00',
            'market_countries':market or [],'categories':['Product'],'companies':['BRP']}
    return {**result,**extra}

class MarketQuality(unittest.TestCase):
    def test_priority_location(self):
        cases={'RU':'Новая акция на квадроциклы в Краснодаре','DE':'Berlin ATV dealership launches demo event',
               'PL':'Lubliniec: OSP otrzymała quad ratowniczy Polaris','FR':'ATV test drive event à Lyon',
               'CA':'UTV showroom test drive in Quebec','MX':'Segway hace debut en Baja 1000 con UTV',
               'US':'Massimo reveals Warrior at SEMA','BR':'Segway inicia produção de quadriciclos em Manaus'}
        for c,t in cases.items():
            with self.subTest(country=c):
                r=row(t); evidence_market(r); self.assertEqual(r['market_countries'],[c])
    def test_local_channel_not_country_of_publisher(self):
        for title, url in [('CFMOTO global launch at EICMA','https://cfmoto.de/news/global-launch-at-eicma'),
                           ('New ATV launch','https://unknown.mx/news/quad'),
                           ('New ATV launch','https://news.google.com/item?q=MX')]:
            r=row(title,url,editions=['MX'],source_country='MX'); evidence_market(r);self.assertEqual(r['market_countries'],[])
        r=row('Actu essai du nouveau quad','https://www.cf-moto.fr/quad-ssv-utv/essai/local');evidence_market(r)
        self.assertEqual(r['market_countries'],['FR'])
    def test_repair_bundles_but_keeps_sources(self):
        a=row('BRP Earnings Call Highlights Growth Despite Tariff Pressure')
        b=row('BRP (DOO) Q3 2027 Earnings Call Transcript','https://media.invalid/brp')
        c=row('BRP Q3 2028 premium ATV launch','https://launch.invalid/brp')
        grouped=group_and_repair([a,b,c])
        self.assertEqual(len(grouped),2)
        self.assertEqual(grouped[0]['id'],'brp-fy2027-q3')
        self.assertIn('investors.brp.com',grouped[0]['url'])
        self.assertEqual(len(grouped[0]['related_sources']),2)
        again=group_and_repair(copy.deepcopy(grouped))
        self.assertEqual(again[0]['grouped_from_ids'],grouped[0]['grouped_from_ids'])
        self.assertEqual(len(again[0]['related_sources']),2)
    def test_offer_scope_and_new_terms(self):
        a=row('Special holiday price for ATV 1000','https://dealer.invalid/january',['RU'],categories=['Pricing'],id='a')
        b=row('Special holiday price for ATV 1000','https://dealer.invalid/february',['RU'],categories=['Pricing'],id='b')
        c=row('Special holiday price for ATV 1000','https://dealer.invalid/mexico',['MX'],id='c')
        self.assertEqual(len(event_dedupe([a,b,c])),3)
    def test_failed_collection_preserves_success_stamp(self):
        stamp='2026-12-04T12:41:00+00:00'; old='2026-12-04T06:51:19+00:00'
        self.assertEqual(collection_health([{'status':'error'}], {'mode':'live','updated':old},stamp)['last_success_at'],old)
        self.assertEqual(collection_health([{'status':'error'}], {},stamp)['status'],'failed')
        self.assertEqual(collection_health([{'status':'empty'},{'status':'error'}], {},stamp)['status'],'partial')

if __name__=='__main__':unittest.main()
