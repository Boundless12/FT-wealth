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
               "&LotteryNo={date}&act=get_oupan&index=0&LotteryType=SportteryNWDL")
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
    """抓开奖页,返回 [{match_id, league, home, away, ft_score, result}]。"""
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
        # 胜平负赛果:该行第一个 font_red 数字(3/1/0)
        result = re.search(r'<b class="font_red">([310])</b>', tr)
        if not result:
            continue
        rows.append({
            "match_id": mid.group(1),
            "league": league.group(1) if league else "",
            "home": teams[0],
            "away": teams[1],
            "result": RESULT_MAP[result.group(1)],
        })
    return rows


def fetch_endodds(date: str) -> dict:
    """抓终盘欧赔,返回 {match_id: [胜, 平, 负]}。"""
    resp = requests.get(ENDODDS_URL.format(date=date), headers=HEADERS, timeout=30)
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


def main():
    ap = argparse.ArgumentParser(description="抓澳客竞彩历史赛果+欧赔落库")
    ap.add_argument("--start", required=True, help="开始日期 YYYY-MM-DD")
    ap.add_argument("--end", required=True, help="结束日期 YYYY-MM-DD")
    ap.add_argument("--sleep", type=float, default=DEFAULT_SLEEP,
                    help=f"请求间隔秒(默认 {DEFAULT_SLEEP},加 ±20%% 抖动)")
    args = ap.parse_args()

    dates = []
    cur = datetime.date.fromisoformat(args.start)
    end = datetime.date.fromisoformat(args.end)
    while cur <= end:
        dates.append(cur.isoformat())
        cur += datetime.timedelta(days=1)

    # 第一遍:拉全日期范围的欧赔,建全局 match_id -> [胜,平,负]
    global_odds = {}
    for i, date in enumerate(dates, 1):
        data = request_with_retry(lambda d=date: fetch_endodds(d), f"endodds {date}")
        if data is not None:
            global_odds.update(data)
        print(f"  [{i}/{len(dates)}] endodds {date}: {len(data or {})} 场")
        sleep_jitter(args.sleep)

    # 第二遍:拉开奖页,按 match_id 与全局欧赔 join(解耦日期)
    store = Store()
    total = 0
    for i, date in enumerate(dates, 1):
        kaijiang = request_with_retry(lambda d=date: fetch_kaijiang(d), f"开奖 {date}")
        if kaijiang is None:
            print(f"  [{i}/{len(dates)}] 开奖 {date}: 失败")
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
                "league": k["league"],
                "win_bonus": w,
                "draw_bonus": d,
                "lose_bonus": l,
                "result": k["result"],
            })
        if rows:
            store.insert_same_odds(rows)
            total += len(rows)
        print(f"  [{i}/{len(dates)}] {date}: 开奖 {len(kaijiang)} 场, 命中欧赔 {len(rows)} 场")
        sleep_jitter(args.sleep)

    store.close()
    print(f"完成,累计写入 {total} 条同奖历史")


if __name__ == "__main__":
    main()
