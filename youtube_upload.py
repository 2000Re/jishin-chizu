"""make_video.py の出力(out/meta.json・動画・サムネイル)を YouTube にアップロードし、upload_history.json に記録する。

標準ライブラリだけで動く。必要な環境変数(GitHub Secrets): YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN, YT_CHANNEL_ID
YT_CHANNEL_ID は必須: トークンのチャンネルがこれ(このチャンネル)と違えば、アップロードせずに中止する(別チャンネルへの誤投稿防止)
終了コード: 0 成功 / 1 その他の失敗 / 2 Secrets が未設定 / 3 リフレッシュトークンが無効(再取得が必要)
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REQUIRED_ENV = ["YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN", "YT_CHANNEL_ID"]
TOKEN_URL = "https://oauth2.googleapis.com/token"
THUMB_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId="
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status,paidProductPlacementDetails"
VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos?part=processingDetails&id="
CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true"
CATEGORY_EDUCATION = "27"


def set_output(name, value):
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a") as f:
            f.write(f"{name}={value}\n")


def request(url, data=None, headers=None, method=None):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    with urllib.request.urlopen(req, timeout=300) as res:
        return res.status, dict(res.headers), res.read()


def connect():
    missing = [k for k in REQUIRED_ENV if not os.environ.get(k)]
    if missing:
        print(f"GitHub Secrets が未設定です: {', '.join(missing)}(README の自動投稿のセットアップ)", file=sys.stderr)
        sys.exit(2)
    data = urllib.parse.urlencode({
        "client_id": os.environ["YT_CLIENT_ID"], "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"], "grant_type": "refresh_token"}).encode()
    try:
        _, _, body = request(TOKEN_URL, data=data)
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        if "invalid_grant" in detail or "invalid_client" in detail:
            print("リフレッシュトークンが無効です。README の手順で再取得してください。", file=sys.stderr)
            set_output("token_invalid", "true")
            sys.exit(3)
        raise RuntimeError(f"アクセストークンの取得に失敗しました (HTTP {e.code}): {detail}") from e
    token = json.loads(body)["access_token"]
    _, _, body = request(CHANNELS_URL, headers={"Authorization": f"Bearer {token}"})
    items = json.loads(body).get("items", [])
    actual = items[0]["id"] if items else None
    if actual != os.environ["YT_CHANNEL_ID"]:
        name = items[0]["snippet"]["title"] if items else "(なし)"
        raise SystemExit(f"アップロード先のチャンネルが違います: {name} ({actual})")
    print(f"channel ok: {items[0]['snippet']['title']}")
    return token


def upload(token, video_path, meta, privacy):
    body = {
        "snippet": {"title": meta["title"], "description": meta["description"], "tags": meta["tags"],
                    "categoryId": CATEGORY_EDUCATION, "defaultLanguage": "ja", "defaultAudioLanguage": "ja"},
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False, "embeddable": True},
        # 有料のプロダクト配置はない(2026年11月から、指定しないと「申告なし」になるので、はっきり false にする)
        "paidProductPlacementDetails": {"hasPaidProductPlacement": False},
    }
    size = video_path.stat().st_size
    _, headers, _ = request(UPLOAD_URL, data=json.dumps(body).encode(), method="POST", headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8",
        "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)})
    location = headers.get("Location") or headers.get("location")
    for attempt in range(4):
        try:
            _, _, res = request(location, data=video_path.read_bytes(), method="PUT",
                                headers={"Authorization": f"Bearer {token}", "Content-Type": "video/mp4"})
            return json.loads(res)
        except (urllib.error.URLError, TimeoutError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code < 500:
                raise
            wait = 2 ** (attempt + 1)
            print(f"upload failed ({e}), retry in {wait}s", file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError("アップロードに4回失敗しました")


def wait_processed(token, vid, limit=1800):
    """Shorts のサムネイルは、動画の処理が終わってから設定する(API の説明)。終われば True。"""
    t0 = time.time()
    while time.time() - t0 < limit:
        _, _, body = request(VIDEOS_URL + vid, headers={"Authorization": f"Bearer {token}"})
        items = json.loads(body).get("items", [])
        st = items[0].get("processingDetails", {}).get("processingStatus") if items else None
        if st == "succeeded":
            return True
        if st in ("failed", "terminated"):
            print(f"警告: 動画の処理が {st} になりました", file=sys.stderr)
            return False
        time.sleep(30)
    print("警告: 動画の処理が30分で終わらなかったので、サムネイルを設定しません", file=sys.stderr)
    return False


def set_thumbnail(token, vid, path):
    """サムネイルを設定する。チャンネルが電話番号の確認をしていないと 403 になるので、そのときは警告だけ出す。"""
    if not path.exists():
        return False
    try:
        request(THUMB_URL + vid, data=path.read_bytes(), method="POST",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "image/jpeg"})
        print("thumbnail ok")
        return True
    except urllib.error.HTTPError as e:
        print(f"警告: サムネイルを設定できませんでした (HTTP {e.code})。"
              "YouTube Studio でチャンネルの電話番号の確認(中級者向け機能)をすると設定できるようになります。"
              f" {e.read().decode(errors='replace')[:300]}", file=sys.stderr)
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="out")
    ap.add_argument("--history", default=str(Path(__file__).parent / "upload_history.json"))
    ap.add_argument("--privacy", default="public", choices=["public", "unlisted", "private"])
    a = ap.parse_args()
    out = Path(a.dir)
    meta = json.loads((out / "meta.json").read_text())
    hp = Path(a.history)
    history = json.loads(hp.read_text()) if hp.exists() else []
    # 公開済みの回は上げ直さない(同じ内容の動画を出し直すと、重複とみなされて流れなくなる)
    if a.privacy == "public" and any(h.get("id") == meta["id"] and h.get("privacy") == "public" for h in history):
        raise SystemExit(f"公開済みの回です: {meta['id']}")
    token = connect()
    res = upload(token, out / meta["video"], meta, a.privacy)
    vid = res["id"]
    actual = res.get("status", {}).get("privacyStatus", a.privacy)
    print(f"uploaded: https://www.youtube.com/watch?v={vid} ({actual})")
    if meta.get("short") and not wait_processed(token, vid):
        thumb = False
    else:
        thumb = set_thumbnail(token, vid, out / meta.get("thumbnail", "thumb.jpg"))
    if actual != a.privacy:
        print(f"警告: 公開設定 {a.privacy} を指定しましたが {actual} になりました(API プロジェクトが未審査の可能性)",
              file=sys.stderr)
    set_output("video_id", vid)
    history.append({"id": meta["id"], "title": meta["title"], "video_id": vid, "privacy": actual,
                    "thumbnail": thumb, "uploaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    hp.write_text(json.dumps(history, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main()
