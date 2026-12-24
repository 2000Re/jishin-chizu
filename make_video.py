"""1回分の動画を作る。

  python3 make_video.py --episode decade-1990 --out out          # 動画・サムネイル・meta.json
  python3 make_video.py --episode decade-1990 --out out --test 20,60   # 読み上げなしで、その秒のコマだけ PNG に

できるもの(out/):
  video.mp4   … 動画(1920×1080, 30fps, 読み上げと BGM 入り)
  thumb.jpg   … サムネイル(1280×720)
  meta.json   … 題名・説明欄・タグなど(youtube_upload.py が使う)

事実は気象庁のデータからだけ取る。地震の名前は気象庁「主な被害地震」の表にあるもので、
読みが readings.json にある(ユーザーが確かめた)ものだけを使う。
"""
import argparse
import base64
import calendar
import datetime as dt
import json
import math
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import wave
from pathlib import Path

import episodes
import monthly

ROOT = Path(__file__).parent
DATA = ROOT / "data"
VOICE = "ja-JP-Chirp3-HD-Aoede"
SH = {"1": "1", "2": "2", "3": "3", "4": "4", "5": "5", "6": "6", "7": "7",
      "A": "5弱", "B": "5強", "C": "6弱", "D": "6強"}
SH_RANK = {"7": 7, "D": 6.5, "6": 6, "C": 5.5, "B": 5.2, "5": 5, "A": 4.8}
DAY = {1: "ついたち", 2: "ふつか", 3: "みっか", 4: "よっか", 5: "いつか", 6: "むいか", 7: "なのか",
       8: "ようか", 9: "ここのか", 10: "とおか", 14: "じゅうよっか", 20: "はつか", 24: "にじゅうよっか"}
HYPO_URL = "https://www.data.jma.go.jp/eqev/data/bulletin/hypo.html"
HIGAI_URL = "https://www.data.jma.go.jp/eqev/data/higai/higai-1995.html"
HIGAI2_URL = "https://www.data.jma.go.jp/eqev/data/higai/higai1996-new.html"


def tts(text, out):
    """Google Cloud Text-to-Speech。キーは環境変数 GOOGLE_TTS_API_KEY(GitHub Secrets)。
    キーがない環境(キーを自動で付けるプロキシの中)では仮の値を送る。"""
    key = os.environ.get("GOOGLE_TTS_API_KEY") or "dummy"
    body = {"input": {"text": text}, "voice": {"languageCode": "ja-JP", "name": VOICE},
            "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": 48000, "speakingRate": 1.05}}
    req = urllib.request.Request("https://texttospeech.googleapis.com/v1/text:synthesize",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "X-Goog-Api-Key": key})
    with urllib.request.urlopen(req, timeout=60) as r:
        Path(out).write_bytes(base64.b64decode(json.load(r)["audioContent"]))
    with wave.open(str(out)) as w:
        return w.getnframes() / w.getframerate()


def yfrac(t):
    d = dt.datetime.fromisoformat(t)
    s, e = dt.datetime(d.year, 1, 1), dt.datetime(d.year + 1, 1, 1)
    return d.year + (d - s) / (e - s)


def match_names(eq, readings):
    """気象庁の表の名前を、震源データの地震に付ける。読みのない名前は使わずに一覧で返す。"""
    unread = set()
    # どの地震に名前を付けるかは、日本全体の M5以上の中で決める(地図の範囲の中だけで探すと、
    # 範囲の外の名前の付いた地震と同じ日の別の地震に、まちがって名前が付くため)
    allq = json.loads((DATA / "quakes_m5.json").read_text())
    key = lambda e: (e["t"], e["lat"], e["lon"], e["m"])
    by_key = {}
    for e in eq:
        by_key.setdefault(key(e), []).append(e)
    for n in json.loads((DATA / "named.json").read_text()):
        c = [e for e in allq if n["date"] <= e["t"][:10] <= n["until"] and abs(e["m"] - n["m"]) <= 0.8]
        if not c:
            continue
        if n["name"] not in readings:
            unread.add(n["name"])
            continue
        if n["until"] != n["date"]:  # 「~」のある行(数日続いた地震)は M6.5 以上をすべて
            c = [e for e in c if e["m"] >= 6.5] or c[:1]
        else:
            c = sorted(c, key=lambda e: (abs(e["m"] - n["m"]), e["t"]))[:1]
        for g in c:
            for e in by_key.get(key(g), []):
                e["jname"], e["nread"] = n["name"], readings[n["name"]]
    return sorted(unread)


def pick_pauses(ep, eq):
    """止める場面を選ぶ。名前のある地震は必ず。ほかは震度・被害・規模の大きい順に、
    すでに選んだ地震から3日以内のもの(同じ地震の余震など)は除いて max_pauses まで。"""
    gap = (30 if ep["kind"] == "pref" else 3) / 365  # 年の単位で3日(100年の回は30日)
    if ep["kind"] == "overview":
        cand = [e for e in eq if e["m"] >= 8.0 or e["shindo"] == "7" or e["dmg"] in ("6", "7") or e.get("jname")]
    elif ep["kind"] == "aftershock":
        # 本震と、震度・規模の大きい地震(本震の前の地震も含む)。日の単位で、選んだ地震から3時間以内はとばす
        gap = ep.get("gap", 3 / 24)
        cand = [e for e in eq if e.get("jname") or e["shindo"] in SH_RANK or e["m"] >= ep["main"]["m"] - 1.5]
    elif ep["kind"] == "month":
        # 毎月の回は日の単位。M5以上(少ない月は大きい方から3つ)を、1日以内に続くものは除いて
        gap = 1
        cand = [e for e in eq if e["m"] >= ep["big_m"]] or sorted(eq, key=lambda e: -e["m"])[:3]
    elif ep["kind"] == "day":
        # 1日の回: M4.5以上(少ない日は大きい方から3つ)。30分以内で近い場所のものは除いて
        gap = 1 / 48
        cand = [e for e in eq if e["m"] >= ep["big_m"]] or sorted(eq, key=lambda e: -e["m"])[:3]
    elif ep["kind"] == "year":
        gap = 3  # 1年の回は日の単位
        cand = [e for e in eq if e.get("jname") or e["m"] >= 6.5 or e["shindo"] in ("7", "D", "6", "C", "B")
                or e["dmg"] in ("3", "4", "5", "6", "7")]
    else:
        cand = [e for e in eq if e.get("jname") or e["m"] >= 7.0 or e["shindo"] in ("7", "D", "6", "C")
                or e["dmg"] in ("4", "5", "6", "7")]

    def score(e):
        dmg = int(e["dmg"]) if e["dmg"].isdigit() else 0
        if ep["kind"] == "pref":  # 100年の回は、震度の記録のない古い大地震も残るよう、被害と規模を先に見る
            return (1 if e.get("jname") else 0, e["m"], SH_RANK.get(e["shindo"], 0), dmg)
        return (1 if e.get("jname") else 0, SH_RANK.get(e["shindo"], 0), dmg, e["m"])

    chosen = []
    for e in sorted(cand, key=score, reverse=True):
        near = [c for c in chosen if abs(c["y"] - e["y"]) < gap
                and (ep["kind"] not in ("month", "day") or abs(c["lat"] - e["lat"]) + abs(c["lon"] - e["lon"]) < 2)]
        if near and not (e.get("jname") and all(c.get("jname") != e["jname"] for c in near)):
            continue
        if len(chosen) >= ep["max_pauses"] and not e.get("jname"):
            continue
        chosen.append(e)
    return sorted(chosen, key=lambda e: e["t"])


PLACE = {}


def say_short(e, how="year"):
    """Shorts の止める場面。year: 年と名前だけ(名前のない地震はマグニチュード)。
    time: 時刻・名前・マグニチュード・最大震度。month: 毎月の回と同じ(日付・マグニチュード・震央地名)。"""
    if how == "month":
        return say_pause(e, "month")
    if how == "day":  # 1日の回: 時刻・マグニチュード・震央地名(確かめた読みのあるものだけ)
        hh, mi = int(e["t"][11:13]), int(e["t"][14:16])
        s = f"{hh}時{mi}分。マグニチュード{e['m']:.1f}。"
        return s + (PLACE[e["place"]] + "。" if PLACE.get(e["place"]) else "")
    if how == "date":  # 1年の回: 日付と名前(名前のない地震はマグニチュード)
        mo, d = int(e["t"][5:7]), int(e["t"][8:10])
        s = f"{mo}月{DAY.get(d, f'{d}にち')}。"
        if e.get("jname"):
            return s + (e["nread"].split("、")[-1] if "（" in e["jname"] else e["nread"]) + "。"
        return s + f"マグニチュード{e['m']:.1f}。"
    if how == "time":
        hh, mi = int(e["t"][11:13]), int(e["t"][14:16])
        s = f"{hh}時{mi}分。"
        if e.get("jname"):
            s += (e["nread"].split("、")[-1] if "（" in e["jname"] else e["nread"]) + "。"
        return s + f"マグニチュード{e['m']:.1f}" + (f"、最大震度{e['sh']}。" if e["sh"] else "。")
    s = f"{int(e['t'][:4])}年。"
    if e.get("jname"):  # 「関東地震（関東大震災）」は、よく知られた震災の名前の方だけ読む
        s += (e["nread"].split("、")[-1] if "（" in e["jname"] else e["nread"]) + "。"
    return s if e.get("jname") else s + f"マグニチュード{e['m']:.1f}。"  # 名前のある地震は、マグニチュードは画面だけ


def say_pause(e, kind=""):
    y, m, d = map(int, e["t"][:10].split("-"))
    s = ("" if kind == "month" else f"{y}年") + f"{m}月{DAY.get(d, f'{d}にち')}。"
    if e.get("jname"):
        s += e["nread"] + "。"
    s += f"マグニチュード{e['m']:.1f}"
    s += f"、最大震度{e['sh']}。" if e["sh"] else "。"
    if kind == "month" and PLACE.get(e["place"]):  # 毎月の回は、確かめた読みのある震央地名を、マグニチュードのあとに
        s += PLACE[e["place"]].replace("・", "、") + "。"
    return s


def place_readings():
    p = ROOT / "place_readings.json"
    d = json.loads(p.read_text()) if p.exists() else {}
    return {k: v for k, v in d.items() if not k.startswith("_")} if d.get("_confirmed") else {}


def texts(ep, n):
    s, e, mm = ep.get("start"), ep.get("end"), f"{ep['min_m']:g}"
    years = (e - s + 1) if s else 0
    if ep["kind"] == "aftershock":
        y, m, d = map(int, ep["main"]["t"][:10].split("-"))
        what = "本震は、" if ep.get("series") else ""
        intro = (f"{ep['reading']}。{what}{y}年{m}月{DAY.get(d, f'{d}にち')}に起きた、マグニチュード{ep['main']['m']:.1f}の地震です。"
                 f"その前の{ep['before']}日間と、あとの{ep['after']}日間に、震源の近くで起きた、"
                 f"マグニチュード{mm}以上の地震を、気象庁のデータで見ていきます。")
        outro = f"本震のあとの{ep['after']}日間に、震源の近くで起きたマグニチュード{mm}以上の地震は、{n}回でした。"
        return intro, outro
    if ep["kind"] == "month":
        y, m = map(int, ep["ym"].split("-"))
        intro = (f"{y}年{m}月。日本とその周りで起きた、マグニチュード{mm}以上の地震を、1日ずつ、"
                 "気象庁の震源リストで見ていきます。速報の値なので、あとで変わることがあります。")
        outro = f"{y}年{m}月の1か月。日本とその周りで起きた、マグニチュード{mm}以上の地震は、{n}回でした。"
        return intro, outro
    if ep["kind"] == "year":
        intro = f"{s}年。日本とその周りで起きた、マグニチュード{mm}以上の地震を、1日ずつ、気象庁のデータで見ていきます。"
        outro = f"{s}年の1年間。日本とその周りで起きた、マグニチュード{mm}以上の地震は、{n}回でした。"
        return intro, outro
    if ep["kind"] == "pref":
        intro = (f"{ep['pref']}と、その周り。{s}年から、{e}年まで。この地図の範囲で起きた、"
                 f"マグニチュード{mm}以上の地震を、気象庁のデータで見ていきます。")
        outro = f"{s}年から、{e}年までの、およそ100年。{ep['pref']}とその周りで起きた、マグニチュード{mm}以上の地震は、{n}回でした。"
        return intro, outro
    if ep["kind"] == "overview":
        intro = f"{s}年から、{e}年まで。日本とその周りで起きた、マグニチュード{mm}以上の地震を、気象庁のデータで見ていきます。"
        outro = f"{s}年から、{e}年までの、およそ100年。マグニチュード{mm}以上の地震は、{n}回でした。"
    else:
        intro = f"{s}年代。{s}年から、{e}年まで。日本とその周りで起きた、マグニチュード{mm}以上の地震を、気象庁のデータで見ていきます。"
        outro = f"{s}年から、{e}年までの{years}年間。マグニチュード{mm}以上の地震は、{n}回でした。"
    return intro, outro


def mmss(t):
    t = int(t)
    return f"{t // 60}:{t % 60:02d}"


def build(ep, out, with_voice=True):
    if ep["kind"] == "short":  # Shorts: もとの長尺の回を、速く・止める場面を少なくして縦長で
        ep = {**episodes.get(ep["base"]), **ep["override"], "short_id": ep["id"]}
    readings = {k: v for k, v in json.loads((ROOT / "readings.json").read_text()).items() if not k.startswith("_")}
    if ep["kind"] == "aftershock":
        # 時間の単位は「本震からの日数」。最初の1日をゆっくり、あとは速く
        t0 = dt.datetime.fromisoformat(ep["main"]["t"])
        eq = [dict(e) for e in json.loads((DATA / "aftershock" / f"{ep['id']}.json").read_text())]
        for e in eq:
            e["y"] = (dt.datetime.fromisoformat(e["t"]) - t0).total_seconds() / 86400
        b, a = ep["before"], ep["after"]
        segs = [(-b, -1, 3.0), (-1, 0, 10.0), (0, 1, 60.0), (1, 7, 8.0), (7, a, 1.2)]
        if ep.get("segs"):  # Shorts: その範囲だけ
            segs = [tuple(x) for x in ep["segs"]]
            eq = [e for e in eq if segs[0][0] <= e["y"] < segs[-1][1]]
    elif ep["kind"] == "month":
        # 時間の単位は「月の1日からの日数」。気象庁「震源リスト」(速報値)から
        y, m = map(int, ep["ym"].split("-"))
        t0 = dt.datetime(y, m, 1)
        ndays = calendar.monthrange(y, m)[1]
        eq = [dict(e) for e in monthly.fetch(ep["ym"])["eq"] if e["m"] >= ep["min_m"]]
        for e in eq:
            e["y"] = (dt.datetime.fromisoformat(e["t"]) - t0).total_seconds() / 86400
        segs = [(0, ndays, ep["sec_per_day"])]
    elif ep["kind"] == "day":
        # 時間の単位は「その日の0時からの日数」。気象庁「震源リスト」(速報値)から
        t0 = dt.datetime.fromisoformat(ep["day"])
        eq = [dict(e) for e in monthly.fetch_day(ep["day"]) if e["m"] >= ep["min_m"]]
        for e in eq:
            e["y"] = (dt.datetime.fromisoformat(e["t"]) - t0).total_seconds() / 86400
        segs = [(0, 1, ep["sec_per_day"])]
    elif ep["kind"] == "year":
        # 時間の単位は「1月1日からの日数」
        t0 = dt.datetime(ep["start"], 1, 1)
        ndays = (dt.datetime(ep["start"] + 1, 1, 1) - t0).days
        eq = [dict(e) for e in json.loads((DATA / "quakes_m5.json").read_text())
              if int(e["t"][:4]) == ep["start"] and e["m"] >= ep["min_m"]]
        for e in eq:
            e["y"] = (dt.datetime.fromisoformat(e["t"]) - t0).total_seconds() / 86400
        # 名前の付いた地震の日(数日続いた行はその日数)は、1日4秒でゆっくり
        slow = set()
        for n in json.loads((DATA / "named.json").read_text()):
            a0, b0 = dt.date.fromisoformat(n["date"]), dt.date.fromisoformat(n["until"])
            while a0 <= b0:
                if a0.year == ep["start"]:
                    slow.add((a0 - t0.date()).days)
                a0 += dt.timedelta(days=1)
        segs, d0 = [], 0
        for d in sorted(slow):
            if d > d0:
                segs.append((d0, d, ep["sec_per_day"]))
            segs.append((d, d + 1, ep.get("slow_day", 4.0)))
            d0 = d + 1
        if d0 < ndays:
            segs.append((d0, ndays, ep["sec_per_day"]))
    else:
        allq = json.loads((DATA / "quakes_m5.json").read_text())
        eq = [dict(e) for e in allq if ep["start"] <= int(e["t"][:4]) <= ep["end"] and e["m"] >= ep["min_m"]]
        if ep["kind"] == "pref":  # 都道府県の回は、地図の範囲の中だけ
            v = ep["view"]
            eq = [e for e in eq if v[0] <= e["lon"] <= v[1] and v[2] <= e["lat"] <= v[3]]
        for e in eq:
            e["y"] = yfrac(e["t"])
        segs = [(ep["start"], ep["end"] + 1, ep["sec_per_year"])]
    for e in eq:
        e["sh"] = SH.get(e["shindo"], "")
        e["big"] = e["m"] >= ep["big_m"]
    unread = match_names(eq, readings) if ep["kind"] not in ("month", "day") else []
    if unread:
        print("読みが readings.json にないため使わなかった名前:", "、".join(unread), file=sys.stderr)
    pauses = pick_pauses({**ep, "max_pauses": 20} if ep.get("short_id") else ep, eq)
    if ep.get("short_id"):  # 震災の名前・最大震度7・規模の大きい順に max_pauses まで
        pauses = sorted(sorted(pauses, key=lambda e: ("震災" in e.get("jname", ""), e["shindo"] == "7", e["m"]),
                               reverse=True)[:ep["max_pauses"]], key=lambda e: e["t"])
    n = len(eq)
    n_after = sum(1 for e in eq if e["y"] > 0) if ep["kind"] == "aftershock" else n
    intro_say, outro_say = texts(ep, n_after)
    if ep.get("short_id"):  # 数は、余震の回から作るものは本震のあとだけ
        n_short = sum(1 for e in eq if e["y"] >= 0) if ep["kind"] == "aftershock" else n
        fmt = lambda t: t.format(n=f"{n_short:,}", mm=f"{ep['min_m']:g}", label=ep["label"])
        intro_say, outro_say = fmt(ep["intro"]), fmt(ep["outro"]).replace(",", "")
    vo = out / "vo"
    vo.mkdir(parents=True, exist_ok=True)
    clips = []

    def voice(text, name, est):
        if not with_voice:
            return est
        f = vo / f"{name}.wav"
        d = tts(text, f)
        return d

    di = voice(intro_say, "intro", 9.0)
    clips.append((str(vo / "intro.wav"), 0.8))
    intro = round(0.8 + di + 0.8, 2)
    y0, y1 = segs[0][0], segs[-1][1]

    def base(y):
        """y までの、止まる場面を入れない経過秒数。"""
        t = 0.0
        for a, b, sp in segs:
            if y <= a:
                break
            t += (min(y, b) - a) * sp
        return t

    bounds = sorted({a for a, _, _ in segs} | {b for _, b, _ in segs})
    items = sorted([(y, 0, None) for y in bounds] + [(e["y"], 1, e) for e in pauses], key=lambda x: (x[0], x[1]))
    knots = []
    acc = 0.0
    chapters = [(0, "はじめに")]
    i = 0
    for y, is_pause, e in items:
        vt = intro + base(y) + acc
        knots.append((round(vt, 3), y))
        if not is_pause:
            continue
        d = voice(say_short(e, ep["say"]) if ep.get("short_id") else say_pause(e, ep["kind"]), f"p{i}", 6.0)
        clips.append((str(vo / f"p{i}.wav"), vt + 0.35))
        i += 1
        hold = max(2.5, d + 0.8)
        e["hold"] = round(vt + hold, 3)
        yy, mo, da = map(int, e["t"][:10].split("-"))
        when = f"{mo}月{da}日 " if ep["kind"] in ("aftershock", "year", "month", "day") else f"{yy}年{mo}月 "
        label = when + (e["jname"] if e.get("jname") else f"{e['place']} M{e['m']:.1f}" if ep["kind"] in ("month", "day") else f"M{e['m']:.1f}" + (f" 最大震度{e['sh']}" if e["sh"] else ""))
        if vt - chapters[-1][0] >= 10:
            chapters.append((vt, label))
        elif e.get("jname") and len(chapters) > 1 and not chapters[-1][2:]:
            chapters[-1] = (vt, label)  # 10秒以内に続くときは、名前のある地震の方を残す
        if e.get("jname") and chapters[-1][1] == label:
            chapters[-1] = (vt, label, True)
        acc += hold
        knots.append((round(vt + hold, 3), y))
    end = intro + base(y1) + acc

    def vtime(y):
        for (a, ya), (b, yb) in zip(knots, knots[1:]):
            if ya <= y <= yb and yb > ya:
                return a + (y - ya) / (yb - ya) * (b - a)
        return knots[-1][0]

    for e in eq:
        e["vt"] = round(vtime(e["y"]), 3)
    do = voice(outro_say, "outro", 7.0)
    clips.append((str(vo / "outro.wav"), end + 1.6))
    if end + 1.6 - chapters[-1][0] >= 10:
        chapters.append((end + 1.6, "まとめ"))
    length = round(end + 1.6 + do + 2.5, 2)

    # 下の棒グラフ: overview は1年ごと、decade は1か月ごと
    bins = []
    if ep["bins"] == "day":
        for dd in range(int(y0), int(y1)):
            bins.append({"a": vtime(dd), "b": vtime(dd + 1), "n": sum(1 for e in eq if dd <= e["y"] < dd + 1)})
    elif ep["bins"] == "year":
        for y in range(y0, y1):
            bins.append({"a": vtime(y), "b": vtime(y + 1), "n": sum(1 for e in eq if int(e["y"]) == y)})
    else:
        for y in range(y0, y1):
            for m in range(12):
                a, b = y + m / 12, y + (m + 1) / 12
                bins.append({"a": vtime(a), "b": vtime(b), "n": sum(1 for e in eq if a <= e["y"] < b)})
    mm = f"{ep['min_m']:g}"
    total = f"{n:,}"
    text = {
        "legend": f"円の大きさ = マグニチュード<br>（M{mm}〜M9）",
        "count_label": f"M{mm}以上",
        "month": ep["bins"] == "month",
        "src": f"出典：気象庁「震源データ」（地震月報(カタログ編)、{HYPO_URL}）を加工して作成。"
               f"気象庁の震源のうち M{mm} 以上。観測網の違いで、古い年代は数え漏れがあることがあります。地図：Natural Earth",
        "title_html": f"<h1>{ep['title_main']}</h1><p>{ep['label']}、マグニチュード{mm}以上の {total} 回</p>"
                      f"<p style=\"font-size:30px\">気象庁の震源データより</p>",
        "outro_html": f"<h1>{ep['label']}</h1><p>M{mm}以上の地震は {total} 回</p>"
                      f"<p style=\"font-size:30px\">出典：気象庁「震源データ」を加工して作成</p>",
    }
    if ep["kind"] == "month":
        y0d = t0 - dt.datetime(1970, 1, 1)
        text.update({
            "mode": "year", "main_ms": int(y0d.total_seconds() * 1000), "after": y1, "nosh": True,
            "src": f"出典：気象庁「震源リスト」（{monthly.BASE}）を加工して作成。速報の値（暫定値）で、あとで変わることがあります。"
                   f"北緯23〜47度・東経122〜150度、M{mm} 以上。地名は気象庁の震央地名。地図：Natural Earth",
            "title_html": f"<h1>{ep['title_main']}</h1><p>マグニチュード{mm}以上の {total} 回</p>"
                          f"<p style=\"font-size:30px\">気象庁の震源リスト（速報値）より</p>",
            "outro_html": f"<h1>{ep['label']}</h1><p>M{mm}以上の地震は {total} 回</p>"
                          f"<p style=\"font-size:30px\">出典：気象庁「震源リスト」を加工して作成</p>",
        })
    if ep["kind"] == "day":
        text.update({"mode": "clock", "main_ms": int((t0 - dt.datetime(1970, 1, 1)).total_seconds() * 1000), "nosh": True})
    if ep["kind"] == "year":
        y0d = dt.datetime(ep["start"], 1, 1) - dt.datetime(1970, 1, 1)
        text.update({"mode": "year", "main_ms": int(y0d.total_seconds() * 1000), "after": y1})
    if ep["kind"] == "pref":
        bx = ep["view"]
        text.update({
            "legend": f"<span style=\"color:#9ec3ee\">■</span> {ep['pref']}<br>円の大きさ = マグニチュード<br>（M{mm}以上）",
            "sqrt": True,
            "src": f"出典：気象庁「震源データ」（地震月報(カタログ編)、{HYPO_URL}）を加工して作成。"
                   f"北緯{bx[2]:.1f}〜{bx[3]:.1f}度・東経{bx[0]:.1f}〜{bx[1]:.1f}度（地図の範囲）、M{mm} 以上の地震をすべて表示（{ep['pref']}の外の地震も含みます）。"
                   "古い年代は数え漏れがあることがあります。地図：Natural Earth",
            "title_html": f"<h1>{ep['title_main']}</h1><p>{ep['label']}、地図の範囲のマグニチュード{mm}以上 {total} 回</p>"
                          f"<p style=\"font-size:30px\">気象庁の震源データより</p>",
            "outro_html": f"<h1>{ep['pref']}とその周り</h1><p>{ep['label']}、M{mm}以上の地震は {total} 回</p>"
                          f"<p style=\"font-size:30px\">出典：気象庁「震源データ」を加工して作成</p>",
        })
    if ep["kind"] == "aftershock":
        bx = ep["box"]
        main_ms = int((t0 - dt.datetime(1970, 1, 1)).total_seconds() * 1000)
        day_ms = int((dt.datetime(t0.year, t0.month, t0.day) - dt.datetime(1970, 1, 1)).total_seconds() * 1000)
        text.update({
            "legend": f"円の大きさ = マグニチュード<br>（M{mm}以上）",
            "mode": "days", "main_ms": main_ms, "main_day_ms": day_ms, "after": ep["after"],
            "src": f"出典：気象庁「震源データ」（地震月報(カタログ編)、{HYPO_URL}）を加工して作成。"
                   f"北緯{bx[2]:.1f}〜{bx[3]:.1f}度・東経{bx[0]:.1f}〜{bx[1]:.1f}度、M{mm} 以上の地震をすべて表示（余震ではないものも含みます）。"
                   "古い年代は小さな地震の記録が少なくなっています。地図：Natural Earth",
            "title_html": f"<h1>{ep['title_main']}</h1><p>{ep['label']}、震源の近くのマグニチュード{mm}以上 {total} 回</p>"
                          f"<p style=\"font-size:30px\">気象庁の震源データより</p>",
            "outro_html": f"<h1>{ep['title_main']}</h1><p>本震のあとの{ep['after']}日間に M{mm}以上 {n_after:,} 回</p>"
                          f"<p style=\"font-size:30px\">出典：気象庁「震源データ」を加工して作成</p>",
        })
    if ep.get("short_id"):
        text["src"] = ("出典：気象庁「震源リスト」（速報値）を加工して作成。" if ep["kind"] in ("month", "day")
                       else "出典：気象庁「震源データ」（地震月報(カタログ編)）を加工して作成。") + "地図：Natural Earth"
        text.update({"head_html": fmt(ep["head"]), "title_html": fmt(ep["title_html"]),
                     "outro_html": fmt(ep["end_html"]) + "<p style=\"font-size:30px\">出典：気象庁のデータを加工して作成</p>"})
        if ep.get("mode"):
            text["mode"] = ep["mode"]
        short_thumb = f"<h1>{fmt(ep['thumb'])}</h1><p>{fmt(ep['thumb_sub'])}</p><div class=\"s\">{fmt(ep['thumb_s'])}</div>"
    keep = ("t", "lat", "lon", "m", "sh", "big", "vt")
    data = {
        "eq": [{**{k: e[k] for k in keep}, **({"name": e["jname"]} if e.get("jname") else {}),
                **({"name": e["place"]} if ep["kind"] in ("month", "day") and (e["big"] or e.get("hold")) else {}),
                **({"hold": e["hold"]} if e.get("hold") else {})} for e in eq],
        "knots": knots, "length": length, "intro": intro, "end": ep.get("end", 0), "bins": bins, "total": n,
        **({"view": ep["view"], "rbase": 2.6, "rmin": ep["min_m"]} if ep["kind"] == "aftershock" else {}),
        **({"view": ep["view"], "rbase": 3.4, "rmin": ep["min_m"], "focus": ep["pref"]} if ep["kind"] == "pref" else {}),
        **({"view": [122, 150, 23, 47], "rbase": 2.2, "rmin": ep["min_m"]} if ep["kind"] in ("month", "day") else {}),
        "map": json.loads((DATA / "japan_map.json").read_text()), "text": text,
        **({"page": "short.html", "w": 1080, "h": 1920, "thumb_page": "short_thumb.html", "thumb_w": 1080, "thumb_h": 1920}
           if ep.get("short_id") else {}),
        "thumb_html": short_thumb if ep.get("short_id") else f"<h1>{ep['thumb']}</h1>"
                      f"<p>M{mm}以上 {total}回</p><div class=\"s\">{ep['label']}・気象庁のデータを地図に</div>",
        **({"thumb_view": ep["view"], "thumb_rbase": 2.2, "thumb_rmin": ep["min_m"]} if ep["kind"] == "aftershock" else {}),
        **({"thumb_view": ep["view"], "thumb_rbase": 2.6, "thumb_rmin": ep["min_m"], "focus": ep["pref"]} if ep["kind"] == "pref" else {}),
        **({"thumb_view": [122, 150, 23, 47], "thumb_rbase": 1.8, "thumb_rmin": ep["min_m"]} if ep["kind"] in ("month", "day") else {}),
    }
    (out / "data.json").write_text(json.dumps(data, ensure_ascii=False))
    (out / "clips.json").write_text(json.dumps(clips))
    return eq, pauses, chapters, unread


def meta(ep, eq, pauses, chapters):
    if ep["kind"] == "short":
        return meta_short(ep, eq, pauses)
    mm = f"{ep['min_m']:g}"
    n = len(eq)
    named = []
    for e in pauses:
        if e.get("jname") and e["jname"] not in [x[1] for x in named]:
            named.append((e["t"][:10], e["jname"]))
    title = f"{ep['title_main']}｜{ep['label']} M{mm}以上 {n:,}回を地図で【気象庁データ】"
    if ep["kind"] == "year":  # 名前の付いた地震のない年(新しい年)は、年を2回書かない
        title = f"{ep['title_main']}｜M{mm}以上 {n:,}回を地図で【気象庁データ】"
    if ep["kind"] == "aftershock":
        return meta_aftershock(ep, eq, pauses, chapters)
    if ep["kind"] == "pref":
        return meta_pref(ep, eq, pauses, chapters)
    if ep["kind"] == "month":
        return meta_month(ep, eq, pauses, chapters)
    if ep["kind"] in ("decade", "year") and named:
        # 震災の名前で探す人に届くよう、名前の付いた地震を題名に入れる(震災の名前があるもの、最大震度、規模の順に3つまで)。
        # 「（〇〇大震災）」のあるものは、よく探される震災の名前の方を使う
        def short(nm):
            m = re.search(r"（(.+?)）", nm)
            return m[1] if m else nm
        big = sorted({e["jname"]: e for e in pauses if e.get("jname")}.values(), key=lambda e: ("震災" in e["jname"], SH_RANK.get(e["shindo"], 0), e["m"]), reverse=True)
        names = [short(e["jname"]) for e in big]
        for k in range(min(3, len(names)), 0, -1):
            head = "、".join(names[:k]) + ("など" if len(names) > k else "")
            t = f"{ep['title_main']}｜{head} M{mm}以上 {n:,}回を地図で【気象庁データ】"
            if len(t) <= 100:
                title = t
                break
    lines = [
        f"{ep['label']}に、日本とその周りで起きたマグニチュード{mm}以上の地震 {n:,}回を、気象庁の震源データから地図に描きました。"
        + ("1日ずつ進みます。" if ep["kind"] == "year" else ""),
        "円の大きさはマグニチュードです。大きな被害のあった地震や、気象庁が名前を付けた地震の場面で止めて、日時・マグニチュード・最大震度を読み上げます。",
        "",
    ]
    if len(chapters) >= 3:
        lines += [f"{mmss(c[0])} {c[1]}" for c in chapters] + [""]
    if named:
        lines += ["■ 出てくる、名前の付いた地震（気象庁「日本付近で発生した主な被害地震」より）"]
        lines += [f"・{d.replace('-', '/')} {nm}" for d, nm in named] + [""]
    lines += [
        "■ 出典",
        f"・気象庁「震源データ」（地震月報(カタログ編)） {HYPO_URL}",
        f"・気象庁「日本付近で発生した主な被害地震」 {HIGAI_URL} ・ {HIGAI2_URL}",
        "　上の気象庁のデータを加工して作成しました（気象庁の震源のうち、北緯23〜47度・東経122〜150度、"
        f"マグニチュード{mm}以上を表示）。",
        "・地図：Natural Earth（パブリックドメイン）",
        "",
        "■ ご注意",
        "・古い年代は観測網が今と違うため、数え漏れがあることがあります。",
        "・1984年ごろまでの地震には、最大震度が数字で記録されていないものがあり、「記録なし」と表示しています。",
        "・地震の予測や、防災の判断に使うためのものではありません。最新の情報は気象庁の発表をご確認ください。",
        "",
        "読み上げ：Google Cloud Text-to-Speech ／ BGM：オリジナル",
        "",
        "#地震 #気象庁 #地図",
    ]
    tags = ["地震", "日本の地震", "地震の歴史", "気象庁", "震源", "地図", "データ", "マグニチュード", ep["label"]]
    tags += [nm.split("（")[0] for _, nm in named][:10]
    return {"id": ep["id"], "title": title[:100], "description": "\n".join(lines)[:4900], "tags": tags,
            "video": "video.mp4", "thumbnail": "thumb.jpg", "quakes": n, "pauses": len(pauses)}


def meta_short(ep, eq, pauses):
    cfg = {**episodes.get(ep["base"]), **ep["override"]}
    mm = f"{cfg['min_m']:g}"
    n = sum(1 for e in eq if e["y"] >= 0) if cfg["kind"] == "aftershock" else len(eq)
    box = ""
    if cfg.get("box") or cfg.get("view"):
        bx = cfg.get("box") or cfg["view"]
        box = f"北緯{bx[2]:.1f}〜{bx[3]:.1f}度・東経{bx[0]:.1f}〜{bx[1]:.1f}度"
    fmt = lambda t: t.format(n=f"{n:,}", mm=mm, label=cfg["label"], box=box)
    hist = json.loads((ROOT / "upload_history.json").read_text())
    full = next((h["video_id"] for h in hist if h["id"] == ep["related"] and h.get("privacy") == "public"), None)
    names = [short_name(e["jname"]) for e in pauses if e.get("jname")]
    lines = [fmt(cfg["summary"]), ""]
    if full:
        lines += [f"▶ 関連する長い動画 https://www.youtube.com/watch?v={full}", ""]
    if names:
        lines += ["■ 出てくる地震：" + "、".join(names), ""]
    if cfg["kind"] in ("month", "day"):
        src = [f"・気象庁「震源リスト」 {monthly.BASE}", "　上の気象庁のデータを加工して作成しました（速報の値で、あとで変わることがあります）。"]
    else:
        src = [f"・気象庁「震源データ」（地震月報(カタログ編)） {HYPO_URL}",
               f"・気象庁「日本付近で発生した主な被害地震」 {HIGAI_URL} ・ {HIGAI2_URL}",
               "　上の気象庁のデータを加工して作成しました。"]
    lines += ["■ 出典", *src,
              "・地図：Natural Earth（パブリックドメイン）",
              "・地震の予測や、防災の判断に使うためのものではありません。",
              "",
              "読み上げ：Google Cloud Text-to-Speech ／ BGM：オリジナル",
              "",
              "#shorts #地震 #気象庁"]
    tags = ["地震", "日本の地震", "地震の歴史", "気象庁", "地図", "shorts"] + names
    return {"id": ep["id"], "title": fmt(cfg["title"])[:100], "description": "\n".join(lines)[:4900], "tags": tags,
            "video": "video.mp4", "thumbnail": "thumb.jpg", "short": True, "quakes": n, "pauses": len(pauses)}


def short_name(nm):
    m = re.search(r"（(.+?)）", nm)
    return m[1] if m else nm


def meta_month(ep, eq, pauses, chapters):
    mm = f"{ep['min_m']:g}"
    n = len(eq)
    top = max(eq, key=lambda e: e["m"])
    title = f"{ep['title_main']}｜M{mm}以上 {n:,}回・最大はM{top['m']:.1f}（{top['place']}）【気象庁データ】"
    if len(title) > 100:
        title = f"{ep['title_main']}｜M{mm}以上 {n:,}回を地図で【気象庁データ】"
    big = sorted([e for e in eq if e["m"] >= ep["big_m"]], key=lambda e: e["t"])
    lines = [
        f"{ep['label']}に、日本とその周りで起きたマグニチュード{mm}以上の地震 {n:,}回を、気象庁の「震源リスト」から地図に描きました。1日ずつ進みます。",
        f"円の大きさはマグニチュードです。大きな地震の場面で止めて、日時とマグニチュードを読み上げます。",
        "",
    ]
    if len(chapters) >= 3:
        lines += [f"{mmss(c[0])} {c[1]}" for c in chapters] + [""]
    if big:
        lines += [f"■ M{ep['big_m']:g}以上の地震（日時・震央地名・マグニチュード・深さ）"]
        lines += [f"・{e['t'][5:7].lstrip('0')}/{e['t'][8:10].lstrip('0')} {e['t'][11:]} {e['place']} M{e['m']:.1f}"
                  + (f" 深さ{e['d']:g}km" if e["d"] is not None else "") for e in big][:30] + [""]
    lines += [
        "■ 出典",
        f"・気象庁「震源リスト」 {monthly.BASE}",
        f"　上の気象庁のデータを加工して作成しました（北緯23〜47度・東経122〜150度、マグニチュード{mm}以上を表示）。",
        "・地図：Natural Earth（パブリックドメイン）",
        "",
        "■ ご注意",
        "・震源リストの値は速報の値（暫定値）で、あとで変わることがあります。確定した値は、気象庁の「地震月報（カタログ編）」で公表されます。",
        "・最大震度は、この動画では表示していません。",
        "・地震の予測や、防災の判断に使うためのものではありません。最新の情報は気象庁の発表をご確認ください。",
        "",
        "読み上げ：Google Cloud Text-to-Speech ／ BGM：オリジナル",
        "",
        f"#地震 #{ep['label']} #気象庁",
    ]
    tags = ["地震", "日本の地震", ep["label"], f"{ep['label']}の地震", "気象庁", "震源", "地図", "マグニチュード",
            top["place"]]
    return {"id": ep["id"], "title": title[:100], "description": "\n".join(lines)[:4900], "tags": list(dict.fromkeys(tags)),
            "video": "video.mp4", "thumbnail": "thumb.jpg", "quakes": n, "pauses": len(pauses)}


def in_pref(name, lon, lat):
    """震央(経度・緯度)が、地図データのその都道府県の陸の中にあるか。"""
    g = next(f["geometry"] for f in json.loads((DATA / "japan_map.json").read_text())["features"]
             if f["properties"]["name_ja"] == name)
    for poly in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]):
        ring, inside = poly[0], False
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
            if (y1 > lat) != (y2 > lat) and lon < x1 + (lat - y1) / (y2 - y1) * (x2 - x1):
                inside = not inside
        if inside:
            return True
    return False


def meta_pref(ep, eq, pauses, chapters):
    mm = f"{ep['min_m']:g}"
    n = len(eq)
    pf = ep["pref"]
    bx = ep["view"]
    named = []
    for e in pauses:
        if e.get("jname") and e["jname"] not in [x[1] for x in named]:
            named.append((e["t"][:10], e["jname"]))
    # 題名には、震央がその都道府県の中にあるもの、次に地図の真ん中に近いものの順に、名前の付いた地震を3つまで
    cx, cy = (bx[0] + bx[1]) / 2, (bx[2] + bx[3]) / 2
    k = math.cos(math.radians(cy))
    rank = {}
    for e in pauses:
        if e.get("jname"):
            r = (0 if in_pref(pf, e["lon"], e["lat"]) else 1, ((e["lon"] - cx) * k) ** 2 + (e["lat"] - cy) ** 2)
            rank[e["jname"]] = min(rank.get(e["jname"], r), r)
    names = [episodes.short_name(nm) for nm in sorted(rank, key=rank.get)]
    title = f"{ep['title_main']}｜{ep['label']} M{mm}以上 {n:,}回を地図で【気象庁データ】"
    for k in range(min(3, len(names)), 0, -1):
        head = "、".join(names[:k]) + ("など" if len(names) > k else "")
        t = f"{ep['title_main']}｜{head} M{mm}以上 {n:,}回を地図で【気象庁データ】"
        if len(t) <= 100:
            title = t
            break
    top = max(eq, key=lambda e: (e["m"], e["t"])) if eq else None
    lines = [
        f"{pf}を真ん中にした地図の範囲で、{ep['label']}に起きたマグニチュード{mm}以上の地震 {n:,}回を、気象庁の震源データから地図に描きました。",
        "円の大きさはマグニチュードです。大きな被害のあった地震や、気象庁が名前を付けた地震の場面で止めて、日時・マグニチュード・最大震度を読み上げます。",
    ]
    if top:
        y, mo, d = map(int, top["t"][:10].split("-"))
        lines.append(f"この範囲でいちばん大きかったのは、{y}年{mo}月{d}日のマグニチュード{top['m']:.1f}の地震です。")
    lines.append("")
    if len(chapters) >= 3:
        lines += [f"{mmss(c[0])} {c[1]}" for c in chapters] + [""]
    if named:
        lines += ["■ 出てくる、名前の付いた地震（気象庁「日本付近で発生した主な被害地震」より）"]
        lines += [f"・{d.replace('-', '/')} {nm}" for d, nm in named] + [""]
    lines += [
        "■ 表示している地震",
        f"・北緯{bx[2]:.1f}〜{bx[3]:.1f}度・東経{bx[0]:.1f}〜{bx[1]:.1f}度（地図の範囲）で起きた、マグニチュード{mm}以上の地震をすべて表示しています。",
        f"・{pf}の中で起きた地震だけではなく、まわりの県や海で起きた地震も含みます。地図では{pf}を明るい色で示しています。",
        "・古い年代は観測網が今と違うため、数え漏れがあることがあります。",
        "・1984年ごろまでの地震には、最大震度が数字で記録されていないものがあり、「記録なし」と表示しています。",
        "",
        "■ 出典",
        f"・気象庁「震源データ」（地震月報(カタログ編)） {HYPO_URL}",
        f"・気象庁「日本付近で発生した主な被害地震」 {HIGAI_URL} ・ {HIGAI2_URL}",
        "　上の気象庁のデータを加工して作成しました。",
        "・地図：Natural Earth（パブリックドメイン）",
        "",
        "■ ご注意",
        "・地震の予測や、防災の判断に使うためのものではありません。最新の情報は気象庁の発表をご確認ください。",
        "",
        "読み上げ：Google Cloud Text-to-Speech ／ BGM：オリジナル",
        "",
        f"#{pf} #地震 #{pf}の地震",
    ]
    tags = [pf, f"{pf}の地震", "地震", "日本の地震", "地震の歴史", "気象庁", "震源", "地図", "マグニチュード"]
    tags += [nm.split("（")[0] for _, nm in named][:8]
    return {"id": ep["id"], "title": title[:100], "description": "\n".join(lines)[:4900], "tags": list(dict.fromkeys(tags)),
            "video": "video.mp4", "thumbnail": "thumb.jpg", "quakes": n, "pauses": len(pauses)}


def meta_aftershock(ep, eq, pauses, chapters):
    mm = f"{ep['min_m']:g}"
    n = len(eq)
    n_after = sum(1 for e in eq if e["y"] > 0)
    mn = ep["main"]
    y, mo, d = map(int, mn["t"][:10].split("-"))
    sh = SH.get(mn["shindo"], "")
    bx = ep["box"]
    title = f"{ep['short']}（{y}年）｜本震の前後100日間 M{mm}以上 {n:,}回の地震を地図で【気象庁データ】"
    lines = [
        f"{ep['name']}{'の本震' if ep.get('series') else ''}は、{y}年{mo}月{d}日 {mn['t'][11:16]}に起きた、マグニチュード{mn['m']:.1f}"
        + (f"・最大震度{sh}" if sh else "") + "の地震です。",
        f"本震の7日前から90日後までに、震源の近くで起きたマグニチュード{mm}以上の地震 {n:,}回を、気象庁の震源データから地図に描きました。",
        f"本震のあとの90日間には {n_after:,}回ありました。最初の1日はゆっくり、そのあとは速く進みます。円の大きさはマグニチュードです。",
        "",
    ]
    if len(chapters) >= 3:
        lines += [f"{mmss(c[0])} {c[1]}" for c in chapters] + [""]
    lines += [
        "■ 表示している地震",
        f"・北緯{bx[2]:.1f}〜{bx[3]:.1f}度・東経{bx[0]:.1f}〜{bx[1]:.1f}度の範囲で起きた、マグニチュード{mm}以上の地震をすべて表示しています。",
        "・気象庁が余震と決めたものだけではなく、範囲の中で起きた別の地震も含みます。",
        "・古い年代は観測網が今と違うため、小さな地震の記録が少なくなっています。",
        "・1984年ごろまでの地震には、最大震度が数字で記録されていないものがあり、「記録なし」と表示しています。",
        "",
        "■ 出典",
        f"・気象庁「震源データ」（地震月報(カタログ編)） {HYPO_URL}",
        f"・気象庁「日本付近で発生した主な被害地震」 {HIGAI_URL} ・ {HIGAI2_URL}",
        "　上の気象庁のデータを加工して作成しました。",
        "・地図：Natural Earth（パブリックドメイン）",
        "",
        "■ ご注意",
        "・地震の予測や、防災の判断に使うためのものではありません。最新の情報は気象庁の発表をご確認ください。",
        "",
        "読み上げ：Google Cloud Text-to-Speech ／ BGM：オリジナル",
        "",
        f"#{ep['short'].replace('・', '')} #地震 #余震",
    ]
    tags = [ep["short"], ep["name"].split("（")[0], "余震", "地震", "気象庁", "震源", "地図", f"{y}年"]
    return {"id": ep["id"], "title": title[:100], "description": "\n".join(lines)[:4900], "tags": list(dict.fromkeys(tags)),
            "video": "video.mp4", "thumbnail": "thumb.jpg", "quakes": n, "pauses": len(pauses)}


def run(cmd):
    print("+", " ".join(cmd[:3]), "...")
    subprocess.run(cmd, check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode", required=True)
    ap.add_argument("--out", default="out")
    ap.add_argument("--test", help="この秒のコマだけ PNG にする(例: 20,60)。読み上げは作らない")
    a = ap.parse_args()
    ep = episodes.get(a.episode)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    PLACE.update(place_readings())
    eq, pauses, chapters, _ = build(ep, out, with_voice=not a.test)
    if ep["kind"] == "month":
        miss = sorted({e["place"] for e in pauses if e["place"] not in PLACE})
        if miss:
            print("読みを確かめていないので読み上げなかった震央地名:", "、".join(miss), file=sys.stderr)
    print(f"{ep['id']}: {len(eq)} quakes, {len(pauses)} pauses ({sum(1 for e in pauses if e.get('jname'))} named)")
    for e in pauses:
        print("  ", say_pause(e, ep["kind"]))
    if a.test:
        run(["node", str(ROOT / "render/render.js"), str(out / "data.json"), str(out / "test"), a.test])
        return
    run(["node", str(ROOT / "render/render.js"), str(out / "data.json"), str(out / "silent.mp4")])
    run([sys.executable, str(ROOT / "bgm.py"), str(out / "data.json"), str(out / "bgm.wav")])
    clips = json.loads((out / "clips.json").read_text())
    inp = sum([["-i", f] for f, _ in clips], [])
    flt = "".join(f"[{i + 2}:a]adelay={int(s * 1000)}|{int(s * 1000)},volume=1.6[a{i}];" for i, (f, s) in enumerate(clips))
    flt += "[1:a]volume=0.45[bg];[bg]" + "".join(f"[a{i}]" for i in range(len(clips)))
    flt += f"amix=inputs={len(clips) + 1}:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11[aout]"
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(out / "silent.mp4"), "-i", str(out / "bgm.wav"), *inp,
         "-filter_complex", flt, "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
         "-shortest", str(out / "video.mp4")])
    run(["node", str(ROOT / "render/thumb.js"), str(out / "data.json"), str(out / "thumb.jpg")])
    if ep["kind"] == "month":  # 集めた震源リストを、投稿のあとリポジトリに残す(upload の手順)
        shutil.copy(monthly.DATA / f"{ep['ym']}.json", out / "month.json")
    (out / "meta.json").write_text(json.dumps(meta(ep, eq, pauses, chapters), ensure_ascii=False, indent=1))
    for f in ("silent.mp4", "bgm.wav"):
        (out / f).unlink(missing_ok=True)
    print("done:", out / "video.mp4")


if __name__ == "__main__":
    main()
