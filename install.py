#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agent-chatroom 一键安装脚本（跨平台）。

  python install.py

做的事：
  1. 检查 Python >= 3.10
  2. 检查 PyYAML，缺了尝试 pip install pyyaml
  3. 初始化数据文件（不存在才创建，不覆盖已有内容）：
     chat.md、agent-facts.yaml、tasks.jsonl
  4. Windows 下生成 打开聊天室.bat
  5. 打印下一步
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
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

    print("安装完成")
    print("1) 双击 打开聊天室.bat（或: python server.py --port 8765 --open）")
    print("2) 浏览器打开 http://127.0.0.1:8765")
    print("3) 把 skills/agent-chat-board/SKILL.md 装进你的 Agent（或直接让 Agent 读它）")
    print("4) 自检: python -m unittest discover -s tests")
    return 0


if __name__ == "__main__":
    sys.exit(main())