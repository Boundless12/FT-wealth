"""Playwright 抓 okooo 威廉希尔欧赔初盘/终盘, 落库 opening_odds 表(幂等续抓)。

每次只抓「尚未抓过」的 match_id;分批(每批≤50守 WAF 阈值)+批间冷却, 自动续抓到目标总数。
真实浏览器解 aliyun WAF, 遇 WAF 自动重新导航解挑战再重试。

用法:
  python fetch_opening_odds_pw.py --target 280 --batch 50 --cooldown 300
"""
import argparse
import json
import time
from datetime import datetime

from playwright.sync_api import sync_playwright

from store import Store

GETPROCESS_URL = "https://www.okooo.com/I/?method=ok.soccer.odds.GetProcess"
PROVIDER_ID = 14       # 威廉希尔
BETTING_TYPE_ID = 1    # 欧赔
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124 Safari/537.36")


def solve_waf(page):
    """导航到 okooo 页面触发并解决 aliyun WAF JS 挑战。"""
    page.goto("https://www.okooo.com/jingcai/shengpingfu/", timeout=60000)
    page.wait_for_timeout(6000)


def classify(resp):
    """返回 'ok' / 'no_data' / 'waf'。"""
    try:
        j = resp.json()
        if j.get("code") == 1 and j.get("data"):
            return "ok"
        return "no_data"
    except Exception:
        return "waf"


def fetch_one(ctx, page, mid):
    """抓单场, 返回 row dict 或 None。"""
    for attempt in (0, 1):
        try:
            resp = ctx.request.post(
                GETPROCESS_URL,
                form={"match_id": mid, "betting_type_id": str(BETTING_TYPE_ID),
                      "provider_id": str(PROVIDER_ID)})
            state = classify(resp)
        except Exception:
            state = "waf"
        if state == "ok":
            data = resp.json()["data"]
            return {
                "match_id": mid, "provider_id": PROVIDER_ID,
                "open_h": float(data[-1]["o"]["h"]),
                "open_d": float(data[-1]["o"]["d"]),
                "open_a": float(data[-1]["o"]["a"]),
                "close_h": float(data[0]["o"]["h"]),
                "close_d": float(data[0]["o"]["d"]),
                "close_a": float(data[0]["o"]["a"]),
                "n": len(data),
                "timeline": json.dumps(data, ensure_ascii=False),
                "fetched_at": datetime.now().isoformat(timespec="seconds"),
            }
        elif state == "waf":
            solve_waf(page)
        else:  # no_data
            return None
    return None


def main():
    ap = argparse.ArgumentParser(description="Playwright 抓 okooo 初盘(分批续抓)")
    ap.add_argument("--target", type=int, default=280, help="目标库内总数")
    ap.add_argument("--batch", type=int, default=50, help="每批抓多少(守 WAF 阈值)")
    ap.add_argument("--sleep", type=float, default=1.2, help="请求间隔秒")
    ap.add_argument("--cooldown", type=int, default=300, help="批间冷却秒")
    args = ap.parse_args()

    store = Store()
    print(f"目标 {args.target}, 库内已有 {store.opening_odds_count()}")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(user_agent=UA)
        page = ctx.new_page()

        while True:
            current = store.opening_odds_count()
            need = args.target - current
            if need <= 0:
                print(f"已达目标 {current}")
                break
            batch = min(args.batch, need)
            missing = store.opening_odds_missing_ids(batch)
            if not missing:
                print(f"无更多可抓(库内 {current})")
                break

            solve_waf(page)
            ok = 0
            for i, m in enumerate(missing, 1):
                row = fetch_one(ctx, page, m["match_id"])
                if row:
                    store.insert_opening_odds([row])
                    ok += 1
                print(f"[批内 {i}/{len(missing)}] {m['match_id']} "
                      f"{'OK' if row else 'no_data'} (库内 {store.opening_odds_count()})", flush=True)
                time.sleep(args.sleep)

            current = store.opening_odds_count()
            print(f"批完成: 库内 {current}/{args.target}", flush=True)
            if current < args.target:
                print(f"冷却 {args.cooldown}s...", flush=True)
                time.sleep(args.cooldown)

        browser.close()
    store.close()
    print(f"全部完成, 库内 {Store().opening_odds_count()}")


if __name__ == "__main__":
    main()
