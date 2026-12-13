# Arm Studio — Robot phân loại bút chì và tẩy

Ứng dụng **PyQt5 chạy trực tiếp trên Windows** để điều khiển cánh tay robot sáu servo, xem ảnh ESP32-CAM, nhận diện bút chì/tẩy và lập chuỗi gắp thả. Có chế độ mô phỏng để học **không cần robot**.

Phát triển từ [shxhulz/IOT-Robotic-Arm](https://github.com/shxhulz/IOT-Robotic-Arm), nguồn nền `af571d9b5062f4ec1385107691d600476ef05d2e`. Giữ bảng tư thế, giao thức góc và thứ tự gắp của repo, bổ sung giao diện native và nhận diện hai vật mới. Tham khảo cơ khí: [ElectronicWings](https://www.electronicwings.com/users/sha4sha10/projects/5908/object-detection-and-sorting-robotic-arm).

![Giao diện AI ở chế độ mô phỏng](local_controller/docs/ai_native_controls.png)

## Trạng thái hiện tại

- Điều khiển từng khớp, ghi góc mở/giữ kẹp, giới hạn góc, bật/tắt đầu ra chủ động, DỪNG/Esc.
- Nhận ảnh camera trong app; YOLO-World chạy CPU với nhãn `pencil`, `eraser`, model được đóng gói sẵn.
- Hiệu chuẩn bốn điểm mặt bàn; xem trước lệnh; gắp một vật hoặc tự chọn nhiều vật theo các hàng tư thế đã kiểm tra.
- Bốn đồ thị: góc lệnh servo, số gắp đúng đã xác nhận, thời gian chu trình và độ tin cậy AI.
- Phân biệt mô phỏng, chuỗi lệnh hoàn tất và kết quả gắp thật do người vận hành xác nhận.

**Chưa có kết quả xác nhận đạt 18/20 lượt gắp thật.** Kẹp của bộ thử nghiệm còn trượt. Model chưa được đánh giá trên bộ ảnh bút/tẩy thực tế. HC-SR04 được dự phòng trong firmware nhưng chưa dùng số đo để tự chọn tư thế trong app. Camera cố định hiện cung cấp khoảng cách sau hiệu chuẩn.

Giữ logic tra bảng của tác giả có giới hạn: chưa phải bộ giải động học cho mọi vị trí/hướng tùy ý; tư thế ngoài bảng hoặc ngoài hành trình khớp bị từ chối. Không có cảm biến lực hoặc phản hồi góc thực để khẳng định vật đã được giữ.

## Chạy thử không cần phần cứng

Yêu cầu: Windows, **Python 3.11–3.13** (khuyến nghị 3.12), mạng để cài thư viện lần đầu. Không cần Node.js, Docker hoặc trình duyệt điều khiển.

1. Chọn **Code → Download ZIP**, giải nén; hoặc:

   ```powershell
   git clone https://github.com/studyek/arm-studio.git
   cd arm-studio
   ```

2. Chạy `CAI_DAT.cmd`, đợi cài thư viện thành công. Bộ cài tạo `.venv`; PyTorch CPU khá lớn nên lần đầu có thể lâu.
3. Chạy `CHAY_ROBOT.cmd`.
4. Bật **Mô phỏng** → **Camera & AI** → **Nạp ví dụ mô phỏng**.
5. **Xem chuỗi đã chọn** rồi **Gắp 1 vật**. Thử tạm dừng, tiếp tục và DỪNG. Đây là vật giả để học luồng, không phải kết quả nhận diện ảnh thật.

Không tự kết nối COM hoặc bật servo khi mở app. Chế độ mô phỏng không gửi lệnh tới phần cứng.

## Các bạn nên đọc theo thứ tự nào?

| Bước | Mã nguồn | Nội dung học |
|---|---|---|
| 1 | `local_controller/native_app.py`, `auto_ui.py` | Cửa sổ PyQt5, sự kiện nút bấm, tác vụ nền để giao diện không bị treo |
| 2 | `local_controller/app/robot.py` | Trạng thái robot, điều khiển tay, chế độ mô phỏng và cấu hình |
| 3 | `local_controller/repo_transport.py` | Serial 9600 baud, ACK/OK, heartbeat, ARM/STOP/OFF và ánh xạ sáu khớp |
| 4 | `IoT-Robotic-Arm/src/controller/servo_controller.py`, `task_sequence.py` | Bảng tư thế và chuỗi mở → tiếp cận → giữ → hộp → thả → trở về |
| 5 | `local_controller/app/perception.py`, `auto_planner.py` | Nhận diện, tách vật khỏi nền, tâm/hướng, homography và chọn hàng bảng |
| 6 | `local_controller/app/automation.py`, `local_controller/tests/` | Kiểm tra vật ổn định qua ảnh mới, chạy nhiều chu kỳ, hủy lệnh và ghi kết quả |

Luồng chính:

```text
ESP32-CAM → ảnh LAN → YOLO-World + nền trống → tâm/hướng vật
          → hiệu chuẩn mặt bàn → tra bảng tư thế → xem trước
          → UNO qua USB → PCA9685 → sáu servo
```

`IoT-Robotic-Arm/src/main.py` và controller gốc được giữ để đối chiếu, không phải điểm chạy bản PyQt5 này. Không cần cài Kafka, MinIO hay chạy các pipeline Docker của dự án gốc. Lịch sử commit của repo nguồn không được sao chép; đây là bản chụp mã hiện tại để cùng học.

## Phần cứng và nạp firmware

- Arduino UNO R3; PCA9685; 3 MG995 và 3 SG90.
- ESP32-CAM dùng ánh xạ AI Thinker; bộ đang thử dùng camera OV3660. Đối chiếu bo thực tế trước khi nạp.
- Servo cấp từ nguồn riêng đã kiểm tra, chung GND với UNO/PCA9685. Không cấp sáu servo từ USB hoặc chân 5V UNO; không đưa 24V trực tiếp vào servo.
- Firmware đang dùng: `local_controller/firmware/repo_uno/repo_uno.ino`. Cần thư viện **Adafruit PWM Servo Driver Library** và **Adafruit BusIO** trong Arduino IDE.
- Camera: `local_controller/firmware/esp32_camera/esp32_camera.ino`, ESP32 Arduino core 3.x. Sao chép `secrets.example.h` thành `secrets.h`, điền Wi-Fi riêng, chọn bo phù hợp và nạp. `secrets.h` được loại khỏi Git.

### Dây điều khiển UNO ↔ PCA9685

| UNO | PCA9685 | Chức năng |
|---|---|---|
| 5V | VCC | Nguồn logic, không phải nguồn sáu servo |
| GND | GND | Mass chung với âm nguồn servo |
| A4 | SDA | I²C |
| A5 | SCL | I²C |
| D7 | OE | Tắt đầu ra khi khởi động/được yêu cầu |

Đầu **V+** PCA9685 nhận nguồn servo riêng, đầu GND nhận âm nguồn. Kiểm tra cực và điện áp trước khi nối servo. Công suất thực tế phải đủ dòng khi mang tải; không suy ra “đủ nguồn” chỉ từ số A in trên nhãn bộ hạ áp.

| Khớp | Mã lệnh | Kênh PCA |
|---|---|---|
| Đế | S1 | 0 |
| Vai | S2 | 1 |
| Khuỷu | S3 | 2 |
| Xoay cổ tay | S6 | 3 |
| Gập cổ tay | S4 | 4 |
| Kẹp | S5 | 5 |

Giữ `S<n>A<góc>`, 9600 baud, bước 1°/100 ms; PWM giữ cấu hình gốc 100–600 tick. Các góc này là lệnh quy ước, cần kiểm tra hành trình thực tế trước khi mang tải.

Đọc **[hướng dẫn hiệu chuẩn và vận hành](local_controller/HUONG_DAN_AI.md)** trước khi chạy thật. Bản in theo đúng STL vẫn cần đo tọa độ gá camera, tâm đế, vị trí hộp và kiểm tra đường đi.

## Kiểm thử

```powershell
.venv\Scripts\python.exe -m pip install pytest
.venv\Scripts\python.exe -m pytest local_controller/tests/test_upstream_adapter.py local_controller/tests/test_native_app.py local_controller/tests/test_automation.py -q
```

Kiểm thử dùng mô phỏng/đối tượng giả, không mở cổng robot thật. Chúng kiểm tra logic phần mềm, không chứng minh độ chính xác AI hay lực kẹp. Xem [báo cáo kiểm chứng trước khi chia sẻ](local_controller/docs/ai_verification.json).

## Dữ liệu và nguồn tham khảo

- Không kèm mật khẩu Wi-Fi, cấu hình bàn/COM riêng, nhật ký vận hành hoặc môi trường `.venv`.
- Cấu hình và lịch sử mới của từng máy nằm trong `local_controller/data/`, được Git bỏ qua.
- Mã nguồn kế thừa giữ thông báo bản quyền và giấy phép [MIT của tác giả gốc](IoT-Robotic-Arm/LICENSE.md).
- YOLO-World/Ultralytics và trọng số có điều khoản riêng; đọc [model card](local_controller/models/MODEL_CARD.md) và giấy phép của Ultralytics trước khi tái phân phối hoặc sử dụng thương mại. MIT của phần mã nguồn gốc không thay thế điều khoản model.
