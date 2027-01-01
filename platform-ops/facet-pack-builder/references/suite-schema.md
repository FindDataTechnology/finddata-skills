# 套件定义 schema（facet-preset-suite/v1）

套件 JSON 是**人类可读的编排层**：定义品牌、技能清单、MCP server 清单、persona、组门控、口径。
它不是发布格式——发布格式是 `build_pack_manifests.py` 从它生成的 **pack manifest**。

## 目录约定

```
<presets-root>/
├── skills/<skill-name>/SKILL.md      # 技能正文（frontmatter 必须有 description）
├── suites/<key>.json                 # 套件定义（本 schema）
├── suites/<key>.json.orig            # 规范化前的原件（normalize_suites.py 留档）
├── pack-manifests/<suite-id>.json    # build_pack_manifests.py 产出，发布即用
├── _sources/                         # 上游原文 + LICENSE（改编场景）
├── check_presets.py                  # 改编稿 gate
├── build_pack_manifests.py           # 套件 → manifest
└── normalize_suites.py               # 历史：统一字段名（新批次可直接按本 schema 写，不用它）
```

## 字段

```json
{
  "schema": "facet-preset-suite/v1",
  "id": "lex-civil-nine-step",
  "line": "lex",
  "brand_name": "识律 · 民事诉讼套件",
  "brand_en": "Lex · Civil Litigation Suite",
  "version": "1.0.0",
  "description": "一句话说清套件干什么 + 数据来自哪里",
  "entry_skill": "civil-nine-step-workflow",
  "skills": ["civil-nine-step-workflow"],
  "mcp_servers": ["fd-legal-search-mcp", "fd-find-data-business-mcp"],
  "persona": "民商事诉讼律师助手",
  "required_groups": ["legal"],
  "group_ids": { "legal": "hpe07qejcwk7" },
  "data_caliber": {
    "wenshu": "3,700 万篇（numbers.md N3/N4）",
    "laws": "32,275 部",
    "guide_cases": "278 篇 + 15 通知（含不再参照状态）"
  },
  "commercial_ready": false,
  "commercial_blockers": ["<server> 上牌"]
}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `schema` | 是 | 固定 `facet-preset-suite/v1` |
| `id` | 是 | kebab-case，全平台唯一；同时用作 pack 的 agent id |
| `line` | 是 | 产品线（lex / wire / base / facet / wanxing） |
| `brand_name` | 是 | 挂品牌的中文名 |
| `brand_en` | 否 | 英文并列名 |
| `version` | 是 | 语义化版本 |
| `description` | 是 | 套件描述（进 manifest 的 description，≤2000） |
| `entry_skill` | 是 | 入口技能名（对应 `skills/` 子目录名） |
| `skills` | 是 | 套件内全部技能目录名（≤200；全部技能合计 ≤6Mi 字符） |
| `mcp_servers` | 是 | registry **在册 server 名**（不是工具名；≤6） |
| `persona` | 是 | 对话 agent 人设（进 manifest 的 agents[0].persona） |
| `required_groups` | 是 | 平台组名（进 manifest 的 mcpServers[].requiredGroup） |
| `group_ids` | 是 | 组名 → Logto 组织 ID 映射（旁载信息，不进 manifest） |
| `data_caliber` | 是 | 对外口径，数字必须引权威口径表 |
| `commercial_ready` | 是 | 商业供给面就绪与否 |
| `commercial_blockers` | 否 | 未就绪时列出阻塞项 |

## 生成规则（build_pack_manifests.py 做什么）

1. 读 `suites/*.json`，对每个 skill 名读 `skills/<name>/SKILL.md`：
   - `name` = 目录名；`description` = frontmatter description（截断到 300）；`content` = 全文。
2. `mcp_servers` → `mcpServers: [{registryName, requiredGroup: required_groups[0]}]`。
3. `persona` → `agents: [{id: suite.id, name: brand_name(截 60), persona: persona+入口技能指引}]`。
4. 顶层：`name`=brand_name、`description`、`tags`、`visibility`、外加 `_suite_ref` 旁载。
5. **超限即报错退出**（限额见 SKILL.md §3 的表）。

`_suite_ref` 是旁载信息（数据口径、商业就绪状态、入口技能），发布时保留无妨——
校验器不读未知顶层键。

## 新批次建议

- 新线直接按本 schema 写 `suites/<id>.json`，**不需要** `normalize_suites.py`
  （那是首批并行子代理产出四种字段写法后的统一工具）。
- `skills/` 里的 SKILL.md 正文会被**内联**进 manifest（≤64KiB），所以正文别塞超长内容；
  大文件走「技能引用外部资源」而不是内联。
- 技能 description 会进 manifest 的 skills[].description（≤300），
  且**同时**用于触发——写清楚"什么时候用"。
