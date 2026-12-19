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
import datetime as dt
import json
import os
import re
import subprocess
import sys
import urllib.request
import wave
from pathlib import Path

import episodes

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
    for n in json.loads((DATA / "named.json").read_text()):
        c = [e for e in eq if n["date"] <= e["t"][:10] <= n["until"] and abs(e["m"] - n["m"]) <= 0.8]
        if not c:
            continue
        if n["name"] not in readings:
            unread.add(n["name"])
            continue
        if n["until"] != n["date"]:  # 「~」のある行(数日続いた地震)は M6.5 以上をすべて
            c = [e for e in c if e["m"] >= 6.5] or c[:1]
        else:
            c = sorted(c, key=lambda e: (abs(e["m"] - n["m"]), e["t"]))[:1]
        for e in c:
            e["jname"], e["nread"] = n["name"], readings[n["name"]]
    return sorted(unread)


def pick_pauses(ep, eq):
    """止める場面を選ぶ。名前のある地震は必ず。ほかは震度・被害・規模の大きい順に、
    すでに選んだ地震から3日以内のもの(同じ地震の余震など)は除いて max_pauses まで。"""
    if ep["kind"] == "overview":
        cand = [e for e in eq if e["m"] >= 8.0 or e["shindo"] == "7" or e["dmg"] in ("6", "7") or e.get("jname")]
    else:
        cand = [e for e in eq if e.get("jname") or e["m"] >= 7.0 or e["shindo"] in ("7", "D", "6", "C")
                or e["dmg"] in ("4", "5", "6", "7")]

    def score(e):
        return (1 if e.get("jname") else 0, SH_RANK.get(e["shindo"], 0), int(e["dmg"]) if e["dmg"].isdigit() else 0, e["m"])

    chosen = []
    for e in sorted(cand, key=score, reverse=True):
        near = [c for c in chosen if abs(yfrac(c["t"]) - yfrac(e["t"])) < 3 / 365]
        if near and not (e.get("jname") and all(c.get("jname") != e["jname"] for c in near)):
            continue
        if len(chosen) >= ep["max_pauses"] and not e.get("jname"):
            continue
        chosen.append(e)
    return sorted(chosen, key=lambda e: e["t"])


def say_pause(e):
    y, m, d = map(int, e["t"][:10].split("-"))
    s = f"{y}年{m}月{DAY.get(d, f'{d}にち')}。"
    if e.get("jname"):
        s += e["nread"] + "。"
    s += f"マグニチュード{e['m']:.1f}"
    s += f"、最大震度{e['sh']}。" if e["sh"] else "。"
    return s


def texts(ep, n):
    s, e, mm = ep["start"], ep["end"], f"{ep['min_m']:g}"
    years = e - s + 1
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
    readings = {k: v for k, v in json.loads((ROOT / "readings.json").read_text()).items() if not k.startswith("_")}
    allq = json.loads((DATA / "quakes_m5.json").read_text())
    eq = [dict(e) for e in allq if ep["start"] <= int(e["t"][:4]) <= ep["end"] and e["m"] >= ep["min_m"]]
    for e in eq:
        e["y"] = yfrac(e["t"])
        e["sh"] = SH.get(e["shindo"], "")
        e["big"] = e["m"] >= ep["big_m"]
    unread = match_names(eq, readings)
    if unread:
        print("読みが readings.json にないため使わなかった名前:", "、".join(unread), file=sys.stderr)
    pauses = pick_pauses(ep, eq)
    n = len(eq)
    intro_say, outro_say = texts(ep, n)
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
    spy = ep["sec_per_year"]
    y0, y1 = ep["start"], ep["end"] + 1
    knots = [(intro, y0)]
    vt, last = intro, y0
    chapters = [(0, "はじめに")]
    for i, e in enumerate(pauses):
        vt += (e["y"] - last) * spy
        knots.append((round(vt, 3), e["y"]))
        d = voice(say_pause(e), f"p{i}", 6.0)
        clips.append((str(vo / f"p{i}.wav"), vt + 0.35))
        hold = max(2.5, d + 0.8)
        e["hold"] = round(vt + hold, 3)
        y, m, _ = e["t"][:10].split("-")
        label = f"{int(y)}年{int(m)}月 " + (e["jname"] if e.get("jname") else f"M{e['m']:.1f}" + (f" 最大震度{e['sh']}" if e["sh"] else ""))
        if vt - chapters[-1][0] >= 10:
            chapters.append((vt, label))
        elif e.get("jname") and len(chapters) > 1 and not chapters[-1][2:]:
            chapters[-1] = (vt, label)  # 10秒以内に続くときは、名前のある地震の方を残す
        if e.get("jname") and chapters[-1][1] == label:
            chapters[-1] = (vt, label, True)
        vt += hold
        knots.append((round(vt, 3), e["y"]))
        last = e["y"]
    vt += (y1 - last) * spy
    knots.append((round(vt, 3), y1))
    end = vt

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
    if ep["bins"] == "year":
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
    keep = ("t", "lat", "lon", "m", "sh", "big", "vt")
    data = {
        "eq": [{**{k: e[k] for k in keep}, **({"name": e["jname"]} if e.get("jname") else {}),
                **({"hold": e["hold"]} if e.get("hold") else {})} for e in eq],
        "knots": knots, "length": length, "intro": intro, "end": ep["end"], "bins": bins, "total": n,
        "map": json.loads((DATA / "japan_map.json").read_text()), "text": text,
        "thumb_html": f"<h1>{ep['thumb']}</h1>"
                      f"<p>M{mm}以上 {total}回</p><div class=\"s\">{ep['label']}・気象庁のデータを地図に</div>",
    }
    (out / "data.json").write_text(json.dumps(data, ensure_ascii=False))
    (out / "clips.json").write_text(json.dumps(clips))
    return eq, pauses, chapters, unread


def meta(ep, eq, pauses, chapters):
    mm = f"{ep['min_m']:g}"
    n = len(eq)
    named = []
    for e in pauses:
        if e.get("jname") and e["jname"] not in [x[1] for x in named]:
            named.append((e["t"][:10], e["jname"]))
    title = f"{ep['title_main']}｜{ep['label']} M{mm}以上 {n:,}回を地図で【気象庁データ】"
    if ep["kind"] == "decade" and named:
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
        f"{ep['label']}に、日本とその周りで起きたマグニチュード{mm}以上の地震 {n:,}回を、気象庁の震源データから地図に描きました。",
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
    eq, pauses, chapters, _ = build(ep, out, with_voice=not a.test)
    print(f"{ep['id']}: {len(eq)} quakes, {len(pauses)} pauses ({sum(1 for e in pauses if e.get('jname'))} named)")
    for e in pauses:
        print("  ", say_pause(e))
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
    (out / "meta.json").write_text(json.dumps(meta(ep, eq, pauses, chapters), ensure_ascii=False, indent=1))
    for f in ("silent.mp4", "bgm.wav"):
        (out / f).unlink(missing_ok=True)
    print("done:", out / "video.mp4")


if __name__ == "__main__":
    main()
