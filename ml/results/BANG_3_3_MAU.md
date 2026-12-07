### Bảng 3.3 — Mẫu bố cục cho Chỉ số 1 (KHÔNG chứa số liệu giả)

> Sau khi có đủ ảnh test trong `ml/splits.csv` và xuất xong các tệp `.onnx`, chạy `python ai_service/evaluate.py` để sinh bảng kết quả đo thật tại `ml/results/<ngày>_bang_3_3.md`.

| Mô hình | Số ảnh test hợp lệ | Top-1 (%) | Top-3 (%) | 95% Bootstrap CI (Top-3) | Ghi chú |
|---|---:|---:|---:|---|---|
| 1. Mô hình chung (Gemini Vision zero-shot) | — | — | — | — | Đối chứng chính (danh sách 30 món trong prompt); tách riêng lượt 429/503 |
| 2. MobileNetV2 đóng băng (đối chứng phụ) | — | — | — | — | Chỉ huấn luyện lớp cuối (Giai đoạn 1) |
| 3. MobileNetV2 tinh chỉnh (CH1) | — | — | — | — | Mô hình thực nghiệm (Giai đoạn 2) |
| **Chênh lệch ΔTop-3 (Tinh chỉnh − Gemini)** | — | — | — | — | So cặp trên cùng ảnh khả dụng |
| **Kiểm tra giả thuyết H1 (Chỉ số 1)** | — | — | — | — | ĐẠT nếu Top-3 ≥ 85% và ΔTop-3 ≥ +20 điểm % |
