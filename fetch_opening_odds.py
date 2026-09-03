"""抓 okooo 单场欧赔初盘/终盘(威廉希尔)做变盘小样试点。

数据源: POST /I/?method=ok.soccer.odds.GetProcess
  body: {match_id, betting_type_id:1=欧赔, provider_id:14=威廉希尔}
  返回 data 数组为赔率变化时间序列(最新在前), data[-1](m="初")=初盘, data[0]=临场/终盘。

用法:
  python fetch_opening_odds.py --limit 200          # 抓最近 200 场
  python fetch_opening_odds.py --start 2026-08-01   # 指定起始日期(可选)
"""
import argparse
import json
import random
import time

import requests

from store import Store

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"),
    "Referer": "https://www.okooo.com/soccer/match/",
    "X-Requested-With": "XMLHttpRequest",
}
GETPROCESS_URL = "https://www.okooo.com/I/?method=ok.soccer.odds.GetProcess"
PROVIDER_ID = 14      # 威廉希尔
BETTING_TYPE_ID = 1   # 欧赔


def fetch_process(session, match_id):
    """抓单场威廉希尔欧赔变化序列,返回 (open, close, n) 或 None(无数据)。"""
    r = session.post(
        GETPROCESS_URL,
        data={"match_id": match_id, "betting_type_id": BETTING_TYPE_ID,
              "provider_id": PROVIDER_ID},
        timeout=30)
    try:
        j = r.json()
    except ValueError:
        raise RuntimeError(f"WAF(HTTP {r.status_code})")
    if j.get("code") != 1 or not j.get("data"):
        return None
    data = j["data"]
    open_ = data[-1]["o"]
    close_ = data[0]["o"]
    return {"open": open_, "close": close_, "n": len(data)}


def main():
    ap = argparse.ArgumentParser(description="抓 okooo 单场欧赔初盘(威廉希尔)")
    ap.add_argument("--limit", type=int, default=200, help="最多抓多少场")
    ap.add_argument("--start", default=None, help="起始日期 YYYY-MM-DD(可选)")
    ap.add_argument("--sleep", type=float, default=2.5, help="请求间隔秒(加±20%%抖动)")
    ap.add_argument("--out", default="opening_odds_sample.json")
    args = ap.parse_args()

    store = Store()
    sql = ("SELECT match_id, date, home, away, win_bonus, draw_bonus, lose_bonus, result "
           "FROM same_odds_history WHERE win_bonus IS NOT NULL ")
    params = []
    if args.start:
        sql += "AND date >= ? "
        params.append(args.start)
    sql += "ORDER BY date DESC LIMIT ?"
    params.append(args.limit)
    rows = store.conn.execute(sql, params).fetchall()
    store.close()
    print(f"待抓 {len(rows)} 场")

    session = requests.Session()
    session.headers.update(HEADERS)

    results = []
    ok = 0
    for i, r in enumerate(rows, 1):
        mid = r["match_id"]
        rec = {"match_id": mid, "date": r["date"], "home": r["home"], "away": r["away"],
               "result": r["result"],
               "close_99avg": [r["win_bonus"], r["draw_bonus"], r["lose_bonus"]]}
        try:
            proc = fetch_process(session, mid)
            if proc:
                rec["open_wh"] = proc["open"]
                rec["close_wh"] = proc["close"]
                rec["n"] = proc["n"]
                ok += 1
            else:
                rec["error"] = "no_data"
        except RuntimeError as e:
            rec["error"] = str(e)
            time.sleep(60)   # WAF 冷却
        except requests.RequestException as e:
            rec["error"] = f"req:{e}"
        results.append(rec)
        status = "OK" if "open_wh" in rec else rec.get("error", "?")
        print(f"[{i}/{len(rows)}] {mid} {r['date']} {status}")
        time.sleep(args.sleep * random.uniform(0.8, 1.2))

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print(f"完成: {ok}/{len(rows)} 成功 -> {args.out}")


if __name__ == "__main__":
    main()
