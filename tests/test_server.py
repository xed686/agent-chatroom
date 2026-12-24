import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import make_server  # noqa: E402


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        Path(self.tmp.name, "agent-facts.yaml").write_text("schema: agent-facts/1\nfacts: []\n", encoding="utf-8")
        self.srv = make_server("127.0.0.1", 0, self.tmp.name)
        self.port = self.srv.server_address[1]
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.thread.join(timeout=5)
        self.tmp.cleanup()

    def url(self, path):
        return "http://127.0.0.1:%d%s" % (self.port, path)

    def get(self, path):
        with urllib.request.urlopen(self.url(path), timeout=5) as r:
            return r.status, json.loads(r.read().decode("utf-8"))

    def post(self, path, obj):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.url(path), data=data, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read().decode("utf-8"))

    def test_index(self):
        with urllib.request.urlopen(self.url("/"), timeout=5) as r:
            self.assertEqual(r.status, 200)
            html = r.read().decode("utf-8")
        self.assertIn("聊天室", html)

    def test_messages_roundtrip(self):
        st, m = self.post("/api/messages", {"sender": "owner", "body": "你好，这是网页打的字"})
        self.assertEqual(st, 201)
        st, j = self.get("/api/messages?limit=10")
        self.assertEqual(st, 200)
        self.assertEqual(j["messages"][-1]["body"], "你好，这是网页打的字")
        self.assertEqual(j["messages"][-1]["sender"], "owner")

    def test_bad_message_is_400(self):
        req = urllib.request.Request(self.url("/api/messages"),
                                     data=json.dumps({"sender": "sdh", "body": ""}).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=5)
            self.fail("expected HTTPError")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 400)

    def test_facts_and_tasks(self):
        st, f = self.post("/api/facts", {"id": "weight", "claim": "体重 65kg", "by": "Muse"})
        self.assertEqual(st, 201)
        st, j = self.get("/api/facts")
        self.assertIn("65kg", j["facts"][0]["claim"])
        st, t = self.post("/api/tasks", {"task_id": "T1", "action": "accept", "by": "sdh"})
        self.assertEqual(st, 201)
        st, j = self.get("/api/tasks")
        self.assertEqual(j["tasks"][0]["owner"], "sdh")


if __name__ == "__main__":
    unittest.main()