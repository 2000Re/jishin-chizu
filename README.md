# 地図で見る日本の地震（jishin-chizu）

気象庁の震源データから、日本とその周りで起きた地震を地図に描く長尺動画を作り、YouTube に投稿する仕組みです。

- 円の大きさはマグニチュードです。
- 大きな被害のあった地震や、気象庁が名前を付けた地震の場面で止めて、日時・マグニチュード・最大震度を読み上げます。

## 回の一覧（episodes.py）

| id | 内容 | 長さの目安 |
|---|---|---|
| `overview-1923-2024` | 1923〜2024年、M6以上（1年＝1秒） | 7分半 |
| `decade-1920` 〜 `decade-2020` | 10年ごと、M5以上（1年＝18秒、棒グラフは1か月ごと） | 5〜6分 |
| `aftershock-YYYYMMDD` | 余震のシリーズ（27本）。名前の付いた地震1つについて、本震の7日前〜90日後に震源の近くで起きた地震（棒グラフは1日ごと） | 5分ほど |
| `pref-01` 〜 `pref-47` | 都道府県のシリーズ（47本）。その都道府県を真ん中にした地図の範囲で、1923〜2024年に起きた M5以上（1年＝2.5秒） | 5〜6分 |

余震のシリーズについて（`aftershock.py`）
- 本震は、気象庁「主な被害地震」の表の名前があり、読みが `readings.json` にある地震です。熊本地震のように何日か続いた行は、いちばん規模の大きい地震を本震にします。
- 範囲は本震の震央を中心にした四角で、規模が大きいほど広くなります（M7以下で南北2度、M8.5以上で南北8度）。範囲の中の地震はすべて出すので、気象庁が余震と決めたものではない地震も入ります（画面と説明欄に書いています）。
- 表示する規模の下限は、地震が4,000回以下になるいちばん小さい値です（M2.0〜5.0）。古い年代は小さな地震の記録が少ないので、回によって地震の数に大きな差があります。
- 時間の進み方：本震の前7日間は1日3秒、本震の前日は10秒、本震からの1日は60秒、2〜7日目は1日8秒、そのあとは1日1.2秒。
- ふだんの順番では、10年ごとの回のあとに、震災の名前があるもの、最大震度7、地震の数が多いものの順で出します。

都道府県のシリーズについて（`episodes.py` の `pref()`）
- 地図の範囲は、その都道府県の陸（地図データ）を囲む四角に、まわり0.8度を足したものです（画面の縦横に合わせて広げます）。東京都は本州の部分を真ん中にします。
- 名前の付いた M8.5以上の地震（東北地方太平洋沖地震）の震央が、範囲の外のすぐ近く（1度以内）にあるときは、入るように広げます（福島県・茨城県など）。
- 範囲の中の地震はすべて出すので、まわりの県や海で起きた地震も入ります（画面と説明欄に書いています）。地図では、その都道府県を明るい色で示します。
- 止める場面は、名前の付いた地震と、規模の大きい順に8つまで（30日以内に続くものは1つに）。
- 題名の地震の名前は、震央がその都道府県の中にあるもの、次に地図の真ん中に近いものの順に3つまで。
- 出す順番は `PREF_ORDER` で、となりの県が続かないよう地方を入れかえています。余震のシリーズのあとに出ます。
- 地図データ（Natural Earth）では奄美の島々が沖縄県になっていたので、鹿児島県に直しています（`data/japan_map.json`）。
- 地震の名前は、日本全体の地震の中でどれに付くかを決めてから、範囲の中にあるものだけに付けます（範囲の外の名前の付いた地震と同じ日の別の地震に、まちがって名前が付かないように）。

- 投稿の順番は `episodes.py` の `ORDER` で決まります。公開済みの回はとばします。
- 節目の日（震災の日）のある回は、ふだんの順番では出さず、その日の4日前〜前日のあいだに、ほかの回より先に出します（`episodes.py` の `ANNIV`）。期間に出せなかったときは、次の年の節目を待ちます。

  | 回 | 節目の日 |
  |---|---|
  | `decade-1990` | 1月17日（阪神・淡路大震災） |
  | `decade-2010` | 3月11日（東日本大震災） |
  | `decade-1920` | 9月1日（関東大震災・防災の日） |
  | `pref-43`（熊本県） | 4月14日（熊本地震） |
  | `pref-05`（秋田県） | 5月26日（日本海中部地震） |
  | `pref-04`（宮城県） | 6月12日（1978年の宮城県沖の M7.4） |
  | `pref-15`（新潟県） | 6月16日（新潟地震） |
  | `pref-27`（大阪府） | 6月18日（2018年の大阪府北部の M6.1） |
  | `pref-01`（北海道） | 7月12日（北海道南西沖地震） |

  期間が重なったときは、節目の日が近い回から出します。

  ふだんの回を出し終えたあとは、節目の回の期間まで投稿がありません。そのあいだは `watchdog.py` も「止まっている」とは知らせません。
- 公開済みの回は上げ直しません。同じ内容を出し直すと、YouTube に重複とみなされて流れなくなるからです。
- 2020年代の回は、データのある最後の年まで入ります。

## 事実の扱い

- 地震の日時・場所・マグニチュード・最大震度は、気象庁の震源データからだけ取ります。
- 1984年ごろまでの地震は、最大震度が数字ではなく記号（F＝有感など）で記録されていることがあります。その場合は「最大震度　記録なし」と表示し、読み上げでは震度を読みません。
- 地震の名前は、気象庁「日本付近で発生した主な被害地震」の表にあるものだけを使います。
- 名前の読みは、`readings.json` にあるもの（ユーザーが確かめたもの）だけを使います。表にあっても読みのない名前は使わず、`make_video.py` が一覧を出します。読みを足すときは、確かめてから `readings.json` に書きます。

## 出典

- 気象庁「震源データ」（地震月報(カタログ編)） https://www.data.jma.go.jp/eqev/data/bulletin/hypo.html
- 気象庁「日本付近で発生した主な被害地震」 https://www.data.jma.go.jp/eqev/data/higai/higai-1995.html ・ https://www.data.jma.go.jp/eqev/data/higai/higai1996-new.html
- 上の2つは、気象庁ホームページの利用規約（公共データ利用規約 第1.0版）に従い、加工して使っています。動画の画面と説明欄に出典を書いています。
- 地図：Natural Earth（パブリックドメイン）
- 読み上げ：Google Cloud Text-to-Speech（ja-JP-Chirp3-HD-Aoede）
- BGM：`bgm.py` で作るオリジナル曲

## ファイル

| ファイル | 役目 |
|---|---|
| `jma.py` | 気象庁のデータを取り、`data/quakes_m5.json`（M5以上）と `data/named.json`（名前の付いた地震）にまとめる。取得は1つずつ2秒以上あけ、取ったファイルは `cache/` に置いて取り直さない |
| `episodes.py` | 回の一覧と順番 |
| `aftershock.py` | 余震のシリーズ用に、`cache/` の震源データ（小さい地震も）から `data/aftershock/` を作る（`jma.py` から呼ぶ） |
| `make_video.py` | 1回分の動画・サムネイル・`meta.json`（題名・説明欄・タグ）を作る |
| `render/eq.html`・`render/render.js` | 動画の画面を描く（Playwright で30fps） |
| `render/thumb.html`・`render/thumb.js` | サムネイル（1280×720） |
| `bgm.py` | BGM を作る |
| `youtube_upload.py` | YouTube に上げ、サムネイルを設定し、`upload_history.json` に記録する |
| `next_episode.py` | 次に出す回を選ぶ |
| `get_youtube_refresh_token.py` | リフレッシュトークンを取る（ローカルPCで一度だけ） |
| `.github/workflows/post.yml` | 動画を作って投稿する |
| `stats.py` | 公開した回の再生数・高評価数・コメント数と登録者数を `stats.json`・`stats.md` に記録する（コメントは数だけ） |
| `watchdog.py` | 投稿が100時間以上止まっていないかを見る（止まっていれば `post-stalled` の Issue） |
| `.github/workflows/daily-check.yml` | 毎日 3:23（日本時間）に `watchdog.py` と `stats.py` を動かす |
| `.github/workflows/fetch-data.yml` | 毎月9日に気象庁のデータを取り直す |

## 手元で動かす

```bash
python3 jma.py
```

```bash
python3 make_video.py --episode decade-1990 --out out --test 20,60
```

```bash
python3 make_video.py --episode decade-1990 --out out
```

- 2つ目は、読み上げなしで、指定した秒のコマだけを PNG にします（確認用）。
- 3つ目は、動画を最後まで作ります。読み上げのキーは環境変数 `GOOGLE_TTS_API_KEY` です。
- 必要なもの：Python 3（numpy）、Node.js（`npm ci` で Playwright）、ffmpeg、日本語フォント（Noto Sans CJK JP）

## 自動投稿のセットアップ

### 1. Google Cloud

1. 新しいプロジェクトを作ります。
2. 「API とサービス」→「ライブラリ」で、**YouTube Data API v3** と **Cloud Text-to-Speech API** を有効にします。
3. OAuth 同意画面を作ります。
   - アプリ名：`Jishin Chizu Uploader`
   - ホームページ：https://2000re.github.io/jishin-chizu/
   - プライバシーポリシー：https://2000re.github.io/jishin-chizu/privacy.html
   - 利用規約：https://2000re.github.io/jishin-chizu/terms.html
   - スコープ：`youtube.upload` と `youtube.readonly`
   - 公開ステータスは「本番環境」にします（「テスト」のままだと、リフレッシュトークンが7日で切れます）。
4. 「認証情報」で、OAuth クライアント ID（種類：デスクトップアプリ）を作り、JSON をダウンロードします。
5. 「認証情報」で API キーを作り、使える API を Cloud Text-to-Speech API だけに制限します。

### 2. リフレッシュトークン（ローカルPCで一度だけ）

```bash
pip install google-auth-oauthlib
```

```bash
python3 get_youtube_refresh_token.py client_secret_xxx.json
```

- ブラウザが開いたら、アカウント選択で新しいチャンネルを選びます。
- 最後に表示される値を、次の GitHub Secrets に登録します。値はチャットなどに貼らないでください。

### 3. GitHub（Settings → Secrets and variables → Actions）

| 種類 | 名前 | 中身 |
|---|---|---|
| Secret | `YT_CLIENT_ID` | OAuth クライアント ID |
| Secret | `YT_CLIENT_SECRET` | OAuth クライアントシークレット |
| Secret | `YT_REFRESH_TOKEN` | 手順2で出た値 |
| Secret | `YT_CHANNEL_ID` | 手順2で出たチャンネル ID（違うチャンネルに上げないための確認） |
| Secret | `GOOGLE_TTS_API_KEY` | 手順1-5の API キー |
| Variable | `AUTO_POST` | `true` で定期投稿を動かす |
| Variable | `MIN_HOURS` | 前の公開から何時間あけるか（なければ20）。3日おきなら `70` |

### 4. 試す

1. Actions の「post」を手で動かします（privacy は `private`、episode は空）。
2. YouTube Studio で、動画・サムネイル・説明欄を確かめます。
3. よければ、YouTube Studio で公開にします。
   - サムネイルの設定には、チャンネルの電話番号の確認が必要です。まだのときは、動画だけ上がり、警告が出ます。

### 5. 定期投稿（cron-job.org）

- GitHub の定期実行（schedule）は遅れることがあるので、cron-job.org から workflow_dispatch で起動します。
- 起動の中身：`POST https://api.github.com/repos/2000Re/jishin-chizu/actions/workflows/post.yml/dispatches`、本文は `{"ref":"main","inputs":{"scheduled":"true"}}`。
- ヘッダーには、このリポジトリの Actions だけを動かせる GitHub のトークン（Fine-grained、Actions: Read and write）を入れます。
- `AUTO_POST` が `true` のときだけ動き、公開で投稿します。
- 今の設定：毎日 日本時間 19:13 に起動し、`MIN_HOURS=70` で3日おきに投稿します（動画づくりに40〜50分かかるので、公開は20時ごろ）。起動した日がまだ3日たっていなければ、何もせずに終わります。失敗した日は、次の日の起動でやり直します。

## 困ったとき（Issue で知らせます）

| ラベル | 意味 | すること |
|---|---|---|
| `post-failure` | 投稿が失敗した | Actions のログを見る |
| `token-invalid` | リフレッシュトークンが切れた | 手順2でトークンを取り直し、`YT_REFRESH_TOKEN` を入れ替える |
| `post-stalled` | 100時間以上投稿がない（cron-job.org が止まった、トークンが切れたなど） | cron-job.org の履歴と、ヘッダーのトークンの期限を見る |
| `none-left` | 出せる回がなくなった | 新しいシリーズを足すか、`AUTO_POST` を `false` にする |
