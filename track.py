"""前向测试结果回填:从 football-data.org 拉已完赛赛果,回填 prediction.result,
并复用 metrics 输出前向命中率/Brier/价值注 ROI。

用法:
  python track.py
"""
from datetime import datetime

import requests

import name_map
import fetch_football_data
from store import Store
import metrics


def current_season_year() -> int:
    now = datetime.now()
    return now.year if now.month >= 7 else now.year - 1


def fetch_league_matches(code: str, season: int, session: requests.Session) -> list:
    payload = fetch_football_data.fetch_matches(code, season, session)
    return fetch_football_data.parse_matches(payload, code)


def main():
    store = Store()
    preds = store.list_predictions()
    if not preds:
        print("无预测记录,先跑 predict_live.py")
        store.close()
        return

    codes = {name_map.league_code(p["league"]) for p in preds}
    codes.discard(None)

    season = current_season_year()
    session = requests.Session()
    results = {}  # (home_en, away_en, date) -> ftr H/D/A
    try:
        for code in sorted(codes):
            for r in fetch_league_matches(code, season, session):
                if r["ftr"]:
                    results[(r["home"], r["away"], r["date"])] = r["ftr"]
    finally:
        session.close()

    n_filled = 0
    for p in preds:
        ftr = results.get((p["home_en"], p["away_en"], p["date"]))
        if ftr:
            store.backfill_result(p["match_id"], {"H": "W", "D": "D", "A": "L"}[ftr])
            n_filled += 1

    preds = store.list_predictions()
    records = []
    for p in preds:
        if p["result"] is None:
            continue
        records.append({
            "date": p["date"], "home": p["home"], "away": p["away"],
            "pred": {"win": p["pred_win"], "draw": p["pred_draw"], "lose": p["pred_lose"]},
            "implied": {"win": p["impl_win"], "draw": p["impl_draw"], "lose": p["impl_lose"]},
            "odds": {"win": p["win_bonus"], "draw": p["draw_bonus"], "lose": p["lose_bonus"]},
            "result": {"W": "H", "D": "D", "L": "A"}[p["result"]],
        })

    print(f"回填赛果 {n_filled} 场;累计 {len(records)} 场有结果,{len(preds) - len(records)} 场待开赛")
    if records:
        print(f"前向命中率: {metrics.accuracy(records):.2%}")
        print(f"前向 Brier : {metrics.brier(records):.4f}")
        roi = metrics.value_roi(records, 0.0)
        if roi is not None:
            print(f"前向价值注ROI: {roi:.2%} ({len(metrics.value_bets(records, 0.0))} 注)")
        else:
            print("前向价值注ROI: 无")
    store.close()


if __name__ == "__main__":
    main()
