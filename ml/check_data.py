"""
Công cụ kiểm tra tính hợp lệ và cân bằng dữ liệu ảnh trước khi chia tập train/val/test.

Kiểm tra:
- Đủ các cột bắt buộc (đặc biệt là `license` và `source_group`).
- Nhãn `class` nằm trong đúng 30 slug ở `ml/classes.json`.
- Tệp ảnh tồn tại thật trên đĩa, mở đọc được bằng Pillow, không nằm trong `wwwroot/images`.
- Phát hiện ảnh trùng nội dung bằng MD5.
- Thống kê số ảnh mỗi lớp, cảnh báo lớp ít hơn ngưỡng (mặc định 30 ảnh).
- Kiểm tra đồng bộ `classes.json` với `SeedData/foods.json`.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image

REQUIRED_COLUMNS = (
    "file",
    "class",
    "source_group",
    "author",
    "license",
    "source_url_or_note",
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_classes(classes_path: Path) -> list[dict]:
    """Đọc và kiểm tra cấu trúc danh sách 30 lớp từ ml/classes.json."""
    if not classes_path.exists():
        raise FileNotFoundError(f"Không tìm thấy tệp lớp: {classes_path}")

    payload = json.loads(classes_path.read_text(encoding="utf-8"))
    classes = payload.get("classes", [])
    if len(classes) != 30:
        raise ValueError(f"classes.json phải có đúng 30 lớp, hiện có {len(classes)} lớp.")

    slugs = [c.get("slug", "").strip() for c in classes]
    if any(not s for s in slugs) or len(set(slugs)) != 30:
        raise ValueError("Slug trong classes.json bị rỗng hoặc trùng lặp.")

    return classes


def check_foods_sync(classes: list[dict], foods_json_path: Path) -> list[str]:
    """Đối chiếu `food_name` trong classes.json với SeedData/foods.json."""
    if not foods_json_path.exists():
        return [f"Không tìm thấy {foods_json_path} để đối chiếu món ăn."]

    foods = json.loads(foods_json_path.read_text(encoding="utf-8"))
    db_names = {f.get("name", "").strip() for f in foods if f.get("name")}
    issues: list[str] = []
    for c in classes:
        slug = c["slug"]
        food_name = c.get("food_name")
        if not food_name:
            issues.append(f"Lớp '{slug}' ({c.get('name')}) chưa có 'food_name' khớp MongoDB/foods.json.")
        elif food_name not in db_names:
            issues.append(f"Lớp '{slug}' có food_name='{food_name}' không tồn tại trong {foods_json_path.name}.")
    return issues


def compute_md5(path: Path) -> str:
    """Tính mã băm MD5 theo từng khối 64KB để tránh tốn RAM."""
    hasher = hashlib.md5()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def is_forbidden_recipe_image(path: Path) -> bool:
    """Chặn dùng ảnh minh hoạ công thức trong wwwroot/images."""
    parts = [p.lower() for p in path.resolve().parts]
    for i in range(len(parts) - 1):
        if parts[i] == "wwwroot" and parts[i + 1] == "images":
            return True
    return False


def resolve_image_path(raw_file: str, search_roots: list[Path]) -> Path:
    """Tìm đường dẫn tệp ảnh từ đường dẫn tuyệt đối hoặc tương đối."""
    candidate = Path(raw_file)
    if candidate.is_absolute():
        return candidate
    for root in search_roots:
        joined = root / candidate
        if joined.exists():
            return joined
    # Trả về theo gốc đầu tiên để báo lỗi đường dẫn rõ ràng
    return search_roots[0] / candidate


def validate_manifest(
    manifest_path: Path,
    classes_path: Path,
    data_dir: Path | None = None,
    foods_json_path: Path | None = None,
    min_per_class: int = 30,
    report_out: Path | None = None,
    strict_foods_sync: bool = False,
    allow_same_class_duplicates: bool = False,
) -> dict:
    """Kiểm tra toàn bộ manifest và trả về tóm tắt kết quả."""
    classes = load_classes(classes_path)
    valid_slugs = {c["slug"] for c in classes}

    if not manifest_path.exists():
        raise FileNotFoundError(f"Không tìm thấy tệp manifest: {manifest_path}")

    search_roots: list[Path] = []
    if data_dir is not None:
        search_roots.append(data_dir)
    search_roots.extend([manifest_path.parent, PROJECT_ROOT])

    errors: list[str] = []
    warnings: list[str] = []
    class_counts: Counter[str] = Counter()
    source_groups_by_class: dict[str, set[str]] = defaultdict(set)
    md5_index: dict[str, list[tuple[int, str, str, Path]]] = defaultdict(list)

    with manifest_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            errors.append("Manifest rỗng hoặc không có dòng tiêu đề CSV.")
            rows: list[dict[str, str]] = []
        else:
            missing_cols = [col for col in REQUIRED_COLUMNS if col not in reader.fieldnames]
            if missing_cols:
                errors.append(f"Manifest thiếu cột bắt buộc: {', '.join(missing_cols)}")
            rows = list(reader)

    if not rows and not errors:
        errors.append("Manifest không có dòng dữ liệu nào.")

    for idx, row in enumerate(rows, start=2):
        raw_file = (row.get("file") or "").strip()
        cls_slug = (row.get("class") or "").strip()
        source_group = (row.get("source_group") or "").strip()
        license_val = (row.get("license") or "").strip()

        row_has_error = False
        if not raw_file:
            errors.append(f"Dòng {idx}: thiếu giá trị cột 'file'.")
            row_has_error = True
        if not source_group:
            errors.append(f"Dòng {idx}: thiếu giá trị bắt buộc 'source_group'.")
            row_has_error = True
        if not license_val:
            errors.append(f"Dòng {idx}: thiếu giá trị bắt buộc 'license'.")
            row_has_error = True
        if not cls_slug:
            errors.append(f"Dòng {idx}: thiếu giá trị cột 'class'.")
            row_has_error = True
        elif cls_slug not in valid_slugs:
            errors.append(f"Dòng {idx}: nhãn '{cls_slug}' không nằm trong 30 lớp ở {classes_path.name}.")
            row_has_error = True

        if not raw_file:
            continue

        img_path = resolve_image_path(raw_file, search_roots)
        if is_forbidden_recipe_image(img_path):
            errors.append(f"Dòng {idx}: không được dùng ảnh minh hoạ trong wwwroot/images ({raw_file}).")
            continue

        if not img_path.is_file():
            errors.append(f"Dòng {idx}: không tìm thấy tệp ảnh '{img_path}'.")
            continue

        # Mở và giải mã ảnh thật để phát hiện ảnh hỏng hoặc giả đuôi
        try:
            with Image.open(img_path) as img:
                img.verify()
            with Image.open(img_path) as img:
                img.load()
        except Exception as exc:
            errors.append(f"Dòng {idx}: không thể đọc ảnh '{img_path}' ({exc}).")
            continue

        md5_val = compute_md5(img_path)
        md5_index[md5_val].append((idx, cls_slug, source_group, img_path))

        if not row_has_error:
            class_counts[cls_slug] += 1
            source_groups_by_class[cls_slug].add(source_group)

    # Kiểm tra trùng lặp MD5
    duplicate_groups = 0
    for md5_val, entries in md5_index.items():
        if len(entries) <= 1:
            continue
        duplicate_groups += 1
        entry_desc = "; ".join(f"dòng {r} ({c}, {sg})" for r, c, sg, _ in entries[:5])
        classes_in_dup = {c for _, c, _, _ in entries}
        groups_in_dup = {sg for _, _, sg, _ in entries}
        msg = f"Trùng ảnh MD5={md5_val[:10]}... ở {len(entries)} dòng: {entry_desc}"
        if len(classes_in_dup) > 1 or len(groups_in_dup) > 1 or not allow_same_class_duplicates:
            errors.append(msg)
        else:
            warnings.append(msg)

    # Kiểm tra cân bằng lớp
    under_threshold = []
    for c in classes:
        slug = c["slug"]
        cnt = class_counts.get(slug, 0)
        if cnt < min_per_class:
            under_threshold.append((slug, cnt))
            warnings.append(f"Lớp '{slug}' chỉ có {cnt} ảnh (< ngưỡng khuyến nghị {min_per_class}).")

    # Đối chiếu SeedData/foods.json
    if foods_json_path is not None:
        sync_issues = check_foods_sync(classes, foods_json_path)
        if strict_foods_sync:
            errors.extend(sync_issues)
        else:
            warnings.extend(sync_issues)

    # Xuất báo cáo cân bằng lớp nếu được yêu cầu
    if report_out is not None:
        report_out.parent.mkdir(parents=True, exist_ok=True)
        with report_out.open("w", encoding="utf-8", newline="") as rf:
            writer = csv.writer(rf)
            writer.writerow(["id", "slug", "name", "food_name", "image_count", "source_group_count", "below_min_threshold"])
            for c in classes:
                slug = c["slug"]
                cnt = class_counts.get(slug, 0)
                sg_cnt = len(source_groups_by_class.get(slug, set()))
                writer.writerow([
                    c["id"],
                    slug,
                    c["name"],
                    c.get("food_name") or "",
                    cnt,
                    sg_cnt,
                    "YES" if cnt < min_per_class else "NO",
                ])

    return {
        "total_rows": len(rows),
        "valid_images": sum(class_counts.values()),
        "duplicate_md5_groups": duplicate_groups,
        "class_counts": dict(class_counts),
        "under_threshold": under_threshold,
        "errors": errors,
        "warnings": warnings,
        "classes": classes,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Kiểm tra dữ liệu ảnh món Việt trước khi chia tập.")
    parser.add_argument("--manifest", type=Path, default=PROJECT_ROOT / "ml" / "data_manifest.csv", help="Đường dẫn tới CSV manifest")
    parser.add_argument("--classes", type=Path, default=PROJECT_ROOT / "ml" / "classes.json", help="Đường dẫn tới classes.json")
    parser.add_argument("--data-dir", type=Path, default=None, help="Thư mục gốc chứa ảnh (nếu file trong manifest là đường dẫn tương đối)")
    parser.add_argument("--foods-json", type=Path, default=PROJECT_ROOT / "SeedData" / "foods.json", help="Tệp foods.json để đối chiếu")
    parser.add_argument("--min-per-class", type=int, default=30, help="Ngưỡng tối thiểu ảnh mỗi lớp để cảnh báo")
    parser.add_argument("--report-out", type=Path, default=None, help="Xuất báo cáo cân bằng lớp ra CSV")
    parser.add_argument("--strict-foods-sync", action="store_true", help="Báo lỗi nếu có lớp chưa khớp foods.json")
    parser.add_argument("--allow-same-class-duplicates", action="store_true", help="Chỉ cảnh báo nếu ảnh trùng nằm trong cùng lớp và cùng source_group")
    args = parser.parse_args(argv)

    try:
        summary = validate_manifest(
            manifest_path=args.manifest,
            classes_path=args.classes,
            data_dir=args.data_dir,
            foods_json_path=args.foods_json,
            min_per_class=args.min_per_class,
            report_out=args.report_out,
            strict_foods_sync=args.strict_foods_sync,
            allow_same_class_duplicates=args.allow_same_class_duplicates,
        )
    except Exception as exc:
        print(f"[LỖI] {exc}", file=sys.stderr)
        return 1

    print("=" * 68)
    print(f"BÁO CÁO KIỂM TRA DỮ LIỆU: {args.manifest}")
    print(f"Tổng số dòng: {summary['total_rows']} | Ảnh hợp lệ: {summary['valid_images']} | Nhóm MD5 trùng: {summary['duplicate_md5_groups']}")
    print("-" * 68)
    print(f"{'ID':<4} {'Slug':<24} {'Số ảnh':>8} {'Trạng thái':<18}")
    print("-" * 68)
    for c in summary["classes"]:
        slug = c["slug"]
        cnt = summary["class_counts"].get(slug, 0)
        status = f"CẢNH BÁO < {args.min_per_class}" if cnt < args.min_per_class else "OK"
        print(f"{c['id']:<4} {slug:<24} {cnt:>8} {status:<18}")
    print("=" * 68)

    if summary["warnings"]:
        print(f"\n[CẢNH BÁO] ({len(summary['warnings'])}):")
        for w in summary["warnings"]:
            print(f"  - {w}")

    if summary["errors"]:
        print(f"\n[LỖI] ({len(summary['errors'])}):", file=sys.stderr)
        for err in summary["errors"]:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print("\n[OK] Manifest hợp lệ, không có lỗi cấu trúc hoặc rò rỉ trùng lặp.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
