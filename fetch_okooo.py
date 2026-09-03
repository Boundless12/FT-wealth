"""从澳客网(okooo.com)抓竞彩历史赛果+完整三路欧赔,落库 same_odds_history。

数据源:
- 开奖页(服务器渲染 GBK): 联赛/主客队/全场比分/赛果(3胜1平0负)/中奖奖金,含 match_id
- endodds 接口(JSON): match_id -> [欧赔胜,欧赔平,欧赔负] 完整三路

用法:
  python fetch_okooo.py --start 2024-08-24 --end 2024-08-25
"""
import argparse
import datetime
import random
import re
import time

import requests

from store import Store

KAJIANG_URL = "https://www.okooo.com/jingcai/kaijiang/"
ENDODDS_URL = ("https://www.okooo.com/ajax/"
               "?method=odds.sporttery.endodds&format=json"
               "&LotteryNo={date}&act=get_oupan&index={index}&LotteryType=SportteryNWDL")
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"),
    "Referer": "https://www.okooo.com/jingcai/shengpingfu/",
}

RESULT_MAP = {"3": "W", "1": "D", "0": "L"}
# 默认请求间隔(秒):实测 <0.5s 会触发阿里云 WAF,取 2.5s 并加随机抖动
DEFAULT_SLEEP = 2.5


def sleep_jitter(seconds: float):
    """带 ±20% 抖动的休眠,避免固定节律被反爬识别。"""
    time.sleep(seconds * random.uniform(0.8, 1.2))


def fetch_kaijiang(date: str) -> list:
    """抓开奖页,返回 [{match_id, league, home, away, fthg, ftag, result}]。"""
    resp = requests.get(KAJIANG_URL,
                        params={"StartDate": date, "EndDate": date},
                        headers=HEADERS, timeout=30)
    resp.encoding = "gbk"
    html = resp.text

    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html, flags=re.S):
        mid = re.search(r"/soccer/match/(\d+)/", tr)
        if not mid:
            continue
        league = re.search(r'namebox">([^<]+)<', tr)
        teams = re.findall(r'namebox link_blue[^>]*>([^<]+)<', tr)
        if len(teams) < 2:
            continue
        # 全场比分:<td class="border2">X-Y</td>(半场是 <td>X-Y</td>、奖金是小数、半全场在 <b> 内)
        ft = re.search(r'<td class="border2">(\d+)-(\d+)</td>', tr)
        if not ft:
            continue
        # 胜平负赛果:该行第一个 font_red 数字(3/1/0)
        result = re.search(r'<b class="font_red">([310])</b>', tr)
        if not result:
            continue
        rows.append({
            "match_id": mid.group(1),
            "league": league.group(1) if league else "",
            "home": teams[0],
            "away": teams[1],
            "fthg": int(ft.group(1)),
            "ftag": int(ft.group(2)),
            "result": RESULT_MAP[result.group(1)],
        })
    return rows


def fetch_endodds(date: str, index: int = 0) -> dict:
    """抓终盘欧赔,返回 {match_id: [胜, 平, 负]}。

    index 选公司: 0=99家平均, 2=澳门, 3=威廉希尔, 4=bet365, 5=立博, 6=bwin。
    """
    resp = requests.get(ENDODDS_URL.format(date=date, index=index), headers=HEADERS, timeout=30)
    try:
        return (resp.json() or {}).get("sporttery_endodds_response") or {}
    except ValueError:
        # 返回非 JSON(通常是被 WAF 拦截的 HTML 挑战页)
        raise RuntimeError(f"WAF 拦截(响应非 JSON,HTTP {resp.status_code})")


def request_with_retry(fn, label: str, retries: int = 2):
    """带重试的请求:WAF 拦截(RuntimeError)等 60s 重试,其余错误直接跳过。"""
    for attempt in range(retries):
        try:
            return fn()
        except RuntimeError as e:
            print(f"  {label} {e}; 等 60s 重试({attempt + 1}/{retries})")
            time.sleep(60)
        except requests.RequestException as e:
            print(f"  {label} 请求失败: {e}")
            return None
    return None


def date_range(start: str, end: str) -> list:
    """闭区间 [start, end] 的 ISO 日期列表。"""
    dates = []
    cur = datetime.date.fromisoformat(start)
    stop = datetime.date.fromisoformat(end)
    while cur <= stop:
        dates.append(cur.isoformat())
        cur += datetime.timedelta(days=1)
    return dates


def backfill_team_score(start: str, end: str, sleep: float = DEFAULT_SLEEP) -> int:
    """只补全队名+全场比分(跳过欧赔),按 match_id 幂等,返回写入场次数。

    供增量回填复用:predict_live_deprecated 预测前会据此把库中赛果补到昨日。
    """
    store = Store()
    total = 0
    try:
        kai_dates = date_range(start, end)
        for i, date in enumerate(kai_dates, 1):
            kaijiang = request_with_retry(lambda d=date: fetch_kaijiang(d), f"开奖 {date}")
            if kaijiang is None:
                print(f"  [{i}/{len(kai_dates)}] 开奖 {date}: 失败")
                sleep_jitter(sleep)
                continue
            rows = [{
                "match_id": k["match_id"], "date": date, "league": k["league"],
                "home": k["home"], "away": k["away"],
                "fthg": k["fthg"], "ftag": k["ftag"], "result": k["result"],
            } for k in kaijiang]
            if rows:
                store.upsert_team_score(rows)
                total += len(rows)
            print(f"  [{i}/{len(kai_dates)}] {date}: 开奖 {len(kaijiang)} 场, 补全 {len(rows)} 场")
            sleep_jitter(sleep)
    finally:
        store.close()
    return total


def main():
    ap = argparse.ArgumentParser(description="抓澳客竞彩历史赛果+欧赔落库")
    ap.add_argument("--start", required=True, help="开始日期 YYYY-MM-DD(开奖/比赛日)")
    ap.add_argument("--end", required=True, help="结束日期 YYYY-MM-DD(开奖/比赛日)")
    ap.add_argument("--pad", type=int, default=2,
                    help="endodds 期号窗口相对开奖日期两侧各扩展的天数(默认 2)")
    ap.add_argument("--sleep", type=float, default=DEFAULT_SLEEP,
                    help=f"请求间隔秒(默认 {DEFAULT_SLEEP},加 ±20%% 抖动)")
    ap.add_argument("--team-score", action="store_true",
                    help="只补全队名+全场比分(跳过欧赔,按 match_id 幂等更新)")
    args = ap.parse_args()

    kai_dates = date_range(args.start, args.end)

    if args.team_score:
        total = backfill_team_score(args.start, args.end, args.sleep)
        print(f"完成,累计补全 {total} 场队名比分")
        return

    # endodds 按「竞彩期号」、开奖页按「比赛日」两套日期,期号通常早于/等于比赛日。
    # 拉期号窗口两侧各扩 pad 天,确保开奖窗口内每场的 match_id 都能命中全局欧赔。
    odds_start = (datetime.date.fromisoformat(args.start)
                  - datetime.timedelta(days=args.pad)).isoformat()
    odds_end = (datetime.date.fromisoformat(args.end)
                + datetime.timedelta(days=args.pad)).isoformat()
    odds_dates = date_range(odds_start, odds_end)

    # 第一遍:拉期号窗口的欧赔,建全局 match_id -> [胜,平,负]
    global_odds = {}
    for i, date in enumerate(odds_dates, 1):
        data = request_with_retry(lambda d=date: fetch_endodds(d), f"endodds {date}")
        if data is not None:
            global_odds.update(data)
        print(f"  [{i}/{len(odds_dates)}] endodds {date}: {len(data or {})} 场")
        sleep_jitter(args.sleep)

    # 第二遍:拉开奖页,按 match_id 与全局欧赔 join(解耦日期)
    store = Store()
    total = 0
    for i, date in enumerate(kai_dates, 1):
        kaijiang = request_with_retry(lambda d=date: fetch_kaijiang(d), f"开奖 {date}")
        if kaijiang is None:
            print(f"  [{i}/{len(kai_dates)}] 开奖 {date}: 失败")
            sleep_jitter(args.sleep)
            continue

        rows = []
        for k in kaijiang:
            o = global_odds.get(k["match_id"])
            if not o or len(o) < 3:
                continue
            try:
                w, d, l = float(o[0]), float(o[1]), float(o[2])
            except ValueError:
                continue
            rows.append({
                "match_id": k["match_id"],
                "date": date,
                "league": k["league"],
                "home": k["home"],
                "away": k["away"],
                "fthg": k["fthg"],
                "ftag": k["ftag"],
                "win_bonus": w,
                "draw_bonus": d,
                "lose_bonus": l,
                "result": k["result"],
            })
        if rows:
            store.insert_same_odds(rows)
            total += len(rows)
        print(f"  [{i}/{len(kai_dates)}] {date}: 开奖 {len(kaijiang)} 场, 命中欧赔 {len(rows)} 场")
        sleep_jitter(args.sleep)

    store.close()
    print(f"完成,累计写入 {total} 条同奖历史")


if __name__ == "__main__":
    main()
