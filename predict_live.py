"""实盘前向测试:竞彩实时场次 + 自建 okooo 基本面 → 模型预测 → 落库。

用法:
  python predict_live.py

流程:抓竞彩当前可售场次(中文联赛/队名) → 从 same_odds_history 重建各联赛基本面
(TeamState/交锋/上季积分) → 调 calc_match_total_prob 输出融合概率与价值分析 →
写入 prediction 表。基本面来源为自建 okooo 库,覆盖全部 69 联赛,不再依赖
football-data.org 与 name_map 中英映射。
"""
from datetime import datetime

import football_prob as fp
import backtest
import fetch_sporttery
import name_alias
import okooo_fundamentals
from store import Store


def main():
    jc_matches = fetch_sporttery.parse(fetch_sporttery.fetch("had"))
    if not jc_matches:
        print("当前无竞彩场次")
        return

    store = Store()
    fundamentals = {}
    pred_rows = []
    empty_leagues = set()

    for m in jc_matches:
        league = m["league"]                       # sporttery 名(显示/落库)
        home, away = m["home"], m["away"]
        l_ok = name_alias.resolve_league(league)   # okooo 名(查库)
        h_ok = name_alias.resolve_team(league, home)
        a_ok = name_alias.resolve_team(league, away)

        if l_ok not in fundamentals:
            fundamentals[l_ok] = okooo_fundamentals.fundamentals_for(store, l_ok)
        fh = fundamentals[l_ok]
        if not fh["state"]:
            empty_leagues.add(league)

        hs = fh["state"].get(h_ok, backtest.TeamState())
        as_ = fh["state"].get(a_ok, backtest.TeamState())
        hist_diff = fh["prior_pts"].get(h_ok, 0) - fh["prior_pts"].get(a_ok, 0)
        h2h_hist = fh["h2h"].get(frozenset((h_ok, a_ok)), [])

        home_data = backtest.make_team_data(h_ok, hs, hist_diff)
        away_data = backtest.make_team_data(a_ok, as_, 0.0)
        theme = backtest.build_theme(h_ok, a_ok, hs, as_, h2h_hist, fh["state"])

        odds = fp.MatchOdds(m["win_bonus"], m["draw_bonus"], m["lose_bonus"])
        report = fp.calc_match_total_prob(
            home_data, away_data, theme, odds, l_ok, db=store)
        fusion = report["fusion_fundamental_prob"]
        implied = report["odds_analysis"]
        value = report["value_analysis"]

        pred_rows.append({
            "match_id": m["match_id"],
            "date": m["date"],
            "league": league,
            "home": home, "away": away,
            "home_en": h_ok, "away_en": a_ok,  # okooo 名,供未来 result 回填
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

        print(f"\n[{league}] {home} vs {away}  ({m['date']})")
        print(f"  基本面融合: 主{fusion['win']}% 平{fusion['draw']}% 客{fusion['lose']}%")
        print(f"  竞彩隐含  : 主{implied['win']}% 平{implied['draw']}% 客{implied['lose']}%  "
              f"返还率{implied['return_rate']}%")
        print(f"  价值差    : 主{value['value_win']:+} 平{value['value_draw']:+} 客{value['value_lose']:+} (百分点)")

    if pred_rows:
        store.upsert_prediction(pred_rows)
    store.close()

    print(f"\n== 汇总 ==  预测 {len(pred_rows)} 场,已写入 prediction 表")
    if empty_leagues:
        print(f"无历史数据联赛 {len(empty_leagues)} 个:", sorted(empty_leagues))


if __name__ == "__main__":
    main()
