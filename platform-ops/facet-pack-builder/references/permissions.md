# 谦面 pack 四层权限闸（完整配方）

用户在壹座里装/用谦面 pack，要依次过四道闸。**排查时按顺序**，因为每道闸的失败症状不同。
以下全部为 2026-10-10 生产实测口径（识律六套件 + platform-test 账号）。

---

## 闸 1：壹座装包组门（pack install admission）

**是什么**：装包时，壹座对 pack 里每个 MCP 引用查 `registry-groups.json`（server→组映射），
用户组与条目组求交集。交集为空 → 该 MCP 不装，报告 `requires group: <g>`。

**映射表在哪**：fd-prod ConfigMap `registry-groups-config`，以 `/app/registry-groups.json`
挂进 platform pod（也挂进 facet pod）。**不在 git 里**，改它 = 改 ConfigMap。

当前内容（2026-10-10）：

```json
{
  "servers": {
    "law-bench": ["legal", "hpe07qejcwk7"],
    "fd-find-data-business-mcp": ["legal", "hpe07qejcwk7"],
    "fd-open-data-mcp": ["analysts", "sl63fy08ruh9"],
    "fd-cn-report": ["analysts", "sl63fy08ruh9"],
    "fd-daas-mcp": ["analysts", "sl63fy08ruh9"]
  },
  "skills": {
    "legal-contract-workflow": ["legal", "hpe07qejcwk7"],
    "legal-case-workflow": ["legal", "hpe07qejcwk7"],
    "stock-research-workflow": ["analysts", "sl63fy08ruh9"],
    "china-macro-brief-workflow": ["analysts", "sl63fy08ruh9"]
  },
  "agents": {}
}
```

**关键点**：
- 列表里 **组名 + Logto 组织 ID 都列**（`legal` 与 `hpe07qejcwk7` 是同一个组的两种 claim 形态）。
- **不在映射里的 server = 无门控**（对所有登录用户可见可装）。例：`fd-legal-search-mcp`
  不在表里，所以任何人能装——这是有意的（识律线放宽装包门槛）。
- 语义是 **some/intersection**：用户组与条目组有任一交集即通过（`visibleToUser`）。
- 用户的组来自 Logto 登录 token 的 `organizations` claim（组织 ID）——**组在登录时定格**，
  改完组织成员要让用户**重新登录**。

**怎么加权限**（三选一）：
1. **Logto 控制台**（推荐）：`auth-admin.finddatatech.cloud` → Organizations → 选组织 →
   Members → 添加用户。组 ID 见下表。
2. **改 ConfigMap**：`kubectl -n fd-prod edit cm registry-groups-config`，加一行
   `"<server>": ["<group>"]`。**⚠️ 2026-10-11 实测更正**：platform/facet 两个 pod 都以
   **subPath** 挂载该 ConfigMap（`volumeMounts[].subPath: registry-groups.json`），
   subPath 挂在 pod 启动时冻结、ConfigMap 更新**永远不会**透进容器文件——
   必须 `kubectl -n fd-prod rollout restart deploy/platform deploy/facet` 才生效。
   重启后 `exec deploy/platform -- cat /app/registry-groups.json` 核对即见新行。
   ConfigMap 的权威源在 `fd-infra-deploy/all-services/prod/platform.yaml`（ArgoCD
   all-services-prod 同步），改那里才是持久化改法。
3. **用户侧无操作**——这是管理员侧的开通。

**已知组织 ID**（Logto，xinru-master 的 fd-postgres/logto 库）：

| 组名 | Logto 组织 ID | 用途 |
|---|---|---|
| legal | `hpe07qejcwk7` | 识律/法律线（内部演示 + 法律客户） |
| analysts | `sl63fy08ruh9` | 数据分析线 |
| lex-customers | `hnrbfpgq2717` | 识律商业客户 |
| wire-customers | `tdwwx4not5ck` | 柏讯商业客户 |
| facet-customers | `v663yf0f8obh` | 谦面商业客户 |
| creators | `mo2z9kllx2j7` | 功能集市场发布者 |
| ops-console | `tvs6wkjtn8ic` | 运维控制台 |

---

## 闸 2：registry scope 门（网关调用授权）

**是什么**：装完包、会话里调 MCP 时走 `mcp.finddatatech.cloud`，registry 按用户组匹配 scope
（Mongo `mcp_scopes_default`，组→server/tools 授权）。无匹配 scope → 403。

**当前 legal/lex 相关 scope**（Mongo `mcp_registry.mcp_scopes_default`）：

| scope `_id` | group_mappings | server_access |
|---|---|---|
| `mcp-law-bench-execute` | `["legal"]` | law-bench + fd-find-data-business-mcp + fd-legal-search-mcp + virtual/lex-legal（全 all） |
| `mcp-lex-execute` | `["lex-customers"]` | fd-legal-search-mcp + virtual/lex-legal + fd-find-data-business-mcp（全 all） |
| `mcp-data-servers-execute` | `["analysts","legal"]` | fd-open-data-mcp + fd-cn-report + fd-daas-mcp |
| `mcp-business-wire-execute` | `["wire-customers"]` | fd-find-data-business-mcp |
| `mcp-facet-execute` | `["facet-customers"]` | fd-daas-mcp（部分工具）+ fd-daas-mcp-cust1 |

**用户组怎么解析**（auth-server 顺序）：
1. Logto token 的 `roles` claim（provider=logto 时）；
2. 若为空 → 回退读 Mongo `idp_user_groups`（`IDP_USER_GROUP_FALLBACK_ENABLED_PROVIDERS=pingfederate,logto` 已开）；
3. 无记录 → `IDP_USER_GROUP_DEFAULTS=community`。

**怎么加权限**：
1. **控制台**（推荐）：`mcp.finddatatech.cloud` → Settings → IAM → User Groups →
   新增/编辑一行：username + `groups: ["legal"]`（或 `lex-customers` 等）。
2. **API**：`POST /api/iam/user-groups`（管理员会话 + CSRF）。
3. **Mongo 直插**：往 `mcp_registry.idp_user_groups` 插 `{username, groups:[...], enabled:true, provider:"manual"}`。
   Mongo 连接串见 fd-prod secret `fd-wire-env` 的 `registry_mongo_uri`（只读账号）；
   写要 admin 账号（cheap-1 上 `docker exec mcp-mongodb mongosh "mongodb://admin:<pass>@localhost:27017/mcp_registry?authSource=admin"`，
   密码在 `/opt/mcp-gateway-registry/.env` 的 `DOCUMENTDB_PASSWORD`）。

**新增组时**：组名加进相应 scope 的 `group_mappings`（Mongo 直改或控制台），
server 清单加进 `server_access`。**组名是自由字符串**，但要与 Logto 组织/role 名对齐。

---

## 闸 3：计费开户三件套（metering preflight）

**是什么**：网关转发前跑 quota preflight（`auth_server/preflight_quota.py`）。
生产配置：`PREFLIGHT_ENABLED=true`、`PREFLIGHT_MODE=strict`、`PREFLIGHT_UNMAPPED=deny`、
`FD_WIRE_QUOTA_GATE=true`。**非管理员调用者**必须三样齐全，缺一样 402/503。

**三件套**：

1. **caller-map**（registry Mongo `sub2api_caller_map`）：`username → sub2api user id`。
   - 加：管理员 `PUT /api/sub2api-caller-map {"username":"<u>","value":"<sub2api_user_id>"}`；
     或 Mongo 直插 `{_id: "<username>", value: "<id>", updated_at: ...}`。
   - **建议 email / username / Logto sub 三种形态各写一行**（token 的 `sub` claim 形态不统一，
     provisioner 就是这么建的）。实测样本：
     `platform-test@findmail.com→16`、`7jbveavwyk1x→71`、`lexdemocustomer→56`、`8tajhoprelg0→56`。
2. **wire 侧客户行**（wire `billing_customers.sub2api_user_id`）：
   没有这行 → `GET https://wire.finddatatech.cloud/internal/quota/{id}` 返
   `{"detail":"caller {id} 未映射到客户"}` (404) → 网关 fail-closed 503 `rejected_quota_unavailable`。
   - 加：wire admin API `POST /internal/admin/customers {"name":"<n>","plan_code":"free","sub2api_user_id":"<id>"}`
     （显式传 id 走兼容路径，跳过 sub2api 代建）；或让用户去 wire 控制台首登一次（自助开户 ceremony）。
   - admin 双闸：`X-Admin-Token`（fd-prod secret `fd-wire-env` 的 `fd_wire_admin_token`）
     **+** `Authorization: Bearer <wire-admin 角色的 ID token>`。
3. **sub2api 账户**：有余额/套餐即可。`ensure_customer` 会自动代建（默认 free 档 1000 行）。
   - 查：`/internal/quota/{id}` 返 `{"plan_code":"standard","included_lines":1000000,"used_lines":0,...}`。
   - **管理员调用者豁免**此闸（`_is_admin_caller`：claims 含 `mcp-registry-admin`）。

**套餐档位**（wire `billing/plans.py`，公开三档，超额单价一律 0 = 到量即停）：

| code | 名称 | 月费 | 含行数 |
|---|---|---|---|
| free | 免费版 | ¥0 | 1,000 |
| basic | 基础版 | ¥10 | 100,000 |
| standard | 标准版 | ¥50 | 1,000,000 |

（旧三档 starter/professional/enterprise 已 `is_active=false` 退场，不可指派。）

**验证命令**：

```bash
curl -s -H "X-Internal-Token: <fd_wire_internal_token>" \
  https://wire.finddatatech.cloud/internal/quota/<sub2api_user_id>
# 期望 200 + JSON；404 = 缺第 2 件；402/503 从网关侧看 = 第 1 或第 3 件问题
```

---

## 闸 4：用户自己的市场凭据（registry SSO credential）

**是什么**：registry 来源的 MCP server 安装时要求安装者有有效市场凭据
（壹座 `registry-credentials.js`，按用户 email 存，`credentialRef: "registry"`）。
没有 → 装包报 `credential-required`。

**怎么加**：**必须用户本人操作**——壹座 → 设置 → MCP 市场 → 连接 → SSO 弹窗静默铸
一枚 7 天 token（带用户当时的组）。管理员代不了（凭据按 email 存储，只有本人会话能铸）。

token 由壹座在写 profile 时注入运行时（`dsh-profile.js` 的 `resolveCredentials`），
刷新后无需重装。

---

## 端到端：给新客户开识律 packs 的完整顺序

1. **Logto**：用户加进 `legal` 组织（内部演示）或 `lex-customers`（商业客户）。
2. **registry User Groups**：给 username 挂 `legal`（或 `lex-customers`）。
3. **wire 开户**：`POST /internal/admin/customers`（或用户去 wire 控制台首登自助开户）→ 拿 `sub2api_user_id`。
4. **registry caller-map**：`PUT /api/sub2api-caller-map` 把 email/username/sub 都映射到该 id。
5. **用户侧**：壹座登录 → 设置 → MCP 市场连接 → Packs 市场装套件 → 发真实问题验证。
6. **验收**：`/internal/quota/{id}` 返 200；`/tmp/preflight_quota.jsonl` 无该 caller 的 `rejected_*`。

## 排错：从症状定位闸

| 症状（在哪看到） | 闸 | 根因 | 修法 |
|---|---|---|---|
| 装包报告 `requires group: legal` | 1 | 用户不在 legal 组 | 加 Logto 组织成员，用户重登 |
| 装包报告 `credential-required` | 4 | 安装者无市场凭据 | 用户本人去壹座连接 |
| 装包报告 `not in the market catalog` | — | server 未注册 registry，或快照未刷新 | 注册 server；等 TTL |
| 调用 403 | 2 | 用户组未挂 scope | 加 `idp_user_groups` 组 |
| 调用 402 `CALLER_NOT_MAPPED` | 3.1 | caller-map 缺该身份 | `PUT /api/sub2api-caller-map` |
| 调用 402 `BILLING_ACCOUNT_MISSING` | 3.3 | sub2api 账户不存在 | 开户 |
| 调用 503 `rejected_quota_unavailable` | 3.2 | wire 无该客户行（quota 404） | wire 补 `billing_customers` 行 |
| 调用 402 `INSUFFICIENT_BALANCE` | 3.3 | 余额不足 | 充值/换档 |

**看证据**：auth-server 容器 `/tmp/preflight_quota.jsonl`（每行一个拒绝事件，
字段 `ts/caller/server/result/reason/mode/target_kind`）。

## 已挂账（2026-10-10，供后续批次接手）

- **lexdemocustomer（sub2api 56）**：caller-map 有 56、sub2api 用户 56 实存（余额 60000），
  但 **wire `billing_customers` 缺 56 的行** → 现在调用会被 503 拒。补一行即可解锁。
- **platform-test 身份分叉**：wire 有两行同名客户（id 2→sub2api 16→standard 100 万行；
  id 4→sub2api 71→free 1000 行）。caller-map 里 email→16、Logto sub(7jbveavwyk1x)→71。
  控制台按 71 显示 free，实际调用按 16 走 standard——显示与计量口径不一致，建议合并成一行。
