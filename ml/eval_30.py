"""Bộ eval 30 tình huống cho hệ thống nhận diện MobileNetV2 (30 món thật của dự án).

Ảnh lấy từ tập test trong ml/splits.csv (chọn ngẫu nhiên có seed, không chọn ảnh dễ),
điều kiện khó tạo bằng biến đổi ảnh thật; ngoài phạm vi và đầu vào lỗi dùng dữ liệu tổng hợp.
Chạy từ thư mục gốc repo:  python ml/eval_30.py
Quy tắc chấm: A,B,C: nhãn đúng nằm trong top-3; D: top-1 < 0,5 (uncertain);
E: HTTP 400. Ngưỡng 0,5 lấy từ appsettings (AiImageService:UncertainThreshold).
"""
import csv, io, json, os, random, sys, datetime
import numpy as np
from PIL import Image, ImageFilter, ImageEnhance, ImageDraw
os.environ["AI_ENGINE"] = "onnx"
sys.path.insert(0, "ai_service")
from fastapi.testclient import TestClient
import main

THRESH = 0.5
cls = json.load(open("ml/classes.json", encoding="utf8"))["classes"]
name = {c["slug"]: c["food_name"] for c in cls}
test = {}
for r in csv.DictReader(open("ml/splits.csv", encoding="utf8")):
    if r["split"] == "test": test.setdefault(r["class"], []).append(r["file"])
rng = random.Random(42)
pick = lambda slug: rng.choice(sorted(test[slug]))
client = TestClient(main.app)

def enc(im, fmt="JPEG"):
    b = io.BytesIO(); im.convert("RGB").save(b, fmt, quality=90); return b.getvalue()
def dark(im): return ImageEnhance.Brightness(im.convert("RGB")).enhance(0.25)
def blur(im): return im.convert("RGB").filter(ImageFilter.GaussianBlur(6))
def rot(im): return im.convert("RGB").rotate(90, expand=True)
def lowres(im): return im.convert("RGB").resize((64, 64)).resize((400, 400))
def crop(im):
    w, h = im.size; return im.convert("RGB").crop((w // 4, h // 4, 3 * w // 4, 3 * h // 4))

def predict(data, fname="a.jpg", ctype="image/jpeg"):
    r = client.post("/predict", files={"file": (fname, data, ctype)})
    return r.status_code, (r.json().get("top3", []) if r.status_code == 200 else [])

cases = []  # (nhom, mo_ta, slug_mong_doi|None, kieu_cham, data, fname, ctype)
A = ["pho-bo", "banh-xeo", "com-tam", "banh-mi", "goi-cuon", "ca-kho-to", "thit-kho-tau", "canh-chua", "che-ba-mau", "ga-nuong"]
for s in A:
    f = pick(s); cases.append(("A", f"Ảnh thật {name[s]} ({os.path.basename(f)})", s, "top3", enc(Image.open(f)), "a.jpg", "image/jpeg"))
B = [("pho-bo", dark, "tối (độ sáng 25%)"), ("bun-rieu", blur, "nhòe (Gaussian 6px)"), ("banh-xeo", rot, "xoay 90°"),
     ("com-tam", lowres, "độ phân giải thấp (64px phóng lại)"), ("goi-cuon", crop, "cắt sát giữa món")]
for s, fn, d in B:
    f = pick(s); cases.append(("B", f"{name[s]}, {d} ({os.path.basename(f)})", s, "top3", enc(fn(Image.open(f))), "b.jpg", "image/jpeg"))
C = ["bun-bo-hue", "bun-cha", "hu-tieu", "banh-beo", "bun-thit-nuong"]
for s in C:
    f = pick(s); cases.append(("C", f"Món dễ nhầm: {name[s]} ({os.path.basename(f)})", s, "top3", enc(Image.open(f)), "c.jpg", "image/jpeg"))
nr = np.random.default_rng(0)
def textimg():
    im = Image.new("RGB", (400, 300), "white"); ImageDraw.Draw(im).text((20, 130), "NauVi eval - khong phai mon an", fill="black"); return im
D = [("Ảnh đen toàn bộ", Image.fromarray(np.zeros((300, 300, 3), "uint8"))),
     ("Ảnh trắng toàn bộ", Image.fromarray(np.full((300, 300, 3), 255, "uint8"))),
     ("Nhiễu ngẫu nhiên", Image.fromarray(nr.integers(0, 256, (300, 300, 3)).astype("uint8"))),
     ("Gradient xám", Image.fromarray(np.tile(np.linspace(0, 255, 300)[None, :, None], (300, 1, 3)).astype("uint8"))),
     ("Ảnh chỉ có chữ", textimg())]
for d, im in D: cases.append(("D", d, None, "uncertain", enc(im), "d.jpg", "image/jpeg"))
E_ = [("Tệp .txt (ContentType text/plain)", b"thuc don hom nay", "menu.txt", "text/plain"),
      ("Nội dung PDF đổi đuôi .jpg", b"%PDF-1.4\n1 0 obj<<>>endobj", "tailieu.jpg", "image/jpeg"),
      ("Tệp rỗng 0 byte", b"", "rong.jpg", "image/jpeg"),
      ("Byte ngẫu nhiên đuôi .png", bytes(nr.integers(0, 256, 5000, dtype="uint8")), "x.png", "image/png"),
      ("Đầu JPEG hợp lệ nhưng cụt", b"\xff\xd8\xff\xe0" + b"\x00" * 20, "cut.jpg", "image/jpeg")]
for d, data, fn, ct in E_: cases.append(("E", d, None, "400", data, fn, ct))

rows, ok_by = [], {}
for i, (g, desc, slug, rule, data, fn, ct) in enumerate(cases, 1):
    code, top3 = predict(data, fn, ct)
    labels = [t["label"] for t in top3]; conf = [round(t["confidence"], 3) for t in top3]
    if rule == "top3": ok = code == 200 and name[slug] in labels; real = "top-3: " +", ".join(f"{l} ({c})" for l, c in zip(labels, conf))
    elif rule == "uncertain": ok = code == 200 and conf[0] < THRESH; real = f"top-1 {labels[0]} ({conf[0]}) {'< 0,5' if ok else '>= 0,5'}"
    else: ok = code == 400; real = f"HTTP {code}"
    rows.append((f"EV{i:02d}", g, desc, {"top3": f"{name[slug] if slug else ''} trong top-3", "uncertain": "top-1 < 0,5 (uncertain)", "400": "HTTP 400"}[rule], real, "Đạt" if ok else "Chưa đạt"))
    ok_by.setdefault(g, []).append(ok)
day = datetime.date.today().isoformat()
with open(f"ml/results/eval30_{day}.csv", "w", encoding="utf8", newline="") as f:
    w = csv.writer(f); w.writerow(["ma", "nhom", "dau_vao", "mong_doi", "thuc_te", "ket_qua"]); w.writerows(rows)
tot = sum(sum(v) for v in ok_by.values())
md = [f"# Bộ eval 30 tình huống, MobileNetV2 `{getattr(main, 'MODEL_VERSION', 'onnx')}` ({day})", "",
      "| Mã | Nhóm | Đầu vào | Mong đợi | Thực tế | Kết quả |", "|---|---|---|---|---|---|"]
md += ["| " + " | ".join(r) + " |" for r in rows]
md += ["", f"**Tổng: {tot}/30 ({tot/30*100:.1f}%)**. " + ", ".join(f"{g}: {sum(v)}/{len(v)}" for g, v in sorted(ok_by.items()))]
open(f"ml/results/eval30_{day}.md", "w", encoding="utf8").write("\n".join(md))
print("\n".join(md))
