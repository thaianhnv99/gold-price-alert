import json
import unittest
from datetime import datetime, timedelta

from policy import Config, decide, demo_state, parse_limits
from sources import KEYS, VN_TZ, Quote, Snapshot, World

BASE = {
    "SJC/mieng": (131_000_000, 136_000_000),
    "SJC/nhan": (130_800_000, 135_800_000),
    "PNJ/mieng": (131_000_000, 136_000_000),
    "PNJ/nhan": (127_500_000, 133_700_000),
    "DOJI/mieng": (131_000_000, 136_000_000),
    "DOJI/nhan": (129_500_000, 134_500_000),
    "BTMH/mieng": (129_500_000, 134_500_000),
    "BTMH/nhan": (129_500_000, 134_500_000),
}


def at(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=VN_TZ)


def snap(when: str, shift: int = 0, drop: tuple[str, ...] = (), world: bool = True, **overrides) -> Snapshot:
    now = at(when)
    quotes = {}
    for key in KEYS:
        if key in drop:
            continue
        buy, sell = overrides.get(key.replace("/", "_"), BASE[key])
        quotes[key] = Quote(key, buy + shift, sell + shift, "test", now)
    return Snapshot(now, quotes, World(3650.0, 26030.0, now) if world else None, {})


def kinds(decision):
    return [m.kind for m in decision.messages]


class RunSequence:
    """Feed snapshots through decide() the way the cron job would."""

    def __init__(self, cfg: Config = Config()):
        self.cfg, self.state = cfg, {}

    def __call__(self, s: Snapshot):
        d = decide(s, self.state, self.cfg)
        self.state = d.state
        return d


class ChangeAlertTest(unittest.TestCase):
    def test_first_run_starts_tracking(self):
        d = RunSequence()(snap("2026-11-30 09:00"))
        self.assertEqual(kinds(d), ["start"])
        self.assertEqual(d.state["baseline"]["quotes"]["SJC/mieng"], [131_000_000, 136_000_000])

    def test_small_moves_accumulate_against_last_alert(self):
        run = RunSequence()
        run(snap("2026-11-30 09:00"))
        self.assertEqual(kinds(run(snap("2026-11-30 09:15", shift=300_000))), [])
        d = run(snap("2026-11-30 09:30", shift=500_000))
        self.assertEqual(kinds(d), ["change"])
        first_line = d.messages[0].text.splitlines()[0]
        self.assertEqual(first_line, "📈 <b>Vàng miếng SJC bán 136.500.000, tăng 500.000</b>")
        self.assertIn("SJC    131.500.000  136.500.000 ▲\n          +500.000     +500.000", d.messages[0].text)
        self.assertIn("so với lần báo lúc 09:00", d.messages[0].text)
        self.assertEqual(kinds(run(snap("2026-11-30 09:45", shift=800_000))), [])

    def test_drop_is_reported_down(self):
        run = RunSequence()
        run(snap("2026-11-30 09:00"))
        d = run(snap("2026-11-30 09:15", shift=-500_000))
        self.assertIn("📉", d.messages[0].text)
        self.assertIn("SJC    130.500.000  135.500.000 ▼\n          -500.000     -500.000", d.messages[0].text)

    def test_any_gold_type_triggers_change_alert(self):
        run = RunSequence()
        run(snap("2026-11-30 09:00"))
        self.assertEqual(kinds(run(snap("2026-11-30 09:15", PNJ_nhan=(127_500_000, 134_100_000),
                                        DOJI_nhan=(129_100_000, 134_500_000)))), [])
        d = run(snap("2026-11-30 09:30", PNJ_nhan=(127_500_000, 134_200_000),
                     DOJI_nhan=(129_100_000, 134_500_000)))
        self.assertEqual(kinds(d), ["change"])
        self.assertEqual(d.messages[0].text.splitlines()[0], "📈 <b>Nhẫn 9999 PNJ bán 134.200.000, tăng 500.000</b>")
        # Giá khác lệch chưa đủ ngưỡng vẫn hiện mức thay đổi so với lần báo trước.
        self.assertIn("DOJI   129.100.000  134.500.000 ▼\n" + " " * 10 + "-400.000", d.messages[0].text)
        self.assertEqual(kinds(run(snap("2026-11-30 09:45", PNJ_nhan=(127_500_000, 134_200_000),
                                        DOJI_nhan=(129_100_000, 134_500_000)))), [])

    def test_sjc_bar_leads_when_several_types_move(self):
        run = RunSequence()
        run(snap("2026-11-30 09:00"))
        d = run(snap("2026-11-30 09:15", BTMH_mieng=(128_500_000, 133_500_000), SJC_mieng=(131_000_000, 136_600_000)))
        lines = d.messages[0].text.splitlines()
        self.assertEqual(lines[0], "📈 <b>Vàng miếng SJC bán 136.600.000, tăng 600.000</b>")
        self.assertEqual(lines[1], "Cũng đổi từ 500.000 đồng: vàng miếng 9999 Bảo Tín Mạnh Hải")

    def test_buy_only_move_leads_with_buy_price(self):
        run = RunSequence()
        run(snap("2026-11-30 09:00"))
        d = run(snap("2026-11-30 09:15", SJC_mieng=(130_500_000, 136_000_000)))
        self.assertEqual(d.messages[0].text.splitlines()[0],
                         "📉 <b>Vàng miếng SJC mua 130.500.000, giảm 500.000</b>")

    def test_manual_run_without_change_gets_a_short_reply(self):
        run = RunSequence()
        run(snap("2026-11-30 09:00"))
        d = decide(snap("2026-11-30 09:15", shift=100_000), run.state, run.cfg, manual=True)
        self.assertEqual(kinds(d), ["quiet"])
        self.assertIn("Chưa có thay đổi cần báo", d.messages[0].text)
        self.assertIn("Vàng miếng SJC bán 136.100.000, tăng 100.000 so với lần báo lúc 09:00", d.messages[0].text)
        d = decide(snap("2026-11-30 09:15", DOJI_nhan=(129_350_000, 134_500_000)), run.state, run.cfg, manual=True)
        self.assertIn("Nhẫn 9999 DOJI mua 129.350.000, giảm 150.000 so với lần báo lúc 09:00. Đây là giá lệch nhiều nhất",
                      d.messages[0].text)

    def test_scheduled_run_without_change_stays_silent(self):
        run = RunSequence()
        run(snap("2026-11-30 09:00"))
        self.assertEqual(kinds(decide(snap("2026-11-30 09:15"), run.state, run.cfg)), [])

    def test_manual_run_with_change_sends_only_the_alert(self):
        run = RunSequence()
        run(snap("2026-11-30 09:00"))
        d = decide(snap("2026-11-30 09:15", shift=500_000), run.state, run.cfg, manual=True)
        self.assertEqual(kinds(d), ["change"])

    def test_threshold_is_configurable(self):
        run = RunSequence(Config(change_threshold=1_000_000))
        run(snap("2026-11-30 09:00"))
        self.assertEqual(kinds(run(snap("2026-11-30 09:15", shift=500_000))), [])

    def test_old_state_format_is_ignored(self):
        d = decide(snap("2026-11-30 09:00"), {"buy": 1, "sell": 2}, Config())
        self.assertEqual(kinds(d), ["start"])


def with_limits(text: str) -> Config:
    return Config(limits=parse_limits(text))


class PriceLimitTest(unittest.TestCase):
    def test_upper_limit_fires_once_per_crossing(self):
        run = RunSequence(with_limits("SJC miếng bán >= 136.500.000"))
        run(snap("2026-11-30 09:00"))
        d = run(snap("2026-11-30 09:15", SJC_mieng=(131_000_000, 136_500_000)))
        self.assertEqual(kinds(d), ["change"])
        self.assertIn("Vàng miếng SJC bán 136.500.000, đã lên tới ngưỡng 136.500.000", d.messages[0].text)
        self.assertEqual(kinds(run(snap("2026-11-30 09:30", SJC_mieng=(131_000_000, 136_500_000)))), [])
        run(snap("2026-11-30 09:45"))
        d = run(snap("2026-11-30 10:00", SJC_mieng=(131_000_000, 136_600_000)))
        self.assertIn("đã lên tới ngưỡng 136.500.000", d.messages[0].text)

    def test_lower_limit(self):
        run = RunSequence(with_limits("SJC miếng bán <= 135.000.000"))
        run(snap("2026-11-30 09:00"))
        d = run(snap("2026-11-30 09:15", SJC_mieng=(130_000_000, 135_000_000)))
        self.assertIn("đã xuống tới ngưỡng 135.000.000", d.messages[0].text)

    def test_ring_and_buy_price_limits(self):
        run = RunSequence(with_limits("SJC nhẫn mua <= 130.000.000\nPNJ nhẫn bán >= 134.000.000"))
        run(snap("2026-11-30 09:00"))
        d = run(snap("2026-11-30 09:15", SJC_nhan=(130_000_000, 135_000_000)))
        self.assertEqual(kinds(d), ["change"])
        text = d.messages[0].text
        self.assertTrue(text.startswith("🚨 <b>Nhẫn 9999 SJC mua 130.000.000, đã xuống tới ngưỡng 130.000.000</b>"))
        self.assertNotIn("📈", text)  # vàng miếng SJC không đổi
        d = run(snap("2026-11-30 09:30", SJC_nhan=(130_000_000, 135_000_000), PNJ_nhan=(127_800_000, 134_000_000)))
        self.assertIn("Nhẫn 9999 PNJ bán 134.000.000, đã lên tới ngưỡng 134.000.000", d.messages[0].text)
        self.assertNotIn("Nhẫn 9999 SJC mua 130.000.000, đã xuống", d.messages[0].text)

    def test_already_beyond_limit_on_first_run(self):
        d = RunSequence(with_limits("SJC miếng bán >= 130.000.000"))(snap("2026-11-30 09:00"))
        self.assertEqual(kinds(d), ["start"])
        self.assertIn("đã lên tới ngưỡng 130.000.000", d.messages[0].text)

    def test_removed_limits_are_forgotten(self):
        run = RunSequence(with_limits("SJC miếng bán >= 130.000.000"))
        run(snap("2026-11-30 09:00"))
        run.cfg = with_limits("DOJI miếng mua <= 120.000.000")
        d = run(snap("2026-11-30 09:15"))
        self.assertEqual(list(d.state["limits"]), ["DOJI/mieng buy <= 120000000"])


class ParseLimitsTest(unittest.TestCase):
    def test_accepts_vietnamese_or_plain_ascii(self):
        limits = parse_limits("SJC miếng bán >= 140.000.000; sjc nhan mua < 128000000\n  PNJ Nhẫn BÁN > 135,000,000 ")
        self.assertEqual([lim.id for lim in limits], [
            "SJC/mieng sell >= 140000000",
            "SJC/nhan buy <= 128000000",
            "PNJ/nhan sell >= 135000000",
        ])

    def test_btmh_bar(self):
        self.assertEqual(parse_limits("BTMH miếng bán >= 135.000.000")[0].key, "BTMH/mieng")

    def test_empty_means_no_limits(self):
        self.assertEqual(parse_limits(""), ())

    def test_rejects_unknown_rule(self):
        with self.assertRaises(ValueError):
            parse_limits("SJC bạc bán >= 140.000.000")

    def test_rejects_price_not_in_dong(self):
        with self.assertRaises(ValueError):
            parse_limits("SJC miếng bán >= 140")


class DailySummaryTest(unittest.TestCase):
    def test_summary_once_after_18h_with_day_range(self):
        run = RunSequence()
        run(snap("2026-11-30 09:00"))
        run(snap("2026-11-30 11:00", shift=600_000))
        self.assertNotIn("summary", kinds(run(snap("2026-11-30 17:45", shift=100_000))))
        d = run(snap("2026-11-30 18:00", shift=100_000))
        self.assertEqual(kinds(d), ["summary"])
        text = d.messages[0].text
        self.assertIn("Tổng kết giá vàng thứ Hai 30/11/2026", text)
        self.assertIn("Vàng miếng SJC bán 136.100.000, tăng 100.000 so với đầu ngày", text)
        self.assertIn("SJC    131.100.000  136.100.000 ▲\n          +100.000     +100.000", text)
        self.assertIn("cao nhất 136.600.000, thấp nhất 136.000.000", text)
        self.assertIn("Hôm nay có 2 lần báo giá", text)  # 11:00 (+600k) và 17:45 (-500k so với 11:00)
        self.assertEqual(kinds(run(snap("2026-11-30 18:15", shift=100_000))), [])

    def test_new_day_resets_stats(self):
        run = RunSequence()
        run(snap("2026-11-30 09:00"))
        run(snap("2026-11-30 18:00"))
        d = run(snap("2026-12-01 09:00"))
        self.assertEqual(d.state["day"]["date"], "2026-12-01")
        self.assertFalse(d.state["day"]["summary_sent"])
        self.assertEqual(d.state["day"]["alerts"], 0)


class MorningBoardTest(unittest.TestCase):
    def test_board_once_at_first_run_from_9h(self):
        run = RunSequence()
        run(snap("2026-11-30 09:00"))
        run(snap("2026-11-30 18:00", shift=100_000))
        self.assertEqual(kinds(run(snap("2026-12-01 08:45", shift=100_000))), [])
        d = run(snap("2026-12-01 09:00", shift=100_000))
        self.assertEqual(kinds(d), ["morning"])
        lines = d.messages[0].text.splitlines()
        self.assertEqual(lines[:3], ["☀️ <b>Giá vàng đầu ngày thứ Ba 01/12</b>",
                                     "Vàng miếng SJC bán 136.100.000, tăng 100.000",
                                     "Lúc 09:00, so với lần báo lúc 09:00 thứ Hai 30/11"])
        self.assertIn("SJC    131.100.000  136.100.000 ▲", d.messages[0].text)
        self.assertEqual(d.state["baseline"]["quotes"]["SJC/mieng"], [131_100_000, 136_100_000])
        self.assertEqual(d.state["day"]["alerts"], 0)
        self.assertEqual(kinds(run(snap("2026-12-01 09:15", shift=100_000))), [])

    def test_big_move_in_the_morning_is_one_message(self):
        run = RunSequence(with_limits("SJC miếng bán >= 136.500.000"))
        run(snap("2026-11-30 09:00"))
        d = run(snap("2026-12-01 09:00", shift=500_000))
        self.assertEqual(kinds(d), ["morning"])
        self.assertTrue(d.messages[0].text.startswith("🚨 <b>Vàng miếng SJC bán 136.500.000, đã lên tới ngưỡng"))
        self.assertIn("Vàng miếng SJC bán 136.500.000, tăng 500.000", d.messages[0].text)
        self.assertEqual(d.state["day"]["alerts"], 1)
        self.assertEqual(kinds(run(snap("2026-12-01 09:15", shift=500_000))), [])

    def test_late_start_still_gets_the_board_but_not_after_18h(self):
        run = RunSequence()
        run(snap("2026-11-30 09:00"))
        self.assertEqual(kinds(run(snap("2026-12-01 11:30"))), ["morning"])
        self.assertEqual(kinds(run(snap("2026-12-02 18:00"))), ["summary"])

    def test_no_board_without_prices(self):
        run = RunSequence()
        run(snap("2026-11-30 09:00"))
        self.assertEqual(kinds(run(Snapshot(at("2026-12-01 09:00"), {}, None, {}))), [])
        self.assertEqual(kinds(run(snap("2026-12-01 09:15"))), ["morning"])


class DemoStateTest(unittest.TestCase):
    def test_always_yields_one_change_alert_and_leaves_state_alone(self):
        run = RunSequence()
        run(snap("2026-11-30 09:00"))
        real = json.dumps(run.state, sort_keys=True)
        for when in ("2026-11-30 09:15", "2026-12-01 09:00", "2026-11-30 18:30"):
            s = snap(when)
            self.assertEqual(kinds(decide(s, demo_state(s, run.state, run.cfg), run.cfg)), ["change"], when)
        self.assertEqual(json.dumps(run.state, sort_keys=True), real)

    def test_falls_back_to_first_available_type(self):
        s = snap("2026-11-30 09:15", drop=("SJC/mieng",))
        d = decide(s, demo_state(s, {}, Config()), Config())
        self.assertEqual(d.messages[0].text.splitlines()[0], "📈 <b>Nhẫn 9999 SJC bán 135.800.000, tăng 500.000</b>")

    def test_no_prices_means_no_alert(self):
        s = Snapshot(at("2026-11-30 09:15"), {}, None, {})
        self.assertEqual(kinds(decide(s, demo_state(s, {}, Config()), Config())), [])


class MissingDataTest(unittest.TestCase):
    def test_warn_after_two_misses_then_recover(self):
        run = RunSequence()
        run(snap("2026-11-30 09:00"))
        self.assertEqual(kinds(run(snap("2026-11-30 09:15", drop=("DOJI/nhan",), world=False))), [])
        d = run(snap("2026-11-30 09:30", drop=("DOJI/nhan",), world=False))
        self.assertEqual(kinds(d), ["missing"])
        self.assertIn("Không lấy được nhẫn 9999 DOJI, giá thế giới", d.messages[0].text)
        self.assertEqual(kinds(run(snap("2026-11-30 09:45", drop=("DOJI/nhan",), world=False))), [])
        d = run(snap("2026-11-30 10:00"))
        self.assertEqual(kinds(d), ["recovered"])

    def test_no_prices_at_all_does_not_crash(self):
        empty = Snapshot(at("2026-11-30 09:00"), {}, None, {"PNJ": "HTTP Error 503"})
        run = RunSequence()
        self.assertEqual(kinds(run(empty)), [])
        d = run(Snapshot(at("2026-11-30 09:15"), {}, None, {"PNJ": "HTTP Error 503"}))
        self.assertEqual(kinds(d), ["missing"])
        self.assertIn("HTTP Error 503", d.messages[0].text)
        self.assertNotIn("summary", kinds(run(Snapshot(at("2026-11-30 18:00"), {}, None, {}))))


class KeepaliveTest(unittest.TestCase):
    def test_reminds_weekly_after_50_idle_days(self):
        commit = at("2026-10-01 09:00")
        run = RunSequence(Config(last_commit_at=commit))
        self.assertNotIn("keepalive", kinds(run(snap("2026-11-15 09:00"))))
        self.assertIn("keepalive", kinds(run(snap("2026-11-25 09:00"))))
        self.assertNotIn("keepalive", kinds(run(snap("2026-11-26 09:00"))))
        self.assertIn("keepalive", kinds(run(snap("2026-12-02 09:00"))))


if __name__ == "__main__":
    unittest.main()
