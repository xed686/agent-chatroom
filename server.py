#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""agent-chatroom 本地 HTTP 服务（标准库，只绑 127.0.0.1）。

  python server.py [--port 8765] [--chat chat.md] [--facts agent-facts.yaml]

接口：
  GET  /                  index.html（能打字的聊天页）
  GET  /api/messages?limit=50
  POST /api/messages      {"sender","body"}
  GET  /api/facts
  POST /api/facts         {"id","claim"?,"by","days"?,"source"?}
  GET  /api/tasks
  POST /api/tasks         {"task_id","action":"open|accept|drop|done","by","note"?}

真相源：消息在 chat.md，事实在 agent-facts.yaml，任务在 tasks.jsonl。
"""
import argparse
import base64
import hashlib
import importlib.util
import json
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from storage import Storage

HERE = Path(__file__).resolve().parent
IMG_DIR = HERE / "data" / "images"
DEFAULT_CHAT = os.environ.get("AGENT_CHAT_FILE", str(HERE / "chat.md"))
FACTS_TOOL = Path(os.environ.get("AGENT_FACTS_TOOL", str(HERE / "facts.py")))


def load_facts_module(facts_file):
    """加载 hermess 的 facts.py（它读 AGENT_FACTS_FILE 环境变量）。"""
    os.environ["AGENT_FACTS_FILE"] = str(facts_file)
    spec = importlib.util.spec_from_file_location("hermess_facts", str(FACTS_TOOL))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Handler(BaseHTTPRequestHandler):
    server_version = "agent-chatroom/0.2"
    st = None
    facts_mod = None

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _body_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw.decode("utf-8") or "{}")

    def _facts_list(self):
        F = self.facts_mod
        _schema, facts = F.load()
        return [dict(f, stale=F.is_stale(f), age_days=F.age_days(f)) for f in facts]

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            idx = HERE / "index.html"
            if idx.exists():
                return self._send(200, idx.read_bytes(), "text/html; charset=utf-8")
            return self._send(200, b"<h1>agent-chatroom</h1>", "text/html; charset=utf-8")
        if u.path == "/api/messages":
            q = parse_qs(u.query)
            try:
                limit = int(q["limit"][0]) if "limit" in q else 50
            except ValueError:
                limit = 50
            return self._json(200, {"messages": self.st.list_messages(limit=limit)})
        if u.path == "/api/facts":
            try:
                return self._json(200, {"facts": self._facts_list()})
            except Exception as e:
                return self._json(500, {"error": str(e)})
        if u.path == "/api/tasks":
            return self._json(200, {"tasks": self.st.list_tasks()})
        if u.path.startswith("/images/"):
            name = os.path.basename(u.path[len("/images/"):])
            img = IMG_DIR / name
            if img.is_file() and re.fullmatch(r"[0-9a-f]{12,40}\.(png|jpg|jpeg|gif|webp)", name):
                mt = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
                      "gif": "image/gif", "webp": "image/webp"}[name.rsplit(".", 1)[1]]
                return self._send(200, img.read_bytes(), mt)
            return self._json(404, {"error": "no such image"})
        return self._json(404, {"error": "not found"})

    def do_POST(self):
        u = urlparse(self.path)
        try:
            data = self._body_json()
        except ValueError:
            return self._json(400, {"error": "invalid json"})
        try:
            if u.path == "/api/messages":
                m = self.st.append_message(data.get("sender", ""), data.get("body", ""))
                return self._json(201, m)
            if u.path == "/api/facts":
                return self._post_fact(data)
            if u.path == "/api/tasks":
                t = self.st.add_task_event(
                    data.get("task_id", ""), data.get("action", ""), data.get("by", ""),
                    data.get("note", ""),
                )
                return self._json(201, t)
            if u.path == "/api/upload":
                return self._post_upload(data)
        except (ValueError, KeyError, TypeError) as e:
            return self._json(400, {"error": str(e)})
        return self._json(404, {"error": "not found"})

    def _post_upload(self, data):
        raw = (data.get("data") or "").strip()
        m = re.match(r"^data:image/(png|jpeg|jpg|gif|webp);base64,(.+)$", raw, re.S)
        if not m:
            raise ValueError("expect data:image/...;base64,...")
        ext = "jpg" if m.group(1) in ("jpeg", "jpg") else m.group(1)
        blob = base64.b64decode(m.group(2), validate=False)
        if len(blob) > 8 * 1024 * 1024:
            raise ValueError("image too large (max 8MB)")
        name = hashlib.sha1(blob).hexdigest()[:16] + "." + ext
        IMG_DIR.mkdir(parents=True, exist_ok=True)
        (IMG_DIR / name).write_bytes(blob)
        return self._json(201, {"url": "/images/" + name, "bytes": len(blob)})

    def _post_fact(self, data):
        F = self.facts_mod
        fid = (data.get("id") or "").strip()
        by = (data.get("by") or "").strip()
        if not fid or not by:
            raise ValueError("id and by are required")
        schema, facts = F.load()
        existing = F.find(facts, fid)
        if existing is None:
            claim = (data.get("claim") or "").strip()
            if not claim:
                raise ValueError("claim is required when creating a fact")
            fact = {
                "id": fid,
                "claim": claim,
                "verified_by": by,
                "verified_at": F.TODAY.isoformat(),
                "stale_after_days": int(data.get("days", 90)),
                "source": data.get("source") or "",
            }
            facts.append(fact)
        else:
            if data.get("claim") is not None:
                existing["claim"] = data["claim"]
            if data.get("days") is not None:
                existing["stale_after_days"] = int(data["days"])
            if data.get("source") is not None:
                existing["source"] = data["source"]
            existing["verified_by"] = by
            existing["verified_at"] = F.TODAY.isoformat()
            fact = existing
        F.save(schema, facts)
        return self._json(201, dict(fact, stale=F.is_stale(fact), age_days=F.age_days(fact)))


def make_server(host="127.0.0.1", port=8765, root=None, messages_path=None, facts_file=None):
    if root is not None:
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        msg = messages_path or (root / "messages.md")
        facts_file = facts_file or (root / "agent-facts.yaml")
    else:
        msg = messages_path or DEFAULT_CHAT
        facts_file = facts_file or os.environ.get("AGENT_FACTS_FILE", str(HERE / "agent-facts.yaml"))
    st = Storage(Path(msg).parent, messages_path=msg)
    fm = load_facts_module(facts_file)

    class H(Handler):
        pass

    H.st = st
    H.facts_mod = fm
    return ThreadingHTTPServer((host, port), H)


def main():
    ap = argparse.ArgumentParser(prog="server.py")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--chat", default=DEFAULT_CHAT)
    ap.add_argument("--facts", default=os.environ.get("AGENT_FACTS_FILE", str(HERE / "agent-facts.yaml")))
    ap.add_argument("--open", action="store_true", help="启动后自动用默认浏览器打开")
    a = ap.parse_args()
    srv = make_server(a.host, a.port, messages_path=a.chat, facts_file=a.facts)
    url = "http://%s:%d" % (a.host, srv.server_address[1])
    print("serving on %s  chat=%s  facts=%s" % (url, a.chat, a.facts))
    if a.open:
        import webbrowser
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        srv.server_close()


if __name__ == "__main__":
    main()