"""Gỡ ảnh đã nhận nhầm khỏi raw (chuyển sang _rejected) và khỏi data_manifest.csv: python ml/unpromote.py <slug> 85,86,87-89"""
import csv, shutil, sys
from pathlib import Path
slug = sys.argv[1]; nums = set()
for t in sys.argv[2].split(","):
    lo, _, hi = t.partition("-"); nums |= set(range(int(lo), int(hi or lo) + 1))
names = {f"{slug}_web_{n:03d}.jpg" for n in nums}
rd = Path("ml/data/candidates/_rejected") / slug; rd.mkdir(parents=True, exist_ok=True)
for nm in names:
    p = Path("ml/data/raw", slug, nm)
    if p.exists(): shutil.move(p, rd / nm)
rows = list(csv.reader(open("ml/data_manifest.csv", encoding="utf8", newline="")))
keep = [r for r in rows if not (r and r[0].rsplit("/", 1)[-1] in names)]
csv.writer(open("ml/data_manifest.csv", "w", encoding="utf8", newline="")).writerows(keep)
print("gỡ", len(rows) - len(keep), "dòng")
