"""投稿する回の一覧。上から順に投稿する(公開済みの回はとばす)。順番を変えたいときは ORDER を並べ替える。

kind:
  overview … 1923〜2024年の M6以上(サンプルとして作ったもの)
  decade   … 10年ごと(1920年代〜2020年代)の M5以上。2020年代はデータのある年まで
  aftershock … 名前の付いた地震1つについて、本震の10日前〜90日後(前後100日)に震源の近くで起きた地震(aftershock.py が data/aftershock/ を作る)
  pref     … 都道府県ごと。その都道府県を真ん中にした地図の範囲で、1923〜2024年に起きた M5以上
  year     … 1年ごと。日本とその周りの M5以上。気象庁の表で名前の付いた地震のある年と、2025年からの新しい年(毎年1本)
  short    … Shorts(縦長)。長尺の回1本につき1本、その回(base)を短くまとめたもの。定期投稿には入れない(short_for)
  month    … 毎月の振り返り。前の月の M3以上(気象庁「震源リスト」の速報値、monthly.py)。翌月の3日から出せる
"""
import math
import datetime as dt
import re
import json
from pathlib import Path

DATA = Path(__file__).parent / "data"


def last_year():
    q = json.loads((DATA / "quakes_m5.json").read_text())
    return int(q[-1]["t"][:4])


def overview(end=2024):
    # 終わりの年は 2024 に固定(新しい年のデータが出ても、同じ内容の回を上げ直さない)
    return {"id": f"overview-1923-{end}", "kind": "overview", "start": 1923, "end": end,
            "min_m": 6.0, "big_m": 7.0, "sec_per_year": 1.0, "bins": "year", "max_pauses": 40,
            "title_main": "日本の地震 およそ100年", "thumb": "<span>日本の地震</span><br>およそ100年", "label": f"1923〜{end}年"}


def decade(d, end):
    e = min(d + 9, end)
    return {"id": f"decade-{d}", "kind": "decade", "start": d, "end": e,
            "min_m": 5.0, "big_m": 7.0, "sec_per_year": 18.0, "bins": "month", "max_pauses": 14,
            "title_main": f"{d}年代の日本の地震", "thumb": f"{d}年代の<br><span>日本の地震</span>", "label": f"{d}〜{e}年"}


# 見られやすそうな順(大きな震災のある年代を先に)。全部出し終わったら、新しい年のデータが出るまで止まる
ORDER = ["overview", 2010, 1990, 2000, 1920, 1940, 1960, 1980, 2020, 1930, 1950, 1970]


# 節目の日(震災の日)。その回は、ふだんの順番では出さず、節目の日の4日前〜前日のあいだに出す。
# 節目の日に検索が増えるので、その少し前に出しておく。期間に出せなかったときは、次の年の節目を待つ
ANNIV = {
    "decade-1990": ("01-17", "阪神・淡路大震災"),
    "decade-2010": ("03-11", "東日本大震災"),
    "decade-1920": ("09-01", "関東大震災"),
    "pref-43": ("04-14", "熊本地震"),
    "pref-05": ("05-26", "日本海中部地震"),
    "pref-04": ("06-12", "1978年6月12日 宮城県沖 M7.4"),
    "pref-15": ("06-16", "新潟地震"),
    "pref-27": ("06-18", "2018年6月18日 大阪府北部 M6.1"),
    "pref-01": ("07-12", "北海道南西沖地震"),
    "year-2024": ("01-01", "能登半島地震"),
    "year-1995": ("01-17", "阪神・淡路大震災"),
    "year-2011": ("03-11", "東日本大震災"),
    "year-2016": ("04-14", "熊本地震"),
    "year-1923": ("09-01", "関東大震災"),
    "year-2018": ("09-06", "北海道胆振東部地震"),
    "year-2004": ("10-23", "新潟県中越地震"),
}
WINDOW_DAYS = 4
# この日より前は、節目の日を見ない(その回は待つ)。1年ごとの回は、10年ごとの回(同じ震災の節目)と
# 同じ年に続けて出さないよう、2027年9月から(最初の節目は 2027年9月6日の北海道胆振東部地震)
ANNIV_FROM = {k: "2027-09-01" for k in ANNIV if k.startswith("year-")}


def short_name(nm):
    """「兵庫県南部地震（阪神・淡路大震災）」→「阪神・淡路大震災」。括弧のないものはそのまま。"""
    m = re.search(r"（(.+?)）", nm)
    return m[1] if m else nm


def aftershock(s):
    t0 = dt.datetime.fromisoformat(s["main"]["t"])
    a, b = t0 - dt.timedelta(days=10), t0 + dt.timedelta(days=90)
    nm = short_name(s["name"])
    return {"id": s["id"], "kind": "aftershock", "name": s["name"], "reading": s["reading"], "main": s["main"],
            "series": s.get("series", False),
            "box": s["box"], "view": s["box"], "min_m": s["min_m"], "big_m": max(s["min_m"] + 2, s["main"]["m"] - 1.5),
            "before": 10, "after": 90, "bins": "day", "max_pauses": 6, "count": s["count"],
            "title_main": f"{nm}（{t0.year}年）", "short": nm,
            "thumb": (f"<span style=\"font-size:{92 if len(nm) <= 7 else 74}px\">{nm}</span>"
                      f"<br>前後100日の地震"),
            "label": f"{a.year}年{a.month}月{a.day}日〜" + (f"{b.year}年" if b.year != a.year else "") + f"{b.month}月{b.day}日"}


# 本震から24時間の地震がこれより少ない回(古い地震で記録が少ないもの)は、長尺も Shorts も出さない
# (2026-12-22 にユーザーと決めた。東南海・北丹後・南海・北伊豆・福井・北但馬の6本)
MIN_FIRST_DAY = 50


def first_day(s):
    """本震から24時間の、震源の近くの地震の数。"""
    t0 = dt.datetime.fromisoformat(s["main"]["t"])
    q = json.loads((DATA / "aftershock" / f"{s['id']}.json").read_text())
    return sum(1 for e in q if 0 <= (dt.datetime.fromisoformat(e["t"]) - t0).total_seconds() < 86400)


def aftershocks():
    """余震の回。震災の名前があるもの、最大震度7、地震の数が多いものの順。"""
    p = DATA / "aftershock" / "index.json"
    if not p.exists():
        return []
    idx = [s for s in json.loads(p.read_text()) if first_day(s) >= MIN_FIRST_DAY]
    idx.sort(key=lambda s: ("震災" in s["name"], s["main"]["shindo"] == "7", s["count"]), reverse=True)
    return [aftershock(s) for s in idx]


# 都道府県(全国地方公共団体コードの順)。地図の都道府県の名前(data/japan_map.json の name_ja)と同じ
PREFS = ["北海道", "青森県", "岩手県", "宮城県", "秋田県", "山形県", "福島県", "茨城県", "栃木県", "群馬県",
         "埼玉県", "千葉県", "東京都", "神奈川県", "新潟県", "富山県", "石川県", "福井県", "山梨県", "長野県",
         "岐阜県", "静岡県", "愛知県", "三重県", "滋賀県", "京都府", "大阪府", "兵庫県", "奈良県", "和歌山県",
         "鳥取県", "島根県", "岡山県", "広島県", "山口県", "徳島県", "香川県", "愛媛県", "高知県", "福岡県",
         "佐賀県", "長崎県", "熊本県", "大分県", "宮崎県", "鹿児島県", "沖縄県"]
# 出す順(コード)。となりの県が続かないよう、地方を入れかえながら並べる
PREF_ORDER = [13, 27, 4, 43, 1, 28, 15, 22, 7, 17, 40, 14, 3, 23, 46, 31, 12, 26, 2, 44, 20, 8, 34, 47,
              6, 24, 39, 10, 30, 42, 5, 18, 38, 11, 25, 32, 9, 33, 21, 45, 16, 29, 36, 19, 35, 41, 37]


def pref_view(name):
    """その都道府県を真ん中にした地図の範囲 [経度0, 経度1, 緯度0, 緯度1]。
    東京都は本州の部分(島は遠すぎるので入れない)を真ん中にする。画面の縦横(1080:900)に合わせる。"""
    feats = json.loads((DATA / "japan_map.json").read_text())["features"]
    g = next(f["geometry"] for f in feats if f["properties"]["name_ja"] == name)
    polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
    if name == "東京都":
        polys = [p for p in polys if p[0][0][1] > 35]
    pts = [x for p in polys for x in p[0]]
    a, b = min(x[0] for x in pts), max(x[0] for x in pts)
    c, d = min(x[1] for x in pts), max(x[1] for x in pts)
    cx, cy = (a + b) / 2, (c + d) / 2
    k = math.cos(math.radians(cy))
    h = max((d - c) / 2 + 0.8, 1.3)
    w = max((b - a) / 2 * k + 0.8, 1.3)
    v = [cx - w / k, cx + w / k, cy - h, cy + h]
    # 名前の付いた M8.5以上の地震の震央が、地図の外のすぐ近く(1度以内)にあるときは、入るように広げる
    # (福島県・茨城県の回に、東北地方太平洋沖地震の震央を入れるため)
    for lon, lat in big_named():
        if v[0] - 1 <= lon <= v[1] + 1 and v[2] - 1 <= lat <= v[3] + 1:
            v = [min(v[0], lon - 0.3), max(v[1], lon + 0.3), min(v[2], lat - 0.3), max(v[3], lat + 0.3)]
    cx, cy = (v[0] + v[1]) / 2, (v[2] + v[3]) / 2
    w, h = (v[1] - v[0]) / 2 * k, (v[3] - v[2]) / 2
    if w / h < 1.2:
        w = h * 1.2
    else:
        h = w / 1.2
    return [round(cx - w / k, 2), round(cx + w / k, 2), round(cy - h, 2), round(cy + h, 2)]


def big_named():
    """気象庁の表で名前の付いた M8.5以上の地震の震央(震源データで、その日のいちばん大きい地震)。"""
    q = json.loads((DATA / "quakes_m5.json").read_text())
    out = []
    for n in json.loads((DATA / "named.json").read_text()):
        if n["m"] < 8.5:
            continue
        c = [e for e in q if n["date"] <= e["t"][:10] <= n["until"]]
        if c:
            e = max(c, key=lambda e: e["m"])
            out.append((e["lon"], e["lat"]))
    return out


def pref(code):
    name = PREFS[code - 1]
    return {"id": f"pref-{code:02d}", "kind": "pref", "pref": name, "start": 1923, "end": 2024,
            "view": pref_view(name), "min_m": 5.0, "big_m": 7.0, "sec_per_year": 2.5, "bins": "year",
            "max_pauses": 8, "title_main": f"{name}とその周りの地震 およそ100年",
            "thumb": (f"<span style=\"font-size:{112 if len(name) <= 3 else 100}px\">{name}</span><br>"
                      "<span style=\"font-size:74px;color:inherit\">とその周りの地震</span>"),
            "label": "1923〜2024年"}


def year_ep(y):
    return {"id": f"year-{y}", "kind": "year", "start": y, "end": y, "min_m": 5.0, "big_m": 7.0,
            "bins": "day", "sec_per_day": 0.7, "max_pauses": 8,
            "title_main": f"{y}年の日本の地震", "thumb": f"<span>{y}年</span>の<br>日本の地震", "label": f"{y}年"}


def years():
    """1年ごとの回。気象庁の表で名前の付いた地震(津波だけの行は除く)があり、震源データのある年。
    震災の名前・最大震度7・規模の大きいものがある年から。"""
    q = json.loads((DATA / "quakes_m5.json").read_text())
    end = int(q[-1]["t"][:4])
    best = {}
    for n in json.loads((DATA / "named.json").read_text()):
        y = int(n["date"][:4])
        if y < 1923 or y > end or "津波" in n["name"]:
            continue
        c = [e for e in q if n["date"] <= e["t"][:10] <= n["until"]]
        if not c:
            continue
        e = max(c, key=lambda e: e["m"])
        k = ("震災" in n["name"], e["shindo"] == "7", n["m"])
        best[y] = max(best.get(y, k), k)
    return [year_ep(y) for y in sorted(best, key=lambda y: best[y], reverse=True) if y <= FIXED_END]


FIXED_END = 2024  # ここまでの年は、名前の付いた地震のある年だけ。これより後の年は毎年1本(new_years)


def new_years():
    """気象庁が新しい年の震源データを出したら、その年の回を1本ずつ足す(2025年から)。
    データが12月まで入っている年だけ(途中までの年は出さない)。"""
    q = json.loads((DATA / "quakes_m5.json").read_text())
    months = {}
    for e in q:
        y = int(e["t"][:4])
        if y > FIXED_END:
            months.setdefault(y, set()).add(int(e["t"][5:7]))
    return [year_ep(y) for y in sorted(months) if 12 in months[y]]


def all_episodes():
    end = last_year()
    out = []
    for o in ORDER:
        out.append(overview() if o == "overview" else decade(o, end))
    out += aftershocks() + [pref(c) for c in PREF_ORDER]
    # 都道府県のあとは1年ごとの回(節目の日のある回は、その期間に出る)
    yr = years()
    out += [e for e in yr if e["id"] not in ANNIV] + [e for e in yr if e["id"] in ANNIV]
    # 新しい年の回は、データが出たら次の投稿で出す(いちばん前に置く)
    return new_years() + out


MONTHLY_FROM = "2026-11"  # 毎月の回は、この月の分から


def month_ep(ym):
    y, m = map(int, ym.split("-"))
    return {"id": f"month-{ym}", "kind": "month", "ym": ym, "start": y, "end": y, "min_m": 3.0, "big_m": 5.0,
            "bins": "day", "sec_per_day": 5.0, "max_pauses": 6,
            "title_main": f"{y}年{m}月の日本の地震", "thumb": f"<span>{y}年{m}月</span>の<br>日本の地震",
            "label": f"{y}年{m}月"}


# Shorts(縦長・1分ほど)。長尺の回1本につき Shorts 1本(id は "short-" + 長尺の id)。関連動画はその長尺。
# 決まった形は short_for() が長尺の種類から作る。ここには形の違うものだけを書く
SHORTS = {
    "short-overview-1923-2024": {
        "base": "overview-1923-2024", "related": "overview-1923-2024", "sec_per_year": 0.25, "max_pauses": 3, "say": "year",
        "intro": "日本の、およそ100年分の地震を、1分で。", "outro": "全部で、{n}回でした。フル版は、関連動画から。",
        "head": "日本の大きな地震 100年<small>{label}・M{mm}以上・気象庁データ</small>",
        "title_html": "<h1>100年分の<br>日本の地震を<br>1分で</h1><p>M{mm}以上・気象庁の震源データ</p>",
        "end_html": "<h1>フル版は<br>関連動画から</h1><p>{label} M{mm}以上 {n}回</p>",
        "thumb": "日本の地震<br><span>およそ100年</span><br>を1分で", "thumb_sub": "M{mm}以上 {n}回",
        "thumb_s": "{label}・気象庁のデータを地図に",
        "title": "日本の地震 およそ100年を1分で｜M{mm}以上 {n}回【気象庁データ】 #shorts",
        "summary": "{label}に日本とその周りで起きたマグニチュード{mm}以上の地震 {n}回を、気象庁の震源データから地図に描き、1分にまとめました。"},
}


def month_short(ym):
    y, m = map(int, ym.split("-"))
    return {
        "sec_per_day": 1.0, "max_pauses": 2, "say": "month",
        "intro": f"{y}年{m}月の、日本の地震。", "outro": "マグニチュード{mm}以上は、{n}回でした。くわしくは、関連動画から。",
        "head": f"{y}年{m}月の日本の地震" + "<small>M{mm}以上・気象庁の震源リスト（速報値）</small>",
        "title_html": f"<h1>{y}年{m}月の<br>日本の地震</h1>" + "<p>M{mm}以上・気象庁の震源リスト</p>",
        "end_html": "<h1>くわしくは<br>関連動画から</h1><p>{label} M{mm}以上 {n}回</p>",
        "thumb": f"<span>{y}年{m}月</span>の<br>日本の地震", "thumb_sub": "M{mm}以上 {n}回",
        "thumb_s": "気象庁の震源リスト（速報値）を地図に",
        "title": f"{y}年{m}月の日本の地震" + "｜M{mm}以上 {n}回を地図で【気象庁データ】 #shorts",
        "summary": "{label}に日本とその周りで起きたマグニチュード{mm}以上の地震 {n}回を、気象庁の「震源リスト」から地図に描きました。"
                   "速報の値なので、あとで変わることがあります。"}


def _short(name, intro, head_small, extra, br=None):
    """10年ごと・都道府県・1年ごとの Shorts の共通の形(name を1分で)。"""
    return {"max_pauses": 3, "intro": intro, "outro": "マグニチュード{mm}以上は、{n}回でした。くわしくは、関連動画から。",
            "head": name + "<small>" + head_small + "</small>",
            "title_html": f"<h1>{br or name}を<br>1分で</h1>" + "<p>M{mm}以上・気象庁の震源データ</p>",
            "end_html": "<h1>くわしくは<br>関連動画から</h1><p>{label} M{mm}以上 {n}回</p>",
            "thumb": f"<span>{br or name}</span><br>を1分で", "thumb_sub": "M{mm}以上 {n}回",
            "thumb_s": "{label}・気象庁のデータを地図に",
            "title": name + "を1分で｜M{mm}以上 {n}回【気象庁データ】 #shorts", **extra}


def short_for(e):
    """長尺の回 e の Shorts の設定。"""
    k = e["kind"]
    if k == "month":
        return month_short(e["ym"])
    if k == "decade":
        d = e["start"]
        return _short(f"{d}年代の日本の地震", f"{d}年代の、日本の地震を、1分で。", "{label}・M{mm}以上・気象庁データ",
                      {"sec_per_year": 3.2, "say": "year",
                       "summary": "{label}に日本とその周りで起きたマグニチュード{mm}以上の地震 {n}回を、気象庁の震源データから地図に描き、1分にまとめました。"},
                      br=f"{d}年代の<br>日本の地震")
    if k == "pref":
        p = e["pref"]
        return _short(f"{p}とその周りの地震 100年", f"{p}と、その周りの、およそ100年の地震を、1分で。",
                      "{label}・地図の範囲のM{mm}以上・気象庁データ",
                      {"sec_per_year": 0.25, "say": "year",
                       "summary": f"{{label}}に{p}とその周り（{{box}}）で起きたマグニチュード{{mm}}以上の地震 {{n}}回を、"
                                  f"気象庁の震源データから地図に描き、1分にまとめました。{p}の外の地震も含みます。"},
                      br=f"{p}と<br>その周り 100年")
    if k == "year":
        y = e["start"]
        return _short(f"{y}年の日本の地震", f"{y}年の、日本の地震を、1分で。", "M{mm}以上・気象庁データ",
                      {"sec_per_day": 0.08, "slow_day": 0.8, "say": "date",
                       "summary": "{label}に日本とその周りで起きたマグニチュード{mm}以上の地震 {n}回を、気象庁の震源データから地図に描き、1分にまとめました。"},
                      br=f"{y}年の<br>日本の地震")
    if k == "aftershock":
        # 本震の1時間前から24時間後まで(最初の1時間はゆっくり)。数は本震からの24時間
        nm, y = e["short"], e["main"]["t"][:4]
        mo, da = int(e["main"]["t"][5:7]), int(e["main"]["t"][8:10])
        rd = e["reading"].split("、")[-1] if "（" in e["name"] else e["reading"]
        # 前震のある回(熊本地震)は「最初の」ではなく「本震からの」
        w, ws = ("本震からの24時間", "本震からの<br>24時間") if e.get("series") else ("最初の24時間", "最初の<br>24時間")
        return {"segs": [[-1 / 24, 0, 48], [0, 1 / 24, 300], [1 / 24, 1, 20]], "max_pauses": 2, "say": "time",
                "mode": "hours", "gap": 0.02,
                "intro": f"{rd}、{w}。", "outro": "本震からの24時間で、{n}回。関連動画も、どうぞ。",
                "head": f"{nm} {w}<small>{y}年{mo}月{da}日・" + "震源の近くのM{mm}以上・気象庁データ</small>",
                "title_html": f"<h1>{nm}<br>{ws}</h1>" + "<p>震源の近くのM{mm}以上・気象庁の震源データ</p>",
                "end_html": "<h1>24時間で<br>{n}回</h1><p>本震のあとの M{mm}以上（震源の近く）</p>",
                "thumb": f"{nm}<br><span>{w}</span>", "thumb_sub": "M{mm}以上 {n}回",
                "thumb_s": f"{y}年{mo}月{da}日・気象庁のデータを地図に",
                "title": f"{nm} {w}" + "｜M{mm}以上 {n}回の地震を地図で【気象庁データ】 #shorts",
                "summary": f"{y}年{mo}月{da}日の{e['name']}の本震から24時間に、震源の近く"
                           "（{box}）で起きたマグニチュード{mm}以上の地震 {n}回を、気象庁の震源データから地図に描きました。"
                           "余震ではないものも含みます。"}
    raise SystemExit(f"この回の Shorts の形はありません: {e['id']}")


def day_ep(day):
    """1日の地震(Shorts の見本用。長尺としては出さない)。day は "YYYY-MM-DD"。"""
    y, m, d = map(int, day.split("-"))
    return {"id": f"day-{day}", "kind": "day", "day": day, "start": y, "end": y, "min_m": 3.0, "big_m": 4.5,
            "bins": "day", "sec_per_day": 36.0, "max_pauses": 3,
            "title_main": f"{y}年{m}月{d}日の日本の地震", "thumb": "", "label": f"{y}年{m}月{d}日"}


def day_short(day):
    y, m, d = map(int, day.split("-"))
    nm = f"{y}年{m}月{d}日の日本の地震"
    return {
        "base": f"day-{day}", "related": "", "max_pauses": 3, "say": "day", "mode": "clock",
        "intro": f"{y}年{m}月{d}日の、日本の地震。", "outro": "マグニチュード{mm}以上は、{n}回でした。",
        "head": nm + "<small>M{mm}以上・気象庁の震源リスト（速報値）</small>",
        "title_html": f"<h1>{y}年<br>{m}月{d}日の<br>日本の地震</h1>" + "<p>M{mm}以上・気象庁の震源リスト</p>",
        "end_html": f"<h1>{m}月{d}日は<br>" + "{n}回</h1><p>M{mm}以上（速報値）</p>",
        "thumb": f"<span>{m}月{d}日</span>の<br>日本の地震", "thumb_sub": "M{mm}以上 {n}回",
        "thumb_s": f"{y}年・気象庁の震源リスト（速報値）を地図に",
        "title": nm + "｜M{mm}以上 {n}回を地図で【気象庁データ】 #shorts",
        "summary": "{label}に日本とその周りで起きたマグニチュード{mm}以上の地震 {n}回を、気象庁の「震源リスト」から地図に描きました。"
                   "速報の値なので、あとで変わることがあります。"}


def short_ep(sid):
    if sid.startswith("short-day-"):
        s = day_short(sid[10:])
        return {"id": sid, "kind": "short", "base": s["base"], "related": s["related"],
                "override": {k: v for k, v in s.items() if k not in ("base", "related")}}
    base = sid[6:]
    s = SHORTS[sid] if sid in SHORTS else short_for(get(base))
    s = {"base": base, "related": base, **s}
    return {"id": sid, "kind": "short", "base": s["base"], "related": s["related"],
            "override": {k: v for k, v in s.items() if k not in ("base", "related")}}


def get(ep_id):
    if ep_id.startswith("short-"):
        return short_ep(ep_id)
    if re.fullmatch(r"day-\d{4}-\d{2}-\d{2}", ep_id):
        return day_ep(ep_id[4:])
    if re.fullmatch(r"month-\d{4}-\d{2}", ep_id):
        return month_ep(ep_id[6:])
    for e in all_episodes():
        if e["id"] == ep_id:
            return e
    raise SystemExit(f"その回はありません: {ep_id}(episodes.py の一覧: {[e['id'] for e in all_episodes()]})")
