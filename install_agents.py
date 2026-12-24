#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
install_agents.py —— 把 agent-chat-board 的 SKILL 装到本机能检测到的各个 Agent 里。

默认只 **dry-run**（只打印要动哪些文件）；加 --apply 才真写，写之前先备份。

支持（检测到才处理）：
  Hermes       $HERMES_HOME/skills/…         （没有 HERMES_HOME 时试 ~/.hermes）
  Claude Code  ~/.claude/skills/<name>/SKILL.md  + ~/.claude/CLAUDE.md 里加一段指针
  Codex        ~/.codex/AGENTS.md            （加一段指针）
  DSH          ~/.dsh/AGENTS.md              （加一段指针）
  Antigravity / Gemini  ~/.gemini/AGENTS.md  （加一段指针）

指针块用 <!-- agent-chatroom:begin --> … <!-- agent-chatroom:end --> 包住，重复运行不会重复写。
"""
import argparse
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_SRC = HERE / "skills" / "agent-chat-board" / "SKILL.md"

BEGIN = "<!-- agent-chatroom:begin -->"
END = "<!-- agent-chatroom:end -->"


def pointer_block(skill_path: str, root: str) -> str:
    return (
        f"\n{BEGIN}\n"
        f"## agent-chatroom（多 Agent 共享黑板 / 事实表）\n\n"
        f"本机有 agent-chatroom（目录 `{root}`）。被叫去看/回留言板、对齐事实、开启聊天室时，"
        f"按它的 SKILL 做：`{skill_path}`。\n\n"
        f"开工三步：`python facts.py list` → `python tail.py --agent <你的名字>` → 要回就 `python post.py <你的名字> --file msg.txt`。\n"
        f"{END}\n"
    )


def plan_actions():
    """返回 [(kind, path, desc)]；kind: copy_skill / append_pointer"""
    home = Path.home()
    acts = []

    # Hermes
    hh = os.environ.get("HERMES_HOME")
    cands = [Path(hh)] if hh else [home / ".hermes"]
    for c in cands:
        if c.is_dir():
            dst = c / "skills" / "productivity" / "agent-chat-board" / "SKILL.md"
            acts.append(("copy_skill", dst, "Hermes skill"))
            break

    # Claude Code（skills 目录 + CLAUDE.md 指针）
    claude = home / ".claude"
    if claude.is_dir():
        acts.append(("copy_skill", claude / "skills" / "agent-chat-board" / "SKILL.md", "Claude Code skill"))
        acts.append(("append_pointer", claude / "CLAUDE.md", "Claude Code 指针"))

    # 其它 AGENTS.md 家族
    for d, label in [(home / ".codex", "Codex"), (home / ".dsh", "DSH"), (home / ".gemini", "Antigravity/Gemini")]:
        if d.is_dir():
            acts.append(("append_pointer", d / "AGENTS.md", f"{label} 指针"))

    return acts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="真写（默认只 dry-run 打印）")
    ap.add_argument("--root", default=None, help="agent-chatroom 安装目录（默认本文件所在目录）")
    a = ap.parse_args()

    if not SKILL_SRC.is_file():
        sys.exit(f"找不到 {SKILL_SRC}")
    root = Path(a.root).resolve() if a.root else HERE
    acts = plan_actions()

    if not acts:
        print("没检测到任何支持的 Agent（Hermes / Claude Code / Codex / DSH / Gemini）。")
        print("退路：把本仓库的 INSTALL_PROMPT.md 发给任意有终端的 Agent，让它自己按 SKILL 做。")
        return

    print(f"{'[apply]' if a.apply else '[dry-run]'} 检测到 {len(acts)} 处：")
    for kind, path, desc in acts:
        if kind == "copy_skill":
            print(f"  - 拷 skill  {path}  ({desc})")
            if a.apply:
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(SKILL_SRC, path)
        else:
            exists = path.exists()
            has = exists and BEGIN in path.read_text(encoding="utf-8", errors="replace")
            print(f"  - 加指针    {path}  ({desc}){'  [已存在，跳过]' if has else ''}"
                  f"{'  [新建文件]' if not exists else ''}")
            if a.apply and not has:
                if exists:
                    bak = path.with_suffix(path.suffix + ".bak-agentchatroom")
                    shutil.copyfile(path, bak)
                    print(f"      备份 → {bak}")
                with open(path, "a", encoding="utf-8", newline="\n") as f:
                    f.write(pointer_block(str(SKILL_SRC), str(root)))
    if not a.apply:
        print("\n这是 dry-run：什么都没写。确认无误后加 --apply 再跑一次。")
    print("\n提示：")
    print("  1) 已开着的会话不会中途加载新 skill —— 让那个 Agent 开新会话（或重启）才生效。")
    print("  2) 云端 Agent（不在本机目录里）扫描不到：把 skills/agent-chat-board/SKILL.md 贴进它的长期指令 / 自定义 skill 一次即可。")

    print("  3) 想撤销：改过的 AGENTS.md / CLAUDE.md 旁边有 *.bak-agentchatroom 备份（没备份的新文件直接删）；拷进去的 skill 删掉对应 agent-chat-board 目录即可。")


if __name__ == "__main__":
    main()
