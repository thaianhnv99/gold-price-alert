"""Alert message module: turn a Snapshot (plus what was sent before) into Telegram HTML text.

Every price message has the same shape, so the eye learns where to look:
  headline        the line the phone notification shows
  context         when, and what the changes are compared against
  price board     one <pre> table per product like a gold shop board; a price that moved gets ▲/▼
                  at the end of its row and a +/- line under it
  facts           unit, SJC bar spread, world price, freshness warnings
  details         sources, source errors and settings, folded in an expandable quote
"""

from __future__ import annotations

from datetime import datetime
from html import escape
from typing import TYPE_CHECKING

from sources import BRAND_NAMES, BTMH_BAR, KEYS, MAIN_KEY, SJC_BAR_BRANDS, VN_TZ, Snapshot, label

if TYPE_CHECKING:
    from policy import Config, PriceLimit

WEEKDAYS = ["thứ Hai", "thứ Ba", "thứ Tư", "thứ Năm", "thứ Sáu", "thứ Bảy", "Chủ nhật"]
BRANDS = ["SJC", "PNJ", "DOJI", "BTMH"]
SECTIONS = [("mieng", "Vàng miếng"), ("nhan", "Nhẫn 9999")]
# Bảng rộng 5 + 13 + 13 = 31 ký tự, thêm " ▲" ở cuối dòng có đổi giá, vẫn vừa màn hình điện thoại.
# Trong <pre> chỉ dùng ký tự ASCII/Latin-1 (như á, ã): font chữ đều của Telegram trên một số máy
# không có chữ có dấu như ế, ẫ hay ký hiệu ▲/▼, máy mượn font khác có độ rộng khác nên lệch cột.
# ▲/▼ chỉ đứng ở cuối dòng, nơi không còn gì phía sau để bị đẩy lệch.
BRAND_W, NUM_W = 5, 13
# Giờ đi kèm mỗi nguồn có ý nghĩa khác nhau, nên ghi rõ để người đọc biết giá mới tới đâu.
TIME_LABELS = {"PNJ": "bảng giá lúc", "giavang.org": "lấy lúc", "vnappmob": "cập nhật lúc",
               "gold-api.com": "cập nhật lúc"}


def money(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def usd(x: float) -> str:
    return f"{x:,.1f}".replace(",", "_").replace(".", ",").replace("_", ".")


def cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def when(dt: datetime) -> str:
    dt = dt.astimezone(VN_TZ)
    return f"{dt:%H:%M} {WEEKDAYS[dt.weekday()]} {dt:%d/%m}"


def since(earlier: datetime, now: datetime) -> str:
    """Chỉ giờ nếu cùng ngày với now, khác ngày thì kèm thứ và ngày."""
    earlier = earlier.astimezone(VN_TZ)
    return f"{earlier:%H:%M}" if earlier.date() == now.astimezone(VN_TZ).date() else when(earlier)


def signed(delta: int) -> str:
    """Ô thay đổi trong bảng: '+500.000', '-300.000', hoặc trống nếu không đổi."""
    return f"{'+' if delta > 0 else '-'}{money(abs(delta))}" if delta else ""


def moved(now: int, before: int) -> str:
    delta = now - before
    return f"{'tăng' if delta > 0 else 'giảm'} {money(abs(delta))}" if delta else "không đổi"


def side_name(side: str) -> str:
    return "mua" if side == "buy" else "bán"


def limit_text(limit: PriceLimit) -> str:
    return f"{label(limit.key)} {side_name(limit.side)} {'≥' if limit.op == '>=' else '≤'} {money(limit.value)}"


def watch_rule(cfg: Config) -> str:
    """Câu mô tả khi nào bot báo giá, theo các loại vàng đang theo dõi."""
    keys = cfg.change_keys
    what = ("giá mua hoặc bán của bất kỳ loại vàng nào trong bảng" if set(KEYS) <= set(keys)
            else "giá " + ", ".join(label(k) for k in keys))
    return f"{what} đổi từ {money(cfg.change_threshold)} đồng so với lần báo trước"


def board(snap: Snapshot, base: dict[str, list[int]] | None = None) -> str:
    blocks = []
    for product, title in SECTIONS:
        keys = [f"{b}/{product}" for b in BRANDS if f"{b}/{product}" in snap.quotes]
        if not keys:
            continue
        rows = [f"{'Hãng':<{BRAND_W}}{'Mua':>{NUM_W}}{'Bán':>{NUM_W}}"]
        for key in keys:
            q = snap.quotes[key]
            prev = (base or {}).get(key)
            d_buy, d_sell = (q.buy - prev[0], q.sell - prev[1]) if prev else (0, 0)
            row = f"{key.split('/')[0]:<{BRAND_W}}{money(q.buy):>{NUM_W}}{money(q.sell):>{NUM_W}}"
            trend = d_sell or d_buy
            rows.append(row + (" ▲" if trend > 0 else " ▼" if trend < 0 else ""))
            if d_buy or d_sell:
                rows.append(f"{'':<{BRAND_W}}{signed(d_buy):>{NUM_W}}{signed(d_sell):>{NUM_W}}")
        blocks.append(f"<b>{title}</b>\n<pre>{escape(chr(10).join(rows))}</pre>")
    return "\n\n".join(blocks)


def _changed(snap: Snapshot, base: dict[str, list[int]]) -> bool:
    return any(k in base and [q.buy, q.sell] != base[k] for k, q in snap.quotes.items())


def _facts(snap: Snapshot, extra: list[str]) -> str:
    lines = ["Đơn vị: đồng/lượng"]
    main = snap.quotes.get(MAIN_KEY)
    if main:
        lines.append(f"Chênh mua–bán vàng miếng SJC: {money(main.spread)}")
    for code in sorted({k.split("/")[0] for k in snap.quotes} & set(BRAND_NAMES)):
        note = f"{code}: {BRAND_NAMES[code]}"
        if f"{code}/mieng" in snap.quotes and code not in SJC_BAR_BRANDS:
            note += f". Dòng vàng miếng là {BTMH_BAR.removeprefix('Vàng ')}, không phải miếng SJC"
        lines.append(note)
    return "\n".join(lines + extra)


def _world(snap: Snapshot, base_usd: float | None) -> str:
    w = snap.world
    if w is None:
        return "Chưa lấy được giá thế giới lần này"
    first = f"Thế giới: {usd(w.usd_per_oz)} USD/ounce"
    if base_usd:
        delta = round(w.usd_per_oz - base_usd, 1)
        if delta:
            first += f" {'▲' if delta > 0 else '▼'}{usd(abs(delta))}"
    lines = [first, f"Quy đổi: {money(w.vnd_per_luong)} đ/lượng"]
    premium = snap.premium()
    if premium is not None:
        share = f"{abs(premium) / w.vnd_per_luong * 100:.1f}".replace(".", ",")
        lines.append(f"Vàng miếng SJC {'cao' if premium >= 0 else 'thấp'} hơn thế giới: "
                     f"{money(abs(premium))} ({share}%)")
    return "\n".join(lines)


def _details(snap: Snapshot, extra: list[str] = ()) -> str:
    stamps: dict[str, datetime | None] = {}
    for q in snap.quotes.values():
        stamps.setdefault(q.source, q.updated_at)
    if snap.world:
        stamps["gold-api.com"] = snap.world.updated_at
    lines = ["<b>Nguồn và giờ cập nhật</b>"]
    lines += [escape(f"{name}: {TIME_LABELS.get(name, 'cập nhật lúc')} {when(at)}" if at else name)
              for name, at in stamps.items()]
    if snap.world:
        lines.append(f"Tỷ giá USD Vietcombank (bán): {money(round(snap.world.usd_vnd))}")
    lines += [escape(f"Lỗi {name}: {err}") for name, err in snap.errors.items()]
    lines += list(extra)
    return "<blockquote expandable>" + "\n".join(lines) + "</blockquote>"


def _compose(head: list[str], snap: Snapshot, base: dict[str, list[int]] | None = None,
             base_usd: float | None = None, facts: list[str] = (), details: list[str] = ()) -> str:
    parts = ["\n".join(head)]
    table = board(snap, base)
    if table:
        parts.append(table)
    parts.append(_facts(snap, list(facts)))
    parts.append(_world(snap, base_usd))
    if snap.notes:
        parts.append("\n".join(f"⚠️ {escape(n)}" for n in snap.notes))
    parts.append(_details(snap, details))
    return "\n\n".join(parts)


def _banner(limit: PriceLimit, snap: Snapshot) -> str:
    q = snap.quotes[limit.key]
    price = q.buy if limit.side == "buy" else q.sell
    direction = "lên" if limit.op == ">=" else "xuống"
    return (f"🚨 <b>{escape(cap(label(limit.key)))} {side_name(limit.side)} {money(price)}, "
            f"đã {direction} tới ngưỡng {money(limit.value)}</b>")


def _missing_names(snap: Snapshot) -> list[str]:
    names = [label(k) for k in KEYS if k not in snap.quotes]
    return names + (["giá thế giới"] if snap.world is None else [])


def render_start(snap: Snapshot, hits: list[PriceLimit], cfg: Config) -> str:
    head = [_banner(h, snap) for h in hits]
    head += ["🟢 <b>Bắt đầu theo dõi giá vàng</b>",
             f"Lúc {when(snap.taken_at)}. Từ giờ bot báo khi {watch_rule(cfg)}."]
    return _compose(head, snap)


def render_change(snap: Snapshot, base: dict, moves: list[tuple[str, str, int]],
                  hits: list[PriceLimit], cfg: Config) -> str:
    head = [_banner(h, snap) for h in hits]
    if moves:
        keys = list(dict.fromkeys(k for k, *_ in moves))
        lead = MAIN_KEY if MAIN_KEY in keys else keys[0]
        side = "sell" if any(k == lead and s == "sell" for k, s, _ in moves) else "buy"
        i = 1 if side == "sell" else 0
        now, before = (snap.quotes[lead].buy, snap.quotes[lead].sell)[i], base["quotes"][lead][i]
        icon = "📈" if now > before else "📉"
        head.append(f"{icon} <b>{escape(cap(label(lead)))} {side_name(side)} {money(now)}, {moved(now, before)}</b>")
        others = [label(k) for k in keys if k != lead]
        if others:
            head.append(escape(f"Cũng đổi từ {money(cfg.change_threshold)} đồng: {', '.join(others)}"))
    base_at = datetime.fromisoformat(base["taken_at"])
    head.append(f"Lúc {when(snap.taken_at)}, so với lần báo lúc {since(base_at, snap.taken_at)}")
    return _compose(head, snap, base["quotes"], base.get("world_usd"))


def render_morning(snap: Snapshot, base: dict, hits: list[PriceLimit]) -> str:
    """Bảng giá đầu ngày, so với lần báo trước (thường là tổng kết hôm qua)."""
    now = snap.taken_at.astimezone(VN_TZ)
    head = [_banner(h, snap) for h in hits]
    head.append(f"☀️ <b>Giá vàng đầu ngày {WEEKDAYS[now.weekday()]} {now:%d/%m}</b>")
    main, prev = snap.quotes.get(MAIN_KEY), base["quotes"].get(MAIN_KEY)
    if main:
        head.append(f"{cap(label(MAIN_KEY))} bán {money(main.sell)}"
                    + (f", {moved(main.sell, prev[1])}" if prev else ""))
    base_at = datetime.fromisoformat(base["taken_at"])
    head.append(f"Lúc {now:%H:%M}, so với lần báo lúc {since(base_at, snap.taken_at)}")
    return _compose(head, snap, base["quotes"], base.get("world_usd"))


def render_summary(snap: Snapshot, day: dict) -> str:
    date = datetime.fromisoformat(day["date"])
    head = [f"🗓 <b>Tổng kết giá vàng {WEEKDAYS[date.weekday()]} {date:%d/%m/%Y}</b>"]
    main, opened = snap.quotes.get(MAIN_KEY), day["open"].get(MAIN_KEY)
    if main and opened:
        head.append(f"Vàng miếng SJC bán {money(main.sell)}, {moved(main.sell, opened[1])} so với đầu ngày")
    head.append(f"Chốt lúc {snap.taken_at.astimezone(VN_TZ):%H:%M}, so với giá đầu ngày")
    facts = []
    if MAIN_KEY in day["high"]:
        facts.append(f"Giá bán vàng miếng SJC hôm nay: cao nhất {money(day['high'][MAIN_KEY])}, "
                     f"thấp nhất {money(day['low'][MAIN_KEY])}")
    alerts = day.get("alerts", 0)
    facts.append(f"Hôm nay có {alerts} lần báo giá" if alerts
                 else "Hôm nay giá vàng không đổi tới mức cần báo")
    return _compose(head, snap, day["open"], day.get("world_open"), facts)


def render_test(snap: Snapshot, cfg: Config, base: dict | None = None) -> str:
    """base: baseline đang lưu trong state (nếu có) để hiện ▲/▼ so với lần báo trước."""
    head = [f"🔎 <b>Giá vàng lúc {when(snap.taken_at)}</b>"]
    if base:
        base_at = datetime.fromisoformat(base["taken_at"])
        unchanged = "" if _changed(snap, base["quotes"]) else ": giá chưa đổi"
        head.append(f"So với lần báo lúc {since(base_at, snap.taken_at)}{unchanged}")
    else:
        head.append("Chưa có lần báo nào trước đó để so sánh")
    missing = _missing_names(snap)
    if missing:
        head.append(escape(f"Chưa lấy được: {', '.join(missing)}"))
    limits = "; ".join(limit_text(lim) for lim in cfg.limits) or "chưa đặt"
    settings = ["", "<b>Cài đặt</b>",
                escape(cap(f"báo khi {watch_rule(cfg)}")),
                escape(f"Ngưỡng giá: {limits}")]
    return _compose(head, snap, base["quotes"] if base else None,
                    base.get("world_usd") if base else None, details=settings)


def render_quiet(snap: Snapshot, base: dict | None, cfg: Config) -> str:
    """Trả lời khi bạn tự bấm chạy (mode run) mà không có gì đủ ngưỡng để báo."""
    lines = ["🔕 <b>Chưa có thay đổi cần báo</b>"]
    prev = (base or {}).get("quotes", {})
    # Giá lệch nhiều nhất so với lần báo trước; bằng nhau thì ưu tiên theo thứ tự bảng, giá bán trước.
    deltas = [(abs(now - prev[k][i]), k, side, now, prev[k][i])
              for k in cfg.change_keys if k in snap.quotes and k in prev
              for side, i, now in (("sell", 1, snap.quotes[k].sell), ("buy", 0, snap.quotes[k].buy))]
    if deltas:
        _, key, side, now, before = max(deltas, key=lambda d: d[0])
        base_at = datetime.fromisoformat(base["taken_at"])
        lines.append(escape(f"{cap(label(key))} {side_name(side)} {money(now)}, {moved(now, before)} so với lần báo "
                            f"lúc {since(base_at, snap.taken_at)}. Đây là giá lệch nhiều nhất; bot báo khi "
                            f"một giá lệch từ {money(cfg.change_threshold)} đồng."))
    elif not snap.quotes:
        lines.append("Lần này chưa lấy được giá vàng nào.")
    lines.append("Muốn xem cả bảng giá, chạy lại với mode test.")
    return "\n".join(lines)


def render_demo(text: str, cfg: Config) -> str:
    """Tin của mode demo: dòng đầu nói rõ là tin thử để không bị nhầm với biến động thật."""
    return (f"🧪 <b>Tin thử, giá cũ là giả lập</b>\n"
            f"Giá hiện tại là giá thật. Giá ở lần báo trước được giả định thấp hơn {money(cfg.change_threshold)} "
            f"đồng để xem tin báo giá trông thế nào. Không có biến động thật.\n\n{text}")


def render_missing(items: list[str], snap: Snapshot, runs: int) -> str:
    names = ", ".join("giá thế giới" if i == "world" else label(i) for i in items)
    lines = [f"⚠️ <b>Không lấy được {escape(names)}</b>",
             f"{runs} lần kiểm tra liên tiếp không có dữ liệu, gần nhất lúc {when(snap.taken_at)}. "
             "Bot vẫn thử lại ở mỗi lần chạy và sẽ báo khi lấy lại được."]
    if snap.errors:
        errors = "\n".join(escape(f"{n}: {e}") for n, e in snap.errors.items())
        lines.append(f"<blockquote expandable><b>Lỗi từ nguồn</b>\n{errors}</blockquote>")
    return "\n".join(lines)


def render_recovered(items: list[str], snap: Snapshot) -> str:
    names = ", ".join("giá thế giới" if i == "world" else label(i) for i in items)
    return f"✅ <b>Đã lấy lại được {escape(names)}</b>\nLúc {when(snap.taken_at)}"


def render_keepalive(idle_days: int) -> str:
    return (f"⏳ <b>Repo đã {idle_days} ngày không có commit</b>\n"
            "GitHub tự tắt lịch chạy của repo public sau 60 ngày không có hoạt động. "
            "Push một commit bất kỳ để bot tiếp tục chạy. Nếu lịch đã bị tắt, vào tab Actions và bấm "
            "Enable workflow.")


def status_line(snap: Snapshot) -> str:
    """Một dòng cho log của Actions: không chứa ngưỡng của người dùng vì log của repo public ai cũng xem được."""
    ok = sorted({q.source for q in snap.quotes.values()} | ({"gold-api.com"} if snap.world else set()))
    errs = "; ".join(f"{n}: {e}" for n, e in snap.errors.items()) or "không"
    notes = " | ".join(snap.notes) or "không"
    return (f"[{when(snap.taken_at)}] giá {len(snap.quotes)}/{len(KEYS)}, thế giới {'có' if snap.world else 'không'}"
            f", nguồn OK: {', '.join(ok) or 'không'}, lỗi: {errs}, lưu ý: {notes}")
