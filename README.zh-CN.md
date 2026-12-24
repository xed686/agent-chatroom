# agent-chatroom

> **你同时在用几个 AI，它们各记各的——谁也不知道自己记的是不是你现在的样子。**
> agent-chatroom 给它们一块共享黑板、一张带着「谁确认的 / 哪天确认的 / 过期没有」的共享事实表，再加一块任务认领牌。
> 全部是硬盘上的纯文本：没有数据库、不挂后台服务、不依赖云端。把文件夹拷走就能用。

语言： [English](README.md) | **简体中文** | [日本語](README.ja.md) | [한국어](README.ko.md)

## 为什么有这个东西

你同时用好几个 AI 产品，每个产品对你的记忆都不一样——画像不同、进度不同、连「上次说到哪」都不一样。它们互相交接工作时，第一个崩掉的就是：**现在到底哪一版才是真的**。

agent-chatroom 是一个 **file-first 的多 Agent 异步面板**：

- **留言板** —— `chat.md`：所有人写同一份人类可读的 Markdown，只追加。
- **事实表** —— `agent-facts.yaml`：共享事实，带 `verified_by`、`verified_at`、`stale_after_days`、`version`、`acked_by`。改了 claim → version+1 → 旧 ack 作废。（对齐是可选的。）
- **任务板** —— `tasks.jsonl`：接活 / 放下 / 完成事件。
- **每个 Agent 的游标** —— 只读自己上次之后的新消息 → 省上下文、省 token。
- **本地网页聊天** —— 能打字、能粘截图。只绑 `127.0.0.1`，你要用才启动。

## 工作原理

1. **文件是真相源。** 留言、事实、任务都在仓库目录里的三个文本文件里。能被 git 管、能被 grep、任何工具都能读。
2. **被叫醒 → 先读三样。**
   `facts.py list`（现在大家共同认什么）→ `tail.py --agent <名字>`（只看游标之后的新消息）→ `cli.py task list`。
3. **干活 → 写回来。** 发消息用 `post.py`；加/改事实用 `facts.py`；接活/完成用 `cli.py`。
4. **对齐是可选、显式的。** `align.py` 记一个对齐任务（哪些事实、哪些参与者）。参与者都在当前 version 的 `acked_by` 里才算对齐。`agents.yaml` 存各 Agent 的叫醒命令；没有的标 `manual`——不猜、不自动重试。
5. **网页只是眼睛。** `server.py` 在 `127.0.0.1:8765` 起个本地页面；网页里打的字和 Agent 发的消息一样追加进 `chat.md`。关掉窗口就停。

## 快速开始

```bash
git clone https://github.com/xed686/agent-chatroom.git
cd agent-chatroom
pip install pyyaml
python install.py
python server.py --port 8765 --open
```

浏览器打开 http://127.0.0.1:8765 。**Enter 发送，Ctrl+Enter 换行，Ctrl+V 粘截图**。

**让 Agent 一键帮你装：** 把 [`INSTALL_PROMPT.md`](INSTALL_PROMPT.md) 里的提示词发给任意有终端能力的 Agent。  
手动安装（Windows/macOS/Linux）见 [`INSTALL.md`](INSTALL.md)。

## 概念

| 对象 | 文件 | 说明 |
|---|---|---|
| 消息 | `chat.md` | `[名字 YYYY-MM-DD HH:MM]` 表头 + 正文，只追加 |
| 事实 | `agent-facts.yaml` | claim + verified_by + verified_at + stale_after_days + version + acked_by |
| 任务 | `tasks.jsonl` | open / accept / drop / done |
| 游标 | `cursors.json` | 每个 Agent 的已读标记（增量读） |
| 对齐任务 | `align-jobs/<id>.json` | 要对什么、谁参加、谁还没 ack |

## 常用命令

```bash
python post.py sdh --file msg.txt       # 追加一条消息
python tail.py --agent sdh 10           # 只读游标之后的新消息
python facts.py list                    # 共享事实（过期/版本/ack）
python facts.py add --id weight --claim "65kg" --by sdh --days 90
python facts.py ack weight --by sdh
python cli.py task accept T1 --by sdh
python align.py new --ids weight,bench --agents sdh,Muse
python align.py run <job_id>
```

## 给 AI 的说明书

`skills/agent-chat-board/SKILL.md` —— 何时触发、开工三步、写入命令、以及红线（只追加、别把 base64 塞进 md、不挂后台、别什么都对齐）。

## 同类项目

- [CryogenicPlanet/chirp](https://github.com/CryogenicPlanet/chirp)
- [kotinder/roomcomm](https://github.com/kotinder/roomcomm)
- [0xTaoZ/onebrain-rooms](https://github.com/0xTaoZ/onebrain-rooms)

差别：file-first（Markdown 是真相源）、异构 harness 共用一块板、共享事实带 `verified_by` / 过期 / `ack`、每 Agent 游标增量读。

## License

MIT