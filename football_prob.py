"""
国内竞彩足球 & 传统足彩(14场/任选9场)概率计算工具
理论来源:《足球财富 欧赔与亚盘足彩研究 第二卷》
可使用理论模块:
1. 赔率/奖金 概率、返还率换算(竞彩专用)
2. 埃罗积分预测法(带赛季初历史实力差修正,杯赛自动屏蔽)
3. 进球率预测法
4. 六场预测法(W=3 D=1 L=0计分)
5. 题材打分引擎:联赛四阶段权重(联赛初期/中期/争冠/保级)
6. 记忆同奖回查(内存sqlite模拟历史库,竞彩奖金匹配历史赛果)
7. 多模型加权融合输出综合概率
8. 价值分析:基本面计算概率 vs 竞彩奖金隐含概率
9. 风险标记汇总
注意:彩票仅娱乐,模型输出仅为数学推演,不构成投注建议
传统足彩无奖金时,仅输出基本面模型结果,跳过赔率相关计算
"""
import itertools
import math
import sqlite3
from dataclasses import dataclass
from typing import List, Dict, Optional

# ===================== 数据结构定义 =====================
@dataclass
class TeamBasicData:
    """球队基础数据"""
    team_name: str
    league_point: int  # 当前联赛积分
    avg_goals_for: float  # 场均进球
    avg_goals_against: float  # 场均失球
    last6: List[str]  # 近6场赛果,取值 "W","D","L"
    is_cup_match: bool  # 是否杯赛 True=杯赛
    league_round: int  # 当前联赛轮次 1~38
    historical_point_diff: float = 0.0  # 主队相对客队的历史实力差(赛季初修正埃罗)

@dataclass
class MatchOdds:
    """竞彩奖金数据;传统足彩此字段传None"""
    win_bonus: Optional[float]  # 胜奖金
    draw_bonus: Optional[float]  # 平奖金
    lose_bonus: Optional[float]  # 负奖金

@dataclass
class MatchThemeFactor:
    """题材打分因子"""
    strength_diff_score: float  # 实力分 0~10
    recent_form_score: float  # 近期状态分 0~10
    h2h_score: float  # 交锋往绩分 0~10
    motivation_score: float  # 战意(争冠/保级)分 0~10

# ===================== 工具计算类 =====================
class OddsMath:
    """赔率、返还率、概率换算,竞彩使用,传统足彩跳过"""
    @staticmethod
    def calc_return_rate(win: float, draw: float, lose: float) -> float:
        """计算返还率"""
        reciprocal = 1.0 / win + 1.0 / draw + 1.0 / lose
        return 1.0 / reciprocal

    @staticmethod
    def odds_implied_prob(win: float, draw: float, lose: float) -> Dict[str, float]:
        """剥离抽水,计算奖金隐含真实概率"""
        rr = OddsMath.calc_return_rate(win, draw, lose)
        p_win = rr / win
        p_draw = rr / draw
        p_lose = rr / lose
        total = p_win + p_draw + p_lose
        # 归一化(理论上 total 已≈1,此步冗余但保证稳健)
        return {
            "win": round(p_win / total * 100, 2),
            "draw": round(p_draw / total * 100, 2),
            "lose": round(p_lose / total * 100, 2),
            "return_rate": round(rr * 100, 2)
        }

    @staticmethod
    def margin(win: float, draw: float, lose: float) -> float:
        """抽水率(利润率)= 1 − 1/S,S=Σ(1/o_i)。返回百分比。"""
        s = 1.0 / win + 1.0 / draw + 1.0 / lose
        return round((1.0 - 1.0 / s) * 100, 2)

    @staticmethod
    def true_odds(win: float, draw: float, lose: float) -> Dict[str, float]:
        """真实赔率 = o_i × S(去水后的公平赔率)。"""
        s = 1.0 / win + 1.0 / draw + 1.0 / lose
        return {
            "win": round(win * s, 4),
            "draw": round(draw * s, 4),
            "lose": round(lose * s, 4),
        }

class StaticModel:
    """静态模型:埃罗、进球率、六场预测"""
    @staticmethod
    def elo_predict(home: TeamBasicData, away: TeamBasicData) -> Dict[str, float]:
        """埃罗预测法,杯赛直接返回None;赛季初叠加历史实力差修正"""
        if home.is_cup_match or away.is_cup_match:
            return {"win": None, "draw": None, "lose": None, "note": "杯赛,埃罗模型不适用"}
        raw_diff = home.league_point - away.league_point
        # 赛季前6轮,当前积分噪音大,按50/50融合历史实力差
        if home.league_round <= 6:
            point_diff = raw_diff * 0.5 + home.historical_point_diff * 0.5
        else:
            point_diff = raw_diff

        win_p = 44.8 + 0.53 * point_diff
        lose_p = 24.5 - 0.39 * point_diff
        draw_p = 100.0 - win_p - lose_p
        # 限制概率区间0~100
        win_p = max(0.0, min(100.0, win_p))
        lose_p = max(0.0, min(100.0, lose_p))
        draw_p = max(0.0, min(100.0, draw_p))
        sum_val = win_p + draw_p + lose_p
        return {
            "win": round(win_p / sum_val * 100, 2),
            "draw": round(draw_p / sum_val * 100, 2),
            "lose": round(lose_p / sum_val * 100, 2),
            "point_diff": point_diff
        }

    @staticmethod
    def six_game_score(record: List[str]) -> int:
        """六场预测计分 W=3 D=1 L=0"""
        s = 0
        for res in record:
            if res == "W":
                s += 3
            elif res == "D":
                s += 1
        return s

    @staticmethod
    def six_game_predict(home: TeamBasicData, away: TeamBasicData) -> Dict[str, float]:
        """六场预测模型输出概率"""
        h_score = StaticModel.six_game_score(home.last6)
        a_score = StaticModel.six_game_score(away.last6)
        diff = h_score - a_score
        # 参照书中英超意甲统计做概率映射,正负对称
        if diff >= 6:
            hw, dw, aw = 60, 25, 15
        elif diff == 5:
            hw, dw, aw = 52, 30, 18
        elif 2 <= diff <= 4:
            hw, dw, aw = 48, 28, 24
        elif diff in (0, 1):
            hw, dw, aw = 42, 35, 23
        elif diff in (-1, -2):
            hw, dw, aw = 23, 35, 42
        elif diff in (-3, -4):
            hw, dw, aw = 24, 28, 48
        elif diff == -5:
            hw, dw, aw = 18, 30, 52
        else:  # diff <= -6
            hw, dw, aw = 15, 25, 60
        return {"win": hw, "draw": dw, "lose": aw,
                "h6_score": h_score, "a6_score": a_score, "diff": diff}

    @staticmethod
    def goal_rate_predict(home: TeamBasicData, away: TeamBasicData) -> Dict[str, float]:
        """进球率预测法,联赛小于11轮标记警告"""
        h_gr = home.avg_goals_for
        a_gr = away.avg_goals_for
        diff_goal = h_gr - a_gr
        warn_note = ""
        if home.league_round < 11:
            warn_note = "警告:联赛轮次小于11轮,进球率样本不足"
        # 书中4条判定规则
        if diff_goal > 0.30:
            hw, dw, aw = 55, 25, 20
        elif 0.10 < diff_goal <= 0.30:
            hw, dw, aw = 50, 30, 20
        elif -0.10 <= diff_goal <= 0.10:
            hw, dw, aw = 45, 35, 20
        else:
            hw, dw, aw = 30, 32, 38
        return {"win": hw, "draw": dw, "lose": aw,
                "goal_diff": round(diff_goal, 2), "warning": warn_note}

class ThemeScoring:
    """题材打分引擎,按联赛轮次区分四阶段权重"""
    @staticmethod
    def get_weight(round_num: int) -> Dict[str, float]:
        """联赛四阶段权重:初期1-6;中期7-15;争冠16-25;保级>25"""
        if 1 <= round_num <= 6:
            return {"strength": 0.40, "form": 0.20, "h2h": 0.25, "motivation": 0.15}
        elif 7 <= round_num <= 15:
            return {"strength": 0.30, "form": 0.35, "h2h": 0.20, "motivation": 0.15}
        elif 16 <= round_num <= 25:
            return {"strength": 0.25, "form": 0.25, "h2h": 0.20, "motivation": 0.30}
        else:
            return {"strength": 0.20, "form": 0.20, "h2h": 0.15, "motivation": 0.45}

    @staticmethod
    def calc_theme_prob(round_num: int, fac: MatchThemeFactor,
                        theme_params: Optional[Dict[str, float]] = None) -> Dict[str, float]:
        """加权计算题材层面主胜平负概率。

        theme_params 可选:{win_slope, draw_slope},用于调参,默认 3.5/2.0。
        """
        tp = theme_params or {}
        win_slope = tp.get("win_slope", 3.5)
        draw_slope = tp.get("draw_slope", 2.0)
        w = ThemeScoring.get_weight(round_num)
        total_score = (fac.strength_diff_score * w["strength"]
                        + fac.recent_form_score * w["form"]
                        + fac.h2h_score * w["h2h"]
                        + fac.motivation_score * w["motivation"])
        # 总分0~10,5为中立;平局随胶着程度变化,末尾归一化
        advantage = total_score - 5.0  # -5 ~ +5
        base_draw = 30.0 - abs(advantage) * draw_slope
        base_win = 35.0 + advantage * win_slope
        base_lose = 35.0 - advantage * win_slope
        total = base_win + base_draw + base_lose
        return {
            "win": round(base_win / total * 100, 2),
            "draw": round(base_draw / total * 100, 2),
            "lose": round(base_lose / total * 100, 2),
            "total_score": round(total_score, 2)
        }

class MemoryOddsDB:
    """内存SQLite模拟记忆同奖回查(竞彩);传统足彩不使用"""
    def __init__(self):
        self.conn = sqlite3.connect(":memory:")
        cur = self.conn.cursor()
        cur.execute("""CREATE TABLE IF NOT EXISTS history_match(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            league TEXT,
            win_bonus REAL,
            draw_bonus REAL,
            lose_bonus REAL,
            final_result TEXT -- W D L
        )""")
        # 插入几条演示样例历史数据
        demo = [
            ("英超", 2.30, 3.20, 2.70, "W"),
            ("英超", 2.30, 3.20, 2.70, "D"),
            ("英超", 2.30, 3.20, 2.70, "W"),
            ("西甲", 2.15, 3.30, 3.00, "L")
        ]
        cur.executemany(
            "INSERT INTO history_match(league,win_bonus,draw_bonus,lose_bonus,final_result) "
            "VALUES (?,?,?,?,?)", demo)
        self.conn.commit()

    def query_same_odds(self, league: str, win: float, draw: float, lose: float,
                        bucket: float = 0.05) -> Dict:
        """查询同奖金历史赛果统计(去水隐含概率分桶匹配,欧赔/竞彩奖金通用)。"""
        def _ip(w, d, l):
            s = 1.0 / w + 1.0 / d + 1.0 / l
            return (1.0 / w / s, 1.0 / d / s, 1.0 / l / s)

        pw, pd, pl = _ip(win, draw, lose)
        half = bucket / 2.0
        cur = self.conn.cursor()
        cur.execute(
            "SELECT win_bonus, draw_bonus, lose_bonus, final_result "
            "FROM history_match WHERE league=?", (league,))
        matched = []
        for w2, d2, l2, res in cur.fetchall():
            pw2, pd2, pl2 = _ip(w2, d2, l2)
            if abs(pw - pw2) < half and abs(pd - pd2) < half and abs(pl - pl2) < half:
                matched.append(res)
        total = len(matched)
        if total == 0:
            return {"count": 0, "note": "无匹配历史同奖记录"}
        w_cnt = sum(1 for r in matched if r == "W")
        d_cnt = sum(1 for r in matched if r == "D")
        l_cnt = sum(1 for r in matched if r == "L")
        return {
            "count": total,
            "win_rate": round(w_cnt / total * 100, 2),
            "draw_rate": round(d_cnt / total * 100, 2),
            "lose_rate": round(l_cnt / total * 100, 2)
        }

class ParlayMath:
    """过关/串关奖金计算(竞彩规则:单注 2 元)。"""
    # 各玩法最大关数(混合过关取最小值,木桶原则)
    MAX_FOLD = {"had": 8, "hhad": 8, "crs": 6, "ttg": 6, "hafu": 6}
    CAP = 5_000_000.0  # 单张彩票封顶奖金

    @staticmethod
    def fold_limit(pool_types: List[str]) -> int:
        """混合过关最大关数 = 各玩法上限的最小值。"""
        if not pool_types:
            return 0
        return min(ParlayMath.MAX_FOLD.get(p, 8) for p in pool_types)

    @staticmethod
    def single_bonus(odds: float, multiple: int = 1) -> float:
        """单关奖金 = 2 × 倍数 × 赔率。"""
        return 2.0 * multiple * odds

    @staticmethod
    def bet_count(m: int, folds: List[int]) -> int:
        """M串N 注数 = Σ C(m, size)。folds 如 [2,3,4] 表示含 2串1/3串1/4串1。"""
        return sum(math.comb(m, size) for size in folds)

    @staticmethod
    def total_bonus(odds_list: List[float], folds: List[int], multiple: int = 1) -> float:
        """M串N 总奖金 = Σ 每注 (2 × 倍数 × Π赔率),封顶 CAP。"""
        total = 0.0
        for size in folds:
            for combo in itertools.combinations(odds_list, size):
                total += 2.0 * multiple * math.prod(combo)
        return round(min(total, ParlayMath.CAP), 2)


# ===================== 总入口计算函数 =====================
def calc_match_total_prob(
    home_team: TeamBasicData,
    away_team: TeamBasicData,
    theme_factor: MatchThemeFactor,
    match_odds: Optional[MatchOdds],
    league_name: str,
    db: Optional[MemoryOddsDB] = None,
    weights: Optional[Dict[str, float]] = None,
    theme_params: Optional[Dict[str, float]] = None
):
    """
    总计算入口
    :param home_team:主队基础数据
    :param away_team:客队基础数据
    :param theme_factor:题材打分因子
    :param match_odds:竞彩奖金对象;传统足彩传入None
    :param league_name:联赛名字
    :param db:记忆同奖数据库实例;传统足彩可不传
    :param weights:可选,融合权重 {elo,six,goal,theme};默认 0.30/0.25/0.25/0.20
    :param theme_params:可选,题材系数 {win_slope,draw_slope};默认 3.5/2.0
    :return:完整计算报告dict
    """
    report = {}
    risk_flags: List[str] = []
    if weights is None:
        weights = {"elo": 0.30, "six": 0.25, "goal": 0.25, "theme": 0.20}

    # 1 埃罗模型
    elo_res = StaticModel.elo_predict(home_team, away_team)
    report["elo_model"] = elo_res
    # 2 六场预测
    six_res = StaticModel.six_game_predict(home_team, away_team)
    report["six_game_model"] = six_res
    # 3 进球率模型
    goal_res = StaticModel.goal_rate_predict(home_team, away_team)
    report["goal_rate_model"] = goal_res
    # 4 题材打分
    theme_res = ThemeScoring.calc_theme_prob(home_team.league_round, theme_factor, theme_params)
    report["theme_score_model"] = theme_res

    # 多模型加权融合(杯赛自动降低埃罗权重)
    model_list = []
    if not (home_team.is_cup_match or away_team.is_cup_match):
        model_list.append((elo_res, weights["elo"]))
    model_list.append((six_res, weights["six"]))
    model_list.append((goal_res, weights["goal"]))
    model_list.append((theme_res, weights["theme"]))

    total_w, total_d, total_l = 0.0, 0.0, 0.0
    for res, w in model_list:
        total_w += res["win"] * w
        total_d += res["draw"] * w
        total_l += res["lose"] * w
    # 归一化
    s = total_w + total_d + total_l
    fusion_prob = {
        "win": round(total_w / s * 100, 2),
        "draw": round(total_d / s * 100, 2),
        "lose": round(total_l / s * 100, 2)
    }
    report["fusion_fundamental_prob"] = fusion_prob

    # 基础风险标记
    if home_team.is_cup_match or away_team.is_cup_match:
        risk_flags.append("杯赛:埃罗模型不适用")
    if home_team.league_round < 11:
        risk_flags.append("联赛轮次<11:进球率样本不足")

    # ========== 竞彩奖金相关计算,match_odds不为None才执行 ==========
    odds_analysis = None
    memory_query_result = None
    value_analysis = None
    if match_odds is not None:
        wo, do, lo = match_odds.win_bonus, match_odds.draw_bonus, match_odds.lose_bonus
        impl_prob = OddsMath.odds_implied_prob(wo, do, lo)
        odds_analysis = impl_prob
        # 记忆同奖查询
        if db is not None:
            memory_query_result = db.query_same_odds(league_name, wo, do, lo)
        # 价值分析:基本面融合概率 VS 奖金隐含概率
        value_win = fusion_prob["win"] - impl_prob["win"]
        value_draw = fusion_prob["draw"] - impl_prob["draw"]
        value_lose = fusion_prob["lose"] - impl_prob["lose"]
        # EV 期望值 = p_ref × o − 1(每 1 元投注的期望收益)
        fw, fd, fl = fusion_prob["win"] / 100.0, fusion_prob["draw"] / 100.0, fusion_prob["lose"] / 100.0
        ev_win = fw * wo - 1.0
        ev_draw = fd * do - 1.0
        ev_lose = fl * lo - 1.0
        # 凯利指数 = o × p_ref(以基本面概率作参考概率)
        kelly_win = wo * fw
        kelly_draw = do * fd
        kelly_lose = lo * fl
        value_analysis = {
            "value_win": round(value_win, 2),
            "value_draw": round(value_draw, 2),
            "value_lose": round(value_lose, 2),
            "ev_win": round(ev_win, 4),
            "ev_draw": round(ev_draw, 4),
            "ev_lose": round(ev_lose, 4),
            "kelly_win": round(kelly_win, 4),
            "kelly_draw": round(kelly_draw, 4),
            "kelly_lose": round(kelly_lose, 4),
            "note": "正值代表基本面概率高于赔率隐含概率,理论存在价值;仅数学参考"
        }
        # 竞彩相关风险标记
        if impl_prob["return_rate"] < 85:
            risk_flags.append("竞彩返还率偏低(<85%)")
        if memory_query_result is not None and 0 < memory_query_result.get("count", 0) < 5:
            risk_flags.append("同奖历史样本不足(<5)")
        if max(abs(value_win), abs(value_draw), abs(value_lose)) > 10:
            risk_flags.append("基本面与赔率偏离较大(>10)")

    report["odds_analysis"] = odds_analysis
    report["memory_same_odds"] = memory_query_result
    report["value_analysis"] = value_analysis
    report["risk_flags"] = risk_flags
    return report

def print_report(report: dict):
    """格式化打印输出报告"""
    print("=" * 70)
    print("====== 足彩概率计算综合报告(仅数学推演,不构成投注建议) ======")
    print(f"【埃罗预测模型】 {report['elo_model']}")
    print(f"【六场预测模型】 {report['six_game_model']}")
    print(f"【进球率预测模型】 {report['goal_rate_model']}")
    print(f"【题材打分模型】 {report['theme_score_model']}")
    print(f"\n【多模型融合 基本面综合概率】主胜:{report['fusion_fundamental_prob']['win']}% 平:{report['fusion_fundamental_prob']['draw']}% 客胜:{report['fusion_fundamental_prob']['lose']}%")
    if report.get("risk_flags"):
        print(f"【风险标记】 {'; '.join(report['risk_flags'])}")
    if report["odds_analysis"] is not None:
        print(f"\n【竞彩奖金剥离抽水后隐含概率】{report['odds_analysis']},返还率:{report['odds_analysis']['return_rate']}%")
        print(f"【同奖历史记忆回查结果】{report['memory_same_odds']}")
        print(f"【价值分析(基本面-赔率隐含概率)】{report['value_analysis']}")
    print("=" * 70)

# ======================== DEMO / 命令行运行 ========================
def _to_last6(s: Optional[str]) -> List[str]:
    """把 'WWDWL' 之类字符串解析成近6场列表"""
    s = (s or "WDLWDL").upper()
    return [c for c in s if c in "WDL"][:6]


def build_odds_db():
    """同奖回查库:真实库(Store)有历史数据则用真实,否则回退内存演示。"""
    try:
        from store import Store
        st = Store()
        if st.conn.execute("SELECT COUNT(*) FROM same_odds_history").fetchone()[0] > 0:
            return st
        st.close()
    except Exception:
        pass
    return MemoryOddsDB()


def interactive():
    """交互式单场预测:逐项输入,回车用默认值。"""
    print("=" * 70)
    print("单场足彩概率计算(回车用默认值;仅数学推演,不构成投注建议)")
    print("=" * 70)

    def ask_f(prompt, default):
        s = input(f"{prompt} (回车={default}): ").strip()
        if not s:
            return default
        try:
            return float(s)
        except ValueError:
            print(f"  无法解析 '{s}',用默认 {default}")
            return default

    def ask_i(prompt, default):
        s = input(f"{prompt} (回车={default}): ").strip()
        if not s:
            return default
        try:
            return int(s)
        except ValueError:
            print(f"  无法解析 '{s}',用默认 {default}")
            return default

    home_data = TeamBasicData(
        team_name="主队",
        league_point=ask_f("主队联赛积分", 50.0),
        avg_goals_for=ask_f("主队场均进球", 1.5),
        avg_goals_against=ask_f("主队场均失球", 1.0),
        last6=_to_last6(input("主队近6场(如 WWDLWD,回车=WDLWDL): ").strip()),
        is_cup_match=input("是否杯赛(回车=否,输入 y=是): ").strip().lower() == "y",
        league_round=ask_i("联赛轮次", 12),
        historical_point_diff=0.0,
    )
    away_data = TeamBasicData(
        team_name="客队",
        league_point=ask_f("客队联赛积分", 40.0),
        avg_goals_for=ask_f("客队场均进球", 1.3),
        avg_goals_against=ask_f("客队场均失球", 1.4),
        last6=_to_last6(input("客队近6场(如 DLLWDL,回车=DLLWDL): ").strip()),
        is_cup_match=home_data.is_cup_match,
        league_round=home_data.league_round,
        historical_point_diff=0.0,
    )
    theme = MatchThemeFactor(
        strength_diff_score=ask_f("题材-实力分(0~10)", 5.0),
        recent_form_score=ask_f("题材-状态分(0~10)", 5.0),
        h2h_score=ask_f("题材-交锋分(0~10)", 5.0),
        motivation_score=ask_f("题材-战意分(0~10)", 5.0),
    )

    win_s = input("胜奖金(回车跳过=传统足彩,无奖金): ").strip()
    if win_s:
        try:
            match_odds = MatchOdds(float(win_s),
                                   float(input("平奖金: ")),
                                   float(input("负奖金: ")))
            league = input("联赛名(回车=英超): ").strip() or "英超"
        except ValueError:
            print("奖金解析失败,按传统足彩处理")
            match_odds = None
            league = "英超"
    else:
        match_odds = None
        league = "英超"

    db = build_odds_db()
    res = calc_match_total_prob(home_data, away_data, theme, match_odds, league, db=db)
    print()
    print_report(res)


if __name__ == "__main__":
    import argparse
    import sys

    if len(sys.argv) == 1:
        interactive()
        sys.exit(0)
    parser = argparse.ArgumentParser(
        description="足彩概率计算工具(仅数学推演,不构成投注建议)")
    # 主队
    parser.add_argument("--home_point", type=float, default=None, help="主队当前联赛积分")
    parser.add_argument("--home_gf", type=float, default=None, help="主队场均进球")
    parser.add_argument("--home_ga", type=float, default=None, help="主队场均失球")
    parser.add_argument("--last6_home", type=str, default=None, help="主队近6场,如 WWDWL")
    # 客队
    parser.add_argument("--away_point", type=float, default=None, help="客队当前联赛积分")
    parser.add_argument("--away_gf", type=float, default=None, help="客队场均进球")
    parser.add_argument("--away_ga", type=float, default=None, help="客队场均失球")
    parser.add_argument("--last6_away", type=str, default=None, help="客队近6场,如 DLLWD")
    # 通用
    parser.add_argument("--round", type=int, default=None, help="联赛轮次")
    parser.add_argument("--hist_diff", type=float, default=0.0, help="主队相对客队历史实力差")
    parser.add_argument("--cup", action="store_true", help="杯赛标记")
    parser.add_argument("--league", type=str, default="英超", help="联赛名字")
    # 题材四因子
    parser.add_argument("--strength", type=float, default=None, help="实力分 0~10")
    parser.add_argument("--form", type=float, default=None, help="近期状态分 0~10")
    parser.add_argument("--h2h", type=float, default=None, help="交锋往绩分 0~10")
    parser.add_argument("--motivation", type=float, default=None, help="战意分 0~10")
    # 竞彩奖金(三者都传才启用,否则按传统足彩处理)
    parser.add_argument("--win", type=float, default=None, help="胜奖金")
    parser.add_argument("--draw", type=float, default=None, help="平奖金")
    parser.add_argument("--lose", type=float, default=None, help="负奖金")
    parser.add_argument("--demo", action="store_true", help="运行内置演示示例")
    args = parser.parse_args()

    db_inst = build_odds_db()

    if args.home_point is not None or args.away_point is not None:
        # ===== 命令行模式 =====
        home_data = TeamBasicData(
            team_name="主队",
            league_point=args.home_point if args.home_point is not None else 0,
            avg_goals_for=args.home_gf if args.home_gf is not None else 1.5,
            avg_goals_against=args.home_ga if args.home_ga is not None else 1.0,
            last6=_to_last6(args.last6_home),
            is_cup_match=args.cup,
            league_round=args.round if args.round is not None else 12,
            historical_point_diff=args.hist_diff,
        )
        away_data = TeamBasicData(
            team_name="客队",
            league_point=args.away_point if args.away_point is not None else 0,
            avg_goals_for=args.away_gf if args.away_gf is not None else 1.5,
            avg_goals_against=args.away_ga if args.away_ga is not None else 1.0,
            last6=_to_last6(args.last6_away),
            is_cup_match=args.cup,
            league_round=args.round if args.round is not None else 12,
            historical_point_diff=0.0,
        )
        theme_input = MatchThemeFactor(
            strength_diff_score=args.strength if args.strength is not None else 5.0,
            recent_form_score=args.form if args.form is not None else 5.0,
            h2h_score=args.h2h if args.h2h is not None else 5.0,
            motivation_score=args.motivation if args.motivation is not None else 5.0,
        )
        if args.win is not None and args.draw is not None and args.lose is not None:
            match_odds_demo = MatchOdds(args.win, args.draw, args.lose)
        else:
            match_odds_demo = None
        res = calc_match_total_prob(
            home_team=home_data,
            away_team=away_data,
            theme_factor=theme_input,
            match_odds=match_odds_demo,
            league_name=args.league,
            db=db_inst,
        )
        print_report(res)
    elif args.demo:
        # ===== 内置 DEMO 模式 =====
        home_data = TeamBasicData(
            team_name="主队A",
            league_point=50,
            avg_goals_for=1.70,
            avg_goals_against=0.90,
            last6=["W", "W", "D", "L", "W", "D"],
            is_cup_match=False,
            league_round=12,
            historical_point_diff=0,
        )
        away_data = TeamBasicData(
            team_name="客队B",
            league_point=40,
            avg_goals_for=1.30,
            avg_goals_against=1.40,
            last6=["D", "L", "L", "W", "D", "L"],
            is_cup_match=False,
            league_round=12,
        )
        theme_input = MatchThemeFactor(
            strength_diff_score=6.2,
            recent_form_score=5.8,
            h2h_score=5.0,
            motivation_score=4.5,
        )
        match_odds_demo = MatchOdds(win_bonus=2.30, draw_bonus=3.20, lose_bonus=2.70)

        res1 = calc_match_total_prob(
            home_team=home_data,
            away_team=away_data,
            theme_factor=theme_input,
            match_odds=match_odds_demo,
            league_name="英超",
            db=db_inst,
        )
        print_report(res1)

        print("\n" + "#" * 60 + "\n")
        # 示例2:传统足彩14场,无奖金,match_odds=None
        res2 = calc_match_total_prob(
            home_team=home_data,
            away_team=away_data,
            theme_factor=theme_input,
            match_odds=None,
            league_name="英超",
            db=db_inst,
        )
        print_report(res2)
