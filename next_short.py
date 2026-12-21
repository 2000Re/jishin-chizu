"""次に上げる Shorts を選ぶ(週2本、short.yml から火・金に)。

Shorts は関連動画を API で付けられないので、非公開で上げ、ユーザーが YouTube Studio で関連動画を付けて公開にする。
- 関連動画にする長尺(related)が公開済みの Shorts だけ。
- 毎月の回の Shorts(short-month-YYYY-MM)を先に、そのあとは episodes.SHORTS_ORDER の順。
- 前に上げた Shorts がまだ非公開のまま(stats.json の privacy)なら、新しく上げない(非公開の Shorts をためない)。

  python3 next_short.py   # episode=<id> か skip=true を出す
"""
import json
import os
from pathlib import Path

import episodes

ROOT = Path(__file__).parent


def out(name, value):
    print(f"{name}={value}")
    p = os.environ.get("GITHUB_OUTPUT")
    if p:
        with open(p, "a") as f:
            f.write(f"{name}={value}\n")


def choose(hist, stats):
    public = [h["id"] for h in hist if h.get("privacy") == "public" and not h["id"].startswith("short-")]
    shorts = [h for h in hist if h["id"].startswith("short-")]
    done = {h["id"] for h in shorts}
    def is_public(sid):
        lt = stats.get(sid, {}).get("latest", {})
        return lt.get("privacy") == "public" if "privacy" in lt else lt.get("views", 0) > 0  # 古い記録は再生数で見る
    waiting = [h["id"] for h in shorts if not is_public(h["id"])]
    if waiting:
        return None, f"公開を待っている Shorts があります: {', '.join(waiting)}"
    cands = [f"short-{i}" for i in reversed(public) if i.startswith("month-")] + episodes.SHORTS_ORDER
    for sid in cands:
        if sid in done:
            continue
        if episodes.get(sid)["related"] in public:
            return sid, ""
    return None, "上げられる Shorts がありません(関連動画にする長尺の公開を待っています)"


def main():
    hist = json.loads((ROOT / "upload_history.json").read_text())
    sp = ROOT / "stats.json"
    stats = json.loads(sp.read_text()) if sp.exists() else {}
    sid, why = choose(hist, stats)
    if not sid:
        print(why)
        out("skip", "true")
        return
    out("skip", "false")
    out("episode", sid)


if __name__ == "__main__":
    main()
