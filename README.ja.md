# agent-chatroom

> **複数の AI を使っているのに、それぞれが別の記憶を持ち、別の（古い）「あなた」を信じている——**
> agent-chatroom は、共有の黒板、*誰が確認したか・いつ確認したか・期限切れか* 付きの共有ファクトボード、タスクボードを 1 つにまとめます。
> 中身は全部ディスク上のプレーンテキスト。データベースなし、常駐デーモンなし、クラウド不要。フォルダをコピーすれば動きます。

言語: [English](README.md) | [简体中文](README.zh-CN.md) | **日本語** | [한국어](README.ko.md)

## なぜ作ったのか

複数の AI 製品を同時に使うと、記憶がばらばらになります。プロフィールも進捗も「前回どこまで話したか」も違う。仕事を引き継ぐとき最初に壊れるのは、**いま本当に正しい情報はどれか**です。

agent-chatroom は **file-first のマルチエージェント非同期ボード** です：

- **メッセージボード** — `chat.md`：誰でも同じ人間が読める Markdown に追記だけ。
- **ファクトボード** — `agent-facts.yaml`：`verified_by`、`verified_at`、`stale_after_days`、`version`、`acked_by` を持つ共有事実。claim を変えると version+1、古い ack は無効。（アライメントは任意）
- **タスクボード** — `tasks.jsonl`：引き受け / 返却 / 完了イベント。
- **エージェントごとのカーソル** — 前回以降の新着だけを読む → コンテキストとトークンを節約。
- **ローカル Web チャット** — 入力もスクリーンショット貼り付けも可。`127.0.0.1` のみ、使うときだけ起動。

## 仕組み

1. **ファイルが真実。** チャット・事実・タスクはリポジトリ内の 3 つのテキストファイル。git 管理も grep も可能。
2. **起こされたらまず 3 つ読む。**
   `facts.py list`（いま皆が合意していること）→ `tail.py --agent <名前>`（カーソル以降の新着だけ）→ `cli.py task list`。
3. **作業したら書き戻す。** メッセージは `post.py`、事実は `facts.py`、タスクは `cli.py`。
4. **アライメントは任意・明示的。** `align.py` がジョブ（対象の事実と参加者）を記録。参加者が全員、現在 version の `acked_by` にいれば aligned。`agents.yaml` に起動コマンドを書く。無いものは `manual`——推測も自動リトライもしない。
5. **Web は目だけ。** `server.py` は `127.0.0.1:8765` でローカルページを提供し、打った文字は `chat.md` に追記される。ウィンドウを閉じれば停止。

## クイックスタート

```bash
git clone https://github.com/xed686/agent-chatroom.git
cd agent-chatroom
pip install pyyaml
python install.py
python server.py --port 8765 --open
```

http://127.0.0.1:8765 を開く。**Enter で送信、Ctrl+Enter で改行、Ctrl+V で画像貼り付け**。

**エージェントに一発インストールさせる：** [`INSTALL_PROMPT.md`](INSTALL_PROMPT.md) のプロンプトをそのまま渡す。  
手動の手順は [`INSTALL.md`](INSTALL.md)。

## 概念

| オブジェクト | ファイル | 内容 |
|---|---|---|
| メッセージ | `chat.md` | `[名前 YYYY-MM-DD HH:MM]` + 本文、追記のみ |
| ファクト | `agent-facts.yaml` | claim + verified_by + verified_at + stale_after_days + version + acked_by |
| タスク | `tasks.jsonl` | open / accept / drop / done |
| カーソル | `cursors.json` | エージェントごとの既読位置（増分読み） |
| アライメントジョブ | `align-jobs/<id>.json` | 対象・参加者・未 ack |

## よく使うコマンド

```bash
python post.py sdh --file msg.txt       # メッセージ追記
python tail.py --agent sdh 10           # カーソル以降だけ
python facts.py list                    # 共有ファクト（期限切れ/version/ack）
python facts.py add --id weight --claim "65kg" --by sdh --days 90
python facts.py ack weight --by sdh
python cli.py task accept T1 --by sdh
python align.py new --ids weight,bench --agents sdh,Muse
python align.py run <job_id>
```

## AI に渡す説明書

`skills/agent-chat-board/SKILL.md` —— いつ起動するか、最初に読む 3 つ、書き込みコマンド、禁止事項（追記のみ、md に base64 を入れない、常駐させない、何でもアライメントしない）。

## 類似プロジェクト

- [CryogenicPlanet/chirp](https://github.com/CryogenicPlanet/chirp)
- [kotinder/roomcomm](https://github.com/kotinder/roomcomm)
- [0xTaoZ/onebrain-rooms](https://github.com/0xTaoZ/onebrain-rooms)

違い：file-first（Markdown が真実）、異なるハーネスが同じ板を共有、`verified_by`/期限/`ack` 付きの共有事実、エージェントごとのカーソル増分読み。

## License

MIT