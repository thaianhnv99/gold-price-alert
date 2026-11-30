# Testing Patterns

## Core Sections (Required)

### 1) Test Stack and Commands

- Primary test framework: `unittest` (stdlib), 31 test.
- Assertion/mocking tools: `unittest` assertions; thay `fetch` thủ công, không dùng thư viện mock.
- Commands:

```bash
python -m unittest discover -s tests -v       # toàn bộ
python -m unittest tests.test_policy -v       # một module
python gold.py preview                        # kiểm tra thủ công với nguồn thật, không gửi
# coverage: [TODO] chưa cấu hình
```

### 2) Test Layout

- `tests/test_sources.py`: parser với fixture thật, thứ tự ưu tiên, fallback, mọi nguồn cùng chết.
- `tests/test_policy.py`: chuỗi lần chạy theo thời gian (thay đổi cộng dồn, ngưỡng giá, bảng giá đầu ngày, tổng kết 18:00, sang ngày mới, thiếu dữ liệu rồi phục hồi, keepalive).
- `tests/test_message.py`: định dạng số và giờ, các trường bắt buộc trong tin, escape HTML, parse config.
- `tests/fixtures/`: response thật lấy ngày 29/11/2026 (giavang.org đã cắt chỉ còn h1 và 2 bảng).

### 3) Test Scope Matrix

| Scope | Covered? | Typical target | Notes |
|-------|----------|----------------|-------|
| Unit | yes | parser, `decide`, `render_*` | Không gọi mạng |
| Integration | thủ công | `python gold.py preview` / `test` | Gọi nguồn thật |
| E2E trên GitHub | thủ công | Actions → Gold price → Run workflow, mode `test` | Đã chạy 29/11/2026 (run 46235391353): đủ 6/6 giá và giá thế giới, tin đã tới nhóm Telegram |

### 4) Mocking and Isolation Strategy

- `fake_fetch(overrides)` ánh xạ URL sang bytes của fixture, hoặc một exception để giả lập nguồn lỗi.
- `decide` thuần nên mỗi test tự tạo state. `RunSequence` giữ state giữa các lần gọi.
- Common failure mode: khi nguồn đổi format, fixture không còn đại diện cho dữ liệu thật. Lúc đó cần lấy lại fixture.

### 5) Coverage and Quality Signals

- Coverage tool: `[TODO]`.
- Known gaps: `gold.send` và `gold.main` chưa có test tự động (đã chạy thử end-to-end với `send` được thay bằng lệnh in ra màn hình).

### 6) Evidence

- `tests/test_sources.py`, `tests/test_policy.py`, `tests/test_message.py`
- `.github/workflows/test.yml`
