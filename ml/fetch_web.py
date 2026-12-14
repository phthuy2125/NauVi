"""Tải ảnh ứng viên từ Bing Images vào ml/data/candidates/<slug>/ (cần duyệt tay trước khi chuyển sang raw).

    python ml/fetch_web.py suon-xao-chua-ngot ga-nuong --target 160
Ghi ml/data/candidates/manifest_web.csv (file, class, source_group, author, license, source_url_or_note).
Giấy phép: KHÔNG xác định (ảnh từ web) -> ghi 'web - chưa rõ giấy phép', source_group = tên miền nguồn
(đúng quy ước chống rò rỉ train/test: ảnh cùng trang web thuộc cùng nhóm).
"""
import argparse, csv, hashlib, html, io, json, re, sys, time, urllib.parse
from pathlib import Path
import requests
from PIL import Image

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/1.0 Chrome/124.0 Safari/537.36"}
OUT = Path("ml/data/candidates")
QUERIES = json.load(open("ml/web_queries.json", encoding="utf8"))
BAD_HOST = re.compile(r"pinterest|alamy|shutterstock|gettyimages|istock|dreamstime|123rf|depositphotos|adobe", re.I)


MODS = ["", " món ăn", " ngon", " quán", " nhà làm", " cách làm", " recipe", " Vietnamese", " homemade", " đặc sản", " ảnh", " thực đơn", " bữa cơm", " nhà hàng"]


def search(q):
    from ddgs import DDGS
    try:
        return [(x["image"], x["url"]) for x in DDGS().images(q, region="vn-vi", safesearch="off", max_results=100)]
    except Exception:
        return []


def ahash(im):
    g = im.convert("L").resize((8, 8))
    px = list(g.tobytes()); avg = sum(px) / 64
    return int("".join("1" if p > avg else "0" for p in px), 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slugs", nargs="+")
    ap.add_argument("--target", type=int, default=160)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    mpath = OUT / f"manifest_web_{a.slugs[0]}.csv"
    new = not mpath.exists()
    with open(mpath, "a", newline="", encoding="utf8") as mf:
        w = csv.writer(mf)
        if new:
            w.writerow(["file", "class", "source_group", "author", "license", "source_url_or_note"])
        for slug in a.slugs:
            d = OUT / slug; d.mkdir(exist_ok=True)
            hashes, urls, n = [], set(), len(list(d.glob("*.jpg")))
            for f in Path("ml/data/raw", slug).glob("*.*"):
                try: hashes.append(ahash(Image.open(f)))
                except Exception: pass
            for q in [b + m for m in MODS for b in QUERIES[slug]]:
                if True:
                    if n >= a.target: break
                    items = search(q)
                    time.sleep(1)
                    for murl, purl in items:
                        if n >= a.target: break
                        if murl in urls or BAD_HOST.search(murl): continue
                        urls.add(murl)
                        try:
                            r = requests.get(murl, headers=UA, timeout=15)
                            im = Image.open(io.BytesIO(r.content)); im.load()
                        except Exception:
                            continue
                        if min(im.size) < 300: continue
                        h = ahash(im)
                        if any(bin(h ^ x).count("1") <= 4 for x in hashes): continue
                        hashes.append(h)
                        im = im.convert("RGB")
                        if max(im.size) > 800:
                            s = 800 / max(im.size); im = im.resize((round(im.width * s), round(im.height * s)))
                        n += 1
                        name = f"{slug}_{n:03d}.jpg"
                        im.save(d / name, quality=85)
                        host = urllib.parse.urlparse(purl or murl).netloc.replace("www.", "") or "unknown"
                        w.writerow([f"{OUT.as_posix()}/{slug}/{name}", slug, "web_" + host, host,
                                    "web - chưa rõ giấy phép", purl or murl])
                    mf.flush()
                    time.sleep(0.5)
            print(f"{slug}: {n} ảnh ứng viên", flush=True)


if __name__ == "__main__":
    main()
