"""毎月の振り返りの回のデータ。気象庁「震源リスト」(日ごとのページ)から、1か月分の地震を集める。

  python3 monthly.py 2026-11      # data/monthly/2026-11.json を作る(すでにあれば何もしない)
  python3 monthly.py --latest     # 出せる月(前の月で、月末の日までリストが出ているもの)を出す

震源リストの値は速報値(暫定値)で、あとで変わることがある。動画と説明欄にそのことを書く。
配信元に負荷をかけないよう、ページは cache/daily/ に保存して使い回し、取得のあいだは2秒あける。
"""
import calendar
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
DATA = ROOT / "data" / "monthly"
CACHE = ROOT / "cache" / "daily"
BASE = "https://www.data.jma.go.jp/eqev/data/daily_map/"
BOX = (122, 150, 23, 47)  # jma.py と同じ範囲(日本とその周り)
KEEP_M = 3.0  # 保存するのは M3以上(動画で使うのは episodes.py の min_m 以上)
UA = "Mozilla/5.0 (compatible; jishin-chizu-bot)"

LINE = re.compile(r"^(\d{4}) +(\d+) +(\d+) +(\d+):(\d+) +([\d.]+) +(\d+)°\s*([\d.]+)'([NS]) +(\d+)°\s*([\d.]+)'([EW])"
                  r" +(\S+) +(\S+) +(\S+)")


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8")


def listed_days():
    """震源リストの目次に出ている日(YYYYMMDD)。"""
    return set(re.findall(r"(\d{8})\.html", get(BASE + "index.html")))


def latest(today):
    """today(date)の前の月が、月末の日までリストに出ていれば "YYYY-MM"、なければ None。"""
    y, m = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
    last = f"{y}{m:02d}{calendar.monthrange(y, m)[1]:02d}"
    try:
        days = listed_days()
    except Exception as e:  # 目次が取れない日は、毎月の回を出さない(次の日にまた見る)
        print("震源リストの目次が取れませんでした:", e, file=sys.stderr)
        return None
    return f"{y}-{m:02d}" if last in days else None


def parse(html):
    pre = re.search(r"<pre>(.*?)</pre>", html, re.S)
    out = []
    for ln in (pre[1] if pre else "").splitlines():
        g = LINE.match(ln.strip())
        if not g:
            continue
        y, mo, d, hh, mi = (int(g[i]) for i in range(1, 6))
        lat = int(g[7]) + float(g[8]) / 60
        lon = int(g[10]) + float(g[11]) / 60
        lat, lon = (-lat if g[9] == "S" else lat), (-lon if g[12] == "W" else lon)
        try:
            m = float(g[14])
        except ValueError:  # マグニチュードが「-」(決まっていない)
            continue
        dep = float(g[13]) if g[13].replace(".", "").isdigit() else None
        if m < KEEP_M or not (BOX[0] <= lon <= BOX[1] and BOX[2] <= lat <= BOX[3]):
            continue
        out.append({"t": f"{y:04d}-{mo:02d}-{d:02d}T{hh:02d}:{mi:02d}", "lat": round(lat, 3), "lon": round(lon, 3),
                    "m": m, "d": dep, "place": g[15], "shindo": "", "dmg": ""})
    return out


def fetch(ym):
    """1か月分を data/monthly/YYYY-MM.json に保存して返す。"""
    p = DATA / f"{ym}.json"
    if p.exists():
        return json.loads(p.read_text())
    y, m = map(int, ym.split("-"))
    CACHE.mkdir(parents=True, exist_ok=True)
    eq = []
    for d in range(1, calendar.monthrange(y, m)[1] + 1):
        f = CACHE / f"{y}{m:02d}{d:02d}.html"
        if not f.exists():
            time.sleep(2)
            f.write_text(get(BASE + f.name))
        day = parse(f.read_text())
        if not day and "<pre>" not in f.read_text():
            raise SystemExit(f"{f.name} に震源のリストがありません")
        eq += day
    eq.sort(key=lambda e: e["t"])
    DATA.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"month": ym, "source": BASE, "eq": eq}, ensure_ascii=False, indent=0))
    return json.loads(p.read_text())


def fetch_day(day):
    """1日分(day は "YYYY-MM-DD")。ページは cache/daily/ に保存して使い回す。"""
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / (day.replace("-", "") + ".html")
    if not f.exists():
        time.sleep(2)
        f.write_text(get(BASE + f.name))
    if "<pre>" not in f.read_text():
        raise SystemExit(f"{f.name} に震源のリストがありません")
    return sorted(parse(f.read_text()), key=lambda e: e["t"])


if __name__ == "__main__":
    if sys.argv[1:] == ["--latest"]:
        from datetime import datetime, timedelta, timezone
        print(latest(datetime.now(timezone(timedelta(hours=9))).date()))
    else:
        r = fetch(sys.argv[1])
        print(sys.argv[1], len(r["eq"]), "quakes (M3+)")
