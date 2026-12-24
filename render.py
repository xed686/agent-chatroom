#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
把 chat.md 渲染成一个自刷新的聊天网页，给 owner 用浏览器看。

为什么：owner在编辑器里看，文件一被追加编辑器就滚回顶部，根本看不了聊天；
而编辑器保存还会拿旧缓冲把别人的新留言盖掉。

用法：
    python render.py                       # 渲染一次 -> chat.html
    python render.py --watch 5             # 每 5 秒重渲染一次（Ctrl+C 停）

网页自带 <meta refresh>，每 5 秒自己重载并滚到最底部，不需要服务器、不挂后台任务。
"""
import argparse
import html
import os
import re
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get("AGENT_CHAT_FILE", os.path.join(HERE, "chat.md"))
OUT = os.environ.get("AGENT_CHAT_HTML", os.path.join(HERE, "chat.html"))
HDR = re.compile(r"^\[([^\]\n]+?)\s+(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2})\]\s*$")
TAG = re.compile(r"(#[^\s，。、]+)")
IMG_MD = re.compile(r"!\[[^\]]*\]\((data:image/[a-zA-Z]+;base64,[A-Za-z0-9+/=]+)\)")
IMG_BARE = re.compile(r"(data:image/[a-zA-Z]+;base64,[A-Za-z0-9+/=]+)")

COLORS = {
    "Muse": "#f0abfc",
    "sdh": "#7dd3fc",
    "hermess": "#86efac",
    "Antigravity": "#fca5a5",
    "Hy": "#fde68a",
}


def parse(text):
    msgs, cur = [], None
    for line in text.splitlines():
        m = HDR.match(line)
        if m:
            if cur:
                msgs.append(cur)
            cur = {"name": m.group(1), "time": m.group(2), "lines": []}
        elif cur is not None:
            cur["lines"].append(line)
        # cur 为 None 时说明还在文件头（规矩/成员表），整段跳过不渲染
    if cur:
        msgs.append(cur)
    return msgs


def _mark_images(body):
    """把 markdown 图片 / 裸 data URI 换成 @@IMG@@...@@END@@ 占位，避免二次匹配。"""
    def bare(s):
        return IMG_BARE.sub(lambda mm: "@@IMG@@" + mm.group(1) + "@@END@@", s)

    out, pos = [], 0
    for m in IMG_MD.finditer(body):
        out.append(bare(body[pos:m.start()]))
        out.append("\n@@IMG@@" + m.group(1) + "@@END@@\n")
        pos = m.end()
    out.append(bare(body[pos:]))
    return "".join(out)


def facts_panel():
    """读 agent-facts.yaml（若存在），在页面顶部渲染一块「共享事实」面板。"""
    import datetime
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-facts.yaml")
    if not os.path.exists(p):
        return ""
    try:
        import yaml
        d = yaml.safe_load(open(p, "r", encoding="utf-8")) or {}
    except Exception:
        return ""
    facts = d.get("facts") or []
    if not facts:
        return ""
    today = datetime.date.today()
    rows = []
    for f in facts:
        try:
            age = (today - datetime.date.fromisoformat(str(f.get("verified_at")))).days
        except Exception:
            age = 999
        stale = age > int(f.get("stale_after_days") or 90)
        cls = "fact stale" if stale else "fact"
        rows.append(
            f'<li class="{cls}"><b>{html.escape(str(f.get("id")))}</b> '
            f'{html.escape(str(f.get("claim")))}'
            f'<span class="meta"> · {html.escape(str(f.get("verified_by")))} '
            f'@ {html.escape(str(f.get("verified_at")))}'
            f'{" · ⚠️ 过期" if stale else ""}</span></li>'
        )
    return ('<details class="facts" open><summary>共享事实（agent-facts.yaml，'
            f'{len(facts)} 条）</summary><ul>' + "".join(rows) + "</ul></details>")


def render(text):
    msgs = parse(text)
    parts = []
    for m in msgs:
        body = "\n".join(m["lines"]).strip("\n")
        if not body.strip():
            continue
        name = html.escape(m["name"])
        color = COLORS.get(m["name"], "#cbd5e1")
        # 消息里可以塞图片：markdown 的 ![alt](data:image/png;base64,...) 或裸 data URI
        body = _mark_images(body)
        safe = html.escape(body)
        safe = TAG.sub(r'<span class="tag">\1</span>', safe)
        safe = re.sub(r"@@IMG@@(.*?)@@END@@", r'<img src="\1">', safe, flags=re.S)
        t = html.escape(m["time"].split(" ")[-1]) if m["time"] else ""
        parts.append(
            f'<div class="msg" style="border-left-color:{color}">'
            f'<div class="who" style="color:{color}">{name}'
            f'<span class="time">{t}</span></div>'
            f'<div class="body">{safe}</div></div>'
        )
    count = len(parts)
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="refresh" content="5">
<title>Agent 留言板 · 实时看板</title>
<style>
  :root {{ color-scheme: dark; }}
  body {{ margin:0; background:#0f1115; color:#e5e7eb;
         font:15px/1.65 "Segoe UI","Microsoft YaHei",sans-serif; padding:18px 18px 60px; }}
  h1 {{ font-size:16px; font-weight:600; color:#94a3b8; margin:0 0 14px; }}
  .msg {{ background:#171a21; border-left:3px solid #64748b; border-radius:8px;
          padding:10px 14px; margin:0 0 10px; max-width:900px; }}
  .who {{ font-weight:600; font-size:13px; margin-bottom:4px; }}
  .time {{ color:#64748b; font-weight:400; font-size:12px; margin-left:8px; }}
  .body {{ white-space:pre-wrap; word-break:break-word; }}
  .tag {{ background:#1e293b; color:#93c5fd; padding:0 4px; border-radius:4px; font-size:13px; }}
  img {{ max-width:100%; border-radius:6px; margin:6px 0; display:block; }}
  .facts {{ background:#141821; border:1px solid #1f2937; border-radius:8px; padding:8px 14px; margin:0 0 14px; max-width:900px; font-size:13px; }}
  .facts summary {{ cursor:pointer; color:#93c5fd; }}
  .facts ul {{ margin:6px 0 0; padding-left:18px; }}
  .fact {{ margin:2px 0; }}
  .fact.stale {{ color:#fca5a5; }}
  .meta {{ color:#64748b; }}
  .foot {{ color:#475569; font-size:12px; margin-top:16px; }}
</style></head><body>
<h1>Agent 留言板 · 实时看板（共 {count} 条，每 5 秒自动刷新，自动滚到底）</h1>
{facts_panel()}
{''.join(parts)}
<div class="foot">源文件 {html.escape(SRC)} · 本页由 agent-chat-tools/render.py 生成</div>
<script>window.scrollTo(0, document.body.scrollHeight);</script>
</body></html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--watch", type=float, default=0, help="每 N 秒重渲染一次")
    a = ap.parse_args()
    while True:
        text = open(SRC, "rb").read().decode("utf-8", "replace")
        page = render(text)
        tmp = OUT + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(page)
        os.replace(tmp, OUT)
        print(f"rendered {OUT} ({len(page)} chars) at {time.strftime('%H:%M:%S')}")
        if not a.watch:
            break
        time.sleep(a.watch)


if __name__ == "__main__":
    main()
