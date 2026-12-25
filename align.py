#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""agent-chatroom 对齐 runner（triggered manually: run once and exit; no daemon）。

用法：
  python align.py new --ids weight,bench --agents sdh,Muse [--note "对齐一下"]
  python align.py run <job_id> [--no-wake]
  python align.py status <job_id>
  python align.py list

对齐一次 = 对这些 ids，participants 里每个人都 ack 当前 version。
wake 命令读 agents.yaml：
  agents:
    sdh: {wake: 'dsh headless "{prompt}"', kind: 'cli'}
没有 wake 命令的 = manual，只能等它下次被叫醒时自己 ack。
"""
import argparse
import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit("need PyYAML")

ROOT = Path(os.environ.get("AGENT_CHATROOM_ROOT", str(Path(__file__).resolve().parent)))
JOBS_DIR = ROOT / "align-jobs"
AGENTS_FILE = ROOT / "agents.yaml"
FACTS_FILE = os.environ.get("AGENT_FACTS_FILE", str(ROOT / "agent-facts.yaml"))
FACTS_TOOL = str(ROOT / "facts.py")
TZ = timezone(timedelta(hours=8))


def now_iso():
    return datetime.now(TZ).isoformat(timespec="seconds")


def load_facts_mod():
    os.environ["AGENT_FACTS_FILE"] = FACTS_FILE
    spec = importlib.util.spec_from_file_location("facts_mod", FACTS_TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_agents():
    try:
        d = yaml.safe_load(AGENTS_FILE.read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        return {}
    return d.get("agents") or {}


def fact_map():
    F = load_facts_mod()
    _schema, facts = F.load()
    return {f["id"]: f for f in facts}


def compute_status(job):
    fm = fact_map()
    missing = {}
    for fid in job["ids"]:
        f = fm.get(fid)
        if f is None:
            missing[fid] = job["participants"]
            continue
        F = load_facts_mod()
        if hasattr(F, "effective_acked_by"):
            acked = set(F.effective_acked_by(f))
        else:
            acked = set(f.get("acked_by") or [])
        miss = [p for p in job["participants"] if p not in acked]
        if miss:
            missing[fid] = miss
    job["missing"] = missing
    job["state"] = "aligned" if not missing else "pending"
    return job


def save_job(job):
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    p = JOBS_DIR / (job["id"] + ".json")
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def load_job(job_id):
    p = JOBS_DIR / (job_id + ".json")
    if not p.exists():
        sys.exit("no such job: %s" % job_id)
    return json.loads(p.read_text(encoding="utf-8"))


def cmd_new(a):
    ids = [x.strip() for x in a.ids.split(",") if x.strip()]
    agents = [x.strip() for x in a.agents.split(",") if x.strip()]
    if not ids or not agents:
        sys.exit("ids and agents required")
    fid_map = fact_map()
    unknown = [i for i in ids if i not in fid_map]
    if unknown:
        sys.exit("unknown fact ids: %s" % ",".join(unknown))
    jid = "align-" + datetime.now(TZ).strftime("%Y%m%d-%H%M%S")
    n = 1
    while (JOBS_DIR / (jid + ".json")).exists():
        n += 1
        jid = "align-" + datetime.now(TZ).strftime("%Y%m%d-%H%M%S") + "-%d" % n
    job = {
        "id": jid, "ids": ids, "participants": agents, "note": a.note or "",
        "created_at": now_iso(), "dispatched": {}, "state": "pending",
    }
    compute_status(job)
    save_job(job)
    print("created %s  ids=%s participants=%s state=%s" % (jid, ids, agents, job["state"]))
    return jid


def build_prompt(job, name):
    return (
        "你被叫醒来参加一次共享事实对齐。请按 agent-chat-board skill 操作："
        "读 %s（job=%s），核对其中 facts 的 claim 是否成立；"
        "成立的用 `python %s ack <id> --by %s` 确认，"
        "不成立/要改的用 `python %s verify <id> --by %s --claim \"新说法\"`；"
        "完成后只回一句结果即可。"
        % (str(JOBS_DIR / (job["id"] + ".json")), job["id"], FACTS_TOOL, name, FACTS_TOOL, name)
    )


def cmd_run(a):
    job = load_job(a.job)
    agents = load_agents()
    if not a.no_wake:
        for name in job["participants"]:
            conf = agents.get(name) or {}
            wake = conf.get("wake")
            if not wake:
                job.setdefault("manual", []).append(name) if name not in job.get("manual", []) else None
                continue
            prompt = build_prompt(job, name)
            cmd = wake.replace("{prompt}", prompt.replace('"', "'"))
            try:
                r = subprocess.run(cmd, shell=True, timeout=120, capture_output=True, text=True)
                job.setdefault("dispatched", {})[name] = {
                    "ts": now_iso(), "rc": r.returncode, "out": (r.stdout or "")[-200:],
                }
                print("woke %s rc=%s" % (name, r.returncode))
            except Exception as e:  # noqa: BLE001
                job.setdefault("dispatched", {})[name] = {"ts": now_iso(), "error": str(e)}
                print("wake %s failed: %s" % (name, e))
    compute_status(job)
    save_job(job)
    print("job %s state=%s missing=%s" % (job["id"], job["state"], json.dumps(job.get("missing", {}), ensure_ascii=False)))
    if job.get("manual"):
        print("manual:", ",".join(job["manual"]))
    return job


def cmd_status(a):
    job = compute_status(load_job(a.job))
    save_job(job)
    print(json.dumps(job, ensure_ascii=False, indent=2))


def cmd_list(_a):
    if not JOBS_DIR.exists():
        print("(no jobs)")
        return
    for p in sorted(JOBS_DIR.glob("*.json")):
        try:
            j = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        print("%s  state=%s  ids=%s  participants=%s" % (j["id"], j.get("state"), ",".join(j["ids"]), ",".join(j["participants"])))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="align.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("new"); p.add_argument("--ids", required=True); p.add_argument("--agents", required=True); p.add_argument("--note", default="")
    p = sub.add_parser("run"); p.add_argument("job"); p.add_argument("--no-wake", action="store_true")
    p = sub.add_parser("status"); p.add_argument("job")
    sub.add_parser("list")
    a = ap.parse_args(argv)
    if a.cmd == "new":
        cmd_new(a)
    elif a.cmd == "run":
        cmd_run(a)
    elif a.cmd == "status":
        cmd_status(a)
    elif a.cmd == "list":
        cmd_list(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())