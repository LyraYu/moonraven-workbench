#!/usr/bin/env python3
"""工作台的审核页：只在本机打开（127.0.0.1）。

  python review_server.py          然后浏览器开 http://127.0.0.1:8765

页面上能做的和命令行一样：看一批的提示词和花费、确认生成、逐条 留/重做/不要。
"""
import html
import json
import pathlib
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import wb

CSS = """
body{font-family:"Noto Serif CJK SC","Songti SC","SimSun",serif;background:#f6f1e6;color:#3a2a1e;margin:0}
main{max-width:1080px;margin:0 auto;padding:28px 24px 80px}
h1{font-size:22px;font-weight:600;margin:0 0 4px} h2{font-size:17px;margin:34px 0 12px}
a{color:#50301c} .dim{color:#8a7a6a;font-size:13px}
.gate{border:1px solid #c9b79c;background:#fffaf0;padding:16px 18px;margin:18px 0}
.gate b{font-size:16px}
.card{display:grid;grid-template-columns:330px 1fr;gap:18px;border-top:1px solid #d9ccb6;padding:18px 0}
.card img{max-width:330px;max-height:330px;border:1px solid #d9ccb6;background:#fff}
.prompt{white-space:pre-wrap;background:#fbf6ea;border-left:2px solid #b89b6f;padding:8px 12px;margin:8px 0;font-size:14px;line-height:1.7}
.warn{color:#a23b2a;font-size:13.5px;margin:3px 0}
.tag{display:inline-block;border:1px solid #b89b6f;padding:0 8px;font-size:12.5px;margin-right:6px}
.tag.s-待审{background:#a23b2a;color:#fff;border-color:#a23b2a}
.tag.s-留{background:#50301c;color:#fff;border-color:#50301c}
button{font:inherit;font-size:14px;padding:6px 16px;border:1px solid #50301c;background:#fff;color:#50301c;cursor:pointer;margin-right:6px}
button.main{background:#50301c;color:#fff}
input[type=text]{font:inherit;font-size:14px;padding:6px 8px;border:1px solid #c9b79c;width:100%;box-sizing:border-box;margin:8px 0;background:#fff}
ul{padding-left:20px;font-size:13.5px;line-height:1.8;margin:6px 0}
"""


def e(s):
    return html.escape(str(s if s is not None else ""))


def page(title, body):
    return (f"<!doctype html><meta charset=utf-8><title>{e(title)}</title><style>{CSS}</style>"
            f"<main>{body}</main>").encode("utf-8")


def cost_text(tasks):
    return "、".join(f"{v:g} {k}" for k, v in wb.totals(tasks).items()) or "0"


def index(con):
    rows = ""
    for b in con.execute("SELECT * FROM batches ORDER BY id DESC"):
        count = {}
        for t in wb.tasks_of(con, b["id"]):
            count[t["status"]] = count.get(t["status"], 0) + 1
        tags = "".join(f'<span class="tag s-{e(k)}">{e(k)} {v}</span>' for k, v in count.items())
        rows += (f'<p><a href="/batch/{b["id"]}">第 {b["id"]} 批 · {e(b["project"])} · {e(b["name"])}</a> '
                 f'{tags}<span class="dim">{e(b["created_at"])}</span></p>')
    return page("工作台", f"<h1>工作台</h1><p class=dim>Moon Raven · 任务表里 generator 写 gemini 的出真图、花真钱；写 fake 的出占位图</p>"
                         f"<h2>批次</h2>{rows or '<p class=dim>还没有批次。用 wb.py import 导入一张任务表。</p>'}")


def card(con, t):
    refs = json.loads(t["refs"])
    items = ""
    if t["first_frame"] or t["last_frame"]:
        items += f"<li>首帧：{e(t['first_frame'] or '—')}　尾帧：{e(t['last_frame'] or '—')}</li>"
    items += "".join(f"<li>参考图：{e(r['path'])}（{e(r['from'])}）</li>" for r in refs)
    warns = "".join(f'<div class=warn>⚠ {e(w)}</div>' for w in json.loads(t["warnings"]))
    atts = con.execute("SELECT * FROM attempts WHERE task_id=? ORDER BY n DESC", (t["id"],)).fetchall()
    img = '<div class=dim>还没生成</div>'
    hist = ""
    shown = next((a for a in atts if a["output_path"]), None)
    if shown:
        rel = pathlib.Path(shown["output_path"]).resolve().relative_to(wb.OUT.resolve())
        url = "/out/" + urllib.parse.quote(rel.as_posix())
        img = f'<a href="{url}" target=_blank><img src="{url}"></a><div class=dim>第 {shown["n"]} 次</div>'
    if atts and atts[0]["error"]:
        warns += (f'<div class=warn>第 {atts[0]["n"]} 次生成失败：{e(atts[0]["error"])}'
                  f'（没出图；要重试，回到上面重新确认）</div>')
    for a in atts:
        if a["decision"]:
            hist += (f"<li>第 {a['n']} 次：{e(a['decision'])}"
                     + (f"——{e(a['decision_note'])}" if a["decision_note"] else "") + "</li>")
    form = ""
    if t["status"] == "待审":
        form = (f'<form method=post action="/decide/{t["id"]}">'
                f'<input type=text name=note placeholder="为什么（会记进这一批的记录）">'
                f'<button class=main name=d value=keep>留</button><button name=d value=redo>重做</button>'
                f'<button name=d value=drop>不要</button></form>')
    elif t["status"] == "待生成" and atts:
        form = (f'<form method=post action="/edit/{t["id"]}">'
                f'<input type=text name=prompt value="{e(t["prompt_raw"])}">'
                f'<button>改这一条的提示词</button></form>')
    spec = " · ".join(x for x in [
        "视频" if t["kind"] == "video" else "图片", t["generator"], t["model"], t["mode"], t["ratio"],
        f"{t['duration']} 秒" if t["duration"] else "", f"{t['n']} 张" if t["kind"] != "video" else ""] if x)
    return (f'<div class=card><div>{img}</div><div>'
            f'<span class="tag s-{e(t["status"])}">{e(t["status"])}</span><b>第 {e(t["seq"])} 条</b> '
            f'<span class=dim>{e(spec)} · 预计 {t["est_cost"]:g} {e(t["unit"])}</span>'
            f'<div class=prompt>{e(t["prompt_final"])}</div><ul>{items}{hist}</ul>{warns}{form}</div></div>')


def batch(con, bid):
    b = con.execute("SELECT * FROM batches WHERE id=?", (bid,)).fetchone()
    tasks = wb.tasks_of(con, bid)
    todo = [t for t in tasks if t["status"] == "待生成"]
    review = [t for t in tasks if t["status"] == "待审"]
    gate = ""
    if todo:
        wb.preview(con, bid)
        gate = (f'<div class=gate><b>第一关：这 {len(todo)} 条要生成，预计 {e(cost_text(todo))}</b>'
                f'<p class=dim>先看下面每一条的提示词、参考图和提醒。确认之后才会生成；'
                f'真图一张要等十几秒到一分钟，点了之后页面会转一会儿。</p>'
                f'<form method=post action="/confirm/{bid}"><button class=main>确认，开始生成</button></form></div>')
    elif review:
        gate = f'<div class=gate><b>第二关：{len(review)} 条等你看</b><p class=dim>每条选 留 / 重做 / 不要，写一句为什么。</p></div>'
    else:
        gate = '<div class=gate><b>这一批审完了</b></div>'
    cards = "".join(card(con, t) for t in tasks)
    return page(f"第 {bid} 批", f'<p class=dim><a href="/">← 所有批次</a></p>'
                f'<h1>第 {bid} 批 · {e(b["project"])} · {e(b["name"])}</h1>'
                f'<p class=dim>建于 {e(b["created_at"])} · <a href="/record/{bid}">这一批的记录</a></p>{gate}{cards}')


class H(BaseHTTPRequestHandler):
    def send(self, body, ctype="text/html; charset=utf-8", code=200):
        self.send_response(code); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def back(self, where):
        self.send_response(303); self.send_header("Location", where); self.end_headers()

    def do_GET(self):
        con = wb.db()
        parts = urllib.parse.unquote(self.path.split("?")[0]).strip("/").split("/")
        try:
            if parts == [""]:
                self.send(index(con))
            elif parts[0] == "batch":
                self.send(batch(con, int(parts[1])))
            elif parts[0] == "record":
                self.send(wb.record_md(con, int(parts[1])).encode("utf-8"), "text/plain; charset=utf-8")
            elif parts[0] == "out":
                f = (wb.OUT / "/".join(parts[1:])).resolve()
                if wb.OUT.resolve() not in f.parents or not f.is_file():
                    return self.send(b"not found", code=404)
                ctype = {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg",
                         ".webp": "image/webp", ".mp4": "video/mp4"}.get(f.suffix.lower(), "application/octet-stream")
                self.send(f.read_bytes(), ctype)
            else:
                self.send(b"not found", code=404)
        except (wb.Stop, ValueError, IndexError) as err:
            self.send(page("停", f"<h1>停</h1><p>{e(err)}</p><p><a href='/'>回去</a></p>"), code=400)

    def do_POST(self):
        con = wb.db()
        form = urllib.parse.parse_qs(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8"))
        parts = self.path.strip("/").split("/")
        try:
            if parts[0] == "confirm":
                bid = int(parts[1]); wb.confirm(con, bid); wb.run(con, bid)
                return self.back(f"/batch/{bid}")
            tid = int(parts[1])
            t = con.execute("SELECT batch_id FROM tasks WHERE id=?", (tid,)).fetchone()
            if parts[0] == "decide":
                wb.decide(con, tid, form["d"][0], form.get("note", [""])[0].strip())
            elif parts[0] == "edit":
                wb.edit_prompt(con, tid, form["prompt"][0])
            self.back(f"/batch/{t['batch_id']}")
        except (wb.Stop, KeyError, ValueError, TypeError) as err:
            self.send(page("停", f"<h1>停</h1><p>{e(err)}</p><p><a href='/'>回去</a></p>"), code=400)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print(f"审核页：http://127.0.0.1:{port}  （关掉这个黑窗口就停）")
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
