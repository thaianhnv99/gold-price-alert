# Codebase Concerns

## Core Sections (Required)

### 1) Top Risks (Prioritized)

| Severity | Concern | Evidence | Impact | Suggested action |
|----------|---------|----------|--------|------------------|
| high | Chưa xác minh PNJ và giavang.org truy cập được từ runner GitHub | Probe chỉ chạy từ máy local | Có thể thiếu giá ngay lần chạy đầu | Chạy workflow mode `test` và xem dòng "Lỗi nguồn" |
| medium | DOJI chỉ có một nguồn (giavang.org, scrape) | `sources.SOURCES` | Trang đổi bố cục thì mất giá DOJI (sẽ có cảnh báo) | Chấp nhận; cập nhật parser khi cần |
| medium | PNJ là endpoint nội bộ, không có tài liệu | `sources.PNJ_URL` | Có thể đổi bất cứ lúc nào | Fallback sang giavang.org đã có sẵn |
| medium | Repo public: lịch chạy bị tắt sau 60 ngày không hoạt động | Tài liệu GitHub; bot không còn commit | Bot ngừng chạy mà không báo | Tin nhắc từ ngày 50 (`policy._keepalive`) |
| low | Kiểm tra dữ liệu cũ không có tác dụng với giavang.org | Giờ "Cập nhật lúc" bằng giờ tải trang | Trang đứng giá thì khó phát hiện | Đã có so chéo với bảng giá PNJ (`sources._cross_check`). Ngay sau khi PNJ đổi giá có thể có cảnh báo giả trong vài phút |

### 2) Technical Debt

| Debt item | Why it exists | Where | Risk if ignored | Suggested fix |
|-----------|---------------|-------|-----------------|---------------|
| Chưa có linter/formatter | — | — | Thấp | ruff, nếu bạn đồng ý cài |
| State v1 (`gold_last.json`) bị bỏ qua chứ không migrate | Chưa từng có trên remote | `policy.decide` | Không có | — |

### 3) Security Concerns

| Risk | OWASP category | Evidence | Current mitigation | Gap |
|------|----------------|----------|--------------------|-----|
| Script injection qua input `mode` | A03 | `gold.yml` | Đã sửa: truyền qua env `MODE`, có dấu ngoặc kép; `gold.py` chỉ nhận `test`/`preview` | — |
| HTML injection vào tin Telegram từ thông báo lỗi của nguồn | A03 | `message._errors` | `html.escape` | — |
| Quyền của token workflow | A01 | `gold.yml` | `contents: read` | — |

### 4) Performance and Scaling Concerns

| Concern | Evidence | Current symptom | Scaling risk | Suggested improvement |
|---------|----------|-----------------|-------------|-----------------------|
| 6 request HTTP mỗi lần chạy, gọi tuần tự | `fetch_snapshot` | Khoảng vài giây | Thấp | — |
| Một cache entry vài KB mỗi lần chạy, khoảng 38 lần/ngày | `gold.yml` | — | Entry cũ hết hạn sau 7 ngày, còn rất xa giới hạn 10 GB | — |
| Vietcombank giới hạn 1 request / 5 phút | ghi chú trong XML | — | Nhịp 15 phút vẫn ổn | Đừng chạy tay dồn dập |

### 5) Fragile/High-Churn Areas

| Area | Why fragile | Churn signal | Safe change strategy |
|------|-------------|-------------|----------------------|
| `sources.parse_giavang_org` | Scrape HTML, dựa vào heading "miếng"/"nhẫn" và dòng "Đơn vị" | Mới viết | Lấy lại fixture → sửa parser → chạy test |
| `.github/workflows/gold.yml` | Cache, cron | Sửa ở cả 3 lần thay đổi | Chạy tay mode `test` sau mỗi lần sửa |

### 6) `[ASK USER]` Questions

Đã trả lời (29/11/2026): ngưỡng thay đổi chỉ áp cho vàng miếng SJC; ngưỡng giá áp được cho cả nhẫn và giá mua (`PRICE_ALERTS`).

1. [ASK USER] Có muốn được báo cả khi giá **quay về** bên trong ngưỡng không? Hiện tại chỉ báo lúc vượt qua ngưỡng.

### 7) Evidence

- `docs/codebase/.codebase-scan.txt`
- `sources.py`, `policy.py`, `message.py`, `.github/workflows/gold.yml`
