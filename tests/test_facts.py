import importlib.util
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
FACTS_PY = REPO / "facts.py"


def load_facts_module(facts_file: Path, inbox_dir: Path):
    """按给定临时路径加载 facts.py，确保单测绝不碰真实数据。"""
    os.environ["AGENT_FACTS_FILE"] = str(facts_file)
    os.environ["AGENT_INBOX_DIR"] = str(inbox_dir)
    spec = importlib.util.spec_from_file_location("facts_under_test", str(FACTS_PY))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FactsUpgradeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.facts_file = self.root / "agent-facts.yaml"
        self.inbox_dir = self.root / "inbox"
        self.facts_file.write_text("schema: agent-facts/1\nfacts: []\n", encoding="utf-8")
        self.env = os.environ.copy()
        self.env["AGENT_FACTS_FILE"] = str(self.facts_file)
        self.env["AGENT_INBOX_DIR"] = str(self.inbox_dir)
        self.env["PYTHONIOENCODING"] = "utf-8"

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        """调用 facts.py 命令行，返回 CompletedProcess。"""
        return subprocess.run(
            [sys.executable, str(FACTS_PY), *args],
            env=self.env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )

    def test_claim_hash_catches_manual_yaml_edit(self):
        """即使绕过 CLI 手改 YAML 里的 claim，旧 ack 也必须自动失效。"""
        self.run_cli("add", "--id", "goal", "--claim", "旧目标", "--by", "Muse", "--days", "30")
        self.run_cli("ack", "goal", "--by", "sdh")

        # 确认 CLI ack 后两人都在有效 ack 里
        mod = load_facts_module(self.facts_file, self.inbox_dir)
        _schema, facts = mod.load()
        self.assertEqual(set(mod.effective_acked_by(facts[0])), {"Muse", "sdh"})

        # 模拟人工直接编辑 YAML 修改 claim（不走 verify、不改 version）
        raw = yaml.safe_load(self.facts_file.read_text(encoding="utf-8"))
        raw["facts"][0]["claim"] = "被手改的新目标"
        self.facts_file.write_text(yaml.safe_dump(raw, allow_unicode=True, sort_keys=False), encoding="utf-8")

        _schema, facts_after = mod.load()
        self.assertEqual(mod.effective_acked_by(facts_after[0]), [])

        # inbox --check 应检测到 hash 不一致并自动重建收件箱
        r = self.run_cli("inbox", "--agent", "sdh", "--check")
        self.assertIn("自动重建", r.stdout)
        self.assertIn("被手改的新目标", r.stdout)

    def test_reject_and_supersede_preserved(self):
        """被否决/替代的条目不能删除，不报 STALE，且会出现在 inbox 备忘栏。"""
        self.run_cli("add", "--id", "old", "--claim", "上 30 倍杠杆", "--by", "owner", "--days", "1")
        self.run_cli("reject", "old", "--by", "owner", "--reason", "爆仓风险过高")

        out_list = self.run_cli("list").stdout
        self.assertIn("REJECTED", out_list)
        self.assertIn("爆仓风险过高", out_list)

        # 把日期调成很久以前，也绝不能出现在 stale 列表里
        raw = yaml.safe_load(self.facts_file.read_text(encoding="utf-8"))
        raw["facts"][0]["verified_at"] = "2020-01-01"
        self.facts_file.write_text(yaml.safe_dump(raw, allow_unicode=True, sort_keys=False), encoding="utf-8")
        self.assertIn("没有过期条目", self.run_cli("stale").stdout)

        # supersede 分支验证
        self.run_cli("add", "--id", "v1", "--claim", "方案 A", "--by", "owner", "--days", "30")
        self.run_cli("supersede", "v1", "--by", "owner", "--reason", "改用方案 B", "--with", "v2")
        inb = self.run_cli("inbox", "--agent", "sdh", "--rebuild").stdout
        self.assertIn("REJECTED", inb)
        self.assertIn("SUPERSEDED", inb)
        self.assertIn("`v2`", inb)

    def test_inbox_full_rebuild_self_heals_deletion(self):
        """删掉个人收件箱文件后，读取时可自动从总表重建。"""
        self.run_cli("add", "--id", "bench", "--claim", "卧推 60kg 触胸", "--by", "Muse", "--days", "90")
        self.run_cli("inbox", "--rebuild", "--agents", "Muse,sdh")
        sdh_inbox = self.inbox_dir / "sdh.md"
        self.assertTrue(sdh_inbox.is_file())
        self.assertIn("bench", sdh_inbox.read_text(encoding="utf-8"))

        # 人为删掉派生视图，验证自愈
        sdh_inbox.unlink()
        out = self.run_cli("inbox", "--agent", "sdh", "--check").stdout
        self.assertTrue(sdh_inbox.is_file())
        self.assertIn("bench", out)

        # sdh ack 后再读，待处理应清空
        self.run_cli("ack", "bench", "--by", "sdh")
        out2 = self.run_cli("inbox", "--agent", "sdh").stdout
        self.assertIn("没有待 ack 或过期的 active fact", out2)

    def test_concurrent_lock_no_lost_updates(self):
        """多个线程并发 ack 不同 agent，不能丢掉任何一次更新。"""
        self.run_cli("add", "--id", "shared", "--claim", "并发测试", "--by", "owner", "--days", "90")
        agents = [f"agent_{i}" for i in range(6)]
        errors = []

        def worker(name):
            try:
                self.run_cli("ack", "shared", "--by", name)
            except Exception as e:  # noqa: BLE001
                errors.append(e)

        threads = [threading.Thread(target=worker, args=(a,)) for a in agents]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=20)

        self.assertEqual(errors, [])
        mod = load_facts_module(self.facts_file, self.inbox_dir)
        _schema, facts = mod.load()
        eff = set(mod.effective_acked_by(facts[0]))
        for a in agents:
            self.assertIn(a, eff)

    def test_backward_compat_without_ack_hashes(self):
        """升级前只有 acked_by 的旧 YAML 仍能正常读取和展示。"""
        legacy = {
            "schema": "agent-facts/1",
            "facts": [
                {
                    "id": "legacy",
                    "claim": "旧格式条目",
                    "version": 1,
                    "verified_by": "Muse",
                    "verified_at": "2026-12-24",
                    "stale_after_days": 90,
                    "acked_by": ["Muse", "hermess"],
                }
            ],
        }
        self.facts_file.write_text(yaml.safe_dump(legacy, allow_unicode=True, sort_keys=False), encoding="utf-8")
        mod = load_facts_module(self.facts_file, self.inbox_dir)
        _schema, facts = mod.load()
        self.assertEqual(mod.effective_acked_by(facts[0]), ["Muse", "hermess"])
        self.assertIn("legacy", self.run_cli("list").stdout)


if __name__ == "__main__":
    unittest.main()
