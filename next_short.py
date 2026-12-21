"""次に上げる Shorts を選ぶ(週1本、short.yml から火曜に)。

Shorts は関連動画を API で付けられないので、非公開で上げ、ユーザーが YouTube Studio で関連動画を付けて公開にする。
- 長尺1本につき Shorts 1本(id は "short-" + 長尺の id、関連動画はその長尺)。
- 公開した長尺を古い順に見て、まだ Shorts を上げていない最初の回の Shorts を上げる。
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
    longs = sorted((h for h in hist if h.get("privacy") == "public" and not h["id"].startswith("short-")),
                   key=lambda h: h.get("uploaded_at", ""))
    shorts = [h for h in hist if h["id"].startswith("short-")]
    done = {h["id"] for h in shorts}
    def is_public(sid):
        lt = stats.get(sid, {}).get("latest", {})
        return lt.get("privacy") == "public" if "privacy" in lt else lt.get("views", 0) > 0  # 古い記録は再生数で見る
    waiting = [h["id"] for h in shorts if not is_public(h["id"])]
    if waiting:
        return None, f"公開を待っている Shorts があります: {', '.join(waiting)}"
    for h in longs:
        sid = "short-" + h["id"]
        if sid not in done:
            episodes.get(sid)  # 形のない回なら、ここで止まる
            return sid, ""
    return None, "上げられる Shorts がありません(どの長尺にも Shorts があります。次の長尺の公開を待っています)"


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
