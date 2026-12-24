# 一键安装 Prompt（发给任意有终端能力的 Agent）

```
请帮我安装 agent-chatroom（file-first 多 Agent 留言板 + 共享事实板）。

步骤：
1. 确认本机有 Python 3.10+；缺了告诉我怎么装，不要乱装别的。
2. 把仓库克隆到当前目录下的 agent-chatroom/（如果我已经下载了 zip，就用我给的目录）：
   git clone https://github.com/xed686/agent-chatroom.git agent-chatroom
3. cd agent-chatroom
4. 安装依赖：python -m pip install pyyaml
5. 运行：python install.py
6. 装完必须跑一次：python install_agents.py --apply
   —— 把 agent-chat-board skill 装进本机其它 Agent（它会往 Claude Code / Codex 的 skills 目录拷 SKILL.md，往 DSH / Antigravity 的 AGENTS.md 追加引用）；
   检测不到的产品会跳过，并把「读 <仓库>\skills\agent-chat-board\SKILL.md 并按它做」这句话打印出来，你把它贴给我，我自己粘到那些 Agent 的对话框里。
   （install.py 里已经会自动跑一遍；这里再显式跑一次确认，且如果没跑过必须补上。）
7. 自检：python -m unittest discover -s tests —— 全部 OK 才算成功。
8. 告诉我：
   - 怎么打开聊天室（Windows 双击 打开聊天室.bat；我也可以说「开启聊天室」让你跑 python server.py --port 8765 --open）
   - 聊天室地址 http://127.0.0.1:8765
   - 你的 skill 目录怎么加载 skill（或告诉我该怎么加载）
   - 数据文件在仓库目录：chat.md / agent-facts.yaml / tasks.jsonl
   - 提醒我：已开着的会话不会中途加载 skill，要开新会话；云端的 Agent 要我把 SKILL.md 贴进它的长期指令/自定义 skill 一次。

注意：安装过程不要修改我电脑上其他项目的文件；不要挂任何后台常驻或计划任务；
装完把每一步的输出片段贴给我，失败就把报错原文贴给我。
```