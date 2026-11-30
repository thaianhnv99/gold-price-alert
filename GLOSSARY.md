# Glossary

**Quote**: giá mua và bán của một loại vàng tại một hãng, kèm nguồn và giờ cập nhật. Đơn vị luôn là đồng/lượng. Khoá dạng `SJC/mieng`, `PNJ/nhan`.

**Snapshot**: tất cả Quote lấy được trong một lần chạy, kèm giá thế giới và lỗi của từng nguồn.

**Price source module** (`sources.py`): nơi duy nhất biết URL, format và đơn vị của từng nguồn. Thử các nguồn theo thứ tự ưu tiên và trả về một Snapshot.

**Baseline**: Snapshot tại lần báo thay đổi gần nhất. Mức "tăng/giảm so với lần trước" luôn tính so với Baseline, nên những thay đổi nhỏ cộng dồn lại vẫn sẽ được báo.

**Change alert**: tin gửi khi giá mua hoặc bán của **bất kỳ loại vàng nào trong bảng** (4 hãng × miếng/nhẫn) lệch khỏi Baseline từ `CHANGE_THRESHOLD` trở lên (mặc định trong code 200.000đ, repo đặt 500.000đ). Dòng tiêu đề ưu tiên vàng miếng SJC nếu nó cũng đổi.

**Price limit**: ngưỡng giá do người dùng đặt trong `PRICE_ALERTS`, áp được cho bất kỳ hãng, loại vàng và chiều mua/bán nào, ví dụ `SJC nhẫn mua <= 128.000.000`. Chỉ báo một lần khi giá vượt qua ngưỡng, không báo lại khi giá vẫn đứng ở bên kia ngưỡng.

**Freshness note**: dòng ⚠️ trong tin khi giá PNJ trên giavang.org khác với bảng giá gốc của PNJ, tức là giá SJC/DOJI lấy từ giavang.org có thể chưa cập nhật.

**Morning board**: bảng giá đầu ngày ở lần chạy đầu tiên từ 9:00 (trước 18:00), so với lần báo trước. Nếu cùng lúc có biến động hay chạm ngưỡng thì gộp vào tin này.

**Daily summary**: tin tổng kết ở lần chạy đầu tiên từ 18:00, gồm giá mở cửa/chốt, cao/thấp trong ngày và số cảnh báo đã gửi.

**Premium**: giá bán vàng miếng SJC trừ giá thế giới quy đổi ra đồng/lượng (USD/oz × 1,20565 × tỷ giá bán của Vietcombank).

**Missing data warning**: cảnh báo khi một loại vàng hoặc giá thế giới không lấy được 2 lần chạy liên tiếp.

**Alert policy module** (`policy.py`): quyết định gửi những tin nào và state mới là gì. Không đụng tới I/O.

**Alert message module** (`message.py`): soạn nội dung tin Telegram.
