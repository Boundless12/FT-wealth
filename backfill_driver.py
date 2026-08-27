"""竞彩历史数据分批回填驱动:切分日期区间 → 逐批调用 fetch_okooo → 批间冷却 → 断点续跑。

解决长区间(数月~2 年)回填的两大问题:
1. WAF 分批:每批 chunk_days 天(默认 15,约 34 请求,低于阿里云 WAF ~60 次阈值),批间冷却。
2. 断点续跑:状态文件记录已完成的 (start,end) 批次,重跑自动跳过已完成批次;
   结合 fetch_okooo 的 match_id 幂等落库,任何中断/暂停都不影响后续批次,合并后数据无重复。

数据对齐保证:
- 每行 date = 比赛日(开奖页日期),非竞彩期号;
- fetch_okooo 用 --pad 2 让 endodds 期号窗口两侧各扩 2 天,批次边界不丢场次。

用法:
  python backfill_driver.py --start 2025-08-26 --end 2026-05-27 [--state backfill_state.json]
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import time

DEFAULT_STATE = "backfill_state.json"


def chunk_ranges(start, end, days):
    cur = datetime.date.fromisoformat(start)
    stop = datetime.date.fromisoformat(end)
    while cur <= stop:
        nxt = min(cur + datetime.timedelta(days=days - 1), stop)
        yield cur.isoformat(), nxt.isoformat()
        cur = nxt + datetime.timedelta(days=1)


def load_state(path):
    try:
        with open(path, encoding="utf-8") as f:
            return set(tuple(x) for x in json.load(f))
    except (FileNotFoundError, json.JSONDecodeError, ValueError):
        return set()


def save_state(path, done):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(sorted(done), f, ensure_ascii=False)
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True, help="开始日期 YYYY-MM-DD")
    ap.add_argument("--end", required=True, help="结束日期 YYYY-MM-DD")
    ap.add_argument("--chunk-days", type=int, default=15, help="每批天数(默认 15)")
    ap.add_argument("--sleep", type=float, default=2.5, help="请求间隔秒(默认 2.5)")
    ap.add_argument("--cooldown", type=int, default=300, help="批间冷却秒(默认 300)")
    ap.add_argument("--state", default=DEFAULT_STATE, help="断点状态文件")
    ap.add_argument("--team-score", action="store_true",
                    help="转发给 fetch_okooo:只补全队名+全场比分(跳过欧赔)")
    args = ap.parse_args()

    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    done = load_state(args.state)
    chunks = list(chunk_ranges(args.start, args.end, args.chunk_days))
    skipped = sum(1 for s, e in chunks if (s, e) in done)
    print(f"共 {len(chunks)} 批: {args.start} ~ {args.end} "
          f"(每批 {args.chunk_days} 天, sleep {args.sleep}s, 冷却 {args.cooldown}s)",
          flush=True)
    if skipped:
        print(f"状态文件命中 {skipped} 批已完成,将跳过", flush=True)

    total = 0
    for i, (s, e) in enumerate(chunks, 1):
        if (s, e) in done:
            print(f"=== 批 {i}/{len(chunks)}: {s} ~ {e} 已跳过 ===", flush=True)
            continue
        t0 = time.time()
        print(f"=== 批 {i}/{len(chunks)}: {s} ~ {e} "
              f"({datetime.datetime.now():%H:%M:%S}) ===", flush=True)
        cmd = [sys.executable, "fetch_okooo.py", "--start", s, "--end", e,
               "--pad", "2", "--sleep", str(args.sleep)]
        if args.team_score:
            cmd.append("--team-score")
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=env)
        if r.stdout:
            print(r.stdout, end="", flush=True)
        if r.returncode != 0:
            print(f"  [批 {i}] 退出码 {r.returncode}: {r.stderr.strip()}", flush=True)
        m = re.search(r"累计(?:写入|补全) (\d+) (?:条|场)", r.stdout)
        n = int(m.group(1)) if m else 0
        total += n
        print(f"  [批 {i}] yield={n}, 累计={total}, 耗时 {time.time()-t0:.0f}s",
              flush=True)
        done.add((s, e))
        save_state(args.state, done)
        if i < len(chunks):
            print(f"  [批 {i}] 冷却 {args.cooldown}s ...", flush=True)
            time.sleep(args.cooldown)
    print(f"全部完成: {len(chunks)} 批, 本次累计 {total} 条", flush=True)


if __name__ == "__main__":
    main()
