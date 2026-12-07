import datetime as dt
import unittest

import intelligence
import priority_watch as p
import tracker
from coverage_plan import CORE_COUNTRIES, rotation, rotation_report, stable_key

STAMP = "2026-12-07T01:00:00+00:00"
GAZETTE_URL = "https://chihuahua.gob.mx/sites/default/atach2/periodico-oficial/periodicos/2026-12/PO97-2026.pdf"
TOC = """Sábado 05 de diciembre de 2026.             PERIÓDICO OFICIAL                                              5937
Gobierno del Estado de Chihuahua
-0-
CONVOCATORIA N° N26/2026 de Licitación Pública Nacional Presencial N° MC-C.A.A.C.S.-N26/2026, relativa
a la adquisición de motocicletas y cuatrimotos.
    Pág. 6048
-0-
CONVOCATORIA N° N25/2026 de Licitación Pública Nacional Presencial N° MC-C.A.A.C.S.-N25/2026, relativa
a la adquisición de uniformes.
    Pág. 6046
-0-
"""
EXPO = b'''<meta name="description" content="RUGGED RADIOS presents the DIRT EXPO powered by DRT MOTORSPORTS December 4-6, 2026 at WestWorld in Scottsdale, Arizona"><p>UTV and Off-road shows</p>'''

class PriorityCoverage(unittest.TestCase):
    def test_fixed_markets_and_complete_date_rotation(self):
        a = dt.datetime.fromisoformat(STAMP)
        plans = [tracker.feed_plan(False,a+dt.timedelta(days=i)) for i in range(4)]
        self.assertEqual(set(range(4)),{item[1]["primary"] for item in plans})
        daily = [{stable_key(x) for x in plan[0] if x.get("source_cadence")=="daily" and x["kind"]=="site"} for plan in plans]
        self.assertTrue(all(x==daily[0] for x in daily))
        self.assertTrue(CORE_COUNTRIES <= {x["country"] for x in plans[0][0] if x["kind"]=="policy_procurement"})
        groups=[{stable_key(x) for x in plan[0] if x.get("source_cadence")=="rotating"} for plan in plans]
        self.assertTrue(all(groups))
        self.assertEqual(sum(map(len,groups)),len(set.union(*groups)))
        for plan in plans:
            run={stable_key(x) for x in plan[0]}
            self.assertTrue(all(stable_key(x) not in run for x in plan[2]))

    def test_same_beijing_date_both_triggers_and_recovery(self):
        a = dt.datetime.fromisoformat(STAMP)
        self.assertEqual(rotation(a),rotation(a+dt.timedelta(hours=3)))
        missed=rotation(a+dt.timedelta(days=2),{"source_schedule":rotation(a)})
        self.assertEqual(missed["groups"],[rotation(a+dt.timedelta(days=2))["primary"],rotation(a+dt.timedelta(days=1))["primary"]])
        rp=rotation_report(missed,[dict(status='error',source_group=missed["groups"][1])],[])
        self.assertIn(missed["groups"][1],rp["pending"])

    def test_official_toc_and_no_unrelated_procurements(self):
        self.assertEqual(list(p.gazette_entries(TOC)),[("MC-C.A.A.C.S.-N26/2026",112,"2026-12-05T06:00:00+00:00")])
        self.assertEqual(p.page_facts("2 3 Cuatrimotos ATV 4X4, ANDO 2026 0 superior"),["3 × 4×4 ATV"])
        self.assertEqual(p.pdf_links(f'<a href="{GAZETTE_URL}">PDF</a><a href="https://example.com{GAZETTE_URL[24:]}">Other</a>', p.MEX),[GAZETTE_URL])

    def test_expo_dates_are_not_a_publication_date(self):
        result,=p.expo_entry(EXPO,STAMP)
        self.assertTrue(tracker.classify(result))
        intelligence.market_fields(result)
        self.assertEqual(result["market_countries"],["US"])
        self.assertEqual(result["activity_end"],"2026-12-06")
        self.assertIsNone(result["published"])
        forged=dict(result,url='https://example.com/')
        self.assertFalse(p.classify_verified(forged))
        self.assertEqual(p.expo_entry(EXPO,'2027-01-02T00:00:00+00:00'),[])

    def test_mexico_market_survives_enrichment(self):
        row=p.result("mx-gazette:N26/2026","Chihuahua: licitación ATV","墨西哥 ATV 招标",p.MEX_NAME,GAZETTE_URL,"MX","es","procurement",STAMP,pub="2026-12-05T06:00:00+00:00")
        self.assertTrue(tracker.classify(row))
        intelligence.enrich([row], offline=True)
        self.assertEqual(row["market_countries"],["MX"])
        self.assertEqual(row["event_published"],"2026-12-05T06:00:00+00:00")

    def test_next_edition_does_not_overwrite_previous(self):
        left,=p.expo_entry(EXPO,STAMP)
        right,=p.expo_entry(EXPO.replace(b"2026",b"2027"),"2027-12-07T01:00:00+00:00")
        self.assertEqual(len(tracker.merge([left],[right,right])),2)

    def test_repeated_bulletin_does_not_download_pdf_again(self):
        def fetch(url):
            if url==p.MEX:
                return f'<a href="{GAZETTE_URL}">PDF</a>'.encode(),p.MEX,"utf-8"
            return EXPO,p.DIRT,"utf-8"
        def no_pdf(url):
            raise AssertionError("same issue fetched twice")
        rows,logs,state=p.collect({"chihuahua_issues":[GAZETTE_URL]},fetch,STAMP,no_pdf)
        self.assertEqual([r["verified_notice"]["kind"] for r in rows],["expo"])
        self.assertEqual([l["status"] for l in logs],["empty","ok"])
        self.assertEqual(state["chihuahua_issues"],[GAZETTE_URL])
