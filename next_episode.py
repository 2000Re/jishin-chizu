"""次に投稿する回を選ぶ(episodes.py の順で、公開済みでない最初の回)。

節目の日のある回(episodes.ANNIV)は、節目の日の4日前〜前日のあいだだけ、ほかの回より先に出す。
それ以外の日は、ふだんの順番から外しておく(期間に出せなかった回は、次の年の節目を待つ)。

  python3 next_episode.py               # 回の id を出す
  python3 next_episode.py --scheduled   # 定期実行用: 前の公開から MIN_HOURS 時間たっていなければとばす

GitHub Actions では、skip と episode を出力する。
"""
import argparse
import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import episodes

ROOT = Path(__file__).parent


def out(name, value):
    print(f"{name}={value}")
    p = os.environ.get("GITHUB_OUTPUT")
    if p:
        with open(p, "a") as f:
            f.write(f"{name}={value}\n")


JST = timezone(timedelta(hours=9))


def anniv_state(ep_id, today):
    """節目の日のある回なら ("window" | "wait", 節目の日)。ない回なら (None, None)。"""
    if ep_id not in episodes.ANNIV:
        return None, None
    mm, dd = map(int, episodes.ANNIV[ep_id][0].split("-"))
    first = date.fromisoformat(episodes.ANNIV_FROM.get(ep_id, "2000-01-01"))
    if today < first:  # まだ節目の日を見ない回。最初の節目の日を待つ
        day = date(first.year, mm, dd)  # 期間の始め(節目の日の4日前)が、使い始める日より後になる最初の節目
        return "wait", day if day - timedelta(days=episodes.WINDOW_DAYS) >= first else date(first.year + 1, mm, dd)
    day = date(today.year, mm, dd)
    if day <= today:  # 今年の節目の日は過ぎたので、次の年の節目(元日の節目は、年末が期間になる)
        day = date(today.year + 1, mm, dd)
    start = day - timedelta(days=episodes.WINDOW_DAYS)
    return ("window" if start <= today else "wait"), day


def choose(done, today):
    """(出す回の id か None, 待っている節目の回と節目の日の一覧, 残りの本数)。"""
    eps = [e["id"] for e in episodes.all_episodes() if e["id"] not in done]
    window, regular, waiting = [], [], []
    for i in eps:
        st, day = anniv_state(i, today)
        if st is None:
            regular.append(i)
        elif st == "window":
            window.append((day, i))
        else:
            waiting.append((i, day))
    window = [i for _, i in sorted(window)]  # 期間が重なったときは、節目の日が近い回から
    pick = (window or regular or [None])[0]
    return pick, waiting, len(eps)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scheduled", action="store_true")
    a = ap.parse_args()
    hist = json.loads((ROOT / "upload_history.json").read_text())
    public = [h for h in hist if h.get("privacy") == "public"]
    done = {h["id"] for h in public}
    if a.scheduled and public:
        min_hours = float(os.environ.get("MIN_HOURS") or 20)
        last = max(datetime.fromisoformat(h["uploaded_at"]) for h in public)
        hours = (datetime.now(timezone.utc) - last).total_seconds() / 3600
        if hours < min_hours:
            print(f"前の公開から {hours:.1f} 時間(MIN_HOURS={min_hours:g})。今回はとばします")
            out("skip", "true")
            return
    today = datetime.now(JST).date()
    pick, waiting, left = choose(done, today)
    for i, day in waiting:
        print(f"節目の日を待っている回: {i}({episodes.ANNIV[i][1]}、{day} の{episodes.WINDOW_DAYS}日前から)")
    if not pick:
        if waiting:
            print("いま出せる回はありません(節目の日を待っています)")
            out("skip", "true")
            out("waiting", "true")
        else:
            print("出せる回がもうありません(新しい年のデータが出るまで待つか、episodes.py に回を足す)")
            out("skip", "true")
            out("none_left", "true")
        return
    out("skip", "false")
    out("episode", pick)
    out("remaining", left - 1)


if __name__ == "__main__":
    main()
