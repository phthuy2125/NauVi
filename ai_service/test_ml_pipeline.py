"""
Bộ kiểm thử tự động cho dữ liệu, chia tập và tiền xử lý/hậu xử lý ML (mục 7).
Chạy được trong CI mà không cần PyTorch hay dữ liệu ảnh thật.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ML_DIR = PROJECT_ROOT / "ml"
AI_DIR = PROJECT_ROOT / "ai_service"

for p in (str(ML_DIR), str(AI_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import check_data
import evaluate
import make_splits
from preprocessing import extract_top3, preprocess_image, softmax


def _write_png(path: Path, color: tuple[int, int, int], size: tuple[int, int] = (32, 32)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color=color).save(path, format="PNG")


class TestClassesJsonSync:
    def test_classes_has_30_unique_slugs_and_matches_foods_json(self):
        """classes.json phải có đúng 30 slug khác nhau và mỗi lớp khớp một món trong foods.json."""
        classes = check_data.load_classes(ML_DIR / "classes.json")
        assert len(classes) == 30
        assert len({c["slug"] for c in classes}) == 30

        seed_issues = check_data.check_foods_sync(classes, PROJECT_ROOT / "SeedData" / "foods.json")
        ai_issues = check_data.check_foods_sync(classes, AI_DIR / "foods.json")
        assert seed_issues == []
        assert ai_issues == []


class TestCheckData:
    def _create_mini_dataset(self, tmp_path: Path) -> tuple[Path, list[dict[str, str]]]:
        img1 = tmp_path / "imgs" / "a1.png"
        img2 = tmp_path / "imgs" / "a2.png"
        _write_png(img1, (200, 10, 10))
        _write_png(img2, (10, 200, 10))
        rows = [
            {
                "file": str(img1),
                "class": "pho-bo",
                "source_group": "sg_1",
                "author": "test_author",
                "license": "CC0-1.0",
                "source_url_or_note": "dữ liệu giả cho test",
            },
            {
                "file": str(img2),
                "class": "bun-bo-hue",
                "source_group": "sg_2",
                "author": "test_author",
                "license": "CC-BY-4.0",
                "source_url_or_note": "dữ liệu giả cho test",
            },
        ]
        manifest = tmp_path / "manifest.csv"
        with manifest.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(check_data.REQUIRED_COLUMNS))
            writer.writeheader()
            writer.writerows(rows)
        return manifest, rows

    def test_check_data_rejects_missing_license(self, tmp_path: Path):
        manifest, rows = self._create_mini_dataset(tmp_path)
        rows[0]["license"] = ""
        with manifest.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(check_data.REQUIRED_COLUMNS))
            writer.writeheader()
            writer.writerows(rows)

        summary = check_data.validate_manifest(manifest, ML_DIR / "classes.json", min_per_class=1)
        assert len(summary["errors"]) >= 1

    def test_check_data_rejects_missing_source_group(self, tmp_path: Path):
        manifest, rows = self._create_mini_dataset(tmp_path)
        rows[1]["source_group"] = ""
        with manifest.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(check_data.REQUIRED_COLUMNS))
            writer.writeheader()
            writer.writerows(rows)

        summary = check_data.validate_manifest(manifest, ML_DIR / "classes.json", min_per_class=1)
        assert len(summary["errors"]) >= 1

    def test_check_data_rejects_unknown_class_label(self, tmp_path: Path):
        manifest, rows = self._create_mini_dataset(tmp_path)
        rows[0]["class"] = "bahn_mi"  # nhãn lỗi chính tả ngoài 30 lớp
        with manifest.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(check_data.REQUIRED_COLUMNS))
            writer.writeheader()
            writer.writerows(rows)

        summary = check_data.validate_manifest(manifest, ML_DIR / "classes.json", min_per_class=1)
        assert any("bahn_mi" in err for err in summary["errors"])


class TestMakeSplits:
    def _write_synthetic_manifest(self, tmp_path: Path) -> Path:
        rows = []
        for cls_slug in ("pho-bo", "banh-mi", "com-tam"):
            for g in range(6):
                for img_i in range(2):
                    rows.append({
                        "file": f"fake/{cls_slug}/g{g}_{img_i}.jpg",
                        "class": cls_slug,
                        "source_group": f"{cls_slug}_group_{g}",
                        "author": "test",
                        "license": "CC0-1.0",
                        "source_url_or_note": "dữ liệu giả cho test",
                    })
        manifest = tmp_path / "manifest.csv"
        with manifest.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(check_data.REQUIRED_COLUMNS))
            writer.writeheader()
            writer.writerows(rows)
        return manifest

    def test_splits_have_no_group_leakage_and_cover_all_3_splits(self, tmp_path: Path):
        manifest = self._write_synthetic_manifest(tmp_path)
        out1 = tmp_path / "splits_1.csv"
        out2 = tmp_path / "splits_2.csv"

        make_splits.split_by_source_group(manifest, ML_DIR / "classes.json", out1, seed=42, min_test_per_class=1)
        make_splits.split_by_source_group(manifest, ML_DIR / "classes.json", out2, seed=42, min_test_per_class=1)

        # Chạy lại cùng seed phải cho kết quả giống hệt nhau
        assert out1.read_text(encoding="utf-8") == out2.read_text(encoding="utf-8")

        groups_by_split: dict[str, set[str]] = {"train": set(), "val": set(), "test": set()}
        splits_by_class: dict[str, set[str]] = {}
        with out1.open("r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                groups_by_split[row["split"]].add(row["source_group"])
                splits_by_class.setdefault(row["class"], set()).add(row["split"])

        assert not (groups_by_split["train"] & groups_by_split["val"])
        assert not (groups_by_split["train"] & groups_by_split["test"])
        assert not (groups_by_split["val"] & groups_by_split["test"])
        for cls_slug in ("pho-bo", "banh-mi", "com-tam"):
            assert splits_by_class[cls_slug] == {"train", "val", "test"}


class TestPreprocessingAndTop3:
    def test_preprocess_returns_deterministic_float32_nchw(self):
        img = Image.new("RGB", (320, 240), color=(100, 150, 200))
        arr1 = preprocess_image(img)
        arr2 = preprocess_image(img)

        assert arr1.dtype == np.float32
        assert arr1.shape == (1, 3, 224, 224)
        assert np.array_equal(arr1, arr2)
        # Sau chuẩn hoá ImageNet phải có giá trị khác dải [0, 255] thông thường
        assert float(arr1.min()) < 0.0 or float(arr1.max()) <= 3.0

    def test_softmax_and_extract_top3(self):
        classes = json.loads((ML_DIR / "classes.json").read_text(encoding="utf-8"))["classes"]
        labels = [{"slug": c["slug"], "display_name": c["name"], "food_name": c["food_name"]} for c in classes]
        valid_names = {c["name"] for c in classes}

        logits = np.linspace(-2.0, 2.0, num=30, dtype=np.float32)
        probs = softmax(logits)
        assert np.isclose(float(probs.sum()), 1.0, atol=1e-6)

        top3 = extract_top3(logits, labels)
        assert len(top3) == 3
        assert top3[0]["confidence"] >= top3[1]["confidence"] >= top3[2]["confidence"]
        assert all(item["label"] in valid_names for item in top3)


REAL_ONNX_PATH = AI_DIR / "models" / "mobilenetv2.onnx"
REAL_CKPT_PATH = ML_DIR / "artifacts" / "mobilenetv2_finetuned_best.pt"
REAL_LABELS_PATH = AI_DIR / "models" / "labels.json"


@pytest.mark.skipif(
    not (REAL_ONNX_PATH.is_file() and REAL_CKPT_PATH.is_file() and REAL_LABELS_PATH.is_file()),
    reason="Chưa có tệp mô hình thật mobilenetv2.onnx và checkpoint .pt để kiểm tra tương đương.",
)
def test_real_pytorch_vs_onnx_equivalence():
    torch = pytest.importorskip("torch")
    ort = pytest.importorskip("onnxruntime")
    train_mod = pytest.importorskip("train_mobilenetv2")

    model = train_mod.build_mobilenetv2(30, "IMAGENET1K_V1", 0.2).cpu()
    state = torch.load(REAL_CKPT_PATH, map_location="cpu")
    model.load_state_dict(state["model_state_dict"])
    model.eval()

    img = Image.new("RGB", (300, 256), color=(180, 120, 60))
    x_np = preprocess_image(img)
    with torch.no_grad():
        pt_logits = model(torch.from_numpy(x_np)).numpy()

    session = ort.InferenceSession(str(REAL_ONNX_PATH), providers=["CPUExecutionProvider"])
    ort_logits = session.run(None, {session.get_inputs()[0].name: x_np})[0]

    assert float(np.max(np.abs(pt_logits - ort_logits))) <= 1e-4


class TestEvaluate:
    def test_evaluate_missing_splits_exits_nonzero_and_prints_no_numbers(self, tmp_path: Path, capsys):
        """Thiếu ảnh test / splits.csv phải dừng với mã lỗi 1 và KHÔNG in bảng số liệu nào."""
        code = evaluate.main([
            "--splits", str(tmp_path / "missing_splits.csv"),
            "--classes", str(ML_DIR / "classes.json"),
            "--out-dir", str(tmp_path / "results"),
        ])
        captured = capsys.readouterr()
        assert code == 1
        assert "Top-1" not in captured.out
        assert "0.558" not in captured.out
        assert "0.887" not in captured.out

    def test_evaluate_dry_format_only_prints_empty_headers_only(self, capsys):
        """Cờ --dry-format-only chỉ in khung tiêu đề bảng với ô trống, không in số."""
        code = evaluate.main(["--dry-format-only"])
        captured = capsys.readouterr()
        assert code == 0
        assert "Bảng 3.3" in captured.out
        assert "| — |" in captured.out
        assert "0.558" not in captured.out

    def test_evaluate_computes_exact_top1_top3_on_4_synthetic_images(self):
        """Kiểm tra tính đúng Top-1 và Top-3 trên 4 ảnh giả có kết quả biết trước."""
        classes = evaluate.load_classes(ML_DIR / "classes.json")
        slugs = [c["slug"] for c in classes]

        # 4 mẫu giả của test:
        # 1) Đúng cả Top-1 và Top-3
        # 2) Sai Top-1 nhưng đúng trong Top-3
        # 3) Sai cả Top-1 và Top-3
        # 4) Đúng cả Top-1 và Top-3
        # -> Kỳ vọng: Top-1 = 2/4 = 0.50; Top-3 = 3/4 = 0.75
        preds = [
            {"file": "fake_1.jpg", "true_class": "pho-bo", "available": True, "top1_slug": "pho-bo", "top3_slugs": ["pho-bo", "bun-bo-hue", "hu-tieu"]},
            {"file": "fake_2.jpg", "true_class": "banh-mi", "available": True, "top1_slug": "com-tam", "top3_slugs": ["com-tam", "banh-mi", "xoi-xeo"]},
            {"file": "fake_3.jpg", "true_class": "cha-gio", "available": True, "top1_slug": "goi-cuon", "top3_slugs": ["goi-cuon", "banh-cuon", "banh-xeo"]},
            {"file": "fake_4.jpg", "true_class": "canh-chua", "available": True, "top1_slug": "canh-chua", "top3_slugs": ["canh-chua", "lau-thai", "bun-rieu"]},
        ]

        metrics = evaluate.compute_classification_metrics(preds, slugs)
        assert metrics["n_valid"] == 4
        assert np.isclose(metrics["top1"], 0.50)
        assert np.isclose(metrics["top3"], 0.75)
        assert metrics["top5_confused"][0] in (
            {"true": "banh-mi", "pred": "com-tam", "count": 1},
            {"true": "cha-gio", "pred": "goi-cuon", "count": 1},
        )

        # Kiểm tra unavailable (429/503) không tính là sai ở Gemini
        gem_preds = [
            {"file": "fake_1.jpg", "true_class": "pho-bo", "available": True, "top1_score": 0.0, "top3_score": 1.0, "top1_slug": "bun-bo-hue", "top3_slugs": ["bun-bo-hue", "pho-bo", "hu-tieu"]},
            {"file": "fake_2.jpg", "true_class": "banh-mi", "available": True, "top1_score": 0.0, "top3_score": 0.0, "top1_slug": "com-tam", "top3_slugs": ["com-tam", "xoi-xeo", "bun-cha"]},
            {"file": "fake_3.jpg", "true_class": "cha-gio", "available": False, "top1_score": None, "top3_score": None, "top1_slug": None, "top3_slugs": []},
            {"file": "fake_4.jpg", "true_class": "canh-chua", "available": True, "top1_score": 1.0, "top3_score": 1.0, "top1_slug": "canh-chua", "top3_slugs": ["canh-chua", "lau-thai", "bun-rieu"]},
        ]
        gem_metrics = evaluate.compute_classification_metrics(gem_preds, slugs)
        assert gem_metrics["n_valid"] == 3  # Chỉ tính trên 3 ảnh khả dụng
        assert np.isclose(gem_metrics["top3"], 2 / 3)

        delta, lo, hi, n_paired = evaluate.paired_bootstrap_delta_ci(preds, gem_preds, n_iters=200, seed=42)
        assert n_paired == 3
        assert np.isclose(delta, (1.0 + 1.0 + 1.0 - (1.0 + 0.0 + 1.0)) / 3)
        assert lo <= delta <= hi

    def test_evaluate_stops_on_md5_leakage(self, tmp_path: Path):
        """Nếu ảnh test trùng MD5 với ảnh train, evaluate phải dừng với lỗi rò rỉ dữ liệu."""
        shared_img_train = tmp_path / "train_img.png"
        shared_img_test = tmp_path / "test_img.png"
        _write_png(shared_img_train, (50, 100, 150))
        shared_img_test.write_bytes(shared_img_train.read_bytes())

        splits = tmp_path / "splits.csv"
        with splits.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["file", "class", "split", "source_group", "author", "license", "source_url_or_note"])
            writer.writeheader()
            writer.writerow({"file": str(shared_img_train), "class": "pho-bo", "split": "train", "source_group": "g1", "author": "t", "license": "CC0", "source_url_or_note": "giả test"})
            writer.writerow({"file": str(shared_img_test), "class": "pho-bo", "split": "test", "source_group": "g2", "author": "t", "license": "CC0", "source_url_or_note": "giả test"})

        classes = evaluate.load_classes(ML_DIR / "classes.json")
        with pytest.raises(RuntimeError, match="MD5"):
            evaluate.load_and_verify_splits(splits, classes, tmp_path)

