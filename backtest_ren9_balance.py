"""任九「平衡盘定向替换」回测。

在现策略 top-9 基础上, 对平衡盘(胜负平衡度小)场次按 A/C 特征改选:
  balance = |P胜 - P负| (威廉希尔终盘去水)
  balance >  T_deep  -> 保持最大方向 (深盘热门 B型)
  balance <= T_deep:
      balance <  T_c  -> 反方向(次高方向, C型)
      T_c <= balance  -> 平 (中平衡, A型)

回测口径: 每期 9 场 -> 判 9/9 -> 命中记该期真实任九奖金 rj_prize。
扫参 T_deep∈{0.30,0.35,0.40}, T_c∈{0.10,0.15,0.20}。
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

COLS = [1, 6, 9, 10, 28, 29, 30, 31, 32, 33]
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
        lookup[(str(r["home"]).strip(), str(r["away"]).strip())].append((d, close_odds))
    return lookup


def join_match(lookup, home, away, draw_date):
    key = (resolve_team(home), resolve_team(away))
    cands = lookup.get(key)
    if not cands:
        return None
    if draw_date is None:
        return cands[0][1]
    best, best_gap = None, 999
    for d, cl in cands:
        gap = abs((d - draw_date).days)
        if gap < best_gap:
            best, best_gap = cl, gap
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


def opposite(label):
    return {"胜": "负", "负": "胜", "平": "平"}[label]


def build_pick(cands, T_deep, T_c):
    """返回 (picks, stats)。cands 里每场已带 close_odds。"""
    for m in cands:
        h, d, a = m["close_odds"]
        ph, pd, pa, _ = de_margin(h, d, a)
        m["ph"], m["pd"], m["pa"] = ph, pd, pa
        m["balance"] = abs(ph - pa)
        label, prob = max(("胜", ph), ("平", pd), ("负", pa), key=lambda x: x[1])
        m["max_label"], m["max_prob"] = label, prob

    top9 = sorted(cands, key=lambda m: m["max_prob"], reverse=True)[:9]
    picks, stats = [], {"keep": 0, "draw": 0, "opp": 0}
    for m in top9:
        if m["balance"] > T_deep:
            p = m["max_label"]
            stats["keep"] += 1
        elif m["balance"] < T_c:
            p = opposite(m["max_label"])
            stats["opp"] += 1
        else:
            p = "平"
            stats["draw"] += 1
        picks.append({"home": m["home"], "away": m["away"], "pick": p})
    return picks, stats


def run(periods, T_deep, T_c):
    n = 0
    hits = []
    switch_total = {"keep": 0, "draw": 0, "opp": 0}
    for period in sorted(periods):
        info = periods[period]
        if len(info["matches"]) < 9:
            continue
        n += 1
        picks, stats = build_pick(info["matches"], T_deep, T_c)
        for k in switch_total:
            switch_total[k] += stats[k]
        res_map = {(m["home"], m["away"]): int(m["result"]) for m in info["matches"]}
        hit = all(res_map.get((p["home"], p["away"])) == OPT_TO_RESULT[p["pick"]] for p in picks)
        if hit:
            hits.append((period, info["rj_prize"] or 0.0))
    total_prize = sum(p for _, p in hits)
    roi = (total_prize - n * 2) / (n * 2) * 100 if n else 0
    return n, hits, total_prize, roi, switch_total


def main():
    print("加载 xlsx(威廉希尔终盘) + DB ...")
    lookup = load_xlsx()
    periods_raw = load_db()

    # join 所有期所有场次
    periods = {}
    for period, info in periods_raw.items():
        date = datetime.date.fromisoformat(info["date"]) if info["date"] else None
        matches = []
        for m in info["matches"]:
            cl = join_match(lookup, m["home"], m["away"], date)
            if cl and m["result"] is not None:
                matches.append({**m, "close_odds": cl})
        periods[period] = {**info, "matches": matches}
    print(f"  期数 {len(periods)}")

    # 基线: 全保持最大方向(现策略)
    n0, hits0, prize0, roi0, _ = run(periods, T_deep=0.0, T_c=0.0)
    print(f"\n基线(现策略, 全保持): {len(hits0)} 命中 / {n0} 期, 奖金 {prize0:.0f} 元, ROI {roi0:+.2f}%")

    print("\n" + "=" * 96)
    print(f"{'T_deep':>7}{'T_c':>6}{'命中':>4}{'命中率':>7}{'总奖金':>8}{'净盈亏':>9}{'ROI':>8}  "
          f"{'每期均保持':>9}{'均平':>6}{'均反':>6}  命中期/奖金")
    print("-" * 96)
    for T_deep in (0.30, 0.35, 0.40):
        for T_c in (0.10, 0.15, 0.20):
            n, hits, prize, roi, sw = run(periods, T_deep, T_c)
            keep_avg = sw["keep"] / n
            draw_avg = sw["draw"] / n
            opp_avg = sw["opp"] / n
            hit_str = ", ".join(f"{pe}({p:.0f})" for pe, p in sorted(hits, key=lambda x: -x[1]))
            print(f"{T_deep:>7.2f}{T_c:>6.2f}{len(hits):>4}{len(hits)/n*100:>6.2f}%"
                  f"{prize:>8.0f}{prize-n*2:>+9.0f}{roi:>+7.2f}%  "
                  f"{keep_avg:>9.2f}{draw_avg:>6.2f}{opp_avg:>6.2f}   {hit_str}")


if __name__ == "__main__":
    main()
