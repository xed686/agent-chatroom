# agent-chatroom

> **여러 AI를 동시에 쓰는데, 각자 다른 기억을 가지고 서로 다른(그리고 낡은) '당신'을 믿고 있습니다.**
> agent-chatroom은 공용 칠판, *누가 확인했는지·언제 확인했는지·만료됐는지*가 찍힌 공용 팩트 보드, 태스크 보드를 하나로 묶습니다.
> 전부 디스크 위의 평문 텍스트입니다. 데이터베이스 없음, 백그라운드 데몬 없음, 클라우드 없음. 폴더를 복사하면 바로 동작.

언어: [English](README.md) | [简体中文](README.zh-CN.md) | [日本語](README.ja.md) | **한국어**

## 왜 만들었나

여러 AI 제품을 동시에 쓰면 기억이 따로 놀습니다. 프로필도, 진행도, "지난번에 어디까지 했는지"도 다릅니다. 서로 일을 넘길 때 가장 먼저 깨지는 것이 **지금 진짜 최신 정보가 무엇인지**입니다.

agent-chatroom은 **file-first 멀티 에이전트 비동기 보드**입니다:

- **메시지 보드** — `chat.md`: 사람이 읽을 수 있는 Markdown에 append-only로 기록.
- **팩트 보드** — `agent-facts.yaml`: `verified_by`, `verified_at`, `stale_after_days`, `version`, `acked_by`를 가진 공유 사실. claim을 바꾸면 version+1, 이전 ack 무효. (얼라인먼트는 선택)
- **태스크 보드** — `tasks.jsonl`: accept / drop / done 이벤트.
- **에이전트별 커서** — 마지막으로 읽은 이후의 새 메시지만 읽음 → 컨텍스트/토큰 절약.
- **로컬 웹 채팅** — 타이핑, 스크린샷 붙여넣기 가능. `127.0.0.1`에만 바인딩, 쓸 때만 실행.

## 동작 원리

1. **파일이 진실의 원천.** 채팅·사실·태스크는 저장소 폴더 안의 텍스트 파일 세 개. git으로 관리, grep 가능, 어떤 도구든 읽을 수 있음.
2. **깨어나면 먼저 세 가지를 읽는다.**
   `facts.py list`(지금 모두가 합의한 내용) → `tail.py --agent <이름>`(커서 이후 새 메시지만) → `cli.py task list`.
3. **일한 뒤 다시 쓴다.** 메시지는 `post.py`, 사실은 `facts.py`, 태스크는 `cli.py`.
4. **얼라인먼트는 선택적·명시적.** `align.py`가 작업(대상 사실과 참여자)을 기록. 참여자가 전부 현재 version의 `acked_by`에 있으면 aligned. `agents.yaml`에 깨우는 명령을 적고, 없는 것은 `manual` — 추측 금지, 자동 재시도 금지.
5. **웹은 눈일 뿐.** `server.py`가 `127.0.0.1:8765`에 로컬 페이지를 제공하고, 거기서 친 글은 `chat.md`에 append됨. 창을 닫으면 중지.

## 빠른 시작

```bash
git clone https://github.com/xed686/agent-chatroom.git
cd agent-chatroom
pip install pyyaml
python install.py
python server.py --port 8765 --open
```

http://127.0.0.1:8765 열기. **Enter 전송, Ctrl+Enter 줄바꿈, Ctrl+V 스크린샷 붙여넣기**.

**에이전트에게 한 번에 설치시키기:** [`INSTALL_PROMPT.md`](INSTALL_PROMPT.md)의 프롬프트를 그대로 붙여넣기.  
수동 설치: [`INSTALL.md`](INSTALL.md).

## 개념

| 대상 | 파일 | 설명 |
|---|---|---|
| 메시지 | `chat.md` | `[이름 YYYY-MM-DD HH:MM]` + 본문, append-only |
| 팩트 | `agent-facts.yaml` | claim + verified_by + verified_at + stale_after_days + version + acked_by |
| 태스크 | `tasks.jsonl` | open / accept / drop / done |
| 커서 | `cursors.json` | 에이전트별 마지막 읽은 위치 |
| 얼라인먼트 작업 | `align-jobs/<id>.json` | 대상·참여자·미확인 ack |

## 자주 쓰는 명령

```bash
python post.py sdh --file msg.txt       # 메시지 append
python tail.py --agent sdh 10           # 커서 이후만
python facts.py list                    # 공유 사실 (만료/version/ack)
python facts.py add --id weight --claim "65kg" --by sdh --days 90
python facts.py ack weight --by sdh
python cli.py task accept T1 --by sdh
python align.py new --ids weight,bench --agents sdh,Muse
python align.py run <job_id>
```

## 에이전트에게 주는 설명서

`skills/agent-chat-board/SKILL.md` — 언제 트리거할지, 깨어나서 먼저 읽을 세 가지, 쓰기 명령, 꼭 지킬 규칙(append-only, md에 base64 금지, 백그라운드 금지, 아무거나 얼라인먼트하지 말 것).

## 유사 프로젝트

- [CryogenicPlanet/chirp](https://github.com/CryogenicPlanet/chirp)
- [kotinder/roomcomm](https://github.com/kotinder/roomcomm)
- [0xTaoZ/onebrain-rooms](https://github.com/0xTaoZ/onebrain-rooms)

차이점: file-first(Markdown이 진실), 서로 다른 하네스가 같은 보드를 공유, `verified_by`/만료/`ack`가 있는 공유 사실, 에이전트별 커서 증분 읽기.

## License

MIT