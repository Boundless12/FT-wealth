"""SQLite 持久化:建表、upsert、查询。"""
import sqlite3
from pathlib import Path
from typing import List, Dict, Optional, Iterator

import config

# 同奖回查:去水隐含概率分桶步长(0.05 约对应竞彩奖金量化粒度)
PROB_BUCKET = 0.05


def implied_probs(win: float, draw: float, lose: float):
    """剥离抽水,返回 (主胜, 平, 客胜) 去水隐含概率,0~1。"""
    s = 1.0 / win + 1.0 / draw + 1.0 / lose
    return (1.0 / win / s, 1.0 / draw / s, 1.0 / lose / s)


SCHEMA = """
CREATE TABLE IF NOT EXISTS fixture (
  league TEXT NOT NULL,          -- 目录代码,如 E0
  season TEXT NOT NULL,          -- 赛季码,如 2324
  date TEXT NOT NULL,            -- ISO 日期,如 2023-08-11
  home TEXT NOT NULL,
  away TEXT NOT NULL,
  fthg INTEGER,
  ftag INTEGER,
  ftr TEXT,                      -- H/D/A
  b365h REAL,
  b365d REAL,
  b365a REAL,
  avgh REAL,
  avgd REAL,
  avga REAL,
  PRIMARY KEY (league, season, date, home, away)
);

CREATE TABLE IF NOT EXISTS jingcai_match (
  match_id TEXT PRIMARY KEY,
  date TEXT,
  league TEXT,
  home TEXT,
  away TEXT,
  win_bonus REAL,
  draw_bonus REAL,
  lose_bonus REAL,
  result TEXT                    -- W/D/L
);

CREATE TABLE IF NOT EXISTS same_odds_history (
  league TEXT,
  win_bonus REAL,
  draw_bonus REAL,
  lose_bonus REAL,
  p_win REAL,                     -- 去水隐含主胜概率 0~1
  p_draw REAL,                    -- 去水隐含平局概率 0~1
  p_lose REAL,                    -- 去水隐含客胜概率 0~1
  result TEXT
);

CREATE TABLE IF NOT EXISTS prediction (
  match_id TEXT PRIMARY KEY,       -- 竞彩 matchId
  date TEXT,                       -- 比赛日期 YYYY-MM-DD
  league TEXT,                     -- 中文联赛名
  home TEXT, away TEXT,            -- 中文队名
  home_en TEXT, away_en TEXT,      -- 英文队名(供 track 回填赛果)
  pred_win REAL, pred_draw REAL, pred_lose REAL,
  impl_win REAL, impl_draw REAL, impl_lose REAL,
  win_bonus REAL, draw_bonus REAL, lose_bonus REAL,
  created_at TEXT,
  result TEXT                      -- 后填 W/D/L
);

CREATE INDEX IF NOT EXISTS idx_fixture_season ON fixture(league, season, date);
"""


class Store:
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = Path(db_path) if db_path else config.DB_PATH
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self):
        self.conn.executescript(SCHEMA)
        # 迁移:为旧 same_odds_history 表补去水概率列
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(same_odds_history)")}
        for col in ("p_win", "p_draw", "p_lose"):
            if col not in cols:
                self.conn.execute(
                    f"ALTER TABLE same_odds_history ADD COLUMN {col} REAL")
        self.conn.commit()

    # ---------- fixture 写入 ----------
    def upsert_fixtures(self, rows: List[dict]):
        """rows 每项含 league/season/date/home/away/fthg/ftag/ftr 与赔率字段。"""
        sql = """
        INSERT OR REPLACE INTO fixture
          (league, season, date, home, away, fthg, ftag, ftr,
           b365h, b365d, b365a, avgh, avgd, avga)
        VALUES
          (:league, :season, :date, :home, :away, :fthg, :ftag, :ftr,
           :b365h, :b365d, :b365a, :avgh, :avgd, :avga)
        """
        self.conn.executemany(sql, rows)
        self.conn.commit()

    # ---------- jingcai_match 写入 ----------
    def upsert_jingcai(self, rows: List[dict]):
        sql = """
        INSERT OR REPLACE INTO jingcai_match
          (match_id, date, league, home, away, win_bonus, draw_bonus, lose_bonus, result)
        VALUES
          (:match_id, :date, :league, :home, :away,
           :win_bonus, :draw_bonus, :lose_bonus, :result)
        """
        self.conn.executemany(sql, rows)
        self.conn.commit()

    # ---------- prediction(实盘前向测试) ----------
    def upsert_prediction(self, rows: List[dict]):
        sql = """
        INSERT OR REPLACE INTO prediction
          (match_id, date, league, home, away, home_en, away_en,
           pred_win, pred_draw, pred_lose, impl_win, impl_draw, impl_lose,
           win_bonus, draw_bonus, lose_bonus, created_at, result)
        VALUES
          (:match_id, :date, :league, :home, :away, :home_en, :away_en,
           :pred_win, :pred_draw, :pred_lose, :impl_win, :impl_draw, :impl_lose,
           :win_bonus, :draw_bonus, :lose_bonus, :created_at, :result)
        """
        self.conn.executemany(sql, rows)
        self.conn.commit()

    def list_predictions(self) -> List[sqlite3.Row]:
        cur = self.conn.execute("SELECT * FROM prediction ORDER BY date, match_id")
        return cur.fetchall()

    def backfill_result(self, match_id: str, result: str):
        self.conn.execute(
            "UPDATE prediction SET result=? WHERE match_id=?", (result, match_id))
        self.conn.commit()

    # ---------- same_odds_history(同奖回查真实库) ----------
    def insert_same_odds(self, rows: List[dict]):
        for r in rows:
            pw, pd, pl = implied_probs(r["win_bonus"], r["draw_bonus"], r["lose_bonus"])
            r["p_win"], r["p_draw"], r["p_lose"] = pw, pd, pl
        sql = ("INSERT INTO same_odds_history "
               "(league, win_bonus, draw_bonus, lose_bonus, p_win, p_draw, p_lose, result) "
               "VALUES (:league, :win_bonus, :draw_bonus, :lose_bonus, "
               ":p_win, :p_draw, :p_lose, :result)")
        self.conn.executemany(sql, rows)
        self.conn.commit()

    def query_same_odds(self, league: str, win: float, draw: float, lose: float,
                        bucket: float = PROB_BUCKET) -> Dict:
        """同奖回查:按去水隐含概率分桶匹配(欧赔/竞彩奖金通用),统计 W/D/L 分布。

        将查询三路赔率去水成隐含概率,在历史库中找落入同一概率桶(±bucket/2)的场次。
        """
        pw, pd, pl = implied_probs(win, draw, lose)
        half = bucket / 2.0
        cur = self.conn.execute(
            "SELECT result FROM same_odds_history WHERE league=? "
            "AND ABS(p_win - ?) < ? AND ABS(p_draw - ?) < ? AND ABS(p_lose - ?) < ?",
            (league, pw, half, pd, half, pl, half))
        rows = cur.fetchall()
        total = len(rows)
        if total == 0:
            return {"count": 0, "note": "无匹配历史同奖记录"}
        w = sum(1 for (r,) in rows if r == "W")
        d = sum(1 for (r,) in rows if r == "D")
        l = sum(1 for (r,) in rows if r == "L")
        return {
            "count": total,
            "win_rate": round(w / total * 100, 2),
            "draw_rate": round(d / total * 100, 2),
            "lose_rate": round(l / total * 100, 2),
        }

    # ---------- fixture 查询(回测用) ----------
    def fixtures(self, league: str, season: str) -> List[sqlite3.Row]:
        """按日期升序返回某联赛某赛季全部赛果。"""
        cur = self.conn.execute(
            "SELECT * FROM fixture WHERE league=? AND season=? ORDER BY date, home",
            (league, season),
        )
        return cur.fetchall()

    def league_seasons(self) -> List[tuple]:
        """返回 (league, season) 去重列表。"""
        cur = self.conn.execute(
            "SELECT DISTINCT league, season FROM fixture ORDER BY league, season")
        return [(r["league"], r["season"]) for r in cur.fetchall()]

    def count_fixtures(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM fixture").fetchone()[0]

    def close(self):
        self.conn.close()
