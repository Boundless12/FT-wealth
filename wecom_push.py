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


RESULT_CODE = {"胜": "3", "平": "1", "负": "0"}   # 足彩记法: 3=胜 1=平 0=负
RESULT_LEGEND = "3=胜 1=平 0=负"
RESULT_COLOR = "warning"   # 企业微信 markdown 颜色: info=绿 warning=橙 comment=灰
GAP = ["", "　", ""]       # 企业微信会吞掉纯空行, 用全角空格撑一行, 保证块间看得出间隔


def _code(c: dict) -> str:
    """场次结果的足彩数字记法(3=胜 1=平 0=负), 便于对照投注单。"""
    return RESULT_CODE.get(str(c.get("pick", ""))[:1], "-")


def _pick_lines(picks) -> list:
    """任九推选场次 → markdown 行(序. **联赛 主 vs 客 → 选项** 橙色结果数字 · 概率)。

    结果数字放在加粗外、改用 <font color>: 企业微信下加粗时灵时不灵,
    橙色数字一眼可辨, 也方便直接照抄到投注单。
    """
    return [f"{c['idx']}. **{c['league']} {c['home']} vs {c['away']} → {c['pick']}** "
            f"<font color='{RESULT_COLOR}'>{_code(c)}</font> · {c['prob']}%"
            for c in picks]


def build_message(dash: dict) -> str:
    """由看板快照 dash 组装推送: 只有任选9原方案 + 任选9魔法两块。

    竞彩场次/3串1/胜负彩14场一律不进推送, 保持手机上一屏看完、可照单投注;
    每场结果带足彩数字记法(3=胜 1=平 0=负), 魔法块不标注改了哪几场。
    块标题不用 # 标题(企业微信下 # 标题紧邻那一行的加粗不生效), 只用空行分隔。
    """
    ren9 = dash.get("ren9") or {}
    magic = dash.get("ren9_magic") or {}
    period = ren9.get("period") or magic.get("period", "")

    lines = [f"任选9 第 {period} 期 (记法 {RESULT_LEGEND})"]

    if ren9.get("picks"):
        lines += GAP + ["**原方案 · 挑最稳9场**", ""] + _pick_lines(ren9["picks"])
    else:
        lines += GAP + ["暂无任九数据(当期未开售或抓取失败)"]

    if magic.get("picks"):
        lines += GAP + ["**用魔法打败魔法 · 随机改4场**", ""] + _pick_lines(magic["picks"])

    for key, title in (("ren9_combo_8", "8元复式 · 4注"), ("ren9_combo_16", "16元复式 · 8注")):
        combo = dash.get(key) or {}
        legs = combo.get("legs") or []
        if not legs:
            continue
        lines += GAP + [f"**{title}** · 双选 {len(combo.get('double_idx') or [])} 场 · 覆盖 {combo.get('cover', '—')}%", ""]
        lines += [f"{c['idx']}. {c['home']}vs{c['away']} <font color='{RESULT_COLOR}'>{c['codes']}</font>"
                  for c in legs if c.get("is_double")]
        lines += ["未标场次照原方案(全选首方向)"]
        lines += ["注: " + " ".join(t["codes"] for t in (combo.get("tickets") or []))]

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
        "ren9_magic": {
            "period": "26117",
            "picks": [{"idx": 3, "league": "英超", "home": "曼城", "away": "利物浦",
                       "pick": "平", "prob": 21.0}],
        },
    }
    push_markdown(build_message(demo))
