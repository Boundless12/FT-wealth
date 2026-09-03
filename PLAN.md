# 实施方案：okooo 回测 + 算法优化（P0 → P1 → P2）

> 状态：P0/P1/P2 已执行完毕（2026-08-27）。后续（2026-08-28）用 24k 场多公司欧赔数据下最终结论——**市场欧赔去水隐含即最优预测（Brier 0.575 到顶），基本面模型弱于市场**，预测改用 `follow_market.py`（`predict_live.py` 已废弃改名 `predict_live_deprecated.py`）。ROI 无正期望优势。

## 决策记录
- 用户拍板：P0 把两个正确性 bug 修了再量基线（is_cup_match 恒 False、league_point 2 年累进），后续 P1/P2 在修正后的基线上做增量。

## 关键事实（已确认，避免重查）
- **同奖回查不参与预测**：`football_prob.calc_match_total_prob` 里 `memory_same_odds` 只写进 report，不参与 fusion 概率。fusion = elo + six + goal + theme 加权（默认权重 elo0.30/six0.25/goal0.25/theme0.20）。→ 回测可 `db=None`，无同奖查前视问题。
- **杯赛屏蔽埃罗的前提**：`elo_predict` 在 `is_cup_match=True` 时返回 None，fusion 会跳过埃罗。但当前 `backtest.make_team_data` 硬编码 `is_cup_match=False`（backtest.py:87），杯赛也套埃罗 → bug。
- **league_point 2 年累进**：`okooo_fundamentals.build_state`（okooo_fundamentals.py:19-35）把 2 年全部场次累进到单个 `TeamState`，不按赛季重置，`league_point`/`league_round` 被放大、埃罗饱和 → bug。
- **数据**：`same_odds_history` 9265 场（69 联赛，2024-08-26~2026-08-25），8878 有欧赔、387 无欧赔仅赛果；100% 有 队名+比分+result。回测可评估样本 ≈8878 场。

## P0 — 修两 bug + okooo walk-forward 回测基线（~3h）

目标：无前视滚动回测 69 联赛，产出修正后的分联赛/杯赛基线，对比市场。

1. **联赛分类表**：手动归类 69 联赛为「国内联赛」/「杯赛」两类，写进配置（`config.py` 新常量 `CUP_LEAGUES` 或 `LEAGUE_TYPE`）。
   - 原则：杯赛 = 淘汰赛/分组赛/锦标赛（无积分榜）；国内联赛 = 有积分榜。
   - 杯赛例：欧冠/欧联/欧协联/欧国联/世亚预/世欧预/世南美预/国王杯/足总杯/英联杯/德国杯/法国杯/荷兰杯/葡萄牙杯/巴西杯/亚冠/亚冠杯/亚冠乙/亚协杯/世俱杯/世界杯/欧洲超级杯/社区盾杯/西超杯/德超杯/意超杯/天皇杯/日联杯/韩足总杯/女足东亚杯/女足亚洲杯/U20世界杯/U20亚洲杯/U21欧洲杯/FIFA系列赛/金杯赛/非洲杯/东亚杯/解放者杯/2024洲际杯/洲际杯/世外附加赛 等。
   - 国内联赛例：英超/英冠/英甲/德甲/德乙/西甲/意甲/法甲/法乙/荷甲/荷乙/葡超/巴西甲/美职/挪超/瑞典超/芬超/澳超/K联赛/J联赛/J2联赛/沙特联 等。
2. **修 is_cup_match**：`make_team_data` 增加 `is_cup_match` 参数，按分类表传入；杯赛 → True。同步 `predict_live_deprecated.py` 调用点。
3. **修 league_point 赛季重置**：walk-forward 增量状态按 `_season_start_year(date)` 分赛季建 `TeamState`（每季独立 points/gp/recent，赛季切换重置）；`league_round=当季gp+1`、`league_point=当季积分`。
4. **增量 walk-forward**：读全库按 `date` 分组逐日推进；每日先用「当日之前」的状态预测全部场次，预测完再把当日结果写入状态（严格无前视）。
5. **预测接线**：`make_team_data` + `build_theme` + `calc_match_total_prob(db=None, weights 默认)`；用欧赔 `win_bonus/draw_bonus/lose_bonus` 作市场基线。
6. **分层报告**：复刻 `backtest.report`，输出 总体 / 分联赛 / 国内 vs 杯赛 / 模型 vs 市场（Brier/LogLoss/命中率/价值ROI/校准）。仅 8878 有欧赔场次参与评估。

验收：无前视抽查（随机几场，预测只依赖更早场次）；杯赛分组埃罗确被屏蔽；产出分联赛基线表。

## P1 — 跨联赛杯赛历史归并（~1h）

目标：杯赛族（欧冠/欧联/欧协联，可扩 世俱杯/欧国联）球队历史跨 league 归并，解决「fixture 在欧联但历史在欧冠」漏数。

做法：`okooo_fundamentals.fundamentals_for` 对杯赛族做「合并视图」——按队名跨这些 league 聚合历史重建 state/h2h/prior_pts；回测的 walk-forward 状态对杯赛族按合并族聚合。

验证：P0 回测对比「归并前后」杯赛分组 Brier/价值 ROI。

## P2 — 联赛等级先验（~1.5-2h）

目标：给跨联赛杯赛引入联赛强度先验，解决强队被低估。

做法：设计联赛强度标量（联赛级 Elo 或积分缩放），在杯赛场次的 strength/theme 因子中融入两队联赛强度差；用 P0 回测做参数搜索，看价值注 ROI 是否真实改善（而非朝市场靠拢）。

## P3 / P4
- P3 name_alias 补余：随跑随补，不单列。
- P4 让球/比分玩法：延后，等 had 有优势。

## 耗时汇总
P0 ~3h / P1 ~1h / P2 ~1.5-2h，合计 ~5.5-6h。

## 验收总标准
- 每阶段用 P0 回测输出「阶段前 vs 阶段后」的 Brier/命中率/价值注 ROI 对比，改善才保留。
- 最终目标：模型价值注 ROI 由负转正或接近打平，且强队低估（杯赛大分歧）显著收敛。
