# Attribution — yongyi-install-anywhere

- **Origin**: 自研（FindData 内部工作流技能，无上游）
- **First version**: 2026-11-28
- **License**: MIT（随仓库聚合层）
- **来源实录**: 2026-11-28 多 harness 捕获面验收沉淀——三种捕获形态（shell hook / 进程内桥 / 运行后收割）在八家客户端真机验证；Windows 四坑（USERPROFILE、.cmd 需 shell、参数引号、ESM 需 file:// URL）逐条实测

## 本地改动说明

无上游；SKILL.md 即原始版本。随 `@finddatatechnology/yongyi` CLI 版本演进维护。
本机三处镜像（`~/.claude/skills/`、`~/.agents/skills/`、`~/.zcode/skills/`）由
`scripts/install_local.py` 同步。