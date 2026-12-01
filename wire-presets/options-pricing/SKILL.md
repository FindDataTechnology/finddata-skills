---
name: options-pricing
description: 期权定价与希腊字母。当用户要算某只标的的欧式期权权利金、delta/gamma/theta/vega/rho，或问「这个期权贵不贵」时使用。标的现价走通道 B；波动率由用户给定；定价与希腊字母全部来自 fd-quant 计算面，禁止自算；计算面不可用时明示未完成、不给估计。
---

<!-- ATTRIBUTION
  source_repo: 原生编写（期权定价/希腊字母口径为 Black-Scholes 标准公式，原生接线 fd-quant 计算面）
  source_skill: 原生（无上游技能文本复制）
  source_license: 原生
  data_binding: 通道 B（本地 DAAS 价格，标的现价）—— mcp__fd-daas-mcp__daas_list_indicators / daas_get_indicator / daas_search_entities;
    通道 Q（fd-quant 计算面，不取数）—— mcp__fd-quant__estimate_option_price / mcp__fd-quant__compute_option_greeks
-->

# 柏讯 · 期权定价与希腊字母

## 口径声明（每次输出都要带）

- **来源**：现价来自通道 B 的哪个工具与数据期数（as_of）；定价/希腊字母来自 `mcp__fd-quant__*` 的哪次调用——每个数值都带来源与数据期数。
- **输入假设**：spot / strike / rate / vol / time_to_expiry 逐项回显（vol 为隐含或用户给定，须注明口径）。
- **单位**：价格与 strike 同货币/股；rate/vol/time_to_expiry 为小数或年；vega 按波动率 +1.00 计、theta 按年计、rho 按利率 +1.00 计。

## 硬规则

1. **只叙述不计算**：定价与希腊字母 MUST 来自 `mcp__fd-quant__estimate_option_price` / `compute_option_greeks` 返回，**禁止模型自算**（含用近似公式凑数）。
2. **现价走通道 B**：标的现价经通道 B 取，记工具名与 as_of；取不到就写「未取得现价（原因 + 路径）」，**不得用记忆或估计值冒充现价**。
3. **波动率来源必须交代**：隐含波动率若无期权行情则**不可得**——须由用户给定，或明示「以历史波动率代理（口径与窗口写明）」；不得凭空给一个 vol 当成客观值。
4. **降级不臆造**：计算面不可用时整段标「期权定价未完成（计算面不可用）」，**不给任何估计值**。

## 流程

1. **取现价（通道 B）**：`mcp__fd-daas-mcp__daas_search_entities` 锁定标的 → `daas_get_indicator` 读现价序列最新值，记 as_of。
2. **收集假设**：strike、到期年化时间 time_to_expiry、无风险利率 rate、波动率 vol（来源交代）、可选 dividend yield。
3. **定价**：`mcp__fd-quant__estimate_option_price`（option 映射 + as_of），取 call_price / put_price。
4. **希腊字母**：`mcp__fd-quant__compute_option_greeks`，取 delta/gamma/theta/vega/rho。
5. **口径表**：逐项列出输入与输出，标注来源工具与 as_of；比率写小数、价格写货币/股。

## 降级

- 现价通道不可用 → 现价留空写「未取得」，定价无法进行，明示缺口；不拿账面值或同业价冒充。
- 计算面不可用 → 「期权定价未完成（计算面不可用）」，不返回任何定价/希腊字母数字。

## 防编造硬约束

- ❌ 不得自算权利金或希腊字母；不得用「约/大概」掩盖无出处；不得把不同到期/不同 strike 的结果张冠李戴。
- ❌ 不得编造隐含波动率；无期权行情时如实说明「隐含波动率不可得，改用历史波动率代理（窗口/口径）」。

> **免责声明**：本技能输出为研究口径的定价与希腊字母整理，**不构成投资建议或交易信号**；所有数值来自所标注的工具返回，未做任何估算填充。
