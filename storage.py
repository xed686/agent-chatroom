#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""file-first 多 Agent 留言板：存储层。

三类对象都只追加（append-only），历史不丢：
  - message: 聊天消息，存 messages.md（人可读的 md，[名字 时间] 表头）
  - fact:    事实快照（谁在什么时候确认了什么），存 facts.jsonl
  - task:    接活/放下/验收事件，存 tasks.jsonl

并发：所有写入走 O_APPEND 单次 write；进程内再加一把锁。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

TZ = timezone(timedelta(hours=8))  # 北京时间
HDR = re.compile(r"^\[([^\]\n]+?) (\d{4}-\d{2}-\d{2} \d{2}:\d{2})\]\s*$")


def now() -> datetime:
    return datetime.now(TZ)


def now_iso() -> str:
    return now().isoformat(timespec="seconds")


def _sha_id(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:12]


def _append_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0))
    try:
        os.write(fd, data)
    finally:
        os.close(fd)


def _parse_messages(text: str) -> list:
    msgs = []
    cur = None
    for line in text.splitlines():
        m = HDR.match(line)
        if m:
            if cur is not None:
                msgs.append(_finish_message(cur))
            cur = {"sender": m.group(1), "ts": m.group(2), "lines": []}
        elif cur is not None:
            cur["lines"].append(line)
    if cur is not None:
        msgs.append(_finish_message(cur))
    return msgs


def _finish_message(cur: dict) -> dict:
    body = "\n".join(cur["lines"]).strip("\n")
    return {
        "id": _sha_id("%s\n%s\n%s" % (cur["sender"], cur["ts"], body)),
        "sender": cur["sender"],
        "ts": cur["ts"],
        "body": body,
    }


def _split_raw(text: str):
    """返回 (文件头, [(日期, 原始消息段), ...])，不改动任何字符。"""
    matches = list(re.finditer(r"^\[([^\]\n]+?) (\d{4}-\d{2}-\d{2} \d{2}:\d{2})\]\s*$", text, re.MULTILINE))
    if not matches:
        return text, []
    head = text[: matches[0].start()]
    chunks = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        chunks.append((m.group(2), text[m.start():end]))
    return head, chunks


class Storage:
    def __init__(self, root, messages_path=None):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.messages_path = Path(messages_path) if messages_path else self.root / "messages.md"
        self.facts_path = self.root / "facts.jsonl"
        self.tasks_path = self.root / "tasks.jsonl"
        self._lock = threading.Lock()

    def _read_text(self, path: Path) -> str:
        try:
            return path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return ""

    def _read_jsonl(self, path: Path) -> list:
        out = []
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return out
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        return out

    # ---------- message ----------
    def append_message(self, sender: str, body: str, ts: Optional[str] = None) -> dict:
        sender = (sender or "").strip()
        if not sender or any(c in sender for c in "[]\n\r"):
            raise ValueError("sender must be non-empty and contain no [] or newlines")
        body = (body or "").strip("\r\n")
        if not body.strip():
            raise ValueError("empty message body")
        if ts is None:
            ts = now().strftime("%Y-%m-%d %H:%M")
        with self._lock:
            tail = b""
            try:
                with open(self.messages_path, "rb") as f:
                    f.seek(0, os.SEEK_END)
                    size = f.tell()
                    f.seek(max(0, size - 4))
                    tail = f.read()
            except FileNotFoundError:
                tail = b""
            if not tail:
                lead = b""
            elif tail.endswith(b"\n\n"):
                lead = b""
            elif tail.endswith(b"\n"):
                lead = b"\n"
            else:
                lead = b"\n\n"
            block = ("[%s %s]\n%s\n" % (sender, ts, body)).encode("utf-8")
            _append_bytes(self.messages_path, lead + block)
        return {"id": _sha_id("%s\n%s\n%s" % (sender, ts, body)), "sender": sender, "ts": ts, "body": body}

    def list_messages(self, limit: Optional[int] = None) -> list:
        msgs = _parse_messages(self._read_text(self.messages_path))
        if limit:
            return msgs[-limit:]
        return msgs

    def archive_messages(self, keep_month: Optional[str] = None, dry_run: bool = False) -> dict:
        """把早于 keep_month（YYYY-MM）的消息段挪到 messages-YYYY-MM.md。"""
        keep_month = keep_month or now().strftime("%Y-%m")
        text = self._read_text(self.messages_path)
        head, chunks = _split_raw(text)
        moved, kept = {}, []
        for date, chunk in chunks:
            ym = date[:7]
            if ym < keep_month:
                moved.setdefault(ym, []).append(chunk)
            else:
                kept.append(chunk)
        result = {"moved": {k: len(v) for k, v in moved.items()}, "dry_run": dry_run}
        if dry_run or not moved:
            return result
        with self._lock:
            for ym, arr in moved.items():
                _append_bytes(self.root / ("messages-%s.md" % ym), "".join(arr).encode("utf-8"))
            new_text = head + "".join(kept)
            tmp = self.messages_path.with_name(self.messages_path.name + ".tmp")
            tmp.write_text(new_text, encoding="utf-8", newline="\n")
            os.replace(tmp, self.messages_path)
        return result

    # ---------- fact ----------
    def add_fact(self, key: str, value: str, by: str, ts: Optional[str] = None, ttl_days: int = 30) -> dict:
        key, value, by = (key or "").strip(), (value or "").strip(), (by or "").strip()
        if not key or not value or not by:
            raise ValueError("key/value/by must be non-empty")
        rec = {
            "id": _sha_id("%s\n%s\n%s\n%s" % (key, value, by, ts or "")),
            "key": key,
            "value": value,
            "verified_by": by,
            "verified_at": ts or now_iso(),
            "ttl_days": int(ttl_days),
        }
        with self._lock:
            _append_bytes(self.facts_path, (json.dumps(rec, ensure_ascii=False) + "\n").encode("utf-8"))
        return dict(rec)

    def list_facts(self, now_dt: Optional[datetime] = None, max_age_days: Optional[float] = None) -> list:
        latest = {}
        for rec in self._read_jsonl(self.facts_path):
            key = rec.get("key")
            if not key:
                continue
            cur = latest.get(key)
            if cur is None or (rec.get("verified_at") or "") >= (cur.get("verified_at") or ""):
                latest[key] = rec
        now_dt = now_dt or now()
        out = []
        for key in sorted(latest):
            rec = dict(latest[key])
            try:
                verified = datetime.fromisoformat(rec["verified_at"])
            except Exception:
                verified = None
            ttl = rec.get("ttl_days", 30) if max_age_days is None else max_age_days
            rec["stale"] = True if verified is None else (now_dt - verified) > timedelta(days=ttl)
            out.append(rec)
        return out

    # ---------- task ----------
    def add_task_event(self, task_id: str, action: str, by: str, note: str = "") -> dict:
        if action not in ("open", "accept", "drop", "done"):
            raise ValueError("action must be open/accept/drop/done")
        task_id, by = (task_id or "").strip(), (by or "").strip()
        if not task_id or not by:
            raise ValueError("task_id/by must be non-empty")
        rec = {
            "id": _sha_id("%s\n%s\n%s\n%s" % (task_id, action, by, now_iso())),
            "task_id": task_id,
            "action": action,
            "by": by,
            "ts": now_iso(),
            "note": note or "",
        }
        with self._lock:
            _append_bytes(self.tasks_path, (json.dumps(rec, ensure_ascii=False) + "\n").encode("utf-8"))
        return rec

    def list_tasks(self) -> list:
        tasks = {}
        for rec in self._read_jsonl(self.tasks_path):
            tid = rec.get("task_id")
            if not tid:
                continue
            t = tasks.setdefault(tid, {"task_id": tid, "state": "open", "owner": None, "history": []})
            t["history"].append(rec)
            action = rec.get("action")
            if action == "accept":
                t["state"] = "accepted"
                t["owner"] = rec.get("by")
            elif action == "drop":
                t["state"] = "open"
                t["owner"] = None
            elif action == "done":
                t["state"] = "done"
                t["owner"] = rec.get("by")
        return [tasks[k] for k in sorted(tasks)]