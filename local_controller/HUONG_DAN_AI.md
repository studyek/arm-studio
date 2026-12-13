# Arm Studio: nhận diện bút chì, tẩy và gắp thả

Ứng dụng chạy trực tiếp bằng PyQt5 trên máy tính. Mở shortcut **Arm Studio** ở Desktop hoặc `CHAY_ROBOT.cmd`. Đóng phiên app cũ trước khi mở bản cập nhật. Không cần nạp lại UNO nếu đang dùng firmware `READY REPO1`; không dùng firmware SORTER1 cũ.

## 1. Thử phần mềm trước, chưa nối robot

1. Bật **Mô phỏng**.
2. Vào **Camera & AI**, cuộn xuống phần Nhận diện & gắp thả.
3. Bấm **Nạp ví dụ mô phỏng**. Đây là vật giả, không phải AI nhận diện ảnh thật.
4. Bấm **Xem chuỗi đã chọn**: xem từng lệnh trước khi chạy.
5. Bấm **Gắp 1 vật**. Xem trạng thái từng bước và đồ thị sáu góc lệnh.
6. Thử **Tạm dừng giữa bước**, **Tiếp tục**, **DỪNG/Esc**. Tạm dừng chờ hoàn tất bước hiện tại; DỪNG ngắt bước đang chạy và khóa chuyển động. Đỡ tay trước khi tắt lực giữ.

Mô phỏng không mở cổng COM, không tính vào kết quả gắp thật. Tắt mô phỏng sẽ khôi phục cấu hình thật trước đó.

## 2. Chuẩn bị camera và kiểm tra AI

1. Tắt đầu ra servo, cố định ESP32-CAM phía trên bàn. Dùng mặt bàn nhám, màu đều, đủ sáng và giữ ánh sáng ổn định. Chỉnh nét trước khi hiệu chuẩn.
2. Nhập `http://IP-camera/capture`, bấm **Kết nối camera**. Máy tính và camera phải cùng mạng LAN. App tự lấy ảnh, không cần bấm chụp liên tục.
3. Đưa tay về tư thế quan sát không che vùng gắp, dọn vật khỏi bàn rồi bấm **Lấy nền trống**. Bước này chỉ chụp ảnh nền, không chạy servo.
4. Bấm **Hiệu chuẩn bàn**. Chọn bốn dấu theo chu vi trên ảnh đóng băng; nhập tọa độ thật của từng dấu bằng **cm**. Gốc là tâm trục đế, +Y theo hướng tay tại góc đế chuẩn, +X sang phải. Dùng thước đo thật; kích thước file in không thay thế được tọa độ gá camera và robot trên bàn.
5. Đặt bút chì và tẩy tách rời vào vùng đã đánh dấu, bấm **Nhận diện**. Kiểm tra nhãn, khung, tọa độ tâm và hướng. Tâm/hướng lấy bằng tách vật khỏi nền trong khung AI, không mặc định tâm hình chữ nhật là điểm gắp.
6. Nếu camera/độ phân giải/ánh sáng thay đổi: hiệu chuẩn và lấy nền lại. Nền chỉ giữ trong phiên chạy, cần chụp lại sau khi mở app.

Model đóng gói là **YOLO-World v2 small** với từ vựng `pencil`, `eraser` đã lưu. Chạy CPU, không gọi dịch vụ AI và không tải model trong lúc vận hành. Model chưa được huấn luyện/đánh giá trên bút và tẩy của bạn; nhận sai thì chưa xác nhận mục vision. Màu ảnh sai, vật quá nhỏ, bóng đổ hoặc mặt bàn nhiều họa tiết làm giảm chất lượng nhận diện. AI không khắc phục được kẹp trượt.

## 3. Ghi tư thế và kiểm tra cơ khí

Hiện kẹp còn yếu và trượt: tiếp tục chỉnh cơ khí/đệm chống trượt và thử giữ vật bằng điều khiển tay. Servo không nóng không đồng nghĩa đã đủ lực giữ. Tăng biên độ góc không tự làm tăng mô-men.

1. Tắt mô phỏng, kết nối UNO. Kiểm tra giới hạn và mốc mở/giữ của hai vật bằng tab **Điều khiển**.
2. Đỡ tay, bật các khớp với góc ban đầu đã thử. Di chuyển từng khớp đến tư thế quan sát; khi tay dừng, bấm **Ghi tư thế quan sát**.
3. Di chuyển tay tới vị trí thả nằm trong hộp bút, chọn **Bút chì**, bấm **Ghi tư thế tại hộp**. Làm tương tự cho **Tẩy**. Nút ghi chỉ lưu góc hiện tại.
4. Kiểm tra tư thế tiếp cận vật ở từng khoảng cách sẽ sử dụng. Khóa bảng gốc là 15–26 cm. App mặc định dùng `khoảng cách từ tâm đế + bù khoảng cách`, bù ban đầu +1 cm theo bước hiệu chỉnh của tác giả. Đây là điểm xuất phát cần đo và chỉnh; **không phải số đo đã xác nhận cho robot của bạn**.
5. Nếu tư thế bảng gốc không đúng tại một hàng: chỉnh từng khớp bằng tay, chọn vật và khóa cm tương ứng rồi **Ghi tư thế tiếp cận vật**. Chỉ ghi khi tay dừng và kẹp đang mở. Các khớp tiếp cận được lưu, còn đế và kẹp do chuỗi điều khiển riêng.
6. Thử đường đi quan sát → căn đế → tiếp cận → giữ → hộp → thả → quan sát từng bước bằng điều khiển tay. Bảng góc không kiểm tra va chạm bằng mô hình 3D và không biết khớp đã thực sự tới đích.
7. Tắt đầu ra, vào **Thiết lập tự động** để nhập góc đế chuẩn, chiều quay, bù khoảng cách, chiều cao/ vị trí chiếu camera. Nếu dùng bù chiều cao, đo cả chiều cao vật trong cấu hình `data/repo_config.json` khi app đã đóng; giá trị ban đầu bút 0.7 cm, tẩy 1.2 cm chỉ là giả định.
8. Với vật nằm nhiều hướng, thử và hiệu chuẩn khớp xoay kẹp, góc chuẩn/chiều xoay/hướng vật mẫu. Khi chưa bật tùy chọn này, app bỏ qua hướng lệch quá 15°. Hướng ngoài hành trình servo cũng bị bỏ qua. Không đảm bảo mọi hướng tùy ý đều khả thi với bộ cơ khí này.
9. Chỉ đánh dấu các mục camera, poses, routes, grip, power, vision sau khi đã kiểm tra đúng nội dung. Kẹp còn trượt thì để **grip** chưa chọn. Tất cả mục ban đầu đều chưa xác nhận.

## 4. Chạy thật

1. Kết nối camera, lấy nền rồi đặt vật tách rời. Không dịch chuyển vật khi robot đang chạy. Để đủ khoảng trống quanh vật và trên đường đi của tay; app chỉ kiểm tra khoảng cách giữa các vật AI nhìn thấy.
2. Đưa tay về tư thế quan sát đã lưu, bật đủ sáu đầu ra. App không tự bật servo.
3. Bấm **Nhận diện**, chọn một dòng và **Xem chuỗi đã chọn**. Xem trước chỉ lập kế hoạch cho vật được chọn, không chuyển động.
4. **Gắp 1 vật** sẽ nhận diện lại, kiểm tra ổn định qua 5 ảnh camera khác nhau rồi tự chọn một vật phù hợp. Không cam kết lấy đúng dòng đã xem trước nếu cảnh đã thay đổi. **Tự chọn nhiều vật** lặp lại quy trình sau mỗi chu kỳ, tối đa số lượt đặt trong thiết lập (mặc định 20).
5. Mỗi chu kỳ dùng đúng thứ tự của repo: căn đế/hướng kẹp → lấy hàng khoảng cách → mở → tiếp cận → giữ → đến hộp → mở thả → trở về. Lệnh vẫn `S<n>A<góc>`, 9600 baud, bước 1°/100 ms và bảng PWM cũ.
6. Vật ngoài vùng, sai hướng, thiếu hàng bảng hoặc quá gần vật khác bị bỏ qua. Giữ logic bảng gốc nghĩa là **chưa có bộ giải động học để gắp mọi tọa độ tùy ý**. App không tự nội suy tư thế chưa thử.
7. Ảnh cũ, mất camera/UNO, lỗi lệnh, ngắt giao diện hoặc bấm DỪNG sẽ ngắt chuỗi. Nếu vẫn thấy vật cũ ở vị trí gắp sau một lượt, app dừng để kiểm tra thay vì lặp vô hạn. Khi hết vật phù hợp, trạng thái báo lý do dừng; không tự chạy lại.
8. Lượt chạy xong ghi **pending**, không tự tính thành công. Chọn lượt rồi bấm **Đúng hộp / Gắp trượt / Sai hộp** sau khi nhìn kết quả thật. Nhật ký lưu trong `data/trials.jsonl`; đồ thị số gắp đúng chỉ tính lượt thật đã xác nhận. Đồ thị thời gian/tin cậy bao gồm các lượt mô phỏng và bị ngắt khi có trong phiên, cần đọc nhãn nhật ký.

## 5. HC-SR04 khi có cảm biến

HC-SR04 là cảm biến siêu âm hai đầu tròn, đo khoảng cách theo hướng gá. Chưa có cảm biến vẫn thử được camera/AI và mô phỏng. Luồng tự động bản này dùng tọa độ camera đã hiệu chuẩn để chọn hàng bảng, **không gửi DIST rồi giả kết quả đo**.

Firmware REPO1 hiện có dự phòng TRIG = UNO **D12**, ECHO = **D8**, VCC = **5V**, GND chung. D7 đang dùng OE của PCA9685, không lấy theo chú thích pin 7 cũ trong repo. Khi lắp: rút nguồn, đối chiếu chữ VCC/TRIG/ECHO/GND trên cảm biến thật rồi mới nối. HC-SR04 không nối vào đường 24V. Chưa tự động đưa số đo cảm biến vào chọn tư thế khi chưa kiểm tra vị trí gá, độ lệch so với gốc đế và độ tin cậy khi đo bút mảnh.

## Phạm vi thay đổi so với repo

- Giữ bảng số của `ServoControl`, giao thức góc, tốc độ firmware và kiến trúc tra hàng theo khoảng cách.
- Tách hàm khởi tạo bảng để lập kế hoạch không mở serial; tách helper chuỗi lệnh dùng chung với controller gốc.
- Thay nhận diện ba loại rác bằng detector bút/tẩy riêng. Bút dùng bảng hình học paper, tẩy dùng plastic làm giá trị khởi đầu; đây không phải việc đổi tên đầu ra model nhận diện rác.
- Camera cố định cần hiệu chuẩn mới: thuật toán xoay đế để làm tâm vật dịch chuyển trên ảnh của repo không phù hợp camera cố định.
- Mốc kẹp/hộp/tư thế có thể ghi lại trong app. App thay góc mở S5 trong bảng tiếp cận bằng mốc mở đã cấu hình.
- Không thay firmware trong lần cập nhật AI này; không mở COM, nạp code hoặc chạy robot tự động khi cài đặt.

Kiểm chứng phần mềm không thay thế thử nghiệm vật lý. Chưa có dữ liệu chứng minh đạt mục tiêu ≥18/20; cần thử 10 bút và 10 tẩy rồi đánh giá từng lượt.
