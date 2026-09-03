"""okooo walk-forward 回测:全库按日期逐日推进,严格无前视,产出分联赛/杯赛基线。

无前视:每场预测只用「该场之前」累积的球队状态;预测后再写入该场结果。
评估仅含 8878 有欧赔场次;欧赔(win_bonus/draw_bonus/lose_bonus)作市场基线。

用法:
  python backtest_okooo.py                 # 全库 69 联赛
  python backtest_okooo.py --leagues 英超,欧冠   # 指定子集
"""
import argparse
from collections import Counter, defaultdict

import football_prob as fp
import backtest
import config
import metrics
from store import Store
from okooo_fundamentals import _season_start_year


def result_from_score(fthg, ftag) -> str:
    """由全场比分推导 H/D/A。"""
    if fthg > ftag:
        return "H"
    if fthg < ftag:
        return "A"
    return "D"


def season_points_table(rows) -> dict:
    """{赛季起始年: {队名: 积分}},逐赛季累计(用于历史实力差,无前视)。"""
    table = defaultdict(lambda: defaultdict(int))
    for r in rows:
        if r["fthg"] is None or r["home"] is None:
            continue
        season = _season_start_year(r["date"])
        res = result_from_score(r["fthg"], r["ftag"])
        if res == "H":
            table[season][r["home"]] += 3
        elif res == "D":
            table[season][r["home"]] += 1
            table[season][r["away"]] += 1
        else:
            table[season][r["away"]] += 3
    return {s: dict(t) for s, t in table.items()}


def build_team_league(store) -> dict:
    """队名 -> 国内联赛(okooo 名)。某队出现在多个国内联赛时取场次最多者。"""
    team_counts = defaultdict(Counter)
    for lg in store.history_leagues():
        if config.is_cup_league(lg):
            continue
        for r in store.result_rows(lg):
            team_counts[r["home"]][lg] += 1
            team_counts[r["away"]][lg] += 1
    return {t: c.most_common(1)[0][0] for t, c in team_counts.items()}


def build_group_records(rows, is_cup: bool, team_league=None, league_weight=0.0) -> list:
    """对一组已按日期升序的赛果行做 walk-forward 回测,返回预测记录列表。

    rows 每行含 league/date/home/away/fthg/ftag/result/win_bonus/...。
    同组(杯赛族或单一联赛)共享球队状态,按日期推进,预测先于更新,严格无前视。
    team_league:队名→国内联赛映射(联赛强度先验);league_weight:强度差权重(0=关闭)。
    """
    if not rows:
        return []
    pts_by_season = season_points_table(rows)
    state = {}
    season_of = {}
    h2h = defaultdict(list)
    records = []

    for r in rows:
        if r["fthg"] is None or r["home"] is None:
            continue
        home, away = r["home"], r["away"]
        season = _season_start_year(r["date"])
        hs = backtest.get_season_state(state, season_of, home, season)
        as_ = backtest.get_season_state(state, season_of, away, season)

        prior = pts_by_season.get(season - 1, {})
        hist_diff = prior.get(home, 0) - prior.get(away, 0)
        home_data = backtest.make_team_data(home, hs, hist_diff, is_cup)
        away_data = backtest.make_team_data(away, as_, 0.0, is_cup)

        league_bonus = 0.0
        if team_league:
            hl = team_league.get(home, "")
            al = team_league.get(away, "")
            league_bonus = league_weight * (config.league_strength(hl) - config.league_strength(al))
        theme = backtest.build_theme(
            home, away, hs, as_, h2h[frozenset((home, away))], state,
            league_bonus=league_bonus)

        # 有欧赔才评估;无欧赔场次仅推进状态(不参与指标)
        if r["win_bonus"] and r["draw_bonus"] and r["lose_bonus"]:
            odds = fp.MatchOdds(r["win_bonus"], r["draw_bonus"], r["lose_bonus"])
            report = fp.calc_match_total_prob(
                home_data, away_data, theme, odds, r["league"], db=None)
            fusion = report["fusion_fundamental_prob"]
            implied = report["odds_analysis"]
            records.append({
                "league": r["league"], "date": r["date"], "home": home, "away": away,
                "pred": {k: fusion[k] / 100.0 for k in ("win", "draw", "lose")},
                "implied": {k: implied[k] / 100.0 for k in ("win", "draw", "lose")},
                "odds": {"win": r["win_bonus"], "draw": r["draw_bonus"],
                         "lose": r["lose_bonus"]},
                "result": result_from_score(r["fthg"], r["ftag"]),
            })

        # 预测后更新状态(严格无前视)
        hs.update(r["fthg"], r["ftag"], True)
        as_.update(r["fthg"], r["ftag"], False)
        h2h[frozenset((home, away))].append(
            (home, away, result_from_score(r["fthg"], r["ftag"])))

    return records


def _processing_groups(leagues):
    """把请求联赛分成处理组:杯赛族整族合并(共享球队状态),其余各自独立。

    返回 [(组内联赛列表, is_cup), ...]。
    """
    groups = []
    seen = set()
    standalone = []
    for lg in leagues:
        fam = config.cup_family(lg)
        if fam:
            if fam not in seen:
                seen.add(fam)
                groups.append((list(config.CUP_FAMILIES[fam]), True))
        else:
            standalone.append(lg)
    for lg in standalone:
        groups.append(([lg], config.is_cup_league(lg)))
    return groups


def _report_group(name, records):
    if not records:
        print(f"\n== {name} (0 场) ==")
        return
    backtest.report(name, records)


def main():
    ap = argparse.ArgumentParser(description="okooo walk-forward 回测")
    ap.add_argument("--leagues", default=None,
                    help="逗号分隔联赛名子集;默认全库")
    ap.add_argument("--league-weight", type=float, default=0.0,
                    help="联赛强度先验权重(0=关闭,P2 调参)")
    args = ap.parse_args()

    store = Store()
    if args.leagues:
        leagues = [l.strip() for l in args.leagues.split(",") if l.strip()]
    else:
        leagues = store.history_leagues()

    team_league = build_team_league(store) if args.league_weight else None

    requested = set(leagues)
    all_records = []
    by_league = defaultdict(list)
    for lgs, is_cup in _processing_groups(leagues):
        rows = store.result_rows_multi(lgs)
        for r in build_group_records(rows, is_cup, team_league, args.league_weight):
            if r["league"] in requested:
                by_league[r["league"]].append(r)
                all_records.append(r)
    store.close()

    if not all_records:
        print("无可评估场次")
        return

    # 总体 + 市场基线
    _report_group("总体(全联赛)", all_records)
    _report_group("总体·市场基线(赔率隐含)", backtest.implied_records(all_records))
    print("\n校准(模型,按预测概率分桶, 平均预测 vs 实际频率):")
    for avg_p, avg_t, n in metrics.calibration(all_records):
        print(f"  p~{avg_p:.2f} 实际{avg_t:.2f}  n={n}")

    # 国内 vs 杯赛
    league_recs = [r for r in all_records if not config.is_cup_league(r["league"])]
    cup_recs = [r for r in all_records if config.is_cup_league(r["league"])]
    _report_group("国内联赛", league_recs)
    _report_group("国内联赛·市场基线", backtest.implied_records(league_recs))
    _report_group("杯赛", cup_recs)
    _report_group("杯赛·市场基线", backtest.implied_records(cup_recs))

    # 分联赛
    print("\n== 分联赛 (n=可评估场次) ==")
    print(f"  {'联赛':<12s} {'类型':<4s} {'n':>5s}  "
          f"{'模型Brier':>10s} {'模型命中':>8s} {'市场Brier':>10s} {'市场命中':>8s} {'价值ROI':>8s}")
    for league in sorted(by_league, key=lambda l: -len(by_league[l])):
        recs = by_league[league]
        if not recs:
            continue
        tag = "杯赛" if config.is_cup_league(league) else "联赛"
        imp = backtest.implied_records(recs)
        roi = metrics.value_roi(recs, 0.0)
        roi_s = f"{roi:.2%}" if roi is not None else "无"
        print(f"  {league:<12s} {tag:<4s} {len(recs):>5d}  "
              f"{metrics.brier(recs):>10.4f} {metrics.accuracy(recs):>8.2%} "
              f"{metrics.brier(imp):>10.4f} {metrics.accuracy(imp):>8.2%} {roi_s:>8s}")

    # 思路3: 价值注方向过滤对比
    print("\n== 价值注方向过滤(思路3: 全部 vs 仅热门) ==")
    def _roi_line(name, recs):
        for thr in (0.0, 0.05):
            a = metrics.value_roi(recs, thr)
            f = metrics.value_roi(recs, thr, favorite_only=True)
            an = len(metrics.value_bets(recs, thr))
            fn = len(metrics.value_bets(recs, thr, favorite_only=True))
            a_s = f"{a:.2%}" if a is not None else "无"
            f_s = f"{f:.2%}" if f is not None else "无"
            print(f"  {name} 阈{thr:+.2f}: 全部 {an:5d} 注 ROI {a_s:>7s}  |  "
                  f"仅热门 {fn:5d} 注 ROI {f_s:>7s}")
    _roi_line("总体", all_records)
    _roi_line("国内", league_recs)
    _roi_line("杯赛", cup_recs)


if __name__ == "__main__":
    main()
