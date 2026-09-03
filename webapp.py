"""足彩跟盘 Web 看板 — 手机浏览器查看 在售场次赔率 / 胜负彩14场 / 任选9 方案.

只读 output/dashboard.json (由 follow_market.py 抓取后写入), 不重新抓取 okooo.
重抓数据请在本机跑 `python follow_market.py`。

运行:
    pip install fastapi uvicorn
    python webapp.py --port 8000

手机端: 浏览器打开 http://<电脑局域网IP>:8000 (启动时打印局域网地址)
"""
from __future__ import annotations

import argparse
import json
import socket
import sys
from pathlib import Path

# Windows 控制台默认 GBK, 打印 emoji(⚠️) 会抛 UnicodeEncodeError 中断流程; 统一切 UTF-8
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

import config

BASE = Path(__file__).resolve().parent
STATIC_DIR = BASE / "webapp"
SNAPSHOT = config.DASHBOARD_JSON

app = FastAPI(title="足彩跟盘看板", version="1.0.0")


def _lan_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


@app.get("/api/dashboard")
def api_dashboard():
    if not SNAPSHOT.exists():
        return {"fetched_at": None, "n_matches": 0, "matches": [], "parlay": None,
                "wdl14": None, "ren9": None,
                "error": "暂无快照, 请先运行 python follow_market.py"}
    try:
        return json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    except Exception as e:
        return {"error": str(e), "n_matches": 0, "matches": [], "parlay": None,
                "wdl14": None, "ren9": None}


@app.get("/api/health")
def api_health():
    return {"status": "ok", "lan_ip": _lan_ip(),
            "snapshot": str(SNAPSHOT), "has_snapshot": SNAPSHOT.exists()}


# 静态前端 (index.html / manifest.json / sw.js) — 最后挂载, 让 /api 优先匹配
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")


if __name__ == "__main__":
    import uvicorn

    parser = argparse.ArgumentParser(description="足彩跟盘 Web 看板")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    ip = _lan_ip()
    print("\n  足彩跟盘看板已启动")
    print(f"  本机: http://127.0.0.1:{args.port}")
    print(f"  手机: http://{ip}:{args.port}   (需同一 WiFi)")
    if not SNAPSHOT.exists():
        print("  ⚠️ 暂无快照: 先运行 python follow_market.py 抓一次数据")
    print()

    uvicorn.run(app, host=args.host, port=args.port)
