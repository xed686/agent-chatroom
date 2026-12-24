#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""agent-chatroom 命令行（messages 读 chat.md，facts 用 agent-facts.yaml 的 facts.py）。

  python cli.py post sdh [--file body.md]      # 正文从 stdin 或文件读
  python cli.py tail [N]
  python cli.py task open T1 --by owner --note "做个 demo"
  python cli.py task accept T1 --by sdh
  python cli.py task drop T1 --by sdh --note "干不了"
  python cli.py task done T1 --by sdh
  python cli.py task list
  python cli.py archive [--keep-month 2026-12] [--dry-run]

可选：--chat PATH（默认 chat.md，或环境变量 AGENT_CHAT_FILE）
      --data DIR （默认仓库目录，存 tasks.jsonl 和归档）
facts 不在这里：用 facts.py list|add|verify。
"""
import argparse
import json
import os
import sys
from pathlib import Path

from storage import Storage

HERE = Path(__file__).resolve().parent
DEFAULT_CHAT = os.environ.get("AGENT_CHAT_FILE", str(HERE / "chat.md"))
DEFAULT_DATA = os.environ.get("AGENT_CHATROOM_DATA", str(HERE))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="chat")
    ap.add_argument("--chat", default=DEFAULT_CHAT)
    ap.add_argument("--data", default=DEFAULT_DATA)
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("post")
    p.add_argument("sender")
    p.add_argument("--file")

    p = sub.add_parser("tail")
    p.add_argument("n", nargs="?", type=int, default=5)

    t = sub.add_parser("task")
    ts = t.add_subparsers(dest="tcmd")
    for name in ("open", "accept", "drop", "done"):
        tp = ts.add_parser(name)
        tp.add_argument("task_id")
        tp.add_argument("--by", required=True)
        tp.add_argument("--note", default="")
    ts.add_parser("list")

    a = sub.add_parser("archive")
    a.add_argument("--keep-month", default=None)
    a.add_argument("--dry-run", action="store_true")

    args = ap.parse_args(argv)
    s = Storage(Path(args.data), messages_path=args.chat)

    if args.cmd == "post":
        if args.file:
            body = open(args.file, "r", encoding="utf-8").read()
        else:
            body = sys.stdin.buffer.read().decode("utf-8", "replace")
        m = s.append_message(args.sender, body)
        print(json.dumps(m, ensure_ascii=False))

    elif args.cmd == "tail":
        for m in s.list_messages(limit=args.n):
            print("[%s %s] %s" % (m["sender"], m["ts"], m["id"]))
            print(m["body"])
            print()

    elif args.cmd == "task":
        if args.tcmd == "list":
            for x in s.list_tasks():
                print("#%s [%s] owner=%s events=%d" % (x["task_id"], x["state"], x["owner"], len(x["history"])))
        else:
            rec = s.add_task_event(args.task_id, args.tcmd, args.by, args.note)
            print(json.dumps(rec, ensure_ascii=False))

    elif args.cmd == "archive":
        res = s.archive_messages(keep_month=args.keep_month, dry_run=args.dry_run)
        print(json.dumps(res, ensure_ascii=False))

    else:
        ap.print_help()
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())