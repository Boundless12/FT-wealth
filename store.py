"""SQLite 持久化:建表、upsert、查询。"""
import sqlite3
from pathlib import Path
from typing import List, Dict, Optional, Iterator

import config

# 同奖回查:去水隐含概率分桶步长(0.05 约对应竞彩奖金量化粒度)
PROB_BUCKET = 0.05
WIDE_BUCKET = 0.10   # 默认桶样本不足时放宽到的桶宽
MIN_SAMPLES = 10     # 默认桶样本低于此值则自动放宽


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
  match_id TEXT PRIMARY KEY,      -- okooo 全局 match_id,幂等 upsert 键
  date TEXT,                      -- 比赛日期 YYYY-MM-DD
  league TEXT,
  home TEXT,                      -- 中文主队名(okooo 开奖页)
  away TEXT,                      -- 中文客队名
  fthg INTEGER,                   -- 全场主队进球
  ftag INTEGER,                   -- 全场客队进球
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

CREATE TABLE IF NOT EXISTS opening_odds (
  match_id TEXT PRIMARY KEY,      -- join same_odds_history.match_id
  provider_id INTEGER,            -- 14=威廉希尔
  open_h REAL, open_d REAL, open_a REAL,    -- 初盘 胜/平/负
  close_h REAL, close_d REAL, close_a REAL, -- 终盘 胜/平/负
  n INTEGER,                      -- 赔率变化快照数
  timeline TEXT,                  -- 完整变化序列 JSON(初→终)
  fetched_at TEXT
);
"""


class Store:
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = Path(db_path) if db_path else config.DB_PATH
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self):
        self.conn.executescript(SCHEMA)
        # 迁移:为旧 same_odds_history 表补去水概率/队名/比分列
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(same_odds_history)")}
        for col, typ in (("p_win", "REAL"), ("p_draw", "REAL"), ("p_lose", "REAL"),
                         ("home", "TEXT"), ("away", "TEXT"),
                         ("fthg", "INTEGER"), ("ftag", "INTEGER")):
            if col not in cols:
                self.conn.execute(
                    f"ALTER TABLE same_odds_history ADD COLUMN {col} {typ}")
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
        sql = ("INSERT OR REPLACE INTO same_odds_history "
               "(match_id, date, league, home, away, fthg, ftag, "
               "win_bonus, draw_bonus, lose_bonus, p_win, p_draw, p_lose, result) "
               "VALUES (:match_id, :date, :league, :home, :away, :fthg, :ftag, "
               ":win_bonus, :draw_bonus, :lose_bonus, :p_win, :p_draw, :p_lose, :result)")
        self.conn.executemany(sql, rows)
        self.conn.commit()

    def upsert_team_score(self, rows: List[dict]):
        """补全队名+全场比分:按 match_id 幂等,不覆盖已有欧赔列。"""
        sql = ("INSERT INTO same_odds_history "
               "(match_id, date, league, home, away, fthg, ftag, result) "
               "VALUES (:match_id, :date, :league, :home, :away, :fthg, :ftag, :result) "
               "ON CONFLICT(match_id) DO UPDATE SET "
               "home=excluded.home, away=excluded.away, "
               "fthg=excluded.fthg, ftag=excluded.ftag, "
               "league=excluded.league, result=excluded.result")
        self.conn.executemany(sql, rows)
        self.conn.commit()

    def result_rows(self, league: str) -> List[sqlite3.Row]:
        """某联赛按日期升序的赛果行(含队名+全场比分+欧赔),供基本面重建与回测。"""
        cur = self.conn.execute(
            "SELECT date, home, away, fthg, ftag, result, "
            "win_bonus, draw_bonus, lose_bonus FROM same_odds_history "
            "WHERE league=? AND fthg IS NOT NULL AND home IS NOT NULL "
            "ORDER BY date, home, away", (league,))
        return cur.fetchall()

    def result_rows_multi(self, leagues: List[str]) -> List[sqlite3.Row]:
        """多个联赛按日期升序的赛果行(含 league 列),供杯赛族跨联赛合并。"""
        if not leagues:
            return []
        ph = ",".join("?" for _ in leagues)
        cur = self.conn.execute(
            f"SELECT league, date, home, away, fthg, ftag, result, "
            f"win_bonus, draw_bonus, lose_bonus FROM same_odds_history "
            f"WHERE league IN ({ph}) AND fthg IS NOT NULL AND home IS NOT NULL "
            f"ORDER BY date, home, away", leagues)
        return cur.fetchall()

    def history_leagues(self) -> List[str]:
        """same_odds_history 中所有有赛果的联赛名(去重,按名排序)。"""
        cur = self.conn.execute(
            "SELECT DISTINCT league FROM same_odds_history "
            "WHERE fthg IS NOT NULL ORDER BY league")
        return [r["league"] for r in cur.fetchall()]

    # ---------- opening_odds(初盘,幂等续抓) ----------
    def insert_opening_odds(self, rows: List[dict]):
        """幂等 upsert 初盘(威廉希尔初盘+终盘+变化序列)。"""
        sql = ("INSERT OR REPLACE INTO opening_odds "
               "(match_id, provider_id, open_h, open_d, open_a, "
               "close_h, close_d, close_a, n, timeline, fetched_at) "
               "VALUES (:match_id, :provider_id, :open_h, :open_d, :open_a, "
               ":close_h, :close_d, :close_a, :n, :timeline, :fetched_at)")
        self.conn.executemany(sql, rows)
        self.conn.commit()

    def opening_odds_missing_ids(self, limit: int) -> List[sqlite3.Row]:
        """有欧赔但尚未抓初盘的场次(按日期降序),供续抓跳过已抓。"""
        cur = self.conn.execute(
            "SELECT s.match_id, s.date, s.home, s.away, "
            "s.win_bonus, s.draw_bonus, s.lose_bonus, s.result "
            "FROM same_odds_history s LEFT JOIN opening_odds o "
            "ON s.match_id = o.match_id "
            "WHERE s.win_bonus IS NOT NULL AND o.match_id IS NULL "
            "ORDER BY s.date DESC LIMIT ?", (limit,))
        return cur.fetchall()

    def opening_odds_count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM opening_odds").fetchone()[0]

    def latest_result_date(self) -> Optional[str]:
        """same_odds_history 中最新有赛果的比赛日期(YYYY-MM-DD),空库返回 None。"""
        cur = self.conn.execute(
            "SELECT MAX(date) FROM same_odds_history WHERE fthg IS NOT NULL")
        row = cur.fetchone()
        return row[0] if row else None

    def query_same_odds(self, league: str, win: float, draw: float, lose: float,
                        bucket: float = PROB_BUCKET,
                        min_samples: int = MIN_SAMPLES) -> Dict:
        """同奖回查:按去水隐含概率分桶匹配(欧赔/竞彩奖金通用),统计 W/D/L 分布。

        将查询三路赔率去水成隐含概率,在历史库中找落入同一概率桶(±bucket/2)的场次。
        若默认桶样本数 < min_samples,自动放宽到 WIDE_BUCKET 再查,并在结果里带上
        实际使用的桶宽(bucket 字段)。
        """
        pw, pd, pl = implied_probs(win, draw, lose)
        # 候选桶宽:先请求值,再(更宽时)放宽值;先窄后宽,命中阈值即返回
        buckets = [bucket]
        if WIDE_BUCKET > bucket:
            buckets.append(WIDE_BUCKET)
        last = None
        for b in buckets:
            half = b / 2.0
            cur = self.conn.execute(
                "SELECT result FROM same_odds_history WHERE league=? "
                "AND ABS(p_win - ?) < ? AND ABS(p_draw - ?) < ? AND ABS(p_lose - ?) < ?",
                (league, pw, half, pd, half, pl, half))
            rows = cur.fetchall()
            total = len(rows)
            if total == 0:
                last = {"count": 0, "bucket": round(b, 2),
                        "note": "无匹配历史同奖记录"}
                continue
            w = sum(1 for (r,) in rows if r == "W")
            d = sum(1 for (r,) in rows if r == "D")
            l = sum(1 for (r,) in rows if r == "L")
            res = {
                "count": total,
                "win_rate": round(w / total * 100, 2),
                "draw_rate": round(d / total * 100, 2),
                "lose_rate": round(l / total * 100, 2),
                "bucket": round(b, 2),
            }
            last = res
            if total >= min_samples:
                return res
        return last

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
