#!/usr/bin/env python3
"""Publish a facet pack manifest over the proxy channel (x-facet-token).

Two channels exist for publishing (see SKILL.md §4):
  A. proxy channel  — x-facet-token + x-facet-user  (this script; for CI/scripts)
  B. browser        — 壹座 → 设置 → 功能集 → 我的创作 (human, first-time)

The proxy identity is trusted only when the shared FACET_INTERNAL_TOKEN matches,
so this script never touches a browser session. The author email must hold the
creator group (PACK_CREATOR_GROUPS, default `creators`), else the publish is 403.

Token resolution order:
  1. --token <t> (or env FACET_INTERNAL_TOKEN)
  2. kubectl -n fd-prod get secret facet-secrets -o jsonpath=...  (needs cluster access)

Usage:
    python3 publish_pack.py <manifest.json> --author <email> [--groups creators]
    python3 publish_pack.py <manifest.json> --author <email> --pack-id <id>   # new version
    python3 publish_pack.py <manifest.json> --author <email> --dry-run        # validate+show only

Options:
    --base <url>     facet base (default https://facet.finddatatech.cloud)
    --token <t>      FACET_INTERNAL_TOKEN (else env, else kubectl)
    --groups <csv>   groups claim for the forwarded identity (default: creators)
    --pack-id <id>   target an existing pack → publish next version
    --dry-run        run local validation + print the request, send nothing
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_BASE = "https://facet.finddatatech.cloud"
DEFAULT_GROUPS = "creators,platform"


def load_token(explicit: str | None) -> str:
    if explicit:
        return explicit
    env = os.environ.get("FACET_INTERNAL_TOKEN")
    if env:
        return env.strip()
    # Cluster fallback: read the facet-secrets key.
    try:
        out = subprocess.run(
            ["kubectl", "-n", "fd-prod", "get", "secret", "facet-secrets",
             "-o", "jsonpath={.data.FACET_INTERNAL_TOKEN}"],
            capture_output=True, text=True, timeout=30,
        )
        if out.returncode == 0 and out.stdout.strip():
            return base64.b64decode(out.stdout.strip()).decode()
    except Exception:
        pass
    raise SystemExit(
        "FACET_INTERNAL_TOKEN not found. Pass --token, set the env var, or run "
        "somewhere with `kubectl -n fd-prod` access."
    )


def b64url(obj: dict) -> str:
    raw = json.dumps(obj, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _local_validate(path: Path) -> int:
    """跑本仓的发布门干跑（`validate_manifest.py`，带四语种发布门）。

    用子进程而不是 import：那个脚本是 CLI 形态、参数就是判据的一部分
    （`--require-locales en,ja,es,fr` 才是发布门，默认模式只做结构校验）。
    找不到脚本/跑不起来 ⇒ 退 2，**不是退 0**——「没校验」不能算「校验通过」。
    """
    here = Path(__file__).resolve().parent
    cand = [here / "validate_manifest.py", here.parent / "tooling" / "validate_manifest.py"]
    script = next((c for c in cand if c.exists()), None)
    if script is None:
        print("  （找不到 validate_manifest.py，无法本地校验：判不出）", file=sys.stderr)
        return 2
    try:
        r = subprocess.run([sys.executable, str(script), str(path),
                            "--require-locales", "en,ja,es,fr"],
                           capture_output=True, text=True, timeout=180)
    except Exception as exc:  # noqa: BLE001
        print(f"  （本地校验跑不起来：{type(exc).__name__}: {str(exc)[:100]}）", file=sys.stderr)
        return 2
    tail = [ln for ln in (r.stdout or "").strip().splitlines() if ln.strip()][-6:]
    for ln in tail:
        print(f"  {ln}")
    if r.returncode not in (0, 2):
        err = [ln for ln in (r.stderr or "").strip().splitlines() if ln.strip()][-3:]
        for ln in err:
            print(f"  ! {ln}", file=sys.stderr)
    return r.returncode


def main() -> int:
    ap = argparse.ArgumentParser(description="Publish a facet pack (proxy channel).")
    ap.add_argument("manifest", help="path to a pack manifest JSON")
    ap.add_argument("--author", required=True, help="author email (must hold the creator group)")
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--token")
    ap.add_argument("--groups", default=DEFAULT_GROUPS)
    ap.add_argument("--pack-id", dest="pack_id")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    path = Path(args.manifest)
    if not path.exists():
        print(f"✗ manifest not found: {path}", file=sys.stderr)
        return 2
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"✗ manifest is not valid JSON: {e}", file=sys.stderr)
        return 2

    body = {"manifest": manifest}
    if args.pack_id:
        body["packId"] = args.pack_id
    raw = json.dumps(body).encode()

    groups = [g.strip() for g in args.groups.split(",") if g.strip()]
    user_header = b64url({"email": args.author, "groups": groups})

    print(f"manifest : {path}  ({len(manifest.get('skills', []))} skills / "
          f"{len(manifest.get('mcpServers', []))} mcp / {len(manifest.get('agents', []))} agents)")
    print(f"target   : {args.base}/api/packs" + (f"  (packId={args.pack_id})" if args.pack_id else "  (new pack)"))
    print(f"author   : {args.author}  groups={groups}")

    if args.dry_run:
        # dry-run 必须真的干这两件事，否则它比没有更糟：旧版只打一行
        # 「token NOT resolved; nothing sent」，**一行校验都没跑**，而 docstring 写着
        # 「run local validation + print the request」——一个不校验的 dry-run 会让人以为
        # 「dry-run 过了就是没问题」，而它其实什么都没看（2026-11-16 实历：构造师包要发
        # 下一版，dry-run 输出里看不出任何被校验过的东西）。
        rc = _local_validate(path)
        print(f"validate : {'✓ 通过' if rc == 0 else f'✗ 失败（rc={rc}）'}"
              f"  ← validate_manifest.py --require-locales en,ja,es,fr")
        # 凭据走真跑同一条解析路径（只报有没有，绝不打印值）；旧版只看 env/--token，
        # 于是明明能用 kubectl 取到也会报「NOT resolved」，把好路径读成要失败。
        try:
            tok = load_token(args.token)
            tok_note = f"已解析（{len(tok)} 字符，值不打印）"
        except SystemExit:
            tok_note = "取不到 —— 真跑会在第 0 步退出"
        print(f"token    : {tok_note}")
        print(f"request  : POST {args.base}/api/packs  body {len(raw)} 字节"
              f"  顶层键 {sorted(body.keys())}")
        print("dry-run  : 未发送任何请求")
        return 0 if rc == 0 else 1

    token = load_token(args.token)
    req = urllib.request.Request(
        f"{args.base}/api/packs",
        data=json.dumps(body).encode(),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "x-facet-token": token,
            "x-facet-user": user_header,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            payload = json.loads(r.read().decode() or "{}")
            print(f"\n✓ published: {json.dumps(payload, ensure_ascii=False)}")
            if payload.get("id"):
                print(f"  pack id  : {payload['id']}")
            if payload.get("version"):
                print(f"  version  : {payload['version']}")
            return 0
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        print(f"\n✗ HTTP {e.code}", file=sys.stderr)
        try:
            detail = json.loads(raw)
            print(json.dumps(detail, ensure_ascii=False, indent=1), file=sys.stderr)
            if e.code == 403:
                print("  hint: author must be in the creator group (Logto `creators` org, "
                      "PACK_CREATOR_GROUPS)", file=sys.stderr)
            elif e.code == 400:
                print("  hint: manifest rejected — run scripts/validate_manifest.py first",
                      file=sys.stderr)
            elif e.code == 429:
                print("  hint: publish rate limit (10/hour/author) — wait and retry", file=sys.stderr)
        except json.JSONDecodeError:
            print(raw[:500], file=sys.stderr)
        return 1
    except Exception as e:
        print(f"\n✗ request failed: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
