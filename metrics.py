"""回测指标:Brier / logloss / 命中率 / 校准 / 价值投注 ROI。

records 每项结构(由 backtest.py 产出):
  result : "H"/"D"/"A" 真实赛果
  pred   : {"win","draw","lose"} 概率 0~1
  implied: {"win","draw","lose"} 赔率去水后隐含概率 0~1
  odds   : {"win","draw","lose"} 十进制赔率(可 None)
"""
import math

KEYS = ("win", "draw", "lose")
KEY_BY_RESULT = {"H": "win", "D": "draw", "A": "lose"}


def brier(records):
    """多分类 Brier:mean over matches of sum_k (p_k - y_k)^2,范围 0~2。"""
    if not records:
        return 0.0
    tot = 0.0
    for r in records:
        for k in KEYS:
            t = 1.0 if KEY_BY_RESULT[r["result"]] == k else 0.0
            tot += (r["pred"][k] - t) ** 2
    return tot / len(records)


def logloss(records):
    if not records:
        return 0.0
    tot = 0.0
    for r in records:
        for k in KEYS:
            t = 1.0 if KEY_BY_RESULT[r["result"]] == k else 0.0
            p = max(1e-15, min(1 - 1e-15, r["pred"][k]))
            tot += t * math.log(p)
    return -tot / len(records)


def accuracy(records):
    if not records:
        return 0.0
    hit = sum(
        1 for r in records
        if max(KEYS, key=lambda k: r["pred"][k]) == KEY_BY_RESULT[r["result"]]
    )
    return hit / len(records)


def calibration(records, n_bins=10):
    """按预测概率分桶,输出每桶 (平均预测概率, 实际频率, 样本数)。"""
    pairs = []
    for r in records:
        for k in KEYS:
            t = 1.0 if KEY_BY_RESULT[r["result"]] == k else 0.0
            pairs.append((r["pred"][k], t))
    pairs.sort(key=lambda x: x[0])
    bins = [[] for _ in range(n_bins)]
    per = max(1, len(pairs) // n_bins)
    for i, (p, t) in enumerate(pairs):
        b = min(i // per, n_bins - 1)
        bins[b].append((p, t))
    out = []
    for b in bins:
        if not b:
            continue
        avg_p = sum(x[0] for x in b) / len(b)
        avg_t = sum(x[1] for x in b) / len(b)
        out.append((round(avg_p, 3), round(avg_t, 3), len(b)))
    return out


def value_bets(records, threshold=0.0, favorite_only=False):
    """返回 (record, key) 列表:pred - implied > threshold 的价值注。

    favorite_only=True 时只保留「押市场热门方向」(最低赔/最高隐含)的注,
    剔除押冷门方向的注(思路3:冷门价值注 ROI 显著更差)。
    """
    bets = []
    for r in records:
        favk = None
        if favorite_only:
            favk = min(KEYS, key=lambda k: r["odds"].get(k, 1e9))
        for k in KEYS:
            if r["odds"].get(k) is None:
                continue
            if favorite_only and k != favk:
                continue
            if r["pred"][k] - r["implied"][k] > threshold:
                bets.append((r, k))
    return bets


def value_roi(records, threshold=0.0, favorite_only=False):
    """价值投注 ROI:每注 1 单位,命中赚 odds-1,未中亏 1。"""
    bets = value_bets(records, threshold, favorite_only)
    if not bets:
        return None
    pnl = 0.0
    for r, k in bets:
        won = KEY_BY_RESULT[r["result"]] == k
        pnl += (r["odds"][k] - 1.0) if won else -1.0
    return pnl / len(bets)
