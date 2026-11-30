# Technology Stack

## Core Sections (Required)

### 1) Runtime Summary

| Area | Value | Evidence |
|------|-------|----------|
| Primary language | Python (4 module + 3 file test) | `gold.py`, `sources.py`, `policy.py`, `message.py`, `tests/` |
| Runtime + version | Python 3.12 trên GitHub Actions. Test cũng chạy được trên 3.15 local | `.github/workflows/gold.yml`, `.github/workflows/test.yml` |
| Package manager | Không cần: chỉ dùng thư viện chuẩn | `import` trong các module; workflow không còn `pip install` |
| Module/build system | Không có. Chạy script trực tiếp | `gold.py` docstring |

### 2) Production Frameworks and Dependencies

| Dependency | Version | Role in system | Evidence |
|------------|---------|----------------|----------|
| `urllib.request` (stdlib) | theo runtime | HTTP tới các nguồn giá và Telegram | `sources.py:http_get`, `gold.py:send` |
| `json`, `xml.etree`, `re`, `html` (stdlib) | theo runtime | Parse JSON (PNJ, vnappmob, gold-api), XML (Vietcombank), HTML (giavang.org) | `sources.py` |
| GitHub Actions `actions/cache/restore@v4`, `actions/cache/save@v4` | v4 | Lưu state giữa các lần chạy | `.github/workflows/gold.yml` |

### 3) Development Toolchain

| Tool | Purpose | Evidence |
|------|---------|----------|
| `unittest` (stdlib) | Test | `tests/test_*.py` |
| GitHub Actions workflow `Tests` | Chạy test mỗi lần push hoặc mở PR | `.github/workflows/test.yml` |
| Linter / formatter | Chưa có `[TODO]` | scan "LINTING": none found |

### 4) Key Commands

```bash
# install: không cần
python -m unittest discover -s tests -v   # test
python gold.py preview                    # in ra tin sẽ gửi, không gửi, không lưu state
python gold.py test                       # gửi tin thử lên Telegram (cần TELEGRAM_TOKEN, TELEGRAM_CHAT_ID)
python gold.py                            # chạy thật
```

### 5) Environment and Config

| Biến | Bắt buộc | Mặc định | Ở đâu trên GitHub |
|------|----------|----------|-------------------|
| `TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID` | khi gửi tin | — | Secrets |
| `CHANGE_THRESHOLD` (áp cho mọi loại vàng trong bảng, cả giá mua và bán) | không | 200000 | Variables |
| `PRICE_ALERTS`: mỗi dòng một ngưỡng `<SJC|PNJ|DOJI> <miếng|nhẫn> <mua|bán> <>=|<=> <giá đồng/lượng>`. Sai cú pháp thì job dừng | không | tắt | Variables |
| `LAST_COMMIT_AT` | không | — | do workflow tự đặt bằng `git log -1 --format=%cI` |
| `STATE_PATH` | không | `state/gold_state.json` | — |

- Deployment/runtime constraints: chạy trên `ubuntu-latest` (IP nước ngoài). Đã xác minh PNJ, giavang.org và gold-api.com truy cập được từ runner (run 46235391353, 29/11/2026: `giá 6/6, thế giới có`).

### 6) Evidence

- `gold.py:load_config`, `gold.py:STATE_PATH`
- `.github/workflows/gold.yml` (env của bước "Run script")
- `.github/workflows/test.yml`
