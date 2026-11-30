import contextlib
import io
import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import gold
import message
from policy import Config, parse_limits
from sources import KEYS, VN_TZ, Quote, Snapshot, World

NOW = datetime(2026, 11, 30, 10, 7, tzinfo=VN_TZ)


def sample() -> Snapshot:
    return Snapshot(
        NOW,
        {"SJC/mieng": Quote("SJC/mieng", 131_500_000, 136_500_000, "giavang.org", NOW)},
        World(3650.0, 26030.0, NOW),
        {"vnappmob": "dữ liệu <cũ>"},
    )


class FormatTest(unittest.TestCase):
    def test_numbers_and_times(self):
        self.assertEqual(message.money(136_000_000), "136.000.000")
        self.assertEqual(message.usd(3650.0), "3.650,0")
        self.assertEqual(message.signed(500_000), "+500.000")
        self.assertEqual(message.signed(-300_000), "-300.000")
        self.assertEqual(message.signed(0), "")
        self.assertEqual(message.moved(135_700_000, 136_000_000), "giảm 300.000")
        self.assertEqual(message.when(NOW), "10:07 thứ Hai 30/11")
        self.assertEqual(message.since(datetime(2026, 11, 30, 9, 0, tzinfo=VN_TZ), NOW), "09:00")
        self.assertEqual(message.since(datetime(2026, 11, 29, 13, 54, tzinfo=VN_TZ), NOW), "13:54 Chủ nhật 29/11")


class BoardTest(unittest.TestCase):
    def test_columns_line_up_and_only_moved_prices_are_marked(self):
        snap = Snapshot(NOW, {
            "SJC/mieng": Quote("SJC/mieng", 131_500_000, 136_500_000, "x", NOW),
            "DOJI/mieng": Quote("DOJI/mieng", 131_000_000, 136_000_000, "x", NOW),
            "PNJ/nhan": Quote("PNJ/nhan", 127_500_000, 133_400_000, "x", NOW),
            "BTMH/nhan": Quote("BTMH/nhan", 129_500_000, 134_500_000, "x", NOW),
        })
        base = {"SJC/mieng": [131_000_000, 136_000_000], "DOJI/mieng": [131_000_000, 136_000_000],
                "PNJ/nhan": [127_500_000, 133_700_000]}
        self.assertEqual(message.board(snap, base), (
            "<b>Vàng miếng</b>\n<pre>"
            "Hãng           Mua          Bán\n"
            "SJC    131.500.000  136.500.000 ▲\n"
            "          +500.000     +500.000\n"
            "DOJI   131.000.000  136.000.000"
            "</pre>\n\n"
            "<b>Nhẫn 9999</b>\n<pre>"
            "Hãng           Mua          Bán\n"
            "PNJ    127.500.000  133.400.000 ▼\n"
            "                       -300.000\n"
            "BTMH   129.500.000  134.500.000"
            "</pre>"))

    def test_table_is_safe_for_phone_fonts(self):
        """Chỉ ký tự Latin-1 trước ▲/▼ cuối dòng, và đủ hẹp để không xuống dòng."""
        snap = sample()
        snap.quotes["SJC/nhan"] = Quote("SJC/nhan", 130_800_000, 135_800_000, "x", NOW)
        text = message.board(snap, {"SJC/mieng": [131_000_000, 136_000_000]})
        for pre in text.split("<pre>")[1:]:
            for line in pre.split("</pre>")[0].splitlines():
                body = line.removesuffix(" ▲").removesuffix(" ▼")
                self.assertTrue(all(ord(c) <= 0xFF for c in body), line)
                self.assertLessEqual(len(line), 33)


class RenderTest(unittest.TestCase):
    def test_test_message_has_all_required_fields(self):
        text = message.render_test(sample(), Config(limits=parse_limits("SJC miếng bán >= 140.000.000")))
        for part in [
            "🔎 <b>Giá vàng lúc 10:07 thứ Hai 30/11</b>",
            "<b>Vàng miếng</b>",
            "Hãng           Mua          Bán",
            "SJC    131.500.000  136.500.000",
            "Đơn vị: đồng/lượng",
            "Chênh mua–bán vàng miếng SJC: 5.000.000",
            "Thế giới: 3.650,0 USD/ounce",
            "Quy đổi: 114.548.000 đ/lượng",
            "Vàng miếng SJC cao hơn thế giới: 21.952.000 (19,2%)",
            "<blockquote expandable>",
            "giavang.org: lấy lúc 10:07 thứ Hai 30/11",
            "Báo khi giá mua hoặc bán của bất kỳ loại vàng nào trong bảng đổi từ 500.000 đồng so với lần báo trước",
            "Ngưỡng giá: vàng miếng SJC bán ≥ 140.000.000",
        ]:
            self.assertIn(part, text)

    def test_btmh_bar_is_explained(self):
        snap = sample()
        snap.quotes["BTMH/mieng"] = Quote("BTMH/mieng", 129_500_000, 134_500_000, "x", NOW)
        text = message.render_test(snap, Config())
        self.assertIn("BTMH   129.500.000  134.500.000", text)
        self.assertIn("BTMH: Bảo Tín Mạnh Hải. Dòng vàng miếng là Kim Gia Bảo 24K (999.9), không phải miếng SJC", text)

    def test_first_line_is_the_headline(self):
        self.assertTrue(message.render_test(sample(), Config()).startswith("🔎 <b>Giá vàng lúc"))

    def test_source_errors_are_html_escaped(self):
        text = message.render_test(sample(), Config())
        self.assertIn("dữ liệu &lt;cũ&gt;", text)
        self.assertNotIn("<cũ>", text)

    def test_test_message_shows_change_since_last_alert(self):
        base = {"taken_at": "2026-11-30T09:00:00+07:00",
                "quotes": {"SJC/mieng": [131_000_000, 136_000_000]}, "world_usd": 3640.0}
        text = message.render_test(sample(), Config(), base)
        self.assertIn("So với lần báo lúc 09:00\n", text)
        self.assertIn("SJC    131.500.000  136.500.000 ▲\n          +500.000     +500.000", text)
        self.assertIn("Thế giới: 3.650,0 USD/ounce ▲10,0", text)

    def test_test_message_says_when_nothing_changed(self):
        base = {"taken_at": "2026-11-30T09:00:00+07:00",
                "quotes": {"SJC/mieng": [131_500_000, 136_500_000]}, "world_usd": 3650.0}
        text = message.render_test(sample(), Config(), base)
        self.assertIn("So với lần báo lúc 09:00: giá chưa đổi", text)
        self.assertNotIn("▲", message.board(sample(), base["quotes"]))

    def test_test_message_without_state(self):
        text = message.render_test(sample(), Config())
        self.assertIn("Chưa có lần báo nào trước đó để so sánh", text)
        self.assertNotIn("▲", message.board(sample()))

    def test_freshness_notes_are_shown(self):
        snap = sample()
        snap.notes = ["giavang.org đang lệch với bảng giá PNJ"]
        self.assertIn("⚠️ giavang.org đang lệch với bảng giá PNJ", message.render_test(snap, Config()))

    def test_status_line_for_logs_has_no_user_limits(self):
        line = message.status_line(sample())
        self.assertIn("giá 1/8", line)
        self.assertIn("vnappmob: dữ liệu <cũ>", line)
        self.assertNotIn("140.000.000", line)

    def test_missing_world_is_stated(self):
        snap = sample()
        snap.world = None
        self.assertIn("Chưa lấy được giá thế giới lần này", message.render_test(snap, Config()))


class TestModeTest(unittest.TestCase):
    """Mode test đọc state để so sánh nhưng không bao giờ ghi lại."""

    def test_reads_but_never_writes_state(self):
        state = {"version": 2, "baseline": {"taken_at": "2026-11-30T09:00:00+07:00",
                                            "quotes": {"SJC/mieng": [131_000_000, 136_000_000]}}}
        sent = []
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "gold_state.json"
            path.write_text(json.dumps(state), encoding="utf-8")
            before = path.read_bytes()
            with mock.patch.object(gold, "STATE_PATH", path), \
                 mock.patch.object(gold, "fetch_snapshot", sample), \
                 mock.patch.object(gold, "send", sent.append), \
                 mock.patch.dict(os.environ, {"PRICE_ALERTS": "", "CHANGE_THRESHOLD": ""}), \
                 contextlib.redirect_stdout(io.StringIO()):
                gold.main(["gold.py", "test"])
            self.assertEqual(path.read_bytes(), before)
        self.assertEqual(len(sent), 1)
        self.assertIn("+500.000", sent[0])


class ScheduledModeTest(unittest.TestCase):
    """Mode auto (cron-job.org gọi workflow_dispatch) chạy như lịch của GitHub: im lặng khi không có gì để báo."""

    def run_mode(self, mode: str) -> tuple[list[str], dict]:
        state = {"version": 2,
                 "baseline": {"taken_at": "2026-11-30T09:00:00+07:00",
                              "quotes": {"SJC/mieng": [131_500_000, 136_500_000]}},
                 "day": {"date": "2026-11-30", "open": {}, "high": {}, "low": {}, "alerts": 0,
                         "morning_sent": True, "summary_sent": False, "world_open": None}}
        sent = []
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "gold_state.json"
            path.write_text(json.dumps(state), encoding="utf-8")
            with mock.patch.object(gold, "STATE_PATH", path), \
                 mock.patch.object(gold, "fetch_snapshot", sample), \
                 mock.patch.object(gold, "send", sent.append), \
                 mock.patch.dict(os.environ, {"PRICE_ALERTS": "", "CHANGE_THRESHOLD": "", "LAST_COMMIT_AT": ""}), \
                 contextlib.redirect_stdout(io.StringIO()):
                gold.main(["gold.py", mode])
            return sent, json.loads(path.read_text(encoding="utf-8"))

    def test_auto_is_silent_and_saves_state(self):
        sent, state = self.run_mode("auto")
        self.assertEqual(sent, [])
        self.assertEqual(state["day"]["open"]["SJC/mieng"], [131_500_000, 136_500_000])

    def test_run_replies_even_when_quiet(self):
        sent, _ = self.run_mode("run")
        self.assertEqual(len(sent), 1)
        self.assertIn("Chưa có thay đổi cần báo", sent[0])


class DemoModeTest(unittest.TestCase):
    """Mode demo gửi một tin báo giá thử, có ghi rõ là tin thử, và không bao giờ ghi state."""

    def test_sends_marked_change_alert_without_touching_state(self):
        state = {"version": 2, "baseline": {"taken_at": "2026-11-30T09:00:00+07:00",
                                            "quotes": {"SJC/mieng": [131_500_000, 136_500_000]}}}
        sent = []
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "gold_state.json"
            path.write_text(json.dumps(state), encoding="utf-8")
            before = path.read_bytes()
            with mock.patch.object(gold, "STATE_PATH", path), \
                 mock.patch.object(gold, "fetch_snapshot", sample), \
                 mock.patch.object(gold, "send", sent.append), \
                 mock.patch.dict(os.environ, {"PRICE_ALERTS": "", "CHANGE_THRESHOLD": "", "LAST_COMMIT_AT": ""}), \
                 contextlib.redirect_stdout(io.StringIO()):
                gold.main(["gold.py", "demo"])
            self.assertEqual(path.read_bytes(), before)
        self.assertEqual(len(sent), 1)
        lines = sent[0].splitlines()
        self.assertEqual(lines[0], "🧪 <b>Tin thử, giá cũ là giả lập</b>")
        self.assertIn("📈 <b>Vàng miếng SJC bán 136.500.000, tăng 500.000</b>", sent[0])
        self.assertIn("+500.000     +500.000", sent[0])


class ConfigTest(unittest.TestCase):
    def test_defaults_when_blank(self):
        cfg = gold.load_config({"PRICE_ALERTS": "", "CHANGE_THRESHOLD": ""})
        self.assertEqual(cfg.limits, ())
        self.assertEqual(cfg.change_threshold, 500_000)
        self.assertEqual(set(cfg.change_keys), set(KEYS))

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
