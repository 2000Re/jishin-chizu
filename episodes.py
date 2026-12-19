"""投稿する回の一覧。上から順に投稿する(公開済みの回はとばす)。順番を変えたいときは ORDER を並べ替える。

kind:
  overview … 1923〜2024年の M6以上(サンプルとして作ったもの)
  decade   … 10年ごと(1920年代〜2020年代)の M5以上。2020年代はデータのある年まで
"""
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


def all_episodes():
    end = last_year()
    out = []
    for o in ORDER:
        out.append(overview() if o == "overview" else decade(o, end))
    return out


def get(ep_id):
    for e in all_episodes():
        if e["id"] == ep_id:
            return e
    raise SystemExit(f"その回はありません: {ep_id}(episodes.py の一覧: {[e['id'] for e in all_episodes()]})")
