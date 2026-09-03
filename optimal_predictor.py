"""构建最优预测器: 市场隐含 + 热门倾斜 + 排名差, 量 Brier 极限。

时间切分(无前视): 训练 year<=2024, 测试 year>=2025。
模型:
  A. 热门倾斜: p_final ∝ p_market^α  (α>1 强化热门)
  B. 倾斜+排名: log-odds = α*log(p) + β*rank_diff (主队 rank 强则升主胜降客胜)
"""
import math
import sqlite3

import config

SIDES = ("h", "d", "a")
YMAP = {"W": 0, "D": 1, "L": 2}


def parse_rank(x):
    if x is None:
        return None
    s = str(x).strip().strip("[]")
    try:
        return int(s)
    except ValueError:
        return None


def load():
    conn = sqlite3.connect(str(config.DB_PATH))
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT year, home_rank, away_rank, wh_ch, wh_cd, wh_ca, result "
        "FROM purchased_odds WHERE wh_ch IS NOT NULL AND result IS NOT NULL").fetchall()
    conn.close()
    data = []
    for r in rows:
        hr, ar = parse_rank(r["home_rank"]), parse_rank(r["away_rank"])
        if hr is None or ar is None:
            continue
        oh, od, oa = r["wh_ch"], r["wh_cd"], r["wh_ca"]
        s = 1 / oh + 1 / od + 1 / oa
        p = (1 / oh / s, 1 / od / s, 1 / oa / s)   # 去水隐含 (h,d,a)
        data.append({"year": r["year"], "rd": hr - ar, "p": p, "y": YMAP[r["result"]]})
    return data


def brier(ds, pred_fn):
    tot = 0.0
    for d in ds:
        p = pred_fn(d)
        for k in range(3):
            t = 1.0 if d["y"] == k else 0.0
            tot += (p[k] - t) ** 2
    return tot / len(ds)


def softmax(l):
    e = [math.exp(x) for x in l]
    s = sum(e)
    return [x / s for x in e]


def main():
    data = load()
    train = [d for d in data if d["year"] <= 2024]
    test = [d for d in data if d["year"] >= 2025]
    print(f"样本: train {len(train)}  test {len(test)}")
    print(f"均匀基线 Brier: {2/3:.4f}")

    def pred_market(d):
        return d["p"]
    print(f"市场隐含(威廉希尔终盘去水) Brier: train {brier(train, pred_market):.4f}  "
          f"test {brier(test, pred_market):.4f}")

    # 模型A: 热门倾斜 α
    def tilt(alpha):
        def f(d):
            p = [x ** alpha for x in d["p"]]
            s = sum(p)
            return [x / s for x in p]
        return f
    best_a, best_b = 1.0, 1e9
    for alpha in [0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5]:
        b = brier(train, tilt(alpha))
        if b < best_b:
            best_b, best_a = b, alpha
    print(f"A 热门倾斜: 最优α={best_a}  train Brier {best_b:.4f}  "
          f"test Brier {brier(test, tilt(best_a)):.4f}")

    # 模型B: 倾斜 + 排名
    def full(alpha, beta):
        def f(d):
            lp = [math.log(x) for x in d["p"]]
            lh = alpha * lp[0] - beta * d["rd"]
            ld = alpha * lp[1]
            la = alpha * lp[2] + beta * d["rd"]
            return softmax([lh, ld, la])
        return f
    best_p, best_b = (1.0, 0.0), 1e9
    for alpha in [0.8, 0.9, 1.0, 1.1, 1.2, 1.3]:
        for beta in [0.0, 0.005, 0.01, 0.02, 0.03, 0.05, 0.08]:
            b = brier(train, full(alpha, beta))
            if b < best_b:
                best_b, best_p = b, (alpha, beta)
    print(f"B 倾斜+排名: 最优α={best_p[0]} β={best_p[1]}  train Brier {best_b:.4f}  "
          f"test Brier {brier(test, full(*best_p)):.4f}")


if __name__ == "__main__":
    main()
