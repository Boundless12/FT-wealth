"""导入用户购买的欧赔数据 xlsx -> ft_wealth.db 的 purchased_odds 表。

数据: 2021-2026 竞彩开奖统计, 含 威廉希尔/立博/竞彩/Interwetten/36*/皇冠 初盘+终盘+赛果。
来源: C:\\Users\\zheng\\Desktop\\【升级版】竞2021年1月1日-2030年昨天足球开奖结果统计 - 副本.xlsx
"""
import sqlite3

import pandas as pd

import config

SRC = r"C:\Users\zheng\Desktop\【升级版】竞2021年1月1日-2030年昨天足球开奖结果统计 - 副本.xlsx"

# (目标列名, xlsx 列索引 0-based)
COLS = [
    ("year", 1), ("match_no", 3), ("league", 4), ("round", 5), ("match_time", 6),
    ("home_rank", 8), ("home", 9), ("away", 10), ("away_rank", 11),
    ("ht_score", 12), ("ft_score", 13), ("result", 14),
    # 欧赔初盘/终盘(胜平负)
    ("jc_oh", 15), ("jc_od", 16), ("jc_oa", 17), ("jc_ch", 18), ("jc_cd", 19), ("jc_ca", 20),
    ("wh_oh", 28), ("wh_od", 29), ("wh_oa", 30), ("wh_ch", 31), ("wh_cd", 32), ("wh_ca", 33),
    ("lb_oh", 34), ("lb_od", 35), ("lb_oa", 36), ("lb_ch", 37), ("lb_cd", 38), ("lb_ca", 39),
    ("it_oh", 40), ("it_od", 41), ("it_oa", 42), ("it_ch", 43), ("it_cd", 44), ("it_ca", 45),
    ("s36_oh", 46), ("s36_od", 47), ("s36_oa", 48), ("s36_ch", 49), ("s36_cd", 50), ("s36_ca", 51),
    ("cr_oh", 52), ("cr_od", 53), ("cr_oa", 54), ("cr_ch", 55), ("cr_cd", 56), ("cr_ca", 57),
]
RESMAP = {"胜": "W", "平": "D", "负": "L"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS purchased_odds (
  year INTEGER, match_no TEXT, league TEXT, round TEXT, match_time TEXT,
  home_rank TEXT, home TEXT, away TEXT, away_rank TEXT,
  ht_score TEXT, ft_score TEXT, result TEXT,
  jc_oh REAL, jc_od REAL, jc_oa REAL, jc_ch REAL, jc_cd REAL, jc_ca REAL,
  wh_oh REAL, wh_od REAL, wh_oa REAL, wh_ch REAL, wh_cd REAL, wh_ca REAL,
  lb_oh REAL, lb_od REAL, lb_oa REAL, lb_ch REAL, lb_cd REAL, lb_ca REAL,
  it_oh REAL, it_od REAL, it_oa REAL, it_ch REAL, it_cd REAL, it_ca REAL,
  s36_oh REAL, s36_od REAL, s36_oa REAL, s36_ch REAL, s36_cd REAL, s36_ca REAL,
  cr_oh REAL, cr_od REAL, cr_oa REAL, cr_ch REAL, cr_cd REAL, cr_ca REAL
);
"""


def main():
    df = pd.read_excel(SRC, header=None, skiprows=2,
                       usecols=[c[1] for c in COLS])
    df.columns = [c[0] for c in COLS]
    df["result"] = df["result"].map(RESMAP)
    df = df[df["result"].notna()]  # 只保留有赛果的

    conn = sqlite3.connect(str(config.DB_PATH))
    conn.execute(SCHEMA)
    conn.execute("DELETE FROM purchased_odds")
    df.to_sql("purchased_odds", conn, if_exists="append", index=False)
    n = conn.execute("SELECT COUNT(*) FROM purchased_odds").fetchone()[0]
    w = conn.execute("SELECT COUNT(*) FROM purchased_odds WHERE wh_oh IS NOT NULL").fetchone()[0]
    conn.commit()
    conn.close()
    print(f"导入完成: 共 {n} 场(有赛果), 威廉希尔初盘覆盖 {w} 场")


if __name__ == "__main__":
    main()
