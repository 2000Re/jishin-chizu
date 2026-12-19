"""断面のシリーズ用に、cache/ の震源データ(小さい地震も)から data/section/ を作る(jma.py から呼ぶ)。

1本の線で日本を切り、線から左右 HALF_KM 以内で起きた地震を、横から(深さ)見られるようにする。
期間は 2000〜2024年(気象庁が今の形で震源を決めるようになった 1997年10月より後で、データの質がそろっている)。
表示する規模の下限は、地震が MAX_EVENTS 回以下になるいちばん小さい値(M2.0〜5.0)。

線の上の陸と都道府県の名前は、地図データ(data/japan_map.json)で決める(海の上は名前なし)。

  python3 section.py
"""
import json
import math
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent
CACHE = ROOT / "cache"
DATA = ROOT / "data"
OUT = DATA / "section"
Y0, Y1 = 2000, 2024
LEVELS = [2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0]
MAX_EVENTS = 6000

# id, 線の始め(経度, 緯度), 線の終わり, 左右の幅(km), 向きの説明, 海だけのときの名前
# 東西の線は西から東へ(南から見た断面)、南北の線は南から北へ(東から見た断面)。
# 北海道と沖縄は、島の並びに直角に近い向きで切る
SECTIONS = [
    ("section-38n", (138.4, 38.3), (144.4, 38.3), 30, "北緯38.3度", None),
    ("section-139e", (139.7, 33.0), (139.7, 37.4), 30, "東経139.7度", None),
    ("section-135e", (135.7, 32.6), (135.7, 36.2), 30, "東経135.7度", None),
    ("section-hokkaido", (146.0, 41.3), (140.0, 45.3), 30, "南東から北西へ", None),
    ("section-32n", (128.6, 32.6), (133.4, 32.6), 30, "北緯32.6度", None),
    ("section-35n", (135.6, 35.7), (141.8, 35.7), 30, "北緯35.7度", None),
    ("section-40n", (138.6, 40.0), (144.6, 40.0), 30, "北緯40.0度", None),
    ("section-133e", (133.5, 31.8), (133.5, 36.2), 30, "東経133.5度", None),
    ("section-okinawa", (129.7, 24.7), (125.7, 28.3), 30, "南東から北西へ", None),
    ("section-138e", (138.3, 33.3), (138.3, 38.2), 30, "東経138.3度", None),
    ("section-36n", (137.6, 36.4), (143.0, 36.4), 30, "北緯36.4度", None),
    ("section-31n", (136.0, 31.0), (144.0, 31.0), 40, "北緯31.0度", "伊豆諸島の海"),
]


class Line:
    """線の始めを0kmとした、線にそった距離と、線からの距離(km)。線の真ん中の緯度で平面に近似する。"""

    def __init__(self, a, b):
        self.a = a
        lat0 = math.radians((a[1] + b[1]) / 2)
        self.kx, self.ky = 111.32 * math.cos(lat0), 110.57
        dx, dy = (b[0] - a[0]) * self.kx, (b[1] - a[1]) * self.ky
        self.length = math.hypot(dx, dy)
        self.ux, self.uy = dx / self.length, dy / self.length

    def project(self, lon, lat):
        x, y = (lon - self.a[0]) * self.kx, (lat - self.a[1]) * self.ky
        return x * self.ux + y * self.uy, -x * self.uy + y * self.ux

    def point(self, s):
        return (self.a[0] + s * self.ux / self.kx, self.a[1] + s * self.uy / self.ky)


def _inside(ring, lon, lat):
    c = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > lat) != (y2 > lat) and lon < x1 + (lat - y1) / (y2 - y1) * (x2 - x1):
            c = not c
    return c


def land_segments(line):
    """線の上で陸になっているところ [(始めkm, 終わりkm, 都道府県)]。2kmごとに調べる。"""
    feats = json.loads((DATA / "japan_map.json").read_text())["features"]
    polys = []
    for f in feats:
        g = f["geometry"]
        for p in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]):
            r = p[0]
            polys.append((f["properties"]["name_ja"], r, min(x[0] for x in r), max(x[0] for x in r),
                          min(x[1] for x in r), max(x[1] for x in r)))
    segs, cur = [], None
    s = 0.0
    while s <= line.length:
        lon, lat = line.point(s)
        name = next((n for n, r, a, b, c, d in polys if a <= lon <= b and c <= lat <= d and _inside(r, lon, lat)), None)
        if cur and cur[2] == name:
            cur[1] = s
        else:
            if cur:
                segs.append(cur)
            cur = [s, s, name] if name else None
        s += 2.0
    if cur:
        segs.append(cur)
    return [(round(a, 1), round(b + 2, 1), n) for a, b, n in segs]


def places(segs):
    """線が通る都道府県(陸の上を 20km 以上通るもの)を、線の始めからの順に。"""
    tot = {}
    for a, b, n in segs:
        tot[n] = tot.get(n, 0) + b - a
    out = []
    for a, b, n in segs:
        if tot[n] >= 20 and n not in out:
            out.append(n)
    return out


def f(raw, a, b):
    return raw[a - 1:b].decode("ascii", "replace")


def extract():
    lines = [(sid, Line(a, b), half, sid_label, sea, a, b) for sid, a, b, half, sid_label, sea in SECTIONS]
    ev = {sid: [] for sid, *_ in SECTIONS}
    for z in sorted(CACHE.glob("h*.zip")):
        y = int(z.name[1:5])
        if not (Y0 <= y <= Y1):
            continue
        with zipfile.ZipFile(z) as zf:
            for n in zf.namelist():
                for raw in zf.read(n).splitlines():
                    if len(raw) < 96 or raw[:1] != b"J":
                        continue
                    m = f(raw, 53, 54)
                    if not m.strip() or m[0] in "ABC-":
                        continue
                    km, frac = f(raw, 45, 47).strip(), f(raw, 48, 49).strip()
                    try:
                        mag = int(m) / 10
                        lat = int(f(raw, 22, 24)) + float(f(raw, 25, 28).replace(" ", "0") or 0) / 100 / 60
                        lon = int(f(raw, 33, 36)) + float(f(raw, 37, 40).replace(" ", "0") or 0) / 100 / 60
                    except ValueError:
                        continue
                    if mag < LEVELS[0] or not km.isdigit():
                        continue
                    dep = int(km) + (int(frac) / 100 if frac.isdigit() else 0)
                    key = f(raw, 2, 13).replace(" ", "0")
                    for sid, ln, half, *_ in lines:
                        s, d = ln.project(lon, lat)
                        if 0 <= s <= ln.length and abs(d) <= half:
                            ev[sid].append({"t": f"{key[:4]}-{key[4:6]}-{key[6:8]}T{key[8:10]}:{key[10:12]}",
                                            "lat": round(lat, 3), "lon": round(lon, 3), "m": mag,
                                            "d": round(dep, 1), "s": round(s, 1),
                                            "shindo": f(raw, 62, 62).strip(), "dmg": f(raw, 63, 63).strip()})
    OUT.mkdir(parents=True, exist_ok=True)
    index = []
    for sid, ln, half, label, sea, a, b in lines:
        e = sorted(ev[sid], key=lambda x: x["t"])
        min_m = next((lv for lv in LEVELS if sum(1 for x in e if x["m"] >= lv) <= MAX_EVENTS), LEVELS[-1])
        e = [x for x in e if x["m"] >= min_m]
        (OUT / f"{sid}.json").write_text(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n")
        segs = land_segments(ln)
        pl = places(segs)
        dmax = max([x["d"] for x in e] + [100])
        index.append({"id": sid, "a": a, "b": b, "half_km": half, "length_km": round(ln.length, 1), "label": label,
                      "places": pl, "sea": sea, "land": segs, "min_m": min_m, "count": len(e),
                      "depth_max": min(700, math.ceil(dmax / 100) * 100)})
        print(f"{sid} {label} {'・'.join(pl) or sea}: M{min_m}+ {len(e)}, {round(ln.length)}km, depth to {dmax:.0f}km")
    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    extract()
