---
name: facet-install-anywhere
description: 把一个谦面 pack 一键装进任意 AI harness（claude-code / codex / gemini-cli / qwen / opencode / qoder / trae / pi / openclaw / hermes / cursor / zcode / workbuddy），并自动处理每家客户端的认证、MCP 审批、编码等已知坑。Use when the user asks to install/deploy a 谦面 pack, "把 XX 装到 YY 上", "一句话安装", "适配某个 harness", or wants a pack usable in a specific AI client.
---

# 把谦面装进任意 AI harness

目标：用户说「把 <pack> 装到 <客户端>」时，一条路径走完，不靠试错。

## 先做这一步（唯一必问）

```bash
facet list --json | head -c 2000      # 或 facet search <关键词>
```
确认 pack id。没有 id 就先搜，别猜。

## 一条命令

```bash
facet install <packId> --target <TARGET> --write-mcp --no-open
```

`<TARGET>` ∈ `claude-code | codex | gemini-cli | qwen | opencode | qoder | pi | openclaw | hermes | trae | cursor | zcode | workbuddy`（`CC` 是 claude-code 的别名）。

它会做两件事：把 pack 的 `SKILL.md` 写进该客户端的技能目录；把 pack 声明的 MCP server 写进它的 MCP 配置。装完会打印**凭据自检**——两把键是两个域，缺哪把补哪把：

| 键 | 前缀 | 管什么 | 怎么拿 |
|---|---|---|---|
| 工具面 | `wgk-` | 访问谦面 MCP 工具 | `facet connect --registry https://mcp.finddatatech.cloud` |
| 模型面 | `sk-` | 付你自己的 LLM 调用费 | `facet key provision --target <TARGET>` |

## 各客户端的坑（装完必须做的那一步）

这些不是可选项——不做的话「装上了但用不了」，而且多数是**静默失败**。

| 客户端 | 装完之后必须 |
|---|---|
| **qwen** | `qwen mcp approve <server-name>`——0.28+ 把 MCP 卡在 `Pending approval`，agent 看不到工具；headless 跑还得加 `-y` |
| **opencode** | 无审批门，但 `opencode run` 在部分机器必崩（`EUNKNOWN: read` / 超时）。改用 server API：`opencode serve --port 4096` → `POST /session` → `POST /session/<id>/message`。隔离测试时 **`XDG_CONFIG_HOME` 和 `XDG_DATA_HOME` 要一起指进临时目录**，否则会话库外键冲突 |
| **qoder** | 技能/MCP 用 `qodercli skills install <dir> --consent`、`qodercli mcp add-json <name> '<json>' --scope user`（都免登录）；**跑 agent 要账号**——BYOK 只能走 `/model` 向导，禁止手写 settings.json |
| **gemini-cli** | settings 里要有 `security.auth.selectedType`；`GEMINI_CLI_TRUST_WORKSPACE=true`；模型名用 `gemini-*`，不能用其他家名字 |
| **codex** | 只支持 `wire_api="responses"`；技能在 `$CODEX_HOME/skills`；默认 read-only sandbox 会拒绝读 SKILL.md（要 `--dangerously-bypass-approvals-and-sandbox`，只在丢弃型目录里用）；prompt 要加引号；stdin 要关 |
| **pi** | `--print` 必须配 `--model <provider>/<id>`（否则默认走它内置 anthropic 模型 → 403）；`mcp.json` 是扁平的 `name -> {url, headers}`；`models.json` 要 `api:"openai-completions"` |
| **openclaw** | headless 用 **`openclaw agent exec`**；**MCP 必须写顶层 `mcp.servers`**——`nodeHost.mcp.servers` 只喂 Gateway，exec 看不到；provider 在 `models.providers.<id>`；模型用 `--model <provider>/<id>` |
| **hermes** | 全部配置在 `~/.hermes/config.yaml`（YAML）：MCP 是 `mcp_servers.<name>.{url,headers}`，模型是 `model.{provider:custom,base_url,api_key,default}`；headless 一次性跑用 `hermes -z "<prompt>"`。**首次 `hermes` 命令会自装 runtime**（git clone 上游 + 建 Python 3.14 venv，几分钟），网络不稳会 `Recv failure`，重跑即可 |
| **trae** | `bytedance/trae-agent`（`trae-cli`）要 Python + `PYTHONIOENCODING=utf-8`（emoji 会打崩 GBK 控制台）；**它没有 HTTP MCP 传输**（`http_url` 直接抛 NotImplementedError），必须用 supergateway 桥成 stdio——`facet install --target trae` 已自动写这个桥 + 补 `allow_mcp_servers` 清单（不列进去的 server 即使配了也不启用） |
| **claude-code** | 最省事；`CLAUDE_CONFIG_DIR` 指向隔离开的目录可避免本机 settings 干扰 |

## 装完的验收（别只看「装好了」）

判据是**双读数一致**：让 agent 用 pack 的 MCP 工具取一个**会变**的值（如行数），再独立调一次同一个工具，两个数必须相等。

```bash
# 独立基线
curl -s https://mcp.finddatatech.cloud/<server>/mcp -H "Authorization: Bearer $WGK" ...
# agent 侧
<client> -p "call <server> <tool> and reply with only <field>"
```
相等 = 真跑通；不等或 agent 没调工具 = 没通，别报成功。

已跑通的参考：`fd-infra-deploy/tools/host/windows-rig/lanes/harness-matrix-e2e.mjs`（多客户端全自动验收）。

## 一句话版本（给最终用户）

> `facet install <pack-id> --target <你的客户端> --write-mcp`，然后按上面那张表补一步（多数是 `qwen mcp approve` 或换个运行方式）。

## 装完自检（各家一句，确认客户端真的读到了）

装完不要只看「文件写了」，让客户端自己把配置念回来：

```bash
qwen mcp list                    # 应看到 server，非 Pending approval
opencode serve --port 4096       # GET /config 里应有 mcp 条目
pi --print --model <p>/<m> "hi"  # cwd 必须是 agent 目录本身
openclaw agent exec --cwd ~/.openclaw --model <p>/<m> "hi"
hermes mcp list                  # 期望 ✓ enabled
hermes skills list               # 期望 local / enabled
qodercli mcp list                # 期望 Connected（agent 回合仍需账号）
trae-cli run "hi" --max-steps 3  # 期望能列出 87 个工具
```

## 版本门槛（先看这条）

`pi / openclaw / hermes / trae / qoder / qwen / opencode` 这几个 target 是 **facet CLI 0.5.0 起**才有 的。
用 `npx @finddatatechnology/facet@0.5.0`（或更新）调用；低于这个版本 `--target hermes` 会直接报
「不支持的目标」，那不是配置问题。

## 当前跑通状态（2026-11-28 实测，判据=双读数一致）

| 状态 | 客户端 |
|---|---|
| ✅ 端到端验证过（agent 真调 MCP、返回真实行数） | claude-code · codex · qwen · opencode · pi · openclaw · hermes |
| ✅ 装得完整，卡在客户端自身 | qoder（技能+MCP 免登录可装，agent 需账号） · trae（工具能发现 87 个，但模型不发起 tool_calls） |
| 未验 | cursor · zcode · workbuddy（GUI 类，需人工点开确认） |

## 配套：永忆（记忆面）

谦面和永忆是**两条不同的面**，装一个不等于装另一个：

| | 管什么 | 命令 |
|---|---|---|
| **谦面** (facet) | 技能 + MCP 工具面 —— agent **能做什么** | `facet install <pack> --target <T> --write-mcp` |
| **永忆** (yongyi) | 回合捕获 + 召回注入 —— agent **记得住什么** | `yongyi connect <T> --url <服务> --as <你>` |

只有谦面 = 有工具但不记事；只有永忆 = 记得住但没工具。**两边用同一个 harness 名**才配套。

```bash
# 两家都装（以 hermes 为例）
facet  install <packId> --target hermes --write-mcp --registry https://mcp.finddatatech.cloud
yongyi connect hermes --url http://127.0.0.1:49375 --as you@example.com
```

永忆那侧的完整配方（三种捕获形态、各家坑、验收判据）见 **`yongyi-install-anywhere`** skill。

**两边共同的 Windows 坑**（Mac 上不复现，所以只在 Windows 上撞）：`HOME` 不生效（要同时设 `USERPROFILE`）、
`spawnSync` 跑 `.cmd` 要 `shell:true`、带空格的路径要加引号、ESM 要 `file://` URL。

## 别做

- 别手工往 `settings.json` 里拼 provider（qoder 明令禁止；其它客户端有官方字段，用 `facet key provision`）。
- 别用「退出码 0」当成功证据。
- 别在共享工作树里 `git add -A`。
