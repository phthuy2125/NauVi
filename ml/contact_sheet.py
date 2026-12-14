"""Ghép ảnh ứng viên thành bảng có số thứ tự để duyệt mắt: python ml/contact_sheet.py <slug> [trang] -> ghi vào thư mục tạm."""
import sys
from pathlib import Path
from PIL import Image, ImageDraw
slug, page, out = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 0, sys.argv[3]
import os; files = sorted(Path(os.environ.get("SHEET_DIR", f"ml/data/candidates/{slug}")).glob("*.jpg"))
PER, COLS, T = 36, 6, 200
chunk = files[page * PER:(page + 1) * PER]
rows = (len(chunk) + COLS - 1) // COLS
sheet = Image.new("RGB", (COLS * T, rows * T), "white")
d = ImageDraw.Draw(sheet)
for i, f in enumerate(chunk):
    im = Image.open(f); im.thumbnail((T - 4, T - 4))
    x, y = (i % COLS) * T, (i // COLS) * T
    sheet.paste(im, (x + 2, y + 2))
    num = f.stem.split("_")[-1][-3:]
    d.rectangle([x, y, x + 34, y + 16], fill="black"); d.text((x + 3, y + 2), num, fill="yellow")
sheet.save(out, quality=80)
print(len(files), "ảnh;", (len(files) + PER - 1) // PER, "trang")
