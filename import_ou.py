"""补导入大小球(over/under)初终盘 + 总进球数 → ft_wealth.db 的 purchased_ou 表。

大小球列: 每公司 大水/盘口/小水 × 初盘/终盘(0-indexed):
  s36(36*) 终[82,83,84] 初[85,86,87]; cr(皇冠) 终[88,89,90] 初[91,92,93]
  ao(澳门) 终[94,95,96] 初[97,98,99]; lb(立博) 终[100,101,102] 初[103,104,105]
总进球数结果 [112]; 全场比分 [107](如 "1:0")。

水位 '0.93↑' → 十进制赔率 1.93;盘口 '2.5/3' → 2.75(半线取均值)。
"""
import sqlite3

import pandas as pd

import config

SRC = r"C:\Users\zheng\Desktop\【升级版】竞2021年1月1日-2030年昨天足球开奖结果统计 - 副本.xlsx"


def parse_water(x):
    if x is None:
        return None
    s = str(x).strip().rstrip("↑↓").strip()
    if not s:
        return None
    try:
        return float(s) + 1.0   # 水位 -> 十进制赔率
    except ValueError:
        return None


def parse_line(x):
    if x is None:
        return None
    s = str(x).strip().rstrip("↑↓").strip()
    if not s:
        return None
    if "/" in s:
        a, b = s.split("/")
        try:
            return (float(a) + float(b)) / 2.0
        except ValueError:
            return None
    try:
        return float(s)
    except ValueError:
        return None


def parse_score(s):
    """'1:0' -> (1, 0)"""
    if s is None:
        return None, None
    t = str(s).strip()
    try:
        h, a = t.split(":")
        return int(float(h)), int(float(a))
    except (ValueError, AttributeError):
        return None, None


def main():
    df = pd.read_excel(SRC, header=None, skiprows=2)
    rows = []
    for _, r in df.iterrows():
        fthg, ftag = parse_score(r.iloc[107])
        if fthg is None:
            continue
        def ou(oi, li, ui):
            return parse_water(r.iloc[oi]), parse_line(r.iloc[li]), parse_water(r.iloc[ui])
        rows.append({
            "year": r.iloc[1], "match_no": r.iloc[3], "league": r.iloc[4],
            "match_time": r.iloc[6], "home": r.iloc[9], "away": r.iloc[10],
            "fthg": fthg, "ftag": ftag, "total_goals": fthg + ftag,
            # 终盘 over/line/under, 初盘 over/line/under
            "s36_ou_over": ou(82, 83, 84)[0], "s36_ou_line": ou(82, 83, 84)[1], "s36_ou_under": ou(82, 83, 84)[2],
            "s36_ouo_over": ou(85, 86, 87)[0], "s36_ouo_line": ou(85, 86, 87)[1], "s36_ouo_under": ou(85, 86, 87)[2],
            "cr_ou_over": ou(88, 89, 90)[0], "cr_ou_line": ou(88, 89, 90)[1], "cr_ou_under": ou(88, 89, 90)[2],
            "cr_ouo_over": ou(91, 92, 93)[0], "cr_ouo_line": ou(91, 92, 93)[1], "cr_ouo_under": ou(91, 92, 93)[2],
            "ao_ou_over": ou(94, 95, 96)[0], "ao_ou_line": ou(94, 95, 96)[1], "ao_ou_under": ou(94, 95, 96)[2],
            "ao_ouo_over": ou(97, 98, 99)[0], "ao_ouo_line": ou(97, 98, 99)[1], "ao_ouo_under": ou(97, 98, 99)[2],
            "lb_ou_over": ou(100, 101, 102)[0], "lb_ou_line": ou(100, 101, 102)[1], "lb_ou_under": ou(100, 101, 102)[2],
            "lb_ouo_over": ou(103, 104, 105)[0], "lb_ouo_line": ou(103, 104, 105)[1], "lb_ouo_under": ou(103, 104, 105)[2],
        })

    data = pd.DataFrame(rows)
    conn = sqlite3.connect(str(config.DB_PATH))
    data.to_sql("purchased_ou", conn, if_exists="replace", index=False)
    n = conn.execute("SELECT COUNT(*) FROM purchased_ou").fetchone()[0]
    w = conn.execute("SELECT COUNT(*) FROM purchased_ou WHERE cr_ou_line IS NOT NULL").fetchone()[0]
    conn.commit()
    conn.close()
    print(f"导入完成: 共 {n} 场, 皇冠大小球终盘覆盖 {w} 场")


if __name__ == "__main__":
    main()
