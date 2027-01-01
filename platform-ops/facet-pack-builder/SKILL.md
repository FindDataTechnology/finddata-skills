---
name: facet-pack-builder
description: Build, register, publish, and permission-gate 谦面 (facet) packs — the 寻数 pack marketplace where a pack bundles inlined skills + registry MCP references + persona agents (including fleet template packs, category "fleet", for 壹座 agent fleets). Use this skill whenever the user wants to create a new facet/谦面 pack or preset suite, adapt third-party skills (e.g. GitHub legal/finance skills) into a pack, build/cast a fleet template pack (舰队模板/舰队包/舰队模板 pack), register skills into the MCP gateway registry, publish a pack version to facet.finddatatech.cloud, debug why a pack install fails or a user cannot see/install/use a pack, run fleet pack live acceptance (真跑验收/KPI 槽位/串行单岗), add the group/scope/metering permissions a customer needs to use a pack, or maintain the existing 识律/柏讯/壹座/舰队 pack lines. Triggers on phrases like 谦面预设, 功能集, pack 发布, 套件, 识律套件, 发布 pack, pack 权限, registry 注册技能, 技能注册, pack manifest, 预设套件, 新套件, 上牌, 舰队模板, 舰队包, or any request to turn skills into an installable marketplace bundle for 壹座/facet.
---

# 谦面 pack 制作与运营（facet-pack-builder）

谦面（facet）是寻数的功能集市场：一个 **pack** = 内联技能内容 + registry MCP 引用 + persona 角色，
版本化发布后，用户在壹座「设置 → 功能集」订阅、安装，技能进设置→技能、MCP 进设置→MCP、角色进对话选择器。

这个 skill 固化整条链路：**技能改编 → registry 注册 → manifest 组装 → 发布 → 权限开通 → 验收**。
2026-10-10 识律六套件（13 技能）、2026-10-25 L1 五共用包 + 柏讯情报舰 + lex 三舰（舰队模板包）都按这条链路跑通，配方都经过实弹验证。

## 先决事实（读一次，别重新发明）

- **唯一事实源**：`/Users/chengsishi/finddata/docs/legal-presets/`（技能、套件、manifest、gate 脚本）。
  新批次沿用同一目录结构，或按下面 §1 建新目录，但**不要**把技能内容散落到别处。
- **paas 仓**（`/Users/chengsishi/paas`）持有权威校验器 `lib/pack-manifest.js`（`validatePackManifest`）。
  发布前**必须**用真校验器对拍一次（脚本已封装，见 §3）。
- **发布目标**：`https://facet.finddatatech.cloud`（facet 独立 Deployment，packs 库 = `FACET_DATA_ROOT/packs.db`）。
- **注册目标**：`https://mcp.finddatatech.cloud`（MCP Gateway & Registry，技能与 MCP server 都注册在这里）。
- **组门控有两层，别混**：① 壹座装包时查 `registry-groups.json`（fd-prod configmap，映射 server→组）；
  ② 网关调用时查 registry scope（Mongo `mcp_scopes_default`，组→server 授权）。详见 `references/permissions.md`。

## 能力组装契约（ADR-0038 / ADR-0039，2027-01-01 起新增或修改 pack 必看）

- **Ability 是规范，pack 是消费方**：平台级 Ability 是版本化能力包（`contract` 必须，`toolkit`/`components`/`dashboards` 可选）；`skills`、contract、MCP/权限、工具 schema 属于锁定的 `spec` 层，发布后不可原地改写，必须发新版本（`id@version@digest`）；`entry`/测试/截图等实现绑定可重生，但只换实现也要发新版本。
- **pack 只引用不复制**：manifest 用 `abilityRefs: [{ id, range, channel? }]`（最多 32 项、id 不可重复；也接受纯 id 字符串）声明语义版本范围，不要复制 Ability 源码、硬编码文件路径或重新实现；旧 pack 可暂不带，**新增或修改 pack 时按本契约执行**。
- **改规范与重建**：改 Ability 规范或只换实现先用 `node scripts/durability.mjs ability-change --from old.json --to new.json` 判定，再发新版本；范式变更后只按 `durability.mjs plan` / `rebuild --write` 重建 stale 产物，不全仓手改 `@generated-by`。
- **校验**：在 paas 仓跑 `node scripts/domain-pattern-transition.mjs validate-abilities` 与 `node scripts/durability.mjs check`；发布前照旧跑 `validate_manifest.py`（权威校验器已含 `abilityRefs` 的 `ABILITY_REF_*` 形状校验）。

## 工作流

### 0. 明确批次（新 pack 线时的第一问）

确定：产品线（lex 识律 / wire 柏讯 / base 壹座 / facet 谦面 / wanxing 萬星）、品牌名、目标用户组、
依赖哪些 registry server。**新线要先确认 registry server 已在册**（`GET /api/servers`，见 §2），
因为 pack 只能引用在册 server，不能自带端点（v1 安全边界）。

### 1. 技能准备（改编或新写）

沿用 `docs/legal-presets/` 的目录约定：

```
<presets-root>/
├── skills/<skill-name>/SKILL.md     # 每技能一个目录，frontmatter 必须有 description
├── suites/<suite-id>.json           # 套件定义（facet-preset-suite/v1，见 references/suite-schema.md）
├── pack-manifests/<suite-id>.json   # 由 build_pack_manifests.py 生成，发布即用
├── _sources/                        # 上游原文（改编场景）
├── check_presets.py                 # 改编稿 gate（每技能必过）
└── build_pack_manifests.py          # 套件 JSON + SKILL.md → pack manifest
```

**改编第三方技能时**（如 GitHub 法律/金融 skills）：
1. 查上游 LICENSE。**黑名单**：CC BY-NC-ND（禁演绎+非商业）、无 LICENSE 的仓库——只能发 issue 求授权，不能改编。
   见 `docs/legal-presets/LICENSE-BLACKLIST.md` 与 `ATTRIBUTION-TEMPLATE.md`。
2. 保留上游方法论，**把数据获取/处理环节换成自己的 MCP 工具**（这是改编的核心价值）。
3. 每稿必须带 attribution 块（source_repo / source_skill / source_license / data_binding）+ 降级路径
   （数据源未连接时怎么说）+ 防编造硬约束 + 免责声明。
4. 跑 gate：`python3 <presets-root>/check_presets.py`，零违例才继续。

### 2. 注册技能进 registry（技能内容先有公开 URL）

registry 注册要求 `skill_md_url` 是 **registry 容器可达的公开 URL**（内网地址它抓不到）。
本项目惯例：技能源推到公开仓，用 raw URL。

```bash
# 惯例：FindDataTechnology/fd-vertical-packs（公开仓），路径 skills/<name>/SKILL.md
# 注册（需 admin token，Bearer；无 session cookie 时 CSRF 自动跳过）
curl -s -X POST https://mcp.finddatatech.cloud/api/skills \
  -H "Authorization: Bearer <token>" -H "Content-Type: application/json" \
  -d '{"name":"<skill>","description":"<≤1024>","skill_md_url":"<raw url>",
       "tags":["<line>","finddata"],"visibility":"public","status":"active",
       "allowed_groups":["<group>","<logto-org-id>"]}'
```

- 取 token 配方见 `references/gateway-token.md`（控制台 SSO 免密，7 天 TTL）。
- 批量注册参考 `/Users/chengsishi/finddata/finddata-skills/scripts/register_skills.py`（幂等，只注册差集）。
- `allowed_groups` 控制技能对谁可见；**组名与 Logto 组织 ID 都列上**（平台 groups claim 两种形态都出现过）。

### 3. 组装 manifest 并本地校验（发布前的硬门）

```bash
# ① 生成（读 suites/*.json + skills/*/SKILL.md，超限即报错退出）
python3 <presets-root>/build_pack_manifests.py

# ② 用 paas 真校验器对拍（脚本封装；需 node）
python3 <skill-dir>/scripts/validate_manifest.py <presets-root>/pack-manifests/*.json
```

`validate_manifest.py` 会调用 paas 的 `lib/pack-manifest.js` 真校验器（若本地有 paas 仓），
否则退回内置镜像规则。**manifest 限额**（`PACK_LIMITS`，脚本已内置）：

| 字段 | 限额 | 备注 |
|---|---|---|
| name | ≤80 字符 | |
| description | ≤2000 字符 | |
| tags | ≤10 个，每个 ≤24 字符 | |
| skills | ≤200 个（默认；`PACK_MAX_SKILLS` 可覆盖） | 每个：name 匹配 `[A-Za-z0-9._-]{1,64}`、description ≤300 非空、content ≤64KiB；**另有 pack 级合计**：全部技能正文+附属+frontmatter ≤6Mi 字符（发布侧聚合闸 `skills_aggregate_too_large`） |
| skills[].files | 单文件 ≤512KiB / ≤64 个 / 合计（含 frontmatter）≤2MiB | **技能包**（add-packaged-skills）：`{相对路径: 文本}`，路径安全（禁绝对/`..`/反斜杠/盘符）、纯文本白名单、键不得为 SKILL.md 任何大小写变体 |
| skills[].frontmatter | 计入单技能 2MiB 合计 | 随技能存储的上游 frontmatter 对象（name/description 由平台行持有） |
| mcpServers | ≤6 个 | 只能 `{registryName, requiredGroup?}`；**禁** url/command/args/env/headers |
| agents | 限额 env 驱动（`PACK_MAX_AGENTS`，默认 50；**生产已设 40**，fd-infra-deploy platform-config 2026-10-25 起） | persona-only：`{id, name≤60, persona≤16KiB}`；**禁** baseUrl/model/apiKey；id 不得以 `user.` 开头 |
| fleet | 可选（`category: "fleet"` 的舰队模板） | `members[]`（ref/title/parentRef/target/kpiSlots/cadence）+ `orchestration.edges[]`；过 `parseFleetTemplate` 预校验 |
| 内容下限 | ≥1 | skills + mcpServers + agents 至少一个非空 |

（serving/rhythm/budget/workspace 等扩展字段是给可部署 agent 的，做普通预设套件用不到；
需要时读 paas `lib/pack-manifest.js` 的对应校验函数。）

#### 多语言显示（i18n overlay，add-pack-locale-tracks）

中文是主轨：上面所有显示字段的字符串就是中文，必填、零改动。要出英文副轨用**顶层 `i18n`
叠加块**（不新增字段、不改基字段；缺键自动回落中文）：

```jsonc
{
  "name": "政心盯梢集群",
  "i18n": {
    "en": {
      "name": "Policy Sentinel Cluster",
      "description": "…",
      "guide": { "steps": [ { "title": "…", "body": "…" }, … 三步整组 ] },
      "skills": { "<技能名>": { "description": "…" } },
      "agents": { "<角色id>": { "name": "…", "serving": { "card": { "name": "…", "skills": { "<能力id>": { "name": "…" } } } } } }
    }
  }
}
```

发布门（validate_manifest.py 真校验/镜像同规则）逐字段点名拒绝：locale 键非小写 BCP-47
或为 `zh`、引用未声明的技能/角色/bot/能力/guide 索引、`guide.steps` 半步散件、悬空覆盖
（基字段不存在的键）、超长；`description`/guide 正文双向 3:1 长度比率（任一侧 <20 字符不施）；
en 副轨跑营销审计同款 `ABSOLUTE_CLAIM_RE` 禁辞。集群模板显示字段走
`fleet.i18n: { en: { name, members: { <ref>: { title, kpiSlots: { <slotKey>: { label } } } } } }`，
`promptTemplate`/persona 属内容层不可翻。市场读面 `?locale=`（缺省看 Accept-Language，再缺省中文），
搜索本版本仍只检索中文列。

#### 技能包（files）——组包与门

`build_pack_manifests.py` 会把 `skills/<name>/` 目录里 SKILL.md 之外的**整棵文本树**
（references/、scripts/…）组进 `files`：白名单扩展名之外、SKILL.md 大小写变体、超限
（512KiB/64 个/2MiB 合计）都会**报错退出**；`.log`/`logs/`/隐藏点文件按运行时产物跳过
（打印计数，省略可见）。

- **发布门**：files 包要 facet 开 `PACK_FILES_ENABLED=1` 才能发布（否则 400
  `pack-files-disabled`——保护旧 cell 不装哑技能）。开门次序见 docs/registry-maintenance.md §9。
- **装包确认**：files 含脚本扩展名（py/sh/js/…）时，装包请求必须带 `confirm`（服务端强制），
  壹座弹一次性确认框。
- **registry 注册**：树技能**不能**走 `skill_md_url` 单文档注册（raw-md 端点对树技能
  fail-loud 400）——多文件 registry 形状是后续 change；只注册单文档技能。

### 3b. 舰队模板 pack（category: "fleet"）——铸造契约与占位补齐

舰队模板是 pack 的第四种形态：`skills: []`、`agents[]` 携带岗位 persona、`fleet` 段携带编制与编导。
**铸造源仓 = finddata 根 `fleet-packs/`**（`shared/` 只放跨板块共用包，板块专属进 `lex|wire|marketing/` 子目录；
packId 台账在 `fleet-packs/README.md`——单一事实源，上架后回填）。柏讯情报舰与 lex 三舰都按此跑通（2026-10-25）。

**双文件结构 + 包壳**（每舰三文件，例 `fleet-packs/lex/zhengxin-watch-fleet/`）：

- `template.json` = 清单真源：`agents[]`（岗位 persona）+ `fleet{members[], orchestration{edges[]}}` +
  `_casting.packDependencies`（依赖的共用包名→`{{PACK_ID:<包名>}}` 占位）+ 节奏说明 note。
  member 的 `target: {kind:"pack-preset", packId:"{{PACK_ID:dep}}", presetId:"<自舰 agent id>"}`——
  **presetId 解析对象是本包 agents 的 id**（安装链物化进 catalog），packId 是依赖声明（运行时纪律来自被依赖包）。
- `cast.json` = 包壳：`{name, description, tags, mcpServers, notes}`；可选 `strip`
  （`["agentDescription","casting"]`——兼容 wire 情报舰 v5 的精简发布形态）。
- `manifest.json` = 铸造产物（**不手写**，脚本生成）。

**铸造一条命令**（占位补齐 + 台账核对 + 双校验全自动；缺依赖/台账缺行/占位残留都 fail loud）：

```bash
python3 ~/.agents/skills/facet-pack-builder/scripts/cast_fleet_template.py fleet-packs/lex/<slug>
# 回归已有包：--check 对比既有 manifest.json 逐字段一致（不写盘）
```

脚本同时吃仓库里并存的历史占位形态（自指占位/已解析 packId/包着 packId 的占位）；
packId 台账在 `fleet-packs/README.md`——**上架后先回填台账再铸**（脚本从台账解析，缺行即拒）。

**舰队包三条硬契约（违反即断，脚本校验覆盖后两条之外的手工纪律）**：

1. **persona 禁含 `{{...}}` 字面量**——dsh-system-prompt 编译期直接断回合；`{{fleetContext}}`
   唯一合法落点是 `cadence.promptTemplate`（fire 期替换）。
2. **mcpServers.registryName 必须是 registry 在册名**（`wire-build-mcp` 非 `wire-build`，曾踩），
   `allowTools ⊆ 该 server 的 metadata.surface.commercial_tools`——发布门 fail-closed 实测。
3. **引用未上牌的新 server 先上牌再发 pack**（register→toggle 启用→PATCH metadata.surface.commercial_tools，
   配方见 finddata `MCP-REGISTRY.md` §1.1 与 `scripts/reconcile_mcp_registry.py` 的自签 token）——
   zhengxin 舰读面就是先上牌 `/fd-zhengxin-reference`（5/5 commercial）再发舰包的。

**编导段形状**：`orchestration.edges` = `trigger`（`cron(<expr>)`→ref）+ `handoff`（ref→ref）；
岗位 cadence **错峰 ≥15min**（同 cell 多舰密集节奏会让 runtime child 互踩，见 §6b）；
发布与普通 pack 同通道（§4），改版走 `--pack-id` 追加版本（同名闸 409）。

### 4. 发布 pack 到谦面

发布走 facet 的 `POST /api/packs`。**两条通道**：

**通道 A：代理通道（CI/脚本用，本 skill 主推）** —— 用 `x-facet-token` + `x-facet-user`：

```bash
# FACET_INTERNAL_TOKEN 从 fd-prod secret 取（在能 kubectl 的机器上）
TOKEN=$(kubectl -n fd-prod get secret facet-secrets -o jsonpath='{.data.FACET_INTERNAL_TOKEN}' | base64 -d)
USERH=$(python3 -c "import base64,json;print(base64.urlsafe_b64encode(json.dumps({'email':'<author>','groups':['creators']}).encode()).decode().rstrip('='))")

curl -s -X POST https://facet.finddatatech.cloud/api/packs \
  -H "x-facet-token: $TOKEN" -H "x-facet-user: $USERH" -H "Content-Type: application/json" \
  -d "$(python3 -c "import json;print(json.dumps({'manifest':json.load(open('<manifest.json>'))}))")"
# 返回 {"id":"<packId>","version":1}
```

发布脚本已封装：`python3 <skill-dir>/scripts/publish_pack.py <manifest.json> [--pack-id <id>]`。
- 省略 `--pack-id` → 新建 pack（mint 新 id）；带 `--pack-id` → 追加 vN+1（作者校验）。
- 发布者身份（`x-facet-user` 的 email）**必须**在 `creators` 组（`PACK_CREATOR_GROUPS`），否则 403。
- 限流：每作者每窗口（默认 1 小时）最多 10 次成功发布。

**通道 B：浏览器（首次/人工）** —— 壹座 → 设置 → 功能集 → 我的创作 → 新建/编辑 → 发布。
（壹座对 `/api/packs` 全前缀代理到 facet，浏览器走 Logto 会话。）

### 5. 权限开通（用户装不上/用不了时看这里）

一个用户能用某 pack，要过**四道闸**，按顺序排查：

1. **壹座装包组门**：pack 引用的 server 若在 `registry-groups.json` 里有组，
   用户组必须相交。加法 = 把用户加进对应 Logto 组织（`auth-admin.finddatatech.cloud`），
   或改 fd-prod 的 `registry-groups-config` ConfigMap（≤5min 生效）。
2. **registry scope 门**：网关按用户组匹配 scope（`mcp_scopes_default`）。
   加法 = 控制台 Settings→IAM→User Groups 给 username 挂组，或 `POST /api/iam/user-groups`。
3. **计费开户三件套**（`PREFLIGHT_UNMAPPED=deny` + `FD_WIRE_QUOTA_GATE=true` 时是硬闸）：
   ① registry caller-map（`PUT /api/sub2api-caller-map`）→ ② wire `billing_customers` 有该 sub2api_user_id 的行
   → ③ sub2api 账户有余额/套餐。缺任一个 = 402/503。
4. **用户自己的市场凭据**：壹座 → 设置 → MCP 市场 → 连接（SSO 铸 7 天 token，按 email 存）。
   管理员代不了，必须用户本人点。

完整配方、实测样本、排错表见 **`references/permissions.md`**。

### 6. 验收（发布不等于可用）

1. 匿名浏览：无痕窗口开 `https://facet.finddatatech.cloud`，确认 pack 可见、详情页可读。
2. 用目标组账号在壹座装包 → 技能/MCP/角色都物化。
3. 发一条真实业务问题，确认 MCP 工具被调用（trace 页看 `mcp__*` 真实调用，不是模型编造）。
4. 计量：`GET https://wire.finddatatech.cloud/internal/quota/{id}`（带 `X-Internal-Token`）返 200；
   auth-server 的 `/tmp/preflight_quota.jsonl` 无该 caller 的 `rejected_*`。

### 6b. 舰队包真跑验收配方（装包 ≠ 验收；lex 三舰 2026-10-25 实弹口径）

装包安装成功只是第一步，舰队包的验收是**真跑断言**（KPI 槽位报数、草稿产物、source_ref、escalate/拦截演练）。
**驱动库已固化**：`scripts/fleet_acceptance_driver.py`（cookie 铸造/confirmed 顶层/结构化拍板 choice/
串行单岗相位/单发/等报数，全部 fail-loud）——import 用法见其 docstring；`list` 子命令做只读 smoke。
from-template 建队对**同 owner+packId 是 dedupe**（返回 200 复用既有实例）——补验时先 `list_fleets` 认舰，
别把复用实例当新实例去归档/删除。踩出来的契约（库已内置，读一遍防再踩）：

1. **串行单岗相位法**：一次只给一个岗位挂密集节奏（`*/5`，其余 pause）——runtime child 是单聚焦的，
   多岗/多舰同时密集会让 focused pack 反复切换 → child 重启循环（spawn generation 6→38 实录），每轮 fire 必败。
   库入口：`fc.solo_phase(fid, mid, cron, prompt, others)`。
2. **密集节奏 PATCH 必带顶层 `confirmed: true`**：`<10min` cadence 触发成本确认门
   （400 `cadence_confirmation_required`；字段放 cadence 内**无效**，要 body 顶层）。
   库的 `set_cron` 默认带上并 fail-loud——**驱动脚本必须 fail-loud**，静默失败会让「验收」整场白等。
3. **岗位 prompt 的调用量预算要匹配回合时限（~10min）**：含「逐条全文整理」的扫描 prompt 会 turn timed out
   （法规巡检员 8 连败实录；同 runtime 的探针调用是好的，证明不是工具面问题）。
   收窄口径（limit≤15）+要点式即愈；模板 prompt 直接按限流版写。
4. **existing-persona 岗要在 preset 的 `mcpServers` 显式声明工具面**：聚焦模式按 preset 名单收窄，
   **空名单 = 只剩平台内置**（评测哨首建时 wire-build-mcp 被 drop，读产物/写报告全不可用的教训）；
   PUT `/api/agent/presets/:id` 补声明后聚焦面才保留。
5. **验收动作走岗位自身面**：拔域演练 = registry toggle off 目标 server（断言「未取得：网络不可达」四分类如实、
   0 编造）；审读拦截演练 = 投喂精确数字饵稿（断言 issues_caught 留痕+打回）；escalate 拍板 =
   `fc.decide(fid, item_id, "approve", choice=…, note=…)`（**选项结构化**，choice 取值先看 GET /decisions 的 options）。
   演练后 `fc.set_cron`+`resume` 恢复模板节奏，别把测试节奏留在生产舰上（我们两次靠库扫出残留）。
6. **产物断言不靠报数自述**：草稿类用 `wire_artifact_get` 回读（kind/status=draft/status_history 无 published/
   versions 带 source_ref 三元组）；报数类取 reports API 的 metrics 原文（注意列表**新在前**，库已归一为时间升序）。

## 三支柱声明（memory / toolkit / dashboard）

manifest 里一直合法的三块声明，决定市场详情页的「记忆 / 岗位工具面 / 看板」三段，也决定运行时：

```json
{
  "memory":  {"store":{"home":"fleet"},"read":{"scope":"own+shared","budget":600},
              "write":{"authority":"private"},"process":{"distill":"on"}},
  "console": {"blocks":[{"block":"kpi"},{"block":"team"}],"headline":"kpi.hit_rate"},
  "agents":  [{"id":"analyst","memory":{"guidance":"只记结论与出处"}, 
               "resources":{"mcpServers":["wire-mcp"],
                            "mcpTools":{"wire-mcp":["search","read"]}}}]
}
```

- **在哪写**：壹座 → 智能体市场 → 我的包 → 编辑草稿。编辑器底部「三支柱声明」；每个岗位的资源集里可逐服务勾选工具叶。保存即持久，发布前有与市场页同一份的服务端预览。
- **在哪看**：发布后 pack 详情页（壹座 `/agents/:packId`、谦面 `facet.finddatatech.cloud/agents/:packId`）。「看板」与「岗位工具面」只在声明存在且真的收窄时出现；纯工具包另有 `toolkit` 徽章（与工具收窄无关）。
- **活数据**：详情页只说「声明了什么」；用这个包建队后，团队控制台 `/fleets/:id/console`（或发布的 share 链接）才按 `console.blocks` 取真实成员/任务数据。
- **规则**：`mcpTools` 只能收窄，不能超出包级 `allowTools` 或注册处工具清单；只从本包自己的 MCP 引用里选；空数组 = 该服务不提供工具，缺省 = 继承包级。块 id 是闭集：`team/stream/kpi/decisions/spend/orchestration`。
- **手写校验**：`POST /api/packs/preview-pillars`（需登录，body 为 manifest）返回与市场页相同的派生，改完手写 manifest 用它验，不必先发布。

## 常见故障速查

| 症状 | 根因 | 修法 |
|---|---|---|
| 发布 403 "Creator group required" | 发布者不在 creators 组 | 加进 Logto `creators` 组织 |
| 发布 400 "Invalid manifest" | manifest 超限/含禁用键 | 跑 §3 校验脚本，按 error 逐条修 |
| 装包报 `requires group: xxx` | 第 1 层组门 | §5.1，加 Logto 组织成员 |
| 装包报 `credential-required` | 第 4 层，安装者无市场凭据 | 用户本人去壹座连接 MCP 市场 |
| 调用 402 `CALLER_NOT_MAPPED` | 第 3 层，caller-map 缺该身份 | `PUT /api/sub2api-caller-map` |
| 调用 503 `rejected_quota_unavailable` | 第 3 层，wire 无该客户行 → `/internal/quota` 404 | wire 侧 `POST /internal/admin/customers` 补登记 |
| 调用 403（scope 拒） | 第 2 层，用户组未挂 scope | §5.2 挂组 |
| MCP 服务器 not in market catalog | server 未注册进 registry，或 registry-bridge 快照未刷新 | 注册 server；等 TTL（默认 300s） |
| 技能可见但内容空 | `skill_md_url` 抓不到（内网/404） | 确认 URL 是 registry 容器可达的公开 URL |
| 校验/发布报 "at most 3 entries"（四岗舰队模板） | agents 限额 env 驱动，子进程没拿到 `PACK_MAX_AGENTS` | wrapper 已修（默认透传 40）；手跑真校验器时 `PACK_MAX_AGENTS=40 node …` |
| 发布 400 "declares no tool face" | mcpServers 条目没声明 allowTools（发布门 pack-server-closure） | allowTools=技能正文点名的工具 ⊆ commercial 集，或 fullSurface:true+理由 |
| 舰队岗位回合开不了/编译断 | persona 含 `{{...}}` 字面量 | 清洗 persona；占位只留 cadence.promptTemplate 的 `{{fleetContext}}` |
| cadence PATCH 400 `cadence_confirmation_required` | `<10min` 密集节奏成本门 | body **顶层** `confirmed:true`（放 cadence 内无效） |
| 岗位连续 turn timed out，同面探针正常 | prompt 调用量过载（逐条全文整理超回合时限） | 收窄 limit+要点式；模板 prompt 按限流版写 |
| 岗位读不到 pack 声明的 MCP 工具 | existing-persona 岗 preset `mcpServers` 空名单，聚焦模式收窄到只剩平台内置 | PUT 预设补 `mcpServers` 声明 |

## 参考文件

- `references/permissions.md` — 四层权限闸的完整配方 + 实测样本 + 排查表（用户装不上时必读）
- `references/suite-schema.md` — 套件 JSON schema（facet-preset-suite/v1）字段说明
- `references/gateway-token.md` — 取 registry admin token 配方（控制台 SSO 免密）
- `scripts/validate_manifest.py` — 用 paas 真校验器对拍 manifest（发布前必跑；PACK_MAX_AGENTS 已透传）
- `scripts/publish_pack.py` — 代理通道发布 pack（新建/追加版本）
- `scripts/cast_fleet_template.py` — 舰队模板铸造（template.json+cast.json → manifest.json，台账解析+双校验；`--check` 回归）
- `scripts/fleet_acceptance_driver.py` — 舰队真跑验收驱动库（cookie/相位/拍板/等报数；docstring 即用法）
- 现有批次实例：`/Users/chengsishi/finddata/docs/legal-presets/`（识律六套件，13 技能，可作模板）
- **舰队包实例**：`/Users/chengsishi/finddata/fleet-packs/`（README=packId 台账；`wire/intel-sentinel-fleet`=
  首个四岗样板（strip 精简形态）；`lex/` 三舰=2026-10-25（标准三文件形态 template.json+cast.json+manifest.json）——
  四包均过 `cast_fleet_template.py --check` 逐字段回归）
- **真跑验收实录**：finddata `openspec/changes/archive/2026-10-25-add-lex-line-fleets/reports/`（lex 三舰断言矩阵
  +环境事实+根因修正）与 `archive/2026-10-25-add-fleet-shared-packs/reports/`（五共用包+柏讯情报舰首轮）

## 维护这个 skill

这个 skill 本身要跟着链路演进：新增产品线、权限模型变化、发布通道调整时，
更新对应 references 文件，并在 `docs/legal-presets/HANDOFF.md` 记一笔。
事实有冲突时以**代码与生产实测**为准（paas `lib/pack-manifest.js`、facet 服务、registry Mongo）。
