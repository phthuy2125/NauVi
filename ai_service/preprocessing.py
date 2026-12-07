"""
Tiền xử lý ảnh và hậu xử lý Top-3 dùng chung cho serving (ONNX Runtime) và đánh giá.

Đảm bảo khớp với biến đổi đánh giá trong ml/train_mobilenetv2.py:
- Resize cạnh ngắn về 256 (giữ tỉ lệ, nội suy Bilinear)
- CenterCrop kích thước 224x224
- Chuẩn hoá RGB [0, 1] theo mean/std của ImageNet, bố cục (1, 3, 224, 224) kiểu float32
"""

from __future__ import annotations

import numpy as np
from PIL import Image

IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def preprocess_image(image: Image.Image) -> np.ndarray:
    """
    Chuyển đối tượng PIL.Image thành tensor numpy float32 kích thước (1, 3, 224, 224)
    theo đúng chuẩn ImageNet của MobileNetV2.
    """
    rgb = image.convert("RGB")
    w, h = rgb.size
    if w <= 0 or h <= 0:
        raise ValueError("Kích thước ảnh không hợp lệ.")

    # Resize cạnh ngắn về 256 (khớp torchvision.transforms.Resize(256))
    if w < h:
        new_w = 256
        new_h = int(256 * h / w)
    elif h < w:
        new_h = 256
        new_w = int(256 * w / h)
    else:
        new_w = 256
        new_h = 256

    resized = rgb.resize((new_w, new_h), resample=Image.Resampling.BILINEAR)

    # CenterCrop 224x224 (khớp torchvision.transforms.CenterCrop(224))
    left = int(round((new_w - 224) / 2.0))
    top = int(round((new_h - 224) / 2.0))
    cropped = resized.crop((left, top, left + 224, top + 224))

    arr = np.asarray(cropped, dtype=np.float32) / np.float32(255.0)
    arr = (arr - IMAGENET_MEAN) / IMAGENET_STD
    # HWC -> CHW -> NCHW
    chw = np.transpose(arr, (2, 0, 1))
    batch = np.expand_dims(chw, axis=0)
    return np.ascontiguousarray(batch, dtype=np.float32)


def softmax(logits: np.ndarray) -> np.ndarray:
    """Tính softmax ổn định số học cho mảng 1D (C,) hoặc 2D (B, C)."""
    arr = np.asarray(logits, dtype=np.float64)
    axis = -1
    shifted = arr - np.max(arr, axis=axis, keepdims=True)
    exp = np.exp(shifted)
    return exp / np.sum(exp, axis=axis, keepdims=True)


def extract_top3(logits: np.ndarray, labels: list[dict]) -> list[dict]:
    """
    Tính softmax từ logits 1D, lấy Top-3 giảm dần theo xác suất và ánh xạ sang nhãn trong labels.json.
    """
    logits_1d = np.asarray(logits, dtype=np.float64).reshape(-1)
    if len(logits_1d) != len(labels):
        raise ValueError(
            f"Số đầu ra của mô hình ({len(logits_1d)}) không khớp số nhãn trong labels.json ({len(labels)})."
        )

    probs = softmax(logits_1d)
    top_indices = np.argsort(-probs, kind="stable")[:3]
    results: list[dict] = []
    for idx in top_indices:
        entry = labels[int(idx)]
        label = (
            entry.get("display_name")
            or entry.get("name")
            or entry.get("label")
            or entry.get("slug")
        )
        results.append({
            "label": str(label),
            "confidence": round(float(probs[int(idx)]), 4),
        })
    return results
