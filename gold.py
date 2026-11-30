"""Gold price alert bot.

    python gold.py [auto]   chạy theo lịch: so với state, gửi Telegram nếu có tin, lưu state
    python gold.py run      như auto, nhưng không có gì để báo thì vẫn trả lời một tin ngắn
    python gold.py test     gửi bảng giá hiện tại kèm ▲/▼ so với lần báo trước (chỉ đọc state)
    python gold.py demo     gửi một tin báo giá thử: giá thật, giá cũ giả lập thấp hơn ngưỡng (không đụng state)
    python gold.py preview  in ra màn hình những gì sẽ gửi, không gửi, không lưu state
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

import message
from policy import Config, decide, demo_state, last_alert, parse_limits
from sources import fetch_snapshot

STATE_PATH = Path(os.environ.get("STATE_PATH", "state/gold_state.json"))
MODES = ("", "auto", "run", "test", "demo", "preview")


def _amount(env: dict, name: str) -> int | None:
    digits = re.sub(r"\D", "", env.get(name) or "")
    return int(digits) if digits else None


def load_config(env: dict = os.environ) -> Config:
    """PRICE_ALERTS: mỗi dòng một ngưỡng, ví dụ 'SJC miếng bán >= 140.000.000' (xem policy.parse_limits)."""
    commit = env.get("LAST_COMMIT_AT") or ""
    return Config(
        change_threshold=_amount(env, "CHANGE_THRESHOLD") or Config.change_threshold,
        limits=parse_limits(env.get("PRICE_ALERTS") or ""),
        last_commit_at=datetime.fromisoformat(commit) if commit else None,
    )


def load_state() -> dict:
    if not STATE_PATH.exists():
        return {}
    with STATE_PATH.open(encoding="utf-8") as f:
        return json.load(f)


def save_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with STATE_PATH.open("w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)


def send(text: str) -> None:
    body = json.dumps({
        "chat_id": os.environ["TELEGRAM_CHAT_ID"],
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{os.environ['TELEGRAM_TOKEN']}/sendMessage",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        resp.read()


def main(argv: list[str]) -> None:
    mode = argv[1] if len(argv) > 1 else ""
    if mode not in MODES:
        sys.exit(f"mode không hợp lệ: {mode!r} (dùng: auto, run, test, demo, preview hoặc để trống)")

    try:
        cfg = load_config()
    except ValueError as exc:
        sys.exit(f"Cấu hình sai: {exc}")
    snap = fetch_snapshot()
    print(message.status_line(snap))
    state = load_state()
    # Mode test chỉ đọc state để hiện ▲/▼ so với lần báo trước, không bao giờ ghi.
    test_text = message.render_test(snap, cfg, last_alert(state))
    if mode == "test":
        send(test_text)
        return
    if mode == "demo":
        messages = decide(snap, demo_state(snap, state, cfg), cfg).messages
        if not messages:
            print("Không lấy được giá nào nên không gửi được tin thử.")
        for m in messages:
            send(message.render_demo(m.text, cfg))
        return

    # Mode "run" chỉ đến từ nút Run workflow. Lịch của GitHub chạy với mode trống, bộ hẹn giờ bên ngoài
    # (cron-job.org) gọi workflow_dispatch với mode "auto": cả hai đều im lặng khi không có gì để báo.
    decision = decide(snap, state, cfg, manual=mode == "run")
    if not decision.messages:
        print("Không có tin nào cần gửi lần này.")
    if mode == "preview":
        print(test_text)
        for m in decision.messages:
            print(f"\n----- sẽ gửi: {m.kind} -----\n{m.text}")
        return

    for m in decision.messages:
        send(m.text)
    save_state(decision.state)


if __name__ == "__main__":
    main(sys.argv)
