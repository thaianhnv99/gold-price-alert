"""Alert message module: turn a Snapshot (plus what was sent before) into Telegram HTML text."""

from __future__ import annotations

from datetime import datetime
from html import escape
from typing import TYPE_CHECKING

from sources import KEYS, MAIN_KEY, VN_TZ, Snapshot, label

if TYPE_CHECKING:
    from policy import Config, PriceLimit

WEEKDAYS = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]
UNIT = "Đơn vị: đồng/lượng"
# Giờ đi kèm mỗi nguồn có ý nghĩa khác nhau, nên ghi rõ để người đọc biết giá mới tới đâu.
TIME_LABELS = {"PNJ": "bảng giá lúc", "giavang.org": "lấy lúc", "vnappmob": "cập nhật", "gold-api.com": "cập nhật"}


def money(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def signed(n: int) -> str:
    return "0" if n == 0 else f"{'+' if n > 0 else '-'}{money(abs(n))}"


def arrow(n: float) -> str:
    return "▲" if n > 0 else "▼" if n < 0 else "="


def percent(delta: float, base: float) -> str:
    return f"{delta / base * 100:+.2f}%".replace(".", ",") if base else ""


def usd(x: float) -> str:
    return f"{x:,.1f}".replace(",", "_").replace(".", ",").replace("_", ".")


def when(dt: datetime) -> str:
    dt = dt.astimezone(VN_TZ)
    return f"{dt:%H:%M} {WEEKDAYS[dt.weekday()]} {dt:%d/%m/%Y}"


def short(dt: datetime) -> str:
    return f"{dt.astimezone(VN_TZ):%H:%M %d/%m}"


def side_name(side: str) -> str:
    return "mua" if side == "buy" else "bán"


def limit_text(limit: PriceLimit) -> str:
    return f"{label(limit.key)} {side_name(limit.side)} {'≥' if limit.op == '>=' else '≤'} {money(limit.value)}"


def _change(now: int, before: int | None) -> str:
    if before is None:
        return ""
    delta = now - before
    return f" {arrow(delta)} {signed(delta)} ({percent(delta, before)})" if delta else " = 0"


def price_blocks(snap: Snapshot, base: dict[str, list[int]] | None = None) -> list[str]:
    blocks = []
    for key, q in snap.quotes.items():
        prev = (base or {}).get(key)
        blocks.append(
            f"<b>{escape(label(key))}</b>\n"
            f"Mua: {money(q.buy)}{_change(q.buy, prev[0] if prev else None)}\n"
            f"Bán: {money(q.sell)}{_change(q.sell, prev[1] if prev else None)}\n"
            f"Chênh mua–bán: {money(q.spread)}"
        )
    return blocks


def world_block(snap: Snapshot, base_usd: float | None = None, since: str = "") -> str:
    w = snap.world
    if w is None:
        return "🌍 Giá thế giới: không lấy được lần này"
    line = f"🌍 <b>Vàng thế giới</b>: {usd(w.usd_per_oz)} USD/ounce"
    if base_usd:
        delta = round(w.usd_per_oz - base_usd, 1)
        change = f"{'+' if delta > 0 else '-'}{usd(abs(delta))}" if delta else "0"
        line += f" {arrow(delta)} {change} {since}".rstrip()
    line += f"\nQuy đổi: {money(w.vnd_per_luong)} đ/lượng (USD Vietcombank bán {money(round(w.usd_vnd))})"
    premium = snap.premium()
    if premium is not None:
        line += (f"\nSJC bán ra {'cao' if premium >= 0 else 'thấp'} hơn thế giới: "
                 f"{signed(premium)} ({percent(premium, w.vnd_per_luong)})")
    return line


def footer(snap: Snapshot) -> str:
    stamps: dict[str, datetime | None] = {}
    for q in snap.quotes.values():
        stamps.setdefault(q.source, q.updated_at)
    if snap.world:
        stamps["gold-api.com"] = snap.world.updated_at
    parts = [f"{name} {TIME_LABELS.get(name, 'cập nhật')} {short(at)}" if at else name
             for name, at in stamps.items()]
    lines = [f"⚠️ {escape(note)}" for note in snap.notes]
    lines.append(f"<i>Nguồn: {escape(' · '.join(parts))}</i>")
    return "\n".join(lines)


def _body(snap: Snapshot, base: dict | None = None) -> str:
    base_quotes = base["quotes"] if base else None
    base_usd = base.get("world_usd") if base else None
    since = "so với lần báo trước" if base else ""
    return "\n\n".join([*price_blocks(snap, base_quotes), world_block(snap, base_usd, since), footer(snap)])


def _banner(limit: PriceLimit, snap: Snapshot) -> str:
    q = snap.quotes[limit.key]
    price = q.buy if limit.side == "buy" else q.sell
    sign = "≥" if limit.op == ">=" else "≤"
    return (f"🚨 <b>{escape(label(limit.key))} {side_name(limit.side)} {money(price)} "
            f"đã chạm ngưỡng {sign} {money(limit.value)}</b>")


def render_start(snap: Snapshot, hits: list[PriceLimit]) -> str:
    head = [_banner(h, snap) for h in hits]
    head += ["🟢 <b>Bắt đầu theo dõi giá vàng</b>", f"🕒 {when(snap.taken_at)} · {UNIT}"]
    return "\n".join(head) + "\n\n" + _body(snap)


def render_change(snap: Snapshot, base: dict, moves: list[tuple[str, str, int]],
                  hits: list[PriceLimit], cfg: Config) -> str:
    head = [_banner(h, snap) for h in hits]
    if moves:
        ups = sum(1 for *_, d in moves if d > 0)
        icon = "📈" if ups == len(moves) else "📉" if ups == 0 else "🔔"
        # Dòng đầu là dòng hiện trên thông báo điện thoại: ưu tiên giá bán vàng miếng SJC.
        moved = list(dict.fromkeys(k for k, *_ in moves))
        lead = MAIN_KEY if MAIN_KEY in moved else moved[0]
        side = "sell" if any(k == lead and s == "sell" for k, s, _ in moves) else "buy"
        i = 1 if side == "sell" else 0
        now, before = (snap.quotes[lead].buy, snap.quotes[lead].sell)[i], base["quotes"][lead][i]
        head.append(f"{icon} <b>{escape(label(lead))} {side_name(side)} {money(now)} "
                    f"{arrow(now - before)} {signed(now - before)}</b>")
        if len(moved) > 1:
            names = ", ".join(short_label(k) for k in moved)
            head.append(f"Thay đổi từ {money(cfg.change_threshold)}đ: {escape(names)}")
    since = datetime.fromisoformat(base["taken_at"])
    head.append(f"🕒 {when(snap.taken_at)} · so với lần báo trước lúc {when(since)}")
    head.append(UNIT)
    return "\n".join(head) + "\n\n" + _body(snap, base)


def render_summary(snap: Snapshot, day: dict) -> str:
    date = datetime.fromisoformat(day["date"])
    lines = [f"🗓 <b>Tổng kết giá vàng {WEEKDAYS[date.weekday()]} {date:%d/%m/%Y}</b>",
             f"Chốt lúc {snap.taken_at.astimezone(VN_TZ):%H:%M} · {UNIT}"]
    blocks = []
    for key in KEYS:
        q, opened = snap.quotes.get(key), day["open"].get(key)
        if q is None or opened is None:
            continue
        blocks.append(
            f"<b>{escape(label(key))}</b>\n"
            f"Mua: {money(q.buy)} · trong ngày{_change(q.buy, opened[0])}\n"
            f"Bán: {money(q.sell)} · trong ngày{_change(q.sell, opened[1])}\n"
            f"Bán cao nhất / thấp nhất: {money(day['high'][key])} / {money(day['low'][key])}"
        )
    alerts = day.get("alerts", 0)
    tail = [world_block(snap, day.get("world_open"), "trong ngày"),
            f"🔔 Hôm nay đã gửi {alerts} cảnh báo giá" if alerts else "🔕 Hôm nay không có cảnh báo giá nào",
            footer(snap)]
    return "\n".join(lines) + "\n\n" + "\n\n".join(blocks + tail)


def _errors(snap: Snapshot) -> str:
    if not snap.errors:
        return ""
    return "\nLỗi nguồn:\n" + "\n".join(f"• {escape(n)}: {escape(e)}" for n, e in snap.errors.items())


def short_label(key: str) -> str:
    brand, product = key.split("/")
    return f"{brand} {'miếng' if product == 'mieng' else 'nhẫn'}"


def item_label(item: str) -> str:
    return "Vàng thế giới" if item == "world" else label(item)


def render_missing(items: list[str], snap: Snapshot, runs: int) -> str:
    names = ", ".join(item_label(i) for i in items)
    return (f"⚠️ <b>Không lấy được giá</b>: {escape(names)}\n"
            f"Đã thiếu {runs} lần kiểm tra liên tiếp (lần gần nhất {when(snap.taken_at)}).{_errors(snap)}")


def render_recovered(items: list[str], snap: Snapshot) -> str:
    names = ", ".join(item_label(i) for i in items)
    return f"✅ <b>Đã lấy lại được giá</b>: {escape(names)} ({when(snap.taken_at)})"


def render_keepalive(idle_days: int) -> str:
    return (f"⏳ <b>Repo đã {idle_days} ngày không có commit</b>\n"
            "GitHub tự tắt lịch chạy của repo public sau 60 ngày không có hoạt động. "
            "Hãy push một commit bất kỳ. Nếu lịch đã bị tắt, vào tab Actions và bấm Enable workflow.")


def render_test(snap: Snapshot, cfg: Config, base: dict | None = None) -> str:
    """base: baseline đang lưu trong state (nếu có) để hiện ▲/▼ so với lần báo trước."""
    limits = "; ".join(limit_text(lim) for lim in cfg.limits) or "chưa đặt"
    watched = ", ".join(short_label(k) for k in cfg.change_keys)
    head = ["🧪 <b>Test OK</b>", f"🕒 {when(snap.taken_at)} · {UNIT}",
            f"Báo khi {escape(watched)} đổi từ {money(cfg.change_threshold)}đ",
            f"Ngưỡng giá: {escape(limits)}"]
    if base:
        head.append(f"So với lần báo trước lúc {when(datetime.fromisoformat(base['taken_at']))}")
    else:
        head.append("Chưa có lần báo nào trước đó để so sánh")
    missing = [item_label(k) for k in [*KEYS, "world"]
               if (k == "world" and snap.world is None) or (k != "world" and k not in snap.quotes)]
    if missing:
        head.append(f"Thiếu: {escape(', '.join(missing))}")
    return "\n".join(head) + _errors(snap) + "\n\n" + _body(snap, base)


def status_line(snap: Snapshot) -> str:
    """Một dòng cho log của Actions: không chứa ngưỡng của người dùng vì log của repo public ai cũng xem được."""
    ok = sorted({q.source for q in snap.quotes.values()} | ({"gold-api.com"} if snap.world else set()))
    errs = "; ".join(f"{n}: {e}" for n, e in snap.errors.items()) or "không"
    notes = " | ".join(snap.notes) or "không"
    return (f"[{when(snap.taken_at)}] giá {len(snap.quotes)}/{len(KEYS)}, thế giới {'có' if snap.world else 'không'}"
            f" · nguồn OK: {', '.join(ok) or 'không'} · lỗi: {errs} · lưu ý: {notes}")
