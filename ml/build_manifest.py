"""Tạo ml/data_manifest.csv từ ảnh trong ml/data/raw/<slug>/<slug>_gNN_MM.<đuôi>.

    python ml/build_manifest.py --min-images 10 --min-groups 4

- source_group = "<slug>_gNN" (duy nhất toàn cục, đúng quy ước chống rò rỉ).
- Tác giả/giấy phép lấy từ ml/data/raw/manifest_commons.csv nếu có; ảnh khác ghi "tự thu thập".
- Bỏ qua file không theo tên chuẩn (ví dụ ảnh chụp màn hình) và lớp quá ít ảnh/nhóm.
"""
import argparse, csv, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GR = re.compile(r"^(?P<slug>.+)_g(?P<g>\d+)_\d+\.(jpg|jpeg|png|webp)$", re.I)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", type=Path, default=ROOT / "ml/data/raw")
    ap.add_argument("--out", type=Path, default=ROOT / "ml/data_manifest.csv")
    ap.add_argument("--min-images", type=int, default=10)
    ap.add_argument("--min-groups", type=int, default=4)
    a = ap.parse_args()
    slugs = {c["slug"] for c in json.loads((ROOT / "ml/classes.json").read_text(encoding="utf-8"))["classes"]}
    meta = {}
    mc = a.raw / "manifest_commons.csv"
    if mc.exists():
        for r in csv.DictReader(mc.open(encoding="utf-8")):
            meta[Path(r["file"]).name] = r
    rows, skipped = [], []
    for d in sorted(p for p in a.raw.iterdir() if p.is_dir() and p.name in slugs):
        items = []
        for f in sorted(d.iterdir()):
            m = GR.match(f.name)
            if m and m["slug"] == d.name:
                items.append((f, m["g"]))
            else:
                skipped.append(str(f))
        if len(items) < a.min_images or len({g for _, g in items}) < a.min_groups:
            print(f"BỎ lớp {d.name}: {len(items)} ảnh, {len({g for _, g in items})} nhóm")
            continue
        for f, g in items:
            r = meta.get(f.name, {})
            rows.append({
                "file": f.relative_to(ROOT).as_posix(), "class": d.name,
                "source_group": f"{d.name}_g{g}",
                "author": r.get("author", "tự thu thập"), "license": r.get("license", "tự thu thập"),
                "source_url_or_note": r.get("source_url_or_note", ""),
            })
    with a.out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["file", "class", "source_group", "author", "license", "source_url_or_note"])
        w.writeheader(); w.writerows(rows)
    print(f"{len(rows)} ảnh, {len({r['class'] for r in rows})} lớp -> {a.out}")
    for s in skipped:
        print("Bỏ qua file không theo quy ước tên:", s)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
