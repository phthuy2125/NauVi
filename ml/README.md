# Hướng dẫn huấn luyện MobileNetV2 trên Google Colab (GPU)

Tài liệu này hướng dẫn từng bước chạy huấn luyện ngoại tuyến cho đề tài **CH1** bằng [train_mobilenetv2.py](train_mobilenetv2.py), xuất mô hình `.onnx` nhẹ để phục vụ trong `ai_service`.

---

## 1. Chuẩn bị trước khi lên Colab

Trên máy cá nhân, đảm bảo bạn đã:
1. Tạo `ml/data_manifest.csv` (từ mẫu `ml/data_manifest_mau.csv`).
2. Chạy kiểm tra dữ liệu không còn lỗi:
   ```powershell
   python ml/check_data.py --manifest ml/data_manifest.csv --classes ml/classes.json --strict-foods-sync
   ```
3. Chia tập theo `source_group`:
   ```powershell
   python ml/make_splits.py --manifest ml/data_manifest.csv --classes ml/classes.json --out ml/splits.csv --seed 42 --require-all-30-classes
   ```
4. Nén thư mục ảnh dữ liệu (ví dụ `data.zip` giữ nguyên đường dẫn tương đối như trong `ml/splits.csv`) và tải lên Google Drive.

---

## 2. Chạy từng bước trên Google Colab

Tạo Notebook mới trên Colab và bật GPU (**Runtime → Change runtime type → T4 GPU**).

### Bước 1: Kết nối Google Drive và giải nén mã nguồn + dữ liệu
```python
from google.colab import drive
drive.mount("/content/drive")

# Sao chép hoặc giải nén repo NauVi và bộ ảnh vào /content
!git clone https://github.com/phthuy2125/NauVi.git /content/NauVi
%cd /content/NauVi

# Giải nén bộ ảnh (nén từ thư mục ml/data) vào đúng vị trí /content/NauVi/ml/data/raw/... khớp cột file trong ml/splits.csv
!unzip -q /content/drive/MyDrive/NauVi_dataset/data.zip -d /content/NauVi/ml/
!cp /content/drive/MyDrive/NauVi_dataset/splits.csv /content/NauVi/ml/splits.csv
```

### Bước 2: Cài đặt thư viện xuất ONNX
Trên Colab đã có sẵn `torch`, `torchvision`, `numpy`, `Pillow` tương thích CUDA; chỉ cần cài bổ sung:
```python
!pip install -q onnx onnxruntime
```
*(Nếu chạy ở môi trường trắng không có GPU/Colab, cài đủ từ `ml/requirements-train.txt`: `pip install -r ml/requirements-train.txt`.)*

### Bước 3: Kiểm tra lại phiên bản thư viện & tính hợp lệ dữ liệu
```python
import torch, torchvision, onnx, onnxruntime
print("torch:", torch.__version__, "cuda:", torch.cuda.is_available())
print("torchvision:", torchvision.__version__)
print("onnx:", onnx.__version__, "onnxruntime:", onnxruntime.__version__)
```

### Bước 4: Chạy huấn luyện 2 giai đoạn
```python
!python ml/train_mobilenetv2.py \
  --splits ml/splits.csv \
  --classes ml/classes.json \
  --data-dir /content/NauVi \
  --out-dir ml/artifacts \
  --labels-out ml/labels.json \
  --stage1-epochs 8 \
  --stage1-lr 1e-3 \
  --stage2-epochs 20 \
  --stage2-lr 3e-5 \
  --stage2-head-lr 1e-4 \
  --unfreeze-blocks 5 \
  --imbalance-mode weighted_loss \
  --label-smoothing 0.05 \
  --seed 42
```

---

## 3. Giải thích các tham số khởi đầu & cách chọn trên tập `val`

- **Giai đoạn 1 (`--stage1-lr 1e-3`, `--stage1-epochs 8`)**: Thân mạng MobileNetV2 bị đóng băng nên chỉ có lớp `Linear(1280, 30)` học mới; tốc độ học `1e-3` giúp lớp phân loại hội tụ nhanh mà không làm xáo trộn đặc trưng ImageNet.
- **Giai đoạn 2 (`--stage2-lr 3e-5`, `--stage2-head-lr 1e-4`, `--unfreeze-blocks 5`)**: Khi mở khoá `5` khối cuối (`features[14..18]` trên tổng `19` khối), ta phải giảm learning rate xuống khoảng **1/30** so với giai đoạn 1 để điều chỉnh nhẹ các bộ lọc cấp cao (nhận diện kết cấu nước dùng, sợi bún, rau thơm, vỏ bánh) mà không phá huỷ tri thức ImageNet.
- **Thử nghiệm trên `val` (KHÔNG nhìn `test`)**:
  - Nếu thấy `train_top3` tăng mạnh nhưng `val_top3` chững/giảm (overfitting): giảm `--unfreeze-blocks` xuống `3`, tăng `--dropout 0.3` hoặc tăng `--label-smoothing 0.1`.
  - Nếu thấy cả `train_top3` và `val_top3` đều còn thấp (underfitting): thử tăng `--unfreeze-blocks 7` hoặc `--stage2-lr 5e-5`.
  - Nếu các lớp ít ảnh có độ chính xác thấp: so sánh `--imbalance-mode weighted_loss` với `weighted_sampler` dựa trên `val_top3`.

---

## 4. Lấy kết quả về máy / đưa vào `ai_service`

Sau khi script chạy xong và in `[EQUIV OK] PyTorch vs ONNX`:
```python
# Lưu lại artifact sang Google Drive để tránh mất khi Colab ngắt phiên
!mkdir -p /content/drive/MyDrive/NauVi_artifacts
!cp -r ml/artifacts /content/drive/MyDrive/NauVi_artifacts/
!cp ml/labels.json /content/drive/MyDrive/NauVi_artifacts/
```

Tệp cần đưa về repo để phục vụ (Lô 4) và đánh giá (Lô 5):
- `ml/artifacts/mobilenetv2_finetuned_best.onnx` → đặt vào `ai_service/models/mobilenetv2.onnx` (cùng `ml/labels.json` → `ai_service/models/labels.json`).
- `ml/artifacts/mobilenetv2_frozen_best.onnx` → giữ để đánh giá đối chứng phụ ở bước `evaluate.py`.
- `ml/artifacts/training_log.csv` và `ml/artifacts/train_metadata.json` → dùng để điền số liệu thật vào `ml/MODEL_CARD.md`.
