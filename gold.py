import json
import os
import sys
import requests

TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
STATE = "gold_last.json"
API = "https://vapi.vnappmob.com/api"


def get_price():
    # Lấy API key (miễn phí) rồi gọi giá vàng SJC
    key = requests.get(f"{API}/request_api_key?scope=gold", timeout=15).json()["results"]
    r = requests.get(
        f"{API}/v2/gold/sjc",
        headers={"Authorization": f"Bearer {key}"},
        timeout=15,
    )
    r.raise_for_status()
    data = r.json()
    items = data["results"] if isinstance(data.get("results"), list) else [data]
    # Nếu có trường thời gian thì lấy bản ghi mới nhất
    for k in ("datetime", "date", "updated_at"):
        if all(k in i for i in items):
            items = sorted(items, key=lambda i: i[k])
            item = items[-1]
            break
    else:
        item = items[0]
    return {"buy": int(float(item["buy_1l"])), "sell": int(float(item["sell_1l"]))}


def send(text):
    r = requests.post(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        json={"chat_id": CHAT_ID, "text": text},
        timeout=15,
    )
    r.raise_for_status()


def main():
    cur = get_price()
    last = json.load(open(STATE)) if os.path.exists(STATE) else {}

    # Chạy với tham số "test" để gửi thử tin nhắn
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        send(f"Test OK\nSJC mua: {cur['buy']:,} | bán: {cur['sell']:,}")
        return

    if cur != last:
        diff = ""
        if last:
            d = cur["sell"] - last["sell"]
            diff = f"\nBán {'tăng' if d > 0 else 'giảm'}: {abs(d):,}"
        send(f"Giá vàng SJC thay đổi\nMua: {cur['buy']:,}\nBán: {cur['sell']:,}{diff}")
        json.dump(cur, open(STATE, "w"))


main()