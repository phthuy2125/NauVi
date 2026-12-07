"""
Bộ kiểm thử tự động cho NauVi AI Service (FastAPI).
Kiểm tra các chế độ AI_ENGINE (mock, onnx, gemini) và hợp đồng JSON của /predict, /health.

Lệnh chạy:
    pytest test_main.py -v
"""

import io
import json
import os
import re
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np

# Đảm bảo chế độ mock TRƯỚC khi import main
os.environ["AI_ENGINE"] = "mock"
os.environ["AI_MODE"] = "mock"
os.environ["GEMINI_API_KEY"] = ""

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import main
from main import app

client = TestClient(app)


def _make_tiny_png(size: tuple[int, int] = (32, 32), color: str = "red") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color=color).save(buf, format="PNG")
    buf.seek(0)
    return buf.read()


class TestHealth:
    def test_health_returns_200(self):
        """GET /health phải trả HTTP 200."""
        res = client.get("/health")
        assert res.status_code == 200

    def test_health_status_is_healthy(self):
        """GET /health phải có status = 'healthy' khi mock sẵn sàng."""
        data = client.get("/health").json()
        assert data["status"] == "healthy"
        assert data["engine"] == "mock"
        assert data["engine_ready"] is True

    def test_health_shows_mock_mode(self):
        """GET /health giữ ai_mode = 'mock' để tương thích ngược."""
        data = client.get("/health").json()
        assert data["ai_mode"] == "mock"

    def test_health_has_food_count(self):
        """GET /health phải báo số lượng món ăn đã nạp."""
        data = client.get("/health").json()
        assert "db_foods_loaded" in data
        assert isinstance(data["db_foods_loaded"], int)
        assert data["db_foods_loaded"] >= 30


class TestPredictMock:
    def test_predict_mock_returns_top3(self):
        """POST /predict với ảnh hợp lệ ở chế độ mock phải trả top-3 món."""
        res = client.post("/predict", files={"file": ("test.png", _make_tiny_png(), "image/png")})
        assert res.status_code == 200
        data = res.json()
        assert "top3" in data
        assert len(data["top3"]) == 3
        assert data.get("engine") == "mock"

    def test_predict_mock_has_confidence(self):
        """Mỗi món trong top-3 mock phải có trường label và confidence."""
        data = client.post("/predict", files={"file": ("test.png", _make_tiny_png(), "image/png")}).json()
        for item in data["top3"]:
            assert "label" in item
            assert "confidence" in item
            assert 0 <= item["confidence"] <= 1

    def test_predict_mock_model_version_contains_mock(self):
        """model_version phải chứa chuỗi 'MOCK' để phân biệt rõ ràng."""
        data = client.post("/predict", files={"file": ("test.png", _make_tiny_png(), "image/png")}).json()
        assert "MOCK" in data.get("model_version", "").upper()

    def test_predict_rejects_non_image(self):
        """POST /predict với file không phải ảnh phải trả HTTP 400."""
        res = client.post("/predict", files={"file": ("readme.txt", b"hello world", "text/plain")})
        assert res.status_code == 400

    def test_predict_rejects_oversized_file(self):
        """POST /predict với file > 5MB phải trả HTTP 400."""
        big_data = _make_tiny_png((1, 1), "blue") + b"\x00" * (6 * 1024 * 1024)
        res = client.post("/predict", files={"file": ("big.png", big_data, "image/png")})
        assert res.status_code == 400


class TestPredictOnnxEngine:
    def test_missing_onnx_model_returns_503_and_does_not_fallback(self, monkeypatch, tmp_path: Path):
        """Khi AI_ENGINE=onnx mà thiếu tệp mô hình, /predict phải trả 503 (không tự chuyển Gemini/mock)."""
        main._ONNX_CACHE.clear()
        monkeypatch.setenv("AI_ENGINE", "onnx")
        monkeypatch.setenv("AI_MODE", "real")
        monkeypatch.setenv("GEMINI_API_KEY", "fake-key-should-not-be-used")
        monkeypatch.setenv("AI_MODEL_PATH", str(tmp_path / "khong_ton_tai.onnx"))
        monkeypatch.setenv("AI_LABELS_PATH", str(tmp_path / "labels.json"))

        health_data = client.get("/health").json()
        assert health_data["engine"] == "onnx"
        assert health_data["engine_ready"] is False
        assert health_data["status"] == "degraded"

        res = client.post("/predict", files={"file": ("dish.png", _make_tiny_png(), "image/png")})
        assert res.status_code == 503

    def test_onnx_predict_contract_and_model_version(self, monkeypatch, tmp_path: Path):
        """/predict với AI_ENGINE=onnx trả đúng hợp đồng JSON và model_version theo SHA-256."""
        main._ONNX_CACHE.clear()
        model_file = tmp_path / "mobilenetv2.onnx"
        model_file.write_bytes(b"fake-onnx-binary-for-unit-test")

        classes_data = json.loads((Path(__file__).resolve().parent.parent / "ml" / "classes.json").read_text(encoding="utf-8"))
        labels_file = tmp_path / "labels.json"
        labels_file.write_text(
            json.dumps({
                "model_version": "mobilenetv2-ft-20261207-0000000",
                "classes": [
                    {
                        "index": i,
                        "id": c["id"],
                        "slug": c["slug"],
                        "display_name": c["name"],
                        "food_name": c["food_name"],
                    }
                    for i, c in enumerate(classes_data["classes"])
                ],
            }, ensure_ascii=False),
            encoding="utf-8",
        )

        # Tạo logits giả lập có đỉnh rõ ràng tại lớp 0 (Phở bò), lớp 12 (Bánh mì), lớp 1 (Bún bò Huế)
        fake_logits = np.full((1, 30), -5.0, dtype=np.float32)
        fake_logits[0, 0] = 6.0
        fake_logits[0, 12] = 3.0
        fake_logits[0, 1] = 1.0

        fake_input_meta = MagicMock()
        fake_input_meta.name = "input"
        fake_session = MagicMock()
        fake_session.get_inputs.return_value = [fake_input_meta]
        fake_session.run.return_value = [fake_logits]

        monkeypatch.setenv("AI_ENGINE", "onnx")
        monkeypatch.setenv("AI_MODEL_PATH", str(model_file))
        monkeypatch.setenv("AI_LABELS_PATH", str(labels_file))

        with patch("main.ort.InferenceSession", return_value=fake_session):
            health_res = client.get("/health").json()
            assert health_res["engine"] == "onnx"
            assert health_res["engine_ready"] is True
            assert health_res["model_loaded"] is True

            res = client.post("/predict", files={"file": ("pho.png", _make_tiny_png((280, 280)), "image/png")})

        assert res.status_code == 200
        body = res.json()
        assert body["engine"] == "onnx"
        assert len(body["top3"]) == 3
        assert re.match(r"^mobilenetv2-ft-\d{8}-[0-9a-f]{7}$", body["model_version"])
        assert body["top3"][0]["confidence"] >= body["top3"][1]["confidence"] >= body["top3"][2]["confidence"]
        assert body["top3"][0]["label"] == "Phở Bò Truyền Thống"

        main._ONNX_CACHE.clear()
