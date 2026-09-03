"""任9回测: 命中 vs 未命中 场次的初盘/终盘特征对比。

对每个被挑中场次(picked=1)，join xlsx 拿威廉希尔/立博/皇冠 初盘+终盘，
按命中(hit=1)/未命中(hit=0)分组，对比：
  - 被挑方向的 初盘概率 / 终盘概率 / 漂移
  - 平局方向 的 初盘概率 / 终盘概率 / 漂移(未命中 55% 是平局)
  - 初盘热门边际(被挑方向 - 次高方向)
并做 Welch t 检验判断漂移差异是否显著。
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


def probs(odds):
    h, d, a = odds
    ph, pd, pa, _ = de_margin(h, d, a)
    return {"胜": ph, "平": pd, "负": pa}


def load_db():
    conn = sqlite3.connect(str(config.DB_PATH))
    conn.row_factory = sqlite3.Row
    dates = {r["period"]: r["date"] for r in conn.execute("SELECT period, date FROM ren9_period")}
    rows = conn.execute("SELECT * FROM ren9_match WHERE picked=1 ORDER BY period, idx").fetchall()
    conn.close()
    return dates, rows


def welch_t(x, y):
    """两样本 Welch t 统计量(仅报告 t 与自由度, 不做查表)。"""
    nx, ny = len(x), len(y)
    if nx < 2 or ny < 2:
        return float("nan"), float("nan")
    mx, my = statistics.mean(x), statistics.mean(y)
    vx = statistics.variance(x)
    vy = statistics.variance(y)
    se = (vx / nx + vy / ny) ** 0.5
    if se == 0:
        return float("nan"), float("nan")
    t = (mx - my) / se
    df = (vx / nx + vy / ny) ** 2 / ((vx / nx) ** 2 / (nx - 1) + (vy / ny) ** 2 / (ny - 1))
    return t, df


def main():
    print("加载 xlsx + DB ...")
    lookup = load_xlsx_full()
    dates, rows = load_db()

    # 每个被挑场次 -> 特征向量
    feats = []  # {hit, pick, result, wh:{...}, lb:{...}, hg:{...}}
    for r in rows:
        date = datetime.date.fromisoformat(dates[r["period"]]) if dates.get(r["period"]) else None
        row = best_match(lookup, r["home"], r["away"], date)
        if not row:
            continue
        pick = r["pick"]
        rec = {"hit": r["hit"], "pick": pick, "result": r["result"]}
        for comp in ("wh", "lb", "hg"):
            op = probs(row[f"{comp}_open"])
            cp = probs(row[f"{comp}_close"])
            pick_open = op[pick]
            pick_close = cp[pick]
            draw_open = op["平"]
            draw_close = cp["平"]
            other = max(v for k, v in op.items() if k != pick)
            margin_open = pick_open - other
            rec[comp] = {
                "pick_open": pick_open, "pick_close": pick_close,
                "drift": pick_close - pick_open,
                "draw_open": draw_open, "draw_close": draw_close,
                "draw_drift": draw_close - draw_open,
                "margin_open": margin_open,
            }
        feats.append(rec)

    hit = [f for f in feats if f["hit"] == 1]
    miss = [f for f in feats if f["hit"] == 0]
    print(f"命中 {len(hit)} | 未命中 {len(miss)}\n")

    def show(comp, compname):
        print("=" * 76)
        print(f"[{compname}] 命中 vs 未命中 特征对比 (概率单位: %, 漂移: pp)")
        print(f"{'特征':<22}{'命中均值':>10}{'命中中位':>10}{'未中均值':>10}{'未中中位':>10}{'差值':>8}{'t':>8}")
        specs = [
            ("被挑方向 初盘概率", "pick_open", 100),
            ("被挑方向 终盘概率", "pick_close", 100),
            ("被挑方向 漂移", "drift", 100),
            ("平局 初盘概率", "draw_open", 100),
            ("平局 终盘概率", "draw_close", 100),
            ("平局 漂移", "draw_drift", 100),
            ("初盘热门边际", "margin_open", 100),
        ]
        for label, key, mult in specs:
            h = [f[comp][key] * mult for f in hit]
            m = [f[comp][key] * mult for f in miss]
            t, df = welch_t(h, m)
            print(f"{label:<22}{statistics.mean(h):>10.2f}{statistics.median(h):>10.2f}"
                  f"{statistics.mean(m):>10.2f}{statistics.median(m):>10.2f}"
                  f"{statistics.mean(h)-statistics.mean(m):>+8.2f}{t:>8.2f}")
        # 被挑方向漂移的方向分布(实盘/韬盘/平稳)
        print("  -- 被挑方向漂移分桶的未中率 --")
        for th in (0.01, 0.02):
            buckets = {"实盘(>+阈)": lambda d: d > th,
                       "平稳": lambda d: -th <= d <= th,
                       "韬盘(<-阈)": lambda d: d < -th}
            parts = []
            for lbl, cond in buckets.items():
                m = [f for f in miss if cond(f[comp]["drift"])]
                h = [f for f in hit if cond(f[comp]["drift"])]
                tot = len(m) + len(h)
                mr = len(m) / tot * 100 if tot else float("nan")
                parts.append(f"{lbl}未中率{mr:.1f}%({len(m)}/{tot})")
            print(f"    阈±{th*100:.0f}pp: " + "  ".join(parts))
        print()

    show("wh", "威廉希尔")
    show("lb", "立博")
    show("hg", "皇冠")

    # 结论性: 平局初盘概率分桶 vs 未中率
    print("=" * 76)
    print("威廉希尔 平局初盘概率分桶 vs 未中率 (检验平局是否可预测)")
    for lo, hi in [(0.18, 0.24), (0.24, 0.28), (0.28, 0.32), (0.32, 1.0)]:
        m = [f for f in miss if lo <= f["wh"]["draw_open"] < hi]
        h = [f for f in hit if lo <= f["wh"]["draw_open"] < hi]
        tot = len(m) + len(h)
        mr = len(m) / tot * 100 if tot else float("nan")
        print(f"  平初盘[{lo:.2f},{hi:.2f}): 未中{len(m)}/共{tot}  未中率{mr:.1f}%")


if __name__ == "__main__":
    main()
