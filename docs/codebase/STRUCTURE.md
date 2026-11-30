# Codebase Structure

## Core Sections (Required)

### 1) Top-Level Map

| Path | Purpose | Evidence |
|------|---------|----------|
| `gold.py` | Entry point: đọc config/state, gọi 3 module, gửi Telegram, lưu state | `gold.py:main` |
| `sources.py` | Price source module: các adapter nguồn giá, chuẩn hoá về đồng/lượng, fallback, giá thế giới | `sources.py:fetch_snapshot` |
| `policy.py` | Alert policy module: quyết định gửi tin gì (thay đổi, ngưỡng, tổng kết, thiếu dữ liệu, nhắc keepalive) | `policy.py:decide` |
| `message.py` | Alert message module: soạn nội dung Telegram HTML | `message.py:render_*` |
| `tests/` | Test `unittest` và fixture lấy từ dữ liệu thật (29/11/2026) | `tests/fixtures/` |
| `.github/workflows/gold.yml` | Lịch chạy, cache state | — |
| `.github/workflows/test.yml` | Chạy test khi push hoặc mở PR | — |
| `state/` (không commit) | `gold_state.json`, được khôi phục và lưu bằng actions/cache | `.gitignore` |
| `GLOSSARY.md` | Thuật ngữ domain | — |
| `docs/codebase/` | Tài liệu này | — |

### 2) Entry Points

- Main runtime entry: `gold.py` (`if __name__ == "__main__"`, nên import được trong test).
- Modes: để trống (lịch của GitHub) và `auto` (cron-job.org) là chạy thật, im lặng khi không có gì để báo; `run` như vậy nhưng luôn trả lời; `test`; `demo` gửi một tin báo giá thử với giá cũ giả lập (`policy.demo_state`), không ghi state; `preview` (`gold.py:MODES`).
- How entry is selected: input `mode` của `workflow_dispatch` được truyền qua env `MODE` (`gold.yml`).

### 3) Module Boundaries

| Boundary | What belongs here | What must not be here |
|----------|-------------------|------------------------|
| `sources.py` | URL, format, đơn vị của từng nguồn; thứ tự ưu tiên; kiểm tra giá bất thường và dữ liệu cũ | Quyết định có báo hay không; chuỗi tin nhắn |
| `policy.py` | Luật báo, schema state | Mạng, đồng hồ hệ thống, file |
| `message.py` | Định dạng số, giờ, emoji, escape HTML | Luật báo, mạng |
| `gold.py` | I/O: env, file state, gửi Telegram | Logic giá |

### 4) Naming and Organization Rules

- File naming pattern: snake_case, mỗi file là một module domain (`sources`, `policy`, `message`).
- Directory organization pattern: phẳng ở gốc; test nằm trong `tests/test_<module>.py`.
- Import: import tuyệt đối theo tên module (`from sources import ...`); `python -m unittest` đưa thư mục gốc vào `sys.path`.

### 5) Evidence

- `docs/codebase/.codebase-scan.txt` (DIRECTORY TREE)
- `gold.py`, `sources.py`, `policy.py`, `message.py`
- `.gitignore`
