"""次に投稿する回を選ぶ(episodes.py の順で、公開済みでない最初の回)。

節目の日のある回(episodes.ANNIV)は、節目の日の4日前〜前日のあいだだけ、ほかの回より先に出す。
それ以外の日は、ふだんの順番から外しておく(期間に出せなかった回は、次の年の節目を待つ)。
毎月の振り返り(前の月の回)は、気象庁の震源リストに月末の日まで出たら、ふだんの回より先に出す(その月のうちに)。
前の公開から WEEKLY_HOURS 時間あける(週1回)。節目の期間の回だけは MIN_HOURS。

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


WEEKLY_HOURS = 164  # 週1回(2026年12月から。毎日の定期実行で、7日目の同じ時刻に出るよう少し短く)


def prev_month(today):
    return f"{today.year}-{today.month - 1:02d}" if today.month > 1 else f"{today.year - 1}-12"


def choose(done, today, month=None):
    """(出す回の id か None, 待っている節目の回と節目の日の一覧, 残りの本数, ふだんの回の本数, 節目の期間の回か)。
    順番: 節目の期間の回 → 毎月の回(month、出せるとき) → ふだんの回。"""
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
    monthly = [f"month-{month}"] if month and f"month-{month}" not in done else []
    pick = (window or monthly or regular or [None])[0]
    return pick, waiting, len(eps), len(regular), bool(window)


def month_ready(done, today):
    """前の月の回が出せるなら "YYYY-MM"(気象庁の震源リストに月末の日まで出ているか、目次を1回だけ見る)。"""
    ym = prev_month(today)
    if ym < episodes.MONTHLY_FROM or f"month-{ym}" in done or today.day < 2:
        return None
    import monthly
    return monthly.latest(today)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scheduled", action="store_true")
    a = ap.parse_args()
    hist = json.loads((ROOT / "upload_history.json").read_text())
    # Shorts(short-)は長尺の間隔に入れない
    public = [h for h in hist if h.get("privacy") == "public" and not h["id"].startswith("short-")]
    done = {h["id"] for h in public}
    today = datetime.now(JST).date()
    _, _, _, n_regular, in_window = choose(done, today)
    if a.scheduled and public:
        min_hours = float(os.environ.get("MIN_HOURS") or 20)
        if not in_window:  # 週1回(節目の期間の回は、期間に間に合うよう MIN_HOURS のまま)
            min_hours = max(min_hours, WEEKLY_HOURS)
        last = max(datetime.fromisoformat(h["uploaded_at"]) for h in public)
        hours = (datetime.now(timezone.utc) - last).total_seconds() / 3600
        if hours < min_hours:
            print(f"前の公開から {hours:.1f} 時間(あける時間 {min_hours:g})。今回はとばします")
            out("skip", "true")
            return
    pick, waiting, left, n_regular, _ = choose(done, today, month_ready(done, today))
    for i, day in waiting:
        print(f"節目の日を待っている回: {i}({episodes.ANNIV[i][1]}、{day} の{episodes.WINDOW_DAYS}日前から)")
    if not pick:
        print("いま出せる回はありません(毎月の回・新しい年の回・節目の日を待っています)")
        out("skip", "true")
        return
    out("skip", "false")
    out("episode", pick)
    out("remaining", left - 1)


if __name__ == "__main__":
    main()
