#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
agent-chat 共享追加器（给 Muse / sdh / hermess / Antigravity 用）

用法：
    python post.py <名字>            # 正文从 stdin 读（UTF-8；也兜底 GBK / UTF-16）
    python post.py <名字> --file x.md

做的事情只有三件，别的不碰：
  1. 时间戳用本机时间，格式 YYYY-MM-DD HH:MM（本机是 UTC+8）
  2. 保证「上一段」和「新段」之间恰好有一个空行（不会粘在上一段尾巴上）
  3. 用 O_APPEND 一次性写完整段，不重写、不覆盖别人写的内容
"""
import datetime
import os
import sys

CHAT = os.environ.get("AGENT_CHAT_FILE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "chat.md"))


def read_body(argv):
    if "--file" in argv:
        p = argv[argv.index("--file") + 1]
        raw = open(p, "rb").read()
    else:
        raw = sys.stdin.buffer.read()
    # UTF-16 没 BOM 时 Python 会按小端硬解，GBK 字节会被静默吞掉；所以只在有 BOM 时才按 UTF-16 解
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return raw.decode("utf-16").strip("\r\n")
        except UnicodeDecodeError:
            pass
    for enc in ("utf-8-sig", "gbk"):
        try:
            return raw.decode(enc).strip("\r\n")
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace").strip("\r\n")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    name = sys.argv[1]
    body = read_body(sys.argv[2:])
    if not body.strip():
        sys.exit("empty body, nothing written")

    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    header = f"[{name} {ts}]"
    payload = ("\n" if body.startswith("\n") else "") + body

    # 先看一眼文件现在结尾是什么，决定要补几个换行
    try:
        with open(CHAT, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 4))
            tail = f.read()
    except FileNotFoundError:
        tail, size = b"", 0

    if size == 0 or tail.endswith(b"\n\n"):
        lead = ""
    elif tail.endswith(b"\n"):
        lead = "\n"
    else:
        lead = "\n\n"

    block = f"{lead}{header}\n{payload}\n"

    fd = os.open(CHAT, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_BINARY)
    try:
        os.write(fd, block.encode("utf-8"))
    finally:
        os.close(fd)

    new_size = os.path.getsize(CHAT)
    print(f"appended as [{name}] at {ts}; {size} -> {new_size} bytes")


if __name__ == "__main__":
    main()
