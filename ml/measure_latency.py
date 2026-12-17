"""Đo Top-1/Top-3, thời gian suy luận ONNX (CPU, trung vị) và chênh lệch ghép cặp
finetuned - frozen trên tập test. Chạy từ thư mục gốc repo:  python ml/measure_latency.py
"""
import csv
import json
import statistics
import sys
import time

import numpy as np
import onnxruntime as ort
from PIL import Image

sys.path.insert(0, "ai_service")
from preprocessing import preprocess_image  # noqa: E402

WARMUP = 5          # bỏ các ảnh đầu khi tính thời gian
BOOTSTRAP = 2000
MODELS = {
    "frozen": "ml/artifacts/mobilenetv2_frozen_best.onnx",
    "finetuned": "ml/artifacts/mobilenetv2_finetuned_best.onnx",
}

with open("ml/classes.json", encoding="utf8") as f:
    slugs = [c["slug"] for c in json.load(f)["classes"]]
with open("ml/splits.csv", encoding="utf8") as f:
    rows = [r for r in csv.DictReader(f) if r["split"] == "test"]
print(f"{len(rows)} ảnh test, {len(slugs)} lớp")

hits = {}
for tag, path in MODELS.items():
    sess = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
    input_name = sess.get_inputs()[0].name
    correct, t_infer, t_total = [], [], []
    for i, r in enumerate(rows):
        img = Image.open(r["file"]).convert("RGB")
        t0 = time.perf_counter()
        x = preprocess_image(img)
        x = x if x.ndim == 4 else x[None]
        t1 = time.perf_counter()
        logits = sess.run(None, {input_name: x.astype(np.float32)})[0][0]
        t2 = time.perf_counter()
        if i >= WARMUP:
            t_infer.append((t2 - t1) * 1000)
            t_total.append((t2 - t0) * 1000)
        top3 = np.argsort(-logits)[:3]
        label = slugs.index(r["class"])
        correct.append((label == top3[0], label in top3))
    arr = np.array(correct)
    hits[tag] = arr
    print(tag, "top1", arr[:, 0].mean(), "top3", arr[:, 1].mean(),
          "median_infer_ms", statistics.median(t_infer),
          "median_pre+infer_ms", statistics.median(t_total),
          "p95", np.percentile(t_total, 95))

rng = np.random.default_rng(42)
n = len(rows)
for name, col in (("top3", 1), ("top1", 0)):
    diff = hits["finetuned"][:, col].astype(float) - hits["frozen"][:, col]
    boot = [diff[rng.integers(0, n, n)].mean() for _ in range(BOOTSTRAP)]
    print("delta", name, diff.mean() * 100, np.percentile(boot, [2.5, 97.5]) * 100)
