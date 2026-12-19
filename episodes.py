"""投稿する回の一覧。上から順に投稿する(公開済みの回はとばす)。順番を変えたいときは ORDER を並べ替える。

kind:
  overview … 1923〜2024年の M6以上(サンプルとして作ったもの)
  decade   … 10年ごと(1920年代〜2020年代)の M5以上。2020年代はデータのある年まで
  aftershock … 名前の付いた地震1つについて、本震の7日前〜90日後に震源の近くで起きた地震(aftershock.py が data/aftershock/ を作る)
"""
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
}
WINDOW_DAYS = 4


def short_name(nm):
    """「兵庫県南部地震（阪神・淡路大震災）」→「阪神・淡路大震災」。括弧のないものはそのまま。"""
    m = re.search(r"（(.+?)）", nm)
    return m[1] if m else nm


def aftershock(s):
    t0 = dt.datetime.fromisoformat(s["main"]["t"])
    a, b = t0 - dt.timedelta(days=7), t0 + dt.timedelta(days=90)
    nm = short_name(s["name"])
    return {"id": s["id"], "kind": "aftershock", "name": s["name"], "reading": s["reading"], "main": s["main"],
            "series": s.get("series", False),
            "box": s["box"], "view": s["box"], "min_m": s["min_m"], "big_m": max(s["min_m"] + 2, s["main"]["m"] - 1.5),
            "before": 7, "after": 90, "bins": "day", "max_pauses": 6, "count": s["count"],
            "title_main": f"{nm}（{t0.year}年）", "short": nm,
            "thumb": (f"<span style=\"font-size:{92 if len(nm) <= 7 else 74}px\">{nm}</span>"
                      f"<br>前後97日の地震"),
            "label": f"{a.year}年{a.month}月{a.day}日〜" + (f"{b.year}年" if b.year != a.year else "") + f"{b.month}月{b.day}日"}


def aftershocks():
    """余震の回。震災の名前があるもの、最大震度7、地震の数が多いものの順。"""
    p = DATA / "aftershock" / "index.json"
    if not p.exists():
        return []
    idx = json.loads(p.read_text())
    idx.sort(key=lambda s: ("震災" in s["name"], s["main"]["shindo"] == "7", s["count"]), reverse=True)
    return [aftershock(s) for s in idx]


def all_episodes():
    end = last_year()
    out = []
    for o in ORDER:
        out.append(overview() if o == "overview" else decade(o, end))
    return out + aftershocks()


def get(ep_id):
    for e in all_episodes():
        if e["id"] == ep_id:
            return e
    raise SystemExit(f"その回はありません: {ep_id}(episodes.py の一覧: {[e['id'] for e in all_episodes()]})")
