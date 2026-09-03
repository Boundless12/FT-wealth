"""回测 ren9_pick 任选9推选策略(忠实复刻)。

策略(与 ren9_pick.py 一致):
- 每期 14 场对阵, 用欧赔去水得市场隐含概率, 取每场「最可能方向」概率;
- 挑概率最高的 9 场, 各押最可能方向(单式);
- 9 场全中才中奖(任九为奖池玩法, 无固定赔率)。

数据源(无 WAF):
- 任九期结构+赛果+奖金: 500彩票网开奖页 kaijiang.500.com/shtml/sfc/{期}.shtml(全历史)
- 欧赔: 本地竞彩 xlsx(威廉希尔终盘), 覆盖 2021-2026 大部分欧洲联赛
  * 竞彩与任九是不同产品, 北欧低级别(芬甲/瑞甲及部分芬超)竞彩未开, 约 3-4 场/期缺欧赔,
    这些场多为 ~50% 接近盘, 基本不进「概率最高9场」, 影响很小。

用法:
  python backtest_ren9.py                 # 回测近1年(默认)
  python backtest_ren9.py --days 365      # 回测近 N 天
  python backtest_ren9.py --limit 20      # 只回测最近 20 期(快速验证)
  python backtest_ren9.py --sleep 0.4     # 请求间隔(秒)
"""
import argparse
import datetime
import re
import sqlite3
import sys
import time
from collections import defaultdict

import pandas as pd
import requests

import config

# Windows 控制台默认 GBK, 打印中文/emoji 会崩; 统一切 UTF-8
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

UA = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"),
}
KJ_URL = "https://kaijiang.500.com/shtml/sfc/{period}.shtml"
LIST_URL = "https://kaijiang.500.com/sfc.shtml"
XLSX = r"D:\编程\5 FT Wealth\【升级版】竞2021年1月1日-2030年昨天足球开奖结果统计 - 副本.xlsx"

# 500开奖页队名 -> 竞彩xlsx队名(简称) 别名表。两站均竞彩/体彩命名但缩写不同。
# 注: 芬兰低级别(格尼斯坦/埃尔维斯/塞那乔恩/查路/艾华卡)及波兰/比利时冷门竞彩未开, 无映射。
ALIAS = {
    "阿斯顿维拉": "维拉", "巴塞罗那": "巴萨", "马德里竞技": "马竞",
    "埃斯托里尔": "埃斯托里", "哥德堡盖斯": "盖斯", "布鲁马波卡纳": "布鲁马波",
    "TPS土尔库": "TPS图尔", "国际图尔库": "国际图尔", "库普斯": "库奥皮奥",
    "赫塔菲": "赫塔费", "曼彻斯特联": "曼联", "曼彻斯特城": "曼城",
    "托特纳姆热刺": "热刺", "拜仁慕尼黑": "拜仁", "巴黎圣日耳曼": "巴黎圣曼",
    "比利亚雷亚尔": "比利亚雷", "毕尔巴鄂竞技": "毕尔巴鄂", "维戈塞尔塔": "塞尔塔",
    "皇家贝蒂斯": "贝蒂斯", "桑坦德竞技": "桑坦德", "福图纳锡塔德": "福图纳",
    "AIK索尔纳": "索尔纳", "KFUM奥斯陆": "奥斯KFUM", "PSV埃因霍温": "埃因霍温",
    "乌兹别克斯坦": "乌兹别克", "云达不莱梅": "不来梅", "伊普斯维奇": "伊普斯",
    "伏伊伏丁那": "伏伊伏丁", "休斯顿迪纳摩": "休斯敦", "克拉斯维克": "克拉克斯",
    "克拉约瓦大学": "克拉约瓦", "克莱蒙特": "克莱蒙", "克里斯蒂安松": "克里斯蒂",
    "利勒斯特罗姆": "利勒斯特", "华盛顿联": "华盛顿", "卡萨匹亚": "卡萨皮亚",
    "哈尔姆": "哈尔姆斯", "哥伦布机员": "哥伦布", "哥斯达黎加": "哥斯达",
    "圣何塞地震": "圣何塞", "圣吉罗斯": "圣吉联合", "埃因霍温FC": "埃因FC",
    "埃尔夫斯堡": "埃夫斯堡", "基尔高士丁": "基尔", "堪萨斯城竞技": "堪萨斯城",
    "塞萨洛尼基": "塞萨洛", "多伦多FC": "多伦多", "奥尔格里特": "厄格里特",
    "奥斯纳布吕克": "奥斯纳", "奥林匹亚科斯": "奥林匹亚", "安德莱赫特": "安德莱",
    "巴拉纳竞技": "巴竞技", "布伦特福德": "布伦特", "布拉格斯巴达": "布斯巴达",
    "布拉迪斯拉发": "布拉迪斯", "布里斯托尔城": "布城", "帕佛斯FC": "帕福斯",
    "帕尔梅拉斯": "帕梅拉斯", "弗洛西诺内": "弗洛西诺", "弗鲁米嫩塞": "弗鲁米嫩",
    "德尔瓦耶独立": "德尔瓦耶", "拉科鲁尼亚": "拉科", "斯普利特海杜克": "斯海杜克",
    "斯洛文尼亚": "斯洛文尼", "斯特拉斯堡": "斯特拉斯", "新英格兰革命": "新英格兰",
    "明尼苏达联": "明尼苏达", "普拉腾斯": "普拉滕斯", "朴茨茅斯": "朴次茅斯",
    "格勒诺布尔": "格勒诺布", "格拉斯哥流浪者": "流浪者", "格拉茨风暴": "格风暴",
    "桑纳菲尤尔": "桑纳菲", "沃尔夫斯堡": "沃尔夫斯", "波城": "波城FC",
    "波特兰伐木工": "波特兰", "洛杉矶银河": "洛城银河", "温哥华白帽": "温哥华",
    "特拉布宗体育": "特拉布宗", "瓦斯特拉斯": "韦斯特罗斯", "瓦斯科达伽马": "达伽马",
    "皇家盐湖城": "盐湖城", "科罗拉多急流": "科罗拉多", "米内罗竞技": "米竞技",
    "米德尔斯堡": "米堡", "索菲亚利夫斯基": "索列夫", "纽卡斯尔联": "纽卡斯尔",
    "维京古尔": "维京", "罗萨里奥中央": "罗萨里奥", "腓特烈斯塔": "腓特烈",
    "芝加哥火焰": "芝加哥", "莱比锡红牛": "莱红牛", "萨尔普斯堡": "萨普斯堡",
    "萨尔茨堡红牛": "萨尔茨堡", "萨格勒布迪纳摩": "萨迪纳摩", "葡萄牙国民": "葡国民",
    "蒙特利尔冲击": "蒙特利尔CF", "西布罗姆维奇": "西布罗姆", "西雅图海湾人": "西雅图",
    "诺丁汉森林": "诺丁汉", "谢菲尔德联": "谢菲联", "贝尔格莱德红星": "贝红星",
    "贝西克塔斯": "贝西克塔", "费伦茨瓦罗斯": "费伦茨", "辛辛那提FC": "辛辛那提",
    "达拉斯FC": "达拉斯", "邓博施": "登博思", "门兴格拉德巴赫": "门兴",
    "阿尔克马尔": "阿尔克马", "阿拉木图凯拉特": "阿拉木图", "雷克斯汉姆": "雷克斯",
    "马斯特里赫特": "马斯特里", "鹿特丹斯巴达": "鹿斯巴达", "萨尔茨堡": "萨尔茨堡",
    "阿拉拉特亚美尼亚": "亚美尼亚",
}


def fetch(url: str) -> str:
    """带 503 重试退避(500.com 约 1 req/s, 快则限流)。"""
    for attempt in range(4):
        r = requests.get(url, headers=UA, timeout=30)
        if r.status_code == 200:
            return r.content.decode("gb18030", errors="replace")
        if r.status_code == 503 and attempt < 3:
            time.sleep(3 * (attempt + 1))
            continue
        r.raise_for_status()
    raise RuntimeError("503 持续")


def list_periods() -> list:
    html = fetch(LIST_URL)
    return re.findall(r"/shtml/sfc/(\d+)\.shtml", html)


def parse_kaijiang(html: str) -> dict:
    """开奖页 -> {date(datetime|None), matches:[{home,away,opt}], rj_prize}。"""
    m = re.search(r"开奖日期[:：]\s*(\d{4})年(\d{1,2})月(\d{1,2})日", html)
    date = None
    if m:
        try:
            date = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            date = None

    # 14 场对阵: <td class="div_shupai" title="主队&nbsp;VS&nbsp;客队">主队</td>
    titles = re.findall(r'class="div_shupai" title="([^"]*)"', html)
    # 结果: <span class="cfont5 ">0/1/3</span>  (3=主胜 1=平 0=主负)
    opts = re.findall(r'class="cfont5 ?">(\d)</span>', html)

    def _clean(s):
        return s.replace("&nbsp;", " ").replace(" ", " ").strip()

    matches = []
    for i, t in enumerate(titles):
        if len(matches) >= 14:
            break
        parts = re.split(r"\s*[Vv][Ss]\s*", t)
        if len(parts) < 2:
            continue
        opt = int(opts[i]) if i < len(opts) else None
        matches.append({"home": _clean(parts[0]), "away": _clean(parts[1]), "opt": opt})

    prize = None
    m = re.search(r">任九</td>\s*<td>\s*([\d,]+)\s*</td>\s*<td>\s*([\d,]+)\s*</td>", html)
    if m:
        try:
            prize = float(m.group(2).replace(",", ""))
        except ValueError:
            prize = None
    return {"date": date, "matches": matches, "rj_prize": prize}


def load_xlsx() -> dict:
    """xlsx -> {(竞彩home,竞彩away): [(日期, wh终盘胜/平/负), ...]}。"""
    df = pd.read_excel(XLSX, header=None, skiprows=2, usecols=[1, 6, 9, 10, 31, 32, 33])
    df.columns = ["year", "match_time", "home", "away", "wh_ch", "wh_cd", "wh_ca"]
    df = df.dropna(subset=["home", "away", "wh_ch", "wh_cd", "wh_ca"])
    # match_time 形如 "01-02 01:30" 或含首尾空格
    df["md"] = df["match_time"].astype(str).str.strip().str[:5]

    lookup = defaultdict(list)
    for _, r in df.iterrows():
        try:
            y = int(r["year"])
            mo, da = (int(x) for x in r["md"].split("-"))
            d = datetime.date(y, mo, da)
        except (ValueError, TypeError):
            continue
        odds = (float(r["wh_ch"]), float(r["wh_cd"]), float(r["wh_ca"]))
        lookup[(str(r["home"]).strip(), str(r["away"]).strip())].append((d, odds))
    return lookup


def resolve_team(name: str) -> str:
    return ALIAS.get(name, name)


def lookup_odds(lookup, home, away, draw_date) -> tuple:
    """按(主,客)找欧赔, 取与开奖日期最接近且相差<=5天的场次。返回 (胜,平,负) 或 None。"""
    key = (resolve_team(home), resolve_team(away))
    cands = lookup.get(key)
    if not cands:
        return None
    if draw_date is None:
        return cands[0][1]
    best, best_gap = None, 999
    for d, odds in cands:
        gap = abs((d - draw_date).days)
        if gap < best_gap:
            best, best_gap = odds, gap
    return best if best_gap <= 5 else None


def de_margin(h, d, a):
    rr = 1.0 / (1.0 / h + 1.0 / d + 1.0 / a)
    return rr / h, rr / d, rr / a, rr


def build_pick(cands):
    """挑最可能方向概率最高 9 场(单式)。cands: [{home,away,opt,odds}...]。"""
    out = []
    for m in cands:
        h, d, a = m["odds"]
        ph, pd, pa, _ = de_margin(h, d, a)
        label, prob = max(("胜", ph), ("平", pd), ("负", pa), key=lambda x: x[1])
        out.append({**m, "pick": label, "prob": prob})
    out.sort(key=lambda c: c["prob"], reverse=True)
    return out[:9]


REN9_SCHEMA = """
CREATE TABLE IF NOT EXISTS ren9_period (
  period TEXT PRIMARY KEY,
  date TEXT,
  rj_prize REAL,
  n_join INTEGER,
  n_pick INTEGER,
  hit INTEGER,
  joint REAL
);
CREATE TABLE IF NOT EXISTS ren9_match (
  period TEXT,
  idx INTEGER,
  home TEXT,
  away TEXT,
  result TEXT,
  wh_h REAL, wh_d REAL, wh_a REAL,
  picked INTEGER,
  pick TEXT,
  prob REAL,
  hit INTEGER,
  PRIMARY KEY (period, idx)
);
"""


def init_db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(config.DB_PATH))
    conn.executescript(REN9_SCHEMA)
    conn.commit()
    return conn


def save_period(conn, period, date, rj_prize, matches, picks):
    """落库一期: 期汇总 + 全部场次明细(欧赔/赛果/是否挑中/方向/命中)。

    matches: [{home,away,opt,odds?}](全部对阵, 含未 join 欧赔的场)
    picks: [{home,away,opt,odds,pick,prob}](挑中的9场)
    """
    pick_map = {(p["home"], p["away"]): p for p in picks}
    hit = all(p["opt"] == {"胜": 3, "平": 1, "负": 0}[p["pick"]] for p in picks)
    joint = 1.0
    for p in picks:
        joint *= p["prob"]

    conn.execute(
        "INSERT OR REPLACE INTO ren9_period "
        "(period, date, rj_prize, n_join, n_pick, hit, joint) VALUES (?,?,?,?,?,?,?)",
        (period, date.isoformat() if date else "", rj_prize,
         len(matches), len(picks), int(hit), joint))

    for i, m in enumerate(matches, 1):
        odds = m.get("odds")
        pk = pick_map.get((m["home"], m["away"]))
        picked = 1 if pk else 0
        pick = pk["pick"] if pk else None
        prob = pk["prob"] if pk else None
        mhit = None
        if pk and m["opt"] is not None:
            mhit = int(m["opt"] == {"胜": 3, "平": 1, "负": 0}[pk["pick"]])
        conn.execute(
            "INSERT OR REPLACE INTO ren9_match "
            "(period, idx, home, away, result, wh_h, wh_d, wh_a, picked, pick, prob, hit) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (period, i, m["home"], m["away"],
             str(m["opt"]) if m["opt"] is not None else None,
             odds[0] if odds else None, odds[1] if odds else None, odds[2] if odds else None,
             picked, pick, prob, mhit))
    conn.commit()


def main():
    ap = argparse.ArgumentParser(description="回测任选9推选策略")
    ap.add_argument("--days", type=int, default=365, help="回测近 N 天(默认365)")
    ap.add_argument("--limit", type=int, default=0, help="只回测最近 N 期(0=不限, 覆盖 --days)")
    ap.add_argument("--sleep", type=float, default=1.0, help="请求间隔(秒, 500.com 约1req/s)")
    ap.add_argument("--verbose", action="store_true", help="逐期打印明细")
    ap.add_argument("--no-save", action="store_true", help="不落库(默认落库到 ft_wealth.db)")
    args = ap.parse_args()

    print("加载竞彩 xlsx(威廉希尔终盘)...")
    lookup = load_xlsx()
    print(f"  竞彩场次(有威廉希尔终盘): {sum(len(v) for v in lookup.values())}")

    periods = list_periods()
    print(f"开奖期列表共 {len(periods)} 期\n")

    cutoff = datetime.date.today() - datetime.timedelta(days=args.days)

    summary = []  # 每期 {period, date, n_join, n_pick, hit, prize, joint}
    conn = None if args.no_save else init_db()
    done = 0
    skipped_no_odds = 0  # 欧赔覆盖<9 被跳过的期
    in_range = 0
    for period in periods:
        if args.limit and done >= args.limit:
            break
        time.sleep(args.sleep)
        try:
            info = parse_kaijiang(fetch(KJ_URL.format(period=period)))
        except Exception as e:
            print(f"[{period}] 开奖页失败: {e}")
            continue
        # 列表降序: 一旦早于起点, 后面都更早, 直接停
        if not info["date"] or info["date"] < cutoff:
            break
        in_range += 1
        if len(info["matches"]) < 14:
            continue

        # join 欧赔: matches=全部14场(含无欧赔), cands=有欧赔且已开奖的场
        matches = []
        n_join = 0
        for m in info["matches"]:
            odds = lookup_odds(lookup, m["home"], m["away"], info["date"])
            matches.append({**m, "odds": odds})
            if odds and m["opt"] is not None:
                n_join += 1
        cands = [m for m in matches if m["odds"] and m["opt"] is not None]
        if len(cands) < 9:
            skipped_no_odds += 1
            continue

        picks = build_pick(cands)
        if len(picks) < 9:
            continue

        hit = all(p["opt"] == {"胜": 3, "平": 1, "负": 0}[p["pick"]] for p in picks)
        joint = 1.0
        for p in picks:
            joint *= p["prob"]
        prize = info["rj_prize"] if hit else 0.0
        summary.append({
            "period": period, "date": info["date"], "n_join": n_join,
            "n_pick": len(picks), "hit": hit, "prize": prize, "joint": joint,
        })
        if conn is not None:
            save_period(conn, period, info["date"], info["rj_prize"], matches, picks)
        done += 1

        if args.verbose or hit:
            mark = "★中奖" if hit else "未中"
            print(f"[{period}] {info['date']}  欧赔覆盖{n_join}/14  "
                  f"9场全中概率≈{joint*100:.2f}%  → {mark}"
                  f"{f'  任九奖金{prize:.0f}元' if hit else ''}")

    if conn is not None:
        conn.close()

    # 汇总
    n = len(summary)
    wins = [s for s in summary if s["hit"]]
    n_win = len(wins)
    total_prize = sum(s["prize"] for s in wins)
    total_cost = n * 2.0
    avg_joint = sum(s["joint"] for s in summary) / n if n else 0
    print("\n" + "=" * 72)
    print(f"回测区间            {cutoff} ~ 今天")
    print(f"区间内期数          {in_range} 期(其中 {skipped_no_odds} 期欧赔覆盖<9被跳过)")
    print(f"实际回测期数        {n} 期")
    print(f"平均欧赔覆盖        {sum(s['n_join'] for s in summary)/n:.1f}/14 场" if n else "-")
    print(f"中奖期数            {n_win} 期")
    print(f"中奖概率            {n_win/n*100:.2f}%  ({n_win}/{n})" if n else "-")
    print(f"平均每期命中概率(模型)  {avg_joint*100:.2f}%")
    print(f"总投入(1注2元/期)   {total_cost:.0f} 元")
    print(f"中奖总金额          {total_prize:.0f} 元")
    print(f"净盈亏              {total_prize - total_cost:+.0f} 元")
    print(f"收益率(ROI)         {(total_prize - total_cost)/total_cost*100:+.2f}%" if n else "-")
    if wins:
        print(f"单次中奖奖金区间    {min(s['prize'] for s in wins):.0f} ~ {max(s['prize'] for s in wins):.0f} 元")


if __name__ == "__main__":
    main()
