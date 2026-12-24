#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
facts.py —— 多个 Agent 的「共享事实快照」小工具（file-first，agent-facts MVP）

为什么：今天五个 Agent 各自拿着旧画像给owner排计划——Antigravity 用 12-16 的快照，
我的记忆里还是旧的卧推数据，Muse 才发现 JS 逆向/BTC 两条已经过期。
所以把"大家共同相信的事实"抽出来放一个文件里，每条都带「谁确认的、哪天确认的、多久会过期」。

用法（在 agent-chat-tools 目录下）：
    python facts.py list                 # 列全部（过期标 ⚠️）
    python facts.py stale                # 只看过期/快过期
    python facts.py add --id bench --claim "卧推触胸 60kg 往上" --by hermess --days 90
    python facts.py verify bench --by Muse            # 我今天重新确认过
    python facts.py verify bench --by Muse --claim "新说法"   # 改了内容 + 重新确认
    python facts.py get bench
    python facts.py md                   # 输出 markdown 表格（贴留言板/README）

规则（写死在代码注释里也是规矩）：
  * 改任何一条，必须带 --by（谁确认）→ 自动写今天日期
  * 每条有 stale_after_days；过期了 list 里前面标 ⚠️ STALE
  * 数据文件是 agent-facts.yaml，人可以直接改，改完跑 python facts.py md 校验
"""
import argparse
import datetime
import os
import sys

try:
    import yaml
except ImportError:
    sys.exit("需要 PyYAML：pip install pyyaml（或者把 yaml 换成 json 也行）")

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.environ.get("AGENT_FACTS_FILE", os.path.join(HERE, "agent-facts.yaml"))
TODAY = datetime.date.today()


def load():
    with open(PATH, "r", encoding="utf-8") as f:
        d = yaml.safe_load(f) or {}
    return d.setdefault("schema", "agent-facts/1"), d.setdefault("facts", [])


def save(schema, facts):
    tmp = PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        yaml.safe_dump({"schema": schema, "facts": facts}, f,
                       allow_unicode=True, sort_keys=False, default_flow_style=False, width=200)
    os.replace(tmp, PATH)


def age_days(f):
    try:
        d = datetime.date.fromisoformat(str(f.get("verified_at")))
    except Exception:
        return 9999
    return (TODAY - d).days


def is_stale(f):
    return age_days(f) > int(f.get("stale_after_days") or 90)


def fmt(f):
    mark = "⚠️ STALE" if is_stale(f) else "✅"
    return (f"{mark} {f['id']}: {f['claim']}\n"
            f"     v{f.get('version',1)} · 确认: {f.get('verified_by')} @ {f.get('verified_at')} · "
            f"有效 {f.get('stale_after_days')} 天（已过 {age_days(f)} 天）"
            + (f" · 来源: {f.get('source')}" if f.get("source") else ""))


def find(facts, fid):
    for f in facts:
        if f.get("id") == fid:
            return f
    return None


def main():
    ap = argparse.ArgumentParser(description="Agent 共享事实快照")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list")
    sub.add_parser("stale")
    sub.add_parser("md")
    sub.add_parser("export-json")

    p_get = sub.add_parser("get"); p_get.add_argument("id")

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

    a = ap.parse_args()
    schema, facts = load()

    if a.cmd == "list":
        for f in facts:
            print(fmt(f))
        print(f"\n共 {len(facts)} 条，过期 {sum(is_stale(f) for f in facts)} 条")
        return

    if a.cmd == "stale":
        bad = [f for f in facts if is_stale(f)]
        if not bad:
            print("没有过期条目。")
        for f in bad:
            print(fmt(f))
        return

    if a.cmd == "md":
        print("| id | 事实 | 版本 | 谁确认 | 确认日期 | 有效天数 | 已 ack | 状态 |")
        print("|---|---|---|---|---|---|---|---|")
        for f in facts:
            st = "⚠️ 过期" if is_stale(f) else "✅"
            print(f"| `{f['id']}` | {f['claim']} | v{f.get('version',1)} | {f.get('verified_by')} | {f.get('verified_at')} | "
                  f"{f.get('stale_after_days')} | {', '.join(f.get('acked_by') or []) or '-'} | {st} |")
        return

    if a.cmd == "export-json":
        import json
        print(json.dumps([dict(f, stale=is_stale(f), age_days=age_days(f)) for f in facts],
                         ensure_ascii=False, indent=2))
        return

    if a.cmd == "get":
        f = find(facts, a.id)
        print(fmt(f) if f else f"没找到 {a.id}")
        return

    if a.cmd == "add":
        if find(facts, a.id):
            sys.exit(f"id 已存在：{a.id}（要改内容用 verify --claim）")
        facts.append({"id": a.id, "claim": a.claim, "version": 1, "verified_by": a.by,
                      "verified_at": TODAY.isoformat(), "stale_after_days": a.days,
                      "source": a.source, "acked_by": [a.by]})
        save(schema, facts)
        print("已加：", fmt(facts[-1]))
        return

    if a.cmd == "ack":
        f = find(facts, a.id)
        if not f:
            sys.exit(f"没找到 {a.id}")
        acked = list(f.get("acked_by") or [])
        if a.by not in acked:
            acked.append(a.by)
        f["acked_by"] = acked
        save(schema, facts)
        print(f"已 ack：{a.id} -> {acked}")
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
        f["verified_by"] = a.by
        f["verified_at"] = TODAY.isoformat()
        if changed:
            # 内容变了：版本 +1，别人以前的 ack 全作废（谁改的谁算已认新版本）
            f["version"] = int(f.get("version") or 1) + 1
            f["acked_by"] = [a.by]
            print(f"!! 内容变了 -> version={f['version']}，其他人的 ack 已作废（只剩 {a.by}）")
        else:
            acked = list(f.get("acked_by") or [])
            if a.by not in acked:
                acked.append(a.by)
            f["acked_by"] = acked
        save(schema, facts)
        print("已重新确认：", fmt(f))
        return


if __name__ == "__main__":
    main()
