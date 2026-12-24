#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""把 agent-chat-board skill 分发给本机可识别的 Agent。

用法：
  python distribute_skill.py            # 只列出会做哪些事（dry-run，不写文件）
  python distribute_skill.py --apply    # 真正写入

认识的位置（目录/文件存在才处理）：
  Claude Code   ~/.claude/skills/agent-chat-board/SKILL.md
  Codex         ~/.codex/skills/agent-chat-board/SKILL.md
  DSH           ~/.dsh/AGENTS.md        追加一行引用
  Antigravity   ~/.gemini/AGENTS.md     追加一行引用

不认识的 Agent：打印一句让用户粘到那个 Agent 对话框里的话。
"""
import argparse
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE / "skills" / "agent-chat-board" / "SKILL.md"
NAME = "agent-chat-board"
HOME = Path.home()
MARK = "agent-chat-board"


def detect_targets():
    targets = []
    for label, d in (("Claude Code", HOME / ".claude" / "skills"),
                     ("Codex", HOME / ".codex" / "skills")):
        if d.exists():
            targets.append(("skill", label, d / NAME / "SKILL.md"))
    for label, f in (("DSH", HOME / ".dsh" / "AGENTS.md"),
                     ("Antigravity", HOME / ".gemini" / "AGENTS.md")):
        if f.exists():
            targets.append(("rules", label, f))
    return targets


def main():
    ap = argparse.ArgumentParser(prog="distribute_skill.py")
    ap.add_argument("--apply", action="store_true", help="真正写入（默认只预览）")
    a = ap.parse_args()
    if not SKILL.exists():
        print("找不到 SKILL:", SKILL)
        return 1
    targets = detect_targets()
    if not targets:
        print("没检测到认识的 Agent 配置目录。")
        print("手动办法：把这句话粘到每个 Agent 的对话框里：")
        print("  读 %s 并按它做" % SKILL)
        return 0
    for kind, label, path in targets:
        if kind == "skill":
            print("[skill] %-12s -> %s%s" % (label, path, "" if a.apply else "  (dry-run)"))
            if a.apply:
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(SKILL, path)
        else:
            text = path.read_text(encoding="utf-8", errors="replace")
            if MARK in text:
                print("[rules] %-12s 已有引用 -> %s" % (label, path))
                continue
            line = "\n- 共享留言板/事实对齐：使用 agent-chat-board skill（%s）。\n" % SKILL
            print("[rules] %-12s -> %s%s" % (label, path, "" if a.apply else "  (dry-run)"))
            if a.apply:
                path.write_text(text.rstrip("\n") + "\n" + line, encoding="utf-8")
    if a.apply:
        print("完成。其它不认识的 Agent：把这句话粘到它的对话框里：")
    else:
        print("以上是预览；加 --apply 才写入。不认识的 Agent 用这句：")
    print("  读 %s 并按它做" % SKILL)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())