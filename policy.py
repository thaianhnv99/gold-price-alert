"""Alert policy module: given a Snapshot and the saved state, decide which messages to send.

Pure: no network, no clock, no file access. The returned state is what the caller persists.
"""

from __future__ import annotations

import copy
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

import message
from sources import KEYS, MAIN_KEY, Snapshot

STATE_VERSION = 2


@dataclass(frozen=True)
class PriceLimit:
    """Ngưỡng giá người dùng đặt, ví dụ: SJC miếng bán >= 140.000.000."""

    key: str
    side: str  # "buy" | "sell"
    op: str  # ">=" | "<="
    value: int

    @property
    def id(self) -> str:
        return f"{self.key} {self.side} {self.op} {self.value}"

    def hit(self, prices: list[int]) -> bool:
        price = prices[0 if self.side == "buy" else 1]
        return price >= self.value if self.op == ">=" else price <= self.value


_LIMIT_RE = re.compile(r"^(sjc|pnj|doji|btmh)\s+(mieng|nhan)\s+(mua|ban)\s*(>=|<=|>|<)\s*([\d.,\s]+)$")


def _ascii(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(c for c in text if not unicodedata.combining(c)).strip()


def parse_limits(text: str) -> tuple[PriceLimit, ...]:
    """Mỗi dòng (hoặc mỗi đoạn cách nhau bởi ';') là một ngưỡng: '<hãng> <miếng|nhẫn> <mua|bán> <>=|<=> <giá>'."""
    limits = []
    for raw in re.split(r"[;\n]", text or ""):
        line = _ascii(raw)
        if not line:
            continue
        m = _LIMIT_RE.match(line)
        if not m:
            raise ValueError(f"ngưỡng không hợp lệ: {raw.strip()!r} (ví dụ: SJC miếng bán >= 140.000.000)")
        brand, product, side, op, amount = m.groups()
        value = int(re.sub(r"\D", "", amount))
        if value < 1_000_000:
            raise ValueError(f"giá trong {raw.strip()!r} phải tính bằng đồng/lượng, ví dụ 140.000.000")
        limits.append(PriceLimit(f"{brand.upper()}/{product}", "buy" if side == "mua" else "sell",
                                 ">=" if op.startswith(">") else "<=", value))
    return tuple(limits)


@dataclass(frozen=True)
class Config:
    change_threshold: int = 500_000
    change_keys: tuple[str, ...] = tuple(KEYS)
    limits: tuple[PriceLimit, ...] = ()
    morning_at: time = time(9, 0)
    summary_at: time = time(18, 0)
    missing_runs: int = 2
    last_commit_at: datetime | None = None
    keepalive_after: timedelta = timedelta(days=50)
    keepalive_every: timedelta = timedelta(days=7)


@dataclass(frozen=True)
class Message:
    kind: str
    text: str


@dataclass
class Decision:
    messages: list[Message] = field(default_factory=list)
    state: dict = field(default_factory=dict)


def last_alert(state: dict) -> dict | None:
    """Baseline (giá ở lần báo trước) trong state, hoặc None nếu state trống hoặc khác phiên bản."""
    return state.get("baseline") if state.get("version") == STATE_VERSION else None


def decide(snap: Snapshot, state: dict, cfg: Config, manual: bool = False) -> Decision:
    """manual=True khi người dùng tự bấm chạy: nếu không có gì để báo thì vẫn trả lời một tin ngắn,
    để biết bot đã chạy. Lịch chạy tự động thì im lặng."""
    st = copy.deepcopy(state) if state.get("version") == STATE_VERSION else {"version": STATE_VERSION}
    current = {k: [q.buy, q.sell] for k, q in snap.quotes.items()}
    _roll_day(st, snap, current)
    out = _availability(st, snap, cfg)
    if current:
        out += _price(st, snap, current, cfg)
    out += _summary(st, snap, cfg)
    out += _keepalive(st, snap.taken_at, cfg)
    if manual and not out:
        out.append(Message("quiet", message.render_quiet(snap, st.get("baseline"), cfg)))
    return Decision(out, st)


def demo_state(snap: Snapshot, state: dict, cfg: Config) -> dict:
    """State giả cho mode demo: lần báo trước cách đây 15 phút, vàng miếng SJC (hoặc loại đầu tiên lấy được)
    thấp hơn giá hiện tại đúng change_threshold. decide() trên state này luôn ra một tin báo giá.
    Bảng giá đầu ngày và tổng kết coi như đã gửi để chỉ còn tin báo giá. State thật không bị đổi."""
    current = {k: [q.buy, q.sell] for k, q in snap.quotes.items()}
    if current:
        key = MAIN_KEY if MAIN_KEY in current else next(iter(current))
        current[key] = [p - cfg.change_threshold for p in current[key]]
    real = state if state.get("version") == STATE_VERSION else {}
    return {
        "version": STATE_VERSION,
        "baseline": {"taken_at": (snap.taken_at - timedelta(minutes=15)).isoformat(), "quotes": current,
                     "world_usd": snap.world.usd_per_oz if snap.world else None},
        "day": {"date": snap.taken_at.date().isoformat(), "open": {}, "high": {}, "low": {}, "alerts": 0,
                "morning_sent": True, "summary_sent": True, "world_open": None},
        "limits": copy.deepcopy(real.get("limits", {})),
    }


def _roll_day(st: dict, snap: Snapshot, current: dict[str, list[int]]) -> None:
    today = snap.taken_at.date().isoformat()
    day = st.get("day")
    if not day or day.get("date") != today:
        day = st["day"] = {"date": today, "open": {}, "high": {}, "low": {},
                           "alerts": 0, "morning_sent": False, "summary_sent": False, "world_open": None}
    for key, (buy, sell) in current.items():
        day["open"].setdefault(key, [buy, sell])
        day["high"][key] = max(day["high"].get(key, sell), sell)
        day["low"][key] = min(day["low"].get(key, sell), sell)
    if snap.world and day["world_open"] is None:
        day["world_open"] = snap.world.usd_per_oz


def _availability(st: dict, snap: Snapshot, cfg: Config) -> list[Message]:
    present = set(snap.quotes) | ({"world"} if snap.world else set())
    missing: dict[str, int] = st.setdefault("missing", {})
    warned = set(st.get("warned", []))
    newly, recovered = [], []
    for item in [*KEYS, "world"]:
        if item in present:
            missing.pop(item, None)
            if item in warned:
                warned.discard(item)
                recovered.append(item)
            continue
        missing[item] = missing.get(item, 0) + 1
        if missing[item] >= cfg.missing_runs and item not in warned:
            warned.add(item)
            newly.append(item)
    st["warned"] = [i for i in [*KEYS, "world"] if i in warned]
    out = []
    if newly:
        out.append(Message("missing", message.render_missing(newly, snap, cfg.missing_runs)))
    if recovered:
        out.append(Message("recovered", message.render_recovered(recovered, snap)))
    return out


def _limits(st: dict, current: dict[str, list[int]], cfg: Config) -> list[PriceLimit]:
    """Ngưỡng nào vừa bị chạm ở lần chạy này. Báo một lần khi vượt qua, không báo lại khi giá vẫn ở bên kia."""
    before: dict[str, bool] = st.get("limits", {})
    after, hits = {}, []
    for limit in cfg.limits:
        if limit.key not in current:
            after[limit.id] = before.get(limit.id, False)
            continue
        after[limit.id] = limit.hit(current[limit.key])
        if after[limit.id] and not before.get(limit.id, False):
            hits.append(limit)
    st["limits"] = after
    st.pop("zone", None)
    return hits


def _price(st: dict, snap: Snapshot, current: dict[str, list[int]], cfg: Config) -> list[Message]:
    hits = _limits(st, current, cfg)
    base = st.get("baseline")
    new_base = {
        "taken_at": snap.taken_at.isoformat(),
        "quotes": {**(base or {}).get("quotes", {}), **current},
        "world_usd": snap.world.usd_per_oz if snap.world else (base or {}).get("world_usd"),
    }
    day = st["day"]
    if base is None:
        st["baseline"] = new_base
        day["morning_sent"] = True  # tin bắt đầu theo dõi đã là một bảng giá
        return [Message("start", message.render_start(snap, hits, cfg))]

    moves = []
    for key in cfg.change_keys:
        if key in current and key in base["quotes"]:
            for side, i in (("buy", 0), ("sell", 1)):
                delta = current[key][i] - base["quotes"][key][i]
                if abs(delta) >= cfg.change_threshold:
                    moves.append((key, side, delta))
    # Bảng giá đầu ngày gửi ở lần chạy đầu tiên từ 9:00 (trước giờ tổng kết). Nếu cùng lúc có biến động
    # hay chạm ngưỡng thì gộp vào bảng này, để sáng chỉ nhận một tin.
    morning = not day.get("morning_sent") and cfg.morning_at <= snap.taken_at.time() < cfg.summary_at
    if not moves and not hits and not morning:
        return []

    st["baseline"] = new_base
    if moves or hits:
        day["alerts"] += 1
    if morning:
        day["morning_sent"] = True
        return [Message("morning", message.render_morning(snap, base, hits))]
    return [Message("change", message.render_change(snap, base, moves, hits, cfg))]


def _summary(st: dict, snap: Snapshot, cfg: Config) -> list[Message]:
    day = st["day"]
    if day["summary_sent"] or snap.taken_at.time() < cfg.summary_at or not day["open"]:
        return []
    day["summary_sent"] = True
    return [Message("summary", message.render_summary(snap, day))]


def _keepalive(st: dict, now: datetime, cfg: Config) -> list[Message]:
    if cfg.last_commit_at is None or now - cfg.last_commit_at < cfg.keepalive_after:
        return []
    last = st.get("keepalive_warned_at")
    if last and now - datetime.fromisoformat(last) < cfg.keepalive_every:
        return []
    st["keepalive_warned_at"] = now.isoformat()
    return [Message("keepalive", message.render_keepalive((now - cfg.last_commit_at).days))]
