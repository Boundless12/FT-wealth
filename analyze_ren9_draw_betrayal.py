"""任九「平局背叛」场次的赔率结构分析(三组对照)。

分组:
  A 平局背叛: picked=1, hit=0, result=平  (预测胜/负, 实际平局)
  B 猜中:     picked=1, hit=1             (预测胜/负, 实际同向)
  C 反方向:   picked=1, hit=0, result=胜/负 (预测胜/负, 实际相反)

对比 胜/平/负 三路赔率结构(初盘/终盘/漂移) + 对称不变量(平衡度/热门边际/平局漂移)。
威廉希尔主结论, 立博/皇冠交叉验证。
"""
import datetime
import sqlite3
import statistics
import sys
from collections import defaultdict

import pandas as pd

import config
from backtest_ren9 import XLSX, de_margin, resolve_team

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# year, match_time, home, away, 威初28-30 威终31-33, 立初34-36 立终37-39, 皇初52-54 皇终55-57
COLS = [1, 6, 9, 10,
        28, 29, 30, 31, 32, 33,
        34, 35, 36, 37, 38, 39,
        52, 53, 54, 55, 56, 57]


def load_xlsx():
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


def join_match(lookup, home, away, draw_date):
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


def probs(odds):
    h, d, a = odds
    return de_margin(h, d, a)[:3]  # (ph, pd, pa)


def feats_for(open_odds, close_odds):
    pho, pdo, pao = probs(open_odds)
    phc, pdc, pac = probs(close_odds)
    ho, do_, ao = open_odds
    hc, dc, ac = close_odds
    return {
        # 单方向概率 + 漂移
        "pho": pho, "pdo": pdo, "pao": pao,
        "phc": phc, "pdc": pdc, "pac": pac,
        "ph_drift": phc - pho, "pd_drift": pdc - pdo, "pa_drift": pac - pao,
        # 原始赔率
        "ho": ho, "do": do_, "ao": ao, "hc": hc, "dc": dc, "ac": ac,
        # 对称不变量
        "balance_open": abs(pho - pao), "balance_close": abs(phc - pac),
        "margin_open": max(pho, pdo, pao) - sorted([pho, pdo, pao])[-2],
        "margin_close": max(phc, pdc, pac) - sorted([phc, pdc, pac])[-2],
    }


def load_db():
    conn = sqlite3.connect(str(config.DB_PATH))
    conn.row_factory = sqlite3.Row
    dates = {r["period"]: r["date"] for r in conn.execute("SELECT period, date FROM ren9_period")}
    rows = conn.execute(
        "SELECT * FROM ren9_match WHERE picked=1 ORDER BY period, idx").fetchall()
    conn.close()
    return dates, rows


def welch_t(x, y):
    nx, ny = len(x), len(y)
    if nx < 2 or ny < 2:
        return float("nan"), float("nan")
    mx, my = statistics.mean(x), statistics.mean(y)
    vx, vy = statistics.variance(x), statistics.variance(y)
    se = (vx / nx + vy / ny) ** 0.5
    if se == 0:
        return float("nan"), float("nan")
    t = (mx - my) / se
    df = (vx / nx + vy / ny) ** 2 / ((vx / nx) ** 2 / (nx - 1) + (vy / ny) ** 2 / (ny - 1))
    return t, df


def main():
    print("加载 xlsx + DB ...")
    lookup = load_xlsx()
    dates, rows = load_db()

    groups = {"A平局背叛": [], "B猜中": [], "C反方向": []}
    joined = 0
    for r in rows:
        date = datetime.date.fromisoformat(dates[r["period"]]) if dates.get(r["period"]) else None
        row = join_match(lookup, r["home"], r["away"], date)
        if not row:
            continue
        joined += 1
        if r["hit"] == 1:
            g = "B猜中"
        elif r["result"] == "1":
            g = "A平局背叛"
        else:
            g = "C反方向"
        rec = {"pick": r["pick"], "result": r["result"], "prob": r["prob"]}
        for comp in ("wh", "lb", "hg"):
            rec[comp] = feats_for(row[f"{comp}_open"], row[f"{comp}_close"])
        groups[g].append(rec)

    print(f"  join: {joined} / {len(rows)}")
    for g in ("A平局背叛", "B猜中", "C反方向"):
        print(f"  {g}: {len(groups[g])}")

    def show_comp(comp, compname, group_keys=("A平局背叛", "B猜中", "C反方向")):
        print("\n" + "=" * 88)
        print(f"[{compname}] 三组赔率结构对比")
        print("  单方向去水概率(%) 初盘/终盘/漂移:")
        print(f"  {'方向':<6}{'特征':<14}" + "".join(f"{g:>20}" for g in group_keys) + f"{'t(A-B)':>9}{'t(A-C)':>9}")
        specs = [
            ("胜", "pho", "初盘概率"), ("胜", "phc", "终盘概率"), ("胜", "ph_drift", "漂移(pp)"),
            ("平", "pdo", "初盘概率"), ("平", "pdc", "终盘概率"), ("平", "pd_drift", "漂移(pp)"),
            ("负", "pao", "初盘概率"), ("负", "pac", "终盘概率"), ("负", "pa_drift", "漂移(pp)"),
        ]
        for direction, key, label in specs:
            mult = 100 if "drift" not in key else 100
            vals = {}
            for g in group_keys:
                vals[g] = [rec[comp][key] * mult for rec in groups[g]]
            t_ab, _ = welch_t(vals["A平局背叛"], vals["B猜中"])
            t_ac, _ = welch_t(vals["A平局背叛"], vals["C反方向"])
            print(f"  {direction:<6}{label:<14}"
                  + "".join(f"{statistics.mean(vals[g]):>20.2f}" for g in group_keys)
                  + f"{t_ab:>9.2f}{t_ac:>9.2f}")

        print("\n  原始赔率 初盘/终盘:")
        print(f"  {'方向':<6}{'特征':<14}" + "".join(f"{g:>20}" for g in group_keys))
        for direction, okey, ckey, olab, clab in [
            ("胜", "ho", "hc", "初盘赔率", "终盘赔率"),
            ("平", "do", "dc", "初盘赔率", "终盘赔率"),
            ("负", "ao", "ac", "初盘赔率", "终盘赔率"),
        ]:
            for key, label in [(okey, olab), (ckey, clab)]:
                vals = {g: [rec[comp][key] for rec in groups[g]] for g in group_keys}
                print(f"  {direction:<6}{label:<14}"
                      + "".join(f"{statistics.mean(vals[g]):>20.2f}" for g in group_keys))

        print("\n  对称不变量:")
        print(f"  {'特征':<16}" + "".join(f"{g:>20}" for g in group_keys) + f"{'t(A-B)':>9}{'t(A-C)':>9}")
        for key, label, mult in [
            ("balance_open", "胜负平衡度初盘", 100),
            ("balance_close", "胜负平衡度终盘", 100),
            ("margin_open", "热门边际初盘", 100),
            ("margin_close", "热门边际终盘", 100),
        ]:
            vals = {g: [rec[comp][key] * mult for rec in groups[g]] for g in group_keys}
            t_ab, _ = welch_t(vals["A平局背叛"], vals["B猜中"])
            t_ac, _ = welch_t(vals["A平局背叛"], vals["C反方向"])
            print(f"  {label:<16}"
                  + "".join(f"{statistics.mean(vals[g]):>20.2f}" for g in group_keys)
                  + f"{t_ab:>9.2f}{t_ac:>9.2f}")

    show_comp("wh", "威廉希尔")

    # 平局漂移分桶: 关键信号检验
    print("\n" + "=" * 88)
    print("平局漂移(威廉希尔 终-初)分桶: 各组占比")
    for lo, hi, lbl in [(-99, -0.02, "临场撤平(<-2pp)"), (-0.02, 0.02, "平局平稳"),
                        (0.02, 99, "临场看平(>+2pp)")]:
        parts = []
        for g in ("A平局背叛", "B猜中", "C反方向"):
            n = sum(1 for rec in groups[g] if lo <= rec["wh"]["pd_drift"] < hi)
            tot = len(groups[g])
            parts.append(f"{g} {n}/{tot} ({n/tot*100:.0f}%)")
        print(f"  {lbl:<16} " + "  ".join(parts))

    # 胜负平衡度分桶: 平局背叛是否集中在平衡盘
    print("\n" + "=" * 88)
    print("胜负平衡度(威廉希尔终盘 |P胜-P负|)分桶: 各组占比")
    for lo, hi, lbl in [(0.0, 0.15, "平衡盘(<15pp)"), (0.15, 0.30, "中盘"),
                        (0.30, 0.50, "倾斜盘"), (0.50, 1.0, "深盘(>50pp)")]:
        parts = []
        for g in ("A平局背叛", "B猜中", "C反方向"):
            n = sum(1 for rec in groups[g] if lo <= rec["wh"]["balance_close"] < hi)
            tot = len(groups[g])
            parts.append(f"{g} {n}/{tot} ({n/tot*100:.0f}%)")
        print(f"  {lbl:<16} " + "  ".join(parts))

    # 立博/皇冠交叉验证(只报平局漂移 + 平衡度 均值差方向)
    print("\n" + "=" * 88)
    print("立博/皇冠交叉验证(关键特征 A vs B 的均值差, 看方向是否一致)")
    for comp in ("lb", "hg"):
        compname = "立博" if comp == "lb" else "皇冠"
        a_drift = statistics.mean([rec[comp]["pd_drift"] for rec in groups["A平局背叛"]]) * 100
        b_drift = statistics.mean([rec[comp]["pd_drift"] for rec in groups["B猜中"]]) * 100
        a_bal = statistics.mean([rec[comp]["balance_close"] for rec in groups["A平局背叛"]]) * 100
        b_bal = statistics.mean([rec[comp]["balance_close"] for rec in groups["B猜中"]]) * 100
        a_pd = statistics.mean([rec[comp]["pdc"] for rec in groups["A平局背叛"]]) * 100
        b_pd = statistics.mean([rec[comp]["pdc"] for rec in groups["B猜中"]]) * 100
        print(f"  {compname}: 平局漂移 A{a_drift:+.2f} vs B{b_drift:+.2f} | "
              f"平衡度 A{a_bal:.1f} vs B{b_bal:.1f} | 平局终盘概率 A{a_pd:.1f}% vs B{b_pd:.1f}%")


if __name__ == "__main__":
    main()
