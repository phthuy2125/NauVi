"""Chuyển ảnh ĐÃ DUYỆT từ candidates sang ml/data/raw và ghi ml/data_manifest.csv.
    python ml/promote.py <slug> --reject 1,13,25-30 --max 90
Ảnh bị loại được chuyển sang candidates/_rejected/<slug>/ (không xoá)."""
import argparse, csv, glob, shutil
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("slug"); ap.add_argument("--reject", default=""); ap.add_argument("--max", type=int, default=100); ap.add_argument("--keep", default="")
a = ap.parse_args()
rej = set()
for t in filter(None, a.reject.split(",")):
    lo, _, hi = t.partition("-"); rej |= set(range(int(lo), int(hi or lo) + 1))
def parse(t):
    r = set()
    for x in filter(None, t.split(",")):
        lo, _, hi = x.partition("-"); r |= set(range(int(lo), int(hi or lo) + 1))
    return r
keep = parse(a.keep)
meta = {}
for f in glob.glob("ml/data/candidates/manifest_web*.csv"):
    for r in csv.DictReader(open(f, encoding="utf8")): meta[r["file"]] = r
raw = Path("ml/data/raw") / a.slug; raw.mkdir(parents=True, exist_ok=True)
rejdir = Path("ml/data/candidates/_rejected") / a.slug; rejdir.mkdir(parents=True, exist_ok=True)
n = len(list(raw.glob("*.*"))); ok = 0; rows = []
for f in sorted(Path("ml/data/candidates", a.slug).glob("*.jpg")):
    num = int(f.stem.split("_")[-1])
    if num in rej or (keep and num not in keep) or ok >= a.max or f.as_posix() not in meta:
        shutil.move(f, rejdir / f.name); continue
    n += 1; ok += 1
    name = f"{a.slug}_web_{n:03d}.jpg"
    shutil.move(f, raw / name)
    m = meta[f.as_posix()]
    rows.append([f"ml/data/raw/{a.slug}/{name}", a.slug, m["source_group"], m["author"], m["license"], m["source_url_or_note"]])
with open("ml/data_manifest.csv", "a", newline="", encoding="utf8") as fh:
    csv.writer(fh).writerows(rows)
print(a.slug, "đã nhận", ok, "ảnh; tổng trong raw:", len(list(raw.glob("*.*"))))
