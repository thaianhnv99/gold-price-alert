# Architecture

## Core Sections (Required)

### 1) Architectural Style

- Primary style: cron job batch. Gồm 3 deep module (source → policy → message) và một entry point mỏng làm I/O.
- Why this classification: `policy.decide` là hàm thuần (không mạng, không đồng hồ, không file). `sources.fetch_snapshot` nhận một `fetch` có thể thay thế, nên test chạy được bằng fixture.
- Primary constraints:
  1. Không có server hay DB: state là một file JSON, được giữ giữa các lần chạy bằng actions/cache.
  2. Chạy trên runner GitHub: nguồn giá phải truy cập được từ IP nước ngoài.
  3. Lịch chạy của GitHub có thể trễ hoặc bị bỏ lỡ khi tải cao (theo tài liệu GitHub), nên tổng kết ngày dùng "lần chạy đầu tiên từ 18:00" chứ không đòi chạy đúng 18:00, và lịch có thêm lần 18:15, 18:30 để dự phòng khi lần 18:00 bị bỏ. Thực tế ngày 29–30/11/2026 lịch của GitHub gần như không chạy, nên cron-job.org gọi `workflow_dispatch` với mode `auto` mỗi 15 phút (9:00–18:45 giờ VN), còn lịch của GitHub giữ lại làm dự phòng.

### 2) System Flow

```text
cron/dispatch -> cache restore -> gold.main -> sources.fetch_snapshot -> policy.decide -> message.render_* -> send (Telegram) -> save_state -> cache save
```

1. Workflow khôi phục `state/` từ cache mới nhất có tiền tố `gold-state-`.
2. `fetch_snapshot` thử các nguồn theo thứ tự PNJ → giavang.org → vnappmob. Với mỗi loại vàng, lấy giá đầu tiên không bị cũ quá 2 giờ (PNJ không bị kiểm tra tuổi). Sau đó lấy giá thế giới từ gold-api.com và tỷ giá Vietcombank.
3. `decide` cập nhật thống kê trong ngày, theo dõi dữ liệu bị thiếu, so với baseline (giá lần báo trước), kiểm tra ngưỡng giá người dùng đặt, rồi quyết định có gửi bảng giá đầu ngày, tổng kết ngày và nhắc keepalive hay không.
4. `gold.main` gửi từng tin rồi ghi state.
5. Workflow lưu `state/` vào cache với key mới (`gold-state-<run_id>-<attempt>`).

### 3) Layer/Module Responsibilities

| Layer or module | Owns | Must not own | Evidence |
|-----------------|------|--------------|----------|
| Price source module | Adapter, đơn vị, fallback, kiểm tra giá bất thường, `Snapshot` | Luật báo | `sources.py` |
| Alert policy module | Ngưỡng thay đổi, ngưỡng giá, tổng kết, thiếu dữ liệu, keepalive, schema state v2 | I/O | `policy.py` |
| Alert message module | Toàn bộ chữ trong tin | Quyết định | `message.py` |
| Entry point | env, file, Telegram | Logic giá | `gold.py` |

### 4) Reused Patterns

| Pattern | Where found | Why it exists |
|---------|-------------|---------------|
| Ports & adapters cho nguồn giá (3 adapter + 2 nguồn thế giới) | `sources.SOURCES` | Nguồn có thể chết bất cứ lúc nào; có hai adapter thật thì seam mới có giá trị |
| Thay `fetch` khi test | `fetch_snapshot(fetch=...)`, `tests/test_sources.py:fake_fetch` | Test không cần mạng |
| Hàm quyết định thuần trả về state mới | `policy.decide` → `Decision(messages, state)` | Test được cả chuỗi lần chạy (`tests/test_policy.py:RunSequence`) |
| Cache key không ghi đè + restore theo tiền tố | `gold.yml` | actions/cache không cho sửa cache đã có |

### 5) Known Architectural Risks

- Dữ liệu SJC và DOJI phụ thuộc vào giavang.org (scrape HTML). Nếu trang đổi bố cục, parser sẽ ném lỗi (có kiểm tra đơn vị và khoảng giá hợp lệ) và chuyển sang vnappmob cho SJC. DOJI thì không có nguồn dự phòng.
- Giờ "Cập nhật lúc" của giavang.org trùng với giờ tải trang (probe 10:10 trả về 10:10), nên không dùng được để đo dữ liệu cũ. Thay vào đó, `sources._cross_check` so giá PNJ trên trang này với bảng giá gốc của PNJ và thêm dòng ⚠️ vào tin khi hai bên lệch nhau.
- Repo public: GitHub tắt lịch chạy sau 60 ngày không có hoạt động. Vì bot không còn commit, có thêm tin nhắc từ ngày 50 (`policy._keepalive`).

### 6) Evidence

- `gold.py:main`
- `sources.py:fetch_snapshot`, `sources.py:SOURCES`
- `policy.py:decide`
- `.github/workflows/gold.yml`
