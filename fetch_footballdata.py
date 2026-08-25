"""下载/解析 football-data.co.uk 历史 CSV,落库到 fixture 表(轨A 赔率+赛果)。

用法:
  python fetch_footballdata.py --leagues E0,D1,SP1 --seasons 2324,2223
  python fetch_footballdata.py                          # 默认全部联赛 x DEFAULT_SEASONS
"""
import argparse
import csv
import io

import requests

import config
from store import Store


def parse_date(dmy: str) -> str:
    """'11/08/2023' -> '2023-08-11'"""
    d, m, y = dmy.split("/")
    return f"{y}-{m}-{d}"


def parse_int(s):
    s = (s or "").strip()
    if not s:
        return None
    try:
        return int(s)
    except ValueError:
        return None


def parse_float(s):
    s = (s or "").strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def fetch_season(league: str, season: str, session: requests.Session):
    """下载并解析单个联赛单赛季,返回落库行列表(不存在返回 None)。"""
    url = f"{config.FOOTBALLDATA_BASE}/{season}/{league}.csv"
    resp = session.get(url, timeout=60)
    if resp.status_code == 404:
        print(f"  [跳过] 不存在 {url}")
        return None
    resp.raise_for_status()
    # football-data.co.uk 用 latin-1 编码(含 é 等重音字符)
    text = resp.content.decode("latin-1")
    reader = csv.DictReader(io.StringIO(text))
    rows = []
    for r in reader:
        if not r.get("HomeTeam"):
            continue
        rows.append({
            "league": league,
            "season": season,
            "date": parse_date(r["Date"]),
            "home": r["HomeTeam"].strip(),
            "away": r["AwayTeam"].strip(),
            "fthg": parse_int(r.get("FTHG")),
            "ftag": parse_int(r.get("FTAG")),
            "ftr": (r.get("FTR") or "").strip() or None,
            "b365h": parse_float(r.get("B365H")),
            "b365d": parse_float(r.get("B365D")),
            "b365a": parse_float(r.get("B365A")),
            "avgh": parse_float(r.get("AvgH")),
            "avgd": parse_float(r.get("AvgD")),
            "avga": parse_float(r.get("AvgA")),
        })
    return rows


def main():
    ap = argparse.ArgumentParser(description="下载 football-data.co.uk CSV 落库")
    ap.add_argument("--leagues", default=",".join(config.LEAGUES),
                    help="逗号分隔目录代码,默认全部")
    ap.add_argument("--seasons", default=",".join(config.DEFAULT_SEASONS),
                    help="逗号分隔赛季码,默认 2009-10 至 2024-25")
    args = ap.parse_args()

    leagues = [x.strip() for x in args.leagues.split(",") if x.strip()]
    seasons = [x.strip() for x in args.seasons.split(",") if x.strip()]

    store = Store()
    session = requests.Session()
    session.headers["User-Agent"] = "ft-wealth-backtest/0.1"
    total = 0
    try:
        for league in leagues:
            for season in seasons:
                rows = fetch_season(league, season, session)
                if rows is None:
                    continue
                store.upsert_fixtures(rows)
                total += len(rows)
                print(f"  {league} {season}: {len(rows)} 场")
    finally:
        store.close()
    print(f"落库完成,本批共 {total} 场;库内 fixture 总数 {Store().count_fixtures()}")


if __name__ == "__main__":
    main()
