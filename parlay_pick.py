"""竞彩 3串1 方案自动推选(参考, 非盈利建议)。

复用 follow_market 抓取的竞彩赛程+欧赔(不重复请求), 按三策略各生成 1 组 3串1 参考方案:
  - 稳健: 去水概率最高的 3 场
  - 价值: 返还率最高(且单场概率 ≥55%)的 3 场
  - 临场: 距开赛 ≤24h(且单场概率 ≥55%)的 3 场, 按距开赛近到远

每组显示「去水·独立」全中率与欧赔串。⚠️ 欧赔串基于 ~93% 返还率的实时欧赔,
竞彩返还率更低(~89%), 实际回报更低, 仅作参考。

用法:
  python parlay_pick.py           # 单独跑(自抓赛程+欧赔)
  python follow_market.py         # follow_market 跑完自动勾连本工具(复用已抓数据)
"""
import datetime
import sys

# Windows 控制台默认 GBK, 打印 emoji 会抛 UnicodeEncodeError 中断流程; 统一切 UTF-8
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from follow_market import fmt_delta


def pick_text(c):
    if c["pick"] == "胜":
        return f"胜({c['home']})"
    if c["pick"] == "负":
        return f"负({c['away']})"
    return "平"


def _group(name, desc, legs):
    hit = 1.0
    odds_parlay = 1.0
    for c in legs:
        hit *= c["prob"]
        odds_parlay *= c["odds"]
    if not legs:
        hit = odds_parlay = 0.0
    return {
        "name": name, "desc": desc, "legs": legs,
        "hit": hit, "odds_parlay": odds_parlay, "n": len(legs),
    }


def build_parlays(cands):
    """由候选场次按三策略各挑 3 场, 返回 [{name, desc, legs, hit, odds_parlay, n}]。"""
    groups = []

    stable = sorted(cands, key=lambda c: c["prob"], reverse=True)[:3]
    groups.append(_group("稳健", "去水概率最高", stable))

    value = sorted([c for c in cands if c["prob"] >= 0.55],
                   key=lambda c: c["rr"], reverse=True)[:3]
    groups.append(_group("价值", "返还率最高且概率≥55%", value))

    live = sorted([c for c in cands if c["prob"] >= 0.55 and 0 <= c["hours"] <= 24],
                  key=lambda c: c["hours"])[:3]
    groups.append(_group("临场", "距开赛≤24h且概率≥55%", live))

    return groups


def run_parlays(cands=None):
    """打印三策略 3串1 方案。"""
    if cands is None:
        from follow_market import fetch_schedule, fetch_odds_map, build_candidates
        cands = build_candidates(fetch_schedule(), fetch_odds_map())
    now = datetime.datetime.now()
    print("竞彩 3串1 方案推选(参考, 非盈利建议)")
    print(f"候选 {len(cands)} 场(欧赔去水, 市场最优预测); 命中率 = 去水·独立连乘")

    if not cands:
        print("  暂无可串场次(可能当期未开售或抓取失败)")
        return

    for g in build_parlays(cands):
        print(f"\n  [{g['name']}] {g['desc']}  → 全中率 {g['hit']*100:.2f}%"
              f"  欧赔串 {g['odds_parlay']:.2f}")
        if g["n"] < 3:
            print(f"    (符合条件的场次不足 3 场, 当前 {g['n']} 场)")
        for c in g["legs"]:
            kick = c["kickoff"].strftime("%m-%d %H:%M") if c["kickoff"] else "?"
            delta = fmt_delta(c["kickoff"] - now) if c["kickoff"] else "?"
            print(f"    {c['league']} {c['home']} vs {c['away']}"
                  f"  选[{pick_text(c)}]  概率 {c['prob']*100:.1f}%"
                  f"  欧赔 {c['odds']:.2f}  开赛 {kick}(距 {delta})")

    print("\n⚠️ 3串1 欧赔串基于 ~93% 返还率的实时欧赔; 竞彩返还率更低(~89%), 实际回报更低, 仅作参考。")


def _leg_json(c, now):
    return {
        "league": c["league"], "home": c["home"], "away": c["away"],
        "kickoff": c["kickoff"].strftime("%m-%d %H:%M") if c["kickoff"] else "?",
        "pick": pick_text(c),
        "prob": round(c["prob"] * 100, 1),
        "odds": round(c["odds"], 2),
        "delta": fmt_delta(c["kickoff"] - now) if c["kickoff"] else "?",
    }


def build_dashboard(cands):
    """组装 3串1 看板 JSON 段(转 JSON 安全类型)。"""
    now = datetime.datetime.now()
    groups = []
    for g in build_parlays(cands):
        groups.append({
            "name": g["name"], "desc": g["desc"], "n": g["n"],
            "hit": round(g["hit"] * 100, 2),
            "odds_parlay": round(g["odds_parlay"], 2),
            "legs": [_leg_json(c, now) for c in g["legs"]],
        })
    return {"parlay": {"n_candidates": len(cands), "groups": groups}}


def main():
    from follow_market import fetch_schedule, fetch_odds_map, build_candidates
    run_parlays(build_candidates(fetch_schedule(), fetch_odds_map()))


if __name__ == "__main__":
    main()
