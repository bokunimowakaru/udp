#!/usr/bin/env python3
# coding: utf-8

################################################################################
# センサ用のウェブサービスAmbientがサービス終了したので、その代替サーバーです。
# このスクリプトが送信するセンサ値情報を受信したセンサ値をグラフ表示します。
# （Webブラウザで http://127.0.0.1:8081 にアクセスするとグラフ表示されます）
#
# WebサーバーにはPythonの標準ライブラリであるwsgirefを使用しています。
# スクリプト単体で動作するので、Python3がインストールされていればすぐに使用できます。 
# データは log_{チャネルID}_d{データ番号}.csv という名前で保存されます。
# グラフ表示はRAM上で保持した100件のデータを使用します。
#
# uAmbient仕様(Ambient.io互換) ※仕様の著作権はアンビエントデータ社に帰属します。
# - チャネルIDとライトキーを使用して、送信したセンサ値を折れ線グラフで表示します
# - ライトキーは簡易的な認証に使用されます
# - 1つのチャネルIDに対して最大8個のセンサ値を送信できます
# - その最大8個のセンサ値データは"d1"から"d8"までの名前を使用します
# - 送信はHTTPのPOSTメソッドを使用しJSON形式で送信します
# - 送信するJSON形式の例: {'writeKey': 'ambient_wkey', 'd1': 25.0, 'd2': 60.0}
#
# 最新版(2026年の年末に作成予定)：
# https://bokunimo.net/git/udp/blob/master/uAmbient
#
#                                          Copyright (c) 2026-2027 Wataru KUNINO
################################################################################

# 初期設定
HTTP_PORT = 80              # HTTP待ち受けポート番号(デフォルトは80->失敗時8081)
SAVE_CSV = True             # CSVファイルの保存(True:保存,False:保存しない)
HIST_BUF_N = 100            # RAM上での1センサ値あたりの履歴保持数
DEVICE_MAX = 50             # 最大デバイス数(管理台数)

# uAmbientの受信設定
ambient_chids=[('1', '0123456789abcdef')] # 許可するチャネルIDとライトキー
ambient_ip='127.0.0.1'      # AmbientサーバーのIPアドレス

import csv
import html
import json
import os
import sys
import threading
from datetime import datetime
from urllib.parse import urlparse
from wsgiref.simple_server import make_server


histories = {}
data_counts = {}
data_lock = threading.Lock()
http_port = HTTP_PORT


def log_filename(channel_id, data_name):
    return "log_ch{0}_{1}.csv".format(channel_id, data_name)


def valid_number(value):
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return True
    if isinstance(value, str):
        try:
            float(value)
            return True
        except (TypeError, ValueError):
            return False
    return False


def number_text(value):
    if isinstance(value, str):
        value = value.strip()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, int):
        return str(value)
    return str(value)


def save_csv(channel_id, data_name, now, value):
    if not SAVE_CSV:
        return
    filename = log_filename(channel_id, data_name)
    exists = os.path.isfile(filename)
    try:
        with open(filename, "a", encoding="utf-8", newline="") as fp:
            writer = csv.writer(fp)
            if not exists:
                writer.writerow(["created_at", "value"])
            writer.writerow([now.strftime("%Y/%m/%d %H:%M:%S"), number_text(value)])
    except OSError as exc:
        print("CSV write error:", exc, flush=True)


def json_response(start_response, status, payload):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    start_response(status, [
        ("Content-Type", "application/json; charset=utf-8"),
        ("Content-Length", str(len(body))),
        ("Cache-Control", "no-store"),
    ])
    return [body]


def text_response(start_response, status, body, content_type="text/plain; charset=utf-8"):
    encoded = body.encode("utf-8")
    start_response(status, [
        ("Content-Type", content_type),
        ("Content-Length", str(len(encoded))),
        ("Cache-Control", "no-store"),
    ])
    return [encoded]


def receive_data(environ):
    content_type = environ.get("CONTENT_TYPE", "")
    if "application/json" not in content_type.lower():
        return 415, {"error": "Content-Type must be application/json"}

    try:
        length = int(environ.get("CONTENT_LENGTH") or "0")
    except (TypeError, ValueError):
        return 400, {"error": "Invalid Content-Length"}
    if length <= 0:
        return 400, {"error": "Empty request body"}
    if length > 65536:
        return 413, {"error": "Request body too large"}

    try:
        body = environ["wsgi.input"].read(length)
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return 400, {"error": "Invalid JSON"}
    if not isinstance(payload, dict):
        return 400, {"error": "JSON body must be an object"}

    write_key = payload.get("writeKey")
    if not isinstance(write_key, str):
        return 401, {"error": "writeKey is required"}

    path = (environ.get("PATH_INFO") or "").strip("/")
    parts = path.split("/")
    channel_id = None
    if len(parts) == 5 and parts[:3] == ["api", "v2", "channels"] and parts[4] == "data":
        channel_id = parts[3]
    if channel_id is None:
        return 404, {"error": "Not Found"}

    allowed = dict(ambient_chids)
    if channel_id not in allowed or write_key != allowed[channel_id]:
        return 403, {"error": "Channel ID or writeKey is invalid"}

    data = {}
    for i in range(1, 9):
        data_name = "d{0}".format(i)
        if data_name in payload:
            if not valid_number(payload[data_name]):
                return 400, {"error": "{0} must be a number".format(data_name)}
            data[data_name] = payload[data_name]
    if not data:
        return 400, {"error": "At least one d1-d8 value is required"}

    now = datetime.now()
    with data_lock:
        if channel_id not in histories:
            if len(histories) >= DEVICE_MAX:
                return 503, {"error": "Maximum channel count reached"}
            histories[channel_id] = {}
            data_counts[channel_id] = 0
        data_counts[channel_id] += 1
        for data_name, value in data.items():
            history = histories[channel_id].setdefault(data_name, [])
            history.append((now, value))
            while len(history) > HIST_BUF_N:
                history.pop(0)

    for data_name, value in data.items():
        save_csv(channel_id, data_name, now, value)

    print(
        "[POST] channel={0} time={1} data={2}".format(
            channel_id, now.isoformat(timespec="seconds"), data
        ),
        flush=True,
    )
    return 200, {"success": 1, "id": data_counts[channel_id]}


def svg_line_chart(channel_id, data_name, history):
    width = 720
    height = 260
    left = 60
    right = 20
    top = 20
    bottom = 40
    plot_width = width - left - right
    plot_height = height - top - bottom

    values = []
    for _, value in history:
        try:
            values.append(float(value))
        except (TypeError, ValueError):
            pass
    if not values:
        return '<svg width="{0}" height="{1}" viewBox="0 0 {0} {1}"></svg>'.format(width, height)

    minimum = min(values)
    maximum = max(values)
    if minimum == maximum:
        minimum -= 1.0
        maximum += 1.0
    span = maximum - minimum

    points = []
    for i, (timestamp, value) in enumerate(history):
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        x = left + plot_width / 2 if len(history) == 1 else left + i * plot_width / (len(history) - 1)
        y = top + (maximum - number) * plot_height / span
        points.append("{0:.1f},{1:.1f}".format(x, y))

    parts = [
        '<svg width="{0}" height="{1}" viewBox="0 0 {0} {1}" role="img" '
        'aria-label="{2} {3}">'.format(
            width, height, html.escape(channel_id), html.escape(data_name)
        ),
        '<rect x="0" y="0" width="{0}" height="{1}" fill="#fff"/>'.format(width, height),
    ]
    for index in range(6):
        y = top + index * plot_height / 5
        number = maximum - index * span / 5
        parts.append(
            '<line x1="{0}" y1="{1:.1f}" x2="{2}" y2="{1:.1f}" stroke="#ddd"/>'
            '<text x="{3}" y="{1:.1f}" text-anchor="end" '
            'dominant-baseline="middle" font-size="12">{4:.3g}</text>'.format(
                left, y, width - right, left - 8, number
            )
        )
    if points:
        parts.append(
            '<polyline points="{0}" fill="none" stroke="#1976d2" '
            'stroke-width="2"/>'.format(" ".join(points))
        )
        last_x, last_y = map(float, points[-1].split(","))
        parts.append(
            '<circle cx="{0:.1f}" cy="{1:.1f}" r="4" fill="#d32f2f"/>'.format(last_x, last_y)
        )
    if history:
        first = history[0][0].strftime("%m-%d %H:%M:%S")
        last = history[-1][0].strftime("%m-%d %H:%M:%S")
        parts.append(
            '<text x="{0}" y="{1}" text-anchor="start" font-size="12">{2}</text>'
            '<text x="{3}" y="{1}" text-anchor="end" font-size="12">{4}</text>'.format(
                left, height - 12, html.escape(first), width - right, html.escape(last)
            )
        )
    parts.append("</svg>")
    return "".join(parts)


def html_page():
    with data_lock:
        channel_ids = sorted(histories)
        snapshots = {
            channel_id: {
                data_name: list(history)
                for data_name, history in histories[channel_id].items()
            }
            for channel_id in channel_ids
        }

    parts = [
        '<!DOCTYPE html>',
        '<html lang="ja"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        '<meta http-equiv="refresh" content="10">',
        '<title>uAmbient センサモニタ</title>',
        '<style>body{font-family:sans-serif;margin:20px}'
        '.card{border:1px solid #ccc;border-radius:6px;margin:12px 0;padding:12px}'
        'table{border-collapse:collapse}th,td{border:1px solid #ccc;padding:6px}'
        'svg{max-width:100%;height:auto}</style></head><body>',
        '<h1>uAmbient センサモニタ (<a href="/">',
        str(len(channel_ids)),
        ' channels</a>)</h1>',
    ]
    if not channel_ids:
        parts.append("<p>受信データがありません。</p>")
    for channel_id in channel_ids:
        parts.append('<section class="card"><h2>Channel {0}</h2>'.format(html.escape(channel_id)))
        parts.append('<table><tr><th>データ</th><th>最新値</th><th>時刻</th><th>CSV</th></tr>')
        for data_name in sorted(snapshots[channel_id], key=lambda name: int(name[1:])):
            history = snapshots[channel_id][data_name]
            if not history:
                continue
            timestamp, value = history[-1]
            filename = log_filename(channel_id, data_name)
            parts.append(
                "<tr><td>{0}</td><td>{1}</td><td>{2}</td>"
                "<td><a href=\"/{3}\">download</a></td></tr>".format(
                    html.escape(data_name),
                    html.escape(number_text(value)),
                    html.escape(timestamp.strftime("%Y-%m-%d %H:%M:%S")),
                    html.escape(filename),
                )
            )
            parts.append(
                '<tr><td colspan="4">{0}</td></tr>'.format(
                    svg_line_chart(channel_id, data_name, history)
                )
            )
        parts.append("</table></section>")
    parts.append(
        '<hr><small>uAmbient Server<br>'
        'Copyright (c) 2026-2027 Wataru KUNINO</small>'
        '</body></html>'
    )
    return "".join(parts)


def wsgi_app(environ, start_response):
    method = environ.get("REQUEST_METHOD", "GET").upper()
    path = urlparse(environ.get("PATH_INFO", "") or "").path

    if method == "POST":
        status, payload = receive_data(environ)
        status_text = {
            200: "200 OK",
            400: "400 Bad Request",
            401: "401 Unauthorized",
            403: "403 Forbidden",
            404: "404 Not Found",
            413: "413 Request Entity Too Large",
            415: "415 Unsupported Media Type",
            503: "503 Service Unavailable",
        }[status]
        return json_response(start_response, status_text, payload)

    if method != "GET":
        return text_response(start_response, "405 Method Not Allowed", "Method Not Allowed")
    if path == "/":
        return text_response(
            start_response, "200 OK", html_page(), "text/html; charset=utf-8"
        )

    filename = path.lstrip("/")
    parts = filename.split("_")
    if len(parts) == 3 and parts[0] == "log" and parts[2].endswith(".csv"):
        channel_name = parts[1]
        if channel_name.startswith("ch") and channel_name[2:].isdigit():
            channel_id = parts[1][2:]
            data_name = parts[2][:-4]
            if data_name.startswith("d") and data_name[1:].isdigit():
                disk_filename = log_filename(channel_id, data_name)
                try:
                    with open(disk_filename, "r", encoding="utf-8", newline="") as fp:
                        body = fp.read()
                except OSError:
                    return text_response(start_response, "404 Not Found", "Not Found")
                encoded = body.encode("utf-8")
                start_response("200 OK", [
                    ("Content-Type", "text/csv; charset=utf-8"),
                    ("Content-Disposition", 'attachment; filename="{0}"'.format(disk_filename)),
                    ("Content-Length", str(len(encoded))),
                ])
                return [encoded]
    return text_response(start_response, "404 Not Found", "Not Found")


def httpd(port=HTTP_PORT):
    global http_port
    try:
        server = make_server("", port, wsgi_app)
    except (PermissionError, OSError) as exc:
        if port == 80:
            port = 8081
            try:
                server = make_server("", port, wsgi_app)
            except OSError:
                raise exc
        else:
            raise exc
    http_port = port
    print("uAmbient HTTP server: http://{0}:{1}".format(ambient_ip, http_port), flush=True)
    server.serve_forever()


def main():
    port = HTTP_PORT
    if len(sys.argv) >= 2:
        try:
            port = int(sys.argv[1])
        except ValueError:
            print("Invalid port: {0}".format(sys.argv[1]), file=sys.stderr)
            return 2
        if port < 1 or port > 65535:
            print("Invalid port: {0}".format(port), file=sys.stderr)
            return 2
    httpd(port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
