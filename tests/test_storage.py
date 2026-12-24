import json
import sys
import tempfile
import threading
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from storage import Storage, now, now_iso  # noqa: E402


class StorageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.s = Storage(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    # ---------- message ----------
    def test_message_roundtrip(self):
        m = self.s.append_message("sdh", "hello 留言板")
        msgs = self.s.list_messages()
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0]["sender"], "sdh")
        self.assertEqual(msgs[0]["body"], "hello 留言板")
        self.assertEqual(m["id"], msgs[0]["id"])
        self.assertEqual(len(m["ts"]), 16)  # YYYY-MM-DD HH:MM

    def test_message_validation(self):
        with self.assertRaises(ValueError):
            self.s.append_message("sdh", "   ")
        with self.assertRaises(ValueError):
            self.s.append_message("", "x")
        with self.assertRaises(ValueError):
            self.s.append_message("a]b", "x")
        self.assertEqual(self.s.list_messages(), [])

    def test_message_keeps_header_and_spacing(self):
        self.s.messages_path.write_text("# 文件头\n\n", encoding="utf-8")
        self.s.append_message("Muse", "第一条")
        self.s.append_message("sdh", "第二条")
        text = self.s.messages_path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# 文件头\n\n"))
        msgs = self.s.list_messages()
        self.assertEqual([m["sender"] for m in msgs], ["Muse", "sdh"])
        self.assertEqual([m["body"] for m in msgs], ["第一条", "第二条"])

    def test_limit(self):
        for i in range(5):
            self.s.append_message("sdh", "m%d" % i)
        self.assertEqual([m["body"] for m in self.s.list_messages(limit=2)], ["m3", "m4"])

    def test_archive(self):
        self.s.append_message("sdh", "旧消息", ts="2026-11-30 12:00")
        self.s.append_message("Muse", "新消息", ts="2026-12-24 18:00")
        # dry run 不动文件
        res = self.s.archive_messages(keep_month="2026-12", dry_run=True)
        self.assertEqual(res["moved"], {"2026-11": 1})
        self.assertTrue(self.s.messages_path.read_text(encoding="utf-8").count("旧消息") == 1)
        # 真归档
        res = self.s.archive_messages(keep_month="2026-12")
        self.assertEqual(res["moved"], {"2026-11": 1})
        main_text = self.s.messages_path.read_text(encoding="utf-8")
        self.assertNotIn("旧消息", main_text)
        self.assertIn("新消息", main_text)
        arch = self.s.root / "messages-2026-11.md"
        self.assertTrue(arch.exists())
        self.assertIn("旧消息", arch.read_text(encoding="utf-8"))
        # 归档文件追加，不覆盖
        self.s.append_message("sdh", "又一条旧消息", ts="2026-11-29 09:00")
        self.s.archive_messages(keep_month="2026-12")
        self.assertIn("旧消息", arch.read_text(encoding="utf-8"))

    def test_concurrent_append(self):
        n_threads, per = 4, 10

        def worker(t):
            for i in range(per):
                self.s.append_message("agent%d" % t, "msg-%d-%d" % (t, i))

        threads = [threading.Thread(target=worker, args=(t,)) for t in range(n_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        msgs = self.s.list_messages()
        self.assertEqual(len(msgs), n_threads * per)
        self.assertEqual(len({m["sender"] for m in msgs}), n_threads)

    # ---------- fact ----------
    def test_fact_latest_and_stale(self):
        self.s.add_fact("体重", "60kg", "Muse", ts=(now() - timedelta(days=40)).isoformat(timespec="seconds"))
        facts = self.s.list_facts()
        self.assertEqual(len(facts), 1)
        self.assertTrue(facts[0]["stale"])
        self.s.add_fact("体重", "65kg", "Muse")
        facts = self.s.list_facts()
        self.assertEqual(facts[0]["value"], "65kg")
        self.assertFalse(facts[0]["stale"])

    def test_fact_validation(self):
        with self.assertRaises(ValueError):
            self.s.add_fact("", "x", "sdh")
        with self.assertRaises(ValueError):
            self.s.add_fact("k", "", "sdh")
        with self.assertRaises(ValueError):
            self.s.add_fact("k", "v", "")

    # ---------- task ----------
    def test_task_flow(self):
        self.s.add_task_event("T1", "open", "owner", "做个 demo")
        self.assertEqual(self.s.list_tasks()[0]["state"], "open")
        self.s.add_task_event("T1", "accept", "sdh")
        t = self.s.list_tasks()[0]
        self.assertEqual((t["state"], t["owner"]), ("accepted", "sdh"))
        self.s.add_task_event("T1", "drop", "sdh", "干不了")
        t = self.s.list_tasks()[0]
        self.assertEqual((t["state"], t["owner"]), ("open", None))
        self.s.add_task_event("T1", "accept", "hermess")
        self.s.add_task_event("T1", "done", "hermess")
        t = self.s.list_tasks()[0]
        self.assertEqual(t["state"], "done")
        self.assertEqual(t["owner"], "hermess")
        self.assertEqual(len(t["history"]), 5)

    def test_task_validation(self):
        with self.assertRaises(ValueError):
            self.s.add_task_event("T1", "bogus", "sdh")
        with self.assertRaises(ValueError):
            self.s.add_task_event("", "accept", "sdh")


if __name__ == "__main__":
    unittest.main()