"""前向测试结果回填:从自建 okooo 库(same_odds_history)回填 prediction.result,
并复用 metrics 输出前向命中率/Brier/价值注 ROI。

匹配键:(比赛日, okooo 联赛名, okooo 主队名, okooo 客队名)。
predict_live_deprecated 落库时用 sporttery 中文名显示,这里先经 name_alias 映射回 okooo 名,
再与 same_odds_history 对齐,不依赖 football-data.org 与 name_map。

用法:
  python track.py
"""
import name_alias
from store import Store
import metrics


def main():
    store = Store()
    preds = store.list_predictions()
    if not preds:
        print("无预测记录,先跑 predict_live_deprecated.py(已废弃,见 follow_market.py)")
        store.close()
        return

    # 建赛果索引:(date, okooo联赛名, okooo主队名, okooo客队名) -> result(W/D/L)
    leagues = {name_alias.resolve_league(p["league"]) for p in preds}
    results = {}
    for l_ok in leagues:
        for r in store.result_rows(l_ok):
            results[(r["date"], l_ok, r["home"], r["away"])] = r["result"]

    n_filled = 0
    for p in preds:
        l_ok = name_alias.resolve_league(p["league"])
        h_ok = name_alias.resolve_team(p["league"], p["home"])
        a_ok = name_alias.resolve_team(p["league"], p["away"])
        ftr = results.get((p["date"], l_ok, h_ok, a_ok))
        if ftr:
            store.backfill_result(p["match_id"], ftr)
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

    print(f"回填赛果 {n_filled} 场;累计 {len(records)} 场有结果,{len(preds) - len(records)} 场待开赛/未命中")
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
