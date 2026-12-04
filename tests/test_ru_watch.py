import unittest
import ru_watch as watch

NEWS = (
    ("dealer", "CFMOTO", "news", "https://awm-trade.ru/category/news/news-from-dealers/", r"/news/news-from-dealers/[^/]+"),
    ("overlap", "CFMOTO", "news", "https://awm-trade.ru/news/", r"/news/news-from-dealers/[^/]+"),
)
OFFER = ("offer", "AODES", "offer", "https://aodes-mdv.ru/promo", "")
RIDING = "/news/news-from-dealers/kvadroputeshestvie-atvarmor/"
FIRST = "/news/news-from-dealers/kvadrocikly-2026/"
def news(*urls):
    return "".join(f'<a href="{x}"><h2>Поездка ATVARMOR CLUB</h2></a>' for x in urls)
def offer(price="1 195 000", date="31 января 2027", footer="000"):
    return f"<main><h1>Квадроциклы Pathcross</h1><div>Цена {price} ₽</div><p>Только до {date} года</p></main><footer>{footer} ₽</footer>"
def getter(html):
    def get(url):
        if isinstance(html, Exception): raise html
        return html.encode(), url, "utf-8"
    return get

class WatchTests(unittest.TestCase):
    def test_first_baseline_has_links_no_alert(self):
        out = watch.run({}, getter(news(RIDING)), NEWS)
        self.assertEqual(out["changes"], [])
        self.assertEqual(out["sources"][0]["status"], "baseline")
        self.assertTrue(out["sources"][0]["sample_links"][0]["url"].endswith(RIDING))

    def test_new_dealer_link_not_double_reported(self):
        base = watch.run({}, getter(news(FIRST)), NEWS)
        new = watch.run(base, getter(news(RIDING,FIRST)), NEWS)
        self.assertEqual(len(new["changes"]), 1)
        self.assertEqual(new["changes"][0]["kind"], "article_detected")
        self.assertEqual(watch.run(new, getter(news(RIDING,FIRST)), NEWS)["changes"], [])
        self.assertEqual(len(watch.run(new, getter(news(RIDING,FIRST)), NEWS)["history"]), 1)

    def test_fails_closed_on_access_or_layout(self):
        base = watch.run({}, getter(news(FIRST)), NEWS)
        for payload in (TimeoutError("timeout"), "<html>200 OK but unsupported layout</html>"):
            r = watch.run(base, getter(payload), NEWS)
            self.assertEqual(r["sources"][0]["status"], "unavailable")
            self.assertEqual(r["state"], base["state"])
            self.assertEqual(r["changes"], [])

    def test_detect_price_and_deadline_changes(self):
        b = watch.run({},getter(offer()),[OFFER])
        same = watch.run(b,getter(offer(footer="7777")),[OFFER])
        self.assertEqual(same["sources"][0]["status"],"no_change")
        out = watch.run(same,getter(offer("1 295 000","1 февраля 2027")),[OFFER])
        new = out["changes"][0]
        self.assertEqual(new["kind"],"offer_changed")
        self.assertEqual(new["before"]["prices"],["1195000₽"])
        self.assertEqual(new["after"]["prices"],["1295000₽"])
        self.assertEqual(new["after"]["dates"],["1 февраля 2027"])

    def test_aodes_ignores_snowmobile_and_offdomain(self):
        spec = [watch.SOURCES[2]]
        body = '<a href="/news/sale/55-aodes">Квадроциклы</a><a href="/news/sale/56-snow">Снегоход</a><a href="https://example.org/news/sale/55-aodes">ATV</a>'
        out = watch.run({},getter(body),spec)
        self.assertEqual(len(out["sources"][0]["sample_links"]),1)
        self.assertTrue(out["sources"][0]["sample_links"][0]["url"].endswith("/55-aodes"))

    def test_promo_scopes_content_and_accepts_document_title(self):
        spec = [watch.SOURCES[-1]]
        body = '<title>Розыгрыш LONCIN ATV</title><div class="article__main">Акция по 28 декабря 2026 года</div><div>Другая акция 16000 ₽</div>'
        out = watch.run({},getter(body),spec)
        self.assertEqual(out["sources"][0]["status"], "baseline")
        self.assertEqual(out["sources"][0]["offer"]["dates"], ["28 декабря 2026"])
        self.assertEqual(out["sources"][0]["offer"]["prices"], [])
        missing = watch.run(out,getter(body.replace("article__main", "changed")),spec)
        self.assertEqual(missing["sources"][0]["status"], "unavailable")

    def test_queries_are_scoped(self):
        keys = {x["domain"] for x in watch.scoped_queries()}
        self.assertIn("publication.pravo.gov.ru", keys)
        self.assertIn("aodesf7.ru", keys)
        self.assertTrue(all(x["query"].startswith("site:") and x["country"] == "RU" for x in watch.scoped_queries()))

if __name__ == "__main__":
    unittest.main()
