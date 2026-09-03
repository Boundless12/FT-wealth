"""任九「强制K平」策略回测。

在现策略(抄热门 top-9)基础上，引入「主动选平局」：
  draw_score = (平局初盘概率 + 平局终盘概率) / 2  (去水后)
  K=0: 基线 = 现策略(top-9 最大方向)
  K>0: 先按 draw_score 挑 top-K 场押「平」，剩下 9-K 个名额按最大方向概率 top 填。

回测口径: 每期生成9场方案 -> 对比真实赛果判 9/9 -> 命中记该期真实任九奖金 rj_prize。
数据: 赛果/期结构/奖金用 DB(ren9_period+ren9_match)，欧赔初终盘 re-join 本地 xlsx。
"""
import datetime
import sqlite3
import sys
from collections import defaultdict

import pandas as pd

import config
from backtest_ren9 import XLSX, de_margin, resolve_team

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# xlsx: year, match_time, home, away, 威廉希尔初盘(28-30), 威廉希尔终盘(31-33)
COLS = [1, 6, 9, 10, 28, 29, 30, 31, 32, 33]
RESULT_TO_OPT = {0: "负", 1: "平", 3: "胜"}
OPT_TO_RESULT = {"胜": 3, "平": 1, "负": 0}


def load_xlsx():
    df = pd.read_excel(XLSX, header=None, skiprows=2, usecols=COLS)
    df.columns = ["year", "match_time", "home", "away",
                  "wh_oh", "wh_od", "wh_oa", "wh_ch", "wh_cd", "wh_ca"]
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
        open_odds = (float(r["wh_oh"]), float(r["wh_od"]), float(r["wh_oa"]))
        close_odds = (float(r["wh_ch"]), float(r["wh_cd"]), float(r["wh_ca"]))
        lookup[(str(r["home"]).strip(), str(r["away"]).strip())].append((d, open_odds, close_odds))
    return lookup


def join_match(lookup, home, away, draw_date):
    key = (resolve_team(home), resolve_team(away))
    cands = lookup.get(key)
    if not cands:
        return None
    if draw_date is None:
        return cands[0][1], cands[0][2]
    best, best_gap = None, 999
    for d, op, cl in cands:
        gap = abs((d - draw_date).days)
        if gap < best_gap:
            best, best_gap = (op, cl), gap
    return best if best_gap <= 5 else None


def load_db():
    conn = sqlite3.connect(str(config.DB_PATH))
    conn.row_factory = sqlite3.Row
    periods = {}
    for r in conn.execute("SELECT period, date, rj_prize FROM ren9_period ORDER BY date"):
        periods[r["period"]] = {"date": r["date"], "rj_prize": r["rj_prize"], "matches": []}
    for r in conn.execute("SELECT period, idx, home, away, result FROM ren9_match ORDER BY period, idx"):
        if r["period"] in periods:
            periods[r["period"]]["matches"].append({
                "home": r["home"], "away": r["away"], "result": r["result"]})
    conn.close()
    return periods


def build_pick_draw(cands, K):
    """cands: [{home,away,result,open_odds,close_odds}] -> 挑9场 [{...pick}]。

    每场算 close 去水 (ph,pd,pa) 与 draw_score=(初盘平+终盘平)/2。
    K=0 基线; K>0 先挑 top-K draw_score 押平, 再填 9-K 最大方向。
    """
    for m in cands:
        op_h, op_d, op_a = m["open_odds"]
        cl_h, cl_d, cl_a = m["close_odds"]
        ph, pd, pa, _ = de_margin(cl_h, cl_d, cl_a)
        _, pd_open, _, _ = de_margin(op_h, op_d, op_a)
        m["ph"], m["pd"], m["pa"] = ph, pd, pa
        m["draw_score"] = (pd_open + pd) / 2
        m["max_prob"], m["max_label"] = max((ph, "胜"), (pd, "平"), (pa, "负"))

    if K == 0:
        top = sorted(cands, key=lambda m: m["max_prob"], reverse=True)[:9]
        return [{"home": m["home"], "away": m["away"], "pick": m["max_label"]} for m in top]

    by_draw = sorted(cands, key=lambda m: m["draw_score"], reverse=True)
    draw_picks = by_draw[:K]
    draw_keys = {(m["home"], m["away"]) for m in draw_picks}
    rest = [m for m in cands if (m["home"], m["away"]) not in draw_keys]
    by_max = sorted(rest, key=lambda m: m["max_prob"], reverse=True)[: 9 - K]
    picks = [{"home": m["home"], "away": m["away"], "pick": "平"} for m in draw_picks]
    picks += [{"home": m["home"], "away": m["away"], "pick": m["max_label"]} for m in by_max]
    return picks


def main():
    print("加载 xlsx(威廉希尔 初盘+终盘)...")
    lookup = load_xlsx()
    print(f"  xlsx 场次: {sum(len(v) for v in lookup.values())}")
    periods = load_db()
    print(f"  期数: {len(periods)}")

    # 先 join 所有期所有场次
    joined_periods = {}
    for period, info in periods.items():
        date = datetime.date.fromisoformat(info["date"]) if info["date"] else None
        matches = []
        for m in info["matches"]:
            j = join_match(lookup, m["home"], m["away"], date)
            if j and m["result"] is not None:
                matches.append({**m, "open_odds": j[0], "close_odds": j[1]})
        joined_periods[period] = {**info, "matches": matches}

    # 回测各 K
    print("\n" + "=" * 78)
    print("任九「强制K平」策略回测 (K=0 基线 = 现抄热门策略)")
    print("=" * 78)
    header = f"{'K':>2} {'期数':>4} {'命中':>4} {'命中率':>7} {'总奖金':>8} {'投入':>6} {'净盈亏':>9} {'ROI':>7}  {'大奖期(>1000元)':>16}"
    print(header)
    print("-" * 78)

    results = {}
    for K in (0, 1, 2, 3):
        n_period = 0
        hits = []
        for period in sorted(joined_periods):
            info = joined_periods[period]
            if len(info["matches"]) < 9:
                continue
            n_period += 1
            picks = build_pick_draw(info["matches"], K)
            if len(picks) < 9:
                continue
            res_map = {(m["home"], m["away"]): int(m["result"]) for m in info["matches"]}
            hit = all(res_map.get((p["home"], p["away"])) == OPT_TO_RESULT[p["pick"]] for p in picks)
            if hit:
                hits.append((period, info["rj_prize"] or 0.0))

        total_prize = sum(p for _, p in hits)
        total_cost = n_period * 2.0
        roi = (total_prize - total_cost) / total_cost * 100 if total_cost else 0
        big = [(pe, p) for pe, p in hits if p > 1000]
        results[K] = hits
        print(f"{K:>2} {n_period:>4} {len(hits):>4} {len(hits)/n_period*100:>6.2f}% "
              f"{total_prize:>8.0f} {total_cost:>6.0f} {total_prize-total_cost:>+9.0f} {roi:>+6.2f}%  "
              f"{len(big):>3}期 {sum(p for _, p in big):.0f}元")

    # 各 K 命中期次 + 奖金明细
    for K in (0, 1, 2, 3):
        hits = results[K]
        print(f"\nK={K} 命中期 ({len(hits)}期):")
        for pe, p in sorted(hits, key=lambda x: -x[1]):
            print(f"    {pe}  奖金 {p:.0f} 元")


if __name__ == "__main__":
    main()
