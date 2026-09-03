# 竞彩 / 足彩概率计算工具

把 `football_prob.py` 从硬编码演示脚本，升级为「真实数据管道 → SQLite 落库 → 回测框架 → 参数调优 → 实盘前向」的完整工具。用真实历史赛果评估并优化埃罗、六场、进球率、题材打分、价值分析等算法（理论来源《足球财富 欧赔与亚盘足彩研究 第二卷》）。

> 彩票仅娱乐，模型输出仅为数学推演，不构成投注建议。

> ⚠️ **2026-08-28 重要结论**：基于 24k 场多公司欧赔数据验证，《足球财富》基本面模型（埃罗/六场/进球/题材）预测能力**弱于市场欧赔**——市场去水隐含 Brier 0.575 已到顶，基本面模型 0.639。**预测请直接抄市场**（`follow_market.py`），基本面预测（`predict_live_deprecated.py` 等）仅作历史参考，不再作为预测依据。

---

## 1. 程序框架

```
┌─ 数据层 ─────────────────────────────────────────────────────────┐
│ fetch_footballdata.py   football-data.co.uk CSV → fixture（轨A 欧赔+赛果）│
│ fetch_football_data.py  football-data.org API → fixture（轨B 基本面）    │
│ fetch_sporttery.py      sporttery 竞彩实时 → jingcai_match（胜平负奖金） │
│ fetch_okooo.py          okooo 竞彩历史赛果+欧赔 → same_odds_history（待执行）│
│ store.py                SQLite 建表 / upsert / 查询                      │
│ config.py               路径、联赛/赛季配置；token 走环境变量            │
│ name_map.py             中英文队名映射（9 联赛）+ 全局队名反查           │
├─ 模型层 ─────────────────────────────────────────────────────────┤
│ football_prob.py        核心算法库（预测模型 + 赔率换算 + 价值 + 串关 + 同奖回查）│
├─ 评估层（轨A：历史回测）───────────────────────────────────────────┤
│ backtest.py             回测引擎（无前视重建基本面 + 客观题材映射）      │
│ metrics.py              Brier / LogLoss / 命中率 / 校准 / 价值 ROI      │
│ tune.py                 参数网格搜索（按赛季切分）                      │
├─ 实盘层（前向）──────────────────────────────────────────────────┤
│ follow_market.py        欧赔实时 → 去水 → 市场隐含概率 + 3串1推选 + 看板 │
│ parlay_pick.py          3串1 方案自动推选（稳健/价值/临场三策略）        │
│ webapp.py + webapp/     手机看板（PWA，FastAPI 只读快照）               │
│ predict_live_deprecated.py  基本面预测（已废弃，见 follow_market.py）    │
│ track.py                回填赛果 → 前向命中率 / Brier / ROI             │
└──────────────────────────────────────────────────────────────────┘
```

**数据源分工**

| 数据源 | 提供 | 用途 |
|---|---|---|
| football-data.co.uk | 历史赛果 + 欧洲赔率（行内对齐） | 轨A 算法回测（无需队名映射） |
| football-data.org | 积分榜 + 历史赛果（英文名，token 认证） | 实盘基本面 / 轨B |
| sporttery | 竞彩奖金 + 中文队名（实时） | 实盘竞彩奖金 / 轨B |
| okooo（澳客网） | 竞彩历史赛果 + 完整三路欧赔（endodds 接口，99家平均/威廉希尔/立博等） | 同奖回查历史库 + `follow_market.py` 实时赛程/欧赔（有 WAF，需慢速分批） |

**数据库**：SQLite 文件 `ft_wealth.db`，核心表 `fixture`（赛果+赔率）、`jingcai_match`（竞彩奖金）、`prediction`（实盘预测）、`same_odds_history`（同奖回查历史库，含去水隐含概率）。

---

## 2. 算法

### 核心预测模型（`football_prob.py`）

| 模型 | 机制 |
|---|---|
| **埃罗** | `胜=44.8+0.53×积分差`，`负=24.5−0.39×积分差`，平局取余；前 6 轮与上赛季历史实力差 50/50 融合；杯赛自动屏蔽 |
| **六场** | 近 6 场 W=3 / D=1 / L=0 计分，分差映射概率（查表，正负对称） |
| **进球率** | 场均进球差，4 条判定规则；<11 轮标警告 |
| **题材打分** | 四因子（实力/状态/交锋/战意）按联赛四阶段加权（初期/中期/争冠/保级），优势值 → 胜平负概率 |
| **融合** | 加权平均（默认 elo 0.30 / 六场 0.25 / 进球率 0.25 / 题材 0.20），归一化 |

### 赔率换算（`OddsMath`）

| 指标 | 公式 |
|---|---|
| 返还率 | `R = 1 / Σ(1/o_i)` |
| 去水隐含概率 | `p_i = (1/o_i) / Σ(1/o_i)` |
| 真实赔率 | `o_i × Σ(1/o_i)` |
| 抽水率 | `1 − 1/Σ(1/o_i)` |

### 价值分析（`value_analysis`）

| 指标 | 公式 |
|---|---|
| 价值差 | `融合概率 − 去水隐含概率`（百分点） |
| **EV 期望值** | `p_ref × o − 1`（每 1 元期望收益） |
| **凯利指数** | `o × p_ref`（以融合概率作参考概率） |

### 过关 / 串关（`ParlayMath`）

单关 = `2 × 倍数 × 赔率`；M串N 每注 = `2 × 倍数 × Π(赔率)`；注数 = `Σ C(M, size)`。关数上限 had/hhad=8、crs/ttg/hafu=6（混合取最小），单票封顶 500 万元。

### 同奖回查（去水隐含概率分桶）

把查询赔率**剥水成隐含概率**，在历史库中找**同一概率桶**（默认步长 0.05）的场次，统计历史 W/D/L 分布。这样**欧赔和竞彩奖金通用**（去水后落在同一概率空间），且比精确赔率匹配命中率高得多（0.05 桶下英超 16 季中位 21 个样本 vs 精确匹配 2 个）。

### 客观题材映射（`backtest.py build_theme`，可回测）

| 因子 | 数据来源 | 公式 |
|---|---|---|
| 实力 | 积分差 | `5 + 积分差/10` |
| 状态 | 近 6 场得分差 | `5 + (h6−a6)/3` |
| 交锋 | 历史对阵 | `5 + 2×(主胜−客胜)`，样本 <2 中性 |
| 战意 | 联赛排名 | 前2=8 / 前4=7 / 后3=7 / 中游=5 |

---

## 3. 结果评价（轨A 回测，英超 16 季 6080 场）

| 指标 | 模型 | 均匀基线 | 市场赔率基线 |
|---|---|---|---|
| Brier（0~2，越低越好） | 0.615 | 0.667 | **0.568** |
| LogLoss | 1.026 | 1.099 | **0.958** |
| 命中率 | 51.3% | 33.3% | **55.0%** |
| 价值注 ROI | **-6% ~ -10%** | — | — |

**结论**：模型明显优于「瞎猜」，但**弱于博彩公司赔率**；价值投注为负收益，即当前模型对赔率的偏离是噪声，**暂无可用优势**。

调参（`tune.py`，13 季训练 / 3 季验证）结论：最优参数样本外 LogLoss 1.0166 vs 默认 1.0189，提升微弱但无过拟合；最优权重 **elo↑0.4、theme↓0.1**，说明积分（埃罗）是最强信号、题材打分偏弱。跨联赛杯赛进一步暴露模型短板：对热门/强队系统性欠自信。

---

## 4. 环境与安装

- Python 3.10+
- 依赖：`requests`（抓取）、`fastapi` + `uvicorn`（手机看板）；其余用标准库 `sqlite3` / `csv`

```bash
pip install requests fastapi uvicorn
# 需要 football-data.org 时（免费版 TIER_ONE，10 次/分钟）
export FOOTBALL_DATA_TOKEN=你的token   # Windows PowerShell: $env:FOOTBALL_DATA_TOKEN="..."
```

---

## 5. 使用方法

### 预测 + 跟盘 + 手机看板

```bash
# 抓欧赔场次 → 去水输出隐含概率 + 3串1推选 + 胜负彩14场推选 + 任九推选 → 写快照 → 推送企业微信
python follow_market.py              # 需先配置 WECOM_WEBHOOK 环境变量，否则跳过推送

# 手机看板：手机连同一 WiFi，浏览器打开 http://<电脑局域网IP>:8000（启动时打印地址）
python webapp.py --port 8000         # 单独启动看板（不抓取，只读快照）

# 基本面预测（已废弃，仅历史参考）
python predict_live_deprecated.py
```

**企业微信推送**（可选）：`follow_market.py` 跑完会把 竞彩3串1 + 胜负彩14场 + 任选9 推选摘要推到企业微信群机器人。任九若恰是14场的前 9 场（当前「挑最稳9场」实现恒成立），推送时自动省略任九避免重复。设置环境变量：

```bash
# Windows PowerShell
$env:WECOM_WEBHOOK="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=你的key"
# Windows CMD（持久）
setx WECOM_WEBHOOK "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=你的key"
# Linux/macOS
export WECOM_WEBHOOK="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=你的key"
```

未配置时 `follow_market.py` 会打印提示并跳过推送。

**手机看板**（仿 chanlun 的 PWA 设计）：`follow_market.py` 抓取后写 `output/dashboard.json` 快照，`webapp.py`（FastAPI）只读该快照提供 `/api/dashboard`，前端在 `webapp/`（`index.html` + `manifest.json` + `sw.js`，可「添加到主屏幕」）。看板展示：在售场次欧赔+去水概率、竞彩3串1方案、胜负彩14场方案、任选9方案。计算与展示分离——看板不重新抓取，重跑 `follow_market.py` 即更新数据。

### 回测与调参（轨A）

```bash
python fetch_footballdata.py --leagues E0          # 下载欧赔+赛果落库
python backtest.py --league E0                     # 回测全部已落库赛季
python tune.py --league E0 --val-n 3               # 参数调优（最后 N 季作验证）
```

### 基本面与竞彩数据

```bash
python fetch_football_data.py --competition PL --seasons 2023,2024   # 基本面
python fetch_sporttery.py                                            # 竞彩实时奖金
python track.py                                                      # 回填赛果 + 前向指标
```

### 同奖回查历史库（待执行）

```bash
# 抓澳客竞彩历史赛果+欧赔落库；有阿里云 WAF，需慢速（默认 2.5s+抖动）
python fetch_okooo.py --start 2024-08-01 --end 2024-08-31
```

---

## 6. 待完善内容

**数据覆盖**
- **竞彩历史数据获取（待执行）**：`fetch_okooo.py` 已就绪、落库与查询逻辑已验证，但 okooo 的 endodds 接口有阿里云 WAF，连续抓取会触发拦截；需等 IP 冷却后慢速分批跑，或换数据源。
- 竞彩的沙职 / 韩职 / 亚冠 / 欧冠资格赛等，football-data.org 免费版不覆盖 → 实盘自动跳过（打印「未覆盖」）。
- 杯赛（英联赛杯 / 足总杯）能预测但**无法回填赛果**（football-data.org 无杯赛数据）。

**算法**
- 跨联赛杯赛缺「联赛等级先验」，导致强队被低估（当前最大短板）。
- 只做胜平负(had)，让球(hhad)/比分未做。
- name_map 首版可能有中文名对不上 sporttery 实际返回，靠 `predict_live_deprecated.py` 的「未匹配」清单人工补。

**工程**
- 调参网格可加六场映射概率、价值阈值等维度。
- 杯赛赛果暂无自动回填闭环，可加手工录入赛果入口。
