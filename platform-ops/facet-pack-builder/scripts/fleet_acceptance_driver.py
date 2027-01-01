r"""壹座舰队真跑验收驱动库 —— lex 三舰验收（finddata add-lex-line-fleets，2026-10-25）实弹配方固化。

这不是演练框架，是把验收跑通过程中踩出来的 API 契约做成可直接 import 的函数：

  - platform 网关只认用户 session cookie（HMAC，密钥=cell 主机 /data/auth/session-secret）；
    公网域对 /api 一律 405，必须走集群内地址（默认 http://100.64.0.12:3100，NodePort 31870）。
  - 密集节奏（<10min）PATCH：`confirmed` 要放 body **顶层**，放 cadence 内无效
    （400 cadence_confirmation_required）；set_cron 默认带上并 fail-loud。
  - from-template 对同 owner+packId 是 **dedupe**（返回 200 复用既有实例）——
    补验收时先 list_fleets 认舰，别把复用实例当新实例归档。
  - escalate 拍板是**结构化选项**：approve 必须带 `choice`（先 GET /decisions 看 options）；
    reject 只需 note。
  - reports/turns 列表**新在前**；本库 wait_reports 返回按时间升序，取 [-1] 为最新。
  - 岗位 prompt 调用量要匹配回合时限（~10min）：逐条全文整理必超时（法规巡检 8 连败教训），
    模板 prompt 按限流要点式写。

用法（库）：
    from fleet_acceptance_driver import FleetClient, mint_session_cookie
    fc = FleetClient(mint_session_cookie("platform-test@findmail.com", ["creators"]))
    fc.list_fleets()
    fc.set_cron(fid, mid, "*/5 * * * *", "巡检要点…{{fleetContext}}")   # 密集节奏自动带顶层 confirmed
    fc.single_shot(fid, mid, prompt)                                   # 下一分钟单发（验收相位常用）
    reps = fc.wait_reports(fid, mid, after_ts=fc.now_ms(), timeout_s=1500)
    fc.decide(fid, item_id, "approve", choice="diagnose_rerun", note="…")

用法（CLI，只读 smoke）：
    python3 fleet_acceptance_driver.py --email <owner@x> --groups creators list
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

# 平台入口（**不要写死节点 IP**）：
#   · 容器内是 3100，但那是**网关不是 cell**，且入口按节点变——2026-11-05 平台从
#     cheap-3（100.64.0.12）迁到 cheap-7（100.64.0.14），写死 IP 的调用当场全部失败；
#     2026-11-16 再测：100.64.0.12:3100 已不可达（assert st==200 失败）。
#   · 跨机稳态入口是 platform Service 的 NodePort **31870**（容器 3100 → 节点 31870，
#     任一节点 IP 都通）；公网域 /api 一律 405。
#   所以缺省走 NodePort，可用 FP_PLATFORM_BASE 覆盖。
DEFAULT_BASE = os.environ.get("FP_PLATFORM_BASE", "http://100.64.0.8:31870")


def mint_session_cookie(email: str, groups: list[str], secret: str | None = None,
                        ttl_hours: int = 12) -> str:
    """铸 platform 网关 session cookie。secret 缺省时 kubectl 现取
    （需要 cluster admin 的机器上跑；密钥=cell 主机 /data/auth/session-secret）。

    取密钥这一步**实测要 20 秒**（2026-11-16 计时：`kubectl exec deploy/platform -- cat`
    20.1 s），旧版写死 `timeout=30` ⇒ 擦线随机失败，而报错是 `TimeoutExpired`，
    看起来像「集群坏了」。改成 `FP_KUBECTL_TIMEOUT`（缺省 90 s）+ 一次重试；
    重试是必要的：这条 exec 的耗时是集群侧调度决定的，不是本地能优化的。
    """
    if secret is None:
        tmo = int(os.environ.get("FP_KUBECTL_TIMEOUT", "90"))
        cmd = ["kubectl", "--context", os.environ.get("FP_KUBECTL_CONTEXT", "cheap"),
               "-n", os.environ.get("FP_PLATFORM_NS", "fd-prod"),
               "exec", os.environ.get("FP_PLATFORM_DEPLOY", "deploy/platform"), "--",
               "cat", "/data/auth/session-secret"]
        last: Exception | None = None
        for attempt in (1, 2):
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=tmo)
                secret = r.stdout.strip()
                break
            except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as exc:
                last = exc
                if attempt == 1:
                    print(f"  取 session-secret 第 1 次失败（{type(exc).__name__}），重试…",
                          file=sys.stderr)
        if secret is None:
            raise AssertionError(
                f"mint_session_cookie: 取不到 /data/auth/session-secret（{type(last).__name__}: "
                f"{str(last)[:120]}）——这条 exec 实测 ~20 s，超时可调 FP_KUBECTL_TIMEOUT")
    payload = {"email": email, "groups": groups, "exp": int(time.time()) + ttl_hours * 3600}
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).rstrip(b"=").decode()
    sig = base64.urlsafe_b64encode(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest()).rstrip(b"=").decode()
    return f"paas_session={body}.{sig}"


class FleetClient:
    def __init__(self, cookie: str, base: str = DEFAULT_BASE, timeout: int = 120):
        self.cookie = cookie
        self.base = base.rstrip("/")
        self.timeout = timeout
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # 绕系统代理

    # ── 基座 ────────────────────────────────────────────────────────────────
    def api(self, method: str, path: str, body: dict | None = None):
        req = urllib.request.Request(
            self.base + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Cookie": self.cookie, "Content-Type": "application/json"},
            method=method)
        try:
            r = self.opener.open(req, timeout=self.timeout)
            raw = r.read().decode()
            try:
                return r.status, json.loads(raw)
            except json.JSONDecodeError:
                return r.status, raw
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()[:400]
        except Exception as e:
            return 0, f"{type(e).__name__}: {e}"[:300]

    def must(self, method: str, path: str, body: dict | None = None, what: str = ""):
        st, out = self.api(method, path, body)
        if st != 200:
            raise RuntimeError(f"{what or method + ' ' + path} -> {st}: {str(out)[:200]}")
        return out

    # ── 只读 ────────────────────────────────────────────────────────────────
    def list_fleets(self) -> list[dict]:
        st, d = self.api("GET", "/api/fleets")
        assert st == 200, f"list fleets -> {st}: {str(d)[:150]}"
        return d if isinstance(d, list) else d.get("fleets") or []

    def fleet(self, fid: str) -> dict:
        return self.must("GET", f"/api/fleets/{fid}", what="get fleet")

    def member_ids(self, fid: str) -> dict[str, str]:
        return {m.get("title"): m.get("id") for m in self.fleet(fid).get("members") or []}

    def reports(self, fid: str, mid: str) -> list[dict]:
        st, d = self.api("GET", f"/api/fleets/{fid}/members/{mid}/reports")
        reps = d if isinstance(d, list) else (d or {}).get("reports") or []
        return sorted(reps, key=lambda x: x.get("at", 0))  # 时间升序，[-1]=最新

    def decisions(self, fid: str) -> list[dict]:
        st, d = self.api("GET", f"/api/fleets/{fid}/decisions")
        items = d if isinstance(d, list) else (d or {}).get("items") or (d or {}).get("decisions") or []
        return [x for x in items if isinstance(x, dict)]

    @staticmethod
    def now_ms() -> int:
        return int(time.time() * 1000)

    # ── 相位驱动（验收常用） ────────────────────────────────────────────────
    def set_cron(self, fid: str, mid: str, cron: str, prompt: str,
                 tz: str = "Asia/Shanghai", confirmed: bool = True,
                 turn_timeout_ms: int | None = None) -> None:
        """密集节奏 PATCH：<10min 必须 body 顶层 confirmed:true（cadence 内无效）。
        fail-loud——静默失败会让整场验收白等（lex 三舰验收实录）。

        **必须带上 turnTimeoutMs（2026-11-15 实历，我自己踩的）**：平台按给出的
        `cadence` 整体替换，省略哪个字段就等于把那个字段清成缺省。旧版只发
        `{cron, tz, promptTemplate}` ⇒ 每跑一次验收就把该岗预算打回平台缺省 600s
        （软停 480s），重内容的岗当场 `turn budget soft stop (480s of 600s)`、整轮零产出。
        这条坑此前被读成「包改了舰队没重装」——同一台机上另两个岗仍写着 900000/1200000，
        只有被验收 PATCH 过的那个岗是空的，这才是判据。
        默认从成员现值继承；显式传参可覆盖（写死在平台区间 [120000, 1800000] 内）。
        """
        cur = next((m for m in self.fleet(fid).get("members") or [] if m.get("id") == mid), None)
        if cur is None:
            raise AssertionError(f"set_cron: 舰队里没有成员 {mid}")
        cur_cad = cur.get("cadence") or {}
        budget = turn_timeout_ms if turn_timeout_ms is not None else cur_cad.get("turnTimeoutMs")
        cad = {"cron": cron, "tz": tz, "promptTemplate": prompt}
        if budget is not None:
            cad["turnTimeoutMs"] = budget
        self.must("PATCH", f"/api/fleets/{fid}/members/{mid}",
                  {"cadence": cad, "confirmed": confirmed},
                  what=f"set_cron {mid} {cron}")
        # 回读确认预算没被打掉：这个字段的缺失是**静默**的（成员行照样 active、
        # cron 照样对，只有跑起来才在 480s 处软停），不显式验就等于没验。
        after = next((m for m in self.fleet(fid).get("members") or [] if m.get("id") == mid), None)
        got = ((after or {}).get("cadence") or {}).get("turnTimeoutMs")
        assert got == budget, (
            f"set_cron: 预算未保住（PATCH 后 turnTimeoutMs={got!r}，期望 {budget!r}）"
            f"——平台按整体替换 cadence，必须显式带上这个字段")

    def pause(self, fid: str, mid: str) -> None:
        self.must("POST", f"/api/fleets/{fid}/members/{mid}/pause", what=f"pause {mid}")

    def resume(self, fid: str, mid: str) -> None:
        self.must("POST", f"/api/fleets/{fid}/members/{mid}/resume", what=f"resume {mid}")

    def solo_phase(self, fid: str, mid: str, cron: str, prompt: str, others: list[str]) -> None:
        """串行单岗相位：目标岗挂密集节奏，其余 pause（runtime child 单聚焦，
        多岗/多舰同时密集必互踩——spawn generation 反复重启实录）。"""
        for m in others:
            self.pause(fid, m)
        self.set_cron(fid, mid, cron, prompt)
        self.resume(fid, mid)

    def single_shot(self, fid: str, mid: str, prompt: str, offset_sec: int = 75) -> str:
        """下一分钟单发（验收相位最短路径）。返回布下的 cron 表达式。"""
        t = time.localtime(time.time() + offset_sec)
        cron = f"{t.tm_min} {t.tm_hour} * * *"
        self.set_cron(fid, mid, cron, prompt)
        return cron

    def wait_reports(self, fid: str, mid: str, after_ts: int, timeout_s: int = 1500,
                     poll_s: int = 40) -> list[dict]:
        """等某岗 at>after_ts 的新报数（超时返回 []——调用方如实记 no report）。"""
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            fresh = [r for r in self.reports(fid, mid) if r.get("at", 0) > after_ts]
            if fresh:
                return fresh
            time.sleep(poll_s)
        return []

    # ── 拍板（结构化） ──────────────────────────────────────────────────────
    def decide(self, fid: str, item_id: str, op: str, choice: str | None = None,
               note: str | None = None) -> dict:
        """approve 必须带 choice（选项结构化，先 GET /decisions 看 options）；
        reject/amend 带 note。fail-loud。"""
        body: dict = {}
        if choice is not None:
            body["choice"] = choice
        if note is not None:
            body["note"] = note
        return self.must("POST", f"/api/fleets/{fid}/decisions/{item_id}/{op}", body,
                         what=f"decide {item_id} {op}")

    def wait_open_decision(self, fid: str, timeout_s: int = 0) -> dict | None:
        deadline = time.time() + timeout_s
        while True:
            opens = [x for x in self.decisions(fid) if x.get("state") == "open"]
            if opens:
                return opens[0]
            if time.time() >= deadline:
                return None
            time.sleep(30)

    # ── 构造跑：快照 / 精确还原 / 按岗布密集 ────────────────────────────────
    # 为什么要这三件：一队三岗都是**周频**（架构师 23 10 * * 1、技能作者 53 10 * * 1、
    # 装配岗 23 11 * * 1），而一份垂直蓝图要九段、外加技能桶与发布对象八段——按包里
    # 「每回合只推一段」的纪律，周频跑完一条垂直要两个多月。构造跑＝临时把**一个岗**
    # 换成密集节奏（其余 pause），跑完再逐字还原。2026-11-15 实测的两次事故都在这条路上：
    # ① PATCH cadence 会整体替换 ⇒ 省略 turnTimeoutMs 就把预算打回缺省 600s；
    # ② PATCH 会重启 cell 运行时（会话转录里 `bridge.exit reason=restart`），所以在跑的
    #    回合会被打断——arm 前要确认该岗没有在飞回合。
    CADENCE_KEYS = ("cron", "tz", "promptTemplate", "turnTimeoutMs")

    def resolve_member(self, fid: str, want: str) -> str:
        """按 id 或标题子串认岗：ids 是 `m_<ts>_<rand>`，写进 runbook 必然抄错。"""
        members = self.fleet(fid).get("members") or []
        hit = [m for m in members if m.get("id") == want]
        if not hit:
            hit = [m for m in members if want in (m.get("title") or "")]
        if len(hit) != 1:
            titles = ", ".join(f"{m.get('title')}({m.get('id')})" for m in members)
            raise AssertionError(f"resolve_member: '{want}' 命中 {len(hit)} 个；本队有 {titles}")
        return hit[0]["id"]

    def pick_fleet(self, want: str, owner: str | None = None) -> str:
        """按 id 或名称子串认队，**并把 owner 一起认下来**。

        `/api/fleets` 只返回本 cookie 那个 owner 的舰队，所以「同名不同 owner」在
        一次调用里看不见——2026-11-16 实测：smoke 账号名下有一支 `蓝图构造师`
        （`fleet_1794551839660_fk5nj9`，prompt 还是修前的「六段／本岗无校验器」、
        三个岗 `turnTimeoutMs` 全 null），而真正在跑的是另一 owner 名下的
        `fleet_1794233208293_h432ij`。按名字认队而不认 owner，最短路径就是
        PATCH 到另一支同名的队上。所以这里：命中必须唯一，且把 owner 打出来；
        传了 `owner=` 就要求逐字相等。
        """
        fleets = self.list_fleets()
        hit = [f for f in fleets if f.get("id") == want]
        if not hit:
            hit = [f for f in fleets if want in (f.get("name") or "")]
        if len(hit) != 1:
            names = ", ".join(f"{f.get('name')}({f.get('id')})" for f in fleets)
            raise AssertionError(f"pick_fleet: '{want}' 命中 {len(hit)} 支；本 cookie 可见：{names}")
        f = hit[0]
        # owner 只在详情里（`/api/fleets` 的列表行不带 ownerEmail），所以认队之后
        # 再单独取一次详情把它念出来；传了 owner= 就逐字比。
        detail_owner = ((self.fleet(f["id"]).get("fleet") or {}).get("ownerEmail") or "")
        if owner and detail_owner != owner:
            raise AssertionError(
                f"pick_fleet: '{f.get('name')}' 的 ownerEmail 是 {detail_owner!r}，"
                f"与要求的 {owner!r} 不一致")
        print(f"  认队：{f.get('name')}（{f['id']}）· owner {detail_owner or '（详情未给）'}"
              f" · state {f.get('state')}")
        return f["id"]

    def snapshot_cadence(self, fid: str) -> dict:
        """把全队每个岗的 cadence 逐字段抄下来（含 turnTimeoutMs）——还原的唯一凭据。"""
        f = self.fleet(fid)
        members = {}
        for m in f.get("members") or []:
            cad = m.get("cadence") or {}
            members[m["id"]] = {"title": m.get("title"),
                                "cadence": {k: cad.get(k) for k in self.CADENCE_KEYS}}
        return {"fleet_id": fid, "fleet_name": f.get("name"),
                "captured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "members": members}

    def cadence_diff(self, fid: str, snap: dict) -> list[dict]:
        cur = self.snapshot_cadence(fid)["members"]
        out = []
        for mid, want in (snap.get("members") or {}).items():
            got = (cur.get(mid) or {}).get("cadence") or {}
            for k in self.CADENCE_KEYS:
                if got.get(k) != (want.get("cadence") or {}).get(k):
                    out.append({"member": mid, "title": want.get("title"), "key": k,
                                "now": got.get(k), "want": (want.get("cadence") or {}).get(k)})
        return out

    def restore_cadence(self, fid: str, snap: dict, dry_run: bool = True) -> list[dict]:
        """把快照里的 cadence 逐字写回；只 PATCH 有差异的岗，写完回读断言。"""
        diffs = self.cadence_diff(fid, snap)
        if dry_run or not diffs:
            return diffs
        for mid, want in (snap.get("members") or {}).items():
            if not any(d["member"] == mid for d in diffs):
                continue
            cad = {k: v for k, v in (want.get("cadence") or {}).items() if v is not None}
            self.must("PATCH", f"/api/fleets/{fid}/members/{mid}",
                      {"cadence": cad, "confirmed": True}, what=f"restore {mid}")
        left = self.cadence_diff(fid, snap)
        assert not left, f"restore_cadence: 还原后仍有差异 {left}"
        return diffs

    def progress(self, fid: str) -> dict:
        """构造跑单屏视图：每岗「预算 / 最近回合 / 最近报数里的进度槽」三行。

        为什么要这个：判「这一轮有没有推进」要看三处——回合表（跑没跑成）、报告
        （自报了哪几段）、账（盘上事实）。只看账会被「账没动」骗（回合失败等于白跑），
        只看回合会被「跑成了但没干活」骗（首轮 119 s / 1275 输入 token 就是这种）。
        """
        f = self.fleet(fid)
        rep = self.must("GET", f"/api/fleets/{fid}/turns", what="list turns")
        turns = rep if isinstance(rep, list) else (rep.get("turns") or rep.get("items") or [])
        now = self.now_ms()
        out = []
        for m in f.get("members") or []:
            mid = m.get("id")
            cad = m.get("cadence") or {}
            mine = [t for t in turns if t.get("memberId") == mid]
            mine.sort(key=lambda t: t.get("startedAt") or 0)
            last = mine[-1] if mine else None
            reps = self.reports(fid, mid)
            lr = reps[-1] if reps else None
            metrics = (lr or {}).get("metrics") or {}
            out.append({
                "title": m.get("title"), "id": mid,
                "cron": cad.get("cron"), "budget_min": (cad.get("turnTimeoutMs") or 0) / 60000 or None,
                "paused": (m.get("evidence") or {}).get("memberPaused"),
                "last_turn": None if not last else {
                    "status": last.get("status"), "error_kind": last.get("errorKind"),
                    "age_min": round((now - (last.get("startedAt") or now)) / 60000, 1),
                    "dur_s": round(((last.get("endedAt") or now) - (last.get("startedAt") or now)) / 1000),
                },
                "last_report": None if not lr else {
                    "age_min": round((now - (lr.get("at") or now)) / 60000, 1),
                    "done": metrics.get("segments_done"), "left": metrics.get("segments_left"),
                    "ledger_read": metrics.get("ledger_read"),
                },
            })
        # 舰队详情把名字放在 `fleet.name` 里；顶层没有 name（第一版读 `f.get("name")` ⇒ 打「舰队：None」）。
        return {"fleet_id": fid,
                "fleet_name": (f.get("fleet") or {}).get("name") or f.get("name"),
                "members": out}

    # ── 包 → 队：把包里的节奏与报数槽铺到活队上 ──────────────────────────────
    # 为什么需要：装包（from-template）是一次性拷贝，**包发新版不会回流到已装的队**。
    # 2026-11-16 实测：市场 v25 装着六段正文，仓内已九段；生产那支队的 prompt 是手改过的、
    # 与包不再逐字相同；smoke 那支仍是更早的代次（正文 297/145/346 字符，包内 1390/595/1304）。
    # 而重新 cast 会换 fleet id（观测历史、报告、看板全断），所以正确动作是**就地同步**：
    # 按 `target.id`（= 包的 agent key，标题会被改、id 不会）认岗，逐字段 diff，只 PATCH 有差的。
    #
    # 判据纪律：只报「同/不同」不是判据——正文差异要能看见**差在哪一行**，
    # 否则「六段 vs 九段」这种差异在长度数字里看不出来（1390 vs 297 是差 4.7 倍，
    # 但「六段 vs 九段」如果其余文字也变了，长度比会说谎）。
    PACK_FIELDS = ("cron", "tz", "turnTimeoutMs", "promptTemplate")

    @staticmethod
    def load_manifest(path: str) -> dict:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    @classmethod
    def manifest_posts(cls, manifest: dict) -> dict[str, dict]:
        """包里的岗位表：key = agent key（`fleet.members[].ref`）。

        两层都写着 cadence（`agents[].cadence` 与 `fleet.members[].cadence`），M22 闸要求
        正文逐字相同。这里以 `fleet.members[].cadence` 为准（那是装包时真正落地的面），
        并把两层不一致**报出来**而不是静默取一个——不一致本身就是包缺陷。
        """
        agents = {a.get("id"): a for a in manifest.get("agents") or [] if isinstance(a, dict)}
        out: dict[str, dict] = {}
        for m in (manifest.get("fleet") or {}).get("members") or []:
            ref = m.get("ref")
            if not ref:
                continue
            cad = dict(m.get("cadence") or {})
            acad = dict((agents.get(ref) or {}).get("cadence") or {})
            mism = [k for k in cls.PACK_FIELDS if acad.get(k) != cad.get(k)]
            out[ref] = {"title": m.get("title"), "cadence": cad,
                        "kpiSlots": m.get("kpiSlots") or [], "layer_mismatch": mism}
        return out

    @staticmethod
    def _first_line_diff(a: str, b: str) -> str:
        """指出两段正文第一处不同的行（行号 + 两侧原文），用于「六段 vs 九段」这类判读。"""
        la, lb = (a or "").splitlines(), (b or "").splitlines()
        for i in range(min(len(la), len(lb))):
            if la[i] != lb[i]:
                return (f"第 {i + 1} 行起不同：现在 {la[i][:60]!r} / 包内 {lb[i][:60]!r}")
        if len(la) != len(lb):
            if len(la) > len(lb):
                side, longer = "现在", la
            else:
                side, longer = "包内", lb
            extra = longer[min(len(la), len(lb))]
            return f"行数 {len(la)} → {len(lb)}；{side}多出的首行 {extra[:60]!r}"
        return "（内容相同）"

    def pack_diff(self, fid: str, manifest: dict, only: str | None = None) -> dict:
        """逐岗逐字段比「包里」与「线上」。只读。"""
        posts = self.manifest_posts(manifest)
        live = {((m.get("target") or {}).get("id")): m for m in self.fleet(fid).get("members") or []}
        rows, missing, skipped = [], [], []
        for ref, p in posts.items():
            if only and only not in ref and only not in (p.get("title") or "") and only not in ((live.get(ref) or {}).get("title") or ""):
                continue
            m = live.get(ref)
            if m is None:
                missing.append({"ref": ref, "title": p.get("title"),
                                "reason": "本队没有 target.id 等于该 agent key 的岗位"})
                continue
            if (m.get("target") or {}).get("kind") not in (None, "persona"):
                skipped.append({"ref": ref, "title": m.get("title"),
                                "reason": f"target.kind={(m.get('target') or {}).get('kind')} 不是 persona，节奏语义不同"})
                continue
            cad = m.get("cadence") or {}
            for k in self.PACK_FIELDS:
                got, want = cad.get(k), (p.get("cadence") or {}).get(k)
                if got == want:
                    rows.append({"ref": ref, "title": m.get("title"), "key": k, "same": True})
                    continue
                if k == "promptTemplate":
                    detail = (f"长度 {len(got or '')} → {len(want or '')}；"
                              + self._first_line_diff(got or "", want or ""))
                else:
                    detail = f"{got!r} → {want!r}"
                rows.append({"ref": ref, "title": m.get("title"), "key": k, "same": False,
                             "now": got, "want": want, "detail": detail})
            gk = [{"key": s.get("key"), "label": s.get("label"), "unit": s.get("unit")} for s in (m.get("kpiSlots") or [])]
            wk = [{"key": s.get("key"), "label": s.get("label"), "unit": s.get("unit")} for s in (p.get("kpiSlots") or [])]
            if gk == wk:
                rows.append({"ref": ref, "title": m.get("title"), "key": "kpiSlots", "same": True})
            else:
                gkeys, wkeys = [s["key"] for s in gk], [s["key"] for s in wk]
                add = [k for k in wkeys if k not in gkeys]
                drop = [k for k in gkeys if k not in wkeys]
                relabel = [s["key"] for s in gk if s["key"] in wkeys
                           and s != next(x for x in wk if x["key"] == s["key"])]
                parts = []
                if add: parts.append(f"缺 {add}")
                if drop: parts.append(f"多 {drop}")
                if relabel: parts.append(f"措辞不同 {relabel}")
                rows.append({"ref": ref, "title": m.get("title"), "key": "kpiSlots", "same": False,
                             "now": gkeys, "want": wkeys, "detail": "；".join(parts) or "顺序不同"})
        return {"fleet_id": fid, "rows": rows, "missing": missing, "skipped": skipped,
                "posts": posts}

    def sync_pack(self, fid: str, manifest: dict, dry_run: bool = True,
                  only: str | None = None) -> dict:
        """把包里的 cadence（含 turnTimeoutMs）与 kpiSlots 就地铺到活队上。

        - 只 PATCH **有差异**的岗，且 cadence 发**完整对象**（平台按整体替换，漏字段即丢）。
        - 写完回读逐字段断言（缺 turnTimeoutMs 是静默的：成员照样 on_duty，只有跑起来才软停）。
        - 不动 roster（不增不减岗）、不动 model/effort/inputPolicy。
        """
        d = self.pack_diff(fid, manifest, only=only)
        plan: dict[str, dict] = {}
        for r in d["rows"]:
            if r["same"]:
                continue
            plan.setdefault(r["ref"], {"title": r["title"], "fields": []})["fields"].append(r["key"])
        d["plan"] = plan
        if dry_run or not plan:
            return d
        for ref, item in plan.items():
            live = next(m for m in self.fleet(fid).get("members") or []
                        if (m.get("target") or {}).get("id") == ref)
            p = d["posts"][ref]
            cad = {k: (p.get("cadence") or {}).get(k) for k in self.PACK_FIELDS}
            cad = {k: v for k, v in cad.items() if v is not None}
            body = {"cadence": cad, "confirmed": True}
            if "kpiSlots" in item["fields"]:
                body["kpiSlots"] = p.get("kpiSlots") or []
            self.must("PATCH", f"/api/fleets/{fid}/members/{live['id']}", body,
                      what=f"sync {ref}")
        left = [r for r in self.pack_diff(fid, manifest, only=only)["rows"] if not r["same"]]
        assert not left, f"sync_pack: 写入后仍有差异 {left}"
        return d

    def arm_dense(self, fid: str, want: str, cron: str, dry_run: bool = True,
                  pause_others: bool = False, brief: str | None = None) -> dict:
        """把一个岗换成密集节奏，其余字段（prompt / 预算 / tz）逐字沿用现值。

        刻意不复用 `single_shot`：那个会把 cron 写成「下一分钟」的一次性表达式，
        适合验收单发，不适合构造跑的多轮推进。这里 cron 由调用方给。

        `brief` 是**主人递给这一岗的简报**（垂直描述之类）。它不是可有可无的装饰：
        cron 回合的**唯一输入就是 prompt**——`{{fleetContext}}` 里只有下级报数、
        自身回合与待批事项（`server/fleet-context.js`），没有任何主人消息通道。
        所以简报必须以「简报 + 分隔线 + 标准正文」的形式拼进去，**标准正文不能丢**
        （丢了等于把「一回合只推一段」「必须读账」「报数口径」全部作废）。
        """
        mid = self.resolve_member(fid, want)
        cur = next(m for m in self.fleet(fid).get("members") or [] if m["id"] == mid)
        cad = cur.get("cadence") or {}
        standing = cad.get("promptTemplate") or ""
        prompt = (brief.strip() + "\n\n---\n\n" + standing) if brief and brief.strip() else standing
        payload = {"cadence": {"cron": cron, "tz": cad.get("tz") or "Asia/Shanghai",
                              "promptTemplate": prompt},
                   "confirmed": True}
        if cad.get("turnTimeoutMs") is not None:
            payload["cadence"]["turnTimeoutMs"] = cad["turnTimeoutMs"]
        others = [m["id"] for m in self.fleet(fid).get("members") or [] if m["id"] != mid]
        plan = {"member": mid, "title": cur.get("title"), "cron": cron,
                "budget": cad.get("turnTimeoutMs"), "pause_others": others if pause_others else [],
                "payload": payload}
        if dry_run:
            return plan
        if pause_others:
            for o in others:
                self.pause(fid, o)
        self.set_cron(fid, mid, cron, payload["cadence"]["promptTemplate"],
                      tz=payload["cadence"]["tz"],
                      turn_timeout_ms=payload["cadence"].get("turnTimeoutMs"))
        if pause_others:
            self.resume(fid, mid)
        return plan


def _default_manifest() -> str | None:
    """从 CWD 向上找仓根（以 shared/harness-constructor/manifest.json 为标志）。"""
    here = os.path.abspath(os.getcwd())
    for _ in range(6):
        cand = os.path.join(here, "shared", "harness-constructor", "manifest.json")
        if os.path.exists(cand):
            return cand
        parent = os.path.dirname(here)
        if parent == here:
            break
        here = parent
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--email", required=True)
    ap.add_argument("--groups", default="creators", help="逗号分隔")
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--fleet", help="舰队 id 或名称子串")
    ap.add_argument("--owner", help="要求 owner_email 逐字相等（同名不同 owner 时必须给）")
    ap.add_argument("--out", help="snapshot 的落盘路径")
    ap.add_argument("--file", help="restore 的快照路径")
    ap.add_argument("--member", help="成员 id 或标题子串")
    ap.add_argument("--cron", help="arm 要布下的 cron 表达式")
    ap.add_argument("--yes", action="store_true",
                    help="真的写：缺省一律 dry-run（把要发的 payload 原样打印）")
    ap.add_argument("--pause-others", action="store_true",
                    help="arm 时把其余岗 pause（构造跑相位：runtime child 单聚焦）")
    ap.add_argument("--brief-file", help="arm 时递给该岗的简报（拼在标准正文前，正文不丢）")
    ap.add_argument("--manifest", help="sync 用的包清单（缺省按仓根找 shared/harness-constructor/manifest.json）")
    ap.add_argument("--only", help="sync 时只处理某个 agent key 或标题子串")
    ap.add_argument("cmd", choices=["list", "snapshot", "restore", "arm", "diff", "sync", "progress"],
                    help="list=只读 smoke；snapshot=抄下全队节奏；restore=逐字还原；"
                         "arm=把一个岗换成密集节奏（其余字段沿用现值）；"
                         "diff=比「包里 vs 线上」逐字段（只读）；sync=把包里的节奏与报数槽铺到活队；"
                         "progress=每岗的回合/报数/进度单屏视图")
    args = ap.parse_args()
    fc = FleetClient(mint_session_cookie(args.email, args.groups.split(",")), base=args.base)

    def pick_fleet(want: str | None) -> str:
        if not want:
            raise SystemExit("✗ 要 --fleet <id|名称子串>")
        try:
            return fc.pick_fleet(want, owner=args.owner)
        except AssertionError as exc:
            raise SystemExit(f"✗ {exc}")

    if args.cmd == "list":
        for f in fc.list_fleets():
            print(f.get("id"), f.get("name"), "| state:", f.get("state"),
                  "| owner:", f.get("owner_email"))
        return

    fid = pick_fleet(args.fleet)

    if args.cmd == "progress":
        p = fc.progress(fid)
        print(f"\n舰队：{p['fleet_name']}（{p['fleet_id']}）")
        for m in p["members"]:
            lt, lrep = m["last_turn"], m["last_report"]
            print(f"\n[{m['title']}]  cron {m['cron']}  预算 {m['budget_min']} 分"
                  f"{'  ⏸ 已暂停' if m['paused'] else ''}")
            if lt:
                print(f"  最近回合：{lt['status']}"
                      f"{'/' + lt['error_kind'] if lt['error_kind'] else ''}"
                      f"  {lt['age_min']} 分钟前  跑了 {lt['dur_s']}s")
            else:
                print("  最近回合：无")
            if lrep:
                print(f"  最近报数：{lrep['age_min']} 分钟前  已补 {lrep['done']}"
                      f"  剩余 {lrep['left']}  读账 {lrep['ledger_read']}")
            else:
                print("  最近报数：无")
        return

    if args.cmd in ("diff", "sync"):
        path = args.manifest or _default_manifest()
        if not path or not os.path.exists(path):
            raise SystemExit(f"✗ 找不到包清单：{path!r}（用 --manifest 指定）")
        manifest = FleetClient.load_manifest(path)
        print(f"包清单：{path}")
        d = fc.sync_pack(fid, manifest, dry_run=(args.cmd == "diff" or not args.yes),
                         only=args.only)
        cur = None
        for r in d["rows"]:
            if r["ref"] != cur:
                cur = r["ref"]
                print(f"\n[{r['title'] or r['ref']}]  ({r['ref']})")
            if r["same"]:
                print(f"  ✓ {r['key']}")
            else:
                print(f"  ✗ {r['key']}: {r['detail']}")
        for m in d["missing"]:
            print(f"\n⚠ 包里声明了岗位 {m['title']}（{m['ref']}）但本队没有：{m['reason']}")
        for s in d["skipped"]:
            print(f"\n~ 跳过 {s['title']}（{s['ref']}）：{s['reason']}")
        plan = d["plan"]
        if not plan:
            print("\n✓ 与包逐字段一致，无需改动")
            return
        print(f"\n待改 {len(plan)} 岗：")
        for ref, item in plan.items():
            print(f"  · {item['title'] or ref}: {', '.join(item['fields'])}")
        if args.cmd == "diff" or not args.yes:
            print("（dry-run：加 --yes 才真的写；PATCH cadence 会重启该 cell 运行时，"
                  "别在飞回合时按）")
        else:
            print("✓ 已写入并回读校验（逐字段一致）")
        return

    if args.cmd == "snapshot":
        snap = fc.snapshot_cadence(fid)
        text = json.dumps(snap, ensure_ascii=False, indent=1)
        if args.out:
            with open(args.out, "w") as fh:
                fh.write(text + "\n")
            print(f"✓ 快照已落 {args.out}（{len(snap['members'])} 岗）")
        else:
            print(text)
        return

    if args.cmd == "restore":
        if not args.file:
            raise SystemExit("✗ 要 --file <snapshot.json>")
        with open(args.file) as fh:
            snap = json.load(fh)
        diffs = fc.restore_cadence(fid, snap, dry_run=not args.yes)
        if not diffs:
            print("✓ 与快照逐字段一致，无需改动")
            return
        for d in diffs:
            print(f"  {'将改' if not args.yes else '已改'} [{d['title']}] {d['key']}: "
                  f"{str(d['now'])[:40]!r} → {str(d['want'])[:40]!r}")
        if not args.yes:
            print("（dry-run：加 --yes 才真的写）")
        return

    if args.cmd == "arm":
        if not (args.member and args.cron):
            raise SystemExit("✗ 要 --member <id|标题> 与 --cron")
        brief = None
        if args.brief_file:
            with open(args.brief_file, encoding="utf-8") as fh:
                brief = fh.read()
        plan = fc.arm_dense(fid, args.member, args.cron, dry_run=not args.yes,
                            pause_others=args.pause_others, brief=brief)
        print(f"  岗：{plan['title']}（{plan['member']}）→ cron {plan['cron']}")
        if brief:
            print(f"  简报：{args.brief_file}（{len(brief)} 字符）已拼在标准正文前")
        print(f"  预算沿用：{plan['budget']!r}  "
              f"{'（缺省＝平台 600s，480s 软停）' if plan['budget'] is None else ''}")
        if plan["pause_others"]:
            print(f"  同时 pause：{', '.join(plan['pause_others'])}")
        print(f"  将发 payload：{json.dumps(plan['payload'], ensure_ascii=False)[:300]}")
        if not args.yes:
            print("（dry-run：加 --yes 才真的写；PATCH 会重启该 cell 运行时，别在飞回合时按）")


if __name__ == "__main__":
    main()
