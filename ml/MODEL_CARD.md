# Model Card — NauVi MobileNetV2 (30 Món Việt)

> **Lưu ý nguyên tắc trung thực**: Tài liệu này chỉ điền số liệu đo được từ các lần chạy thật (`train_metadata.json` và `ml/results/<ngày>.csv`). Các mục `[CHƯA ĐO]` sẽ được điền sau khi huấn luyện và chạy đánh giá một lần trên tập `test` độc lập.

---

## 1. Thông tin chung

- **Tên mô hình**: NauVi Vietnamese Dish Classifier (MobileNetV2 Transfer Learning)
- **Định danh phiên bản (`model_version`)**: `[ĐIỀN TỪ train_metadata.json: mobilenetv2-ft-<ngày>-<7 ký tự sha256>]`
- **Bài toán**: Phân loại ảnh món ăn Việt Nam (30 lớp trong `ml/classes.json`), trả về Top-3 nhãn kèm điểm softmax.
- **Câu hỏi nghiên cứu liên quan (CH1)**: Mô hình học chuyển giao tinh chỉnh trên ảnh món Việt có đạt top-3 accuracy cao hơn mô hình nhận diện món ăn chung (chưa tinh chỉnh) không?

---

## 2. Trọng số tiền huấn luyện & Điều khoản sử dụng

- **Kiến trúc gốc**: `torchvision.models.mobilenet_v2` (Sandler et al., 2018 — *MobileNetV2: Inverted Residuals and Linear Bottlenecks*).
- **Trọng số tiền huấn luyện**: `MobileNet_V2_Weights.IMAGENET1K_V1` (hoặc `IMAGENET1K_V2` theo cấu hình chạy) từ `torchvision`.
- **Giấy phép phần mềm `torchvision`**: BSD-3-Clause.
- **Điều khoản bộ trọng số tiền huấn luyện trên ImageNet-1K**: ImageNet có điều khoản sử dụng cho mục đích nghiên cứu/phi thương mại; **mình cần kiểm tra lại điều khoản cấp phép cụ thể nếu triển khai thương mại ngoài phạm vi đồ án nghiên cứu**.

---

## 3. Dữ liệu huấn luyện & kiểm thử

- **Danh sách nhãn chuẩn**: 30 lớp trong [ml/classes.json](classes.json), khớp 1-1 với [SeedData/foods.json](../SeedData/foods.json).
- **Nguồn dữ liệu & giấy phép**: Tự thu thập và các nguồn có giấy phép ghi rõ từng ảnh trong `ml/data_manifest.csv` (`author`, `license`, `source_group`). Không sử dụng ảnh minh hoạ công thức trong `wwwroot/images/`.
- **Phương pháp chia tập**: Chia theo `source_group` bằng `ml/make_splits.py` (tỉ lệ mục tiêu `70% / 15% / 15%`, `seed=42`), bảo đảm không trùng ảnh MD5 và không chồng lấn `source_group` giữa các tập.
- **Quy mô dữ liệu thực tế**:
  - Tổng số ảnh hợp lệ: `[ĐIỀN SAU KHI CHẠY check_data.py]`
  - Tập `train`: `[ĐIỀN TỪ splits.csv]`
  - Tập `val`: `[ĐIỀN TỪ splits.csv]`
  - Tập `test`: `[ĐIỀN TỪ splits.csv]`

---

## 4. Cấu hình huấn luyện

- **Tiền xử lý**:
  - `train`: `RandomResizedCrop(224, scale=(0.75, 1.0))`, `RandomHorizontalFlip(0.5)`, `ColorJitter(0.15, 0.15, 0.10, 0.02)`, ImageNet normalize.
  - `val` & `test` & `serving`: `Resize(256)`, `CenterCrop(224)`, chuẩn hoá ImageNet (`mean=[0.485, 0.456, 0.406]`, `std=[0.229, 0.224, 0.225]`).
- **Quy trình 2 giai đoạn**:
  - Giai đoạn 1 (đối chứng phụ — đóng băng backbone): huấn luyện `classifier` (`lr=1e-3`, `8` epoch mặc định).
  - Giai đoạn 2 (mô hình tinh chỉnh): mở khoá `5` khối cuối của `features` (`lr=3e-5` cho backbone, `1e-4` cho head, CosineAnnealingLR, early stopping theo `val_top3`).
- **Mất cân bằng lớp & hiệu chuẩn**: `[ĐIỀN imbalance_mode từ train_metadata.json]`. Điểm tin cậy đầu ra là xác suất softmax thô của mô hình (chưa qua hiệu chuẩn nhiệt độ, trừ khi thực hiện và ghi nhận bổ sung tại đây).
- **Phiên bản thư viện huấn luyện**: `[ĐIỀN TỪ train_metadata.json]`

---

## 5. Kết quả đo lường (CHỈ điền kết quả thật)

### Kiểm tra tương đương PyTorch vs ONNX
- Số ảnh kiểm tra: `[ĐIỀN TỪ train_metadata.json]`
- Sai khác tuyệt đối tối đa (logits / softmax): `[ĐIỀN]`

### Đánh giá trên tập `test` độc lập (một lần sau khi chốt cấu hình)
- **Gemini Vision zero-shot (đối chứng chính)**: Top-1 = `[CHƯA ĐO]`, Top-3 = `[CHƯA ĐO]`, 95% Bootstrap CI = `[CHƯA ĐO]`, Số lượt 429/503 = `[CHƯA ĐO]`
- **MobileNetV2 đóng băng (đối chứng phụ)**: Top-1 = `[CHƯA ĐO]`, Top-3 = `[CHƯA ĐO]`
- **MobileNetV2 tinh chỉnh (CH1)**: Top-1 = `[CHƯA ĐO]`, Top-3 = `[CHƯA ĐO]`, 95% Bootstrap CI = `[CHƯA ĐO]`
- **ΔTop-3 (Tinh chỉnh − Gemini)**: `[CHƯA ĐO]` | **H1 (Top-3 ≥ 85% và Δ ≥ +20 điểm %)**: `[CHƯA ĐO]`

---

## 6. Giới hạn & Rủi ro

- **Phạm vi đóng (30 lớp)**: Mô hình chỉ phân loại 30 món Việt trong `ml/classes.json`; khi nhận ảnh món ngoài 30 lớp hoặc ảnh không phải đồ ăn, softmax vẫn phân phối tổng bằng 1.0 trên 30 lớp này (backend C# dùng ngưỡng `UncertainThreshold = 0.5` để cảnh báo không chắc chắn).
- **Độ tin cậy softmax chưa hiệu chuẩn**: Điểm softmax có thể hơi tự tin quá mức trên ảnh mờ, thiếu sáng hoặc nhiều món chung khung hình.
- **Nhầm lẫn giữa các món gần ngoại hình**: Ví dụ nhóm món nước (`pho-bo`, `bun-bo-hue`, `hu-tieu`, `bun-rieu`) hoặc nhóm bánh/cuốn (`banh-xeo`/`banh-khot`, `goi-cuon`/`cha-gio`).
- **Thiên lệch nguồn chụp**: Nếu dữ liệu thu thập chủ yếu từ một vùng miền hoặc một kiểu bày trí, hiệu năng có thể giảm khi gặp cách trình bày khác miền.
