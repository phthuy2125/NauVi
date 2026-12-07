"""
Chia dữ liệu thành train / val / test THEO `source_group` để chống rò rỉ dữ liệu.

Đảm bảo:
- Không có `source_group` nào xuất hiện ở hai tập khác nhau.
- Mỗi lớp có mặt ở cả 3 tập (`train`, `val`, `test`).
- Tái lập hoàn toàn với `--seed` cố định.
- Cảnh báo nếu tập `test` có lớp ít hơn `--min-test-per-class` (mặc định 10 ảnh).
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

SPLITS = ("train", "val", "test")
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_valid_slugs(classes_path: Path) -> list[str]:
    """Đọc danh sách slug hợp lệ từ ml/classes.json."""
    payload = json.loads(classes_path.read_text(encoding="utf-8"))
    classes = payload.get("classes", [])
    return [c["slug"] for c in classes]


def _pick_split_for_group(
    group_class_counts: Counter[str],
    split_class_counts: dict[str, Counter[str]],
    class_totals: Counter[str],
    ratios: dict[str, float],
) -> str:
    """
    Chọn split tốt nhất cho một `source_group` sao cho:
    1) Ưu tiên lấp đầy các split chưa có mẫu nào của các lớp trong nhóm.
    2) Giảm thiểu sai lệch bình phương so với tỉ lệ mục tiêu trên từng lớp.
    """
    best_split = "train"
    best_score: tuple[int, float] | None = None

    for split in SPLITS:
        # Điểm ưu tiên 1: có bao nhiêu lớp trong group đang bị thiếu hoàn toàn ở split này
        missing_filled = sum(
            1 for cls in group_class_counts if split_class_counts[split][cls] == 0
        )

        # Điểm ưu tiên 2: tổng sai lệch bình phương chuẩn hoá nếu đặt group vào split này
        sq_error = 0.0
        for cls, total in class_totals.items():
            for s in SPLITS:
                current = split_class_counts[s][cls]
                added = group_class_counts[cls] if s == split else 0
                target = ratios[s] * total
                diff = (current + added) - target
                sq_error += (diff * diff) / max(total, 1)

        # Muốn missing_filled LỚN NHẤT và sq_error NHỎ NHẤT
        candidate_score = (-missing_filled, sq_error)
        if best_score is None or candidate_score < best_score:
            best_score = candidate_score
            best_split = split

    return best_split


def split_by_source_group(
    manifest_path: Path,
    classes_path: Path,
    out_path: Path,
    train_ratio: float = 0.70,
    val_ratio: float = 0.15,
    test_ratio: float = 0.15,
    seed: int = 42,
    min_test_per_class: int = 10,
    require_all_30_classes: bool = False,
) -> dict:
    """Thực hiện chia tập theo `source_group` và ghi kết quả ra `splits.csv`."""
    if train_ratio <= 0 or val_ratio <= 0 or test_ratio <= 0:
        raise ValueError("Các tỉ lệ train/val/test đều phải > 0.")
    if abs((train_ratio + val_ratio + test_ratio) - 1.0) > 1e-6:
        raise ValueError("Tổng train_ratio + val_ratio + test_ratio phải bằng 1.0.")

    valid_slugs = load_valid_slugs(classes_path)
    valid_slug_set = set(valid_slugs)

    with manifest_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError("Manifest rỗng hoặc thiếu tiêu đề CSV.")
        rows = list(reader)

    if not rows:
        raise ValueError("Manifest không có dòng dữ liệu nào để chia tập.")

    groups: dict[str, list[dict[str, str]]] = defaultdict(list)
    class_totals: Counter[str] = Counter()
    class_groups: dict[str, set[str]] = defaultdict(set)

    for idx, row in enumerate(rows, start=2):
        cls_slug = (row.get("class") or "").strip()
        sg = (row.get("source_group") or "").strip()
        if not sg:
            raise ValueError(f"Dòng {idx}: thiếu source_group.")
        if cls_slug not in valid_slug_set:
            raise ValueError(f"Dòng {idx}: nhãn '{cls_slug}' không thuộc classes.json.")
        groups[sg].append(row)
        class_totals[cls_slug] += 1
        class_groups[cls_slug].add(sg)

    present_classes = sorted(class_totals.keys())
    if require_all_30_classes and len(present_classes) != len(valid_slugs):
        missing = [s for s in valid_slugs if s not in class_totals]
        raise ValueError(f"Thiếu {len(missing)} lớp chưa có ảnh: {', '.join(missing[:10])}")

    # Để một lớp có mặt ở cả 3 tập mà không tách source_group, lớp đó phải có >= 3 source_group
    insufficient_groups = [
        (cls, len(class_groups[cls]))
        for cls in present_classes
        if len(class_groups[cls]) < 3
    ]
    if insufficient_groups:
        details = ", ".join(f"{c} ({n} nhóm)" for c, n in insufficient_groups)
        raise ValueError(
            "Không thể chia cả 3 tập (train/val/test) theo source_group vì có lớp ít hơn 3 source_group: "
            + details
        )

    # Sắp xếp cố định trước khi xáo trộn bằng seed để đảm bảo tính xác định
    rng = random.Random(seed)
    group_names = sorted(groups.keys())
    rng.shuffle(group_names)

    # Ưu tiên xếp các nhóm thuộc lớp có ít source_group trước để tránh kẹt ở cuối
    def _group_scarcity(sg_name: str) -> tuple[int, int]:
        classes_in_sg = {(r.get("class") or "").strip() for r in groups[sg_name]}
        min_sg_count = min(len(class_groups[c]) for c in classes_in_sg)
        return (min_sg_count, -len(groups[sg_name]))

    group_names.sort(key=_group_scarcity)

    ratios = {"train": train_ratio, "val": val_ratio, "test": test_ratio}
    split_class_counts: dict[str, Counter[str]] = {s: Counter() for s in SPLITS}
    group_to_split: dict[str, str] = {}

    for sg_name in group_names:
        g_counts = Counter((r.get("class") or "").strip() for r in groups[sg_name])
        chosen_split = _pick_split_for_group(g_counts, split_class_counts, class_totals, ratios)
        group_to_split[sg_name] = chosen_split
        for cls, cnt in g_counts.items():
            split_class_counts[chosen_split][cls] += cnt

    # Kiểm tra lại điều kiện bắt buộc: không rò rỉ nhóm & đủ 3 tập cho mọi lớp có dữ liệu
    for cls in present_classes:
        for split in SPLITS:
            if split_class_counts[split][cls] == 0:
                raise RuntimeError(
                    f"Phân chia thất bại: lớp '{cls}' bị thiếu ở tập '{split}'. "
                    "Hãy bổ sung thêm source_group riêng cho lớp này."
                )

    split_groups_sets = {s: set() for s in SPLITS}
    for sg_name, s in group_to_split.items():
        split_groups_sets[s].add(sg_name)
    assert len(split_groups_sets["train"] & split_groups_sets["val"]) == 0
    assert len(split_groups_sets["train"] & split_groups_sets["test"]) == 0
    assert len(split_groups_sets["val"] & split_groups_sets["test"]) == 0

    # Ghi splits.csv theo thứ tự xác định
    out_rows: list[dict[str, str]] = []
    for sg_name in sorted(groups.keys()):
        assigned = group_to_split[sg_name]
        for row in sorted(groups[sg_name], key=lambda r: (r.get("class", ""), r.get("file", ""))):
            out_rows.append(
                {
                    "file": (row.get("file") or "").strip(),
                    "class": (row.get("class") or "").strip(),
                    "split": assigned,
                    "source_group": sg_name,
                    "author": (row.get("author") or "").strip(),
                    "license": (row.get("license") or "").strip(),
                    "source_url_or_note": (row.get("source_url_or_note") or "").strip(),
                }
            )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["file", "class", "split", "source_group", "author", "license", "source_url_or_note"]
    with out_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(out_rows)

    low_test_classes = [
        (cls, split_class_counts["test"][cls])
        for cls in present_classes
        if split_class_counts["test"][cls] < min_test_per_class
    ]

    return {
        "total_images": len(out_rows),
        "present_classes": present_classes,
        "missing_from_manifest": [s for s in valid_slugs if s not in class_totals],
        "split_class_counts": {s: dict(split_class_counts[s]) for s in SPLITS},
        "split_totals": {s: sum(split_class_counts[s].values()) for s in SPLITS},
        "low_test_classes": low_test_classes,
        "out_path": str(out_path),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Chia train/val/test theo source_group.")
    parser.add_argument("--manifest", type=Path, default=PROJECT_ROOT / "ml" / "data_manifest.csv")
    parser.add_argument("--classes", type=Path, default=PROJECT_ROOT / "ml" / "classes.json")
    parser.add_argument("--out", type=Path, default=PROJECT_ROOT / "ml" / "splits.csv")
    parser.add_argument("--train-ratio", type=float, default=0.70)
    parser.add_argument("--val-ratio", type=float, default=0.15)
    parser.add_argument("--test-ratio", type=float, default=0.15)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--min-test-per-class", type=int, default=10)
    parser.add_argument("--require-all-30-classes", action="store_true")
    args = parser.parse_args(argv)

    try:
        res = split_by_source_group(
            manifest_path=args.manifest,
            classes_path=args.classes,
            out_path=args.out,
            train_ratio=args.train_ratio,
            val_ratio=args.val_ratio,
            test_ratio=args.test_ratio,
            seed=args.seed,
            min_test_per_class=args.min_test_per_class,
            require_all_30_classes=args.require_all_30_classes,
        )
    except Exception as exc:
        print(f"[LỖI] {exc}", file=sys.stderr)
        return 1

    print("=" * 72)
    print(f"ĐÃ CHIA TẬP THEO source_group (seed={args.seed}) → {res['out_path']}")
    print(
        f"Tổng: {res['total_images']} ảnh | "
        f"train={res['split_totals']['train']} | "
        f"val={res['split_totals']['val']} | "
        f"test={res['split_totals']['test']}"
    )
    print("-" * 72)
    print(f"{'Class':<24} {'Train':>8} {'Val':>8} {'Test':>8}")
    print("-" * 72)
    for cls in res["present_classes"]:
        tr = res["split_class_counts"]["train"].get(cls, 0)
        va = res["split_class_counts"]["val"].get(cls, 0)
        te = res["split_class_counts"]["test"].get(cls, 0)
        print(f"{cls:<24} {tr:>8} {va:>8} {te:>8}")
    print("=" * 72)

    if res["missing_from_manifest"]:
        print(
            f"\n[CẢNH BÁO] {len(res['missing_from_manifest'])} lớp trong classes.json chưa có ảnh: "
            + ", ".join(res["missing_from_manifest"])
        )

    if res["low_test_classes"]:
        print(f"\n[CẢNH BÁO] Các lớp có tập test < {args.min_test_per_class} ảnh:")
        for cls, cnt in res["low_test_classes"]:
            print(f"  - {cls}: {cnt} ảnh")

    print("\n[OK] Không có source_group nào xuất hiện ở hai tập.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
