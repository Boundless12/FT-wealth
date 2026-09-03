"""企业微信群机器人推送: follow_market 跑完结果后推送摘要到企业微信。

配置(环境变量, 不硬编码、不入库、不进 git):
  WECOM_WEBHOOK = 企业微信群机器人 Webhook 完整地址
                  (https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=...)

未配置则打印提示并跳过推送。
"""
import os
import sys

import requests

# Windows 控制台默认 GBK, 打印 emoji 会抛 UnicodeEncodeError 中断流程; 统一切 UTF-8
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

WEBHOOK = os.environ.get("WECOM_WEBHOOK", "")


def push_markdown(content: str) -> bool:
    """推送 markdown 消息到企业微信群机器人。未配置 webhook 时跳过并返回 False。"""
    if not WEBHOOK:
        print("未配置 WECOM_WEBHOOK, 跳过企业微信推送")
        return False
    payload = {"msgtype": "markdown", "markdown": {"content": content}}
    try:
        r = requests.post(WEBHOOK, json=payload, timeout=15)
        data = r.json()
        if data.get("errcode") == 0:
            print("企业微信推送成功")
            return True
        print(f"企业微信推送失败: {data}")
        return False
    except Exception as e:
        print(f"企业微信推送异常: {e}")
        return False


def _ren9_redundant(dash) -> bool:
    """任九是否恰为胜负彩14场的前 9 场(当前「挑最稳9场」实现恒成立), 是则推送可省。"""
    wdl14 = dash.get("wdl14")
    ren9 = dash.get("ren9")
    if not (wdl14 and ren9 and wdl14.get("picks") and ren9.get("picks")):
        return False
    w9 = [c.get("idx") for c in wdl14["picks"][:9]]
    r9 = [c.get("idx") for c in ren9["picks"]]
    return len(r9) == 9 and w9 == r9


def build_message(dash: dict) -> str:
    """由看板快照 dash 组装 markdown 摘要(3串1 + 胜负彩14场 + 任选9 推选)。"""
    lines = [
        f"## 足彩跟盘推选 {dash.get('fetched_at', '')}",
        f"> 竞彩可售场次 **{dash.get('n_matches', 0)}** 场 · 欧赔去水(市场最优预测, 非盈利建议)",
    ]

    parlay = dash.get("parlay")
    if parlay and parlay.get("groups"):
        lines.append("")
        lines.append("### 竞彩 3串1 方案")
        for g in parlay["groups"]:
            lines.append(f"**{g['name']}**({g['desc']}) · 全中率 {g['hit']}% · 欧赔串 {g['odds_parlay']}")
            for l in g.get("legs", []):
                lines.append(f"- {l['league']} {l['home']} vs {l['away']} · "
                             f"选 **{l['pick']}** {l['prob']}%")

    wdl14 = dash.get("wdl14")
    if wdl14 and wdl14.get("picks"):
        lines.append("")
        lines.append(f"### 胜负彩14场 第 {wdl14.get('period', '')} 期")
        for c in wdl14["picks"]:
            lines.append(f"{c['idx']}. {c['league']} {c['home']} vs {c['away']} · "
                         f"选 **{c['pick']}** {c['prob']}%")

    ren9 = dash.get("ren9")
    if ren9 and ren9.get("picks") and not _ren9_redundant(dash):
        lines.append("")
        lines.append(f"### 任选9 第 {ren9.get('period', '')} 期")
        for c in ren9["picks"]:
            lines.append(f"{c['idx']}. {c['league']} {c['home']} vs {c['away']} · "
                         f"选 **{c['pick']}** {c['prob']}%")

    lines.append("")
    lines.append("⚠️ 足彩为奖池玩法, 市场有效无正期望; 仅作参考")
    return "\n".join(lines)


if __name__ == "__main__":
    # 单独测试: 推送一段示例消息
    demo = {
        "fetched_at": "2026-09-02 12:00:00",
        "n_matches": 20,
        "wdl14": {
            "period": "26117",
            "picks": [{"idx": 1, "league": "英超", "home": "曼城", "away": "利物浦",
                       "pick": "胜(曼城)", "prob": 72.0}],
        },
        "ren9": {
            "period": "26117",
            "picks": [{"idx": 3, "league": "英超", "home": "曼城", "away": "利物浦",
                       "pick": "胜(曼城)", "prob": 72.0}],
        },
    }
    push_markdown(build_message(demo))
