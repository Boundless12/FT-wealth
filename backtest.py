"""轨A 回测引擎:用 football-data.co.uk 历史赛果+赔率,重建 TeamBasicData,
客观映射题材因子,调用 football_prob 核心模型,产出预测记录并评估指标。

仅用当日之前的数据(无前视):逐场按日期推进,预测后再更新球队状态。

拆成两层:
  build_contexts(): 与模型参数无关,重建每场的 TeamBasicData/题材因子/赔率,只算一次。
  evaluate_contexts(): 与模型参数相关,可对不同权重/系数反复评估。
"""
import argparse
from collections import defaultdict

import football_prob as fp
from store import Store
import config
import metrics


def clamp(x, lo=0.0, hi=10.0):
    return max(lo, min(hi, x))


def prior_season(s: str) -> str:
    return f"{int(s[:2]) - 1:02d}{int(s[2:]) - 1:02d}"


def season_points(store: Store, league: str, season: str) -> dict:
    """某联赛某赛季各队最终积分(用于上赛季历史实力差)。"""
    pts = defaultdict(int)
    for r in store.fixtures(league, season):
        if r["ftr"] == "H":
            pts[r["home"]] += 3
        elif r["ftr"] == "D":
            pts[r["home"]] += 1
            pts[r["away"]] += 1
        elif r["ftr"] == "A":
            pts[r["away"]] += 3
    return dict(pts)


class TeamState:
    __slots__ = ("points", "gf", "ga", "gp", "recent")

    def __init__(self):
        self.points = 0
        self.gf = 0
        self.ga = 0
        self.gp = 0
        self.recent = []  # 最近场次在前

    def update(self, fthg, ftag, is_home):
        if is_home:
            gf, ga = fthg, ftag
            if fthg > ftag:
                self.points += 3
                res = "W"
            elif fthg == ftag:
                self.points += 1
                res = "D"
            else:
                res = "L"
        else:
            gf, ga = ftag, fthg
            if ftag > fthg:
                self.points += 3
                res = "W"
            elif ftag == fthg:
                self.points += 1
                res = "D"
            else:
                res = "L"
        self.gf += gf
        self.ga += ga
        self.gp += 1
        self.recent.insert(0, res)


def get_season_state(state: dict, season_of: dict, team: str, season: int) -> TeamState:
    """取某队当前赛季状态;赛季切换时重置(每季独立 points/gp/recent)。

    state 存 team -> TeamState(当前赛季),season_of 存 team -> 赛季起始年。
    """
    if season_of.get(team) != season:
        state[team] = TeamState()
        season_of[team] = season
    return state[team]


def make_team_data(name, st: TeamState, hist_diff: float,
                   is_cup_match: bool = False) -> fp.TeamBasicData:
    avg_gf = st.gf / st.gp if st.gp else 1.5
    avg_ga = st.ga / st.gp if st.gp else 1.0
    return fp.TeamBasicData(
        team_name=name,
        league_point=st.points,
        avg_goals_for=avg_gf,
        avg_goals_against=avg_ga,
        last6=st.recent[:6],
        is_cup_match=is_cup_match,
        league_round=st.gp + 1,
        historical_point_diff=hist_diff,
    )


def h2h_score(history, home, away) -> float:
    """交锋往绩分,5 中立。历史对阵不足 2 场则中性。"""
    if len(history) < 2:
        return 5.0
    hw = aw = 0
    for h, a, ftr in history:
        if ftr == "H":
            if h == home:
                hw += 1
            else:
                aw += 1
        elif ftr == "A":
            if a == home:
                hw += 1
            else:
                aw += 1
    return clamp(5 + 2 * (hw - aw), 0, 10)


def standings_rank(state, team):
    """按积分(再净胜球,再队名)排序,返回 1-based 排名。"""
    items = sorted(state.items(), key=lambda kv: (-kv[1].points, -(kv[1].gf - kv[1].ga), kv[0]))
    for i, (name, _) in enumerate(items, 1):
        if name == team:
            return i
    return len(items)


def team_motivation(rank, n_teams):
    if rank <= 2:
        return 8.0   # 争冠
    if rank <= 4:
        return 7.0   # 欧战/上游
    if rank >= n_teams - 2:
        return 7.0   # 保级
    return 5.0


def build_theme(home, away, h_state, a_state, h2h_hist, state, away_state=None,
                league_bonus=0.0):
    """客观题材因子:实力←积分差、状态←近6场、战意←排名、交锋←历史对阵。

    state 为主队所在联赛的状态表;away_state 为客队所在联赛状态表,默认同 state。
    用于杯赛跨联赛场次时,客队排名在其自身联赛内计算。
    league_bonus:联赛强度先验增量(杯赛两队国内联赛强度差×权重),默认 0。
    """
    away_state = away_state if away_state is not None else state
    pdiff = h_state.points - a_state.points
    strength = clamp(5 + pdiff / 10.0 + league_bonus, 0, 10)
    h6 = fp.StaticModel.six_game_score(h_state.recent[:6])
    a6 = fp.StaticModel.six_game_score(a_state.recent[:6])
    form = clamp(5 + (h6 - a6) / 3.0, 0, 10)
    h2h_val = h2h_score(h2h_hist, home, away)
    hm = team_motivation(standings_rank(state, home), len(state))
    am = team_motivation(standings_rank(away_state, away), len(away_state))
    motivation = clamp(5 + (hm - am), 0, 10)
    return fp.MatchThemeFactor(strength, form, h2h_val, motivation)


def build_contexts(store: Store, league: str, season: str) -> list:
    """重建单赛季每场预测所需输入(与模型参数无关)。"""
    fixtures = store.fixtures(league, season)
    if not fixtures:
        return []
    prior_pts = season_points(store, league, prior_season(season))

    state = {}
    h2h = defaultdict(list)
    contexts = []

    for r in fixtures:
        home, away = r["home"], r["away"]
        h_state = state.setdefault(home, TeamState())
        a_state = state.setdefault(away, TeamState())

        hist_diff = prior_pts.get(home, 0) - prior_pts.get(away, 0)
        home_data = make_team_data(home, h_state, hist_diff)
        away_data = make_team_data(away, a_state, 0.0)

        theme = build_theme(home, away, h_state, a_state,
                            h2h[frozenset((home, away))], state)

        odds = None
        if r["b365h"] and r["b365d"] and r["b365a"]:
            odds = (r["b365h"], r["b365d"], r["b365a"])
        elif r["avgh"] and r["avgd"] and r["avga"]:
            odds = (r["avgh"], r["avgd"], r["avga"])

        contexts.append({
            "league": league, "date": r["date"], "home": home, "away": away,
            "home_data": home_data, "away_data": away_data, "theme": theme,
            "odds": odds, "result": r["ftr"],
        })

        h_state.update(r["fthg"], r["ftag"], True)
        a_state.update(r["fthg"], r["ftag"], False)
        h2h[frozenset((home, away))].append((home, away, r["ftr"]))

    return contexts


def evaluate_contexts(contexts, weights: dict = None, theme_params: dict = None) -> list:
    """对给定模型参数,把 contexts 跑成预测记录。"""
    records = []
    for c in contexts:
        if not c["odds"]:
            continue
        report = fp.calc_match_total_prob(
            c["home_data"], c["away_data"], c["theme"], fp.MatchOdds(*c["odds"]),
            c["league"], db=None, weights=weights, theme_params=theme_params)
        fusion = report["fusion_fundamental_prob"]
        implied = report["odds_analysis"]
        records.append({
            "date": c["date"], "home": c["home"], "away": c["away"],
            "pred": {k: fusion[k] / 100.0 for k in ("win", "draw", "lose")},
            "implied": {k: implied[k] / 100.0 for k in ("win", "draw", "lose")},
            "odds": {"win": c["odds"][0], "draw": c["odds"][1], "lose": c["odds"][2]},
            "result": c["result"],
        })
    return records


def backtest(store: Store, league: str, season: str,
             weights: dict = None, theme_params: dict = None) -> list:
    """回测单联赛单赛季,返回预测记录列表。"""
    return evaluate_contexts(build_contexts(store, league, season), weights, theme_params)


def uniform_records(records):
    return [{**r, "pred": {"win": 1/3, "draw": 1/3, "lose": 1/3}} for r in records]


def implied_records(records):
    return [{**r, "pred": r["implied"]} for r in records]


def report(name, records):
    print(f"\n== {name} ({len(records)} 场) ==")
    print(f"  Brier    : {metrics.brier(records):.4f}  (均匀基线 {metrics.brier(uniform_records(records)):.4f})")
    print(f"  LogLoss  : {metrics.logloss(records):.4f}  (均匀基线 {metrics.logloss(uniform_records(records)):.4f})")
    print(f"  命中率   : {metrics.accuracy(records):.2%}")
    roi0 = metrics.value_roi(records, 0.0)
    roi5 = metrics.value_roi(records, 0.05)
    nb = len(metrics.value_bets(records, 0.0))
    if roi0 is not None:
        print(f"  价值注(阈0)  : {nb} 注, ROI {roi0:.2%}")
    else:
        print("  价值注(阈0)  : 无")
    if roi5 is not None:
        print(f"  价值注(阈5pp): ROI {roi5:.2%}")


def main():
    ap = argparse.ArgumentParser(description="轨A 回测")
    ap.add_argument("--league", default="E0", help="目录代码,如 E0")
    ap.add_argument("--seasons", default=None,
                    help="逗号分隔赛季码,如 1920,2021,2122;默认该联赛全部已落库赛季")
    args = ap.parse_args()

    store = Store()
    if args.seasons:
        seasons = [s.strip() for s in args.seasons.split(",") if s.strip()]
    else:
        seasons = [s for (l, s) in store.league_seasons() if l == args.league]

    all_records = []
    for season in seasons:
        recs = backtest(store, args.league, season)
        print(f"{args.league} {season}: {len(recs)} 场可回测")
        all_records.extend(recs)

    store.close()

    if not all_records:
        print("无数据")
        return

    report("模型", all_records)
    report("赔率隐含(市场基线)", implied_records(all_records))
    print("\n校准(模型,按预测概率分桶, 平均预测 vs 实际频率):")
    for avg_p, avg_t, n in metrics.calibration(all_records):
        print(f"  p~{avg_p:.2f} 实际{avg_t:.2f}  n={n}")


if __name__ == "__main__":
    main()
