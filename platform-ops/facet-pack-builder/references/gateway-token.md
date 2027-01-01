# 取 registry admin token（注册技能 / 管理组用）

注册技能（`POST /api/skills`）、管理 IAM 组等**写操作**需要 registry 管理员身份。
本文件给三种取法，按场景选。

## 场景 A：本地开发机（推荐，控制台 SSO 免密）

浏览器 profile 里的 Logto SSO 会话可跨天存活，所以无需密码：

1. 用浏览器（含 ego-browser / 用户真实浏览器）打开 `https://mcp.finddatatech.cloud`。
2. 页面会先落 `/login`，点「寻数科技账号登录」→ 直接进控制台（不要求输密码）。
3. 点右上「Get JWT Token」→ 弹窗里是 `{"success":true,"tokens":{"access_token":"..."}}`。
4. 用 `page.evaluate()` 取弹窗文本 JSON.parse 后落盘（**别打印进对话**）。

token 已存在 `~/.config/finddata/gateway-token.json`（`{"tokens":{"access_token":"..."}}`）时，
`finddata-skills/scripts/register_skills.py` 直接读它。

**TTL**：默认 8h，最长 7 天（`MCP_TOKEN_MAX_TTL_HOURS=168`）。过期症状 = 所有 server 都 401。

## 场景 B：无浏览器（服务器/CI）

registry 容器内有 `SECRET_KEY`（HS256 自签用，密钥不出主机）。在 cheap-1 现场签一枚短 TTL token：

```bash
ssh cheap-1   # 103.236.89.212
# 在 /opt/mcp-gateway-registry 里读 SECRET_KEY，签 10 分钟 token
# claims: {iss: mcp-auth-server, aud: mcp-registry, groups:[mcp-registry-admin],
#          scope:"mcp-registry-admin mcp-servers-unrestricted/read mcp-servers-unrestricted/execute",
#          token_use:access, token_kind:user}
# 签完用完即删脚本；密钥不要离开主机
```

（具体签名脚本现场生成；关键是 `SECRET_KEY` 从容器 env 读，不落盘。）

## 场景 C：M2M 客户端（长期自动化）

`idp_m2m_clients` 里有 `mcp-gateway-m2m`（client_id `v08nef4o852kgl2ih5xsq`，groups `registry-admins`）。
用 Logto client credentials 换 token（需 client secret，在 Logto 控制台该应用详情页）。

## token 用法

```bash
# 注册技能（无 session cookie 时 CSRF 自动跳过，Bearer 直用）
curl -s -X POST https://mcp.finddatatech.cloud/api/skills \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d @payload.json

# 调用 MCP（网关路径必须带 /mcp 后缀；响应是 SSE，取 data: 行解析）
curl -s -X POST https://mcp.finddatatech.cloud/<server-path>/mcp \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{...}}'
# 先 initialize（响应头 Mcp-Session-Id，后续带该头），再 notifications/initialized，
# 然后 tools/list / tools/call
```

## registry API 的两种鉴权（容易踩）

| 端点族 | 鉴权 |
|---|---|
| `GET /api/servers`、`POST /api/skills` | Bearer JWT（上面取的 token） |
| `GET /api/tools/{path}`、`GET /api/server_details/{path}`、`POST /api/refresh/{path}` | **控制台会话**（用 page.fetch 从页面调；POST 需先 `GET /api/auth/csrf-token`） |
| `PUT /api/sub2api-caller-map`、`/api/iam/*` | 控制台会话（admin）+ CSRF |

Bearer 直调控制台会话端点会返 401 `Authentication required`。

## 401 排错

- **全部 server 同时 401**（不是单个）= token 过期（最常见），不是服务故障。
- 判据：`/var/log/containers/ai-registry/nginx-access.log` 按路由聚合，某时刻起 401 独大且所有路由同时中招。
- 重取 token（场景 A）即可。
- 若某个 server 单独 401 → 可能是上游服务自己的 JWKS 取不到（查该 pod 内能否访问 `auth.finddatatech.cloud/oidc/jwks`）。
