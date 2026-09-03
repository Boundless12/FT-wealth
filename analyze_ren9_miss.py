"""任9回测未命中场次的初盘/终盘变盘分析。

从 ren9_match 提取被挑中但未命中的场次(picked=1 & hit=0)，join回本地竞彩xlsx
拿到威廉希尔/立博/皇冠的初盘+终盘，比较「被挑方向」的初→终概率漂移，
检验韬盘/足球财富理论能否解释这些未命中场次。
"""
import datetime
import sqlite3
import sys
from collections import Counter, defaultdict

import pandas as pd

import config
from backtest_ren9 import XLSX, de_margin, resolve_team

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# xlsx 列: 威廉希尔初28-30/终31-33, 立博初34-36/终37-39, 皇冠初52-54/终55-57
COLS = [1, 6, 9, 10,
        28, 29, 30, 31, 32, 33,
        34, 35, 36, 37, 38, 39,
        52, 53, 54, 55, 56, 57]


def load_xlsx_full():
    df = pd.read_excel(XLSX, header=None, skiprows=2, usecols=COLS)
    df.columns = ["year", "match_time", "home", "away",
                  "wh_oh", "wh_od", "wh_oa", "wh_ch", "wh_cd", "wh_ca",
                  "lb_oh", "lb_od", "lb_oa", "lb_ch", "lb_cd", "lb_ca",
                  "hg_oh", "hg_od", "hg_oa", "hg_ch", "hg_cd", "hg_ca"]
    df = df.dropna(subset=["home", "away", "wh_oh", "wh_ch"])
    df["md"] = df["match_time"].astype(str).str.strip().str[:5]
    lookup = defaultdict(list)
    for _, r in df.iterrows():
        try:
            y = int(r["year"])
            mo, da = (int(x) for x in r["md"].split("-"))
            d = datetime.date(y, mo, da)
        except (ValueError, TypeError):
            continue
        row = {
            "wh_open": (float(r["wh_oh"]), float(r["wh_od"]), float(r["wh_oa"])),
            "wh_close": (float(r["wh_ch"]), float(r["wh_cd"]), float(r["wh_ca"])),
            "lb_open": (float(r["lb_oh"]), float(r["lb_od"]), float(r["lb_oa"])),
            "lb_close": (float(r["lb_ch"]), float(r["lb_cd"]), float(r["lb_ca"])),
            "hg_open": (float(r["hg_oh"]), float(r["hg_od"]), float(r["hg_oa"])),
            "hg_close": (float(r["hg_ch"]), float(r["hg_cd"]), float(r["hg_ca"])),
        }
        lookup[(str(r["home"]).strip(), str(r["away"]).strip())].append((d, row))
    return lookup


def best_match(lookup, home, away, draw_date):
    key = (resolve_team(home), resolve_team(away))
    cands = lookup.get(key)
    if not cands:
        return None
    if draw_date is None:
        return cands[0][1]
    best, best_gap = None, 999
    for d, row in cands:
        gap = abs((d - draw_date).days)
        if gap < best_gap:
            best, best_gap = row, gap
    return best if best_gap <= 5 else None


def prob_of(odds, label):
    h, d, a = odds
    ph, pd, pa, _ = de_margin(h, d, a)
    return {"胜": ph, "平": pd, "负": pa}[label]


def load_db():
    conn = sqlite3.connect(str(config.DB_PATH))
    conn.row_factory = sqlite3.Row
    dates = {r["period"]: r["date"] for r in conn.execute("SELECT period, date FROM ren9_period")}
    rows = conn.execute(
        "SELECT * FROM ren9_match WHERE picked=1 ORDER BY period, idx").fetchall()
    conn.close()
    return dates, rows


def main():
    print("加载 xlsx(威廉希尔/立博/皇冠 初终盘)...")
    lookup = load_xlsx_full()
    print(f"  xlsx 场次: {sum(len(v) for v in lookup.values())}")
    dates, rows = load_db()
    print(f"  被挑中场次: {len(rows)}")

    # join 每条被挑场次, 算三家初终盘 + 被挑方向漂移
    stats = []
    joined = 0
    for r in rows:
        date = datetime.date.fromisoformat(dates[r["period"]]) if dates.get(r["period"]) else None
        row = best_match(lookup, r["home"], r["away"], date)
        if not row:
            continue
        joined += 1
        pick = r["pick"]
        rec = {"pick": pick, "result": r["result"], "hit": r["hit"], "prob": r["prob"]}
        for comp in ("wh", "lb", "hg"):
            op = prob_of(row[f"{comp}_open"], pick)
            cp = prob_of(row[f"{comp}_close"], pick)
            rec[f"{comp}_open_p"] = op
            rec[f"{comp}_close_p"] = cp
            rec[f"{comp}_drift"] = cp - op
        stats.append(rec)
    print(f"  join 成功: {joined} / {len(rows)}\n")

    miss = [s for s in stats if s["hit"] == 0]
    hit = [s for s in stats if s["hit"] == 1]
    overall_miss = len(miss) / (len(miss) + len(hit)) * 100
    print(f"未命中(join到) {len(miss)} | 命中 {len(hit)} | 整体未中率 {overall_miss:.1f}%")

    # 1) 被挑方向漂移: 命中 vs 未命中
    print("\n" + "=" * 72)
    print("威廉希尔: 被挑方向 初盘概率 → 终盘概率 漂移(pp)")
    for name, grp in [("命中", hit), ("未命中", miss)]:
        dr = [s["wh_drift"] for s in grp]
        op = [s["wh_open_p"] for s in grp]
        cp = [s["wh_close_p"] for s in grp]
        dr_sorted = sorted(dr)
        med = dr_sorted[len(dr) // 2]
        print(f"  {name}: n={len(dr)} 初盘均{sum(op)/len(op)*100:.1f}% 终盘均{sum(cp)/len(cp)*100:.1f}% "
              f"漂移均值{sum(dr)/len(dr)*100:+.2f}pp 中位{med*100:+.2f}pp")

    # 2) 韬盘/实盘分桶(被挑方向漂移)
    print("\n" + "=" * 72)
    print("威廉希尔被挑方向漂移分桶(实盘=市场跟进/韬盘=市场撤):")
    for th in (0.01, 0.02):
        print(f"  阈值 ±{th*100:.0f}pp:")
        for label, cond in [("实盘(漂移>+阈)", lambda d: d > th),
                            ("平稳", lambda d: -th <= d <= th),
                            ("韬盘(漂移<-阈)", lambda d: d < -th)]:
            m = [s for s in miss if cond(s["wh_drift"])]
            h = [s for s in hit if cond(s["wh_drift"])]
            tot = len(m) + len(h)
            mr = len(m) / tot * 100 if tot else float("nan")
            print(f"    {label}: 未中{len(m)}/共{tot}  未中率{mr:.1f}%")
    print(f"  整体未中率(基准): {overall_miss:.1f}%")

    # 3) 未命中场次实际赛果分布
    print("\n" + "=" * 72)
    print("未命中场次的实际赛果分布(为什么没中):")
    c = Counter(s["result"] for s in miss)
    for k in ("3", "1", "0"):
        lbl = {"3": "主胜", "1": "平", "0": "主负"}[k]
        print(f"  实际={lbl}: {c.get(k, 0)} 场 ({c.get(k,0)/len(miss)*100:.1f}%)")
    print("  (策略几乎从不选平, 故平局大概率漏掉)")

    # 4) 实际赛果方向的漂移: 市场是否朝正确结果移动
    print("\n" + "=" * 72)
    print("实际赛果方向的威廉希尔漂移(命中场 vs 未命中场, 市场是否先知):")
    res_drift = defaultdict(list)
    for r in rows:
        date = datetime.date.fromisoformat(dates[r["period"]]) if dates.get(r["period"]) else None
        row = best_match(lookup, r["home"], r["away"], date)
        if not row or r["result"] is None:
            continue
        lbl = {0: "负", 1: "平", 3: "胜"}.get(int(r["result"]))
        if lbl is None:
            continue
        open_p = prob_of(row["wh_open"], lbl)
        close_p = prob_of(row["wh_close"], lbl)
        res_drift[(r["hit"], lbl)].append(close_p - open_p)
    for (is_hit, lbl), drs in sorted(res_drift.items()):
        tag = "命中" if is_hit else "未命中"
        print(f"  [{tag}] 实际结果={lbl}: n={len(drs)} 该方向漂移均值{sum(drs)/len(drs)*100:+.2f}pp")

    # 5) 三家漂移符号一致性 vs 未命中
    print("\n" + "=" * 72)
    print("三家(威/立/皇)被挑方向漂移符号一致性(幅度>0.005计符号):")
    for grp, tag in [(hit, "命中"), (miss, "未命中")]:
        agree_up = agree_down = mixed = 0
        for s in grp:
            signs = [1 if s[f"{c}_drift"] > 0.005 else (-1 if s[f"{c}_drift"] < -0.005 else 0)
                     for c in ("wh", "lb", "hg")]
            if signs[0] == signs[1] == signs[2] == 1:
                agree_up += 1
            elif signs[0] == signs[1] == signs[2] == -1:
                agree_down += 1
            else:
                mixed += 1
        print(f"  {tag}: 三家同涨(实盘){agree_up}  三家同跌(韬盘){agree_down}  分歧{mixed}")

    # 6) 初盘概率水平(被挑方向)分桶 vs 未中率
    print("\n" + "=" * 72)
    print("被挑方向威廉希尔初盘概率分桶 vs 未中率:")
    buckets = [(0.40, 0.50), (0.50, 0.60), (0.60, 0.70), (0.70, 0.80), (0.80, 1.01)]
    for lo, hi in buckets:
        m = [s for s in miss if lo <= s["wh_open_p"] < hi]
        h = [s for s in hit if lo <= s["wh_open_p"] < hi]
        tot = len(m) + len(h)
        mr = len(m) / tot * 100 if tot else float("nan")
        print(f"  初盘[{lo:.2f},{hi:.2f}): 未中{len(m)}/共{tot}  未中率{mr:.1f}%")


if __name__ == "__main__":
    main()
