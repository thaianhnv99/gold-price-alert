import json
import unittest
from datetime import datetime
from pathlib import Path

import sources
from sources import VN_TZ, SourceError, fetch_snapshot

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def at(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=VN_TZ)


def fake_fetch(overrides: dict | None = None):
    routes = {
        sources.PNJ_URL: fixture("pnj.json"),
        sources.GIAVANG_URL: fixture("giavang_org.html"),
        sources.GIAVANG_BTMH_URL: fixture("giavang_org_btmh.html"),
        f"{sources.VNAPPMOB_API}/request_api_key?scope=gold": b'{"results": "k"}',
        f"{sources.VNAPPMOB_API}/v2/gold/sjc": fixture("vnappmob_sjc.json"),
        sources.GOLD_API_URL: fixture("gold_api.json"),
        sources.VCB_URL: fixture("vietcombank.xml"),
    }
    routes.update(overrides or {})

    def fetch(url, headers=None):
        value = routes[url]
        if isinstance(value, Exception):
            raise value
        return value

    return fetch


def prices(quotes):
    return {q.key: (q.buy, q.sell) for q in quotes}


class ParserTest(unittest.TestCase):
    def test_pnj_converts_thousand_per_chi_to_dong_per_luong(self):
        quotes = sources.parse_pnj(fixture("pnj.json"))
        self.assertEqual(prices(quotes), {
            "PNJ/mieng": (131_000_000, 136_000_000),
            "PNJ/nhan": (127_500_000, 133_700_000),
        })
        self.assertEqual(quotes[0].updated_at, datetime(2026, 11, 28, 15, 14, 40, tzinfo=VN_TZ))

    def test_giavang_org_reads_bar_and_ring_tables(self):
        quotes = sources.parse_giavang_org(fixture("giavang_org.html"))
        self.assertEqual(prices(quotes), {
            "SJC/mieng": (131_000_000, 136_000_000),
            "PNJ/mieng": (131_000_000, 136_000_000),
            "DOJI/mieng": (131_000_000, 136_000_000),
            "SJC/nhan": (130_800_000, 135_800_000),
            "PNJ/nhan": (127_500_000, 133_700_000),
            "DOJI/nhan": (129_500_000, 134_500_000),
            "BTMH/nhan": (129_500_000, 134_500_000),
        })
        self.assertEqual(quotes[0].updated_at, datetime(2026, 11, 29, 9, 20, 22, tzinfo=VN_TZ))

    def test_giavang_org_rejects_unknown_unit(self):
        raw = fixture("giavang_org.html").replace("x1000đ/lượng".encode(), "đ/chỉ".encode())
        with self.assertRaises(SourceError):
            sources.parse_giavang_org(raw)

    def test_giavang_org_skips_sjc_bar_row_for_btmh(self):
        """BTMH không bán vàng miếng SJC; dòng đó trên giavang.org bị bỏ qua."""
        keys = {q.key for q in sources.parse_giavang_org(fixture("giavang_org.html"))}
        self.assertNotIn("BTMH/mieng", keys)

    def test_btmh_page_reads_kim_gia_bao_bar(self):
        quotes = sources.parse_giavang_btmh(fixture("giavang_org_btmh.html"))
        self.assertEqual(prices(quotes), {"BTMH/mieng": (129_500_000, 134_500_000)})
        self.assertEqual(quotes[0].updated_at, datetime(2026, 11, 29, 14, 40, 4, tzinfo=VN_TZ))

    def test_vnappmob_reads_bar_and_ring(self):
        quotes = sources.parse_vnappmob(fixture("vnappmob_sjc.json"))
        self.assertEqual(prices(quotes), {
            "SJC/mieng": (131_000_000, 136_000_000),
            "SJC/nhan": (130_800_000, 135_800_000),
        })
        self.assertEqual(quotes[0].updated_at, datetime(2026, 11, 27, 15, 0, 8, tzinfo=VN_TZ))

    def test_vnappmob_empty_results(self):
        self.assertEqual(sources.parse_vnappmob(b'{"results": []}'), [])

    def test_implausible_price_is_rejected(self):
        data = json.loads(fixture("pnj.json"))
        data["data"][0]["giaban"] = 136  # sai đơn vị
        with self.assertRaises(SourceError):
            sources.parse_pnj(json.dumps(data).encode())

    def test_world_sources(self):
        price, stamp = sources.parse_gold_api(fixture("gold_api.json"))
        self.assertEqual(price, 3650.0)
        self.assertEqual(stamp.isoformat(), "2026-11-29T02:21:57+00:00")
        self.assertEqual(sources.parse_vietcombank_usd(fixture("vietcombank.xml")), 26030.0)


class FetchSnapshotTest(unittest.TestCase):
    def test_brand_source_wins_and_stale_fallback_is_skipped(self):
        snap = fetch_snapshot(fake_fetch(), now=at("2026-11-29 10:00"))
        self.assertEqual(list(snap.quotes), sources.KEYS)
        self.assertEqual(snap.quotes["PNJ/nhan"].source, "PNJ")
        self.assertEqual(snap.quotes["SJC/mieng"].source, "giavang.org")
        self.assertEqual(snap.quotes["DOJI/nhan"].source, "giavang.org")
        self.assertEqual(snap.quotes["BTMH/mieng"].buy, 129_500_000)
        self.assertIn("dữ liệu cũ", snap.errors["vnappmob"])
        self.assertEqual(snap.world.vnd_per_luong, 114_548_000)
        self.assertEqual(snap.premium(), 136_000_000 - 114_548_000)

    def test_no_note_when_aggregator_matches_pnj(self):
        self.assertEqual(fetch_snapshot(fake_fetch(), now=at("2026-11-29 10:00")).notes, [])

    def test_note_when_aggregator_lags_behind_pnj(self):
        lagging = fixture("giavang_org.html").replace(b"133.700", b"133.200")
        snap = fetch_snapshot(fake_fetch({sources.GIAVANG_URL: lagging}), now=at("2026-11-29 10:00"))
        self.assertEqual(len(snap.notes), 1)
        self.assertIn("nhẫn 9999 PNJ bán 133.200.000 thay vì 133.700.000", snap.notes[0])
        self.assertEqual(snap.quotes["PNJ/nhan"].sell, 133_700_000)  # vẫn dùng giá gốc của PNJ

    def test_falls_back_to_vnappmob_when_aggregator_fails(self):
        snap = fetch_snapshot(fake_fetch({sources.GIAVANG_URL: TimeoutError("timed out")}),
                              now=at("2026-11-27 16:00"))
        self.assertEqual(snap.quotes["SJC/mieng"].source, "vnappmob")
        self.assertNotIn("DOJI/mieng", snap.quotes)
        self.assertIn("TimeoutError", snap.errors["giavang.org"])

    def test_everything_down(self):
        down = OSError("network down")
        snap = fetch_snapshot(lambda url, headers=None: (_ for _ in ()).throw(down), now=at("2026-11-29 10:00"))
        self.assertEqual(snap.quotes, {})
        self.assertIsNone(snap.world)
        self.assertEqual(set(snap.errors), {"PNJ", "giavang.org", "giavang.org (Bảo Tín Mạnh Hải)", "vnappmob", "gold-api.com"})

    def test_missing_exchange_rate_drops_world_only(self):
        snap = fetch_snapshot(fake_fetch({sources.VCB_URL: OSError("503")}), now=at("2026-11-29 10:00"))
        self.assertIsNone(snap.world)
        self.assertIn("Vietcombank", snap.errors)
        self.assertIn("SJC/mieng", snap.quotes)


if __name__ == "__main__":
    unittest.main()
