"""抄市场筛选器(欧赔版): 拉澳客网(okooo)当前可售场次 + 99家平均欧赔, 去水得市场隐含概率, 输出跟盘参考。

数据源:
- 赛程: okooo 竞彩胜平负页(服务器渲染 GBK) -> 未来可售场次(okooo match_id/开赛时间/队名/联赛)
- 欧赔: okooo endodds 接口 -> {match_id: [胜,平,负]}, 返还率 ~93%
  主用 99家平均(index=0), 缺失场次用立博(index=5)兜底

⚠️ 这是「市场最优预测」(我们已证明 Brier ~0.575 到顶), 不是盈利建议。
   押「最可能方向」长期必亏 ~7% 欧赔抽水(返还率~93%)。
   欧赔是抓取时刻的实时值而非终盘:「距开赛」越短越接近终盘, 请自行把握。

用法:
  python follow_market.py            # 抓当前场次 → 输出推选 → 写看板快照 → 推送企业微信(需配 WECOM_WEBHOOK)
  python webapp.py --port 8000       # 手机看板单独启动(只读快照, 不抓取)
"""
import argparse
import datetime
import json
import re
import sys
import time

import requests

# Windows 控制台默认 GBK, 打印 emoji(⚠️) 会抛 UnicodeEncodeError 中断流程; 统一切 UTF-8
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import config
from fetch_okooo import HEADERS, fetch_endodds
from wecom_push import build_message as build_wecom_message, push_markdown

SCHEDULE_URL = "https://www.okooo.com/jingcai/shengpingfu/"


def fetch_schedule() -> list:
    """抓赛程页, 返回 [{match_id, kickoff(datetime), league, home, away}]。"""
    r = requests.get(SCHEDULE_URL, headers=HEADERS, timeout=30)
    r.encoding = "gbk"
    html = r.text

    rows = []
    for body in re.findall(r'<tr[^>]*id="tr\d+"[^>]*>(.*?)</tr>', html, flags=re.S):
        mt = re.search(r'title="比赛时间：([\d\- :]+)"', body)
        mids = re.findall(r'/soccer/match/(\d+)/', body)
        teams = re.findall(r'duinameh[^>]*>([^<]+)<', body)
        lg = re.search(r'href="//www\.okooo\.com/soccer/league/\d+/"[^>]*>([^<]+)<', body)
        if not (mt and mids and len(teams) >= 2):
            continue
        rows.append({
            "match_id": mids[0],
            "kickoff": datetime.datetime.strptime(mt.group(1), "%Y-%m-%d %H:%M:%S"),
            "league": lg.group(1) if lg else "",
            "home": teams[0],
            "away": teams[1],
        })
    return rows


def fetch_odds_map() -> dict:
    """拉 endodds 若干期号: 99家平均为主, 立博兜底。返回 {match_id: ([胜,平,负], 来源)}。"""
    today = datetime.date.today()
    dates = [(today + datetime.timedelta(days=off)).isoformat() for off in (-1, 0, 1)]

    merged = {}
    for d in dates:
        try:
            for mid, o in fetch_endodds(d, index=0).items():
                merged[mid] = (o, "均")
        except Exception as e:
            print(f"  endodds {d} index=0 失败: {e}")
        time.sleep(0.3)
    for d in dates:
        try:
            for mid, o in fetch_endodds(d, index=5).items():
                merged.setdefault(mid, (o, "立"))
        except Exception as e:
            print(f"  endodds {d} index=5 失败: {e}")
        time.sleep(0.3)
    return merged


def de_margin(h, d, a):
    """去水: 返还率 + 胜平负隐含概率。"""
    rr = 1.0 / (1.0 / h + 1.0 / d + 1.0 / a)
    return rr / h, rr / d, rr / a, rr


def fmt_delta(td) -> str:
    """距开赛时间, 越短越接近终盘。"""
    s = int(td.total_seconds())
    if s < 3600:
        return f"{s // 60}分"
    if s < 86400:
        return f"{s / 3600:.1f}时"
    return f"{td.days}天{s % 86400 // 3600}时"


def build_candidates(schedule=None, odds=None) -> list:
    """把已抓取的竞彩赛程+欧赔转成结构化候选(每场含最可能方向/概率/赔率/返还率/距开赛)。"""
    if schedule is None:
        schedule = fetch_schedule()
    if odds is None:
        odds = fetch_odds_map()
    now = datetime.datetime.now()

    cands = []
    for r in schedule:
        if r["kickoff"] <= now:
            continue
        entry = odds.get(r["match_id"])
        if not entry:
            continue
        o, src = entry
        if len(o) < 3:
            continue
        try:
            h, d, a = float(o[0]), float(o[1]), float(o[2])
        except (TypeError, ValueError):
            continue
        ph, pd, pa, rr = de_margin(h, d, a)
        label, prob = max(("胜", ph), ("平", pd), ("负", pa), key=lambda x: x[1])
        cands.append({
            "league": r["league"], "home": r["home"], "away": r["away"],
            "kickoff": r["kickoff"], "pick": label, "prob": prob,
            "odds": {"胜": h, "平": d, "负": a}[label],
            "h": h, "d": d, "a": a, "ph": ph, "pd": pd, "pa": pa,
            "rr": rr, "src": src,
            "delta": r["kickoff"] - now,
            "hours": (r["kickoff"] - now).total_seconds() / 3600,
        })
    return cands


def build_matches_dashboard(cands) -> dict:
    """组装竞彩可售场次看板 JSON 段(不重复抓取)。"""
    matches = []
    for c in cands:
        matches.append({
            "kickoff": c["kickoff"].strftime("%m-%d %H:%M"),
            "league": c["league"], "home": c["home"], "away": c["away"],
            "odds": [round(c["h"], 2), round(c["d"], 2), round(c["a"], 2)],
            "prob": [round(c["ph"] * 100, 1), round(c["pd"] * 100, 1), round(c["pa"] * 100, 1)],
            "rr": round(c["rr"] * 100, 1),
            "fav": c["pick"], "src": c["src"],
            "delta": fmt_delta(c["delta"]),
        })

    return {
        "fetched_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "n_matches": len(matches),
        "matches": matches,
    }


def main():
    ap = argparse.ArgumentParser(description="抄市场筛选器(欧赔, 预测参考非盈利建议)")
    ap.parse_args()

    try:
        schedule = fetch_schedule()
    except Exception as e:
        print(f"抓取赛程失败: {e}")
        return

    odds = fetch_odds_map()
    now = datetime.datetime.now()

    upcoming = [r for r in schedule if r["kickoff"] > now]
    upcoming.sort(key=lambda r: r["kickoff"])

    if not upcoming:
        print("当前无可售的未来场次")
        return

    print(f"抓取时间 {now:%Y-%m-%d %H:%M:%S}   欧赔实时(非终盘); 源: 均=99家平均 立=立博兜底")
    print(f"{'开赛':<11} {'联赛':<8} {'主队':<10} {'客队':<10} "
          f"{'胜':>6} {'平':>6} {'负':>6} | {'胜%':>5} {'平%':>5} {'负%':>5} | 返还率  距开赛  最可能  源")

    shown = 0
    for r in upcoming:
        entry = odds.get(r["match_id"])
        if not entry:
            continue
        o, src = entry
        if len(o) < 3:
            continue
        try:
            h, d, a = float(o[0]), float(o[1]), float(o[2])
        except (TypeError, ValueError):
            continue
        ph, pd, pa, rr = de_margin(h, d, a)
        fav = max(("胜", ph), ("平", pd), ("负", pa), key=lambda x: x[1])
        print(f"{r['kickoff']:%m-%d %H:%M}  {r['league']:<8} {r['home']:<10} {r['away']:<10} "
              f"{h:>6.2f} {d:>6.2f} {a:>6.2f} | {ph*100:>5.1f} {pd*100:>5.1f} {pa*100:>5.1f} "
              f"| {rr*100:5.1f}%  {fmt_delta(r['kickoff'] - now):>6}  {fav[0]}  {src}")
        shown += 1

    miss = len(upcoming) - shown
    print(f"\n共 {shown} 场{'(另有 %d 场暂无任何博彩公司欧赔)' % miss if miss else ''}。"
          f"市场去水概率 = 最优预测;押最可能方向长期亏欧赔抽水 ~7%。")

    # 竞彩可售场次 -> 结构化候选(供看板)
    cands = build_candidates(schedule, odds)

    # 竞彩 3串1 方案(复用已抓赛程+欧赔, 不重复请求)
    from parlay_pick import run_parlays, build_dashboard as build_parlay_dashboard
    print("\n" + "=" * 78)
    run_parlays(cands)

    # 足彩胜负彩14场 + 任选9(独立抓 okooo 足彩页; 抓取失败不阻断看板)
    from zucai_pick import fetch_matches as fetch_zucai, run_wdl14, run_ren9, build_dashboard as build_zucai_dashboard
    print("\n" + "=" * 78)
    try:
        zucai_matches = fetch_zucai()
    except Exception as e:
        print(f"足彩抓取失败, 跳过: {e}")
        zucai_matches = []
    run_wdl14(zucai_matches)
    print("\n" + "=" * 78)
    run_ren9(zucai_matches)

    # 写手机看板快照(webapp.py 只读该文件, 不重新抓取)
    dash = build_matches_dashboard(cands)
    dash.update(build_zucai_dashboard(zucai_matches))
    dash.update(build_parlay_dashboard(cands))
    config.DASHBOARD_JSON.parent.mkdir(parents=True, exist_ok=True)
    with open(config.DASHBOARD_JSON, "w", encoding="utf-8") as f:
        json.dump(dash, f, ensure_ascii=False, indent=1)
    print(f"\n手机看板快照已写: {config.DASHBOARD_JSON}")
    print("手机看板单独启动: python webapp.py --port 8000")

    # 推送结果摘要至企业微信(未配置 WECOM_WEBHOOK 则跳过)
    print("\n" + "=" * 78)
    push_markdown(build_wecom_message(dash))


if __name__ == "__main__":
    main()
