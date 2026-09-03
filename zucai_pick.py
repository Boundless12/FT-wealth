"""足彩胜负彩14场 + 任选九场 方案推选(参考, 非盈利建议)。

数据源: okooo 足彩页(服务器渲染 GBK, 单请求无反爬) `/zucai/`。
  14场与任九共用同一组 14 场对阵 + 胜平负欧赔, 区别只在「挑多少场」:
  - 胜负彩14场: 对全部 14 场各推「最可能方向」(胜/平/负)
  - 任选九场: 从 14 场中挑「最可能方向」去水概率最高的 9 场(单式)

⚠️ 足彩是奖池玩法(命中 14/14 或 9/9 才中奖, 无固定赔率), 只给方向+命中率,
   不代表正期望——市场有效, 无盈利优势。

用法:
  python zucai_pick.py           # 单独跑(14场 + 任九)
  python follow_market.py        # follow_market 跑完自动勾连本工具
"""
import datetime
import re
import sys

import requests

from fetch_okooo import HEADERS
from follow_market import de_margin, fmt_delta

# Windows 控制台默认 GBK, 打印 emoji 会抛 UnicodeEncodeError 中断流程; 统一切 UTF-8
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

WDL_URL = "https://www.okooo.com/zucai/"


def fetch_matches(url: str = WDL_URL) -> list:
    """抓足彩页, 返回 [{idx, match_id, period, league, home, away, kickoff, h, d, a}]。"""
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.encoding = "gbk"
    html = r.text

    m = re.search(r'title="(\d{5})期"', html)
    period = m.group(1) if m else ""

    rows = []
    for tr in re.findall(r'<tr id="tr\d+"[^>]*>(.*?)</tr>', html, flags=re.S):
        mid = re.search(r'/soccer/match/(\d+)/', tr)
        idx = re.search(r'class="xh td1">(\d+)<', tr)
        lg = re.search(r'href="/soccer/league/\d+/"[^>]*>([^<]+)<', tr)
        kt = re.search(r'title="比赛时间:([\d\- :]+)"', tr)
        home = re.search(r'class="homenameobj homename"[^>]*>([^<]+)<', tr)
        away = re.search(r'class="awaynameobj awayname"[^>]*>([^<]+)<', tr)
        pl = re.findall(r'class="pltxt"[^>]*>([^<]+)<', tr)
        if not (mid and home and away and len(pl) >= 3):
            continue
        try:
            h, d, a = float(pl[0]), float(pl[1]), float(pl[2])
        except (TypeError, ValueError):
            continue
        if h <= 1.0 or d <= 1.0 or a <= 1.0:
            continue
        kickoff = None
        if kt:
            try:
                kickoff = datetime.datetime.strptime(kt.group(1), "%Y-%m-%d %H:%M:%S")
            except ValueError:
                kickoff = None
        rows.append({
            "idx": int(idx.group(1)) if idx else len(rows) + 1,
            "match_id": mid.group(1),
            "period": period,
            "league": lg.group(1) if lg else "",
            "home": home.group(1),
            "away": away.group(1),
            "kickoff": kickoff,
            "h": h, "d": d, "a": a,
        })
    return rows


def build_pick(matches):
    """对每场推「最可能方向」, 返回带 pick/prob/odds 的候选列表(按概率降序, 不截断)。"""
    cands = []
    for m in matches:
        ph, pd, pa, rr = de_margin(m["h"], m["d"], m["a"])
        label, prob = max(("胜", ph), ("平", pd), ("负", pa), key=lambda x: x[1])
        cands.append({
            **m, "ph": ph, "pd": pd, "pa": pa, "rr": rr,
            "pick": label, "prob": prob,
            "odds": {"胜": m["h"], "平": m["d"], "负": m["a"]}[label],
        })
    cands.sort(key=lambda c: c["prob"], reverse=True)
    return cands


def pick_text(c):
    if c["pick"] == "胜":
        return f"胜({c['home']})"
    if c["pick"] == "负":
        return f"负({c['away']})"
    return "平"


def _print_header(title, matches, now):
    period = matches[0]["period"] if matches else ""
    print(f"{title} 方案推选(参考, 非盈利建议)")
    print(f"抓取时间 {now:%Y-%m-%d %H:%M:%S}   第 {period} 期  共 {len(matches)} 场对阵(欧赔去水)")


def _print_picks(picks, now):
    for i, c in enumerate(picks, 1):
        kick = c["kickoff"].strftime("%m-%d %H:%M") if c["kickoff"] else "?"
        delta = fmt_delta(c["kickoff"] - now) if c["kickoff"] else "?"
        print(f"  {i:>2}. [{c['idx']:>2}] {c['league']} {c['home']} vs {c['away']}"
              f"  选[{pick_text(c)}]  概率 {c['prob']*100:.1f}%"
              f"  欧赔 {c['odds']:.2f}  返还率 {c['rr']*100:.1f}%  开赛 {kick}(距 {delta})")


def run_wdl14(matches=None):
    """打印胜负彩14场(全部 14 场推最可能方向)。"""
    if matches is None:
        matches = fetch_matches()
    now = datetime.datetime.now()
    _print_header("足彩胜负彩14场", matches, now)

    if not matches:
        print("  暂无14场对阵数据(可能当期未开售或抓取失败)")
        return

    picks = build_pick(matches)
    _print_picks(picks, now)

    hit = 1.0
    for c in picks:
        hit *= c["prob"]
    print(f"  → 14场全中概率(去水·独立) ≈ {hit*100:.4f}%")
    print("\n⚠️ 胜负彩为奖池玩法(命中14/14才中奖, 无固定赔率), 仅作参考。")


def run_ren9(matches=None):
    """打印任选九场(挑最稳 9 场)。"""
    if matches is None:
        matches = fetch_matches()
    now = datetime.datetime.now()
    _print_header("足彩任选9场", matches, now)

    if not matches:
        print("  暂无任九对阵数据(可能当期未开售或抓取失败)")
        return

    picks = build_pick(matches)[:9]
    if len(picks) < 9:
        print(f"  有欧赔的对阵不足 9 场, 无法组任九(当前 {len(picks)} 场)")
        return

    _print_picks(picks, now)

    hit = 1.0
    for c in picks:
        hit *= c["prob"]
    print(f"  → 9场全中概率(去水·独立) ≈ {hit*100:.1f}%")
    print("\n⚠️ 任九为奖池玩法(命中9/9才中奖), 挑最稳9场只最大化命中率, 不代表正期望。")


def _pick_json(c, now):
    return {
        "idx": c["idx"],
        "league": c["league"], "home": c["home"], "away": c["away"],
        "kickoff": c["kickoff"].strftime("%m-%d %H:%M") if c["kickoff"] else "?",
        "pick": pick_text(c),
        "prob": round(c["prob"] * 100, 1),
        "odds": round(c["odds"], 2),
        "rr": round(c["rr"] * 100, 1),
        "delta": fmt_delta(c["kickoff"] - now) if c["kickoff"] else "?",
    }


def build_dashboard(matches):
    """组装 14场 + 任九 看板 JSON 段(转 JSON 安全类型)。"""
    picks = build_pick(matches)
    now = datetime.datetime.now()
    period = matches[0]["period"] if matches else ""
    return {
        "wdl14": {
            "period": period,
            "n_total": len(picks),
            "picks": [_pick_json(c, now) for c in picks],
        },
        "ren9": {
            "period": period,
            "n_total": len(picks),
            "n_picked": min(9, len(picks)),
            "picks": [_pick_json(c, now) for c in picks[:9]],
        },
    }


def main():
    matches = fetch_matches()
    run_wdl14(matches)
    print("\n" + "=" * 78)
    run_ren9(matches)


if __name__ == "__main__":
    main()
