"""调 sporttery 官方竞彩接口 → 竞彩赛程 + 胜平负奖金,落库 jingcai_match。

说明:getMatchCalculatorV1.qry 仅返回当前/即将开售的场次(实时投注),用于实盘。
历史赛果接口 getMatchResultV1.qry 需另行处理(官方 WAF 可能拦截,见 README/计划)。

用法:
  python fetch_sporttery.py                # 抓当前全部场次
  python fetch_sporttery.py --date 2026-08-25
"""
import argparse

import requests

import config
from store import Store

URL = "https://webapi.sporttery.cn/gateway/jc/football/getMatchCalculatorV1.qry"
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"),
    "Referer": "https://m.sporttery.cn/",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Accept": "application/json",
}


def fetch(pool_codes: str = "had", date: str = None) -> dict:
    params = {"poolCode": pool_codes, "channel": "c"}
    if date:
        params["matchBeginDate"] = date
        params["matchEndDate"] = date
    resp = requests.get(URL, params=params, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    return resp.json()


def parse(payload: dict) -> list:
    """从 matchInfoList 提取每场的竞彩胜平负奖金与中文队名。"""
    rows = []
    for group in (payload.get("value") or {}).get("matchInfoList") or []:
        for item in group.get("subMatchList") or []:
            had = item.get("had") or {}
            h, d, a = had.get("h"), had.get("d"), had.get("a")
            if not (h and d and a):
                continue
            rows.append({
                "match_id": str(item.get("matchId")),
                "date": item.get("matchDate"),
                "league": item.get("leagueAbbName") or item.get("leagueAllName"),
                "home": item.get("homeTeamAllName") or item.get("homeTeamAbbName"),
                "away": item.get("awayTeamAllName") or item.get("awayTeamAbbName"),
                "win_bonus": float(h),
                "draw_bonus": float(d),
                "lose_bonus": float(a),
                "result": None,  # 实时接口无赛果;历史赛果需 getMatchResultV1
            })
    return rows


def main():
    ap = argparse.ArgumentParser(description="抓取竞彩实时赛程+奖金")
    ap.add_argument("--date", default=None, help="业务日期 YYYY-MM-DD")
    ap.add_argument("--pools", default="had", help="玩法池,如 had,hhad")
    args = ap.parse_args()

    payload = fetch(args.pools, args.date)
    rows = parse(payload)
    if not rows:
        print("无竞彩场次")
        return

    store = Store()
    store.upsert_jingcai(rows)
    store.close()
    for r in rows:
        print(f"  {r['date']} {r['league']} {r['home']} vs {r['away']} "
              f"奖金 {r['win_bonus']}/{r['draw_bonus']}/{r['lose_bonus']}")
    print(f"落库 {len(rows)} 场竞彩")


if __name__ == "__main__":
    main()
