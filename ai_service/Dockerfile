# ==========================================
# Dockerfile cho AI Service (FastAPI + ONNX Runtime CPU)
# Base image: python:3.11-slim-bookworm (nhẹ, KHÔNG cài PyTorch)
# ==========================================
FROM python:3.11-slim-bookworm

# Đặt biến môi trường Python tối ưu container và kiểm soát RAM (< 512 MB)
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OMP_NUM_THREADS=2 \
    PORT=8001 \
    AI_ENGINE=onnx

WORKDIR /app

# Cài đặt dependencies nhẹ (FastAPI, onnxruntime, numpy, Pillow)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Tạo người dùng không phải root (appuser)
RUN groupadd -r appuser && useradd -r -g appuser -d /app -s /sbin/nologin appuser

# Copy mã nguồn service và dữ liệu món ăn
COPY main.py preprocessing.py ./
COPY foods.json ./

# Mô hình MobileNetV2 (30 lớp) + nhãn được đóng gói sẵn trong image để chạy được trên Render/Railway (không cần volume).
# docker-compose vẫn có thể mount đè thư mục ./ai_service/models vào /app/models.
COPY models/mobilenetv2.onnx models/labels.json ./models/
RUN chown -R appuser:appuser /app

USER appuser

EXPOSE 8001

HEALTHCHECK --interval=20s --timeout=5s --start-period=5s --retries=3 \
    CMD python -c "import os, urllib.request, sys; port = os.environ.get('PORT', '8001'); sys.exit(0 if urllib.request.urlopen(f'http://localhost:{port}/health').getcode() == 200 else 1)"

CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8001}"]
