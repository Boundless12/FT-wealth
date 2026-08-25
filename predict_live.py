"""实盘前向测试:竞彩实时场次 + football-data.org 基本面 → 模型预测 → 落库。

用法:
  python predict_live.py

流程:抓竞彩当前可售场次 → 解析每场两队归属联赛与英文名(联赛名优先,杯赛按队名
全局反查) → 拉 football-data.org 各联赛当前+上赛季赛果重建基本面 → 调
calc_match_total_prob 输出融合概率与价值分析 → 写入 prediction 表。
"""
import time
from collections import defaultdict
from datetime import datetime

import requests

import football_prob as fp
import backtest
import fetch_sporttery
import fetch_football_data
import name_map
from store import Store


def current_season_year() -> int:
    now = datetime.now()
    return now.year if now.month >= 7 else now.year - 1


def fetch_league_matches(code: str, season: int, session: requests.Session) -> list:
    payload = fetch_football_data.fetch_matches(code, season, session)
    return fetch_football_data.parse_matches(payload, code)


def build_state_from_rows(rows: list):
    """从已完赛赛果重建各队状态(state)与交锋历史(h2h)。"""
    state = {}
    h2h = defaultdict(list)
    for r in sorted(rows, key=lambda x: (x["date"], x["home"])):
        if r["ftr"] is None or r["fthg"] is None:
            continue  # 未开赛/延期
        home, away = r["home"], r["away"]
        hs = state.setdefault(home, backtest.TeamState())
        as_ = state.setdefault(away, backtest.TeamState())
        hs.update(r["fthg"], r["ftag"], True)
        as_.update(r["fthg"], r["ftag"], False)
        h2h[frozenset((home, away))].append((home, away, r["ftr"]))
    return state, h2h


def season_points_from_rows(rows: list) -> dict:
    pts = defaultdict(int)
    for r in rows:
        if r["ftr"] == "H":
            pts[r["home"]] += 3
        elif r["ftr"] == "D":
            pts[r["home"]] += 1
            pts[r["away"]] += 1
        elif r["ftr"] == "A":
            pts[r["away"]] += 3
    return dict(pts)


def resolve_teams(league_zh, home_zh, away_zh):
    """解析一场的两队 -> (home_league, home_en, away_league, away_en) 或 None。

    联赛名可识别时按联赛名解析;否则(杯赛)按队名跨联赛全局反查各队归属联赛。
    """
    code = name_map.league_code(league_zh)
    if code:
        home_en = name_map.lookup_en(league_zh, home_zh)
        away_en = name_map.lookup_en(league_zh, away_zh)
        if home_en and away_en:
            return (code, home_en, code, away_en)
        return None
    h = name_map.lookup_team(home_zh)
    a = name_map.lookup_team(away_zh)
    if h and a:
        return (h[0], h[1], a[0], a[1])
    return None


def main():
    jc_matches = fetch_sporttery.parse(fetch_sporttery.fetch("had"))
    if not jc_matches:
        print("当前无竞彩场次")
        return

    resolved = []
    unmatched = []
    uncovered = []
    for m in jc_matches:
        r = resolve_teams(m["league"], m["home"], m["away"])
        if r:
            resolved.append((m, r))
        elif name_map.league_code(m["league"]):
            unmatched.append(m)
        else:
            uncovered.append(m)

    needed_codes = set()
    for _, (hl, he, al, ae) in resolved:
        needed_codes.add(hl)
        needed_codes.add(al)

    season = current_season_year()
    session = requests.Session()
    fundamentals = {}
    try:
        for code in sorted(needed_codes):
            cur_rows = fetch_league_matches(code, season, session)
            time.sleep(0.6)
            prior_rows = fetch_league_matches(code, season - 1, session)
            time.sleep(0.6)
            state, h2h = build_state_from_rows(cur_rows)
            fundamentals[code] = {
                "state": state, "h2h": h2h,
                "prior_pts": season_points_from_rows(prior_rows),
            }
    finally:
        session.close()

    store = Store()
    pred_rows = []

    for m, (hl, he, al, ae) in resolved:
        fh = fundamentals[hl]
        fa = fundamentals[al]
        hs = fh["state"].get(he, backtest.TeamState())
        as_ = fa["state"].get(ae, backtest.TeamState())

        same_league = (hl == al)
        if same_league:
            hist_diff = fh["prior_pts"].get(he, 0) - fh["prior_pts"].get(ae, 0)
            h2h_hist = fh["h2h"][frozenset((he, ae))]
            away_state = None
        else:
            hist_diff = 0.0
            h2h_hist = []
            away_state = fa["state"]

        home_data = backtest.make_team_data(he, hs, hist_diff)
        away_data = backtest.make_team_data(ae, as_, 0.0)
        theme = backtest.build_theme(he, ae, hs, as_, h2h_hist, fh["state"], away_state)

        odds = fp.MatchOdds(m["win_bonus"], m["draw_bonus"], m["lose_bonus"])
        report = fp.calc_match_total_prob(
            home_data, away_data, theme, odds, m["league"], db=None)
        fusion = report["fusion_fundamental_prob"]
        implied = report["odds_analysis"]
        value = report["value_analysis"]

        pred_rows.append({
            "match_id": m["match_id"],
            "date": m["date"],
            "league": m["league"],
            "home": m["home"], "away": m["away"],
            "home_en": he, "away_en": ae,
            "pred_win": fusion["win"] / 100,
            "pred_draw": fusion["draw"] / 100,
            "pred_lose": fusion["lose"] / 100,
            "impl_win": implied["win"] / 100,
            "impl_draw": implied["draw"] / 100,
            "impl_lose": implied["lose"] / 100,
            "win_bonus": m["win_bonus"],
            "draw_bonus": m["draw_bonus"],
            "lose_bonus": m["lose_bonus"],
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "result": None,
        })

        tag = "" if same_league else f" [跨联赛 {hl} vs {al}]"
        print(f"\n[{m['league']}]{tag} {m['home']} vs {m['away']}  ({m['date']})")
        print(f"  基本面融合: 主{fusion['win']}% 平{fusion['draw']}% 客{fusion['lose']}%")
        print(f"  竞彩隐含  : 主{implied['win']}% 平{implied['draw']}% 客{implied['lose']}%  "
              f"返还率{implied['return_rate']}%")
        print(f"  价值差    : 主{value['value_win']:+} 平{value['value_draw']:+} 客{value['value_lose']:+} (百分点)")

    if pred_rows:
        store.upsert_prediction(pred_rows)
    store.close()

    print(f"\n== 汇总 ==  预测 {len(pred_rows)} 场,已写入 prediction 表")
    if uncovered:
        print(f"未覆盖 {len(uncovered)} 场:", sorted({m['league'] for m in uncovered}))
    if unmatched:
        print(f"未匹配队名 {len(unmatched)} 场:")
        for m in unmatched:
            print(f"  [{m['league']}] {m['home']} vs {m['away']}")


if __name__ == "__main__":
    main()
