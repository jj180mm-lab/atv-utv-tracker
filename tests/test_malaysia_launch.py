import datetime as dt
import unittest

import market_updates as m
import tracker

TITLE = 'Mforce Launches QJMotor SRT800RX, SRT450RX & Three CFMoto ATVs'
REPORT_DAY = '2026-12-15T08:00:00+00:00'


class MalaysiaLaunch(unittest.TestCase):
    def test_sources_are_daily_not_rotating(self):
        for day in range(15,19):
            tasks = tracker.scheduled_feeds(at=dt.datetime(2026,12,day,tzinfo=dt.timezone.utc))
            my = [x for x in tasks if x.get('kind') == 'my_launch_watch']
            self.assertEqual({x['domain'] for x in my},{'mforce.my','news.imotorbike.com','paultan.org'})
            self.assertTrue(all(x['country']=='MY' and x['source_cadence']=='daily' for x in my))

    def test_competitor_launch_and_noise(self):
        def item(title):
            return dict(title=title, source='iMotorbike',source_domain='news.imotorbike.com',
                        url=m.MY_RELEASE_MEDIA, published=REPORT_DAY,lang='en',regions=[],editions=['MY'])
        self.assertTrue(tracker.classify(item(TITLE)))
        self.assertTrue(tracker.classify(item('Mforce Lancar QJMotor SRT800RX, SRT450RX dan Tiga ATV CFMoto di Malaysia')))
        self.assertFalse(tracker.classify(item('Mforce launches CFMOTO 450MT motorcycle in Malaysia')))
        self.assertFalse(tracker.classify(item('Golf R Mk8.5 launched in Malaysia')))

    def test_verified_backfill_is_labeled_and_unique(self):
        original=dict(id='rss-test',title=TITLE,url='https://news.google.com/rss/articles/example',
                      source_domain='news.imotorbike.com',published=REPORT_DAY)
        unrelated=dict(id='car',title='Golf R Mk8.5 launched in Malaysia',url='https://paultan.org/cars',source_domain='paultan.org',published=REPORT_DAY)
        rows=[original, unrelated]
        m.add_verified_market_notes(rows)
        m.add_verified_market_notes(rows)
        values=[item for item in rows if item['id']==m.MY_RELEASE_ID]
        self.assertEqual(len(values),1)
        value=values[0]
        self.assertEqual(value['market_countries'],['MY'])
        self.assertEqual(value['companies'],['CFMOTO'])
        self.assertEqual(value['grouped_from_ids'],['rss-test'])
        self.assertEqual(value['scope_basis'],'verified_editorial_reference')
        self.assertIn(unrelated,rows)
