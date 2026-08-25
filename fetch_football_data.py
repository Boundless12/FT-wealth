"""调 football-data.org API → 积分榜 + 历史赛果(比分),落库 fixture(轨B 基本面)。

token 从环境变量 FOOTBALL_DATA_TOKEN 读取;免费版限流 10 次/分钟。
写入的 fixture 行:league=赛事代码(如 PL),season=起年(如 2023),赔率字段留空。

用法:
  python fetch_football_data.py --competition PL --seasons 2023,2024
"""
import argparse
import time

import requests

import config
from store import Store

BASE = "https://api.football-data.org/v4"


def headers():
    return {"X-Auth-Token": config.get_football_data_token()}


def fetch_matches(comp: str, season: int, session: requests.Session) -> dict:
    url = f"{BASE}/competitions/{comp}/matches"
    resp = session.get(url, params={"season": season}, headers=headers(), timeout=60)
    if resp.status_code == 429:
        raise RuntimeError("触发限流(免费版 10 次/分钟),请稍后重试")
    resp.raise_for_status()
    return resp.json()


def fetch_standings(comp: str, season: int, session: requests.Session) -> dict:
    url = f"{BASE}/competitions/{comp}/standings"
    resp = session.get(url, params={"season": season}, headers=headers(), timeout=60)
    resp.raise_for_status()
    return resp.json()


def parse_matches(payload: dict, comp: str) -> list:
    rows = []
    for m in payload.get("matches") or []:
        score = (m.get("score") or {}).get("fullTime") or {}
        hg, ag = score.get("home"), score.get("away")
        winner = (m.get("score") or {}).get("winner")
        ftr = {"HOME_TEAM": "H", "AWAY_TEAM": "A", "DRAW": "D"}.get(winner)
        season_year = ((m.get("season") or {}).get("startDate") or "")[:4]
        rows.append({
            "league": comp,
            "season": season_year,
            "date": (m.get("utcDate") or "")[:10],
            "home": m["homeTeam"]["name"],
            "away": m["awayTeam"]["name"],
            "fthg": hg,
            "ftag": ag,
            "ftr": ftr,
            "b365h": None, "b365d": None, "b365a": None,
            "avgh": None, "avgd": None, "avga": None,
        })
    return rows


def main():
    ap = argparse.ArgumentParser(description="抓取 football-data.org 基本面")
    ap.add_argument("--competition", default="PL", help="赛事代码,如 PL/BL1/PD/SA/FL1")
    ap.add_argument("--seasons", default="2023,2024", help="逗号分隔起年")
    args = ap.parse_args()

    comp = args.competition
    seasons = [int(s) for s in args.seasons.split(",") if s.strip()]

    session = requests.Session()
    store = Store()
    total = 0
    try:
        for season in seasons:
            payload = fetch_matches(comp, season, session)
            rows = parse_matches(payload, comp)
            store.upsert_fixtures(rows)
            total += len(rows)
            print(f"  {comp} {season}: {len(rows)} 场")
            time.sleep(0.5)
    finally:
        session.close()
        store.close()
    print(f"落库 {total} 场基本面赛果")


if __name__ == "__main__":
    main()
