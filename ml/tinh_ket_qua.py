"""Tinh ket qua cho bao cao. Dung: python tinh_ket_qua.py chi-phi --tham-so results/tham_so_chi_phi.json
Moi tham so doc tu file JSON, khong co hang so co dinh trong ma."""
import argparse, json, sys


def chi_phi(tham_so):
    g = tham_so["gemini"]
    ty_gia = tham_so["ty_gia_vnd_usd"]
    ket_qua = []
    for m in tham_so["moc"]:
        n = m["so_nguoi"]
        goi = n * g["luot_nhan_dien_moi_nguoi_moi_thang"]
        gemini = goi * (g["token_vao_moi_luot"] * g["usd_moi_trieu_token_vao"]
                        + g["token_ra_moi_luot"] * g["usd_moi_trieu_token_ra"]) / 1e6
        gemini = max(0.0, gemini - g.get("mien_phi_usd_moi_thang", 0))
        ha_tang = sum(m["ha_tang"].values())
        khac = sum(m["dich_vu_khac"].values())
        ket_qua.append({"chi_tiet": {**m["ha_tang"], **m["dich_vu_khac"]},
            "so_nguoi": n, "luot_goi": goi,
            "ha_tang": ha_tang, "gemini": gemini, "khac": khac,
            "tong": ha_tang + gemini + khac,
            "tong_onnx": ha_tang + m.get("onnx_them_tai_nguyen_usd", 0) + khac,
        })
    return ket_qua, ty_gia


def main():
    p = argparse.ArgumentParser()
    p.add_argument("lenh", choices=["chi-phi"])
    p.add_argument("--tham-so", required=True)
    a = p.parse_args()
    with open(a.tham_so, encoding="utf-8") as f:
        ts = json.load(f)
    kq, tg = chi_phi(ts)
    print("Bang 4.1. Chi phi hang thang (USD; VND theo ty gia %d)" % tg)
    dong = [("Ha tang", "ha_tang"), ("Gemini API (doi chung)", "gemini"),
            ("Dich vu khac", "khac"), ("Tong", "tong"),
            ("Tong neu dung ONNX tu chay", "tong_onnx")]
    print("%-30s" % "Hang muc" + "".join("%22s" % ("%d nguoi" % r["so_nguoi"]) for r in kq))
    for ten, k in dong:
        print("%-30s" % ten + "".join("%22s" % ("$%.2f (~%s d)" % (r[k], format(round(r[k] * tg), ",")))
                                      for r in kq))
    print("\nChi tiet tung khoan (USD):")
    for r in kq:
        print(" ", r["so_nguoi"], "nguoi:", r["chi_tiet"])
    print("\nLuot goi Gemini/thang:", [r["luot_goi"] for r in kq])
    for ten, k in [("ha_tang", "ha_tang"), ("gemini", "gemini"), ("khac", "khac")]:
        print("Tang tu moc dau den moc cuoi - %s: $%.2f -> $%.2f" % (ten, kq[0][k], kq[-1][k]))


if __name__ == "__main__":
    sys.exit(main())
