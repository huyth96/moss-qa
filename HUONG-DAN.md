# Moss QA · Kiểm thử ứng dụng trên điện thoại thật

Moss QA quét các điện thoại Android đang cắm vào máy tính bằng cáp USB, mở app của bạn trên từng máy rồi bấm ngẫu nhiên các nút trên màn hình. Mỗi điện thoại có một hồ sơ riêng để theo dõi kết quả hằng ngày.

## Kết nối điện thoại

1. **Bật Tùy chọn nhà phát triển.** Mở **Cài đặt → Giới thiệu điện thoại** rồi bấm 7 lần vào **Số bản dựng**. Tên mục có thể khác một chút tùy hãng. Trên Xiaomi, Redmi và POCO, bấm vào **Phiên bản MIUI** hoặc **Phiên bản HyperOS**.
2. **Bật Gỡ lỗi USB** trong **Tùy chọn nhà phát triển**.
3. **Cắm cáp vào máy tính.** Mở khóa điện thoại, chọn **Cho phép** khi máy hỏi về gỡ lỗi USB. Đánh dấu **Luôn cho phép từ máy tính này** để lần sau không bị hỏi lại.

Máy sẽ hiện trong mục **Thiết bị** sau khoảng 10 giây. Bấm **Quét lại** nếu muốn thấy ngay.

**Xiaomi, Redmi và POCO** cần bật thêm **Gỡ lỗi USB (Cài đặt bảo mật)** trong cùng mục đó. Nếu không, máy sẽ chặn mọi thao tác bấm và lượt chạy bị ghi **Bỏ qua**. Một số máy OPPO, vivo và realme cũng có tùy chọn tương tự.

**Khóa màn hình** nên để là **Không** hoặc **Vuốt**. Moss QA không nhập mã PIN, hình vẽ hay mật khẩu. Máy đang khóa sẽ bị ghi **Bỏ qua**. Nếu bật **Đóng app và tắt màn hình khi chạy xong**, máy có mã PIN sẽ tự khóa sau mỗi app chạy theo lịch, nên các app sau trong ngày và lịch hôm sau đều bị bỏ qua. **Chạy tất cả** không bị ảnh hưởng vì mỗi máy chỉ tắt màn hình một lần ở cuối.

| Trạng thái | Ý nghĩa |
| --- | --- |
| Sẵn sàng | Có thể chạy ngay. |
| Chưa cấp quyền | Mở khóa điện thoại rồi chọn **Cho phép**. |
| Đang rút | Máy đã có hồ sơ nhưng hiện chưa cắm. |
| Lỗi | Đọc dòng hướng dẫn trên thẻ của máy đó. Thường chỉ cần rút cáp rồi cắm lại. |

## Hồ sơ từng máy

Lần đầu cắm một điện thoại, Moss QA tự tạo hồ sơ và đánh số 01, 02, 03… Rút ra cắm lại hoặc đổi sang cổng USB khác vẫn là hồ sơ đó.

Trong **Thiết bị**, bấm **Chạy** trên thẻ của một máy để thử các app chưa đạt hôm nay trên riêng máy đó. Số trên nút là số app còn thiếu.

Bấm **Hồ sơ** để:

- Đổi tên máy cho dễ nhớ. Mỗi máy một tên, không trùng với máy khác, kể cả máy đang ẩn.
- Xem số app đạt trong 14 ngày gần đây và kết quả từng app hôm nay.
- Mở ảnh và nhật ký của các lượt gần nhất.
- **Ẩn máy** nếu không dùng nữa. Lịch sử vẫn được giữ. Bấm **Hiện lại** ở cuối trang **Thiết bị** để dùng tiếp. Máy đã ẩn được bỏ khỏi danh sách **Chọn từng máy** của các app. Nếu đó là máy duy nhất được chọn cho một app, Moss QA sẽ nhắc bạn đổi máy trong **Cấu hình** trước.

## Chạy lần đầu

1. Chọn **Thêm ứng dụng**. Dán liên kết CH Play như `https://play.google.com/store/apps/details?id=com.example.app`, liên kết thử nghiệm như `https://play.google.com/apps/testing/com.example.app`, hoặc tên gói như `com.example.app`. Bạn cũng có thể bấm **Chọn app đã cài** để lấy từ một máy đang cắm.
   - **Thêm nhiều app một lần:** dán cả danh sách vào ô đó, mỗi dòng một link, rồi bấm **Thêm các ứng dụng**. Tất cả app trong danh sách dùng chung cấu hình bạn chọn bên dưới. App đã có sẵn được giữ nguyên.
2. Giữ nguyên kịch bản mặc định **Bấm ngẫu nhiên 15 lần** rồi lưu.
3. Nếu dùng bản thử nghiệm kín, người thử cần tự tham gia trên Google Play bằng tài khoản của điện thoại đó. Moss QA không tự đăng ký tham gia.
4. Chọn **Chạy ngay** rồi xem kết quả trong **Lịch sử**.

Khi máy đang chạy, đừng dùng điện thoại hoặc rút cáp. Nếu chọn **Đóng app và tắt màn hình khi chạy xong**, app được đóng sau mỗi lượt và màn hình tắt khi xong cả hàng đợi. Nếu bỏ chọn, app cuối cùng vẫn mở để bạn xem.

## Bấm ngẫu nhiên hoạt động thế nào?

Sau khi mở app, Moss QA đọc các nút trên màn hình, chọn ngẫu nhiên một nút, bấm rồi lặp lại cho đủ số lần. Nút chưa bấm được ưu tiên. Khi màn hình không còn nút mới, Moss QA cuộn xuống để tìm tiếp. Nhật ký ghi lại từng nút đã bấm.

- **Chỉ bấm trong app đang thử.** Nếu một nút mở ra app khác, Moss QA quay lại rồi bấm tiếp. Không quay lại được thì lượt đó báo **Lỗi**.
- **Tránh các nút rủi ro:** quảng cáo, mua và thanh toán, xóa, gửi, chia sẻ, đăng xuất, đánh giá, đăng nhập bằng Google hoặc Facebook, và ô nhập liệu.
- **Không đủ nút để bấm** thì lượt vẫn có thể đạt nếu app chạy bình thường. Thông báo ghi đúng số lần đã bấm.
- **Không bấm được lần nào** thì lượt đó được ghi **Bỏ qua**. Ví dụ, app chỉ hiện nút đăng nhập bằng Google. Hãy đăng nhập sẵn trên máy, hoặc xóa bước **Bấm ngẫu nhiên** nếu chỉ cần kiểm tra app mở được.
- **Màn hình không đọc được** của app thường thì Moss QA không bấm bừa mà quay lại màn hình trước.
- **App dạng web** mở trang của mình trong Chrome. Moss QA chỉ bấm trong trang đó và quay lại nếu một liên kết dẫn sang trang khác. Trên máy mới, hãy mở Chrome một lần và làm xong màn hình chào trước.
- **Mất kết nối giữa chừng** vì cáp lỏng hoặc adb khởi động lại thì Moss QA đợi máy nối lại rồi chạy tiếp. Mỗi máy được đợi tổng cộng 2 phút trong một lượt.
- **App tự đóng** mà Android không ghi lỗi thì Moss QA mở lại rồi bấm tiếp. Kết quả ghi số lần tự đóng. Nếu app bị văng hoặc bị treo, lượt đó báo **Lỗi**.

Công cụ nhận diện nút theo chữ và tên mà Android đọc được nên không thể đúng tuyệt đối. **Game làm bằng Godot, Unity và nhiều game khác tự vẽ nút** nên Android không đọc được. Khi đó Moss QA chạm điểm ngẫu nhiên ở vùng giữa màn hình và không biết mình chạm vào nút nào. Vì vậy:

- Dùng tài khoản thử, không dùng tài khoản có dữ liệu quan trọng hoặc thẻ thanh toán.
- Khai báo các điện thoại này là **thiết bị thử nghiệm** trong AdMob. Lượt bấm nhầm vào quảng cáo thật có thể ảnh hưởng tài khoản quảng cáo của bạn.

## Thiết lập kịch bản

Mỗi kịch bản có tối đa 30 bước, chạy lần lượt từ trên xuống. Để trống nếu chỉ cần kiểm tra app mở được.

| Bước | Cách dùng |
| --- | --- |
| Bấm ngẫu nhiên | Từ 1 đến 100 lần bấm. Cả kịch bản tối đa 200 lần. |
| Đợi | Chờ từ 1 đến 60 giây để màn hình tải xong. |
| Chạm | Chạm đúng một điểm. X tính từ trái sang phải, Y từ trên xuống dưới, từ 0 đến 100%. |
| Kiểm tra văn bản | Tìm một đoạn chữ trên màn hình, tối đa 120 ký tự, không phân biệt chữ hoa và chữ thường. Chữ vẽ trong ảnh hoặc trò chơi có thể không đọc được. |

Để lấy tọa độ cho bước **Chạm**, chạy thử một lần, vào **Cấu hình**, bấm biểu tượng ảnh ở bước đó rồi chọn vị trí trên ảnh của lượt trước. Thao tác này chỉ điền số, chưa chạm vào điện thoại. Mỗi điện thoại có tỷ lệ màn hình khác nhau, nên cùng một tọa độ có thể rơi vào chỗ khác.

## Chọn máy và số máy chạy cùng lúc

- **Tất cả máy đang cắm** là mặc định. Mỗi lượt dùng những máy sẵn sàng lúc bắt đầu.
- **Chọn từng máy** nếu chỉ muốn chạy trên một số máy. Máy đã chọn nhưng chưa sẵn sàng sẽ được ghi **Bỏ qua**.
- **Số máy chạy cùng lúc** từ 1 đến 30. Ví dụ, có 8 máy và đặt 3 thì chạy ba nhóm lần lượt 3, 3 và 2 máy.

Lựa chọn trong **Chạy ngay** chỉ dùng cho lượt đó. Muốn lưu cho app và lịch tự động, vào **Cấu hình**.

## Chạy tất cả app và chạy bù

1. Mở **Tất cả app → Cấu hình chung** để đặt mục tiêu mỗi ngày, máy, số máy chạy cùng lúc và kịch bản dùng chung.
2. Bấm **Chạy tất cả**. Kiểm tra danh sách app và tổng số lượt ở cuối cửa sổ, rồi chọn **Bắt đầu**. Mỗi máy thử lần lượt từng app. Bỏ dấu **Lưu cấu hình chung cho lần sau** nếu chỉ muốn thay đổi tạm thời.
3. Xem bảng kết quả. Mỗi cột là một máy, số trên cột là số hồ sơ. Số này cũng đứng trước tên máy trong **Thiết bị** và trong danh sách chọn máy. Bấm vào một ô để xem lý do hoặc chạy lại riêng ô đó.

| Chế độ | Lượt được chọn trong ngày hôm nay |
| --- | --- |
| **Chưa đạt** | Mặc định. Chọn máy chưa thử và máy từng lỗi, bị bỏ qua hoặc bị dừng mà chưa đạt. |
| **Chạy bù lỗi** | Chỉ chọn máy đã thử nhưng chưa đạt. Bỏ qua máy xanh và máy chưa thử. |
| **Kể cả đã đạt** | Chạy lại tất cả app trên các máy bạn chọn. |

Chạy bù chỉ làm trên máy đang cắm. Số trên nút **Chạy bù** là số lượt làm được ngay. Lịch tự động vẫn dùng cấu hình riêng của từng app.

## Khi nào một ngày được tính đạt?

Một app đạt ngày khi đủ số máy trong **Mục tiêu mỗi ngày** cùng xanh trong ngày đó. Mặc định là 12 máy. Nếu bạn có ít điện thoại hơn, hãy đổi số này trong **Cấu hình chung**. Đổi mục tiêu sẽ tính lại các ngày chạy trên điện thoại. Lịch và báo cáo ghi rõ mục tiêu của từng ngày, ví dụ 5/12.

Kết quả của mọi lượt trong ngày được cộng theo từng máy. Mỗi máy chỉ cần đạt một lần. Nếu máy đã xanh rồi chạy lại bị lỗi, ô vẫn xanh và lỗi mới vẫn có trong **Lịch sử**. Khi hiện **Thiếu máy**, mọi điện thoại đang có đều đã đạt nhưng chưa đủ mục tiêu.

## Mở ứng dụng và tự cài khi thiếu

Moss QA mở phiên bản đang có trên máy, không vào CH Play để tìm bản mới.

Nếu máy chưa có app, bật **Tự cài** để cài ứng dụng miễn phí từ CH Play. Hãy đăng nhập CH Play trên điện thoại trước. Công cụ chờ tối đa 5 phút. Nếu tắt tự cài hoặc không cài được, lượt đó được ghi **Bỏ qua**. Moss QA không tải APK ngoài, không thanh toán và không xác minh tài khoản thay bạn.

Nếu app bắt buộc cập nhật và bạn đã bật **Tự cài**, Moss QA mở đúng trang của app trên CH Play, bấm **Cập nhật** một lần, chờ tối đa 15 phút rồi chạy lại. App không bắt buộc cập nhật thì Moss QA giữ nguyên bản đang cài. Nhiều game còn tải thêm dữ liệu ở lần mở đầu. Khi màn hình hiện phần trăm đang tải, Moss QA chờ tối đa 15 phút rồi mới bấm tiếp. Nếu CH Play chưa có bản mới hoặc hỏi thêm điều gì, lượt đó báo **Lỗi** kèm lý do. Khi đó, vào **Tất cả app**, bấm ô của app trên máy đó rồi chọn **Trang CH Play** để tự cập nhật.

## Lịch 14 ngày

- Bật lịch trong **Cấu hình**. Ngày bắt đầu là ngày 1.
- Giữ Moss QA mở, máy tính thức và điện thoại cắm sẵn. Nếu mở muộn hơn giờ hẹn, lịch vẫn chạy trong ngày khi rảnh. Ngày đã qua không được chạy bù.
- Đến giờ mà chưa có điện thoại nào sẵn sàng thì lịch chờ bạn cắm máy trong ngày. Lịch bắt đầu khoảng 1 phút sau khi máy cuối cùng sẵn sàng, để bạn kịp cắm đủ máy. Máy cắm sau khi lượt đã bắt đầu thì không được tính vào lượt đó.
- App chỉ chạy trên các máy đã chọn thì bắt đầu ngay khi đủ những máy đó. Nếu đến giờ mới có một phần, lịch chạy khi đã hơn 1 phút không có máy nào cắm thêm, máy còn thiếu được ghi **Bỏ qua**. Hãy cắm đủ máy trước giờ hẹn.
- Dòng màu vàng ở đầu trang cho biết app nào đang chờ và chờ máy nào.
- Nên để khóa màn hình là **Không** hoặc **Vuốt**. Máy có mã PIN tự khóa sau mỗi app chạy theo lịch, nên các app sau sẽ bị bỏ qua.
- App đã có lượt chạy trong ngày thì lịch bỏ qua app đó, kể cả khi bạn chạy tay trên một máy, gặp lỗi hoặc đã dừng. Để làm tiếp, bấm **Chạy tất cả** (chế độ **Chưa đạt**) hoặc **Chạy tiếp** ở hàng của app. **Chạy bù** chỉ thử lại máy bị lỗi, bị bỏ qua hoặc đã dừng.

## Dừng và xử lý lỗi

Bấm **Dừng lượt** rồi đợi thao tác đang chạy kết thúc. Dừng lượt không hủy yêu cầu cài đặt đã gửi đến CH Play.

- **Không thấy máy.** Thử cáp khác, vì nhiều cáp chỉ sạc mà không truyền dữ liệu. Kiểm tra **Gỡ lỗi USB** còn bật rồi bấm **Quét lại**.
- **Máy chặn điều khiển qua USB.** Bật **Gỡ lỗi USB (Cài đặt bảo mật)** trong **Tùy chọn nhà phát triển**.
- **Máy đang khóa.** Mở khóa màn hình rồi chạy lại. Nên đổi khóa màn hình sang **Không** hoặc **Vuốt**.
- **Mất kết nối USB.** Cắm lại cáp rồi **Chạy bù**. Nếu hay bị khi cắm nhiều máy, dùng bộ chia USB có nguồn riêng.
- **Không tìm thấy adb.** Chạy lại `build.cmd` để tải adb rồi mở lại Moss QA.
- **Lỗi khác.** Vào **Hướng dẫn**, bấm **Xuất log báo lỗi** rồi gửi tệp trên Desktop cho người phụ trách.
- **Không tìm thấy chữ.** Kiểm tra ngôn ngữ của máy và thêm thời gian đợi trước bước kiểm tra.

Moss QA dùng chung kết nối với Android Studio và scrcpy, nên có thể mở cùng lúc.

## Đọc và lưu báo cáo

Trong **Ghi chú**, ghi các bước tái hiện lỗi, kết quả mong đợi và kết quả thực tế. Chọn **Xuất báo cáo** để tạo báo cáo HTML, tệp CSV và bản sao ảnh, nhật ký.

Dán `%LOCALAPPDATA%\MossQA` vào thanh địa chỉ File Explorer để mở thư mục dữ liệu. Tệp `mossqa.sqlite3` lưu cấu hình, hồ sơ máy, lịch sử và ghi chú. Thư mục `runs` chứa ảnh và nhật ký gốc. Mỗi báo cáo nằm trong một thư mục riêng tại `reports`. Trước khi chia sẻ, kiểm tra nội dung nhạy cảm rồi gửi cả thư mục của lần xuất.


