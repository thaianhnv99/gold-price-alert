# Coding Conventions

## Core Sections (Required)

### 1) Naming Rules

| Item | Rule | Example | Evidence |
|------|------|---------|----------|
| Files | snake_case, tên theo khái niệm domain | `sources.py`, `policy.py` | gốc repo |
| Functions/methods | snake_case. Parser tên `parse_<nguồn>`, hàm soạn tin tên `render_<loại>`, hàm nội bộ có `_` ở đầu | `parse_pnj`, `render_summary`, `_roll_day` | `sources.py`, `message.py`, `policy.py` |
| Types | PascalCase, dataclass | `Quote`, `Snapshot`, `Config`, `Decision` | `sources.py`, `policy.py` |
| Product keys | `"<HÃNG>/<mieng|nhan>"` | `"SJC/mieng"`, `"DOJI/nhan"` | `sources.KEYS` |
| Constants/env vars | UPPER_CASE | `MAX_AGE`, `PRICE_ABOVE` | `sources.py`, `gold.py` |

### 2) Formatting and Linting

- Formatter / linter: chưa cấu hình `[TODO]`.
- Kiểu code hiện có: type hints kèm `from __future__ import annotations`, dấu `"`, tối đa khoảng 110 ký tự mỗi dòng.

### 3) Import and Module Conventions

- stdlib trước, module nội bộ sau.
- Hướng phụ thuộc: `gold` → `policy` → `message` → `sources`. `sources` không import module nội bộ nào.

### 4) Error and Logging Conventions

- Error strategy by layer: lỗi của từng nguồn được bắt trong `fetch_snapshot`, ghi vào `Snapshot.errors` và không làm dừng job. Lỗi gửi Telegram được ném ra để job fail.
- Đơn vị: mọi giá bên ngoài `sources.py` đều là `int` đồng/lượng.
- Sensitive-data: token Telegram chỉ được đọc trong `gold.send`. `urllib` không đưa URL vào thông báo lỗi.
- Nội dung động trong tin nhắn (thông báo lỗi, nhãn) phải đi qua `html.escape` vì tin dùng `parse_mode=HTML`.

### 5) Testing Conventions

- `tests/test_<module>.py`, dùng `unittest`.
- Không gọi mạng: dùng `fake_fetch` với fixture thật trong `tests/fixtures/`.
- Test policy chạy theo chuỗi thời gian bằng `RunSequence`.

### 6) Evidence

- `sources.py`, `policy.py`, `message.py`, `gold.py`
- `tests/test_sources.py:fake_fetch`, `tests/test_policy.py:RunSequence`
