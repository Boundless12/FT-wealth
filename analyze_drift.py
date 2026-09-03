"""变盘(初→终)特征小样分析:测威廉希尔初盘→终盘漂移是否有预测信号。

数据: fetch_opening_odds.py 产出的 JSON(open_wh 初盘 / close_wh 终盘)。
结论验证「实盘=陷阱 / 韬盘=看好」假说及其反面(聪明钱追实盘)。
"""
import json
import sys

SIDES = ("h", "d", "a")           # h=主胜 d=平 a=客胜
KEY_BY_RESULT = {"W": "h", "D": "d", "L": "a"}


def implied(odds):
    s = sum(1.0 / odds[k] for k in SIDES)
    return {k: (1.0 / odds[k]) / s for k in SIDES}


def roi(recs, side_fn):
    """flat 押 side_fn(rec) 选择的边(用 close 赔率结算),返回 (ROI, n)。"""
    pnl, n = 0.0, 0
    for r in recs:
        k = side_fn(r)
        won = KEY_BY_RESULT[r["result"]] == k
        pnl += (r["close"][k] - 1.0) if won else -1.0
        n += 1
    return pnl / n, n


def main(path):
    data = json.load(open(path, encoding="utf-8"))
    recs = []
    for r in data:
        if "open_wh" not in r:
            continue
        r["open"] = {k: float(r["open_wh"][k]) for k in SIDES}
        r["close"] = {k: float(r["close_wh"][k]) for k in SIDES}
        r["drift"] = {k: r["close"][k] - r["open"][k] for k in SIDES}
        r["close_imp"] = implied(r["close"])
        r["open_imp"] = implied(r["open"])
        recs.append(r)
    print(f"可用样本: {len(recs)}")

    if not recs:
        return

    fav = lambda r: min(SIDES, key=lambda k: r["close"][k])
    steam = lambda r: min(SIDES, key=lambda k: r["drift"][k])   # 赔率跌最多(实盘)
    drift_out = lambda r: max(SIDES, key=lambda k: r["drift"][k])  # 赔率涨最多(韬盘)

    print("\n== 押单边 ROI(用威廉希尔 close 结算) ==")
    for name, fn in [("最热门(低赔)", fav), ("实盘(赔率跌最多)", steam),
                     ("韬盘(赔率涨最多)", drift_out)]:
        r, n = roi(recs, fn)
        print(f"  押{name}: ROI {r:+.2%}  (n={n})")

    # 方向信号: 实盘 vs 韬盘 边的命中率 vs 其 close 隐含
    print("\n== 漂移方向 vs 实际命中率(对比 close 隐含概率) ==")
    for name, fn in [("实盘边", steam), ("韬盘边", drift_out)]:
        hits = sum(1 for r in recs if KEY_BY_RESULT[r["result"]] == fn(r))
        avg_imp = sum(r["close_imp"][fn(r)] for r in recs) / len(recs)
        print(f"  {name}: 命中 {hits}/{len(recs)} = {hits/len(recs):.2%}  "
              f"| close隐含均值 {avg_imp:.2%}  | 差 {hits/len(recs)-avg_imp:+.2%}")

    # 漂移幅度分桶: 漂移越大是否越有信号(看「实盘边」命中)
    print("\n== 按最大漂移幅度分桶(实盘边命中率) ==")
    buckets = {}
    for r in recs:
        mag = max(abs(v) for v in r["drift"].values())
        b = ">0.20" if mag > 0.20 else (">0.10" if mag > 0.10 else "<=0.10")
        buckets.setdefault(b, [0, 0, 0.0])
        buckets[b][0] += 1
        if KEY_BY_RESULT[r["result"]] == steam(r):
            buckets[b][1] += 1
        buckets[b][2] += r["close_imp"][steam(r)]
    for b in [">0.20", ">0.10", "<=0.10"]:
        if b in buckets:
            n, hit, imp_sum = buckets[b]
            print(f"  幅度{b}: n={n} 实盘边命中 {hit/n:.2%} vs 隐含均值 {imp_sum/n:.2%} "
                  f"(差 {hit/n-imp_sum/n:+.2%})")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "opening_odds_sample.json")
