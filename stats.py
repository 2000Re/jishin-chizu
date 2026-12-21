"""公開した回の再生数・高評価数・コメント数と、チャンネルの登録者数を YouTube Data API で取り、stats.json と stats.md に書く。

daily-check.yml から1日1回。使う権限は youtube.readonly だけ(Analytics は使わない)。
コメントは数だけを記録する(本文や書いた人の名前は扱わない)。
stats.json:
  "<回の id>": {"video_id", "title", "uploaded_at", "latest": {...}, "day1": {...}, "day3": {...}}
    各 {...} = {"at", "views", "likes", "comments"}。day1 / day3 は投稿から1日・3日たって最初に取った値(あとから変えない)
  "_channel": {"at", "subscribers", "views", "videos"}
1日ごとの伸びは、git の stats.json の版を比べて見る。
"""
import json
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import youtube_upload as Y

HERE = Path(__file__).parent
API = "https://www.googleapis.com/youtube/v3/"


def get(token, path, **params):
    _, _, body = Y.request(API + path + "?" + urllib.parse.urlencode(params),
                           headers={"Authorization": f"Bearer {token}"})
    return json.loads(body)


def main():
    history = [h for h in json.loads((HERE / "upload_history.json").read_text()) if h.get("privacy") == "public" or h["id"].startswith("short-")]  # Shorts は非公開で上げて、Studio で公開にする
    sp = HERE / "stats.json"
    stats = json.loads(sp.read_text()) if sp.exists() else {}
    token = Y.connect()
    now = datetime.now(timezone.utc)
    at = now.isoformat(timespec="seconds")
    ids = [h["video_id"] for h in history]
    got = {}
    for i in range(0, len(ids), 50):
        for it in get(token, "videos", part="statistics,status", id=",".join(ids[i:i + 50])).get("items", []):
            s = it["statistics"]
            got[it["id"]] = {"at": at, "views": int(s.get("viewCount", 0)), "likes": int(s.get("likeCount", 0)),
                             "comments": int(s.get("commentCount", 0)),
                             "privacy": it.get("status", {}).get("privacyStatus", "")}  # Shorts が公開になったか(next_short.py)
    for h in history:
        cur = got.get(h["video_id"])
        if not cur:
            continue
        e = stats.setdefault(h["id"], {"video_id": h["video_id"], "title": h["title"], "uploaded_at": h["uploaded_at"]})
        e["latest"] = cur
        days = (now - datetime.fromisoformat(h["uploaded_at"])).total_seconds() / 86400
        for name, d in (("day1", 1), ("day3", 3)):
            if days >= d and name not in e:
                e[name] = cur
    ch = get(token, "channels", part="statistics", mine="true")["items"][0]["statistics"]
    stats["_channel"] = {"at": at, "subscribers": int(ch.get("subscriberCount", 0)),
                         "views": int(ch.get("viewCount", 0)), "videos": int(ch.get("videoCount", 0))}
    sp.write_text(json.dumps(stats, ensure_ascii=False, indent=1) + "\n")
    rows = ["| 回 | 投稿(UTC) | 1日目 | 3日目 | 今 | 高評価 | コメント数 |", "|---|---|---|---|---|---|---|"]
    for k in sorted((k for k in stats if not k.startswith("_")), key=lambda k: stats[k]["uploaded_at"], reverse=True):
        e = stats[k]
        v = lambda n: str(e[n]["views"]) if n in e else "-"
        rows.append(f"| {k} | {e['uploaded_at'][:16]} | {v('day1')} | {v('day3')} | {v('latest')} | "
                    f"{e['latest']['likes']} | {e['latest']['comments']} |")
    c = stats["_channel"]
    (HERE / "stats.md").write_text(f"# 再生数({at[:16]} UTC)\n\n登録者 {c['subscribers']} / 総再生 {c['views']} / 動画 {c['videos']}\n\n"
                                   + "\n".join(rows) + "\n")
    print((HERE / "stats.md").read_text())


if __name__ == "__main__":
    main()
