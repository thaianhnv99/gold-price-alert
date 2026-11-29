import unittest
from datetime import datetime

import gold
import message
from policy import Config, parse_limits
from sources import VN_TZ, Quote, Snapshot, World

NOW = datetime(2026, 11, 30, 10, 7, tzinfo=VN_TZ)


def sample() -> Snapshot:
    return Snapshot(
        NOW,
        {"SJC/mieng": Quote("SJC/mieng", 131_500_000, 136_500_000, "giavang.org", NOW)},
        World(3650.0, 26030.0, NOW),
        {"vnappmob": "dữ liệu <cũ>"},
    )


class FormatTest(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(message.money(136_000_000), "136.000.000")
        self.assertEqual(message.signed(-300_000), "-300.000")
        self.assertEqual(message.signed(0), "0")
        self.assertEqual(message.percent(500_000, 135_500_000), "+0,37%")
        self.assertEqual(message.usd(3650.0), "3.650,0")
        self.assertEqual(message.when(NOW), "10:07 T2 30/11/2026")


class RenderTest(unittest.TestCase):
    def test_test_message_has_all_required_fields(self):
        text = message.render_test(sample(), Config(limits=parse_limits("SJC miếng bán >= 140.000.000")))
        for part in [
            "SJC · Vàng miếng SJC",
            "Mua: 131.500.000",
            "Bán: 136.500.000",
            "Chênh mua–bán: 5.000.000",
            "Đơn vị: đồng/lượng",
            "10:07 T2 30/11/2026",
            "3.650,0 USD/ounce",
            "Quy đổi: 114.548.000 đ/lượng",
            "SJC bán ra cao hơn thế giới: +21.952.000",
            "Ngưỡng giá: SJC · Vàng miếng SJC bán ≥ 140.000.000",
            "Báo khi SJC miếng đổi từ 200.000đ",
            "giavang.org lấy lúc 10:07 30/11",
        ]:
            self.assertIn(part, text)

    def test_source_errors_are_html_escaped(self):
        text = message.render_test(sample(), Config())
        self.assertIn("dữ liệu &lt;cũ&gt;", text)
        self.assertNotIn("<cũ>", text)

    def test_freshness_notes_are_shown(self):
        snap = sample()
        snap.notes = ["giavang.org đang lệch với bảng giá PNJ"]
        self.assertIn("⚠️ giavang.org đang lệch với bảng giá PNJ", message.render_test(snap, Config()))

    def test_status_line_for_logs_has_no_user_limits(self):
        line = message.status_line(sample())
        self.assertIn("giá 1/6", line)
        self.assertIn("vnappmob: dữ liệu <cũ>", line)
        self.assertNotIn("140.000.000", line)

    def test_missing_world_is_stated(self):
        snap = sample()
        snap.world = None
        self.assertIn("không lấy được lần này", message.render_test(snap, Config()))


class ConfigTest(unittest.TestCase):
    def test_defaults_when_blank(self):
        cfg = gold.load_config({"PRICE_ALERTS": "", "CHANGE_THRESHOLD": ""})
        self.assertEqual(cfg.limits, ())
        self.assertEqual(cfg.change_threshold, 200_000)
        self.assertEqual(cfg.change_keys, ("SJC/mieng",))

    def test_price_alerts_and_threshold(self):
        cfg = gold.load_config({"PRICE_ALERTS": "SJC miếng bán >= 140.000.000\nSJC nhẫn mua <= 128.000.000",
                                "CHANGE_THRESHOLD": "300.000"})
        self.assertEqual(len(cfg.limits), 2)
        self.assertEqual(cfg.change_threshold, 300_000)

    def test_bad_price_alert_is_an_error(self):
        with self.assertRaises(ValueError):
            gold.load_config({"PRICE_ALERTS": "vàng tăng thì báo"})

    def test_last_commit_date(self):
        cfg = gold.load_config({"LAST_COMMIT_AT": "2026-11-29T09:09:50+07:00"})
        self.assertEqual(cfg.last_commit_at, datetime(2026, 11, 29, 9, 9, 50, tzinfo=VN_TZ))


if __name__ == "__main__":
    unittest.main()
