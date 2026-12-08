"""
Huấn luyện học chuyển giao MobileNetV2 cho bài toán nhận diện 30 món ăn Việt (CH1).

Hai giai đoạn huấn luyện:
- Giai đoạn 1: Đóng băng thân mạng (features), chỉ huấn luyện lớp phân loại cuối -> lưu checkpoint đối chứng phụ.
- Giai đoạn 2: Mở khoá N khối cuối của features và tinh chỉnh với learning rate nhỏ hơn -> lưu checkpoint thực nghiệm.

Nguyên tắc khoa học:
- Chỉ dùng tập `train` để học và tập `val` để chọn cấu hình / early stopping.
- KHÔNG đọc hay đánh giá tập `test` trong script này.
- Xuất state_dict (.pt), ONNX (dynamic batch), `labels.json`, log từng epoch và kiểm tra tương đương số học PyTorch vs ONNX.
"""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import inspect
import json
import platform
import random
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import onnxruntime as ort
import PIL
from PIL import Image
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler
import torchvision
from torchvision import transforms
from torchvision.models import MobileNet_V2_Weights, mobilenet_v2

PROJECT_ROOT = Path(__file__).resolve().parent.parent
IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]


def set_seed(seed: int) -> None:
    """Cố định seed cho random, numpy và PyTorch để tái lập thí nghiệm."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False


def load_classes(classes_path: Path, splits_path: Path | None = None) -> list[dict]:
    """
    Đọc danh sách 30 lớp chính thức từ ml/classes.json.

    Nếu truyền `splits_path` (cờ --partial-classes): CHỈ giữ các lớp xuất hiện trong splits.csv
    (giữ nguyên thứ tự id) để huấn luyện bản tạm khi chưa đủ ảnh cho cả 30 món.
    """
    payload = json.loads(classes_path.read_text(encoding="utf-8"))
    classes = payload.get("classes", [])
    if len(classes) != 30:
        raise ValueError(f"classes.json phải có đúng 30 lớp, hiện có {len(classes)}.")
    if splits_path is not None:
        with splits_path.open("r", encoding="utf-8-sig", newline="") as f:
            present = {(r.get("class") or "").strip() for r in csv.DictReader(f)}
        classes = [c for c in classes if c["slug"] in present]
        if len(classes) < 2:
            raise ValueError("splits.csv phải có ít nhất 2 lớp để huấn luyện.")
    return classes


def resolve_path(raw_file: str, data_dir: Path | None, splits_dir: Path) -> Path:
    """Tìm đường dẫn ảnh thật từ đường dẫn tương đối hoặc tuyệt đối."""
    p = Path(raw_file)
    if p.is_absolute():
        return p
    candidates = []
    if data_dir is not None:
        candidates.append(data_dir / p)
    candidates.extend([splits_dir / p, PROJECT_ROOT / p])
    for cand in candidates:
        if cand.exists():
            return cand
    raise FileNotFoundError(f"Không tìm thấy ảnh '{raw_file}' trong các thư mục gốc đã cấu hình.")


def load_splits(
    splits_path: Path,
    slug_to_idx: dict[str, int],
    data_dir: Path | None,
) -> tuple[list[tuple[Path, int]], list[tuple[Path, int]], dict[str, int]]:
    """
    Đọc ml/splits.csv, kiểm tra không rò rỉ source_group giữa các tập,
    và chỉ trả về dữ liệu (train, val). Tập test được giữ độc lập hoàn toàn.
    """
    if not splits_path.exists():
        raise FileNotFoundError(f"Không tìm thấy tệp splits: {splits_path}")

    split_groups: dict[str, set[str]] = {"train": set(), "val": set(), "test": set()}
    split_counts: dict[str, int] = {"train": 0, "val": 0, "test": 0}
    train_items: list[tuple[Path, int]] = []
    val_items: list[tuple[Path, int]] = []

    with splits_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for idx, row in enumerate(reader, start=2):
            split = (row.get("split") or "").strip()
            slug = (row.get("class") or "").strip()
            sg = (row.get("source_group") or "").strip()
            raw_file = (row.get("file") or "").strip()

            if split not in split_counts:
                raise ValueError(f"Dòng {idx}: giá trị split không hợp lệ '{split}'.")
            if slug not in slug_to_idx:
                raise ValueError(f"Dòng {idx}: lớp '{slug}' không thuộc classes.json.")
            if not sg:
                raise ValueError(f"Dòng {idx}: thiếu source_group.")

            split_groups[split].add(sg)
            split_counts[split] += 1

            # Tuyệt đối không nạp ảnh test trong quá trình huấn luyện
            if split == "test":
                continue

            img_path = resolve_path(raw_file, data_dir, splits_path.parent)
            label_idx = slug_to_idx[slug]
            if split == "train":
                train_items.append((img_path, label_idx))
            else:
                val_items.append((img_path, label_idx))

    if (split_groups["train"] & split_groups["val"]) or (split_groups["train"] & split_groups["test"]) or (split_groups["val"] & split_groups["test"]):
        raise RuntimeError("Phát hiện chồng lấn source_group giữa train/val/test trong splits.csv.")

    if not train_items or not val_items:
        raise ValueError("Tập train hoặc val đang rỗng trong splits.csv.")

    return train_items, val_items, split_counts


class FoodSplitDataset(Dataset):
    """Dataset PyTorch đọc ảnh theo danh sách (Path, label_idx)."""

    def __init__(self, items: list[tuple[Path, int]], transform: transforms.Compose):
        self.items = items
        self.transform = transform

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, index: int):
        img_path, label = self.items[index]
        with Image.open(img_path) as img:
            rgb = img.convert("RGB")
        return self.transform(rgb), label


def build_transforms() -> tuple[transforms.Compose, transforms.Compose]:
    """
    Tạo biến đổi ảnh:
    - train: tăng cường nhẹ giữ nguyên đặc trưng món ăn Việt.
    - val: Resize(256) + CenterCrop(224) + ImageNet normalize (khớp 100% lúc serving).
    """
    train_tf = transforms.Compose([
        transforms.RandomResizedCrop(224, scale=(0.75, 1.0)),
        transforms.RandomHorizontalFlip(p=0.5),
        transforms.ColorJitter(brightness=0.15, contrast=0.15, saturation=0.10, hue=0.02),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
    ])
    eval_tf = transforms.Compose([
        transforms.Resize(256),
        transforms.CenterCrop(224),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
    ])
    return train_tf, eval_tf


def compute_topk_correct(logits: torch.Tensor, targets: torch.Tensor, topk: tuple[int, ...] = (1, 3)) -> dict[int, int]:
    """Đếm số mẫu đoán đúng trong top-k trên một batch."""
    maxk = min(max(topk), logits.size(1))
    _, pred = logits.topk(maxk, dim=1, largest=True, sorted=True)
    pred = pred.t()
    correct = pred.eq(targets.view(1, -1).expand_as(pred))
    return {k: int(correct[:min(k, maxk)].reshape(-1).float().sum().item()) for k in topk}


def run_epoch(
    model: nn.Module,
    loader: DataLoader,
    criterion: nn.Module,
    device: torch.device,
    optimizer: optim.Optimizer | None = None,
) -> tuple[float, float, float]:
    """Chạy 1 epoch train (nếu có optimizer) hoặc eval, trả về (loss, top1, top3)."""
    is_train = optimizer is not None
    model.train() if is_train else model.eval()

    total_loss = 0.0
    total_top1 = 0
    total_top3 = 0
    total_samples = 0

    ctx = torch.enable_grad() if is_train else torch.no_grad()
    with ctx:
        for inputs, targets in loader:
            inputs = inputs.to(device, non_blocking=True)
            targets = targets.to(device, non_blocking=True)

            if is_train:
                optimizer.zero_grad(set_to_none=True)

            logits = model(inputs)
            loss = criterion(logits, targets)

            if is_train:
                loss.backward()
                optimizer.step()

            batch_size = targets.size(0)
            total_loss += float(loss.item()) * batch_size
            hits = compute_topk_correct(logits, targets, (1, 3))
            total_top1 += hits[1]
            total_top3 += hits[3]
            total_samples += batch_size

    return (
        total_loss / max(total_samples, 1),
        total_top1 / max(total_samples, 1),
        total_top3 / max(total_samples, 1),
    )


def build_mobilenetv2(num_classes: int, weights_name: str, dropout: float) -> nn.Module:
    """Khởi tạo torchvision MobileNetV2 tiền huấn luyện ImageNet và thay lớp cuối."""
    if weights_name == "IMAGENET1K_V2":
        weights = MobileNet_V2_Weights.IMAGENET1K_V2
    else:
        weights = MobileNet_V2_Weights.IMAGENET1K_V1
    model = mobilenet_v2(weights=weights)
    model.classifier = nn.Sequential(
        nn.Dropout(p=dropout),
        nn.Linear(model.last_channel, num_classes),
    )
    return model


def build_criterion_and_loader(
    train_items: list[tuple[Path, int]],
    train_tf: transforms.Compose,
    num_classes: int,
    batch_size: int,
    num_workers: int,
    imbalance_mode: str,
    label_smoothing: float,
    device: torch.device,
) -> tuple[DataLoader, nn.Module]:
    """Tạo DataLoader và loss xử lý mất cân bằng lớp (weighted_loss hoặc weighted_sampler)."""
    counts = Counter(label for _, label in train_items)
    total = len(train_items)

    # Trọng số mượt (1 / sqrt(count)) giúp giảm lệch lớp mà không làm mất ổn định gradient
    raw_weights = np.array(
        [(total / (num_classes * max(counts.get(c, 0), 1))) ** 0.5 for c in range(num_classes)],
        dtype=np.float32,
    )
    norm_weights = raw_weights / raw_weights.mean()

    train_ds = FoodSplitDataset(train_items, train_tf)
    pin = device.type == "cuda"

    if imbalance_mode == "weighted_sampler":
        sample_weights = [float(norm_weights[label]) for _, label in train_items]
        sampler = WeightedRandomSampler(sample_weights, num_samples=len(train_items), replacement=True)
        loader = DataLoader(train_ds, batch_size=batch_size, sampler=sampler, num_workers=num_workers, pin_memory=pin)
        criterion = nn.CrossEntropyLoss(label_smoothing=label_smoothing)
    elif imbalance_mode == "weighted_loss":
        loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, num_workers=num_workers, pin_memory=pin)
        weight_tensor = torch.tensor(norm_weights, dtype=torch.float32, device=device)
        criterion = nn.CrossEntropyLoss(weight=weight_tensor, label_smoothing=label_smoothing)
    else:
        loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, num_workers=num_workers, pin_memory=pin)
        criterion = nn.CrossEntropyLoss(label_smoothing=label_smoothing)

    return loader, criterion


def is_better_metric(
    val_top3: float,
    val_top1: float,
    val_loss: float,
    best_tuple: tuple[float, float, float] | None,
    min_delta: float = 1e-4,
) -> bool:
    """Ưu tiên chọn checkpoint theo val top-3, hòa thì xét val top-1 và val loss."""
    if best_tuple is None:
        return True
    best_top3, best_top1, best_neg_loss = best_tuple
    if val_top3 > best_top3 + min_delta:
        return True
    if abs(val_top3 - best_top3) <= min_delta:
        if val_top1 > best_top1 + min_delta:
            return True
        if abs(val_top1 - best_top1) <= min_delta and (-val_loss) > best_neg_loss:
            return True
    return False


def export_checkpoint_to_onnx(
    model: nn.Module,
    ckpt_path: Path,
    onnx_path: Path,
    opset_version: int = 13,
) -> str:
    """Nạp state_dict tốt nhất lên CPU và xuất sang ONNX hỗ trợ dynamic batch."""
    state = torch.load(ckpt_path, map_location="cpu")
    model_cpu = copy.deepcopy(model).cpu()
    model_cpu.load_state_dict(state["model_state_dict"])
    model_cpu.eval()

    dummy = torch.randn(1, 3, 224, 224, dtype=torch.float32)
    onnx_path.parent.mkdir(parents=True, exist_ok=True)
    export_kwargs: dict = {
        "input_names": ["input"],
        "output_names": ["logits"],
        "dynamic_axes": {"input": {0: "batch_size"}, "logits": {0: "batch_size"}},
        "opset_version": opset_version,
        "do_constant_folding": True,
    }
    # PyTorch >= 2.5 mặc định dynamo=True (cần onnxscript và có thể tách external data); dùng TorchScript exporter khi có cờ dynamo
    if "dynamo" in inspect.signature(torch.onnx.export).parameters:
        export_kwargs["dynamo"] = False

    torch.onnx.export(model_cpu, dummy, str(onnx_path), **export_kwargs)

    sha256 = hashlib.sha256(onnx_path.read_bytes()).hexdigest()
    return sha256


def _softmax_np(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits, axis=1, keepdims=True)
    exp = np.exp(shifted)
    return exp / np.sum(exp, axis=1, keepdims=True)


def verify_pytorch_onnx_equivalence(
    model: nn.Module,
    ckpt_path: Path,
    onnx_path: Path,
    val_items: list[tuple[Path, int]],
    eval_tf: transforms.Compose,
    num_samples: int = 20,
    logit_tol: float = 1e-4,
    prob_tol: float = 1e-5,
) -> dict:
    """
    Kiểm tra tương đương số học giữa PyTorch và ONNX Runtime trên N ảnh val.
    Báo lỗi nếu sai khác vượt ngưỡng hoặc danh sách top-3 khác nhau.
    """
    if not val_items:
        raise ValueError("Không có ảnh val để kiểm tra tương đương PyTorch vs ONNX.")

    sample_subset = val_items[:min(num_samples, len(val_items))]
    tensors = []
    for img_path, _ in sample_subset:
        with Image.open(img_path) as img:
            tensors.append(eval_tf(img.convert("RGB")))
    batch_tensor = torch.stack(tensors, dim=0)

    state = torch.load(ckpt_path, map_location="cpu")
    model_cpu = copy.deepcopy(model).cpu()
    model_cpu.load_state_dict(state["model_state_dict"])
    model_cpu.eval()

    with torch.no_grad():
        pt_logits = model_cpu(batch_tensor).numpy()
    pt_probs = _softmax_np(pt_logits)

    session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    input_name = session.get_inputs()[0].name
    ort_logits = session.run(None, {input_name: batch_tensor.numpy().astype(np.float32)})[0]
    ort_probs = _softmax_np(ort_logits)

    max_logit_diff = float(np.max(np.abs(pt_logits - ort_logits)))
    max_prob_diff = float(np.max(np.abs(pt_probs - ort_probs)))

    pt_top3 = np.argsort(-pt_probs, axis=1)[:, :3]
    ort_top3 = np.argsort(-ort_probs, axis=1)[:, :3]
    top3_match_count = int(np.sum(np.all(pt_top3 == ort_top3, axis=1)))

    passed = (max_logit_diff <= logit_tol) and (max_prob_diff <= prob_tol) and (top3_match_count == len(sample_subset))
    result = {
        "num_images_checked": len(sample_subset),
        "max_abs_logit_diff": max_logit_diff,
        "max_abs_prob_diff": max_prob_diff,
        "logit_tol": logit_tol,
        "prob_tol": prob_tol,
        "top3_exact_match": f"{top3_match_count}/{len(sample_subset)}",
        "passed": passed,
    }
    if not passed:
        raise RuntimeError(f"Kiểm tra tương đương PyTorch vs ONNX không đạt ngưỡng: {result}")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Huấn luyện MobileNetV2 hai giai đoạn cho NauVi (CH1).")
    parser.add_argument("--splits", type=Path, default=PROJECT_ROOT / "ml" / "splits.csv")
    parser.add_argument("--classes", type=Path, default=PROJECT_ROOT / "ml" / "classes.json")
    parser.add_argument("--data-dir", type=Path, default=None, help="Thư mục gốc chứa ảnh nếu đường dẫn trong splits.csv là tương đối")
    parser.add_argument("--out-dir", type=Path, default=PROJECT_ROOT / "ml" / "artifacts")
    parser.add_argument("--labels-out", type=Path, default=PROJECT_ROOT / "ml" / "labels.json")
    parser.add_argument("--weights", choices=("IMAGENET1K_V1", "IMAGENET1K_V2"), default="IMAGENET1K_V1")
    parser.add_argument("--stage1-epochs", type=int, default=8)
    parser.add_argument("--stage1-lr", type=float, default=1e-3)
    parser.add_argument("--stage2-epochs", type=int, default=20)
    parser.add_argument("--stage2-lr", type=float, default=3e-5, help="LR cho các khối features mở khoá ở giai đoạn 2")
    parser.add_argument("--stage2-head-lr", type=float, default=1e-4, help="LR cho lớp classifier ở giai đoạn 2")
    parser.add_argument("--unfreeze-blocks", type=int, default=5, help="Số khối cuối của model.features mở khoá ở giai đoạn 2")
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--num-workers", type=int, default=2)
    parser.add_argument("--weight-decay", type=float, default=1e-4)
    parser.add_argument("--dropout", type=float, default=0.2)
    parser.add_argument("--label-smoothing", type=float, default=0.05)
    parser.add_argument("--imbalance-mode", choices=("weighted_loss", "weighted_sampler", "none"), default="weighted_loss")
    parser.add_argument("--patience", type=int, default=6)
    parser.add_argument("--equiv-samples", type=int, default=20)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--partial-classes",
        action="store_true",
        help="BẢN TẠM: chỉ huấn luyện các lớp có trong splits.csv (chưa đủ 30 món). Mặc định bắt buộc đủ 30 lớp.",
    )
    args = parser.parse_args(argv)

    set_seed(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"[INFO] Thiết bị huấn luyện: {device} | Seed: {args.seed}")

    classes = load_classes(args.classes, args.splits if args.partial_classes else None)
    if args.partial_classes:
        print(f"[CẢNH BÁO] BẢN TẠM: chỉ {len(classes)}/30 lớp: " + ", ".join(c["slug"] for c in classes))
    slug_to_idx = {c["slug"]: idx for idx, c in enumerate(classes)}
    train_items, val_items, split_counts = load_splits(args.splits, slug_to_idx, args.data_dir)
    print(f"[INFO] Số ảnh theo splits.csv -> train={split_counts['train']}, val={split_counts['val']}, test={split_counts['test']} (test KHÔNG dùng khi train)")

    train_tf, eval_tf = build_transforms()
    train_loader, criterion = build_criterion_and_loader(
        train_items=train_items,
        train_tf=train_tf,
        num_classes=len(classes),
        batch_size=args.batch_size,
        num_workers=args.num_workers,
        imbalance_mode=args.imbalance_mode,
        label_smoothing=args.label_smoothing,
        device=device,
    )
    val_loader = DataLoader(
        FoodSplitDataset(val_items, eval_tf),
        batch_size=args.batch_size,
        shuffle=False,
        num_workers=args.num_workers,
        pin_memory=(device.type == "cuda"),
    )

    model = build_mobilenetv2(len(classes), args.weights, args.dropout).to(device)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    log_rows: list[dict] = []
    global_epoch = 0

    # ------------------------------------------------------------------
    # GIAI ĐOẠN 1: Đóng băng thân mạng, huấn luyện classifier (đối chứng phụ)
    # ------------------------------------------------------------------
    print("\n=== GIAI ĐOẠN 1: Đóng băng backbone, huấn luyện lớp cuối ===")
    for p in model.features.parameters():
        p.requires_grad = False
    for p in model.classifier.parameters():
        p.requires_grad = True

    opt1 = optim.AdamW(model.classifier.parameters(), lr=args.stage1_lr, weight_decay=args.weight_decay)
    frozen_ckpt = args.out_dir / "mobilenetv2_frozen_best.pt"
    best_s1: tuple[float, float, float] | None = None
    best_s1_metrics = {}

    for epoch in range(1, args.stage1_epochs + 1):
        global_epoch += 1
        tr_loss, tr_top1, tr_top3 = run_epoch(model, train_loader, criterion, device, opt1)
        va_loss, va_top1, va_top3 = run_epoch(model, val_loader, criterion, device, None)
        is_best = is_better_metric(va_top3, va_top1, va_loss, best_s1)
        if is_best:
            best_s1 = (va_top3, va_top1, -va_loss)
            best_s1_metrics = {"epoch": epoch, "val_loss": va_loss, "val_top1": va_top1, "val_top3": va_top3}
            torch.save({"model_state_dict": model.state_dict(), "val_top3": va_top3, "val_top1": va_top1, "stage": 1}, frozen_ckpt)

        print(
            f"[S1 {epoch:02d}/{args.stage1_epochs}] "
            f"tr_loss={tr_loss:.4f} tr_top1={tr_top1:.3f} tr_top3={tr_top3:.3f} | "
            f"val_loss={va_loss:.4f} val_top1={va_top1:.3f} val_top3={va_top3:.3f}"
            + (" *BEST*" if is_best else "")
        )
        log_rows.append({
            "stage": "stage1_frozen",
            "epoch": epoch,
            "global_epoch": global_epoch,
            "lr": args.stage1_lr,
            "train_loss": round(tr_loss, 6),
            "train_top1": round(tr_top1, 6),
            "train_top3": round(tr_top3, 6),
            "val_loss": round(va_loss, 6),
            "val_top1": round(va_top1, 6),
            "val_top3": round(va_top3, 6),
            "is_best": int(is_best),
        })

    # ------------------------------------------------------------------
    # GIAI ĐOẠN 2: Mở khoá các khối cuối và tinh chỉnh (mô hình CH1)
    # ------------------------------------------------------------------
    print(f"\n=== GIAI ĐOẠN 2: Mở khoá {args.unfreeze_blocks} khối cuối của features và tinh chỉnh ===")
    s1_state = torch.load(frozen_ckpt, map_location=device)
    model.load_state_dict(s1_state["model_state_dict"])

    total_blocks = len(model.features)
    unfreeze_from = max(0, total_blocks - max(1, args.unfreeze_blocks))
    for idx, block in enumerate(model.features):
        req = idx >= unfreeze_from
        for p in block.parameters():
            p.requires_grad = req

    backbone_params = [p for p in model.features.parameters() if p.requires_grad]
    head_params = list(model.classifier.parameters())
    opt2 = optim.AdamW(
        [
            {"params": backbone_params, "lr": args.stage2_lr},
            {"params": head_params, "lr": args.stage2_head_lr},
        ],
        weight_decay=args.weight_decay,
    )
    scheduler = optim.lr_scheduler.CosineAnnealingLR(opt2, T_max=max(args.stage2_epochs, 1), eta_min=1e-6)

    finetuned_ckpt = args.out_dir / "mobilenetv2_finetuned_best.pt"
    best_s2: tuple[float, float, float] | None = None
    best_s2_metrics = {}
    epochs_no_improve = 0

    for epoch in range(1, args.stage2_epochs + 1):
        global_epoch += 1
        current_lr = opt2.param_groups[0]["lr"]
        tr_loss, tr_top1, tr_top3 = run_epoch(model, train_loader, criterion, device, opt2)
        va_loss, va_top1, va_top3 = run_epoch(model, val_loader, criterion, device, None)
        scheduler.step()

        is_best = is_better_metric(va_top3, va_top1, va_loss, best_s2)
        if is_best:
            best_s2 = (va_top3, va_top1, -va_loss)
            best_s2_metrics = {"epoch": epoch, "val_loss": va_loss, "val_top1": va_top1, "val_top3": va_top3}
            torch.save({"model_state_dict": model.state_dict(), "val_top3": va_top3, "val_top1": va_top1, "stage": 2}, finetuned_ckpt)
            epochs_no_improve = 0
        else:
            epochs_no_improve += 1

        print(
            f"[S2 {epoch:02d}/{args.stage2_epochs}] lr={current_lr:.2e} "
            f"tr_loss={tr_loss:.4f} tr_top1={tr_top1:.3f} tr_top3={tr_top3:.3f} | "
            f"val_loss={va_loss:.4f} val_top1={va_top1:.3f} val_top3={va_top3:.3f}"
            + (" *BEST*" if is_best else "")
        )
        log_rows.append({
            "stage": "stage2_finetuned",
            "epoch": epoch,
            "global_epoch": global_epoch,
            "lr": current_lr,
            "train_loss": round(tr_loss, 6),
            "train_top1": round(tr_top1, 6),
            "train_top3": round(tr_top3, 6),
            "val_loss": round(va_loss, 6),
            "val_top1": round(va_top1, 6),
            "val_top3": round(va_top3, 6),
            "is_best": int(is_best),
        })

        if epochs_no_improve >= args.patience:
            print(f"[EARLY STOP] Val top-3 không cải thiện sau {args.patience} epoch.")
            break

    # Ghi CSV log từng epoch
    log_csv_path = args.out_dir / "training_log.csv"
    with log_csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(log_rows[0].keys()))
        writer.writeheader()
        writer.writerows(log_rows)

    # Xuất ONNX cho cả mô hình đối chứng phụ (frozen) và mô hình tinh chỉnh (finetuned)
    frozen_onnx = args.out_dir / "mobilenetv2_frozen_best.onnx"
    finetuned_onnx = args.out_dir / "mobilenetv2_finetuned_best.onnx"
    frozen_sha = export_checkpoint_to_onnx(model, frozen_ckpt, frozen_onnx)
    finetuned_sha = export_checkpoint_to_onnx(model, finetuned_ckpt, finetuned_onnx)

    today_str = datetime.now(timezone.utc).strftime("%Y%m%d")
    model_version = f"mobilenetv2-ft-{today_str}-{finetuned_sha[:7]}"

    # Kiểm tra tương đương số học PyTorch vs ONNX
    equiv_result = verify_pytorch_onnx_equivalence(
        model=model,
        ckpt_path=finetuned_ckpt,
        onnx_path=finetuned_onnx,
        val_items=val_items,
        eval_tf=eval_tf,
        num_samples=args.equiv_samples,
    )
    print(f"\n[EQUIV OK] PyTorch vs ONNX ({equiv_result['num_images_checked']} ảnh): {equiv_result}")

    # Xuất ml/labels.json làm chuẩn ánh xạ chỉ số -> tên món ăn
    labels_payload = {
        "model_version": model_version,
        "onnx_sha256": finetuned_sha,
        "num_classes": len(classes),
        "preprocessing": {
            "resize_short_side": 256,
            "center_crop_size": 224,
            "mean": IMAGENET_MEAN,
            "std": IMAGENET_STD,
            "channel_order": "RGB",
            "tensor_layout": "NCHW",
            "dtype": "float32",
        },
        "classes": [
            {
                "index": idx,
                "id": c["id"],
                "slug": c["slug"],
                "display_name": c["name"],
                "food_name": c["food_name"],
            }
            for idx, c in enumerate(classes)
        ],
    }
    args.labels_out.parent.mkdir(parents=True, exist_ok=True)
    args.labels_out.write_text(json.dumps(labels_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # Lưu metadata đầy đủ để điền MODEL_CARD.md
    metadata = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "model_version": model_version,
        "frozen_onnx_sha256": frozen_sha,
        "finetuned_onnx_sha256": finetuned_sha,
        "versions": {
            "python": platform.python_version(),
            "torch": torch.__version__,
            "torchvision": torchvision.__version__,
            "onnxruntime": ort.__version__,
            "numpy": np.__version__,
            "pillow": PIL.__version__,
        },
        "split_counts": split_counts,
        "hyperparameters": {
            "weights": args.weights,
            "stage1_epochs": args.stage1_epochs,
            "stage1_lr": args.stage1_lr,
            "stage2_epochs": args.stage2_epochs,
            "stage2_lr": args.stage2_lr,
            "stage2_head_lr": args.stage2_head_lr,
            "unfreeze_blocks": args.unfreeze_blocks,
            "batch_size": args.batch_size,
            "imbalance_mode": args.imbalance_mode,
            "label_smoothing": args.label_smoothing,
            "dropout": args.dropout,
            "weight_decay": args.weight_decay,
            "patience": args.patience,
            "seed": args.seed,
        },
        "best_val_stage1_frozen": best_s1_metrics,
        "best_val_stage2_finetuned": best_s2_metrics,
        "pytorch_onnx_equivalence": equiv_result,
    }
    (args.out_dir / "train_metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n[HOÀN TẤT HUẤN LUYỆN]")
    print(f"  - Log epoch:       {log_csv_path}")
    print(f"  - Frozen ONNX:     {frozen_onnx}")
    print(f"  - Finetuned ONNX:  {finetuned_onnx}")
    print(f"  - Labels JSON:     {args.labels_out}")
    print(f"  - Model version:   {model_version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
