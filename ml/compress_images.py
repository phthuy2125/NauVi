"""Nén ảnh món ăn hàng loạt (PNG/JPG/WebP -> JPG), KHÔNG sửa ảnh gốc.

Cách dùng (chạy từ thư mục gốc dự án):
    python ml/compress_images.py                      # thống kê, chưa ghi gì
    python ml/compress_images.py --run                # nén ml/data/raw -> ml/data/raw_small
    python ml/compress_images.py --run --max-side 1000 --quality 80
    python ml/compress_images.py --run --src wwwroot/images --dst wwwroot/images_small

Ảnh vào web: --max-side 1000..1200, quality 80.
Ảnh train MobileNetV2 (224x224): --max-side 512 là đủ.
Tên file giữ nguyên, chỉ đổi đuôi thành .jpg; cấu trúc thư mục con (theo lớp) giữ nguyên.
"""
import argparse
import sys
from pathlib import Path

from PIL import Image, ImageOps

EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def human(n: float) -> str:
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.1f} {u}"
        n /= 1024


def compress(src: Path, dst: Path, max_side: int, quality: int) -> None:
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)  # giữ đúng chiều ảnh chụp từ điện thoại
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGB", im.size, (255, 255, 255))
            bg.paste(im, mask=im.getchannel("A"))
            im = bg
        else:
            im = im.convert("RGB")
        im.thumbnail((max_side, max_side), Image.LANCZOS)  # chỉ thu nhỏ, không phóng to
        dst.parent.mkdir(parents=True, exist_ok=True)
        im.save(dst, "JPEG", quality=quality, optimize=True, progressive=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", default="ml/data/raw", help="thư mục ảnh gốc")
    ap.add_argument("--dst", default=None, help="thư mục đầu ra (mặc định: <src>_small)")
    ap.add_argument("--max-side", type=int, default=1200, help="cạnh dài tối đa (px)")
    ap.add_argument("--quality", type=int, default=82, help="chất lượng JPEG 1-95")
    ap.add_argument("--run", action="store_true", help="thực sự ghi file (không có = chỉ thống kê)")
    a = ap.parse_args()

    src = Path(a.src)
    dst = Path(a.dst) if a.dst else src.with_name(src.name + "_small")
    if not src.is_dir():
        print(f"Không thấy thư mục {src}")
        return 1
    if dst.resolve() == src.resolve():
        print("Thư mục đầu ra phải khác thư mục gốc (script không ghi đè ảnh gốc).")
        return 1

    files = sorted(p for p in src.rglob("*") if p.suffix.lower() in EXTS)
    total_before = sum(p.stat().st_size for p in files)
    per_dir: dict[str, list[int]] = {}
    for p in files:
        d = per_dir.setdefault(p.parent.name, [0, 0])
        d[0] += 1
        d[1] += p.stat().st_size
    print(f"Thư mục {src}: {len(files)} ảnh, {human(total_before)}")
    for k, (n, s) in sorted(per_dir.items()):
        print(f"  {k:<20} {n:>4} ảnh  {human(s):>10}")

    big = [p for p in files if p.stat().st_size > 200 * 1024]
    print(f"Ảnh > 200 KB: {len(big)}/{len(files)}")
    if not a.run:
        print("\nChưa ghi gì. Thêm --run để nén.")
        return 0

    total_after, fail = 0, 0
    for i, p in enumerate(files, 1):
        out = dst / p.relative_to(src).with_suffix(".jpg")
        try:
            compress(p, out, a.max_side, a.quality)
            total_after += out.stat().st_size
        except Exception as e:  # ảnh hỏng thì bỏ qua, báo cuối
            fail += 1
            print(f"  LỖI {p}: {e}")
        if i % 50 == 0:
            print(f"  ... {i}/{len(files)}")
    ratio = (1 - total_after / total_before) * 100 if total_before else 0
    print(f"\nXong: {human(total_before)} -> {human(total_after)} (giảm {ratio:.0f}%), lỗi {fail}")
    print(f"Ảnh đã nén ở: {dst}  (ảnh gốc giữ nguyên)")
    return 0 if not fail else 2


if __name__ == "__main__":
    sys.exit(main())
