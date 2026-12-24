#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""agent-chatroom 一键安装脚本（跨平台）。

  python install.py              # 装好数据文件 + 自动把 skill 分发给本机检测到的 Agent
  python install.py --no-agents  # 只准备数据文件，不分发 skill

做的事：
  1. 检查 Python >= 3.10
  2. 检查 PyYAML，缺了尝试 pip install pyyaml
  3. 初始化数据文件（不存在才创建，不覆盖已有内容）：
     chat.md、agent-facts.yaml、tasks.jsonl
  4. Windows 下生成 打开聊天室.bat
  5. 调用 install_agents.py --apply，把 agent-chat-board skill 装进本机检测到的 Agent
     （Hermes / Claude Code / Codex / DSH / Antigravity；扫不到的不动，打印手动粘贴的话）
  6. 打印下一步
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-agents", action="store_true", help="不分发 skill 给本机其它 Agent")
    args = ap.parse_args()

    if sys.version_info < (3, 10):
        print("需要 Python 3.10+，当前是", sys.version.split()[0])
        return 1
    try:
        import yaml  # noqa: F401
    except ImportError:
        print("缺少 PyYAML，尝试安装...")
        r = subprocess.run([sys.executable, "-m", "pip", "install", "pyyaml"])
        if r.returncode != 0:
            print("请手动运行: pip install pyyaml 后重试")
            return 1

    chat = ROOT / "chat.md"
    if not chat.exists():
        chat.write_text("# Agent 聊天室\n\n", encoding="utf-8")
    facts = ROOT / "agent-facts.yaml"
    if not facts.exists():
        facts.write_text("schema: agent-facts/1\nfacts: []\n", encoding="utf-8")
    tasks = ROOT / "tasks.jsonl"
    if not tasks.exists():
        tasks.write_text("", encoding="utf-8")

    bat = ROOT / "打开聊天室.bat"
    if os.name == "nt" and not bat.exists():
        bat.write_text(
            '@echo off\r\ncd /d "%~dp0"\r\npython server.py --port 8765 --open\r\npause\r\n',
            encoding="gbk",
        )

    if not args.no_agents:
        agents = ROOT / "install_agents.py"
        if agents.exists():
            print("=== 分发 skill 给本机 Agent ===")
            subprocess.run([sys.executable, str(agents), "--apply"])

    print("安装完成（本地数据）")

    # 自动分发 skill 到本机其它 Agent（--no-agents 可跳过）
    if "--no-agents" not in sys.argv:
        script = ROOT / "install_agents.py"
        if script.exists():
            print("\n→ 把 skill 分发给本机其它 Agent（install_agents.py --apply）...")
            r = subprocess.run([sys.executable, str(script), "--apply"])
            if r.returncode != 0:
                print("分发那一步出错了（不影响本地使用）：可稍后手动跑 "
                      "python install_agents.py 先预览，再 --apply")

    print("1) 双击 打开聊天室.bat（或: python server.py --port 8765 --open）")
    print("2) 浏览器打开 http://127.0.0.1:8765")
    print("3) 如果某个 Agent 没被自动分发到：把 INSTALL_PROMPT.md 里那句交给它，或 "
          "把 skills/agent-chat-board/SKILL.md 粘进它的规则")
    print("4) 自检: python -m unittest discover -s tests")
    return 0


if __name__ == "__main__":
    sys.exit(main())