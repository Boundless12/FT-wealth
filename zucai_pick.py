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
import itertools
import random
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


def second_dir(c):
    """去水概率第二高的方向(胜/平/负)。"""
    return sorted(("胜", "平", "负"),
                  key=lambda k: {"胜": c["ph"], "平": c["pd"], "负": c["pa"]}[k],
                  reverse=True)[1]


def _dir_prob_odds(c, d):
    """方向 d 的去水概率与原始欧赔。"""
    return ({"胜": c["ph"], "平": c["pd"], "负": c["pa"]}[d],
            {"胜": c["h"], "平": c["d"], "负": c["a"]}[d])


def build_ren9_magic(picks, period):
    """「用魔法打败魔法」方案(按足彩期号固定随机, 同期多次运行结果一致)。

    规则: 从原任九 9 场随机取 4 场 -> 反转(改成第二概率方向);
    若这 4 场反转后无一为平, 强制把其中 1~2 场改为平(只加不减)。
    其余 5 场保持原 pick。返回 9 场 magic 候选(在原字段上改 pick/prob/odds,
    另加 magic_orig/magic_kind)。
    """
    rng = random.Random(period)
    sel = set(rng.sample(range(len(picks)), 4))
    magic = []
    for i, c in enumerate(picks):
        m = dict(c)
        m["magic_orig"] = c["pick"]
        if i in sel:
            new = second_dir(c)
            m["pick"] = new
            m["prob"], m["odds"] = _dir_prob_odds(c, new)
            m["magic_kind"] = "反转"
        else:
            m["magic_kind"] = ""
        magic.append(m)
    chosen = sorted(sel)
    if not any(magic[i]["pick"] == "平" for i in chosen):
        for i in rng.sample(chosen, rng.randint(1, 2)):
            magic[i]["pick"] = "平"
            magic[i]["prob"], magic[i]["odds"] = _dir_prob_odds(magic[i], "平")
            magic[i]["magic_kind"] = "平局"
    return magic


# 复式投注: 每场在「最稳方向」基础上, 对部分场次追加「魔法方向」形成双选。
# 注数 = 2^双选场次: 2 场双选 = 4 注(×2元=8元), 3 场双选 = 8 注(×2元=16元)。
VOTE_CODE = {"胜": "3", "平": "1", "负": "0"}  # 足彩投注编码 3=胜 1=平 0=负


def build_ren9_combos(picks, period):
    """生成 8元/16元 任九复式方案。

    基础为最稳9场的最大概率方向; 双选场次优先取「魔法」改过的场次,
    追加方向沿用魔法逻辑(第二概率方向/平局)。返回两个 plan:
      - c8  : 2 场双选 → 4 注 → 8 元
      - c16 : 3 场双选 → 8 注 → 16 元
    每个 plan 含 legs(每场候选方向) 与 tickets(展开后的全部注单)。
    """
    magic = build_ren9_magic(picks, period)
    changed = [i for i, c in enumerate(magic) if c.get("magic_kind")]
    # 双选场优先魔法改动场; 不足时按概率从低到高补足(把不确定性大的场次也纳入)
    backup = sorted(range(len(picks)), key=lambda i: picks[i]["prob"])
    order = changed + [i for i in backup if i not in changed]

    plans = {}
    for key, n_double, cost in (("c8", 2, 8), ("c16", 3, 16)):
        double_idx = set(order[:n_double])
        legs = []
        for i, c in enumerate(picks):
            dirs = [c["pick"]]
            if i in double_idx and magic[i]["pick"] != c["pick"]:
                dirs.append(magic[i]["pick"])
            legs.append({**c, "dirs": dirs, "is_double": len(dirs) > 1})

        tickets = []
        for n, combo in enumerate(itertools.product(*[l["dirs"] for l in legs]), 1):
            prob = 1.0
            for l, d in zip(legs, combo):
                prob *= {"胜": l["ph"], "平": l["pd"], "负": l["pa"]}[d]
            tickets.append({
                "n": n,
                "codes": "".join(VOTE_CODE[d] for d in combo),
                "dirs": list(combo),
                "prob": prob,
            })
        assert len(tickets) == cost // 2, (key, len(tickets))

        cover = 1.0
        for l in legs:
            cover *= sum({"胜": l["ph"], "平": l["pd"], "负": l["pa"]}[d] for d in l["dirs"])
        plans[key] = {
            "key": key, "cost": cost, "label": f"{cost}元复式·{len(tickets)}注",
            "double_idx": sorted(double_idx), "legs": legs,
            "tickets": tickets, "cover": cover,
        }
    return plans


def _print_combo(plan, now):
    print(f"\n  ── {plan['label']} (双选 {len(plan['double_idx'])} 场, "
          f"记法 3=胜 1=平 0=负) ──")
    for c in plan["legs"]:
        kick = c["kickoff"].strftime("%m-%d %H:%M") if c["kickoff"] else "?"
        dirs = "+".join(pick_text({**c, "pick": d}) for d in c["dirs"])
        mark = "  ★双选" if c["is_double"] else ""
        print(f"    [{c['idx']:>2}] {c['league']} {c['home']} vs {c['away']}"
              f"  选[{dirs}]{mark}  开赛 {kick}")
    print("    展开注单:")
    for t in plan["tickets"]:
        print(f"      {t['n']:>2}. {t['codes']}  {' '.join(t['dirs'])}"
              f"  9场全中 {t['prob']*100:.3f}%")
    print(f"    → 覆盖命中(任中1注) ≈ {plan['cover']*100:.1f}%  · 合计 {plan['cost']} 元")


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


def _print_magic_picks(magic, now):
    for i, c in enumerate(magic, 1):
        kick = c["kickoff"].strftime("%m-%d %H:%M") if c["kickoff"] else "?"
        delta = fmt_delta(c["kickoff"] - now) if c["kickoff"] else "?"
        line = (f"  {i:>2}. [{c['idx']:>2}] {c['league']} {c['home']} vs {c['away']}"
                f"  选[{pick_text(c)}]  概率 {c['prob']*100:.1f}%"
                f"  欧赔 {c['odds']:.2f}  开赛 {kick}(距 {delta})")
        if c["magic_kind"]:
            orig = pick_text({**c, "pick": c["magic_orig"]})
            line += f"  ←[{orig}]{c['magic_kind']}"
        print(line)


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
    """打印任选九场(挑最稳 9 场) + 「用魔法打败魔法」方案。"""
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

    period = matches[0]["period"] if matches else ""

    print("  ── 原方案(挑最稳9场) ──")
    _print_picks(picks, now)
    hit = 1.0
    for c in picks:
        hit *= c["prob"]
    print(f"  → 9场全中概率(去水·独立) ≈ {hit*100:.1f}%")

    print("\n  ── 用魔法打败魔法(随机改4场: 反转=第二概率, 无平局则强改1~2场平) ──")
    _print_magic_picks(build_ren9_magic(picks, period), now)

    print("\n  ── 复式投注方案(最稳方向 + 魔法方向双选) ──")
    combos = build_ren9_combos(picks, period)
    _print_combo(combos["c8"], now)
    _print_combo(combos["c16"], now)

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


def _magic_pick_json(c, now):
    j = _pick_json(c, now)
    j["orig_pick"] = pick_text({**c, "pick": c["magic_orig"]})
    j["kind"] = c["magic_kind"]
    j["changed"] = bool(c["magic_kind"])
    return j


def _combo_json(plan, now):
    return {
        "key": plan["key"],
        "cost": plan["cost"],
        "label": plan["label"],
        "double_idx": [picks_idx["idx"] for picks_idx in
                       (plan["legs"][i] for i in plan["double_idx"])],
        "cover": round(plan["cover"] * 100, 1),
        "legs": [{
            "idx": l["idx"], "league": l["league"],
            "home": l["home"], "away": l["away"],
            "dirs": [pick_text({**l, "pick": d}) for d in l["dirs"]],
            "codes": "".join(VOTE_CODE[d] for d in l["dirs"]),
            "is_double": l["is_double"],
        } for l in plan["legs"]],
        "tickets": [{
            "n": t["n"], "codes": t["codes"],
            "dirs": [pick_text({**plan["legs"][i], "pick": d})
                     for i, d in enumerate(t["dirs"])],
            "prob": round(t["prob"] * 100, 3),
        } for t in plan["tickets"]],
    }


def build_dashboard(matches):
    """组装 14场 + 任九 + 任九魔法方案 看板 JSON 段(转 JSON 安全类型)。"""
    picks = build_pick(matches)
    now = datetime.datetime.now()
    period = matches[0]["period"] if matches else ""
    ren9 = picks[:9]
    magic = build_ren9_magic(ren9, period) if len(ren9) >= 9 else []
    combos = build_ren9_combos(ren9, period) if len(ren9) >= 9 else {}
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
            "picks": [_pick_json(c, now) for c in ren9],
        },
        "ren9_magic": {
            "period": period,
            "n_total": len(picks),
            "n_picked": min(9, len(picks)),
            "picks": [_magic_pick_json(c, now) for c in magic],
        },
        "ren9_combo_8": _combo_json(combos["c8"], now) if combos else {},
        "ren9_combo_16": _combo_json(combos["c16"], now) if combos else {},
    }


def main():
    matches = fetch_matches()
    run_wdl14(matches)
    print("\n" + "=" * 78)
    run_ren9(matches)


if __name__ == "__main__":
    main()
