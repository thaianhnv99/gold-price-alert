"""Price source module: fetch every gold price source and return one Snapshot.

All source formats and units stay inside this module; callers only see đồng/lượng.
Sources are tried in priority order and the first non-stale quote for each product wins.
"""

from __future__ import annotations

import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from html import unescape
from typing import Callable

VN_TZ = timezone(timedelta(hours=7))
USER_AGENT = "gold-price-alert/2.0"
OZ_PER_LUONG = 37.5 / 31.1034768
MAX_AGE = timedelta(hours=2)

MAIN_KEY = "SJC/mieng"
KEYS = ["SJC/mieng", "SJC/nhan", "PNJ/mieng", "PNJ/nhan", "DOJI/mieng", "DOJI/nhan",
        "BTMH/mieng", "BTMH/nhan"]
# Tên hãng trên giavang.org -> mã ngắn dùng trong khoá và trong bảng giá.
BRAND_CODES = {"SJC": "SJC", "PNJ": "PNJ", "DOJI": "DOJI", "Bảo Tín Mạnh Hải": "BTMH"}
BRAND_NAMES = {"BTMH": "Bảo Tín Mạnh Hải"}
# Hãng có bán vàng miếng SJC. Bảo Tín Mạnh Hải không có trên bảng giá chính hãng (baotinmanhhai.vn),
# dù giavang.org vẫn ghi một dòng "Vàng miếng SJC (Cty CP BTMH)"; vàng miếng của họ là Kim Gia Bảo 24K.
SJC_BAR_BRANDS = {"SJC", "PNJ", "DOJI"}
BTMH_BAR = "Vàng Kim Gia Bảo 24K (999.9)"

PNJ_URL = "https://edge-api.pnj.io/ecom-frontend/v1/get-gold-price?zone=00"
GIAVANG_URL = "https://giavang.org/"
GIAVANG_BTMH_URL = "https://giavang.org/trong-nuoc/bao-tin-manh-hai/"
VNAPPMOB_API = "https://vapi.vnappmob.com/api"
GOLD_API_URL = "https://api.gold-api.com/price/XAU"
VCB_URL = "https://portal.vietcombank.com.vn/Usercontrols/TVPortal.TyGia/pXML.aspx"

Fetch = Callable[..., bytes]


def label(key: str) -> str:
    """Tên đọc tự nhiên: 'vàng miếng SJC', 'vàng miếng SJC tại PNJ', 'nhẫn 9999 Bảo Tín Mạnh Hải'."""
    code, product = key.split("/")
    brand = BRAND_NAMES.get(code, code)
    if product == "mieng":
        if code not in SJC_BAR_BRANDS:
            return f"vàng miếng 9999 {brand}"
        return "vàng miếng SJC" if code == "SJC" else f"vàng miếng SJC tại {brand}"
    return f"nhẫn 9999 {brand}"


@dataclass(frozen=True)
class Quote:
    key: str
    buy: int
    sell: int
    source: str
    updated_at: datetime | None

    @property
    def spread(self) -> int:
        return self.sell - self.buy


@dataclass(frozen=True)
class World:
    usd_per_oz: float
    usd_vnd: float
    updated_at: datetime | None

    @property
    def vnd_per_luong(self) -> int:
        return int(round(self.usd_per_oz * OZ_PER_LUONG * self.usd_vnd, -3))


@dataclass
class Snapshot:
    taken_at: datetime
    quotes: dict[str, Quote] = field(default_factory=dict)
    world: World | None = None
    errors: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def premium(self) -> int | None:
        main = self.quotes.get(MAIN_KEY)
        if main is None or self.world is None:
            return None
        return main.sell - self.world.vnd_per_luong


class SourceError(Exception):
    pass


def http_get(url: str, headers: dict[str, str] | None = None) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read()


def _price(value: float) -> int:
    price = round(value)
    if not 10_000_000 <= price <= 1_000_000_000:
        raise SourceError(f"giá bất thường: {price}")
    return price


def _text(html: str) -> str:
    return unescape(re.sub(r"<[^>]+>", "", html)).strip()


def parse_pnj(raw: bytes) -> list[Quote]:
    data = json.loads(raw)
    updated = datetime.strptime(data["updateDate"], "%d/%m/%Y %H:%M:%S").replace(tzinfo=VN_TZ)
    rows = {row["masp"]: row for row in data["data"]}
    # Đơn vị của PNJ là nghìn đồng/chỉ: x1000 ra đồng, x10 ra lượng.
    return [
        Quote(key, _price(float(rows[code]["giamua"]) * 10_000),
              _price(float(rows[code]["giaban"]) * 10_000), "PNJ", updated)
        for code, key in (("SJC", "PNJ/mieng"), ("N24K", "PNJ/nhan"))
        if code in rows
    ]


def _giavang_time(html: str) -> datetime | None:
    m = re.search(r"Cập nhật lúc\s*(\d{1,2}:\d{2}:\d{2}\s+\d{1,2}/\d{1,2}/\d{4})", html)
    return datetime.strptime(m.group(1), "%H:%M:%S %d/%m/%Y").replace(tzinfo=VN_TZ) if m else None


def _check_giavang_unit(html: str, table_start: int, title: str) -> None:
    unit = html.rfind("Đơn vị:", 0, table_start)
    if unit == -1 or "x1000đ/lượng" not in html[unit:table_start]:
        raise SourceError(f"đơn vị bảng '{title}' đã thay đổi")


def parse_giavang_org(raw: bytes) -> list[Quote]:
    html = raw.decode("utf-8", "replace")
    updated = _giavang_time(html)
    headings = [(h.start(), _text(h.group(1)).lower())
                for h in re.finditer(r"<h[1-6][^>]*>(.*?)</h[1-6]>", html, re.S)]
    quotes = []
    for table in re.finditer(r"<table.*?</table>", html, re.S):
        title = next((t for pos, t in reversed(headings) if pos < table.start()), "")
        product = "nhan" if "nhẫn" in title else "mieng" if "miếng" in title else None
        if product is None:
            continue
        _check_giavang_unit(html, table.start(), title)
        seen = set()
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", table.group(0), re.S):
            cells = [_text(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.S)]
            # Ô "Khu vực" dùng rowspan nên chỉ có ở dòng đầu của mỗi khu vực.
            name, buy, sell = cells[-3:] if len(cells) in (3, 4) else ("", "", "")
            brand = BRAND_CODES.get(name)
            if brand is None or brand in seen or (product == "mieng" and brand not in SJC_BAR_BRANDS):
                continue
            digits_buy, digits_sell = re.sub(r"\D", "", buy), re.sub(r"\D", "", sell)
            if not digits_buy or not digits_sell:
                continue
            seen.add(brand)
            quotes.append(Quote(f"{brand}/{product}", _price(int(digits_buy) * 1000),
                                _price(int(digits_sell) * 1000), "giavang.org", updated))
    return quotes


def parse_giavang_btmh(raw: bytes) -> list[Quote]:
    """Trang Bảo Tín Mạnh Hải trên giavang.org: bảng từng sản phẩm, lấy vàng miếng Kim Gia Bảo 24K."""
    html = raw.decode("utf-8", "replace")
    table = re.search(r"<table.*?</table>", html, re.S)
    if table is None:
        return []
    _check_giavang_unit(html, table.start(), "Bảo Tín Mạnh Hải")
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", table.group(0), re.S):
        cells = [_text(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.S)]
        if len(cells) == 3 and cells[0] == BTMH_BAR:
            buy, sell = re.sub(r"\D", "", cells[1]), re.sub(r"\D", "", cells[2])
            if buy and sell:
                return [Quote("BTMH/mieng", _price(int(buy) * 1000), _price(int(sell) * 1000),
                              "giavang.org", _giavang_time(html))]
    return []


def parse_vnappmob(raw: bytes) -> list[Quote]:
    items = json.loads(raw)["results"]
    if not items:
        return []
    item = max(items, key=lambda i: float(i.get("datetime") or 0))
    updated = datetime.fromtimestamp(int(float(item["datetime"])), VN_TZ) if item.get("datetime") else None
    return [
        Quote(key, _price(float(item[f"buy_{field_}"])), _price(float(item[f"sell_{field_}"])),
              "vnappmob", updated)
        for field_, key in (("1l", "SJC/mieng"), ("nhan1c", "SJC/nhan"))
        if f"buy_{field_}" in item and f"sell_{field_}" in item
    ]


def parse_gold_api(raw: bytes) -> tuple[float, datetime | None]:
    data = json.loads(raw)
    price = float(data["price"])
    if not 500 <= price <= 20_000:
        raise SourceError(f"giá thế giới bất thường: {price}")
    stamp = data.get("updatedAt")
    return price, datetime.fromisoformat(stamp.replace("Z", "+00:00")) if stamp else None


def parse_vietcombank_usd(raw: bytes) -> float:
    root = ET.fromstring(raw)
    for rate in root.iter("Exrate"):
        if rate.get("CurrencyCode") == "USD":
            value = float(rate.get("Sell", "").replace(",", ""))
            if not 10_000 <= value <= 100_000:
                raise SourceError(f"tỷ giá USD bất thường: {value}")
            return value
    raise SourceError("không có tỷ giá USD")


def _load_pnj(fetch: Fetch) -> list[Quote]:
    return parse_pnj(fetch(PNJ_URL))


def _load_giavang_org(fetch: Fetch) -> list[Quote]:
    return parse_giavang_org(fetch(GIAVANG_URL))


def _load_giavang_btmh(fetch: Fetch) -> list[Quote]:
    return parse_giavang_btmh(fetch(GIAVANG_BTMH_URL))


def _load_vnappmob(fetch: Fetch) -> list[Quote]:
    key = json.loads(fetch(f"{VNAPPMOB_API}/request_api_key?scope=gold"))["results"]
    return parse_vnappmob(fetch(f"{VNAPPMOB_API}/v2/gold/sjc", {"Authorization": f"Bearer {key}"}))


# Thứ tự ưu tiên: nguồn của chính hãng trước, rồi trang tổng hợp, cuối cùng là API dự phòng.
# max_age=None: updateDate của PNJ là lúc hãng đổi bảng giá, không phải lúc thu thập dữ liệu.
SOURCES: list[tuple[str, Callable[[Fetch], list[Quote]], timedelta | None]] = [
    ("PNJ", _load_pnj, None),
    ("giavang.org", _load_giavang_org, MAX_AGE),
    ("giavang.org (Bảo Tín Mạnh Hải)", _load_giavang_btmh, MAX_AGE),
    ("vnappmob", _load_vnappmob, MAX_AGE),
]


def _describe(exc: Exception) -> str:
    return (str(exc) if isinstance(exc, SourceError) else f"{type(exc).__name__}: {exc}")[:160]


def _cross_check(loaded: dict[str, list[Quote]]) -> list[str]:
    """giavang.org không cho biết thật sự họ cập nhật lúc nào (giờ trên trang là giờ tải trang).
    Vì vậy so giá PNJ trên trang này với bảng giá gốc của PNJ: lệch nhau nghĩa là trang có thể đang chậm."""
    if "PNJ" not in loaded or "giavang.org" not in loaded:
        return []
    own = {q.key: q for q in loaded["PNJ"]}
    diffs = []
    for q in loaded["giavang.org"]:
        ref = own.get(q.key)
        if ref is None or (q.buy, q.sell) == (ref.buy, ref.sell):
            continue
        side, got, want = ("bán", q.sell, ref.sell) if q.sell != ref.sell else ("mua", q.buy, ref.buy)
        diffs.append(f"{label(q.key)} {side} {got:,} thay vì {want:,}".replace(",", "."))
    if not diffs:
        return []
    return [f"giavang.org đang lệch với bảng giá của PNJ ({'; '.join(diffs)}), "
            "nên giá SJC và DOJI có thể chưa cập nhật"]


def fetch_snapshot(fetch: Fetch = http_get, now: datetime | None = None) -> Snapshot:
    snap = Snapshot(taken_at=now or datetime.now(VN_TZ))
    loaded: dict[str, list[Quote]] = {}
    for name, load, max_age in SOURCES:
        try:
            quotes = load(fetch)
            if not quotes:
                raise SourceError("không có dữ liệu")
            stamp = quotes[0].updated_at
            if max_age and stamp and snap.taken_at - stamp > max_age:
                raise SourceError(f"dữ liệu cũ (cập nhật {stamp.astimezone(VN_TZ):%H:%M %d/%m})")
        except Exception as exc:  # mọi lỗi của một nguồn chỉ làm nguồn đó bị bỏ qua
            snap.errors[name] = _describe(exc)
            continue
        loaded[name] = quotes
        for quote in quotes:
            snap.quotes.setdefault(quote.key, quote)
    snap.quotes = {k: snap.quotes[k] for k in KEYS if k in snap.quotes}
    snap.notes = _cross_check(loaded)

    try:
        usd_per_oz, world_at = parse_gold_api(fetch(GOLD_API_URL))
    except Exception as exc:
        snap.errors["gold-api.com"] = _describe(exc)
        return snap
    try:
        usd_vnd = parse_vietcombank_usd(fetch(VCB_URL))
    except Exception as exc:
        snap.errors["Vietcombank"] = _describe(exc)
        return snap
    snap.world = World(usd_per_oz, usd_vnd, world_at)
    return snap
