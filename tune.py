"""参数网格搜索:融合权重 + 题材系数,按时间切分训练/验证,报告样本外指标。

默认:最后 --val-n 个赛季作验证,其余作训练;目标函数为验证前训练集的 logloss。
"""
import argparse

from store import Store
import config
import backtest
import metrics


def grid_weights():
    combos = []
    for elo in (0.20, 0.30, 0.40):
        for six in (0.15, 0.25, 0.35):
            for goal in (0.15, 0.25, 0.35):
                theme = round(1.0 - elo - six - goal, 4)
                if theme >= 0.05:
                    combos.append({"elo": elo, "six": six, "goal": goal, "theme": theme})
    return combos


def grid_theme():
    return [{"win_slope": w, "draw_slope": d}
            for w in (2.5, 3.5, 4.5) for d in (1.5, 2.0, 2.5)]


def main():
    ap = argparse.ArgumentParser(description="轨A 参数调优")
    ap.add_argument("--league", default="E0")
    ap.add_argument("--val-n", type=int, default=3)
    args = ap.parse_args()

    store = Store()
    seasons = sorted(s for (l, s) in store.league_seasons() if l == args.league)
    if len(seasons) <= args.val_n:
        print(f"赛季不足(共 {len(seasons)}),无法切分")
        return
    val_seasons = seasons[-args.val_n:]
    train_seasons = seasons[:-args.val_n]

    train_ctx = []
    for s in train_seasons:
        train_ctx.extend(backtest.build_contexts(store, args.league, s))
    val_ctx = []
    for s in val_seasons:
        val_ctx.extend(backtest.build_contexts(store, args.league, s))
    store.close()

    default_w = {"elo": 0.30, "six": 0.25, "goal": 0.25, "theme": 0.20}
    default_tp = {"win_slope": 3.5, "draw_slope": 2.0}

    print(f"联赛 {args.league}  训练 {len(train_seasons)} 季({train_seasons[0]}~{train_seasons[-1]})  "
          f"验证 {len(val_seasons)} 季({val_seasons[0]}~{val_seasons[-1]})")
    n_grid = len(grid_weights()) * len(grid_theme())
    print(f"网格规模 {n_grid} 组,开始搜索...")

    results = []
    for w in grid_weights():
        for tp in grid_theme():
            recs = backtest.evaluate_contexts(train_ctx, w, tp)
            ll = metrics.logloss(recs)
            results.append((ll, w, tp))

    results.sort(key=lambda x: x[0])
    best_ll, best_w, best_tp = results[0]

    train_default = backtest.evaluate_contexts(train_ctx, default_w, default_tp)
    val_default = backtest.evaluate_contexts(val_ctx, default_w, default_tp)
    val_best = backtest.evaluate_contexts(val_ctx, best_w, best_tp)

    print(f"\n默认参数  train LL {metrics.logloss(train_default):.4f} | val LL {metrics.logloss(val_default):.4f}")
    print(f"最优参数  train LL {best_ll:.4f} | val LL {metrics.logloss(val_best):.4f}")
    print(f"最优权重      {best_w}")
    print(f"最优题材系数  {best_tp}")

    print("\n训练 logloss 前 10:")
    for ll, w, tp in results[:10]:
        print(f"  {ll:.4f}  w={w}  tp={tp}")

    print("\n==== 验证集(样本外)对比 ====")
    backtest.report("默认参数", val_default)
    backtest.report("最优参数", val_best)
    backtest.report("赔率隐含(市场基线)", backtest.implied_records(val_default))


if __name__ == "__main__":
    main()
