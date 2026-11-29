# Attribution — facet-install-anywhere

- **Origin**: 自研（FindData 内部工作流技能，无上游）
- **First version**: 2026-11-28
- **License**: MIT（随仓库聚合层）
- **来源实录**: 2026-11-28 多 harness 端到端验收沉淀——七个客户端（claude-code / codex / qwen / opencode / pi / openclaw / hermes）真机跑通、判据为双读数一致；每家客户端的静默失败坑逐条实测记录

## 本地改动说明

无上游；SKILL.md 即原始版本。随 `@finddatatechnology/facet` CLI 版本演进维护
（技能里的版本门槛对应 CLI 0.5.0）。本机三处镜像（`~/.claude/skills/`、`~/.agents/skills/`、
`~/.zcode/skills/`）由 `scripts/install_local.py` 同步。