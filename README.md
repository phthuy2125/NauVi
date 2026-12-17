# NauVi

[![NauVi CI](https://github.com/phthuy2125/NauVi/actions/workflows/ci.yml/badge.svg)](https://github.com/phthuy2125/NauVi/actions/workflows/ci.yml)

**Tên đề tài (VN):** Phát triển NauVi - Nền tảng khám phá và chia sẻ món ăn nhận diện món Việt từ ảnh dựa trên học chuyển giao.

**Tên đề tài (Eng):** Developing NauVi - A Food Discovery and Sharing Platform Recognizing Vietnamese Dishes from Photos Based on Transfer Learning.

NauVi giúp người yêu ẩm thực tìm công thức từ ảnh món ăn và chia sẻ thông tin ẩm thực vốn phân tán trên nhiều nền tảng. Mục tiêu đề ra là giảm ít nhất 30% thời gian tìm công thức so với cách tìm kiếm thông thường.

## Chỉ số đánh giá

| Chỉ số | Cách đo | Kết quả hiện có |
|---|---|---|
| **CH1 – Top-3 accuracy** nhận diện món | Chạy mô hình trên tập test độc lập (423 ảnh, 30 món, chia theo nhóm nguồn ảnh, seed 42); tỉ lệ ảnh có nhãn đúng nằm trong 3 dự đoán cao nhất | MobileNetV2 tinh chỉnh: **Top-3 92,91%**, Top-1 78,49%. MobileNetV2 đóng băng: Top-3 88,89%. Gemini Vision (zero-shot, đối chứng): Top-3 99,76% |
| **CH2 – Thời gian tìm công thức từ ảnh món ăn** | Bấm giờ từ lúc bắt đầu tìm đến khi tìm được công thức phù hợp | Đo 10 lượt: **trước 35 giây** (cách tìm thông thường) → **sau 15 giây** (dùng NauVi), giảm **≈ 57,1%**, đạt mục tiêu giảm ≥ 30% |

Kết quả CH2 là số tổng hợp của 10 lượt đo; phiếu chi tiết từng lượt (`ml/results/phieu_do.csv`) hiện chưa có đủ dữ liệu từng lượt. Kết quả CH1 ở `ml/results/2026-12-16*` (bảng, ma trận nhầm lẫn, chi tiết từng lớp). Giả thuyết H1 (Top-3 tăng ≥ 20 điểm so với đối chứng) **không được ủng hộ**: mô hình tinh chỉnh hơn mô hình đóng băng +4,02 điểm Top-3 và thấp hơn Gemini Vision 6,86 điểm. Thông tin mô hình và cách huấn luyện xem [ml/MODEL_CARD.md](ml/MODEL_CARD.md) và [ml/README.md](ml/README.md).

---

## Kiến trúc

```
Trình duyệt ──► NauVi (ASP.NET Core 8, MVC + REST API) ──► MongoDB
                        │
                        ├──► ai_service (FastAPI) : /predict nhận diện ảnh
                        │       engine: onnx (MobileNetV2) | gemini | mock
                        └──► Gemini API : chatbot, gợi ý theo nguyên liệu
```

- Backend nhận ảnh ở `POST /api/foods/predict-image`, kiểm tra (≤ 5 MB, jpg/jpeg/png/webp, chữ ký tệp), chuyển sang `ai_service`, ánh xạ nhãn về món trong CSDL và gắn cờ `uncertain` khi độ tin cậy top-1 thấp hơn `AiImageService:UncertainThreshold` (mặc định 0,5).
- `ai_service` chọn engine bằng biến `AI_ENGINE`. Mô hình `ai_service/models/mobilenetv2.onnx` (30 lớp) và `labels.json` được commit sẵn.

## Tính năng chính

- **Nhận diện món ăn từ ảnh** – MobileNetV2 (ONNX Runtime) cho 30 món Việt, trả top-3 kèm độ tin cậy và cảnh báo khi chưa chắc chắn.
- **Chatbot AI** và **gợi ý món theo nguyên liệu** – dùng Gemini (cần `GEMINI_API_KEY`).
- **Danh sách món, chi tiết món, chế độ nấu từng bước**, món yêu thích, lịch sử, hồ sơ khẩu vị.
- **Cộng đồng** – đăng bài, bình luận, ảnh tải lên (lưu bằng Cloudinary khi có `CLOUDINARY_URL`, nếu không thì lưu trong `uploads/`).
- **Gửi công thức qua email** (SMTP / Brevo / Resend / Gmail API, có giới hạn tần suất).
- **Tài khoản** – đăng ký, đăng nhập (JWT), đăng nhập Google, API quản trị (`AdminController`).
- **Giá nguyên liệu tham khảo** – dữ liệu giá Coopmart / Bách Hóa Xanh lưu trong CSDL (xem `FoodsController`); repo không có bộ thu thập giá tự động.

## Yêu cầu hệ thống

| Công cụ | Phiên bản | Ghi chú |
|---|---|---|
| .NET SDK | 8.0 | bắt buộc |
| MongoDB | 6.0+ | local hoặc Atlas |
| Python | 3.11 | chạy `ai_service` (không cần PyTorch) |
| Docker | tùy chọn | chạy bằng `docker-compose` |

## Chạy trên máy

### 1. Clone và cấu hình

```bash
git clone https://github.com/phthuy2125/NauVi.git
cd NauVi
copy appsettings.example.json appsettings.json     # Windows (Linux/macOS: cp)
copy .env.example .env
```

Các biến chính trong `.env` (xem `.env.example`):

| Biến | Ý nghĩa |
|---|---|
| `AI_ENGINE` | `onnx` (MobileNetV2), `gemini` (đối chứng) hoặc `mock` (giả lập, không cần mô hình/khóa) |
| `GEMINI_API_KEY` | khóa Gemini, cần cho chatbot, gợi ý theo nguyên liệu và `AI_ENGINE=gemini` ([lấy tại đây](https://aistudio.google.com/apikey)) |
| `JWT_SECRET`, `GOOGLE_CLIENT_ID` | xác thực |
| `SEED_ON_STARTUP` | tự nạp dữ liệu mẫu khi khởi động |
| `CLOUDINARY_URL` | tùy chọn, lưu ảnh tải lên |
| `SMTP_*` | tùy chọn, gửi email |

> Không commit `.env` và `appsettings.json` chứa khóa thật.

Cấu hình CSDL trong `appsettings.json`: `MongoSettings:ConnectionString` (mặc định `mongodb://127.0.0.1:27017`) và `DatabaseName`.

### 2. Chạy dịch vụ AI

```bash
cd ai_service
pip install -r requirements.txt
set AI_ENGINE=onnx          # Linux/macOS: export AI_ENGINE=onnx
uvicorn main:app --port 8001
```

Kiểm tra: `http://127.0.0.1:8001/health`. Thiếu tệp mô hình khi `AI_ENGINE=onnx` thì `/predict` trả HTTP 503.

### 3. Nạp dữ liệu mẫu và chạy web

```bash
dotnet run -- --seed-all     # nạp 106 món (gồm 30 món Việt) và nguyên liệu; hoặc đặt SEED_ON_STARTUP=true
dotnet run
```

Địa chỉ: `https://localhost:7200` / `http://localhost:5200` (theo `Properties/launchSettings.json`). Backend gọi `ai_service` tại `AiImageService:BaseUrl` (mặc định `http://127.0.0.1:8001`).

### Chạy bằng Docker

Xem [README_DOCKER.md](README_DOCKER.md). Tóm tắt: `docker-compose up --build`, web ở cổng `PORT` (mặc định 7200).

## Kiểm thử

```bash
dotnet test tests/FoodWiseAi.Tests/FoodWiseAi.Tests.csproj     # xUnit
cd ai_service && pytest test_main.py test_ml_pipeline.py        # pytest (AI_ENGINE=mock)
```

CI (`.github/workflows/ci.yml`) chạy cả hai bộ trên mỗi lần đẩy mã.

## Huấn luyện và đánh giá mô hình (thư mục `ml/`)

- Dữ liệu: `ml/data_manifest.csv` (2.817 ảnh, có nguồn/giấy phép), `ml/classes.json` (30 lớp), `ml/splits.csv` (train 1965 / val 429 / test 423).
- Huấn luyện MobileNetV2 hai giai đoạn: `ml/train_mobilenetv2.py` (cần `ml/requirements-train.txt`, PyTorch). Xuất ONNX rồi đưa vào `ai_service/models/` bằng `ml/promote.py`.
- Đánh giá: `ai_service/evaluate.py` (so sánh Gemini, MobileNetV2 đóng băng và tinh chỉnh, có khoảng tin cậy bootstrap), `ml/measure_latency.py` (Top-k và thời gian suy luận), `ml/eval_30.py` (bộ 30 tình huống kiểm tra `ai_service`: 29/30 đạt).

## Cấu trúc thư mục

```
NauVi/
├── Controllers/     # API và MVC controllers (Foods, Ai, Users, Posts, RecipeEmail, Admin, Home)
├── Services/        # Gemini, dự đoán ảnh, JWT, email, lưu ảnh, MongoDB
├── Models/ DTOs/    # Mô hình dữ liệu và DTO
├── Data/ Security/ Utilities/
├── Views/ wwwroot/  # Giao diện Razor và tài nguyên tĩnh
├── SeedData/        # Dữ liệu mẫu JSON (106 món, nguyên liệu)
├── ai_service/      # FastAPI + ONNX Runtime (engine onnx/gemini/mock)
├── ml/              # Dữ liệu, huấn luyện, đánh giá MobileNetV2
├── tests/           # Kiểm thử xUnit
├── docs/ diagrams/  # Tài liệu và sơ đồ
├── Dockerfile, docker-compose.yml, README_DOCKER.md
└── appsettings.example.json, .env.example
```
