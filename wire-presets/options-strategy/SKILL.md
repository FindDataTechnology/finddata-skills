---
name: options-strategy
description: 期权策略组合评估。当用户说「评估一个价差/跨式/备兑策略」「盈亏平衡在哪」「最大亏损多少」时使用（本套件入口）。各腿 strike/premium 由用户给定（无期权行情不提供市场报价）；盈亏平衡、最大损益、损益曲线来自 fd-quant compute_option_strategy_pnl，禁止自算；计算面不可用时明示未完成、不给估计。
---

<!-- ATTRIBUTION
  source_repo: 原生编写（策略损益/盈亏平衡口径原生接线 fd-quant 计算面）
  source_skill: 原生（无上游技能文本复制）
  source_license: 原生
  data_binding: 通道 Q（fd-quant 计算面，不取数）—— mcp__fd-quant__compute_option_strategy_pnl / estimate_option_price / compute_option_greeks;
    通道 B（本地 DAAS 价格，标的现价，可选）—— mcp__fd-daas-mcp__daas_get_indicator。无期权行情：premium 须用户给定。
-->

# 柏讯 · 期权策略组合（套件入口）

## 口径声明（每次输出都要带）

- **各腿**：type(call/put) / position(long/short) / strike / premium / contracts 逐项回显，每个数值带来源与数据期数（as_of）。
- **premium 来源**：无期权行情时 **premium 必须由用户给定**，注明「用户给定，非市场报价」；不得伪造市场权利金。
- **单位**：价格与 premium 同货币/股；payoff 单位=货币/股×张数；spot_points 为标的价网格。

## 硬规则

1. **只叙述不计算**：盈亏平衡、最大盈亏、损益曲线 MUST 来自 `mcp__fd-quant__compute_option_strategy_pnl` 返回，**禁止模型自算**。
2. **premium 不臆造**：本套件**不提供期权市场报价**；premium 缺省时如实说「缺 premium，无法计算，请给定或接入期权行情」，**不得估计**。
3. **最大损益限定口径**：`compute_option_strategy_pnl` 的 max_profit/max_loss 是**在给定 spot_points 网格上**的极值，不是解析极值；报告须写明网格与这一限定。
4. **降级不臆造**：计算面不可用时整段标「期权策略损益未完成（计算面不可用）」，不给估计值。

## 流程

1. **收集各腿**：每条腿 type/position/strike/premium（用户给定或接入行情）/contracts；确认方向与数量。
2. **定网格**：按各腿 strike 与现价（可选通道 B）选取 spot_points（严格递增），覆盖最大盈亏拐点。
3. **计算**：`mcp__fd-quant__compute_option_strategy_pnl`（legs + spot_points + as_of），取 payoff / breakevens / max_profit / max_loss。
4. **呈现**：各腿表 → 净权利金（成本/收入，由各腿 premium 与 position 相加并写明口径）→ 盈亏平衡点 → 最大盈亏（注明「网格上」）→ 损益曲线。
5. **风险说明**：指明最大亏损是否有上限、盈亏平衡个数、对波动率/时间的敏感（如需希腊字母，转 `options-pricing`）。

## 降级

- premium 缺失 → 「缺 premium，无法计算」；不估计。
- 计算面不可用 → 「期权策略损益未完成（计算面不可用）」，不给数值。
- 现价通道不可用 → 网格可由用户给定，明示「现价未取得」。

## 防编造硬约束

- ❌ 不得自算盈亏平衡或最大盈亏；不得把「网格上极值」写成「理论最大损益」；不得伪造 premium 或期权报价。
- ❌ 不得把不同到期/不同标的的结果张冠李戴。

> **免责声明**：本技能输出为研究口径的策略损益整理，**不构成投资建议或交易信号**；premium 为用户给定或标注来源，所有数值来自所标注的工具返回，未做估算填充。
