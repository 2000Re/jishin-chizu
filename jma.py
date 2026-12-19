"""気象庁の震源データと「日本付近で発生した主な被害地震」の表を取ってきて、data/ に小さくまとめる。

  python3 jma.py            # 取得(キャッシュにあるファイルは取り直さない)とまとめ
  python3 jma.py --offline  # キャッシュだけでまとめ直す

出典: 気象庁ホームページ(公共データ利用規約 第1.0版)。動画と説明欄には「加工して作成」と書く。
- 震源データ(地震月報(カタログ編)): https://www.data.jma.go.jp/eqev/data/bulletin/hypo.html
- 主な被害地震: https://www.data.jma.go.jp/eqev/data/higai/higai-1995.html , higai1996-new.html

配信元に負荷をかけないよう、ファイルの取得は1つずつ、2秒以上あけて行う。
取ったファイルは cache/ に置き(Git には入れない)、次からは取り直さない。
ただし最新の年のファイルは、気象庁が後から差し替えることがあるので、--refresh-latest のときだけ取り直す。
"""
import argparse
import datetime as dt
import json
import re
import sys
import time
import unicodedata
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent
CACHE = ROOT / "cache"
DATA = ROOT / "data"
BASE = "https://www.data.jma.go.jp/eqev/data/bulletin/"
INDEX = BASE + "hypo.html"
HIGAI = ["https://www.data.jma.go.jp/eqev/data/higai/higai-1995.html",
         "https://www.data.jma.go.jp/eqev/data/higai/higai1996-new.html"]
UA = "jishin-chizu (data visualization; contact via GitHub repository)"
MIN_M = 5.0
BOX = (122, 150, 23, 47)  # 経度・緯度の範囲(日本とその周り)
_last = [0.0]


def get(url):
    wait = 2.0 - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for i in range(4):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                body = r.read()
            _last[0] = time.time()
            return body
        except Exception as e:  # noqa: BLE001
            _last[0] = time.time()
            if i == 3:
                raise
            print(f"retry {url}: {e}", file=sys.stderr)
            time.sleep(10 * (i + 1))


def cached(url, name, refresh=False):
    p = CACHE / name
    if p.exists() and not refresh:
        return p.read_bytes()
    body = get(url)
    CACHE.mkdir(exist_ok=True)
    p.write_bytes(body)
    print("got", name, len(body))
    return body


def fetch(refresh_latest):
    html = cached(INDEX, "hypo.html", refresh=True).decode("utf-8", "replace")
    zips = sorted(set(re.findall(r'href="\./(data/hypo/h\d+\.zip)"', html)))
    if not zips:
        raise SystemExit("震源データの一覧からファイルが見つかりません(ページの形が変わった可能性)")
    latest = max(zips)
    for z in zips:
        cached(BASE + z, Path(z).name, refresh=refresh_latest and z == latest)
    for u in HIGAI:
        cached(u, Path(u).name, refresh=True)


def f(raw, a, b):
    return raw[a - 1:b].decode("ascii", "replace")


def depth(raw):
    """震源の深さ(km)。45〜47桁目が km、48〜49桁目が 0.01km(深さを決め打ちした地震では空白)。記録がなければ None。"""
    km, frac = f(raw, 45, 47).strip(), f(raw, 48, 49).strip()
    if not km.isdigit():
        return None
    return round(int(km) + (int(frac) / 100 if frac.isdigit() else 0), 2)


def parse_hypo():
    out = []
    for z in sorted(CACHE.glob("h*.zip")):
        with zipfile.ZipFile(z) as zf:
            for n in zf.namelist():
                for raw in zf.read(n).splitlines():
                    if len(raw) < 96 or raw[:1] != b"J":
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
                    if mag < MIN_M or not (BOX[0] <= lon <= BOX[1] and BOX[2] <= lat <= BOX[3]):
                        continue
                    t = f"{f(raw, 2, 5)}-{f(raw, 6, 7)}-{f(raw, 8, 9)}T{f(raw, 10, 11).replace(' ', '0')}:{f(raw, 12, 13).replace(' ', '0')}"
                    out.append({"t": t, "lat": round(lat, 3), "lon": round(lon, 3), "m": mag,
                                "d": depth(raw), "shindo": f(raw, 62, 62).strip(),
                                "dmg": f(raw, 63, 63).strip()})
    out.sort(key=lambda e: e["t"])
    return out


def rows(html):
    for tr in re.findall(r"<tr.*?</tr>", html, flags=re.S):
        yield [unicodedata.normalize("NFKC", re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", x)).strip())
               for x in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, flags=re.S)]


def parse_named():
    """主な被害地震の表から、気象庁が付けた地震の名前を取り出す。"""
    out = []
    for fname, ci, mi in (("higai-1995.html", 2, 1), ("higai1996-new.html", 1, 2)):
        html = (CACHE / fname).read_text("utf-8", "replace")
        for c in rows(html):
            if len(c) <= max(ci, mi):
                continue
            m = re.search(r"\((\d{4})年?\)年?\s*(\d+)月\s*(\d+)日", c[0])
            if not m:
                continue
            d = dt.date(int(m[1]), int(m[2]), int(m[3]))
            txt = re.sub(r"※\d*|⇒.*", "", c[ci]).replace("リンクをクリックすると特設サイトに移動します", "")
            if fname == "higai1996-new.html":
                m2 = re.search(r"((?:昭和|平成|令和)\d+年(?:\(\d{4}年\))?)(.*?地震(?:\([^)]*\))?)", txt)
                if not m2:
                    continue
                name = m2[2]
            else:
                name = txt
            name = name.strip()
            if not name or ("津波" in name and "地震" not in name.replace("津波", "")):
                continue
            try:
                mag = float(re.match(r"[\d.]+", c[mi])[0])
            except (TypeError, ValueError):
                continue
            out.append({"date": d.isoformat(),
                        "until": (d + dt.timedelta(days=3)).isoformat() if "~" in c[0] else d.isoformat(),
                        "m": mag, "name": name.replace("(", "（").replace(")", "）")})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--refresh-latest", action="store_true")
    a = ap.parse_args()
    if not a.offline:
        fetch(a.refresh_latest)
    quakes = parse_hypo()
    named = parse_named()
    DATA.mkdir(exist_ok=True)
    (DATA / "quakes_m5.json").write_text(json.dumps(quakes, ensure_ascii=False, separators=(",", ":")) + "\n")
    (DATA / "named.json").write_text(json.dumps(named, ensure_ascii=False, indent=1) + "\n")
    import aftershock  # 余震のシリーズ用に、名前の付いた地震の前後の地震(小さいものも)を取り出す
    aftershock.extract()
    import section  # 断面のシリーズ用に、線の近くの地震(小さいものも)を取り出す
    section.extract()
    years = sorted({e["t"][:4] for e in quakes})
    print(f"quakes M{MIN_M}+: {len(quakes)} ({years[0]}-{years[-1]}), named: {len(named)}")


if __name__ == "__main__":
    main()
