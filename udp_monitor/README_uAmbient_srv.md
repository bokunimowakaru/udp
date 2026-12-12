# uAmbient_srv.py Version 0.0

Ambient.io サービスの終了後も、センサ値の送受信を続けるためのスタンドアロンHTTPサーバーです。
Ambient互換のJSON形式でセンサ値を受信し、ブラウザにSVGの折れ線グラフとして表示します。

このスクリプトはPython標準ライブラリのみで動作します。外部ライブラリのインストールは不要です。


- 最新版(2026年の年末に作成予定)：
- [https://bokunimo.net/git/uAmbient](https://bokunimo.net/git/uAmbient)

## 特長

- Ambient互換のPOST JSON受信
- チャネルIDとライトキーによる簡易認証
- d1～d8までの数値データ受信
- チャネルごとのSVG折れ線グラフ表示
- 最新100件までのRAM内履歴
- 受信データのCSV保存
- CSVファイルのブラウザからのダウンロード

## 動作環境

- Python 3
- Webブラウザ

サーバーとブラウザは同一コンピューターでも別コンピューターでも構いません。

## 起動方法

スクリプトと同じディレクトリで次を実行します。

```sh
python3 uAmbient_srv.py
```

ポート番号を指定して起動する場合は、引数にポート番号を指定します。

```sh
python3 uAmbient_srv.py 8081
```

ポート80での起動に失敗した場合は、自動的にポート8081を使用します。

ブラウザで次にアクセスします。

```text
http://127.0.0.1:8081/
```

ポート80で起動できた場合は、ポート番号を省略できます。

```text
http://127.0.0.1/
```

## 初期設定

スクリプト先頭付近の設定を環境に合わせて編集します。

```python
HTTP_PORT = 80
SAVE_CSV = True
HIST_BUF_N = 100
DEVICE_MAX = 50

ambient_chids = [('1', '0123456789abcdef')]
ambient_ip = '127.0.0.1'
```

| 設定 | 説明 |
|---|---|
| `HTTP_PORT` | HTTPサーバーの待ち受けポート |
| `SAVE_CSV` | CSV保存を有効にするか |
| `HIST_BUF_N` | 各センサ値ごとのRAM内履歴件数 |
| `DEVICE_MAX` | 管理するチャネル数の上限 |
| `ambient_chids` | 許可するチャネルIDとライトキー |
| `ambient_ip` | ダウンロードURL等に表示するサーバーIPまたはホスト名 |

複数チャネルを許可する場合は、次のように追加します。

```python
ambient_chids = [
    ('1', '0123456789abcdef'),
    ('2', 'fedcba9876543210'),
]
```

## センサ値の送信

送信先は次のURLです。

```text
http://サーバーIP:ポート/api/v2/channels/チャネルID/data
```

HTTP POSTと`application/json`で、次の形式を送信します。

```json
{
  "writeKey": "0123456789abcdef",
  "d1": 25.0,
  "d2": 60.0
}
```

- `writeKey`は必須です。
- `d1`～`d8`のうち、最低1つは必須です。
- センサ値は数値または数値として解釈できる文字列を指定できます。
- 各値の型は数値型で送ることを推奨します。

送信例は次の通りです。

```sh
curl -X POST \
  -H "Content-Type: application/json" \
  -d '{"writeKey":"0123456789abcdef","d1":25.0,"d2":60.0}' \
  http://127.0.0.1:8081/api/v2/channels/1/data
```

成功時のレスポンス例:

```json
{"success": 1, "id": 1}
```

## グラフ表示

ブラウザでサーバーのルートにアクセスすると、受信済みチャネルとd1～d8の履歴を表示します。

ページは10秒ごとに自動更新されます。

グラフには各データの最新値と受信時刻も表示されます。

## CSV出力

`SAVE_CSV = True` の場合、受信値はスクリプトの実行ディレクトリに保存します。

ファイル名:

```text
log_ch{チャネルID}_{データ番号}.csv
```

例:

```text
log_ch1_d1.csv
log_ch1_d2.csv
```

CSV形式:

```csv
created_at,value
2026/12/12 19:11:59,25.5
```

日付は`YYYY/MM/DD HH:MM:SS`形式で保存されるため、Microsoft Excelで日付として認識しやすくなっています。

ブラウザの各グラフにはCSVダウンロードリンクがあります。

## HTTPステータス

| ステータス | 意味 |
|---|---|
| 200 OK | データ受信成功 |
| 400 Bad Request | JSON形式、データ形式または必須項目の不備 |
| 401 Unauthorized | writeKeyがない |
| 403 Forbidden | チャネルIDまたはwriteKeyが一致しない |
| 404 Not Found | URLまたはCSVファイルがない |
| 413 Request Entity Too Large | リクエスト本文が64KBを超える |
| 415 Unsupported Media Type | Content-Typeがapplication/jsonではない |
| 503 Service Unavailable | チャネル数がDEVICE_MAXを超える |

## セキュリティ上の注意

ライトキーによる認証は簡易的なものです。
インターネットへ直接公開する場合は、リバースプロキシやファイアウォール等でアクセス制限してください。

また、デフォルトのライトキーは公開されたサンプル値です。運用前に必ず変更してください。

## ライセンス

[MIT License](../LICENSE)  Copyright (c) 2026-2027 Wataru KUNINO
