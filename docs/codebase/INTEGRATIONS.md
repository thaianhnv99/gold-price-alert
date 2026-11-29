# External Integrations

## Core Sections (Required)

### 1) Integration Inventory

| System | Type | Purpose | Auth | Criticality | Evidence |
|--------|------|---------|------|-------------|----------|
| PNJ `edge-api.pnj.io/.../get-gold-price?zone=00` | JSON nội bộ, không có tài liệu | Giá PNJ (miếng SJC, nhẫn trơn 9999). Ưu tiên 1 | không | high | `sources.parse_pnj` |
| giavang.org | Scrape HTML tĩnh | Giá SJC, PNJ, DOJI (miếng + nhẫn) và nhẫn 9999 Bảo Tín Mạnh Hải, đơn vị x1000đ/lượng. Ưu tiên 2 | không | high (nguồn duy nhất cho DOJI và Bảo Tín Mạnh Hải) | `sources.parse_giavang_org` |
| giavang.org `/trong-nuoc/bao-tin-manh-hai/` | Scrape HTML tĩnh | Vàng miếng Kim Gia Bảo 24K (999.9) của Bảo Tín Mạnh Hải (hãng không bán vàng miếng SJC theo baotinmanhhai.vn) | không | low | `sources.parse_giavang_btmh` |
| vnappmob `/api/v2/gold/sjc` | REST công khai | Dự phòng cho SJC miếng/nhẫn. Ưu tiên 3 | Bearer key miễn phí, xin mới mỗi lần chạy | medium | `sources.parse_vnappmob` |
| gold-api.com `/price/XAU` | REST công khai | Giá vàng thế giới USD/oz | không | low (thiếu thì chỉ bỏ phần thế giới) | `sources.parse_gold_api` |
| Vietcombank `pXML.aspx` | XML | Tỷ giá USD bán ra để quy đổi | không | low | `sources.parse_vietcombank_usd` |
| Telegram Bot API | REST | Gửi tin (`parse_mode=HTML`) | Bot token | high | `gold.send` |
| GitHub Actions cache | Lưu trữ | `state/gold_state.json` | `GITHUB_TOKEN` | medium | `.github/workflows/gold.yml` |

Đã cân nhắc nhưng không dùng (probe 29/11/2026):
- sjc.com.vn: Cloudflare challenge, trả 403.
- DOJI: `banggia.doji.vn` là trang quản trị nội bộ phải đăng nhập; XML cũ trả 404.
- BTMC: timeout.
- goldprice.org: 403. Yahoo: 429.

### 2) Data Stores

| Store | Role | Access layer | Key risk | Evidence |
|-------|------|--------------|----------|----------|
| actions/cache `gold-state-*` | State: baseline, thống kê ngày, vùng ngưỡng, bộ đếm thiếu dữ liệu, lần nhắc keepalive | `gold.load_state` / `save_state`, `policy.decide` | Bị xoá nếu 7 ngày không truy cập, khi đó bot gửi lại "Bắt đầu theo dõi". Miễn phí dưới 10 GB mỗi repo (theo tài liệu GitHub) | `gold.yml` |

### 3) Secrets and Credentials Handling

- `TELEGRAM_TOKEN` và `TELEGRAM_CHAT_ID` lưu trong GitHub Secrets. `.env` local đã được gitignore.
- Không có key nào hardcode trong code. Key vnappmob được xin động mỗi lần chạy.
- `permissions: contents: read`: bot không còn quyền ghi vào repo.

### 4) Reliability and Failure Behavior

- Timeout 15 giây cho mỗi request. Không có retry, vì lần chạy sau chỉ cách 15 phút.
- Fallback theo thứ tự ưu tiên, áp dụng riêng cho từng loại vàng.
- Kiểm tra dữ liệu: đơn vị bảng giavang.org phải là `x1000đ/lượng`. Giá nội địa phải nằm trong khoảng 10 triệu–1 tỷ, giá thế giới 500–20.000 USD, tỷ giá 10.000–100.000.
- Một loại vàng bị thiếu 2 lần liên tiếp thì gửi cảnh báo kèm lỗi của nguồn; khi có lại giá thì gửi tin báo đã phục hồi.
- So chéo độ mới: giá PNJ trên giavang.org phải khớp với API của PNJ, lệch thì thêm dòng ⚠️ vào tin (`sources._cross_check`).
- Log của Actions có một dòng trạng thái nguồn (`message.status_line`). Dòng này cố ý không in ngưỡng của người dùng vì log của repo public ai cũng xem được.

### 5) Observability for Integrations

- Lỗi nguồn hiện trong tin `test`, trong cảnh báo thiếu dữ liệu và khi chạy `preview`.
- Không có metrics.

### 6) Evidence

- `sources.py` (URL constants, `SOURCES`, `fetch_snapshot`)
- `policy.py:_availability`
- `.github/workflows/gold.yml`
