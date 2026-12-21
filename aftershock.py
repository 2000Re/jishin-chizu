"""余震のシリーズ: 名前の付いた地震1つについて、本震の前後に震源の近くで起きた地震を地図に描く。

  python3 aftershock.py   # cache/ の震源データ(全部の規模)から data/aftershock/ を作る(jma.py からも呼ぶ)

- 本震: 気象庁「主な被害地震」の表の名前があり、読みが readings.json にある地震。
  表の行に合う震源のうち、いちばん規模の大きいもの(熊本地震なら 4月16日の M7.3)。
- 範囲: 本震の震央を中心にした四角(規模が大きいほど広い)。期間: 本震の10日前〜90日後(前後100日)。
- 表示する規模の下限は、範囲と期間の中の地震が MAX_EVENTS 回以下になるいちばん小さい値(古い年代は小さい地震の記録が少ない)。
- 範囲の中の地震をすべて出す。気象庁が余震と決めたものだけではない(説明欄に書く)。
"""
import datetime as dt
import json
import math
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent
DATA = ROOT / "data"
OUT = DATA / "aftershock"
CACHE = ROOT / "cache"
BEFORE, AFTER = 10, 90  # 前後100日(2026-12-22 に 7日前から10日前に)
MAX_EVENTS = 4000
LEVELS = [2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0]


def half_size(m):
    """範囲(四角)の半分の高さ(緯度の度)。M7以下で1度、M7.5で約1.6度、M8で2.5度、M8.5以上で4度。"""
    return max(1.0, min(4.0, 10 ** (0.4 * (m - 7))))


def mainshocks():
    q = json.loads((DATA / "quakes_m5.json").read_text())
    readings = {k: v for k, v in json.loads((ROOT / "readings.json").read_text()).items() if not k.startswith("_")}
    out, seen = [], set()
    for n in json.loads((DATA / "named.json").read_text()):
        if n["name"] not in readings:
            continue
        c = [e for e in q if n["date"] <= e["t"][:10] <= n["until"] and abs(e["m"] - n["m"]) <= 0.8]
        if not c:
            continue
        main = max(c, key=lambda e: (e["m"], e["t"]))
        eid = "aftershock-" + main["t"][:10].replace("-", "")
        if eid in seen:
            continue
        seen.add(eid)
        h = half_size(main["m"])
        k = math.cos(math.radians(main["lat"]))
        out.append({"id": eid, "name": n["name"], "reading": readings[n["name"]], "main": main,
                    "series": n["until"] != n["date"],  # 何日か続いた地震の名前(熊本地震など)
                    "box": [round(main["lon"] - h / k * 1.2, 3), round(main["lon"] + h / k * 1.2, 3),
                            round(main["lat"] - h, 3), round(main["lat"] + h, 3)]})
    return out


def f(raw, a, b):
    return raw[a - 1:b].decode("ascii", "replace")


def extract():
    mains = mainshocks()
    win = []
    for s in mains:
        t0 = dt.datetime.fromisoformat(s["main"]["t"])
        win.append(((t0 - dt.timedelta(days=BEFORE)).strftime("%Y%m%d%H%M"),
                    (t0 + dt.timedelta(days=AFTER)).strftime("%Y%m%d%H%M"), s, []))
    years = {}
    for a, b, s, _ in win:
        for y in range(int(a[:4]), int(b[:4]) + 1):
            years.setdefault(y, True)
    for z in sorted(CACHE.glob("h*.zip")):
        with zipfile.ZipFile(z) as zf:
            for n in zf.namelist():
                for raw in zf.read(n).splitlines():
                    if len(raw) < 96 or raw[:1] != b"J":
                        continue
                    key = f(raw, 2, 13).replace(" ", "0")
                    if int(key[:4]) not in years:
                        continue
                    hits = [w for w in win if w[0] <= key <= w[1]]
                    if not hits:
                        continue
                    m = f(raw, 53, 54)
                    if not m.strip() or m[0] in "ABC-":
                        continue
                    try:
                        mag = int(m) / 10
                        lat = int(f(raw, 22, 24)) + float(f(raw, 25, 28).replace(" ", "0") or 0) / 100 / 60
                        lon = int(f(raw, 33, 36)) + float(f(raw, 37, 40).replace(" ", "0") or 0) / 100 / 60
                    except ValueError:
                        continue
                    if mag < LEVELS[0]:
                        continue
                    for _, _, s, ev in hits:
                        bx = s["box"]
                        if bx[0] <= lon <= bx[1] and bx[2] <= lat <= bx[3]:
                            ev.append({"t": f"{key[:4]}-{key[4:6]}-{key[6:8]}T{key[8:10]}:{key[10:12]}",
                                       "lat": round(lat, 3), "lon": round(lon, 3), "m": mag,
                                       "shindo": f(raw, 62, 62).strip(), "dmg": f(raw, 63, 63).strip()})
    OUT.mkdir(parents=True, exist_ok=True)
    index = []
    for _, _, s, ev in win:
        ev.sort(key=lambda e: e["t"])
        min_m = next((lv for lv in LEVELS if sum(1 for e in ev if e["m"] >= lv) <= MAX_EVENTS), LEVELS[-1])
        ev = [e for e in ev if e["m"] >= min_m]
        (OUT / f"{s['id']}.json").write_text(json.dumps(ev, ensure_ascii=False, separators=(",", ":")) + "\n")
        index.append({**{k: s[k] for k in ("id", "name", "reading", "box", "series")}, "main": s["main"],
                      "min_m": min_m, "count": len(ev)})
        print(f"{s['id']} {s['name']} M{s['main']['m']} min M{min_m}: {len(ev)}")
    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    extract()
