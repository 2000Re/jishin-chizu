"""次に投稿する回を選ぶ(episodes.py の順で、公開済みでない最初の回)。

  python3 next_episode.py               # 回の id を出す
  python3 next_episode.py --scheduled   # 定期実行用: 前の公開から MIN_HOURS 時間たっていなければとばす

GitHub Actions では、skip と episode を出力する。
"""
import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import episodes

ROOT = Path(__file__).parent


def out(name, value):
    print(f"{name}={value}")
    p = os.environ.get("GITHUB_OUTPUT")
    if p:
        with open(p, "a") as f:
            f.write(f"{name}={value}\n")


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
    left = [e["id"] for e in episodes.all_episodes() if e["id"] not in done]
    if not left:
        print("出せる回がもうありません(新しい年のデータが出るまで待つか、episodes.py に回を足す)")
        out("skip", "true")
        out("none_left", "true")
        return
    out("skip", "false")
    out("episode", left[0])
    out("remaining", len(left) - 1)


if __name__ == "__main__":
    main()
