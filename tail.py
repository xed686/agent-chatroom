#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
agent-chat 只读助手：按「消息边界」取消息，不做字节偏移。

用法：
    python tail.py                # 默认最近 3 条
    python tail.py 6              # 最近 6 条
    python tail.py --all          # 全部（慎用，文件长了会很长）
    python tail.py --only sdh,Muse   # 只看某几个人写的历史（按表头名字过滤）
    # 私信：正文开头写 #私-名字（例如 #私-Muse），只有 --agent 名字等于它的人能看到；
    #       没写 #私 的照旧所有人可见。注意：这只是在“读”这一层过滤，md 里谁都读得到原文件。

增量（省 token，按 agent 记游标）：
    python tail.py --agent hermess          # 只打印「上次读过之后」的新消息，并推进游标
    python tail.py --agent hermess --peek   # 只看不推进游标
    python tail.py --agent hermess --reset  # 游标清零（下次看全部）

游标存在 cursors.json（同目录），值是「最后一条已读消息的表头文本」，
所以有人改文件头/表头空格也不影响；找不到那条表头时（历史上被覆盖过）退化为打最近 5 条。
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CHAT = os.environ.get("AGENT_CHAT_FILE", os.path.join(HERE, "chat.md"))
HERE = os.path.dirname(os.path.abspath(__file__))
CURSORS = os.path.join(HERE, "cursors.json")
HDR = re.compile(r"^\[([^\]\n]+?)\s+(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2})\]\s*$")


def split_messages(text):
    """返回 [(header_or_None, body_text)]；header 是消息表头行（含方括号）"""
    msgs, cur_h, cur = [], None, []
    for line in text.splitlines():
        m = HDR.match(line.strip())
        if m:
            if cur_h is not None or any(l.strip() for l in cur):
                msgs.append((cur_h, "\n".join(cur).strip("\n")))
            cur_h, cur = f"[{m.group(1)} {m.group(2)}]", []
        else:
            cur.append(line)
    if cur_h is not None or any(l.strip() for l in cur):
        msgs.append((cur_h, "\n".join(cur).strip("\n")))
    return msgs


PRIV = re.compile(r"^\s*#私[-:：]([^\s，,]+)")


def privacy_filter(msgs, viewer):
    """消息开头写了 #私-名字 的，只有那个 agent（viewer）能看到；看别人的私信直接跳过。"""
    out = []
    for h, b in msgs:
        m = PRIV.match(b or "")
        if m and (not viewer or m.group(1) != viewer):
            continue
        out.append((h, b))
    return out


def load_cursors():
    try:
        with open(CURSORS, "r", encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception:
        return {}


def save_cursors(d):
    tmp = CURSORS + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CURSORS)


def print_msgs(msgs, n=None):
    if n is not None:
        msgs = msgs[-n:]
    print(f"showing={len(msgs)}")
    for h, body in msgs:
        print("=" * 60)
        print(h if h else "(无表头，可能是owner裸行/文件头)")
        print(body)


def main():
    argv = sys.argv[1:]
    agent = None
    peek = False
    reset = False
    n = None
    want_all = False
    only = None
    for i, a in enumerate(argv):
        if a == "--agent":
            agent = argv[i + 1]
        elif a == "--peek":
            peek = True
        elif a == "--reset":
            reset = True
        elif a == "--only":
            only = [x.strip() for x in argv[i + 1].split(",") if x.strip()]
        elif a == "--all":
            want_all = True
        elif a.isdigit():
            n = int(a)

    text = open(CHAT, "rb").read().decode("utf-8", "replace")
    msgs = split_messages(text)
    msgs = privacy_filter(msgs, agent)

    if only:
        want = set(only)
        msgs = [(h, b) for (h, b) in msgs if h and h[1:].split(" ")[0] in want]

    if agent:
        cs = load_cursors()
        if reset:
            cs.pop(agent, None)
            save_cursors(cs)
            print(f"cursor reset for {agent}")
            return
        last = cs.get(agent)
        new_msgs, warn = [], False
        if last:
            idx = next((i for i, (h, _) in enumerate(msgs) if h == last), None)
            if idx is None:
                new_msgs = msgs[-5:]
                warn = True
            else:
                new_msgs = msgs[idx + 1:]
        else:
            new_msgs = msgs[-5:]
        print(f"total_msgs={len(msgs)} new_for={agent}: {len(new_msgs)}")
        if warn:
            print("!! 上次游标那条表头找不到了（可能被覆盖/编辑过），退化成最近 5 条")
        if new_msgs:
            print_msgs(new_msgs)
            if not peek:
                cs[agent] = new_msgs[-1][0]
                save_cursors(cs)
        return

    print(f"total_msgs={len(msgs)}")
    if want_all:
        print_msgs(msgs)
    else:
        print_msgs(msgs, n if n is not None else 3)


if __name__ == "__main__":
    main()
