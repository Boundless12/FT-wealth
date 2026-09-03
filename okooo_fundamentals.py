"""从自建 okooo 历史库(same_odds_history)重建基本面,供实盘预测使用。

替代 football-data.org 作为基本面来源:覆盖全部 69 联赛,中文队名直接匹配 sporttery。
"""
from collections import defaultdict

import backtest
import config
from store import Store

_FTR = {"W": "H", "D": "D", "L": "A"}


def _season_start_year(date: str) -> int:
    """比赛日所属赛季起始年(8 月起算,如 2025-09 属 2025,2025-02 属 2024)。"""
    y = int(date[:4])
    return y if int(date[5:7]) >= 8 else y - 1


def build_state(rows):
    """rows: result_rows 返回行(date/home/away/fthg/ftag/result)。重建 state + h2h。

    按日期升序回放,TeamState 累积积分/进球/近6场;h2h 用 frozenset((home,away)) 键。
    每队按 _season_start_year(date) 分赛季建 TeamState,赛季切换重置积分/进球/近6场。
    """
    state = {}
    season_of = {}
    h2h = defaultdict(list)
    for r in sorted(rows, key=lambda x: (x["date"], x["home"], x["away"])):
        if r["fthg"] is None or r["home"] is None:
            continue
        home, away = r["home"], r["away"]
        season = _season_start_year(r["date"])
        hs = backtest.get_season_state(state, season_of, home, season)
        as_ = backtest.get_season_state(state, season_of, away, season)
        hs.update(r["fthg"], r["ftag"], True)
        as_.update(r["fthg"], r["ftag"], False)
        h2h[frozenset((home, away))].append((home, away, _FTR.get(r["result"], "D")))
    return state, h2h


def prior_season_points(rows):
    """上一年度(赛季起始年倒数第二)各队积分,用于历史实力差。"""
    if not rows:
        return {}
    seasons = sorted({_season_start_year(r["date"]) for r in rows})
    if len(seasons) < 2:
        return {}
    prior = seasons[-2]
    pts = defaultdict(int)
    for r in rows:
        if _season_start_year(r["date"]) != prior or r["result"] is None:
            continue
        if r["result"] == "W":
            pts[r["home"]] += 3
        elif r["result"] == "D":
            pts[r["home"]] += 1
            pts[r["away"]] += 1
        elif r["result"] == "L":
            pts[r["away"]] += 3
    return dict(pts)


def fundamentals_for(store: Store, league: str) -> dict:
    """某联赛基本面:{state, h2h, prior_pts}。

    杯赛族(欧冠/欧联/欧协联)按队名跨族聚合历史,避免「fixture 在欧联但历史在欧冠」漏数。
    """
    fam = config.cup_family(league)
    if fam:
        rows = store.result_rows_multi(config.CUP_FAMILIES[fam])
    else:
        rows = store.result_rows(league)
    state, h2h = build_state(rows)
    return {"state": state, "h2h": h2h, "prior_pts": prior_season_points(rows)}
