"""介護サービス情報公表システムを1時間おきに撮影し、index.html を更新する。

使い方:
  python monitor.py          起動したまま1時間おきに実行(Ctrl+Cで停止)
  python monitor.py --once   1回だけ実行(タスクスケジューラ / cron 用)
"""
import html
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = "https://www.kaigokensaku.mhlw.go.jp/"
INTERVAL = 60 * 60          # 撮影間隔(秒)
SHORT_PAGE = 800            # これより本文が短いページはお知らせ一覧ではないとみなす
BASE = Path(__file__).resolve().parent
SHOT = BASE / "capture.png"
PAGE = BASE / "index.html"
JST = timezone(timedelta(hours=9))


def judge(http_status, title, body):
    """maintenance / ok / error を返す。
    通常ページのお知らせにも「メンテナンス」が載るため、本文全体の検索はしない。"""
    if http_status == 503 or "メンテナンス" in title:
        return "maintenance"
    text = "".join(body.split())
    if "メンテナンス" in text and len(text) < SHORT_PAGE:
        return "maintenance"
    if http_status >= 400 or not text:
        return "error"
    return "ok"


def capture():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 900}, locale="ja-JP")
            res = page.goto(URL, wait_until="load", timeout=60000)
            page.wait_for_timeout(3000)  # 描画の完了待ち
            tmp = BASE / "capture.tmp.png"
            page.screenshot(path=str(tmp))
            os.replace(tmp, SHOT)
            return judge(res.status if res else 200, page.title(), page.inner_text("body"))
        finally:
            browser.close()


def write_html(state, now, has_image):
    color, label = {
        "ok": ("#16a34a", "稼働中"),
        "maintenance": ("#dc2626", "メンテナンス"),
        "error": ("#9ca3af", "確認できません"),
    }[state]
    stamp = now.strftime("%Y年%m月%d日 %H:%M:%S")
    image = (f'<img src="capture.png?t={int(now.timestamp())}" alt="サイトのスクリーンショット">'
             if has_image else "<p>スクリーンショットを取得できませんでした</p>")
    doc = f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="60">
<title>{label} | サイト稼働状況</title>
<style>
  body {{ font-family: sans-serif; margin: 0; padding: 24px; text-align: center; background: #f5f5f5; color: #222; }}
  img {{ max-width: 100%; height: auto; border: 1px solid #ccc; }}
  .status {{ font-size: 28px; font-weight: bold; margin: 16px 0 4px; }}
  .dot {{ color: {color}; margin-right: 8px; }}
</style>
</head>
<body>
<h1>介護サービス情報公表システム 稼働状況</h1>
<p>非公式の監視ページです(約1時間おきに更新)</p>
<p><a href="{html.escape(URL)}">{html.escape(URL)}</a></p>
{image}
<div class="status"><span class="dot">●</span>{label}</div>
<div>キャプチャ日時:{stamp}</div>
</body>
</html>
"""
    tmp = BASE / "index.tmp.html"
    tmp.write_text(doc, encoding="utf-8")
    os.replace(tmp, PAGE)


def run_once():
    now = datetime.now(JST)
    try:
        state, has_image = capture(), True
    except Exception as e:
        print(f"取得失敗: {e}", file=sys.stderr)
        state, has_image = "error", False  # 古い画像は表示しない
    write_html(state, now, has_image)
    print(f"{now:%Y-%m-%d %H:%M:%S} {state}", flush=True)


if __name__ == "__main__":
    if "--once" in sys.argv:
        run_once()
    else:
        while True:
            started = time.time()
            run_once()
            time.sleep(max(0, INTERVAL - (time.time() - started)))
