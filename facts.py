#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
facts.py —— 多个 Agent 的「共享事实快照」小工具（file-first，agent-facts MVP+）

设计目标（保持极简、零数据库、零账号系统、零后台常驻）：
  1. 真相源只有 agent-facts.yaml；人可以直接打开看和改
  2. 文件锁（O_CREAT|O_EXCL）+ tmp/os.replace，防多 Agent 并发读-改-写丢更新
  3. ack 绑定 claim_hash（同时保留 acked_by 列表兼容旧工具）：
     即使有人绕过 CLI 直接手改 YAML 里的 claim，旧 ack 也会自动失效
  4. 支持 status: active | rejected | superseded + reason，保留被否决结论，防翻旧账
  5. inbox 派生视图（全量重算 + 文件头 facts_hash 校验，漏推自愈、删了可重建）

常用命令：
    python facts.py list
    python facts.py stale
    python facts.py add --id bench --claim "卧推触胸 60kg 往上" --by hermess --days 90
    python facts.py ack bench --by Muse
    python facts.py verify bench --by Muse --claim "新说法"
    python facts.py reject old-plan --by owner --reason "风险过高"
    python facts.py supersede old-plan --by owner --reason "改用新方案" --with new-plan
    python facts.py inbox --rebuild --agents Muse,sdh,hermess
    python facts.py inbox --agent sdh --check
"""
import argparse
import contextlib
import datetime
import hashlib
import json
import os
import sys
import time

try:
    import yaml
except ImportError:
    sys.exit("需要 PyYAML：pip install pyyaml")

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.environ.get("AGENT_FACTS_FILE", os.path.join(HERE, "agent-facts.yaml"))
TODAY = datetime.date.today()
VALID_STATUSES = ("active", "rejected", "superseded")


def _lock_path():
    # 锁文件与真相源放在同一目录，保证文件系统级原子创建
    return PATH + ".lock"


def _inbox_dir():
    # 允许测试或部署通过环境变量重定向派生收件箱目录
    return os.environ.get("AGENT_INBOX_DIR") or os.path.join(os.path.dirname(os.path.abspath(PATH)), "inbox")


@contextlib.contextmanager
def file_lock(timeout=5.0, stale_seconds=30.0):
    """跨平台原子文件锁（Windows/Linux 通用，使用 O_CREAT | O_EXCL）。"""
    lp = _lock_path()
    # 先确保父目录存在，避免临时目录或自定义路径报错
    os.makedirs(os.path.dirname(os.path.abspath(lp)), exist_ok=True)
    deadline = time.monotonic() + timeout
    fd = None
    while True:
        try:
            # os.O_EXCL 保证只有一个进程能成功创建锁文件
            fd = os.open(lp, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            # 写入当前进程号和时间戳，方便排查卡住的锁
            os.write(fd, f"{os.getpid()} {time.time():.3f}\n".encode("utf-8"))
            break
        except FileExistsError:
            # 若锁文件已存在很久，大概率是持有进程异常退出，按过期锁清理
            try:
                age = time.time() - os.path.getmtime(lp)
                if age > stale_seconds:
                    os.unlink(lp)
                    continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                raise TimeoutError(f"获取 facts 锁超时：{lp}")
            time.sleep(0.05)
    try:
        yield
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            os.unlink(lp)
        except OSError:
            pass


def claim_hash(claim):
    """对 claim 做规范化哈希，用来校验 ack 是否仍对应当前文字内容。"""
    norm = str(claim if claim is not None else "").strip()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:12]


def facts_hash(facts):
    """对整个 facts 列表做规范化哈希，写在 inbox 文件头用于自愈检测。"""
    payload = json.dumps(facts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def get_status(f):
    """旧条目没有 status 字段时默认视为 active。"""
    st = str(f.get("status") or "active").strip().lower()
    return st if st in VALID_STATUSES else "active"


def set_ack(f, agent):
    """记录某个 agent 对当前 claim 内容的 ack（同时维护 acked_by 与 ack_hashes）。"""
    h = claim_hash(f.get("claim"))
    ack_hashes = dict(f.get("ack_hashes") or {})
    ack_hashes[agent] = h
    f["ack_hashes"] = ack_hashes

    # 兼容旧脚本：同步维护 acked_by 列表（只保留仍有效的人）
    acked = list(f.get("acked_by") or [])
    if agent not in acked:
        acked.append(agent)
    f["acked_by"] = [a for a in acked if ack_hashes.get(a, h) == h]


def reset_acks_to(f, agent):
    """当内容实质变化时，清空旧 ack，只保留本次修改者对新版本的 ack。"""
    h = claim_hash(f.get("claim"))
    f["acked_by"] = [agent]
    f["ack_hashes"] = {agent: h}


def effective_acked_by(f):
    """返回当前真正有效的 ack 名单；若手改了 YAML 的 claim，旧 hash 会自动失效。"""
    cur_h = claim_hash(f.get("claim"))
    ack_hashes = f.get("ack_hashes")
    acked = list(f.get("acked_by") or [])

    if isinstance(ack_hashes, dict):
        # 只认与当前 claim_hash 一致的 ack
        return [a for a, h in ack_hashes.items() if h == cur_h]
    # 兼容尚未写入 ack_hashes 的历史旧条目
    return acked


def is_valid_ack(f, agent):
    """判断指定 agent 是否已对当前内容完成有效 ack。"""
    return agent in effective_acked_by(f)


def load():
    """读取真相源 agent-facts.yaml；返回 (schema, facts)。"""
    with open(PATH, "r", encoding="utf-8") as f:
        d = yaml.safe_load(f) or {}
    return d.setdefault("schema", "agent-facts/1"), d.setdefault("facts", [])


def save(schema, facts):
    """原子落盘（带 PID 的临时文件 + os.replace，避免文件写一半撕裂）。"""
    parent = os.path.dirname(os.path.abspath(PATH))
    os.makedirs(parent, exist_ok=True)
    tmp = f"{PATH}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        yaml.safe_dump(
            {"schema": schema, "facts": facts},
            f,
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
            width=200,
        )
    os.replace(tmp, PATH)


def age_days(f):
    """计算某条 fact 距离上次确认已经过了多少天。"""
    try:
        d = datetime.date.fromisoformat(str(f.get("verified_at")))
    except Exception:
        return 9999
    return (TODAY - d).days


def is_stale(f):
    """只有 active 状态才判断 STALE；已否决/已替代条目不再报过期警告。"""
    if get_status(f) != "active":
        return False
    return age_days(f) > int(f.get("stale_after_days") or 90)


def fmt(f):
    """格式化单条 fact 输出，清晰区分 active / STALE / rejected / superseded。"""
    st = get_status(f)
    if st == "rejected":
        mark = "❌ REJECTED"
    elif st == "superseded":
        mark = "↪️ SUPERSEDED"
    elif is_stale(f):
        mark = "⚠️ STALE"
    else:
        mark = "✅"

    eff_ack = effective_acked_by(f)
    raw_ack = list(f.get("acked_by") or [])
    # 若手改 YAML 导致部分或全部 ack 失效，在输出里明确提示
    ack_note = f" · 已ack: {', '.join(eff_ack) or '-'}"
    if isinstance(f.get("ack_hashes"), dict) and len(eff_ack) < len(raw_ack):
        ack_note += "（⚠️ 有旧 ack 因内容变动已失效）"

    extra = ""
    if f.get("reason"):
        extra += f" · 原因: {f.get('reason')}"
    if f.get("superseded_by"):
        extra += f" · 替代为: {f.get('superseded_by')}"
    if f.get("source"):
        extra += f" · 来源: {f.get('source')}"

    return (
        f"{mark} {f['id']}: {f['claim']}\n"
        f"     v{f.get('version', 1)} · 确认: {f.get('verified_by')} @ {f.get('verified_at')} · "
        f"有效 {f.get('stale_after_days')} 天（已过 {age_days(f)} 天）{ack_note}{extra}"
    )


def find(facts, fid):
    for f in facts:
        if f.get("id") == fid:
            return f
    return None


def discover_agents(facts, explicit_agents=None):
    """确定要重建收件箱的 agent 名单（显式参数 > agents.yaml + facts 里出现过的名字）。"""
    names = []

    def add_name(x):
        s = str(x).strip()
        if s and s not in names:
            names.append(s)

    if explicit_agents:
        for x in explicit_agents:
            add_name(x)
        return names

    # 尝试从同目录的 agents.yaml 读取成员列表
    agents_file = os.path.join(os.path.dirname(os.path.abspath(PATH)), "agents.yaml")
    if os.path.isfile(agents_file):
        try:
            with open(agents_file, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
            for k in (data.get("agents") or {}).keys():
                add_name(k)
        except Exception:
            pass

    # 同时并入现有 facts 里出现过的确认者与 ack 者，避免遗漏
    for f in facts:
        for a in f.get("acked_by") or []:
            add_name(a)
        if isinstance(f.get("ack_hashes"), dict):
            for a in f["ack_hashes"].keys():
                add_name(a)
        if f.get("verified_by"):
            add_name(f["verified_by"])
    return names


def _safe_filename(name):
    """过滤路径分隔符，避免 agent 名字里含奇怪字符导致路径穿越。"""
    return "".join(ch if ch.isalnum() or ch in ("-", "_", ".") else "_" for ch in name)


def _render_inbox_md(agent, facts, fhash):
    """生成单个 agent 的待对齐收件箱 Markdown（纯粹是总表的派生视图）。"""
    pending = []
    closed = []
    for f in facts:
        st = get_status(f)
        if st == "active":
            if (not is_valid_ack(f, agent)) or is_stale(f):
                pending.append(f)
        else:
            # 已否决 / 已替代条目放到下方备忘栏，避免上下文压缩后重提
            closed.append(f)

    lines = [
        f"<!-- facts_hash: {fhash} -->",
        f"# {agent} 待对齐收件箱（派生视图，勿手改）",
        "",
        f"> 由 `facts.py` 从真相源全量重算；删了可随时重建。",
        f"> 当前 `facts_hash`: `{fhash}` · 待处理: **{len(pending)}** 条",
        "",
    ]

    if not pending:
        lines.append("当前没有待 ack 或过期的 active fact。")
    else:
        lines.append("## 待对齐 / 待复核")
        lines.append("")
        for f in pending:
            tags = []
            if not is_valid_ack(f, agent):
                tags.append("待 ack / 内容已变")
            if is_stale(f):
                tags.append("STALE 需复核")
            ch = claim_hash(f.get("claim"))
            lines.append(
                f"- [ ] `{f['id']}` (v{f.get('version', 1)}, hash `{ch}`, {' / '.join(tags)}): {f['claim']}"
            )
            lines.append(f"  - 确认命令：`python facts.py ack {f['id']} --by {agent}`")

    if closed:
        lines.extend(["", "## 已否决 / 已替代（请勿重提）", ""])
        for f in closed:
            st = get_status(f).upper()
            reason = f.get("reason") or "无"
            extra = f" → `{f['superseded_by']}`" if f.get("superseded_by") else ""
            lines.append(f"- **{st}** `{f['id']}`{extra}: {f['claim']}（原因：{reason}）")

    lines.append("")
    return "\n".join(lines)


def read_inbox_hash(path):
    """读取收件箱文件头记录的 facts_hash；文件不存在或损坏则返回 None。"""
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            first = f.readline().strip()
        if first.startswith("<!-- facts_hash:") and first.endswith("-->"):
            return first[len("<!-- facts_hash:"):-3].strip()
    except OSError:
        return None
    return None


def rebuild_inboxes(facts, agents=None):
    """全量重算所有（或指定）agent 的收件箱 Markdown，原子替换写盘。"""
    idir = _inbox_dir()
    os.makedirs(idir, exist_ok=True)
    fhash = facts_hash(facts)
    targets = discover_agents(facts, explicit_agents=agents)
    written = []
    for agent in targets:
        out = os.path.join(idir, f"{_safe_filename(agent)}.md")
        tmp = f"{out}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(_render_inbox_md(agent, facts, fhash))
        os.replace(tmp, out)
        written.append(out)
    return fhash, targets, written


def _maybe_rebuild_after_write(facts):
    """每次写入总表后顺手全量重算收件箱（保证漏推自愈）。"""
    rebuild_inboxes(facts)


def _split_agents_arg(val):
    if not val:
        return None
    return [x.strip() for x in val.split(",") if x.strip()]


def main():
    ap = argparse.ArgumentParser(description="Agent 共享事实快照")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list")
    sub.add_parser("stale")
    sub.add_parser("md")
    sub.add_parser("export-json")

    p_get = sub.add_parser("get")
    p_get.add_argument("id")

    p_add = sub.add_parser("add")
    p_add.add_argument("--id", required=True)
    p_add.add_argument("--claim", required=True)
    p_add.add_argument("--by", required=True)
    p_add.add_argument("--days", type=int, default=90)
    p_add.add_argument("--source", default="")

    p_ack = sub.add_parser("ack")
    p_ack.add_argument("id")
    p_ack.add_argument("--by", required=True)

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("id")
    p_ver.add_argument("--by", required=True)
    p_ver.add_argument("--claim", default=None)
    p_ver.add_argument("--days", type=int, default=None)
    p_ver.add_argument("--source", default=None)

    p_rej = sub.add_parser("reject")
    p_rej.add_argument("id")
    p_rej.add_argument("--by", required=True)
    p_rej.add_argument("--reason", required=True)

    p_sup = sub.add_parser("supersede")
    p_sup.add_argument("id")
    p_sup.add_argument("--by", required=True)
    p_sup.add_argument("--reason", required=True)
    p_sup.add_argument("--with", dest="superseded_by", default="")

    p_inb = sub.add_parser("inbox")
    p_inb.add_argument("--agent", default=None, help="只查看或自检某个 agent 的收件箱")
    p_inb.add_argument("--agents", default=None, help="逗号分隔的 agent 名单")
    p_inb.add_argument("--rebuild", action="store_true", help="强制全量重算所有收件箱")
    p_inb.add_argument("--check", action="store_true", help="校验 facts_hash，不一致自动重建")

    a = ap.parse_args()

    # 只读类命令无需加写锁
    if a.cmd in ("list", "stale", "md", "export-json", "get"):
        _schema, facts = load()
        if a.cmd == "list":
            for f in facts:
                print(fmt(f))
            stale_n = sum(is_stale(f) for f in facts)
            closed_n = sum(get_status(f) != "active" for f in facts)
            print(f"\n共 {len(facts)} 条，过期 {stale_n} 条，已否决/替代 {closed_n} 条")
            return

        if a.cmd == "stale":
            bad = [f for f in facts if is_stale(f)]
            if not bad:
                print("没有过期条目。")
            for f in bad:
                print(fmt(f))
            return

        if a.cmd == "md":
            print("| id | 事实 | 版本 | 谁确认 | 确认日期 | 有效天数 | 已 ack（有效） | 状态 |")
            print("|---|---|---|---|---|---|---|---|")
            for f in facts:
                st = get_status(f)
                if st == "rejected":
                    st_lbl = "❌ 已否决"
                elif st == "superseded":
                    st_lbl = "↪️ 已替代"
                elif is_stale(f):
                    st_lbl = "⚠️ 过期"
                else:
                    st_lbl = "✅"
                eff = ", ".join(effective_acked_by(f)) or "-"
                print(
                    f"| `{f['id']}` | {f['claim']} | v{f.get('version', 1)} | {f.get('verified_by')} | "
                    f"{f.get('verified_at')} | {f.get('stale_after_days')} | {eff} | {st_lbl} |"
                )
            return

        if a.cmd == "export-json":
            print(
                json.dumps(
                    [
                        dict(
                            f,
                            status=get_status(f),
                            claim_hash=claim_hash(f.get("claim")),
                            effective_acked_by=effective_acked_by(f),
                            stale=is_stale(f),
                            age_days=age_days(f),
                        )
                        for f in facts
                    ],
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return

        if a.cmd == "get":
            f = find(facts, a.id)
            print(fmt(f) if f else f"没找到 {a.id}")
            return

    if a.cmd == "inbox":
        explicit = _split_agents_arg(a.agents)
        with file_lock():
            _schema, facts = load()
            cur_hash = facts_hash(facts)
            if a.rebuild or not os.path.isdir(_inbox_dir()):
                fhash, targets, _written = rebuild_inboxes(facts, agents=explicit)
                print(f"已全量重算 {len(targets)} 份收件箱（facts_hash={fhash}）：{', '.join(targets) or '-'}")
            elif a.check:
                targets = discover_agents(facts, explicit_agents=[a.agent] if a.agent else explicit)
                rebuilt = False
                for t in targets:
                    p = os.path.join(_inbox_dir(), f"{_safe_filename(t)}.md")
                    if read_inbox_hash(p) != cur_hash:
                        rebuild_inboxes(facts, agents=explicit or ([a.agent] if a.agent else None))
                        rebuilt = True
                        break
                print(f"校验完成：{'发现过期 hash，已自动重建' if rebuilt else 'hash 一致'}（{cur_hash}）")
            if a.agent:
                p = os.path.join(_inbox_dir(), f"{_safe_filename(a.agent)}.md")
                if not os.path.isfile(p) or read_inbox_hash(p) != cur_hash:
                    rebuild_inboxes(facts, agents=[a.agent])
                with open(p, "r", encoding="utf-8") as f:
                    print(f.read(), end="")
            return

    # 写类命令统一持有文件锁，杜绝多进程并发读-改-写丢更新
    with file_lock():
        schema, facts = load()

        if a.cmd == "add":
            if find(facts, a.id):
                sys.exit(f"id 已存在：{a.id}（要改内容用 verify --claim）")
            fact = {
                "id": a.id,
                "claim": a.claim,
                "status": "active",
                "version": 1,
                "verified_by": a.by,
                "verified_at": TODAY.isoformat(),
                "stale_after_days": a.days,
                "source": a.source,
            }
            set_ack(fact, a.by)
            facts.append(fact)
            save(schema, facts)
            _maybe_rebuild_after_write(facts)
            print("已加：", fmt(facts[-1]))
            return

        if a.cmd == "ack":
            f = find(facts, a.id)
            if not f:
                sys.exit(f"没找到 {a.id}")
            set_ack(f, a.by)
            save(schema, facts)
            _maybe_rebuild_after_write(facts)
            print(f"已 ack：{a.id}（hash={claim_hash(f.get('claim'))}）-> {effective_acked_by(f)}")
            return

        if a.cmd == "verify":
            f = find(facts, a.id)
            if not f:
                sys.exit(f"没找到 {a.id}")
            changed = False
            if a.claim is not None and a.claim != f.get("claim"):
                f["claim"] = a.claim
                changed = True
            if a.days is not None and a.days != f.get("stale_after_days"):
                f["stale_after_days"] = a.days
                changed = True
            if a.source is not None and a.source != f.get("source"):
                f["source"] = a.source
                changed = True
            if get_status(f) != "active":
                f["status"] = "active"
                f.pop("reason", None)
                f.pop("superseded_by", None)
                changed = True
            f["verified_by"] = a.by
            f["verified_at"] = TODAY.isoformat()
            if changed:
                # 内容变了：版本 +1，旧 ack 全作废，只保留本次修改者
                f["version"] = int(f.get("version") or 1) + 1
                reset_acks_to(f, a.by)
                print(f"!! 内容变了 -> version={f['version']}，其他人的 ack 已作废（只剩 {a.by}）")
            else:
                set_ack(f, a.by)
            save(schema, facts)
            _maybe_rebuild_after_write(facts)
            print("已重新确认：", fmt(f))
            return

        if a.cmd in ("reject", "supersede"):
            f = find(facts, a.id)
            if not f:
                sys.exit(f"没找到 {a.id}")
            f["status"] = "rejected" if a.cmd == "reject" else "superseded"
            f["reason"] = a.reason
            if a.cmd == "supersede" and a.superseded_by:
                f["superseded_by"] = a.superseded_by
            f["verified_by"] = a.by
            f["verified_at"] = TODAY.isoformat()
            f["version"] = int(f.get("version") or 1) + 1
            reset_acks_to(f, a.by)
            save(schema, facts)
            _maybe_rebuild_after_write(facts)
            print(f"已标记 {f['status']}：", fmt(f))
            return


if __name__ == "__main__":
    main()
