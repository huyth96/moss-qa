# Moss QA

Công cụ Windows để kiểm thử ứng dụng Android trên điện thoại thật cắm USB. Cắm bao nhiêu máy thì chạy song song bấy nhiêu máy.

- Tự nhận điện thoại đã bật gỡ lỗi USB, mỗi máy một hồ sơ và lịch sử riêng.
- Tự cài app còn thiếu từ CH Play, mở app rồi bấm ngẫu nhiên các nút. Tránh quảng cáo, nút mua, xóa, gửi và đăng xuất.
- Theo dõi kết quả theo app, theo máy, theo ngày. Có lịch 14 ngày, chạy bù và xuất báo cáo.

Cách dùng chi tiết: [HUONG-DAN.md](HUONG-DAN.md).

## Cài lần đầu

Cần Windows 10 hoặc 11 (64-bit) và [Git](https://git-scm.com/download/win).

```powershell
git clone https://github.com/huyth96/moss-qa.git
cd moss-qa
.\build.cmd
```

`build.cmd` tự lo phần còn lại: tìm Python (hoặc hỏi để cài), cài thư viện, tải adb nếu máy chưa có, build, kiểm tra, tạo lối tắt trên Desktop rồi mở app.

## Cập nhật

Bấm đúp **cap-nhat.cmd**. Lệnh này chạy `git pull` rồi build lại. Bạn cũng có thể tự chạy:

```powershell
git pull
.\build.cmd
```

- Lịch sử, cấu hình và hồ sơ máy nằm ở `%LOCALAPPDATA%\MossQA`, ngoài thư mục mã nguồn, nên cập nhật không làm mất.
- Nếu build lỗi, bản đang dùng vẫn giữ nguyên.
- Nếu Moss QA đang chạy thử, lệnh sẽ báo bạn đợi, không tự tắt giữa chừng.
- Nếu `git pull` báo có tệp đã sửa và bạn không cần giữ phần sửa đó, chạy `git stash` rồi cập nhật lại.

## Khi gặp lỗi

1. Trong Moss QA, mở **Hướng dẫn** rồi bấm **Xuất log báo lỗi**. Tệp `MossQA-log-….zip` được lưu trên Desktop.
2. Mở tệp xem qua ảnh, sau đó gửi riêng cho người phụ trách, kèm một câu mô tả bạn đang làm gì khi gặp lỗi.

Tệp log gồm kết quả và nhật ký 3 ngày gần đây, phiên bản đang dùng, danh sách điện thoại (số hồ sơ, model, Android), cấu hình chung, cùng ảnh và chữ trên màn hình của các lượt chưa đạt hoặc bấm được quá ít. Số serial, tên máy bạn đặt, tên tài khoản Windows, email và nội dung gõ vào ô nhập được bỏ ra. Tên app, chữ của bước **Kiểm tra văn bản** và những gì hiện trong ảnh thì vẫn còn, nên hãy **gửi riêng, đừng đăng lên phần Issues**.

## Sửa lỗi và đẩy bản mới

```powershell
# sửa mã, rồi chạy test và build thử
.\build.cmd -Test

# tăng VERSION trong version.py, sau đó
git add -A
git commit -m "Sửa lỗi …"
git push
```

Mỗi lần push, GitHub Actions chạy lại toàn bộ test và build trên một máy Windows sạch. Thấy dấu xanh ở tab **Actions** rồi hãy báo mọi người cập nhật.

Trong tệp log của người dùng, dòng đầu của `thong-tin.txt` ghi phiên bản và mã commit. `luot/*.txt` là nhật ký từng app, `luot/*.xml` là màn hình tool nhìn thấy lúc bị lỗi. Có thể đưa tệp `.xml` đó vào `monkey.choose()` trong một test để tái hiện lỗi mà không cần điện thoại.

| Tệp | Việc |
| --- | --- |
| `phone_adb.py` | Tìm adb, quét máy, gửi lệnh |
| `devices.py` | Mở app, đọc màn hình, bấm, quay lại, chụp ảnh |
| `monkey.py` | Chọn nút an toàn để bấm |
| `web_tab.py` | App dạng web mở trong Chrome |
| `play_install.py` | Cài app từ CH Play |
| `engine.py`, `db.py`, `daily.py` | Hàng đợi, lịch, dữ liệu, tính ngày đạt |
| `ui.js`, `index.html`, `style.css` | Giao diện |
| `reader/` | Chương trình đọc màn hình chạy tạm trên điện thoại (`screen.jar`). Chỉ cần build lại khi sửa `Screen.java` |
