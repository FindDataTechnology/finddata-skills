---
name: yongyi-install-anywhere
description: 把永忆（fd-memory，长期工作记忆）一键接进任意 AI harness（claude-code / codex / gemini-cli / qwen / opencode / qoder / trae / pi / openclaw / hermes），自动挂 MCP、接回合捕获、注入纪律。Use when the user asks to install/connect/deploy 永忆 or yongyi or "长期记忆" into an AI client, "让 XX 记住", "把记忆接到 YY 上", or wants an agent's conversations to persist across sessions.
---

# 把永忆接进任意 AI harness

一句话：`yongyi connect <harness> --url <服务> --as <你>`。一条命令做完四件事——
**MCP 挂载**（agent 能主动读写记忆）、**回合捕获**（对话/工具事件自动落成 observation）、
**纪律注入**（受管区块，改不动你自己的内容）、**身份绑定**（同一 `u/<你>` 跨 harness 合流）。

## 0. 服务在哪

永忆是一个 HTTP 服务，`yongyi serve` 起在 `127.0.0.1:49375`（默认）。

```bash
yongyi serve --port 49375     # 或者指向已部署的实例
```

`connect` 的 `--url` 必须指向**真实在跑的那个**。常见错：服务在 49375，`--url` 却写了别的端口 ——
connect 会报成功，之后每次 hook 都 401 并把事件丢进本地 spool。

## 1. 一条命令

```bash
yongyi connect <harness> --url http://127.0.0.1:49375 --as you@example.com
```

`<harness>` ∈ `claude-code | zcode | workbuddy | gemini-cli | qwen | hermes | openclaw | opencode | pi | trae | qoder | mcp | dify | coze`

`--project <dir>` 决定纪律区块写进哪个项目目录（默认是当前 cwd）。**在别的项目里跑 connect 时务必显式给**，
否则会把 `AGENTS.md`/`CLAUDE.md` 写到你现在站的地方。

## 2. 三种捕获形态（决定排障方向）

不是所有 harness 都能实时钩子。搞错形态会一直查错地方：

| 形态 | harness | 行为 |
|---|---|---|
| **shell hook** | claude-code、zcode、workbuddy、gemini-cli、qwen、**hermes、qoder** | 客户端自己的配置里写 hook 条目，事件实时转发 |
| **进程内插件** | **openclaw、opencode、pi** | 生成一个桥模块，客户端加载它，内部 spawn `yongyi hook` |
| **运行后收割** | **trae** | 没有钩子面；跑完后读 `--trajectory-file` 的产物，事后交一次 |

**trae 不是实时捕获**。别按实时钩子的预期去排障，也别指望它在回合中途注入记忆。

## 3. 每家的坑（装完必须做的那一步）

| 客户端 | 装完之后必须 |
|---|---|
| **hermes** | 它的 shell hook **首用会问一次**（每个 `(事件, 命令)` 一次）。这是设计，不是失败。另外 `on_session_start` 的返回值被宿主忽略，所以注入挂在 `pre_llm_call`——别手动改过去 |
| **qoder** | 有 PAT 免交互路径：`QODER_PERSONAL_ACCESS_TOKEN`（`qoder.com/account/integrations` 生成），官方注明用于 CI/headless。**不需要**手工改 settings 里的 provider |
| **openclaw** | 桥跑在网关进程内，必须 fail-open；配置在 `~/.openclaw/openclaw.json` 的顶层 `mcp.servers`，不是 `nodeHost.mcp.servers` |
| **opencode** | 插件按**路径**登记在 `opencode.json` 的 `plugin` 数组（不是目录自动发现）；`run` 在某些机器会崩，排障走 server API |
| **pi** | 扩展在 `<PI_CODING_AGENT_DIR>/extensions/`；`--print` 必须配 `--model <provider>/<id>` |
| **trae** | 唯一的机器可读产物是 `--trajectory-file`；`trae-cli run` 要配 `--config-file`，且 `models` 段必须写全 `temperature/top_p/top_k/max_retries/parallel_tool_calls`，缺一个直接崩 |
| **coze** | 平台不支持 HTTP transport 的 MCP，`connect coze` 只给勘定结论、不写配置。**别假装接上了** |

**Windows 专有的四个坑**（在 Mac 上全都不复现，所以只在 Windows 上踩）：
1. `HOME` 不生效 —— `os.homedir()` 读 `USERPROFILE`，两个都要设
2. `spawnSync` 跑 `.cmd` 要 `shell: true`，否则 status 为 null、stdout 为空
3. 开了 `shell:true` 后命令行是拼接的 —— `C:\Program Files\...` 这种带空格的路径必须加引号（命令和参数都要）
4. ESM `import()` 不吃裸 Windows 路径，要 `file://` URL

## 4. 验收：判据是「记忆页真的出现」

连接成功 ≠ 记忆在工作。**判据只有一条**：跑一次真实回合，然后去记忆根下查到那一页。

```bash
# 记忆页落在这里
<FD_MEMORY_DATA>/owners/u-<你>/wiki/default/observations/*.md
```

查到了 = 捕获成立；没查到 = 没通，别报成功。

**不接受**这三种当证据：hook 退出 0、配置文件里有 hook 条目、connect 打印了「connected」。

## 5. 断开（不删记忆）

```bash
yongyi disconnect <harness>
```

移除全部受管工件（MCP 条目、hook 接线、纪律区块），**已写入的记忆一页不删**，仍可召回。
同一目录下别的工具装的 hook、你自己写的内容，逐字保留。

## 6. 和谦面一起用

这两个是配套的，别只装一个：

| | 装什么 | 命令 |
|---|---|---|
| **谦面** (facet) | 技能 + MCP 工具面（能做什么） | `facet install <pack> --target <T> --write-mcp` |
| **永忆** (yongyi) | 记忆捕获 + 召回（记得住什么） | `yongyi connect <T> --url … --as …` |

只装谦面 = agent 有技能但不记事；只装永忆 = 记得住但没工具。两边用**同一个 harness 名**才配套
（详见 `facet-install-anywhere` skill）。

## 7. 排障顺序

1. `curl http://127.0.0.1:49375/healthz` —— 服务活不活（**是 `/healthz`，没有 `/health`**）（connect 报的 401 十次有九次是 `--url` 指错了实例）
2. `yongyi connect <h> --url …` 的输出里那几行 `wrote …` —— 文件真的写了吗
3. 让客户端**自己**把配置念回来（`hermes mcp list`、`qodercli mcp list`…）—— 别只看文件在
4. 跑一次真实回合，去 `observations/` 数页 —— 这一步才是判据
5. 还是不通，按第 2 节的形态分类查：shell hook 查客户端配置位置，插件型查桥有没有被加载，trae 查轨迹文件有没有生成

## 别做

- 别用「端口通了」当记忆在工作。
- 别在 `--project` 不明确的情况下跑 connect（会写到当前目录）。
- 别为通过测试去放宽权限或改别人的 hook。
- 别手工在生成出来的桥模块里加业务逻辑——它只做搬运，事件映射的唯一真源在 `fd-memory/src/connect/hook-forward.ts`。
