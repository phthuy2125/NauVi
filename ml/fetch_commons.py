"""Tải ảnh món ăn có giấy phép mở từ Wikimedia Commons vào thư mục ỨNG VIÊN (cần duyệt tay).

    python ml/fetch_commons.py bun-cha bun-bo-hue mi-quang com-tam
Ảnh -> ml/data/candidates/<slug>/ ; thông tin -> ml/data/candidates/manifest2.csv
(source_group = tác giả, đúng quy ước chống rò rỉ train/test của dự án).
Chỉ lấy giấy phép CC-BY / CC-BY-SA / CC0 / public domain. Tên file Commons KHÔNG đảm bảo đúng món:
phải xem ảnh và xoá ảnh sai trước khi chuyển vào ml/data/raw.
"""
import collections, csv, json, re, sys, time, urllib.parse, urllib.request
from pathlib import Path

API = "https://commons.wikimedia.org/w/api.php"
UA = "NauViDatasetCollector/1.0 (student project; open-license images only)"
OUT = Path("ml/data/candidates")
OK_LIC = re.compile(r"^(cc[- ]by(-sa)?|cc0|pd|public domain)", re.I)
MAX_PER_AUTHOR = 6  # tránh 1 người chiếm cả lớp (cần nhiều nhóm nguồn)
MAX_KEEP = 70
BAD_WORDS = re.compile(r"map|logo|flag|menu|sign|stamp|recipe|diagram|chart|poster|restaurant|street|market", re.I)


def get(params):
    url = API + "?" + urllib.parse.urlencode({**params, "format": "json"})
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
                return json.load(r)
        except Exception:
            time.sleep(2 * (i + 1))
    return {}


def strip(s):
    return re.sub(r"<[^>]+>", "", s or "").strip()


def search(query, limit=120):
    out, off = [], 0
    while len(out) < limit:
        d = get({"action": "query", "list": "search", "srsearch": query, "srnamespace": 6, "srlimit": 50, "sroffset": off})
        hits = d.get("query", {}).get("search", [])
        out += [h["title"] for h in hits]
        if "continue" not in d or not hits:
            break
        off = d["continue"]["sroffset"]
    return out


def info(titles):
    res = []
    for i in range(0, len(titles), 40):
        d = get({"action": "query", "titles": "|".join(titles[i:i + 40]), "prop": "imageinfo",
                 "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1000})
        for p in d.get("query", {}).get("pages", {}).values():
            ii = (p.get("imageinfo") or [None])[0]
            if ii:
                res.append((p["title"], ii))
    return res


def main(slugs):
    classes = {c["slug"]: c for c in json.load(open("ml/classes.json", encoding="utf8"))["classes"]}
    OUT.mkdir(parents=True, exist_ok=True)
    mpath = OUT / "manifest2.csv"
    known = set()
    kp = Path("ml/data/raw/manifest_commons.csv")
    if kp.exists():
        known = {r["source_url_or_note"] for r in csv.DictReader(open(kp, encoding="utf8"))}
    qfile = Path("ml/commons_queries.json")
    custom = json.load(open(qfile, encoding="utf8")) if qfile.exists() else {}
    new = not mpath.exists()
    with open(mpath, "a", newline="", encoding="utf8") as mf:
        w = csv.writer(mf)
        if new:
            w.writerow(["file", "class", "source_group", "author", "license", "source_url_or_note"])
        for slug in slugs:
            c = classes[slug]
            queries = custom.get(slug) or [c["name"], *c.get("aliases", [])]
            titles = []
            for q in queries:
                titles += [t for t in search(q) if t not in titles]
            seen_authors, kept, per_author = {}, 0, collections.Counter()
            (OUT / slug).mkdir(exist_ok=True)
            for title, ii in info(titles):
                md = ii.get("extmetadata", {})
                lic = strip(md.get("LicenseShortName", {}).get("value"))
                if ii.get("mime") not in ("image/jpeg", "image/png") or not OK_LIC.match(lic):
                    continue
                if min(ii["width"], ii["height"]) < 400 or BAD_WORDS.search(title):
                    continue
                author = strip(md.get("Artist", {}).get("value"))[:60] or "unknown"
                if ii["descriptionurl"] in known or per_author[author] >= MAX_PER_AUTHOR:
                    continue
                if kept >= MAX_KEEP:
                    break
                per_author[author] += 1
                url = ii.get("thumburl") or ii["url"]
                name = f"{slug}_{kept + 1:03d}.jpg"
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": UA})
                    data = urllib.request.urlopen(req, timeout=60).read()
                except Exception:
                    continue
                (OUT / slug / name).write_bytes(data)
                grp = seen_authors.setdefault(author, f"cm_{len(seen_authors) + 1:02d}")
                w.writerow([f"{OUT.as_posix()}/{slug}/{name}", slug, grp, author, lic, ii["descriptionurl"]])
                kept += 1
                time.sleep(0.2)
            print(f"{slug}: tìm {len(titles)} file, giữ {kept} ảnh, {len(seen_authors)} nhóm tác giả", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
