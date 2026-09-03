"""变盘(初→终)信号分析:从 opening_odds 表读,含显著性检验。

验证「实盘=陷阱/韬盘=看好」假说 vs 「聪明钱追实盘」。
"""
import math

from store import Store

SIDES = ("h", "d", "a")
KEY_BY_RESULT = {"W": "h", "D": "d", "L": "a"}


def implied(odds):
    s = sum(1.0 / odds[k] for k in SIDES)
    return {k: (1.0 / odds[k]) / s for k in SIDES}


def z_score(hits, n, p):
    """二项检验 z 值:hits 命中数 vs 期望 n*p。"""
    if n == 0 or p <= 0 or p >= 1:
        return 0.0
    return (hits - n * p) / math.sqrt(n * p * (1 - p))


def roi(recs, side_fn):
    pnl = 0.0
    for r in recs:
        k = side_fn(r)
        won = KEY_BY_RESULT[r["res"]] == k
        pnl += (r["close"][k] - 1.0) if won else -1.0
    return pnl / len(recs)


def hit_rate(recs, side_fn):
    return sum(1 for r in recs if KEY_BY_RESULT[r["res"]] == side_fn(r)) / len(recs)


def main():
    store = Store()
    rows = store.conn.execute(
        "SELECT o.open_h, o.open_d, o.open_a, o.close_h, o.close_d, o.close_a, s.result "
        "FROM opening_odds o JOIN same_odds_history s ON o.match_id = s.match_id "
        "WHERE s.result IS NOT NULL AND o.open_h IS NOT NULL").fetchall()
    store.close()

    recs = []
    for r in rows:
        open_ = {"h": r["open_h"], "d": r["open_d"], "a": r["open_a"]}
        close_ = {"h": r["close_h"], "d": r["close_d"], "a": r["close_a"]}
        drift = {k: close_[k] - open_[k] for k in SIDES}
        recs.append({"open": open_, "close": close_, "drift": drift,
                     "close_imp": implied(close_), "res": r["result"]})
    n = len(recs)
    print(f"可用样本: {n}")

    if not recs:
        return

    steam = lambda r: min(SIDES, key=lambda k: r["drift"][k])   # 赔率跌最多(实盘)
    drift_out = lambda r: max(SIDES, key=lambda k: r["drift"][k])  # 赔率涨最多(韬盘)
    fav = lambda r: min(SIDES, key=lambda k: r["close"][k])     # 最热门

    print("\n== 押单边 ROI(威廉希尔 close 结算) ==")
    for name, fn in [("最热门", fav), ("实盘边(跌最多)", steam), ("韬盘边(涨最多)", drift_out)]:
        print(f"  {name}: ROI {roi(recs, fn):+.2%}")

    print("\n== 方向信号 vs close 隐含(带显著性) ==")
    for name, fn in [("实盘边", steam), ("韬盘边", drift_out)]:
        hits = sum(1 for r in recs if KEY_BY_RESULT[r["res"]] == fn(r))
        avg_imp = sum(r["close_imp"][fn(r)] for r in recs) / n
        hr = hits / n
        z = z_score(hits, n, avg_imp)
        print(f"  {name}: 命中 {hr:.2%} vs 隐含 {avg_imp:.2%} (差 {hr-avg_imp:+.2%}) | z={z:+.2f}")

    # 按漂移幅度分桶(实盘边)
    print("\n== 实盘边 按最大漂移幅度分桶 ==")
    buckets = {}
    for r in recs:
        mag = max(abs(v) for v in r["drift"].values())
        b = ">0.20" if mag > 0.20 else ("0.10~0.20" if mag > 0.10 else "<=0.10")
        buckets.setdefault(b, [0, 0, 0.0])
        buckets[b][0] += 1
        if KEY_BY_RESULT[r["res"]] == steam(r):
            buckets[b][1] += 1
        buckets[b][2] += r["close_imp"][steam(r)]
    for b in [">0.20", "0.10~0.20", "<=0.10"]:
        if b in buckets:
            cnt, hits, imp_sum = buckets[b]
            hr = hits / cnt
            avg_imp = imp_sum / cnt
            z = z_score(hits, cnt, avg_imp)
            print(f"  幅度{b}: n={cnt} 命中 {hr:.2%} vs 隐含 {avg_imp:.2%} (差 {hr-avg_imp:+.2%}) | z={z:+.2f}")


if __name__ == "__main__":
    main()
